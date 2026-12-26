"""The fibre sheet (hardware/gen/gen_carrier_fibre.py): +5V_FIB, the reward transmitter and the
witness receiver that replace J6 and J7 (carrier-fibre spec s2.1, s2.2, s2.4; rulings R77, R81,
R82), and the kiosk PC's USB port: the CP2105, the pump's status and its stop light (R79, R124,
R125).

Connectivity is KiCad's own netlist of the whole carrier (carrier_netlist.py). The part
numbers and pins are read from datasheet-params.toml, not from the generator.

The first test guards the revision itself: every part it keeps has the reference, value and
pin nets it had before (tests/data/carrier-refs-before-fibre.json, frozen from carrier.net at
4e3acd1), because the board, the tests and the documents name parts by reference.
"""
import json
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "hardware" / "gen"))
sys.path.insert(0, str(REPO / "tests"))

from carrier_netlist import netlist  # noqa: E402

P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
D = P["design"]
REG = P["tps7b8150"]
TX_PINS, RX_PINS, FET = P["hfbr_1414tz"]["pins"], P["hfbr_2412tz"]["pins"], P["ao3400a"]["pins"]
AHCT = {k: str(v) for k, v in P["sn74ahct1g126"]["pins_dbv"].items()}
LVC = {k: str(v) for k, v in P["sn74lvc1g17"]["pins_dbv"].items()}
SHEET = "fibre.kicad_sch"

FROZEN = json.loads((REPO / "tests" / "data" / "carrier-refs-before-fibre.json").read_text())["parts"]
# The copper this revision removes (spec s2.1, s2.2): J6 and J7, their 100 Ohm (R31, R33), their
# ESD parts (D2, D3), the witness BAT54S (D4) and its 0.1 % pull-up (R34).
RETIRED = {"R31", "R33", "R34", "J6", "J7", "D2", "D3", "D4"}
# Board revision 2 removes the load cell and its converter (R123).
RETIRED |= {"R52", "U14", "C20", "C21", "C22", "NT1", "NT2", "J13", "R58", "R59",
            "C23", "C24", "C25", "C26"}
# R32 keeps its reference and moves from J6's centre to the gate node (R81). In board revision 2
# GPIO23 takes the lick sensor's flicker to J10 pin 4 and GPIO24 is free (R123, R129).
CHANGED = {("R32", "1"): "DOSE_5V", ("U1", "I5"): "LICK_MOD_MCU",
           ("U1", "J6"): "unconnected-(U1-GP24-PadJ6)", ("J10", "4"): "LICK_MOD",
           ("U1", "B4"): "MCU_3V3"}       # the RUN pull-up (R128)
VALUE_NOW = {"R32": "4.7k"}               # R126


def pins(v) -> list[str]:
    return [str(v)] if isinstance(v, int) else [str(n) for n in v]


@pytest.fixture(scope="module")
def nl():
    return netlist()


@pytest.fixture(scope="module")
def built():
    import gen_carrier_fibre as g
    return g.build()


@pytest.fixture(scope="module")
def refs(built):
    return built[1]


@pytest.fixture(scope="module")
def reward():
    import gen_carrier_reward as g
    return g.build()


def pin_nets(nl, ref: str) -> dict[str, str]:
    return {p: n for n, nodes in nl.nets.items() for r, p in nodes if r == ref}


def ohms(value: str) -> float:
    value = value.split()[0]
    mult = {"k": 1e3, "M": 1e6}
    return float(value[:-1]) * mult[value[-1]] if value[-1] in mult else float(value)


def across(nl, ref: str) -> set[str]:
    return {nl.net_of(ref, "1"), nl.net_of(ref, "2")}


# --- the revision keeps every other part as it was ------------------------------------

def test_every_surviving_part_keeps_its_value_and_pin_nets(nl):
    assert RETIRED <= set(FROZEN)
    assert FROZEN["R32"]["pins"]["1"] == "DOSE_BNC"      # the one pin that moves
    for ref, was in FROZEN.items():
        if ref in RETIRED:
            continue
        assert ref in nl.comps, f"{ref} is gone"
        assert nl.comps[ref][0] == VALUE_NOW.get(ref, was["value"]), (ref, nl.comps[ref][0], was["value"])
        # carrier.net spells "/" in a pin name as "{slash}"; the XML export does not.
        want = {p: CHANGED.get((ref, p), n.replace("{slash}", "/")) for p, n in was["pins"].items()}
        assert pin_nets(nl, ref) == want, ref


