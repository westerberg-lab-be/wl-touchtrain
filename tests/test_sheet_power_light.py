"""The power_light sheet (hardware/gen/gen_carrier_power_light.py): the +12V input with its
fuse and reverse-polarity diode, the +3V3 LDO off the Pi's +5V, and the three low-side
switches for the status light.

Connectivity is KiCad's own netlist (carrier_netlist.py). The values are checked against
datasheet-params.toml, and the light's ratings arithmetic is done here from the same keys
the generator cites.
"""
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "hardware" / "gen"))
sys.path.insert(0, str(REPO / "tests"))

import gen_carrier_power_light as g  # noqa: E402
from carrier_netlist import netlist  # noqa: E402
from test_sheet_pi_mcu import PLAN_NETS  # noqa: E402

P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
D = P["design"]


@pytest.fixture(scope="module")
def nl():
    return netlist()


@pytest.fixture(scope="module")
def refs():
    """The references the generator assigns (deterministic: seeded from pi_mcu on disk)."""
    return g.build()[1]


def only(nl, lib_part):
    refs = nl.refs(lib_part)
    assert len(refs) == 1, (lib_part, refs)
    return refs[0]


def other_pin(pin):
    return "2" if pin == "1" else "1"


# --- +12V: fuse, then reverse-polarity protection ---------------------------

def test_12v_input_passes_the_fuse_then_the_diode(nl, refs):
    # Not only(Conn_01x02): the sensors sheet's camera input is a second 2-pole (Task 11).
    j = refs["J12V"]
    assert nl.comps[j][1] == "Connector_Generic:Conn_01x02"
    # Not only(Polyfuse): the sensors sheet fuses the front module's +5V too (R41, Task 11).
    f = refs["FUSE"]
    assert nl.comps[f][1] == "Device:Polyfuse"
    d = only(nl, "Device:D_Schottky")
    assert nl.comps[f][0] == "MF-MSMF050/24X"
    assert nl.comps[d][0] == "MBRS140T3G"
    raw = nl.net_of(j, "1")
    assert nl.net_of(j, "2") == "GND"
    # The input pin reaches nothing but the fuse.
    assert {r for r, _ in nl.nets[raw]} == {j, f}
    fused = nl.net_of(f, other_pin([p for r, p in nl.nets[raw] if r == f][0]))
    # The fused node reaches nothing but the diode's anode (pin 2, A).
    assert nl.nets[fused] == {(f, "1") if (f, "2") in nl.nets[raw] else (f, "2"), (d, "2")}
    assert nl.net_of(d, "1") == "+12V"


def test_fuse_and_diode_ratings_cover_the_light():
    load_a = P["patlite_le"]["power_w_le301"] / P["patlite_le"]["supply_v"]
    fuse = P["mf_msmf050_24x"]
    assert fuse["ihold_a_85c"] > load_a                    # 0.25 A > 0.183 A
    assert fuse["itrip_a_23c"] <= P["patlite_le"]["fuse_a"]  # trips by Patlite's 1 A
    assert fuse["vmax_v"] >= P["patlite_le"]["supply_v"]
    assert P["mbrs140"]["if_av_a"] > load_a
    assert P["mbrs140"]["vrrm_v"] > P["patlite_le"]["supply_v"]


def test_12v_is_only_the_diode_cathode_the_bulk_cap_and_the_light_common(nl, refs):
    """Nothing but the series diode drives +12V, so it never exceeds the input; and it goes
    only to the bulk capacitor and the light's common wire, never toward the front module."""
    # The fibre revision's one new consumer (owner-approved, carrier-fibre spec s2.4, R82):
    # the +5V_FIB regulator's IN and EN (tied to IN) and its input capacitor, on the fibre sheet.
    import gen_carrier_fibre as fibre
    frefs = fibre.build()[1]
    reg = {k: str(v) for k, v in P["tps7b8150"]["pins_drv"].items() if k in ("IN", "EN")}
    (cin_pin,) = [p for r, p in nl.nets["+12V"] if r == frefs["REG5_CIN"]]
    fib = {(frefs["REG5"], reg["IN"]), (frefs["REG5"], reg["EN"]), (frefs["REG5_CIN"], cin_pin)}
    assert nl.nets["+12V"] == {(refs["DREV"], "1"), (refs["C12V"], "1"), (refs["JLIGHT"], "1")} | fib


# --- +3V3 from +5V through an LDO ----------------------------------------------

