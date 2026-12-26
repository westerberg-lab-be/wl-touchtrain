"""The fibre sheet (hardware/gen/gen_carrier_fibre.py): +5V_FIB, the reward transmitter and the
witness receiver that replace J6 and J7 (carrier-fibre spec s2.1, s2.2, s2.4; rulings R77, R81,
R82), and the status receiver, the MCP2221A and its USB-C (R79).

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
    Task 4 adds the status receiver (U18) and its capacitor (spec s2.3, approved)."""
    def pin_on(ref):
        (p,) = [p for r, p in nl.nets["+5V_FIB"] if r == ref]
        return (ref, p)
    want = {(refs["REG5"], str(REG["pins_drv"]["OUT"])), (refs["WIT_RX"], str(RX_PINS["vcc"])),
            (refs["STAT_RX"], str(RX_PINS["vcc"])),
            *(pin_on(refs[k]) for k in ("TX_R", "REG5_COUT", "TX_C_BULK", "TX_C_HF", "WIT_RX_C",
                                        "STAT_RX_C"))}
    assert nl.nets["+5V_FIB"] == want
    assert {r for r, _ in want} == {"U15", "U17", "R60", "C28", "C29", "C30", "C31",
                                    refs["STAT_RX"], refs["STAT_RX_C"]}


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
    assert nl.nets["WITNESS_IN"] == {(rx, str(RX_PINS["data"])), (pu, pu_pin), ("U6", LVC["A"])}


# --- the status receiver, the MCP2221A and its USB-C (spec s2.3, R79) ---------------------------

MCP = P["mcp2221a"]
MP = {k: str(v) for k, v in MCP["pins_sl"].items()}
TPD = {k: str(v) for k, v in P["tpd2e2u06"]["pins_drl"].items()}


def nc(nl, ref, pin):
    return nl.net_of(ref, pin).startswith("unconnected-")


def test_status_receiver_feeds_urx_directly_through_1k8_to_3v3(nl, refs, built):
    rx, c, pu, u = refs["STAT_RX"], refs["STAT_RX_C"], refs["STAT_RX_PU"], refs["USBSER"]
    assert nl.comps[rx] == ("HFBR-2412TZ", "wl-xarcade:HFBR-2412TZ")
    assert built[0].sch.footprints[rx] == "wl-xarcade:HFBR_ST_Rx"
    assert nl.net_of(rx, str(RX_PINS["vcc"])) == "+5V_FIB"
    for p in pins(RX_PINS["common"]):
        assert nl.net_of(rx, p) == "GND", p
    for p in pins(RX_PINS["nc"]):
        assert nc(nl, rx, p), p
    assert nl.comps[c] == (f'{D["fib_rx_bypass_nf"]:g}nF X7R', "Device:C")
    assert across(nl, c) == {"+5V_FIB", "GND"}
    assert nl.comps[pu] == ("1.8k 1%", "Device:R")
    assert ohms(nl.comps[pu][0]) == D["fib_status_pullup_ohm"]
    assert across(nl, pu) == {"+3V3", "STATUS_RX"}
    # DATA -> pull-up -> URx and nothing else: no inverter (Review Focus 4; mark is dark).
    (pu_pin,) = [p for r, p in nl.nets["STATUS_RX"] if r == pu]
    assert nl.nets["STATUS_RX"] == {(rx, str(RX_PINS["data"])), (pu, pu_pin), (u, MP["URX"])}


