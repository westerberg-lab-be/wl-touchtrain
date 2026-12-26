"""Plan Task 12: the carrier's whole-board netlist contract.

The sheet tests (test_sheet_*.py) each check one sheet's circuit. This file checks what no
single sheet can: properties of the union of all five, read from KiCad's own netlist of the
root schematic (carrier_netlist.py).

THE WALK (check_carrier_netlist.reachable), adapted from wl-xreward's tests/test_netlist.py:

  * A part whose pins are all passive (R, C, diode, fuse, connector, switch) is crossed
    between any two of its pins. Two parts are split into galvanic groups instead, because
    their symbols type every pin passive and would otherwise lie: the TLP291 (LED side
    1-2, transistor side 3-4: no path between them) and the AO3400A (drain-source is a
    channel, crossed in both modes).
  * mode "passive": an IC is never crossed, nor a gate. That is "a copper-and-passives
    path", the question for rails, isolation and the reward LED (the dose BNC until R77).
  * mode "signal": an IC is crossed from an input pin to the output pins of the same unit
    (wl-xreward's model), and also to the passive pins of that unit, which is how a gate
    steers a channel (Task 12 fix round 1: a FET with its gate on an MCU net and its channel
    onto the dose BNC got past the walk before). Never input to input, never output back
    to input. That is "can a pin's level propagate there", the question for "no path
    bypasses the buffer".
  * The walk has blind spots no walk can close: a part it does not know how to cross, an
    input it is not seeded from. So every net the contract is about also has its exact
    membership pinned by role (check_carrier_netlist.net_roles: lib:part, value, pin), and
    an extra part on such a net fails that test whatever the walk makes of it.
  * Rails are cuts: every part on the board shares them, so a walk that crossed them would
    reach everything and prove nothing. Each test names its own cuts, and never cuts the
    net whose reach it is asking about.
"""
import dataclasses
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "hardware" / "gen"))
sys.path.insert(0, str(REPO / "tests"))

import check_carrier_netlist as chk  # noqa: E402
import gen_carrier_pi_mcu  # noqa: E402
from carrier_netlist import export_netlist, netlist  # noqa: E402
from carrier_sheet import SHEETS, label_names  # noqa: E402

RAILS = frozenset({"GND", "+3V3", "+5V", "+12V"})
COMMITTED_NET = REPO / "hardware" / "carrier" / "carrier.net"


@pytest.fixture(scope="module")
def nl():
    return netlist()


def one(nl, lib_part, value_prefix=""):
    refs = [r for r in nl.refs(lib_part) if nl.comps[r][0].startswith(value_prefix)]
    assert len(refs) == 1, (lib_part, value_prefix, refs)
    return refs[0]


@pytest.fixture(scope="module")
def mcu(nl):
    return one(nl, "wl-xarcade:PGA2350")


@pytest.fixture(scope="module")
def mcu_nets(nl, mcu):
    return sorted({n for n, nodes in nl.nets.items()
                   if any(r == mcu for r, _ in nodes) and not chk.unconnected(n)})


# --- the committed netlist is the schematic's ---------------------------------------

# The KiCad that exported the committed netlist. A KiCad upgrade changes this line of
# carrier.net; this constant makes that a deliberate edit, not a silent one (ruling R48).
TOOL = "Eeschema 10.0.5"


def test_committed_carrier_net_is_fresh(tmp_path):
    """hardware/carrier/carrier.net is what Task 13 reads. Exported fresh from the
    schematic here, normalised the way check_carrier_netlist.main() writes it (no export
    date; the source path relative to the repository), and compared byte for byte, so a
    schematic change without a re-export fails."""
    fresh = export_netlist(tmp_path / "carrier.net").read_text()
    assert COMMITTED_NET.is_file(), "run: python3 hardware/gen/check_carrier_netlist.py"
    assert COMMITTED_NET.read_text() == chk.normalised_netlist(fresh), (
        "carrier.net is stale: run python3 hardware/gen/check_carrier_netlist.py")


def test_committed_carrier_net_names_its_kicad_and_no_local_path():
    text = COMMITTED_NET.read_text()
    assert re.findall(r'^\t\t\(tool "([^"]*)"\)$', text, re.M) == [TOOL], (
        "KiCad changed: re-export, review the diff, then update TOOL")
    assert '(source "hardware/carrier/carrier.kicad_sch")' in text
    assert "(date " not in text.split("(sheet", 1)[0]
    # R48: no tracked file names a local checkout (a macOS or Linux home, a Windows profile).
    home = re.compile(r"/(Users|home)/[A-Za-z]|[A-Z]:\\(Users|Documents and Settings)\\")
    tracked = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, capture_output=True,
                             check=True).stdout.decode().split("\0")
    for name in filter(None, tracked):
        try:
            text = (REPO / name).read_text()
        except (UnicodeDecodeError, FileNotFoundError, IsADirectoryError):
            continue                                     # binary, or deleted in the tree
        assert not home.search(text), name