def test_3v3_comes_from_5v_through_the_ldo(nl):
    u = only(nl, "Regulator_Linear:AP2112K-3.3")
    pins = P["ap2112k_3v3"]["pins_sot25"]
    assert nl.net_of(u, str(pins["VIN"])) == "+5V"
    assert nl.net_of(u, str(pins["EN"])) == "+5V"
    assert nl.net_of(u, str(pins["GND"])) == "GND"
    assert nl.net_of(u, str(pins["VOUT"])) == "+3V3"
    # The LDO's output is the only power output on +3V3.
    assert [(r, p) for r, p in nl.nets["+3V3"] if r == u] == [(u, str(pins["VOUT"]))]
    assert nl.pintype[(u, str(pins["VOUT"]))] == "power_out"
    others = {n for n in nl.nets["+3V3"] if n != (u, str(pins["VOUT"]))}
    assert all(nl.pintype[n] != "power_out" for n in others), (
        [n for n in others if nl.pintype[n] == "power_out"])


@pytest.mark.parametrize("rail", ["+5V", "+3V3"])
def test_ldo_input_and_output_each_have_their_datasheet_capacitor(nl, refs, rail):
    want = P["ap2112k_3v3"]["cin_uf" if rail == "+5V" else "cout_uf"]
    caps = [r for r, _ in nl.nets[rail]
            if nl.comps[r][1] == "Device:C" and r in refs["LDO_CAPS"]]
    assert len(caps) == 1
    c = caps[0]
    assert nl.comps[c][0].startswith(f"{want:g}uF")
    pins = [p for r, p in nl.nets[rail] if r == c]
    assert nl.net_of(c, other_pin(pins[0])) == "GND"


# --- the light -------------------------------------------------------------------

@pytest.mark.parametrize("colour", ["R", "G", "A"])
def test_each_colour_is_a_low_side_nmos_with_series_and_pulldown(nl, refs, colour):
    q = refs["LIGHT_FETS"][colour]
    pins = {k: str(v) for k, v in P["ao3400a"]["pins"].items()}
    assert nl.comps[q] == ("AO3400A", "wl-touchtrain:AO3400A")
    assert nl.net_of(q, pins["S"]) == "GND"
    gate = nl.net_of(q, pins["G"])
    others = {r for r, _ in nl.nets[gate]} - {q}
    assert len(others) == 2
    series = [r for r in others if any(nl.net_of(r, p) == f"LIGHT_{colour}" for p in "12")]
    pulldown = [r for r in others if any(nl.net_of(r, p) == "GND" for p in "12")]
    assert len(series) == 1 and len(pulldown) == 1
    assert nl.comps[series[0]] == ("100", "Device:R")
    assert nl.comps[pulldown[0]] == ("10k", "Device:R")
    # The drain goes to the light's wire for this colour and nowhere else.
    drain = nl.net_of(q, pins["D"])
    j = only(nl, "Connector_Generic:Conn_01x04")
    assert nl.nets[drain] == {(q, pins["D"]), (j, str(g.LIGHT_PINS[colour]))}


def test_light_common_is_12v(nl):
    j = only(nl, "Connector_Generic:Conn_01x04")
    assert nl.net_of(j, str(g.LIGHT_PINS["COMMON"])) == "+12V"


def test_gate_drive_and_current_are_inside_the_ao3400a_ratings():
    q = P["ao3400a"]
    rs, rpd = D["light_gate_series_ohm"], D["light_gate_pulldown_kohm"] * 1000
    vgate = P["rp2350"]["voh_min_v"] * rpd / (rpd + rs)
    assert vgate >= 2.5                              # RDS(on) guaranteed at VGS 2.5 V
    assert vgate < q["vgs_max_v"]
    for key in ("signal_ma_red", "signal_ma_amber", "signal_ma_green"):
        i_a = P["patlite_le"][key] / 1000
        assert i_a < q["rds_on_2v5_test_id_a"] < q["id_max_a_70c"]
        assert i_a ** 2 * q["rds_on_max_mohm_2v5"] / 1000 < 0.001   # < 1 mW
    assert P["patlite_le"]["supply_v"] < q["vds_max_v"]


# --- the sheet's nets ------------------------------------------------------

def test_contract_nets_are_power_and_light():
    assert g.CONTRACT_NETS == {"+12V", "+5V", "+3V3", "GND", "LIGHT_R", "LIGHT_G", "LIGHT_A"}


def test_label_set_is_exactly_contract_plus_consumed_plus_local():
    labels = g.label_names(g.render())
    assert not (g.CONTRACT_NETS & g.CONSUMED_NETS)
    assert not ((g.CONTRACT_NETS | g.CONSUMED_NETS) & g.LOCAL_NETS)
    assert labels == g.CONTRACT_NETS | g.CONSUMED_NETS | g.LOCAL_NETS
    assert g.CONTRACT_NETS | g.CONSUMED_NETS <= PLAN_NETS
    assert not (g.LOCAL_NETS & PLAN_NETS)


def test_sheet_on_disk_carries_this_generators_labels():
    on_disk = (REPO / "hardware" / "carrier" / "sheets" / "power_light.kicad_sch").read_text()
    assert g.label_names(on_disk) == g.label_names(g.render())