def test_reward_retires_the_copper_in_its_old_order(reward):
    s, _ = reward
    assert s.retired == ["R31", "J6", "D2", "J7", "D3", "R33", "D4", "R34"]


def test_no_retired_reference_is_in_the_netlist(nl):
    assert not (RETIRED & set(nl.comps)), sorted(RETIRED & set(nl.comps))


def test_dose_bnc_and_witness_bnc_nets_are_gone(nl):
    assert "DOSE_BNC" not in nl.nets and "WITNESS_BNC" not in nl.nets


# --- +5V_FIB ----------------------------------------------------------------------------

def test_fib_supply_is_the_regulator_from_12v_with_its_data_sheet_capacitors(nl, refs, built):
    """R82: TPS7B8150 from +12V (after J4's fuse and the series Schottky), EN tied to IN,
    the thermal pad on GND, DNC left open (SBVS370F Table 4-1)."""
    u = refs["REG5"]
    pd = REG["pins_drv"]
    assert nl.comps[u] == ("TPS7B8150QDRVRQ1", "wl-xarcade:TPS7B8150DRV")
    assert nl.net_of(u, str(pd["IN"])) == "+12V"
    assert nl.net_of(u, str(pd["EN"])) == "+12V"
    assert nl.net_of(u, str(pd["OUT"])) == "+5V_FIB"
    for p in pins(pd["GND"]) + ["7"]:                      # 7: the symbol's PAD, thermal_pad = GND
        assert nl.net_of(u, p) == "GND", p
    assert pd["thermal_pad"] == "GND"
    assert nl.net_of(u, str(pd["DNC"])).startswith("unconnected-")
    assert nl.pintype[(u, str(pd["OUT"]))] == "power_out"
    for key, rail, uf in (("REG5_CIN", "+12V", REG["cin_uf"]), ("REG5_COUT", "+5V_FIB", REG["cout_uf"])):
        c = refs[key]
        assert nl.comps[c][1] == "Device:C"
        assert nl.comps[c][0].startswith(f"{uf:g}uF"), (key, nl.comps[c][0])
        assert across(nl, c) == {rail, "GND"}, key
    assert REG["cout_uf_min"] <= REG["cout_uf"] <= REG["cout_uf_max"]
    assert built[0].sch.footprints[u] == "Package_SON:WSON-6-1EP_2x2mm_P0.65mm_EP1x1.6mm"


def test_fib_supply_holds_exactly_the_regulator_the_receiver_and_their_capacitors(nl, refs):
    """+5V_FIB: U15 OUT, the witness receiver's VCC, the LED resistor, and C28-C31 (the
    regulator's output capacitor, the transmitter's 10 uF and 100 nF, the receiver's 100 nF).
    Task 4 adds the status receiver (U18) and its capacitor (spec s2.3, approved); R130 a test pad."""
    def pin_on(ref):
        (p,) = [p for r, p in nl.nets["+5V_FIB"] if r == ref]
        return (ref, p)
    want = {(refs["REG5"], str(REG["pins_drv"]["OUT"])), (refs["WIT_RX"], str(RX_PINS["vcc"])),
            (refs["STAT_RX"], str(RX_PINS["vcc"])), ("TP2", "1"),
            *(pin_on(refs[k]) for k in ("TX_R", "REG5_COUT", "TX_C_BULK", "TX_C_HF", "WIT_RX_C",
                                        "STAT_RX_C"))}
    assert nl.nets["+5V_FIB"] == want
    assert {r for r, _ in want} == {"U15", "U17", "R60", "C28", "C29", "C30", "C31",
                                    refs["STAT_RX"], refs["STAT_RX_C"], "TP2"}


def test_fib_supply_has_one_driver_the_regulator(nl, refs):
    drivers = [(r, p) for r, p in nl.nets["+5V_FIB"] if nl.pintype[(r, p)].startswith("power_out")]
    assert drivers == [(refs["REG5"], str(REG["pins_drv"]["OUT"]))]


# --- the reward transmitter ---------------------------------------------------------------