# --- the dose path ------------------------------------------------------------------
#
# The fibre revision (R77, R81): the dose line no longer leaves the board on J6. The buffer's
# Y drives DOSE_5V, the gate of the AO3400A that sinks the HFBR-1414TZ's cathode (FIB_LED_K),
# so the LED's switched node is what an MCU pin must not reach except through the buffer.

_TX = {k: [str(v)] if isinstance(v, int) else [str(n) for n in v]
       for k, v in chk.PARAMS["hfbr_1414tz"]["pins"].items()}
_FET_PIN = {k: str(v) for k, v in chk.PARAMS["ao3400a"]["pins"].items()}
_REG_PIN = {k: str(v) for k, v in chk.PARAMS["tps7b8150"]["pins_drv"].items()
            if isinstance(v, int)}


@pytest.fixture(scope="module")
def dose(nl):
    buf = one(nl, "74xGxx:74AHCT1G126")
    leds = {nl.net_of(t, p) for t in nl.refs("wl-xarcade:HFBR-1414TZ") for p in _TX["cathode"]}
    assert leds == {"FIB_LED_K", "STOP_LED_K"}               # the reward light, the stop light (R125)
    pins = {k: str(v) for k, v in chk.PARAMS["sn74ahct1g126"]["pins_dbv"].items()}
    return buf, pins, "FIB_LED_K"


def test_no_part_of_the_board_can_light_the_stop_light(nl, mcu_nets):
    """R125: only the kiosk PC's chip can. Neither an MCU pin nor a Pi pin reaches the LED's
    switched node or its FET's gate, and the walk back from the gate finds U19 alone."""
    pi = {n for n in chk.pi_map(nl).values()}
    for mode in ("signal", "passive"):
        seen, trace = chk.reachable(nl, {*mcu_nets, *pi}, cuts=RAILS, mode=mode)
        assert not seen & {"STOP_LED_K", "STOP_GATE", "STOP_TXD", "STOP_AWAKE"}, chk.format_path(trace, "STOP_LED_K")
    seen, _ = chk.reachable(nl, ["STOP_TXD"], cuts=RAILS | {"+3V45_USB", "+5V_USB"}, mode="signal")
    assert seen == {"STOP_TXD", "STOP_GATE", "STOP_LED_K", "STOP_LED_A"}
    drivers = {n for n in nl.nets["STOP_TXD"] if chk.base_type(nl.pintype[n]) in chk.DRIVER_TYPES}
    assert drivers == {(one(nl, "wl-xarcade:CP2105"), str(chk.PARAMS["cp2105"]["pins_qfn24"]["TXD_ECI"]))}


def test_no_path_from_mcu_to_the_reward_led_bypassing_buffer(nl, mcu_nets, dose):
    """Spec s6.5, rulings R19, R81: the dose drive is off by default, and only the
    74AHCT1G126 can turn the reward LED on. Walk from every MCU net, crossing ICs input-to-
    output and gates to channels: with the buffer in the graph the LED's switched node is
    reached THROUGH it (so the walk is not vacuous); with the buffer removed, nothing else
    reaches it."""
    buf, pins, led = dose
    seen, trace = chk.reachable(nl, mcu_nets, cuts=RAILS, mode="signal")
    assert led in seen, "the walk no longer reaches the reward LED at all: graph broken?"
    hops = chk.path(trace, led)
    assert any(ref == buf for _, ref, _, _ in hops), chk.format_path(trace, led)
    seen, trace = chk.reachable(nl, mcu_nets, cuts=RAILS, mode="signal", exclude={buf})
    assert led not in seen, (
        "an MCU pin reaches the reward LED without the 74AHCT1G126:\n"
        + chk.format_path(trace, led))


def test_no_copper_and_passives_path_from_any_mcu_pin_to_the_reward_led(nl, mcu_nets, dose):
    _, _, led = dose
    seen, trace = chk.reachable(nl, mcu_nets, cuts=RAILS, mode="passive")
    assert led not in seen, chk.format_path(trace, led)


