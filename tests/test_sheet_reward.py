"""The reward sheet (hardware/gen/gen_carrier_reward.py): the dose drive to wl-juicer, its
tap to the recorder, the witness front end, and the barcode output.

Connectivity is KiCad's own netlist of the whole carrier (carrier_netlist.py), so a label one
grid step off its pin fails here. The MCU and Pi pins are found from datasheet-params.toml
(the PGA2350 pad table and the Pi header table), not from this sheet's generator, so these
tests also check that this sheet's labels meet pi_mcu's at the right pins.

The electrical arithmetic (dose current, witness LOW, pull-up floor) is in
tests/test_spice_reward.py.
"""
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "hardware" / "gen"))
sys.path.insert(0, str(REPO / "tests"))

import gen_carrier_reward as g  # noqa: E402
from carrier_netlist import erc_violations, netlist  # noqa: E402
from test_sheet_pi_mcu import PLAN_NETS  # noqa: E402

P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
D = P["design"]
SHEET = "reward.kicad_sch"
BNC_FP = "Connector_Coaxial:BNC_TEConnectivity_1478204_Vertical"   # plan Global Constraints
AHCT = {k: str(v) for k, v in P["sn74ahct1g126"]["pins_dbv"].items()}
LVC = {k: str(v) for k, v in P["sn74lvc1g17"]["pins_dbv"].items()}
REWARD_NETS = {"DOSE_MCU", "DOSE_OE", "DOSE_5V", "RWD_CMD", "WITNESS", "BARCODE"}


@pytest.fixture(scope="module")
def nl():
    return netlist()


@pytest.fixture(scope="module")
def refs():
    """The references the generator assigns (deterministic: seeded from the sheets before it)."""
    return g.build()[1]


@pytest.fixture(scope="module")
def mcu(nl):
    (u,) = nl.refs("wl-touchtrain:PGA2350")
    return u


@pytest.fixture(scope="module")
def pi(nl):
    (j,) = nl.refs("Connector:Raspberry_Pi_4")
    return j


def pad(gpio: int) -> str:
    return P["pga2350"]["gpio_pads"][str(gpio)]


def phys(gpio: int) -> str:
    return str(P["rpi_header"]["gpio_pins"][str(gpio)])


def ohms(value: str) -> float:
    """"10k" -> 10000.0; a tolerance after the value ("10k 0.1%") is not part of it."""
    value = value.split()[0]
    mult = {"k": 1e3, "M": 1e6}
    return float(value[:-1]) * mult[value[-1]] if value[-1] in mult else float(value)


def resistor_to(nl, net: str, other: str) -> list[str]:
    """Device:R parts with one pin on `net` and the other on `other`."""
    hits = []
    for r, p in nl.nets[net]:
        if nl.comps[r][1] == "Device:R":
            q = "2" if p == "1" else "1"
            if nl.net_of(r, q) == other:
                hits.append(r)
    return hits


def other_end(nl, r: str, net: str) -> str:
    (p,) = [p for rr, p in nl.nets[net] if rr == r]
    return nl.net_of(r, "2" if p == "1" else "1")


# --- the dose drive ------------------------------------------------------------

def test_dose_buffer_is_the_ahct1g126_on_5v(nl, refs):
    u = refs["DOSE_BUF"]
    assert nl.comps[u] == ("SN74AHCT1G126DBVR", "74xGxx:74AHCT1G126")
    assert nl.net_of(u, AHCT["VCC"]) == "+5V"
    assert nl.net_of(u, AHCT["GND"]) == "GND"
    assert nl.net_of(u, AHCT["A"]) == "DOSE_MCU"
    assert nl.net_of(u, AHCT["OE"]) == "DOSE_OE"
    assert nl.net_of(u, AHCT["Y"]) == "DOSE_5V"


def test_dose_mcu_is_the_mcu_pad_the_buffer_input_and_a_pulldown(nl, refs, mcu):
    u = refs["DOSE_BUF"]
    (rpd,) = resistor_to(nl, "DOSE_MCU", "GND")
    assert ohms(nl.comps[rpd][0]) == D["dose_in_pulldown_kohm"] * 1e3
    assert {r for r, _ in nl.nets["DOSE_MCU"]} == {mcu, u, rpd}
    assert {(mcu, pad(17)), (u, AHCT["A"])} <= nl.nets["DOSE_MCU"]


