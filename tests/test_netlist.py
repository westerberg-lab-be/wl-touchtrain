"""Plan Task 12: the carrier's whole-board netlist contract.

The sheet tests (test_sheet_*.py) each check one sheet's circuit. This file checks what no
single sheet can: properties of the union of all five, read from KiCad's own netlist of the
root schematic (carrier_netlist.py).

THE WALK (check_carrier_netlist.reachable), adapted from wl-juicer's tests/test_netlist.py:

  * A part whose pins are all passive (R, C, diode, fuse, connector, switch) is crossed
    between any two of its pins. Two parts are split into galvanic groups instead, because
    their symbols type every pin passive and would otherwise lie: the TLP291 (LED side
    1-2, transistor side 3-4: no path between them) and the AO3400A (drain-source is a
    channel, crossed; the gate is not).
  * mode "passive": an IC is never crossed. That is "a copper-and-passives path", the
    question for rails, isolation and the dose BNC.
  * mode "signal": an IC is crossed from an input pin to the output pins of the same unit
    (wl-juicer's model), never input to input, never output back to input. That is "can a
    pin's level propagate there", the question for "no path bypasses the buffer".
  * Rails are cuts: every part on the board shares them, so a walk that crossed them would
    reach everything and prove nothing. Each test names its own cuts, and never cuts the
    net whose reach it is asking about.
"""
import dataclasses
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "hardware" / "gen"))
sys.path.insert(0, str(REPO / "tests"))

import check_carrier_netlist as chk  # noqa: E402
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
    return one(nl, "wl-touchtrain:PGA2350")


@pytest.fixture(scope="module")
def mcu_nets(nl, mcu):
    return sorted({n for n, nodes in nl.nets.items()
                   if any(r == mcu for r, _ in nodes) and not chk.unconnected(n)})


# --- the committed netlist is the schematic's ---------------------------------------

def test_committed_carrier_net_is_fresh(tmp_path):
    """hardware/carrier/carrier.net is what Task 13 reads. Exported fresh from the
    schematic here and compared, so a schematic change without a re-export fails."""
    fresh = export_netlist(tmp_path / "carrier.net")
    assert COMMITTED_NET.is_file(), "run: kicad-cli sch export netlist ... -o carrier.net"
    assert chk.normalised_netlist(COMMITTED_NET.read_text()) == \
        chk.normalised_netlist(fresh.read_text()), "carrier.net is stale: re-export it"


# --- the dose path ------------------------------------------------------------------

@pytest.fixture(scope="module")
def dose(nl):
    buf = one(nl, "74xGxx:74AHCT1G126")
    bnc = one(nl, "Connector:Conn_Coaxial", "DOSE OUT")
    pins = {k: str(v) for k, v in chk.PARAMS["sn74ahct1g126"]["pins_dbv"].items()}
    centre = nl.net_of(bnc, "1")
    assert centre == "DOSE_BNC"
    return buf, pins, centre


def test_no_path_from_mcu_to_dose_bnc_bypassing_buffer(nl, mcu_nets, dose):
    """Spec s6.5, ruling R19: the dose drive is off by default, and only the 74AHCT1G126
    can put a level on the dose BNC. Walk from every MCU net, crossing ICs input-to-output:
    with the buffer in the graph the BNC is reached THROUGH it (so the walk is not
    vacuous); with the buffer removed, nothing else reaches it."""
    buf, pins, centre = dose
    seen, trace = chk.reachable(nl, mcu_nets, cuts=RAILS, mode="signal")
    assert centre in seen, "the walk no longer reaches the dose BNC at all: graph broken?"
    hops = chk.path(trace, centre)
    assert any(ref == buf for _, ref, _, _ in hops), chk.format_path(trace, centre)
    seen, trace = chk.reachable(nl, mcu_nets, cuts=RAILS, mode="signal", exclude={buf})
    assert centre not in seen, (
        "an MCU pin reaches the dose BNC without the 74AHCT1G126:\n"
        + chk.format_path(trace, centre))


def test_no_copper_and_passives_path_from_any_mcu_pin_to_dose_bnc(nl, mcu_nets, dose):
    _, _, centre = dose
    seen, trace = chk.reachable(nl, mcu_nets, cuts=RAILS, mode="passive")
    assert centre not in seen, chk.format_path(trace, centre)