def test_the_led_is_switched_only_by_the_fet_whose_gate_only_the_buffer_drives(nl, dose):
    """Back from the LED's switched node through passives (rails cut): the LED, its 43 Ohm
    and +5V_FIB, whose one driver is the regulator. The FET on the node has its gate on
    DOSE_5V, and the one thing that drives DOSE_5V is the buffer's Y."""
    buf, pins, led = dose
    seen, _ = chk.reachable(nl, [led], cuts=RAILS, mode="passive")
    assert seen == {led, "FIB_LED_A", "+5V_FIB"}
    reg = one(nl, "wl-xarcade:TPS7B8150DRV")
    drivers = {(r, p) for n in seen for r, p in nl.nets[n]
               if chk.base_type(nl.pintype[(r, p)]) in chk.DRIVER_TYPES}
    assert drivers == {(reg, _REG_PIN["OUT"])}
    (q,) = [r for r, _ in nl.nets[led] if nl.comps[r][1] == "wl-xarcade:AO3400A"]
    assert nl.net_of(q, _FET_PIN["D"]) == led and nl.net_of(q, _FET_PIN["S"]) == "GND"
    assert nl.net_of(q, _FET_PIN["G"]) == "DOSE_5V"
    gate_drivers = {(r, p) for r, p in nl.nets["DOSE_5V"]
                    if chk.base_type(nl.pintype[(r, p)]) in chk.DRIVER_TYPES}
    assert gate_drivers == {(buf, pins["Y"])}
    assert nl.net_of(buf, pins["Y"]) == "DOSE_5V"


# The dose path's nets, every node by role. Any part added to one (a FET channel, a resistor
# from another sheet, a test point) fails here whatever the walk makes of it.
_TX_PART = ("wl-xarcade:HFBR-1414TZ", "HFBR-1414TZ")
_Q = ("wl-xarcade:AO3400A", "AO3400A")
DOSE_NETS = {
    "DOSE_5V": [("74xGxx:74AHCT1G126", "SN74AHCT1G126DBVR", "4"),        # Y
                ("74xGxx:74LVC1G17", "SN74LVC1G17DBVR", "2"),            # RWD_CMD tap, A
                ("Device:R", "4.7k", "*"),                               # R32, the gate pull-down (R126)
                (*_Q, _FET_PIN["G"]),                                    # the reward LED's FET
                ("Connector:TestPoint", "DOSE_5V", "1")],                # the bench's pad (R130)
    "FIB_LED_K": [*[(*_TX_PART, n) for n in _TX["cathode"]], (*_Q, _FET_PIN["D"])],
    "FIB_LED_A": [*[(*_TX_PART, n) for n in _TX["anode"]], ("Device:R", "43 1% 1W", "*")],
}


@pytest.mark.parametrize("net", sorted(DOSE_NETS))
def test_dose_path_nets_hold_exactly_these_parts(nl, net):
    assert chk.net_roles(nl, net) == sorted(DOSE_NETS[net])


def test_the_walk_refuses_a_fet_gated_from_an_mcu_pin_onto_the_reward_led(nl, mcu_nets, dose):
    """NEGATIVE CONTROL (Task 12 fix round 1): a FET with its gate on LIGHT_A and its
    channel between the LED's switched node and GND lights the LED without the buffer. The
    signal walk crosses gate to channel, so it sees it."""
    buf, _, led = dose
    extra = {"Q_INJECTED": {"1": ("LIGHT_A", "input"), "2": ("GND", "passive"),
                            "3": (led, "passive")}}
    seen, _ = chk.reachable(nl, mcu_nets, cuts=RAILS, mode="signal", exclude={buf},
                            extra=extra)
    assert led in seen


def test_the_walk_refuses_a_resistor_from_an_mcu_pin_to_the_reward_led(nl, mcu_nets, dose):
    """NEGATIVE CONTROL, committed: put a resistor from an MCU net (LIGHT_A) onto the LED's
    switched node and confirm the bypass check sees it."""
    buf, _, led = dose
    extra = {"R_INJECTED": {"1": "LIGHT_A", "2": led}}
    seen, _ = chk.reachable(nl, mcu_nets, cuts=RAILS, mode="signal", exclude={buf},
                            extra=extra)
    assert led in seen
    seen, _ = chk.reachable(nl, mcu_nets, cuts=RAILS, mode="passive", extra=extra)
    assert led in seen


# --- default-state pulls ------------------------------------------------------------

