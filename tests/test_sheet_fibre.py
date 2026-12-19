"""The fibre sheet (hardware/gen/gen_carrier_fibre.py): +5V_FIB, the reward transmitter and the
witness receiver that replace J6 and J7 (carrier-fibre spec s2.1, s2.2, s2.4; rulings R77, R81,
R82). Task 4 adds the status receiver.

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
# R32 keeps its reference and value and moves from J6's centre to the gate node (R81).
CHANGED = {("R32", "1"): "DOSE_5V"}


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
        assert nl.comps[ref][0] == was["value"], (ref, nl.comps[ref][0], was["value"])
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
    assert nl.comps[u] == ("TPS7B8150QDRVRQ1", "wl-touchtrain:TPS7B8150DRV")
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
    Task 4 adds the status receiver and its capacitor."""
    def pin_on(ref):
        (p,) = [p for r, p in nl.nets["+5V_FIB"] if r == ref]
        return (ref, p)
    want = {(refs["REG5"], str(REG["pins_drv"]["OUT"])), (refs["WIT_RX"], str(RX_PINS["vcc"])),
            *(pin_on(refs[k]) for k in ("TX_R", "REG5_COUT", "TX_C_BULK", "TX_C_HF", "WIT_RX_C"))}
    assert nl.nets["+5V_FIB"] == want
    assert {r for r, _ in want} == {"U15", "U17", "R60", "C28", "C29", "C30", "C31"}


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
    assert nl.comps[tx] == ("HFBR-1414TZ", "wl-touchtrain:HFBR-1414TZ")
    for p in pins(TX_PINS["anode"]):
        assert nl.net_of(tx, p) == "FIB_LED_A", p
    for p in pins(TX_PINS["cathode"]):
        assert nl.net_of(tx, p) == "FIB_LED_K", p
    for p in pins(TX_PINS["nc"]):
        assert nl.net_of(tx, p).startswith("unconnected-"), p
    assert built[0].sch.footprints[tx] == "wl-touchtrain:HFBR_ST_Tx"
    assert nl.comps[q] == ("AO3400A", "wl-touchtrain:AO3400A")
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
    and the RWD_CMD tap reads it. Nothing else may sit on it."""
    rr = reward[1]
    assert (rr["DOSE_BUF"], rr["DOSE_GATE_PD"], rr["RWD_BUF"]) == ("U4", "R32", "U5")
    gate = [n for n in nl.nets["DOSE_5V"] if n[0] == "R32"]
    assert len(gate) == 1
    assert nl.nets["DOSE_5V"] == {("U4", AHCT["Y"]), gate[0], ("U5", LVC["A"]),
                                  (refs["TX_Q"], str(FET["G"]))}
    assert nl.comps["R32"] == (f'{D["fib_gate_pulldown_kohm"]:g}k', "Device:R")
    assert across(nl, "R32") == {"DOSE_5V", "GND"}


# --- the witness receiver -------------------------------------------------------------------

def test_the_witness_receiver_feeds_u6_through_680_ohm_to_3v3(nl, refs, built, reward):
    rx, c, pu = refs["WIT_RX"], refs["WIT_RX_C"], refs["WIT_RX_PU"]
    assert nl.comps[rx] == ("HFBR-2412TZ", "wl-touchtrain:HFBR-2412TZ")
    assert built[0].sch.footprints[rx] == "wl-touchtrain:HFBR_ST_Rx"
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
    assert nl.nets["WITNESS_IN"] == {(rx, str(RX_PINS["data"])), (pu, pu_pin), ("U6", LVC["A"])}


# --- the sheet's nets -------------------------------------------------------------------------

def test_label_set_is_exactly_contract_plus_consumed_plus_local():
    import gen_carrier_fibre as g
    from carrier_sheet import label_names
    assert g.CONTRACT_NETS == {"+5V_FIB"}
    assert g.CONSUMED_NETS == {"+12V", "+3V3", "GND", "DOSE_5V", "WITNESS_IN"}
    assert g.LOCAL_NETS == {"FIB_LED_A", "FIB_LED_K"}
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
        assert nl.sheet_of[ref] == SHEET, (key, ref)