def test_dose_oe_is_pulled_to_its_disabled_level(nl, refs, mcu):
    """R19: OE is active high on the 1G126, so the disabled level is GND."""
    u = refs["DOSE_BUF"]
    assert P["sn74ahct1g126"]["oe_default"] == "pull-down to GND"
    (rpd,) = resistor_to(nl, "DOSE_OE", "GND")
    assert ohms(nl.comps[rpd][0]) == D["dose_oe_pulldown_kohm"] * 1e3
    assert {r for r, _ in nl.nets["DOSE_OE"]} == {mcu, u, rpd}
    assert (mcu, pad(18)) in nl.nets["DOSE_OE"]
    # Nothing pulls DOSE_OE up: no resistor from it to any rail.
    for rail in ("+5V", "+3V3"):
        assert resistor_to(nl, "DOSE_OE", rail) == []


def test_buffer_output_goes_through_100_ohm_to_the_bnc_centre(nl, refs):
    j = refs["DOSE_BNC"]
    assert nl.comps[j][1] == "Connector:Conn_Coaxial"
    centre = nl.net_of(j, "1")
    assert nl.net_of(j, "2") == "GND"                       # the shell is our DGND
    (rs,) = resistor_to(nl, "DOSE_5V", centre)
    assert ohms(nl.comps[rs][0]) == D["dose_series_ohm"]
    # DOSE_5V: the buffer output, the series resistor, and the RWD_CMD tap. Nothing else.
    assert {r for r, _ in nl.nets["DOSE_5V"]} == {refs["DOSE_BUF"], rs, refs["RWD_BUF"]}


def test_a_weak_pulldown_sits_at_the_bnc_side(nl, refs):
    centre = nl.net_of(refs["DOSE_BNC"], "1")
    (rpd,) = resistor_to(nl, centre, "GND")
    assert ohms(nl.comps[rpd][0]) == D["dose_bnc_pulldown_kohm"] * 1e3
    # The centre pin: the connector, the series resistor, the pull-down and the TVS (R46).
    (rs,) = resistor_to(nl, "DOSE_5V", centre)
    assert {r for r, _ in nl.nets[centre]} == {refs["DOSE_BNC"], rs, rpd, refs["DOSE_TVS"]}


def test_no_path_from_the_mcu_to_the_dose_bnc_bypasses_the_buffer(nl, refs):
    """Walk from DOSE_MCU and DOSE_OE through two-pin parts only (resistors, capacitors):
    the BNC centre is reachable only through the buffer, never around it."""
    centre = nl.net_of(refs["DOSE_BNC"], "1")
    seen, todo = set(), ["DOSE_MCU", "DOSE_OE"]
    while todo:
        net = todo.pop()
        if net in seen or net in ("GND", "+5V", "+3V3"):
            continue
        seen.add(net)
        for r, p in nl.nets[net]:
            if nl.comps[r][1] in ("Device:R", "Device:C"):
                todo.append(nl.net_of(r, "2" if p == "1" else "1"))
    assert centre not in seen and "DOSE_5V" not in seen


def test_rwd_cmd_is_tapped_after_the_buffer_through_a_3v3_schmitt_to_pi_gpio22(nl, refs, pi):
    u = refs["RWD_BUF"]
    assert nl.comps[u] == ("SN74LVC1G17DBVR", "74xGxx:74LVC1G17")
    assert nl.net_of(u, LVC["A"]) == "DOSE_5V"
    assert nl.net_of(u, LVC["VCC"]) == "+3V3"              # 5 V-tolerant input, 3.3 V out
    assert nl.net_of(u, LVC["Y"]) == "RWD_CMD"
    assert nl.nets["RWD_CMD"] == {(u, LVC["Y"]), (pi, phys(22))}


# --- the witness ---------------------------------------------------------------