# net -> (pull-downs to GND, pull-ups to a net that is HIGH at power-up: +3V3, +5V, FM_5V,
# VBUS_HOST), as sorted value lists. A pull is any resistor from the net, or from a net joined
# to it by a series resistor of <= 100 Ohm (the 33 Ohm code-bus resistors, the 100 Ohm
# light-gate resistors), to one of those: the union across all five sheets, so a pull added
# on another sheet is an opposing pull here. A pull behind a larger resistor (net -> 1k ->
# x -> 4.7k -> +3V3) is not a "pull" to pulls(); PULLED_NODES below catches it.
PULLS = {
    "STROBE": (["10k"], []),            # ruling R30, at the Pi side of the 33 Ohm
    "DOSE_OE": (["10k"], []),           # ruling R19
    "DOSE_MCU": (["10k"], []),
    "ADC_SYNC_RST_N": (["10k"], []),    # ruling R33
    "ADC_CS_N": ([], ["4.7k"]),
    "LICK_MOD": (["100k"], []),         # R129: the lick sensor's lamp stays dark by itself
    "LIGHT_R_GATE": (["10k"], []),
    "LIGHT_G_GATE": (["10k"], []),
    "LIGHT_A_GATE": (["10k"], []),
    "VBUS_SENSE": (["68k"], ["47k"]),   # the divider: 68k to GND, 47k to VBUS_HOST
    "DOSE_5V": (["4.7k"], []),          # R32, the reward LED's gate (R126)
    "WITNESS": ([], ["47k"]),          # U6's output: an open joint or a dead +3V3 reads HIGH (R127, R134)
    "MCU_RUN": ([], ["10k"]),           # to the module's own 3.3 V (R128)
    "WITNESS_IN": ([], ["680 1%"]),     # the witness receiver's pull-up (contract s2.2)
    "STOP_GATE": (["4.7k"], []),        # the stop light's gate, as R32 (R125)
    "STOP_AWAKE": (["10k"], []),        # U19's SUSPEND: a dead, sleeping or open one is dark (R132)
    "STOP_TXD": ([], ["10k"]),          # U19's TXD floats in reset: HIGH, dark (R125)
    "STATUS_RX": ([], ["1.5k 1%"]),     # the status receiver's pull-up, to U19's own supply (R124)
}

_MCU_PAD = {int(g): p for g, p in chk.PARAMS["pga2350"]["gpio_pads"].items()}
_GPIO = {net: g for g, net in gen_carrier_pi_mcu.MCU_GPIO_NETS.items()}


def _mcu(net):
    return ("wl-xarcade:PGA2350", "PGA2350", _MCU_PAD[_GPIO[net]])


_PI = ("Connector:Raspberry_Pi_4", "RPi5_GPIO_2x20")
_GATE = ("wl-xarcade:AO3400A", "AO3400A", str(chk.PARAMS["ao3400a"]["pins"]["G"]))
_R = lambda v: ("Device:R", v, "*")  # noqa: E731