def test_the_led_is_43_ohm_from_fib_supply_to_the_anode_and_the_fet_switches_the_cathode(
        nl, refs, built):
    r, tx, q = refs["TX_R"], refs["TX"], refs["TX_Q"]
    assert nl.comps[r] == ("43 1% 1W", "Device:R")
    assert ohms(nl.comps[r][0]) == D["fib_led_ohm"]
    assert across(nl, r) == {"+5V_FIB", "FIB_LED_A"}
    assert built[0].sch.footprints[r] == "Resistor_SMD:R_2512_6332Metric"   # >= 1 W (contract s2.1)
    assert nl.comps[tx] == ("HFBR-1414TZ", "wl-xarcade:HFBR-1414TZ")
    for p in pins(TX_PINS["anode"]):
        assert nl.net_of(tx, p) == "FIB_LED_A", p
    for p in pins(TX_PINS["cathode"]):
        assert nl.net_of(tx, p) == "FIB_LED_K", p
    for p in pins(TX_PINS["nc"]):
        assert nl.net_of(tx, p).startswith("unconnected-"), p
    assert built[0].sch.footprints[tx] == "wl-xarcade:HFBR_ST_Tx"
    assert nl.comps[q] == ("AO3400A", "wl-xarcade:AO3400A")
    assert nl.net_of(q, str(FET["D"])) == "FIB_LED_K"
    assert nl.net_of(q, str(FET["S"])) == "GND"
    assert nl.net_of(q, str(FET["G"])) == "DOSE_5V"
    # 10 uF + 100 nF at the resistor (contract s2.1), each from +5V_FIB to GND.
    assert nl.comps[refs["TX_C_BULK"]][0].startswith(f'{D["fib_tx_bulk_uf"]:g}uF')
    assert nl.comps[refs["TX_C_HF"]][0].startswith(f'{D["fib_tx_hf_nf"]:g}nF')
    for key in ("TX_C_BULK", "TX_C_HF"):
        assert nl.comps[refs[key]][1] == "Device:C"
        assert across(nl, refs[key]) == {"+5V_FIB", "GND"}, key
    # The LED's two nets hold the LED, its resistor and the FET, nothing else.
    assert {x for x, _ in nl.nets["FIB_LED_A"]} == {r, tx}
    assert {x for x, _ in nl.nets["FIB_LED_K"]} == {tx, q}


def test_the_gate_node_has_exactly_the_buffer_the_pulldown_the_tap_and_the_gate(nl, refs, reward):
    """Review Focus 1: the gate's only driver is U4's Y (Hi-Z until DOSE_OE), R32 holds it LOW,
    and the RWD_CMD tap reads it. Nothing else may sit on it but the bench's pad (R130)."""
    rr = reward[1]
    assert (rr["DOSE_BUF"], rr["DOSE_GATE_PD"], rr["RWD_BUF"]) == ("U4", "R32", "U5")
    gate = [n for n in nl.nets["DOSE_5V"] if n[0] == "R32"]
    assert len(gate) == 1
    assert nl.nets["DOSE_5V"] == {("U4", AHCT["Y"]), gate[0], ("U5", LVC["A"]),
                                  (refs["TX_Q"], str(FET["G"])), ("TP1", "1")}
    assert nl.comps["R32"] == (f'{D["fib_gate_pulldown_kohm"]:g}k', "Device:R")
    assert across(nl, "R32") == {"DOSE_5V", "GND"}


# --- the witness receiver -------------------------------------------------------------------

def test_the_witness_receiver_feeds_u6_through_680_ohm_to_3v3(nl, refs, built, reward):
    rx, c, pu = refs["WIT_RX"], refs["WIT_RX_C"], refs["WIT_RX_PU"]
    assert nl.comps[rx] == ("HFBR-2412TZ", "wl-xarcade:HFBR-2412TZ")
    assert built[0].sch.footprints[rx] == "wl-xarcade:HFBR_ST_Rx"
    assert nl.net_of(rx, str(RX_PINS["vcc"])) == "+5V_FIB"
    for p in pins(RX_PINS["common"]):
        assert nl.net_of(rx, p) == "GND", p
    for p in pins(RX_PINS["nc"]):
        assert nl.net_of(rx, p).startswith("unconnected-"), p
    assert nl.comps[c] == (f'{D["fib_rx_bypass_nf"]:g}nF X7R', "Device:C")
    assert across(nl, c) == {"+5V_FIB", "GND"}
    assert nl.net_of(rx, str(RX_PINS["data"])) == "WITNESS_IN"
    assert nl.comps[pu] == ("680 1%", "Device:R")
    assert ohms(nl.comps[pu][0]) == D["fib_witness_pullup_ohm"]
    assert across(nl, pu) == {"+3V3", "WITNESS_IN"}
    assert reward[1]["WITNESS_BUF"] == "U6"
    (pu_pin,) = [p for r, p in nl.nets["WITNESS_IN"] if r == pu]
    assert nl.nets["WITNESS_IN"] == {(rx, str(RX_PINS["data"])), (pu, pu_pin), ("U6", LVC["A"]), ("TP3", "1")}