def test_witness_front_end_bnc_100_ohm_bat54s_pullup_schmitt(nl, refs):
    j = refs["WITNESS_BNC"]
    assert nl.comps[j][1] == "Connector:Conn_Coaxial"
    assert nl.net_of(j, "2") == "GND"
    centre = nl.net_of(j, "1")
    (rs,) = [r for r, _ in nl.nets[centre] if r not in (j, refs["WITNESS_ESD"])]
    assert nl.comps[rs] == ("100", "Device:R")
    assert {r for r, _ in nl.nets[centre]} == {j, rs, refs["WITNESS_ESD"]}
    node = other_end(nl, rs, centre)
    d = refs["WITNESS_CLAMP"]
    assert nl.comps[d] == ("BAT54S-7-F", "Diode:BAT54S")
    # BAT54S (DS11005 p.1, SOT23 series pair; KiCad pins 1 A, 2 K, 3 COM): the common pin
    # on the node, the lower diode's anode on GND, the upper diode's cathode on +3V3.
    assert nl.net_of(d, "3") == node
    assert nl.net_of(d, "1") == "GND"
    assert nl.net_of(d, "2") == "+3V3"
    (rpu,) = resistor_to(nl, node, "+3V3")
    assert ohms(nl.comps[rpu][0]) == D["witness_pullup_kohm"] * 1e3
    # Ruling R71: R34 is a 0.1 % thin-film part, and its Value says so, so that it gets its
    # own BOM line instead of joining the 1 % 10k ones.
    assert nl.comps[rpu][0] == f'{D["witness_pullup_kohm"]:g}k {D["witness_pullup_tol_pct"]:g}%'
    assert nl.comps[rpu][0] == "10k 0.1%"
    u = refs["WITNESS_BUF"]
    assert nl.comps[u] == ("SN74LVC1G17DBVR", "74xGxx:74LVC1G17")
    assert nl.net_of(u, LVC["A"]) == node
    assert nl.net_of(u, LVC["VCC"]) == "+3V3"
    assert {r for r, _ in nl.nets[node]} == {rs, d, rpu, u}


def test_witness_is_fanned_to_pi_gpio23_and_mcu_gpio19(nl, refs, mcu, pi):
    u = refs["WITNESS_BUF"]
    assert nl.nets["WITNESS"] == {(u, LVC["Y"]), (pi, phys(23)), (mcu, pad(19))}


# --- the barcode ---------------------------------------------------------------

def test_barcode_pi_gpio17_to_buffer_to_100_ohm_to_bnc_and_to_mcu_gpio20(nl, refs, mcu, pi):
    u = refs["BARCODE_BUF"]
    assert nl.comps[u] == ("SN74LVC1G17DBVR", "74xGxx:74LVC1G17")
    assert nl.net_of(u, LVC["A"]) == "BARCODE"
    assert nl.net_of(u, LVC["VCC"]) == "+3V3"
    (rpd,) = resistor_to(nl, "BARCODE", "GND")
    assert ohms(nl.comps[rpd][0]) == D["barcode_pulldown_kohm"] * 1e3
    assert {r for r, _ in nl.nets["BARCODE"]} == {pi, mcu, u, rpd}
    assert {(pi, phys(17)), (mcu, pad(20)), (u, LVC["A"])} <= nl.nets["BARCODE"]
    drv = nl.net_of(u, LVC["Y"])
    j = refs["BARCODE_BNC"]
    assert nl.net_of(j, "2") == "GND"
    (rs,) = resistor_to(nl, drv, nl.net_of(j, "1"))
    assert ohms(nl.comps[rs][0]) == D["barcode_series_ohm"]


# --- ESD at each BNC (ruling R46) -------------------------------------------------

ESD321 = {k: str(v) for k, v in P["esd321"]["pins_dya"].items()}


@pytest.mark.parametrize("bnc,clamp", [("WITNESS_BNC", "WITNESS_ESD"),
                                       ("BARCODE_BNC", "BARCODE_ESD")])
def test_each_3v3_bnc_has_an_esd321_from_its_centre_to_the_shell(nl, refs, bnc, clamp):
    """VRWM 3.6 V >= the 3.35 V the line reaches; <= 50 nA across temperature."""
    d, j = refs[clamp], refs[bnc]
    assert nl.comps[d] == ("ESD321DYAR", "Device:D_TVS")
    assert nl.net_of(d, ESD321["IO"]) == nl.net_of(j, "1")
    assert nl.net_of(d, ESD321["GND"]) == "GND"
    s = g.build()[0]
    assert s.sch.footprints[d] == "Diode_SMD:D_SOD-523"
    assert P["esd321"]["vrwm_v"] >= 3.3 * 1.015
    assert P["esd321"]["vhold_typ_v"] > 3.3 * 1.015     # a strike cannot latch it on