# Every net of each pulled DC node, every node by role (Task 12 fix round 1). An added
# resistor of any value, a part on another sheet, or a pull hidden behind a series resistor
# changes one of these lists.
PULLED_NODES = {
    "STROBE": {"STROBE": [(*_PI, str(chk.PARAMS["rpi_header"]["gpio_pins"]["16"])),
                          _R("10k"), _R("33")],
               "STROBE_MCU": [_R("33"), _mcu("STROBE")]},
    "DOSE_OE": {"DOSE_OE": [("74xGxx:74AHCT1G126", "SN74AHCT1G126DBVR", "1"), _R("10k"),
                            _mcu("DOSE_OE")]},
    "DOSE_MCU": {"DOSE_MCU": [("74xGxx:74AHCT1G126", "SN74AHCT1G126DBVR", "2"), _R("10k"),
                              _mcu("DOSE_MCU")]},
    "ADC_SYNC_RST_N": {"ADC_SYNC_RST_N": [_R("10k"),
                                          ("wl-xarcade:ADS131M02", "ADS131M02IPWR", "11"),
                                          _mcu("ADC_SYNC_RST_N")]},
    "ADC_CS_N": {"ADC_CS_N": [_R("4.7k"), ("wl-xarcade:ADS131M02", "ADS131M02IPWR", "12"),
                              _mcu("ADC_CS_N")]},
    "LICK_MOD": {"LICK_MOD": [_R("330"), _R("100k"), ("Device:D_TVS", "CDSOD323-T08LC", "1"),
                              ("Connector_Generic:Conn_01x08", "FRONT MODULE (to 1556854)", "4")]},
    **{f"LIGHT_{c}_GATE": {f"LIGHT_{c}_GATE": [_R("100"), _R("10k"), _GATE],
                           f"LIGHT_{c}": [_R("100"), _mcu(f"LIGHT_{c}")]} for c in "RGA"},
    "VBUS_SENSE": {"VBUS_SENSE": [_R("47k"), _R("68k"), _mcu("VBUS_SENSE")]},
    "DOSE_5V": {"DOSE_5V": DOSE_NETS["DOSE_5V"]},
    "WITNESS": {"WITNESS": [("74xGxx:74LVC1G17", "SN74LVC1G17DBVR", "4"), _R("47k"),
                            (*_PI, str(chk.PARAMS["rpi_header"]["gpio_pins"]["23"])),
                            _mcu("WITNESS")]},
    "MCU_RUN": {"MCU_RUN": [("wl-xarcade:PGA2350", "PGA2350", chk.PARAMS["pga2350"]["pads"]["RUN"]),
                            ("Switch:SW_Push", "RUN", "1"), _R("10k"), ("Device:C", "100nF X7R", "*")]},
    "WITNESS_IN": {"WITNESS_IN": [
        ("wl-xarcade:HFBR-2412TZ", "HFBR-2412TZ", str(chk.PARAMS["hfbr_2412tz"]["pins"]["data"])),
        _R("680 1%"), ("74xGxx:74LVC1G17", "SN74LVC1G17DBVR", "2"),
        ("Connector:TestPoint", "WITNESS_IN", "1")]},
    "STOP_GATE": {"STOP_GATE": [("74xGxx:74LVC1G97", "SN74LVC1G97DBVR", "4"), _R("4.7k"), _GATE]},
    "STOP_TXD": {"STOP_TXD": [("74xGxx:74LVC1G97", "SN74LVC1G97DBVR", "6"), _R("10k"),
                              ("wl-xarcade:CP2105", "CP2105-F01-GM",
                               str(chk.PARAMS["cp2105"]["pins_qfn24"]["TXD_ECI"]))]},
    "STOP_AWAKE": {"STOP_AWAKE": [("74xGxx:74LVC1G97", "SN74LVC1G97DBVR", "1"), _R("10k"),
                                  ("wl-xarcade:CP2105", "CP2105-F01-GM",
                                   str(chk.PARAMS["cp2105"]["pins_qfn24"]["SUSPEND_ECI"]))]},
    "STATUS_RX": {"STATUS_RX": [
        ("wl-xarcade:HFBR-2412TZ", "HFBR-2412TZ", str(chk.PARAMS["hfbr_2412tz"]["pins"]["data"])),
        _R("1.5k 1%"), ("74xGxx:74LVC1G17", "SN74LVC1G17DBVR", "2")]},
}
assert set(PULLED_NODES) == set(PULLS)


@pytest.mark.parametrize("net", sorted(PULLED_NODES))
def test_each_pulled_node_holds_exactly_these_parts(nl, net):
    want = PULLED_NODES[net]
    assert chk.dc_node(nl, net) == set(want)
    for n, roles in want.items():
        assert chk.net_roles(nl, n) == sorted(roles), n


def test_a_pull_behind_a_1k_is_caught_by_the_membership_check(nl):
    """NEGATIVE CONTROL (Task 12 fix round 1): STROBE -> 1k -> X -> 4.7k -> +3V3 holds STROBE
    near 2.1 V. pulls() does not count it (it is behind more than 100 Ohm); the exact
    membership of STROBE does."""
    nets = dict(nl.nets)
    nets["STROBE"] = nets["STROBE"] | {("R_A", "1")}
    nets["X"] = frozenset({("R_A", "2"), ("R_B", "1")})
    nets["+3V3"] = nets["+3V3"] | {("R_B", "2")}
    bad = dataclasses.replace(nl, nets=nets, comps={**nl.comps, "R_A": ("1k", "Device:R"),
                                                    "R_B": ("4.7k", "Device:R")})
    assert chk.pulls(bad, "STROBE") == chk.pulls(nl, "STROBE")     # invisible to pulls()
    assert chk.net_roles(bad, "STROBE") != sorted(PULLED_NODES["STROBE"]["STROBE"])


@pytest.mark.parametrize("net", sorted(PULLS))
def test_default_state_pulls_are_exactly_these(nl, net):
    down, up = chk.pulls(nl, net)
    assert (sorted(v for _, v in down), sorted(v for _, v in up)) == PULLS[net], (down, up)


def test_an_opposing_pull_on_another_sheet_or_behind_a_series_resistor_is_seen(nl):
    """NEGATIVE CONTROL: add a 4.7k from STROBE_MCU (the MCU side of STROBE's 33 Ohm) to
    +3V3, as a careless edit on another sheet might, and pulls() must report it on STROBE."""
    nets = dict(nl.nets)
    nets["STROBE_MCU"] = nets["STROBE_MCU"] | {("R_INJECTED", "1")}
    nets["+3V3"] = nets["+3V3"] | {("R_INJECTED", "2")}
    bad = dataclasses.replace(nl, nets=nets,
                              comps={**nl.comps, "R_INJECTED": ("4.7k", "Device:R")})
    down, up = chk.pulls(bad, "STROBE")
    assert [v for _, v in up] == ["4.7k"] and [v for _, v in down] == ["10k"]