# --- the kiosk PC's USB, J14: the CP2105, the status receiver, the stop light (R124, R125) --------

CP = P["cp2105"]
UP = {k: str(v) for k, v in CP["pins_qfn24"].items()}
G97 = {k: str(v) for k, v in P["sn74lvc1g97"]["pins_dbv"].items()}
TPD = {k: str(v) for k, v in P["tpd2e2u06"]["pins_drl"].items()}


def nc(nl, ref, pin):
    return nl.net_of(ref, pin).startswith("unconnected-")


def on(nl, net):
    """{ref} on a net."""
    return {r for r, _ in nl.nets[net]}


def test_the_new_parts_take_numbers_no_part_ever_had(refs):
    """R123: C33, R64 and R65 left with the MCP2221A and stay burnt; U19 is the CP2105."""
    assert refs["USBSER"] == "U19" and refs["USB_STAT_ESD"] == "U20" and refs["JUSB_STAT"] == "J14"
    assert (refs["STOP_AND"], refs["STOP_TX"], refs["STAT_BUF"]) == ("U21", "U22", "U23")
    assert (refs["USBSER_C_VDD"], refs["USBSER_RST_PU"]) == ("C34", "R63")
    assert (refs["STOP_R"], refs["STOP_Q"], refs["USB_STAT_FUSE"], refs["USB_STAT_TVS"]) == (
        "R72", "Q5", "F3", "D16")
    assert (refs["USBSER_R"], refs["STOP_AWAKE_PD"]) == ("R75", "R76")


def test_the_mcp2221a_and_its_parts_are_gone(nl):
    assert not {"C33", "R64", "R65"} & set(nl.comps)
    assert not nl.refs("Interface_USB:MCP2221AxSL")


def test_the_enhanced_port_sends_and_the_standard_port_reads(nl, refs):
    """R124. The two swapped would leave a board that looks right and cannot hold a stop."""
    u = refs["USBSER"]
    assert nl.comps[u] == ("CP2105-F01-GM", "wl-xarcade:CP2105")
    assert nl.net_of(u, UP["TXD_ECI"]) == "STOP_TXD"
    assert nl.net_of(u, UP["RXD_SCI"]) == "STATUS_RXD"
    assert nl.net_of(u, UP["RXD_ECI"]) == "+3V45_USB"      # idle: HIGH
    for name in CP["nc_ok"]:
        assert nc(nl, u, UP[name]), name
    assert "TXD_SCI" in CP["nc_ok"]