def test_mcp2221a_is_self_powered_at_3v3(nl, refs, built):
    u, jusb, c = refs["USBSER"], refs["JUSB_STAT"], refs["USBSER_C"]
    assert nl.comps[u] == ("MCP2221A-I/SL", "Interface_USB:MCP2221AxSL")
    assert built[0].sch.footprints[u] == "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm"
    assert nl.net_of(u, MP["VDD"]) == "+3V3"
    assert nl.net_of(u, MP["VUSB"]) == "+3V3"
    assert nl.net_of(u, MP["VSS"]) == "GND"
    # No receptacle VBUS pin goes anywhere: self-powered, VBUS unconnected (DS20005565C p.18).
    for p in ("A4", "A9", "B4", "B9"):
        assert nc(nl, jusb, p), p
    # The decoupling the data sheet gives VUSB: 0.22-0.47 uF ceramic (p.17), on the joined node.
    assert nl.comps[c][1] == "Device:C"
    uf = float(nl.comps[c][0].split()[0].removesuffix("nF")) / 1e3
    assert MCP["vusb_bypass_uf_min"] <= uf <= MCP["vusb_bypass_uf_max"], uf
    assert across(nl, c) == {"+3V3", "GND"}
    assert nl.comps[u][0] == "MCP2221A-I/SL" and MCP["vdd_min_v"] <= 3.3 <= MCP["vdd_max_v"]
    # The final review: VDD has its own 100 nF X7R ("locally bypassed with a high-quality
    # ceramic capacitor", s1.6, p.16), so the 470 nF serves VUSB alone. Both on the joined node;
    # placement puts each at its own pin (test_routing's track check).
    cv = refs["USBSER_C_VDD"]
    assert nl.comps[cv] == ("100nF X7R", "Device:C")
    assert built[0].sch.footprints[cv] == "Capacitor_SMD:C_0603_1608Metric"
    assert across(nl, cv) == {"+3V3", "GND"}
    assert cv != c and {x for x, _ in nl.nets["+3V3"]} >= {u, c, cv}


def test_mcp2221a_unused_pins_are_handled(nl, refs):
    u = refs["USBSER"]
    # RST: 10 k to +3V3 (p.21: "tie the RST pin to VDD through a resistor (1 - 10 k)").
    rst_pu = refs["USBSER_RST_PU"]
    assert nl.net_of(u, MP["RST"]) == "USBSER_RST"
    assert {x for x, _ in nl.nets["USBSER_RST"]} == {u, rst_pu}
    assert nl.comps[rst_pu] == ("10k", "Device:R") and across(nl, rst_pu) == {"+3V3", "USBSER_RST"}
    # SDA and SCL: 10 k to +3V3 each.
    for pin, net, key in (("SDA", "USBSER_SDA", "USBSER_I2C_PU"), ("SCL", "USBSER_SCL", "USBSER_SCL_PU")):
        r = refs[key]
        assert nl.net_of(u, MP[pin]) == net
        assert nl.comps[r] == ("10k", "Device:R") and across(nl, r) == {"+3V3", net}, key
        assert {x for x, _ in nl.nets[net]} == {u, r}
    # UTx is an output and unused.
    assert nc(nl, u, MP["UTX"])
    # GP0-GP3: the factory default is read from DS20005565C (pp.12-15). An input default gets
    # 10 k to GND; an output (all four are, by default) is a no-connect.
    assert set(MCP["gp_factory_default_dir"]) == {"GP0", "GP1", "GP2", "GP3"}
    for gp, direction in MCP["gp_factory_default_dir"].items():
        assert direction in ("input", "output"), gp
        if direction == "output":
            assert nc(nl, u, MP[gp]), gp
        else:
            (r,) = [x for x, _ in nl.nets[nl.net_of(u, MP[gp])] if x != u]
            assert nl.comps[r] == ("10k", "Device:R") and across(nl, r) == {nl.net_of(u, MP[gp]), "GND"}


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
    assert nl.net_of(u, MP["D_P"]) == "USB_STAT_DP" and nl.net_of(u, MP["D_N"]) == "USB_STAT_DM"
    # The same shield and GND pins as J2.
    for p in ("A1", "A12", "B1", "B12", "SH"):
        assert nl.net_of(j, p) == nl.net_of("J2", p) == "GND", p
    for p in ("A8", "B8"):
        assert nc(nl, j, p), p
    assert {x for x, _ in nl.nets["USB_STAT_DP"]} == {j, esd, u}
    assert {x for x, _ in nl.nets["USB_STAT_DM"]} == {j, esd, u}


# --- the sheet's nets -------------------------------------------------------------------------

def test_label_set_is_exactly_contract_plus_consumed_plus_local():
    import gen_carrier_fibre as g
    from carrier_sheet import label_names
    assert g.CONTRACT_NETS == {"+5V_FIB"}
    assert g.CONSUMED_NETS == {"+12V", "+3V3", "GND", "DOSE_5V", "WITNESS_IN"}
    assert g.LOCAL_NETS == {"FIB_LED_A", "FIB_LED_K", "STATUS_RX", "USB_STAT_DP", "USB_STAT_DM",
                            "USB_STAT_CC1", "USB_STAT_CC2", "USBSER_RST", "USBSER_SDA",
                            "USBSER_SCL"}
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