def test_strobe_pull_down_is_on_the_pi_side_of_its_33_ohm(nl):
    pi = one(nl, "Connector:Raspberry_Pi_4")
    (down,), _ = chk.pulls(nl, "STROBE")
    ref, _ = down
    assert any((ref, p) in nl.nets["STROBE"] for p in "12")
    assert (pi, str(chk.PARAMS["rpi_header"]["gpio_pins"]["16"])) in nl.nets["STROBE"]
    assert not any(r == ref for r, _ in nl.nets["STROBE_MCU"])


def test_vbus_sense_is_the_divider_only(nl):
    """47k from VBUS_HOST, 68k to GND, the MCU pad, and nothing else (ruling R34).
    (PULLED_NODES pins the same membership by role.)"""
    parts = sorted((nl.comps[r][0], nl.comps[r][1]) for r, _ in nl.nets["VBUS_SENSE"])
    assert parts == [("47k", "Device:R"), ("68k", "Device:R"), ("PGA2350", "wl-xarcade:PGA2350")]
    (top,) = [r for r, _ in nl.nets["VBUS_SENSE"] if nl.comps[r][0] == "47k"]
    assert {nl.net_of(top, "1"), nl.net_of(top, "2")} == {"VBUS_HOST", "VBUS_SENSE"}


# --- rails --------------------------------------------------------------------------

def high_voltage_nets(nl):
    """Everything that can sit above +5V: the +12V domain, and the camera's LED side
    (driven from the camera, 2.9-24 V; ruling R26)."""
    v12, _ = chk.reachable(nl, ["+12V"], cuts={"GND"}, mode="passive")
    return v12 | {"CAM_IN_P", "CAM_IN_N", "CAM_LED_A"}


def fibre_regulator_on_12v(nl):
    """The fibre revision's one consumer of +12V (owner-approved, carrier-fibre spec s2.4,
    R82): the +5V_FIB regulator's IN and EN, and its input capacitor, as {(ref, pin)}."""
    reg = one(nl, "wl-xarcade:TPS7B8150DRV")
    (cin,) = [r for r, _ in nl.nets["+12V"]
              if nl.sheet_of[r] == "fibre.kicad_sch" and nl.comps[r][1] == "Device:C"]
    (cin_pin,) = [p for r, p in nl.nets["+12V"] if r == cin]
    return {(reg, _REG_PIN["IN"]), (reg, _REG_PIN["EN"]), (cin, cin_pin)}


def test_plus_12v_reaches_only_the_input_chain_and_the_light(nl):
    seen, _ = chk.reachable(nl, ["+12V"], cuts={"GND"}, mode="passive")
    assert seen == {"VIN_12V_RAW", "VIN_12V_FUSED", "+12V",
                    "LIGHT_R_SINK", "LIGHT_G_SINK", "LIGHT_A_SINK"}
    fib = fibre_regulator_on_12v(nl)
    assert {rp for rp in nl.nets["+12V"] if nl.sheet_of[rp[0]] == "fibre.kicad_sch"} == fib
    fib_refs = {r for r, _ in fib}
    parts = {r for n in seen for r, _ in nl.nets[n]} - fib_refs
    assert {nl.sheet_of[r] for r in parts} == {"power_light.kicad_sch"}
    kinds = {nl.comps[r][1] for r in parts}
    assert kinds == {"Connector_Generic:Conn_01x02", "Device:Polyfuse", "Device:D_Schottky",
                     "Device:C", "Connector_Generic:Conn_01x04", "wl-xarcade:AO3400A"}
    # No IC is powered from it, so nothing can carry it on as a logic level. That holds for
    # the regulator too: its IN is typed passive (R83) and EN is an input, so this also pins
    # R83's retype.
    assert not any(chk.base_type(nl.pintype[(r, p)]) == "power_in"
                   for n in seen for r, p in nl.nets[n])