def test_the_chips_power_is_the_pcs_and_never_the_boards(nl, refs, built):
    u, j = refs["USBSER"], refs["JUSB_STAT"]
    for name, net in (("REGIN", "USBSER_5V"), ("VBUS", "USBSER_5V"), ("VDD", "+3V45_USB"),
                      ("VIO", "+3V45_USB"), ("GND", "GND"), ("EP", "GND")):
        assert nl.net_of(u, UP[name]) == net, name
    for p in ("A4", "A9", "B4", "B9"):
        assert nl.net_of(j, p) == "USB_STAT_VBUS", p
    f = refs["USB_STAT_FUSE"]
    assert nl.comps[f] == nl.comps["F1"] == ("MF-MSMF050/24X", "Device:Polyfuse")
    assert across(nl, f) == {"USB_STAT_VBUS", "+5V_USB"}
    d = refs["USB_STAT_TVS"]
    assert nl.comps[d] == nl.comps["D14"] and across(nl, d) == {"USB_STAT_VBUS", "GND"}
    assert on(nl, "USB_STAT_VBUS") == {j, f, d}
    # The one driver of +3V45_USB is the chip; its supplies hold these parts and no others.
    assert [n for n in nl.nets["+3V45_USB"] if nl.pintype[n].startswith("power_out")] == [(u, UP["VDD"])]
    caps = {refs["USBSER_C_VDD"], *refs["USBSER_C_BULK"], refs["STOP_AND_C"], refs["STAT_BUF_C"]}
    assert on(nl, "+3V45_USB") == {u, refs["USBSER_RST_PU"], refs["STAT_RX_PU"], refs["STOP_TXD_PU"],
                                   refs["STOP_AND"], refs["STAT_BUF"], *caps}
    assert on(nl, "+5V_USB") == {f, refs["USBSER_R"], refs["STOP_R"], refs["STOP_C_BULK"], refs["STOP_C_HF"]}
    # R133: the chip behind 15 Ohm with its own capacitor
    assert on(nl, "USBSER_5V") == {u, refs["USBSER_R"], refs["USBSER_C_REGIN"]}
    assert across(nl, refs["USBSER_R"]) == {"+5V_USB", "USBSER_5V"}
    assert nl.comps[refs["USBSER_R"]] == (f'{D["usb_chip_series_ohm"]:g}', "Device:R")
    for c in (*caps, refs["USBSER_C_REGIN"], refs["STOP_C_BULK"], refs["STOP_C_HF"]):
        assert "GND" in across(nl, c), c
    assert built[0].sch.footprints[u] == "Package_DFN_QFN:QFN-24-1EP_4x4mm_P0.5mm_EP2.7x2.7mm"
    rst = refs["USBSER_RST_PU"]
    assert nl.comps[rst][0] == f'{CP["rst_pullup_kohm"]:g}k' and across(nl, rst) == {"+3V45_USB", "USBSER_RST"}
    assert nl.net_of(u, UP["RST"]) == "USBSER_RST" and on(nl, "USBSER_RST") == {u, rst}


def test_no_part_joins_the_pcs_supplies_to_the_boards(nl):
    """PC off, board on: nothing may feed the dead chip. Every part with a pin on one of the port's
    nets is listed here with the board's nets it also touches, and that is GND, but for the status
    receiver, whose DATA is an open collector (it can pull down, and cannot feed)."""
    port = {n for n in nl.nets if n.startswith(("USB_STAT_", "STOP_", "USBSER_", "STATUS_"))}
    port |= {"+5V_USB", "+3V45_USB"}
    touched = {}
    for n in port:
        for r, _ in nl.nets[n]:
            touched.setdefault(r, set()).update(
                m for m in pin_nets(nl, r).values()
                if m not in port | {"GND"} and not m.startswith("unconnected-"))
    assert {r: v for r, v in touched.items() if v} == {"U18": {"+5V_FIB"}}
    assert nl.pintype[("U18", str(RX_PINS["data"]))] == "open_collector"


def test_the_stop_light_is_dark_unless_txd_is_low_and_the_chip_awake(nl, refs, built):
    """TXD_ECI and SUSPEND_ECI -> a gate on the chip's own supply -> FET, 4.7 k down (R132). Which levels light
    it: tests/test_stop_budget.py, from the data sheet's truth table."""
    u, inv, q, tx = refs["USBSER"], refs["STOP_AND"], refs["STOP_Q"], refs["STOP_TX"]
    assert nl.comps[inv] == ("SN74LVC1G97DBVR", "74xGxx:74LVC1G97")
    assert built[0].sch.footprints[inv] == "Package_TO_SOT_SMD:SOT-23-6"
    assert {n: nl.net_of(inv, G97[n]) for n in G97} == {
        "A": "GND", "B": "STOP_AWAKE", "C": "STOP_TXD", "Y": "STOP_GATE", "VCC": "+3V45_USB", "GND": "GND"}
    awake = refs["STOP_AWAKE_PD"]
    assert nl.net_of(u, UP["SUSPEND_ECI"]) == "STOP_AWAKE" and on(nl, "STOP_AWAKE") == {u, inv, awake}
    assert nl.comps[awake][0] == f'{D["stop_awake_pulldown_kohm"]:g}k' and across(nl, awake) == {"STOP_AWAKE", "GND"}
    pu, pd = refs["STOP_TXD_PU"], refs["STOP_GATE_PD"]
    assert nl.comps[pu][0] == f'{D["stop_txd_pullup_kohm"]:g}k' and across(nl, pu) == {"+3V45_USB", "STOP_TXD"}
    assert nl.comps[pd][0] == f'{D["stop_gate_pulldown_kohm"]:g}k' and across(nl, pd) == {"STOP_GATE", "GND"}
    assert on(nl, "STOP_TXD") == {u, inv, pu}
    assert on(nl, "STOP_GATE") == {inv, pd, q}
    assert nl.comps[q] == nl.comps["Q4"]
    assert nl.net_of(q, str(FET["G"])) == "STOP_GATE" and nl.net_of(q, str(FET["S"])) == "GND"
    assert nl.net_of(q, str(FET["D"])) == "STOP_LED_K"
    # The LED: the reward sender's parts, on J14's fused 5 V.
    r = refs["STOP_R"]
    assert nl.comps[tx] == nl.comps["U16"] and nl.comps[r] == nl.comps["R60"]
    assert ohms(nl.comps[r][0]) == D["stop_led_ohm"] and across(nl, r) == {"+5V_USB", "STOP_LED_A"}
    for p in pins(TX_PINS["anode"]):
        assert nl.net_of(tx, p) == "STOP_LED_A"
    for p in pins(TX_PINS["cathode"]):
        assert nl.net_of(tx, p) == "STOP_LED_K"
    for p in pins(TX_PINS["nc"]):
        assert nc(nl, tx, p)
    assert on(nl, "STOP_LED_A") == {r, tx} and on(nl, "STOP_LED_K") == {tx, q}
    assert built[0].sch.footprints[tx] == "wl-xarcade:HFBR_ST_Tx"
    assert built[0].sch.footprints[r] == "Resistor_SMD:R_2512_6332Metric"
    assert nl.comps[refs["STOP_C_BULK"]][0].startswith(f'{D["stop_bulk_uf"]:g}uF')
    assert nl.comps[refs["STOP_C_HF"]][0].startswith(f'{D["stop_hf_nf"]:g}nF')