def test_the_only_route_to_dose_bnc_is_the_buffers_y_and_the_100_ohm(nl, dose):
    """Back from the BNC centre through passives (rails cut): the 100 Ohm to DOSE_5V and
    nowhere else, and the one thing that drives either net is the buffer's Y."""
    buf, pins, centre = dose
    seen, _ = chk.reachable(nl, [centre], cuts=RAILS, mode="passive")
    assert seen == {centre, "DOSE_5V"}
    (series,) = [r for r, _ in nl.nets[centre] if (r, "1") in nl.nets["DOSE_5V"]
                 or (r, "2") in nl.nets["DOSE_5V"]]
    assert nl.comps[series] == ("100", "Device:R")
    drivers = {(r, p) for n in seen for r, p in nl.nets[n]
               if chk.base_type(nl.pintype[(r, p)]) in chk.DRIVER_TYPES}
    assert drivers == {(buf, pins["Y"])}
    assert nl.net_of(buf, pins["Y"]) == "DOSE_5V"


def test_the_walk_refuses_a_resistor_from_an_mcu_pin_to_the_dose_bnc(nl, mcu_nets, dose):
    """NEGATIVE CONTROL, committed: put a resistor from an MCU net (LIGHT_A) onto the dose
    BNC and confirm the bypass check sees it."""
    buf, _, centre = dose
    extra = {"R_INJECTED": {"1": "LIGHT_A", "2": centre}}
    seen, _ = chk.reachable(nl, mcu_nets, cuts=RAILS, mode="signal", exclude={buf},
                            extra=extra)
    assert centre in seen
    seen, _ = chk.reachable(nl, mcu_nets, cuts=RAILS, mode="passive", extra=extra)
    assert centre in seen


# --- default-state pulls ------------------------------------------------------------

# net -> (pull-downs to GND, pull-ups to +3V3 or +5V), as sorted value lists. A pull is any
# resistor from the net, or from a net joined to it by a series resistor of <= 100 Ohm (the
# 33 Ohm code-bus resistors, the 100 Ohm light-gate resistors), to a rail: the union across
# all five sheets, so a pull added on another sheet is an opposing pull here.
PULLS = {
    "STROBE": (["10k"], []),            # ruling R30, at the Pi side of the 33 Ohm
    "DOSE_OE": (["10k"], []),           # ruling R19
    "DOSE_MCU": (["10k"], []),
    "ADC_SYNC_RST_N": (["10k"], []),    # ruling R33
    "ADC_CS_N": ([], ["4.7k"]),
    "LC_CS_N": ([], ["4.7k"]),
    "LIGHT_R_GATE": (["10k"], []),
    "LIGHT_G_GATE": (["10k"], []),
    "LIGHT_A_GATE": (["10k"], []),
    "VBUS_SENSE": (["68k"], []),        # the divider's bottom; its top is to VBUS_HOST
}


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
    """47k from VBUS_HOST, 68k to GND, the MCU pad, and nothing else (ruling R34)."""
    parts = sorted((nl.comps[r][0], nl.comps[r][1]) for r, _ in nl.nets["VBUS_SENSE"])
    assert parts == [("47k", "Device:R"), ("68k", "Device:R"), ("PGA2350", "wl-touchtrain:PGA2350")]
    (top,) = [r for r, _ in nl.nets["VBUS_SENSE"] if nl.comps[r][0] == "47k"]
    assert {nl.net_of(top, "1"), nl.net_of(top, "2")} == {"VBUS_HOST", "VBUS_SENSE"}


# --- rails --------------------------------------------------------------------------

def high_voltage_nets(nl):
    """Everything that can sit above +5V: the +12V domain, and the camera's LED side
    (driven from the camera, 2.9-24 V; ruling R26)."""
    v12, _ = chk.reachable(nl, ["+12V"], cuts={"GND"}, mode="passive")
    return v12 | {"CAM_IN_P", "CAM_IN_N", "CAM_LED_A"}


def test_plus_12v_reaches_only_the_input_chain_and_the_light(nl):
    seen, _ = chk.reachable(nl, ["+12V"], cuts={"GND"}, mode="passive")
    assert seen == {"VIN_12V_RAW", "VIN_12V_FUSED", "+12V",
                    "LIGHT_R_SINK", "LIGHT_G_SINK", "LIGHT_A_SINK"}
    parts = {r for n in seen for r, _ in nl.nets[n]}
    assert {nl.sheet_of[r] for r in parts} == {"power_light.kicad_sch"}
    kinds = {nl.comps[r][1] for r in parts}
    assert kinds == {"Connector_Generic:Conn_01x02", "Device:Polyfuse", "Device:D_Schottky",
                     "Device:C", "Connector_Generic:Conn_01x04", "wl-touchtrain:AO3400A"}
    # No IC is powered from it, so nothing can carry it on as a logic level.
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


def test_every_power_out_on_the_board_is_one_of_those_three(nl):
    """No other rail has a driver: +12V comes from a connector (passive), and the Pi's and
    the module's own 3V3 outputs are left open."""
    driven = {n for n in nl.nets if power_outs(nl, n) and not chk.unconnected(n)}
    assert driven == {"+5V", "GND", "+3V3"}


# --- isolation ----------------------------------------------------------------------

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