@pytest.mark.parametrize("value_prefix", ["FRONT MODULE", "PHOTODIODE"])
def test_nothing_above_5v_reaches_a_front_module_connector(nl, value_prefix):
    """The M12 (lick module) and the photodiode XLR carry nothing above +5V (spec s5.2,
    rulings R41, R44). Walk from each connector's nets through passives; the <= 5 V rails
    are cuts (reaching them is allowed), GND too."""
    j = one(nl, "Connector_Generic:Conn_01x08" if value_prefix == "FRONT MODULE"
            else "Connector_Generic:Conn_01x03", value_prefix)
    seeds = sorted({n for n, nodes in nl.nets.items()
                    if any(r == j for r, _ in nodes) and not chk.unconnected(n)})
    seen, trace = chk.reachable(nl, seeds, cuts={"GND", "+3V3", "+5V"}, mode="passive")
    bad = seen & high_voltage_nets(nl)
    assert not bad, "\n".join(chk.format_path(trace, b) for b in bad)
    assert not ({"+12V", "VBUS_HOST"} & set(seeds))


def test_vbus_host_never_joins_plus_5v(nl):
    seen, _ = chk.reachable(nl, ["VBUS_HOST"], cuts={"GND"}, mode="passive")
    assert seen == {"VBUS_HOST", "VBUS_SENSE"}
    seen, _ = chk.reachable(nl, ["+5V"], cuts={"GND", "+3V3"}, mode="passive")
    assert "VBUS_HOST" not in seen


def test_plus_12v_never_joins_a_logic_rail(nl):
    seen, _ = chk.reachable(nl, ["+12V"], cuts={"GND"}, mode="passive")
    assert not (seen & {"+5V", "+3V3", "VBUS_HOST", "FM_5V"})


def power_outs(nl, net):
    return sorted((r, p) for r, p in nl.nets[net]
                  if chk.base_type(nl.pintype[(r, p)]) == "power_out")


def test_plus_3v3_has_exactly_one_power_out_the_ldo(nl):
    ((ref, _),) = power_outs(nl, "+3V3")
    assert nl.comps[ref][1] == "Regulator_Linear:AP2112K-3.3"


@pytest.mark.parametrize("net", ["+5V", "GND"])
def test_plus_5v_and_gnd_are_driven_by_the_pi_header(nl, net):
    ((ref, _),) = power_outs(nl, net)
    assert nl.comps[ref][1] == "Connector:Raspberry_Pi_4"


def test_no_power_flags_or_power_symbols_anywhere():
    """Rails are global labels driven by real power_out pins; a PWR_FLAG would be a second
    driver that hides a missing one."""
    for sheet in sorted(SHEETS.glob("*.kicad_sch")):
        assert '(lib_id "power:' not in sheet.read_text(), sheet.name


def test_every_power_out_on_the_board_is_one_of_these(nl):
    """No other rail has a driver: +12V comes from a connector (passive), and the Pi's own
    3V3 output is left open. The module's feeds two pull-ups, RUN's and WITNESS's (R128, R134). The fibre revision adds +5V_FIB (R82), whose
    one driver is its regulator, and board revision 2 +3V45_USB, which U19 makes for itself (R124)."""
    driven = {n for n in nl.nets if power_outs(nl, n) and not chk.unconnected(n)}
    assert driven == {"+5V", "GND", "+3V3", "+5V_FIB", "+3V45_USB"}
    assert {nl.comps[r][1] for r, _ in nl.nets["MCU_3V3"]} == {"wl-xarcade:PGA2350", "Device:R"}
    assert len(nl.nets["MCU_3V3"]) == 3
    ((ref, _),) = power_outs(nl, "+5V_FIB")
    assert nl.comps[ref][1] == "wl-xarcade:TPS7B8150DRV"


# --- isolation ----------------------------------------------------------------------

# The photodiode input (ruling R49): PD_K holds the connector's pin, its ESD321 and the 1 kOhm;
# PD_INN, the OPA376's IN-, holds the 1 kOhm, Rf and Cf. A part added on the connector side of
# the resistor, or a second path into IN-, changes one of these lists.
_OPA_PINS = {k: str(v) for k, v in chk.PARAMS["opa376"]["pins_dbv"].items()}
_ESD321_PINS = {k: str(v) for k, v in chk.PARAMS["esd321"]["pins_dya"].items()}
PD_NETS = {
    "PD_K": [("Connector_Generic:Conn_01x03", "PHOTODIODE (to NC3FD-LX-BAG)", "2"),
             ("Device:D_TVS", "ESD321DYAR", _ESD321_PINS["IO"]), _R("1k")],
    "PD_INN": [_R("1k"), _R("200k"), ("Device:C", "22pF C0G 1%", "*"),
               ("Amplifier_Operational:OPA376xxDBV", "OPA376AIDBVR", _OPA_PINS["INN"])],
}