def test_the_stop_light_and_the_reward_light_share_no_net_but_ground(nl, refs):
    """R125: neither can light the other. The two LEDs, FETs and resistors, whole."""
    def nets(*parts):
        return {n for r in parts for n in pin_nets(nl, r).values() if not n.startswith("unconnected-")}
    reward = nets(refs["TX"], refs["TX_Q"], refs["TX_R"], "U4", "R32")
    stop = nets(refs["STOP_TX"], refs["STOP_Q"], refs["STOP_R"], refs["STOP_AND"], refs["STOP_GATE_PD"],
                refs["STOP_TXD_PU"], refs["STOP_AWAKE_PD"])
    assert reward & stop == {"GND"}


def test_the_status_receiver_goes_through_u23_to_the_standard_port(nl, refs, built):
    rx, c, pu, b = refs["STAT_RX"], refs["STAT_RX_C"], refs["STAT_RX_PU"], refs["STAT_BUF"]
    assert nl.comps[rx] == ("HFBR-2412TZ", "wl-xarcade:HFBR-2412TZ")
    assert built[0].sch.footprints[rx] == "wl-xarcade:HFBR_ST_Rx"
    assert nl.net_of(rx, str(RX_PINS["vcc"])) == "+5V_FIB"
    for p in pins(RX_PINS["common"]):
        assert nl.net_of(rx, p) == "GND", p
    for p in pins(RX_PINS["nc"]):
        assert nc(nl, rx, p), p
    assert nl.comps[c] == (f'{D["fib_rx_bypass_nf"]:g}nF X7R', "Device:C")
    assert across(nl, c) == {"+5V_FIB", "GND"}
    assert nl.comps[pu] == ("1.5k 1%", "Device:R")
    assert ohms(nl.comps[pu][0]) == D["fib_status_pullup_ohm"]
    assert across(nl, pu) == {"+3V45_USB", "STATUS_RX"}
    assert nl.net_of(rx, str(RX_PINS["data"])) == "STATUS_RX"
    # Not inverted: mark is dark (contract s10.5).
    assert nl.comps[b] == nl.comps["U6"] == ("SN74LVC1G17DBVR", "74xGxx:74LVC1G17")
    assert nl.net_of(b, LVC["A"]) == "STATUS_RX" and nl.net_of(b, LVC["Y"]) == "STATUS_RXD"
    assert nl.net_of(b, LVC["VCC"]) == "+3V45_USB" and nl.net_of(b, LVC["GND"]) == "GND"
    assert on(nl, "STATUS_RX") == {rx, pu, b}
    assert on(nl, "STATUS_RXD") == {b, refs["USBSER"]}