def test_the_dose_bnc_has_a_cdsod323_t08lc_from_its_centre_to_the_shell(nl, refs):
    """Bidirectional, VWM 8 V: above the 5.25 V the AHCT buffer can drive (dose_out.cir)."""
    d, j = refs["DOSE_TVS"], refs["DOSE_BNC"]
    assert nl.comps[d] == ("CDSOD323-T08LC", "Device:D_TVS")
    assert {nl.net_of(d, "1"), nl.net_of(d, "2")} == {nl.net_of(j, "1"), "GND"}
    assert g.build()[0].sch.footprints[d] == "Diode_SMD:D_SOD-323"
    assert P["cdsod323_t08lc"]["vwm_v"] > 5.25


def test_barcode_bnc_centre_is_the_connector_the_100_ohm_and_the_clamp(nl, refs):
    centre = nl.net_of(refs["BARCODE_BNC"], "1")
    parts = sorted(nl.comps[r] for r, _ in nl.nets[centre])
    assert parts == sorted([nl.comps[refs["BARCODE_BNC"]], ("100", "Device:R"),
                            ("ESD321DYAR", "Device:D_TVS")])


# --- parts that every IC and every BNC carries -----------------------------------

def test_every_bnc_is_the_pcb_mount_footprint(refs):
    s, _ = g.build()
    for key in ("DOSE_BNC", "WITNESS_BNC", "BARCODE_BNC"):
        assert s.sch.footprints[refs[key]] == BNC_FP, key


@pytest.mark.parametrize("key", ["DOSE_BUF", "RWD_BUF", "WITNESS_BUF", "BARCODE_BUF"])
def test_every_logic_ic_has_its_bypass_capacitor(nl, refs, key):
    u = refs[key]
    pins = AHCT if key == "DOSE_BUF" else LVC
    rail = nl.net_of(u, pins["VCC"])
    caps = [r for r, _ in nl.nets[rail] if r == refs["BYPASS"][key]]
    assert len(caps) == 1
    c = caps[0]
    assert nl.comps[c][0].startswith("100nF")
    assert {nl.net_of(c, "1"), nl.net_of(c, "2")} == {rail, "GND"}


def test_unused_pins_carry_no_connect(nl, refs):
    """The LVC1G17's pin 1 is N.C. (SCES351Y s4): nothing may land on it."""
    for key in ("RWD_BUF", "WITNESS_BUF", "BARCODE_BUF"):
        net = nl.net_of(refs[key], LVC["NC"])
        assert net.startswith("unconnected-"), (key, net)


# --- the sheet's nets ------------------------------------------------------------

def test_contract_nets_are_the_plans_reward_class():
    assert g.CONTRACT_NETS == REWARD_NETS


def test_label_set_is_exactly_contract_plus_consumed_plus_local():
    labels = g.label_names(g.render())
    assert not (g.CONTRACT_NETS & g.CONSUMED_NETS)
    assert not ((g.CONTRACT_NETS | g.CONSUMED_NETS) & g.LOCAL_NETS)
    assert labels == g.CONTRACT_NETS | g.CONSUMED_NETS | g.LOCAL_NETS
    assert g.CONTRACT_NETS | g.CONSUMED_NETS <= PLAN_NETS
    assert not (g.LOCAL_NETS & PLAN_NETS)


def test_sheet_on_disk_carries_this_generators_labels():
    on_disk = (REPO / "hardware" / "carrier" / "sheets" / SHEET).read_text()
    assert g.label_names(on_disk) == g.label_names(g.render())


# --- ERC -------------------------------------------------------------------------

def test_root_erc_has_no_errors():
    errors = erc_violations("error")
    assert errors == [], [v["description"] for v in errors]


def test_no_reward_net_is_an_isolated_label():
    """pi_mcu labelled DOSE_MCU, DOSE_OE and RWD_CMD with nothing at the other end. This
    sheet completes them, so none of the reward nets may still be isolated."""
    isolated = [it["description"] for v in erc_violations("warning")
                if v["type"] == "isolated_pin_label" for it in v["items"]]
    for net in REWARD_NETS:
        assert not any(f"'{net}'" in d for d in isolated), (net, isolated)