@pytest.mark.parametrize("net", sorted(PD_NETS))
def test_photodiode_input_nets_hold_exactly_these_parts(nl, net):
    assert chk.net_roles(nl, net) == sorted(PD_NETS[net])


# The camera's three LED-side nets, every node by role (Task 12 fix round 1): an IC input
# with its supply on GND, or anything else added here, breaks the isolation whatever the
# walk makes of it.
_TLP_PINS = {k: str(v) for k, v in chk.PARAMS["tlp291"]["pins"].items()}
_B54 = {k: str(v) for k, v in chk.PARAMS["bat54s"]["pins_sot23_bat54"].items()}
_CAMJ = ("Connector_Generic:Conn_01x02", "CAMERA EXPOSURE IN (LED only)")
CAMERA_NETS = {
    "CAM_IN_P": [(*_CAMJ, "1"), _R("1k 1% 1W"), ("Device:D_TVS", "CDSOD323-T24LC", "1")],
    "CAM_IN_N": [(*_CAMJ, "2"), _R("4.7k"), ("Diode:BAT54W", "BAT54-7-F", _B54["A"]),
                 ("Device:D_TVS", "CDSOD323-T24LC", "2"),             # R46, across the pair
                 ("Isolator:TLP291", "TLP291(GB-TP,SE", _TLP_PINS["CATHODE"])],
    "CAM_LED_A": [_R("1k 1% 1W"), _R("4.7k"), ("Diode:BAT54W", "BAT54-7-F", _B54["K"]),
                  ("Isolator:TLP291", "TLP291(GB-TP,SE", _TLP_PINS["ANODE"])],
}


@pytest.mark.parametrize("net", sorted(CAMERA_NETS))
def test_camera_nets_hold_exactly_these_parts(nl, net):
    assert chk.net_roles(nl, net) == sorted(CAMERA_NETS[net])


def test_camera_connector_has_no_galvanic_path_to_gnd(nl):
    """Rulings R22, R26: the camera input is isolated. Walk from the camera connector's
    nets through passives, diodes and the TLP291's LED side, with NO cuts: the walk must
    stay on the three LED-side nets."""
    j = one(nl, "Connector_Generic:Conn_01x02", "CAMERA")
    seeds = sorted({nl.net_of(j, "1"), nl.net_of(j, "2")})
    seen, trace = chk.reachable(nl, seeds, cuts=set(), mode="passive")
    assert seen == {"CAM_IN_P", "CAM_IN_N", "CAM_LED_A"}, sorted(seen)
    assert "GND" not in seen


def test_the_isolation_walk_would_see_a_bridge_across_the_opto(nl):
    """NEGATIVE CONTROL: the same walk with the TLP291 treated as one passive lump (as its
    KiCad symbol types it) runs straight to GND. So the group split is what the isolation
    test rests on, and the split is right only if pins 1-2 and 3-4 are the two sides."""
    opto = one(nl, "Isolator:TLP291")
    p = chk.PARAMS["tlp291"]["pins"]
    assert {nl.net_of(opto, str(p["EMITTER"])), nl.net_of(opto, str(p["COLLECTOR"]))} \
        == {"GND", "CAM_C"}
    seen, _ = chk.reachable(nl, ["CAM_IN_P", "CAM_IN_N"], cuts=set(), mode="passive",
                            groups={})
    assert "GND" in seen


# --- every label joins something ----------------------------------------------------

# Nets allowed a single node: test points and the like. None on this board yet.
SINGLE_NODE_EXCEPTIONS: frozenset[str] = frozenset()


def test_every_global_label_on_every_sheet_joins_at_least_two_nodes(nl):
    for sheet in sorted(SHEETS.glob("*.kicad_sch")):
        for name in sorted(label_names(sheet.read_text())):
            if name in SINGLE_NODE_EXCEPTIONS:
                continue
            assert len(nl.nets.get(name, ())) >= 2, f"{sheet.name}: {name} joins nothing"


def test_no_named_net_has_a_single_node(nl):
    lonely = sorted(n for n, nodes in nl.nets.items()
                    if len(nodes) < 2 and not chk.unconnected(n)
                    and n not in SINGLE_NODE_EXCEPTIONS)
    assert not lonely, lonely


def test_unconnected_nets_are_single_pins_kicad_named(nl):
    """The converse: every net KiCad names 'unconnected-(...)' is one pin, or one stacked
    pin group of one part (the Pi's two 3V3 pins), carrying a no-connect flag."""
    for n, nodes in nl.nets.items():
        if chk.unconnected(n):
            assert len({r for r, _ in nodes}) == 1, (n, nodes)
            assert re.match(r"unconnected-\(", n)