def test_status_usb_c_is_terminated_and_protected_like_j2(nl, refs, built):
    j, esd, u = refs["JUSB_STAT"], refs["USB_STAT_ESD"], refs["USBSER"]
    import gen_carrier_pi_mcu as pm
    assert nl.comps[j] == nl.comps["J2"] and nl.comps[esd] == nl.comps["U2"]
    assert built[0].sch.footprints[j] == pm.FP_USB and built[0].sch.footprints[esd] == pm.FP_ESD_USB
    for r, cc, pins_ in ((refs["JUSB_STAT_RD"], "USB_STAT_CC1", ("A5",)),
                         (refs["JUSB_STAT_RD_CC2"], "USB_STAT_CC2", ("B5",))):
        assert nl.comps[r] == (f'{P["usb_typec"]["rd_kohm"]:g}k', "Device:R")
        assert across(nl, r) == {cc, "GND"}
        for p in pins_:
            assert nl.net_of(j, p) == cc
    for p in ("A6", "B6"):
        assert nl.net_of(j, p) == "USB_STAT_DP", p
    for p in ("A7", "B7"):
        assert nl.net_of(j, p) == "USB_STAT_DM", p
    assert nl.net_of(esd, TPD["IO1"]) == "USB_STAT_DP" and nl.net_of(esd, TPD["IO2"]) == "USB_STAT_DM"
    assert nl.net_of(esd, TPD["GND"]) == "GND"
    assert nc(nl, esd, TPD["NC1"]) and nc(nl, esd, TPD["NC2"])
    assert nl.net_of(u, UP["D_P"]) == "USB_STAT_DP" and nl.net_of(u, UP["D_N"]) == "USB_STAT_DM"
    # The same shield and GND pins as J2.
    for p in ("A1", "A12", "B1", "B12", "SH"):
        assert nl.net_of(j, p) == nl.net_of("J2", p) == "GND", p
    for p in ("A8", "B8"):
        assert nc(nl, j, p), p
    assert {x for x, _ in nl.nets["USB_STAT_DP"]} == {j, esd, u}
    assert {x for x, _ in nl.nets["USB_STAT_DM"]} == {j, esd, u}


# --- test pads (R130) -------------------------------------------------------------

def test_the_five_test_pads(nl):
    pads = {r: nl.net_of(r, "1") for r in nl.refs("Connector:TestPoint")}
    assert pads == {"TP1": "DOSE_5V", "TP2": "+5V_FIB", "TP3": "WITNESS_IN", "TP4": "GND", "TP5": "PD_TIA"}
    assert all(nl.comps[r][0] == n for r, n in pads.items())


# --- the sheet's nets -------------------------------------------------------------------------

def test_label_set_is_exactly_contract_plus_consumed_plus_local():
    import gen_carrier_fibre as g
    from carrier_sheet import label_names
    assert g.CONTRACT_NETS == {"+5V_FIB"}
    assert g.CONSUMED_NETS == {"+12V", "+3V3", "GND", "DOSE_5V", "WITNESS_IN"}
    assert g.LOCAL_NETS == {"FIB_LED_A", "FIB_LED_K", "STATUS_RX", "STATUS_RXD", "USB_STAT_DP",
                            "USB_STAT_DM", "USB_STAT_CC1", "USB_STAT_CC2", "USB_STAT_VBUS",
                            "+5V_USB", "+3V45_USB", "USBSER_RST", "STOP_TXD", "STOP_GATE",
                            "STOP_LED_A", "STOP_LED_K", "STOP_AWAKE", "USBSER_5V"}
    assert not (g.CONTRACT_NETS & g.CONSUMED_NETS)
    assert not ((g.CONTRACT_NETS | g.CONSUMED_NETS) & g.LOCAL_NETS)
    assert label_names(g.render()) == g.CONTRACT_NETS | g.CONSUMED_NETS | g.LOCAL_NETS


def test_sheet_on_disk_carries_this_generators_labels():
    import gen_carrier_fibre as g
    from carrier_sheet import label_names
    on_disk = (REPO / "hardware" / "carrier" / "sheets" / SHEET).read_text()
    assert label_names(on_disk) == label_names(g.render())


def test_every_fibre_part_is_on_the_fibre_sheet(nl, refs):
    for key, ref in refs.items():
        for one in [ref] if isinstance(ref, str) else ref:
            assert nl.sheet_of[one] == SHEET, (key, one)
