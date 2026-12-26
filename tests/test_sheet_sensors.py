"""The sensors sheet (hardware/gen/gen_carrier_sensors.py): the photodiode chain to PD_COMP,
the lick front end to LICK, the isolated camera exposure input to CAM_FRAME, and the front
module's two connectors (the M12 for the lick module, the XLR for the photodiode: ruling R44).

Connectivity is KiCad's own netlist of the whole carrier (carrier_netlist.py), so a label one
grid step off its pin fails here. The Pi pins are found from datasheet-params.toml (the Pi
header table), not from this sheet's generator, so these tests also check that this sheet's
labels meet pi_mcu's at the right header pins.

The photodiode chain's dynamics (one clean edge, the hysteresis band) are in
tests/test_spice_pd.py.
"""
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "hardware" / "gen"))
sys.path.insert(0, str(REPO / "tests"))

import gen_carrier_sensors as g  # noqa: E402
from carrier_netlist import erc_violations, netlist  # noqa: E402
from test_sheet_pi_mcu import PLAN_NETS  # noqa: E402

P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
D = P["design"]
SHEET = "sensors.kicad_sch"
SENSOR_NETS = {"PD_COMP", "LICK", "CAM_FRAME"}
LVC = {k: str(v) for k, v in P["sn74lvc1g17"]["pins_dbv"].items()}
CMP = {k: str(v) for k, v in P["tlv3201"]["pins_dbv"].items()}
OPA = {k: str(v) for k, v in P["opa376"]["pins_dbv"].items()}
TLP = {k: str(v) for k, v in P["tlp291"]["pins"].items()}
B54 = {k: str(v) for k, v in P["bat54s"]["pins_sot23_bat54"].items()}
B54S = {k: str(v) for k, v in P["bat54s"]["pins_sot23_bat54s"].items()}
FM = {k: str(v) for k, v in D["front_module_pins"].items()}
PDJ = {k: str(v) for k, v in D["pd_pins"].items()}
RAILS = {"+12V", "+5V", "+3V3", "GND"}


@pytest.fixture(scope="module")
def nl():
    return netlist()


@pytest.fixture(scope="module")
def refs():
    """The references the generator assigns (deterministic: seeded from the sheets before it)."""
    return g.build()[1]


@pytest.fixture(scope="module")
def pi(nl):
    (j,) = nl.refs("Connector:Raspberry_Pi_4")
    return j


def phys(gpio: int) -> str:
    return str(P["rpi_header"]["gpio_pins"][str(gpio)])


def value_si(value: str) -> float:
    """'200k' -> 2e5, '22pF C0G' -> 22e-12, '1uF X7R' -> 1e-6, '4.7k' -> 4700."""
    v = value.split()[0]
    for unit in ("F",):
        v = v.removesuffix(unit)
    mult = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "M": 1e6}
    return float(v[:-1]) * mult[v[-1]] if v[-1] in mult else float(v)


def two_pin_between(nl, a: str, b: str, lib: str = "Device:R") -> list[str]:
    """Two-pin parts of `lib` with one pin on net `a` and the other on net `b`."""
    hits = []
    for r, p in nl.nets[a]:
        if nl.comps[r][1] == lib:
            q = "2" if p == "1" else "1"
            if nl.net_of(r, q) == b:
                hits.append(r)
    return hits


def other_end(nl, r: str, net: str) -> str:
    (p,) = [p for rr, p in nl.nets[net] if rr == r]
    return nl.net_of(r, "2" if p == "1" else "1")


# --- the front-module connector ------------------------------------------------------

def test_front_module_connector_carries_only_its_allocated_nets(nl, refs):
    """Ruling R44: the M12 carries the lick module only: the fused +5 V, the lick signal and
    two grounds, and since ruling R129 the flicker for its lamp. 1, 2 and 6 are spare and
    unconnected; no photodiode net reaches it."""
    j = refs["FRONT"]
    assert nl.comps[j][1] == "Connector_Generic:Conn_01x08"
    assert nl.net_of(j, FM["LICK_5V"]) == "FM_5V"
    assert nl.net_of(j, FM["LICK_GND"]) == "GND"
    assert nl.net_of(j, FM["GUARD_GND"]) == "GND"
    assert nl.net_of(j, FM["LICK_OUT"]) == "LICK_RAW"
    assert nl.net_of(j, FM["LICK_MOD"]) == "LICK_MOD" and FM["LICK_MOD"] == "4"
    spares = {str(n) for n in range(1, 9)} - set(FM.values())
    assert spares == {"1", "2", "6"}
    for spare in spares:
        assert nl.net_of(j, spare).startswith("unconnected-"), spare
    assert {nl.net_of(j, str(n)) for n in range(1, 9)} - {"FM_5V", "GND", "LICK_RAW", "LICK_MOD"} \
        == {nl.net_of(j, s) for s in spares}


def test_the_lick_flicker_is_dark_by_itself_and_clamped_at_the_connector(nl, refs):
    """R129: a square wave for a lick sensor whose receiver hears only 38 kHz. Until firmware
    drives GPIO23 the pad is an input, and 100 kOhm to GND keeps the line LOW: the pad's and
    the clamp's leakage lift it by 0.3 V at most, under any logic input's LOW. The clamp is a T08LC and not an ESD321, for
    R51's reason: the line shares the cable with FM_5V and must take 5 V."""
    pd, tvs = refs["LICK_MOD_PD"], refs["LICK_MOD_TVS"]
    assert value_si(nl.comps[pd][0]) == D["lick_mod_pulldown_kohm"] * 1e3 == 100e3
    assert {nl.net_of(pd, "1"), nl.net_of(pd, "2")} == {"LICK_MOD", "GND"}
    assert nl.comps[tvs] == ("CDSOD323-T08LC", "Device:D_TVS")
    assert {nl.net_of(tvs, "1"), nl.net_of(tvs, "2")} == {"LICK_MOD", "GND"}
    assert P["cdsod323_t08lc"]["vwm_v"] > D["vbus_max_v"]
    leak = (P["rp2350"]["iin_max_ua"] + P["cdsod323_t08lc"]["id_max_ua_vwm"]) * 1e-6
    assert leak * D["lick_mod_pulldown_kohm"] * 1e3 <= P["rp2350"]["vil_max_v"] / 2
    # Driven, 100 kOhm behind 330 Ohm costs 0.3 % of the level.
    assert P["rp2350"]["voh_min_v"] * 100e3 / (100e3 + D["lick_mod_series_ohm"]) >= 2.6


def test_photodiode_connector_carries_exactly_pd_k_pd_bias_and_the_shield(nl, refs):
    """Ruling R44: PD_K and PD_BIAS on their own 3-pole header, pin n to the NC3FD-LX-BAG's
    pin n: 1 the 8761's drain to GND (the shield's only bond), 2 PD_K, 3 PD_BIAS."""
    j = refs["PD_J"]
    assert nl.comps[j][1] == "Connector_Generic:Conn_01x03"
    assert PDJ == {"SHIELD": "1", "PD_K": "2", "PD_A": "3"}
    assert nl.net_of(j, PDJ["SHIELD"]) == "GND"
    assert nl.net_of(j, PDJ["PD_K"]) == "PD_K"
    assert nl.net_of(j, PDJ["PD_A"]) == "PD_BIAS"
    assert P["neutrik_nc3fd_lx_bag"]["poles"] == 3


def test_pd_k_and_pd_bias_reach_no_connector_but_the_photodiodes(nl, refs):
    """R44: the photodiode's nets leave the board on the photodiode connector only, and the
    lick nets never touch it."""
    for net in ("PD_K", "PD_BIAS"):
        conns = {r for r, _ in nl.nets[net] if nl.comps[r][1].startswith("Connector")}
        assert conns == {refs["PD_J"]}, (net, conns)
    for net in ("LICK_RAW", "FM_5V"):
        assert not any(r == refs["PD_J"] for r, _ in nl.nets[net]), net


def test_photodiode_connector_footprint_and_the_cited_parts(refs):
    """The NC3FD-LX-BAG is a panel receptacle with solder cups, wired to the board by an 8761
    pigtail, so the board carries a 3-pole pluggable header [call]."""
    s, _ = g.build()
    assert s.sch.footprints[refs["PD_J"]] == g.FP_PD
    cab, xlr = P["belden_8761"], P["neutrik_nc3fd_lx_bag"]
    assert cab["sha256"] and xlr["sha256"]
    assert "100 %" in cab["shield"] and "drain" in cab["shield"]


def test_front_module_5v_is_fused_and_reaches_only_the_connector(nl, refs):
    """R41: +5V -> MF-MSMF014 -> FM_5V -> the connector's pin, nothing else on that side.
    Hold >= 2 x the front module's load at the carrier's 40 C; trip <= the M12's 2 A."""
    f, j = refs["FM_FUSE"], refs["FRONT"]
    assert nl.comps[f] == ("MF-MSMF014", "Device:Polyfuse")
    assert {nl.net_of(f, "1"), nl.net_of(f, "2")} == {"+5V", "FM_5V"}
    assert {r for r, _ in nl.nets["FM_5V"]} == {f, j, refs["FM_5V_TVS"]}     # + R46 clamp
    assert (j, FM["LICK_5V"]) in nl.nets["FM_5V"]
    assert not any(r == j for r, _ in nl.nets["+5V"])
    fuse, bb = P["mf_msmf014"], P["adafruit_breakbeam"]
    load_a = (bb["emitter_ma_5v"] + bb["receiver_ma_5v_assumed"]) / 1e3
    assert load_a == pytest.approx(D["fm_5v_load_ma"] / 1e3)
    assert D["carrier_ambient_max_c"] <= 40.0
    assert fuse["ihold_a_40c"] >= 2 * load_a
    assert fuse["itrip_a_23c"] <= P["phoenix_1556854"]["rated_a_40c"]
    assert fuse["itrip_a_23c"] <= P["phoenix_1407285"]["rated_a"]
    assert fuse["vmax_v"] >= 5.5
    assert load_a * fuse["r1max_ohm"] < 0.5                  # the sensor still sees > 4.5 V


def test_every_front_module_conductor_is_at_most_12v(nl, refs):
    """Spec s5.2: nothing above 12 V in the front module. Every pin's net on both connectors
    is one whose highest level is known from this design, and none is +12V. PD_K and PD_BIAS
    sit at the TIA's inputs (<= +3V3), LICK_RAW is pulled to +3V3, and FM_5V is the Pi's
    5 V, fused."""
    level = {"GND": 0.0, "FM_5V": 5.0, "PD_K": 3.3, "PD_BIAS": 3.3, "LICK_RAW": 3.3, "LICK_MOD": 3.3}
    nets = {nl.net_of(refs["FRONT"], str(p)) for p in range(1, 9)} \
        | {nl.net_of(refs["PD_J"], str(p)) for p in range(1, 4)}
    assert "+12V" not in nets
    for net in nets:
        if net.startswith("unconnected-"):
            continue
        assert net in level, net
        assert level[net] <= 12.0
    # PD_BIAS and LICK_RAW reach no rail above +3V3 through a two-pin part.
    for net in ("PD_BIAS", "LICK_RAW", "PD_K"):
        for r, _ in nl.nets[net]:
            if nl.comps[r][1] in ("Device:R", "Device:C"):
                assert other_end(nl, r, net) not in ("+5V", "FM_5V", "+12V"), (net, r)


def test_front_module_connector_footprint_is_the_wire_to_board_header(refs):
    """1556854 is a panel feed-through with solder cups, wired to the board (part-selection
    s11), so the board carries an 8-pole pluggable header [call]."""
    s, _ = g.build()
    assert s.sch.footprints[refs["FRONT"]] == g.FP_FRONT


# --- the photodiode chain ---------------------------------------------------------------

def test_tia_is_the_opa376_on_3v3(nl, refs):
    u = refs["TIA"]
    assert nl.comps[u] == ("OPA376AIDBVR", "Amplifier_Operational:OPA376xxDBV")
    assert nl.net_of(u, OPA["VPLUS"]) == "+3V3"
    assert nl.net_of(u, OPA["VMINUS"]) == "GND"
    assert nl.net_of(u, OPA["INN"]) == "PD_INN"          # PD_K (the cathode) through 1 kOhm
    assert nl.net_of(u, OPA["INP"]) == "PD_BIAS"         # the photodiode anode, biased
    assert nl.net_of(u, OPA["OUT"]) == "PD_TIA"


def test_tia_feedback_is_rf_parallel_cf(nl, refs):
    """Rf and Cf return to IN- (PD_INN), on the amplifier's side of R49's resistor."""
    (rf,) = two_pin_between(nl, "PD_TIA", "PD_INN", "Device:R")
    (cf,) = two_pin_between(nl, "PD_TIA", "PD_INN", "Device:C")
    assert value_si(nl.comps[rf][0]) == D["pd_rf_kohm"] * 1e3
    assert value_si(nl.comps[cf][0]) == pytest.approx(D["pd_cf_pf"] * 1e-12)
    assert "C0G" in nl.comps[cf][0]
    # PD_INN: the TIA's inverting input, Rf, Cf and the series resistor. Nothing else.
    (rs,) = two_pin_between(nl, "PD_K", "PD_INN", "Device:R")
    assert {r for r, _ in nl.nets["PD_INN"]} == {refs["TIA"], rf, cf, rs}


def test_pd_k_reaches_in_minus_through_1k_and_holds_only_the_connector_and_its_clamp(nl, refs):
    """Ruling R49: J9's PD_K pin and its ESD321 on one side of a 1 kOhm, the OPA376's IN- on
    the other. The resistor bounds IN- current behind the clamp (test_spice_pd.py)."""
    (rs,) = two_pin_between(nl, "PD_K", "PD_INN", "Device:R")
    assert rs == refs["PD_RS"]
    assert value_si(nl.comps[rs][0]) == D["pd_k_series_ohm"] == 1000.0
    assert g.build()[0].sch.footprints[rs] == "Resistor_SMD:R_0603_1608Metric"
    assert {r for r, _ in nl.nets["PD_K"]} == {refs["PD_J"], refs["PD_K_ESD"], rs}


def test_pd_bias_is_a_stiff_divider_held_by_a_capacitor(nl, refs):
    """The anode and the TIA's IN+ sit at ~0.39 V, so a saturated TIA cannot pull its IN-
    below (V-) - 0.1 V (OPA376 VCM, SBOS406G s7.7) through the photodiode's forward drop."""
    (top,) = two_pin_between(nl, "+3V3", "PD_BIAS")
    (bot,) = two_pin_between(nl, "PD_BIAS", "GND")
    (cb,) = two_pin_between(nl, "PD_BIAS", "GND", "Device:C")
    assert value_si(nl.comps[top][0]) == D["pd_bias_top_kohm"] * 1e3
    assert value_si(nl.comps[bot][0]) == D["pd_bias_bottom_kohm"] * 1e3
    assert value_si(nl.comps[cb][0]) == pytest.approx(D["pd_bias_cap_uf"] * 1e-6)
    vb = 3.3 * D["pd_bias_bottom_kohm"] / (D["pd_bias_top_kohm"] + D["pd_bias_bottom_kohm"])
    # Above the BPW34's open-circuit voltage (350 mV at Ik 47 uA) less the 0.1 V the
    # OPA376's input may go below V-, so the forward-biased diode keeps IN- in range.
    assert vb >= P["bpw34"]["vo_mv_1mw"] * 1e-3 - P["opa376"]["vcm_below_vminus_v"]
    assert {r for r, _ in nl.nets["PD_BIAS"]} == {refs["PD_J"], refs["TIA"], top, bot, cb,
                                                  refs["PD_BIAS_ESD"]}


def test_comparator_is_the_tlv3201_noninverting_with_external_hysteresis(nl, refs):
    """TLV3201 s8.1.2.2 (Figure 8-5): VIN -> R1 -> IN+, R2 from OUT to IN+, VREF on IN-."""
    u = refs["CMP"]
    assert nl.comps[u] == ("TLV3201AIDBVR", "wl-xarcade:TLV3201")
    assert nl.net_of(u, CMP["VCC"]) == "+3V3"
    assert nl.net_of(u, CMP["GND"]) == "GND"
    assert nl.net_of(u, CMP["INP"]) == "PD_HYS"
    assert nl.net_of(u, CMP["INN"]) == "PD_VTH"
    assert nl.net_of(u, CMP["OUT"]) == "PD_COMP"
    (r1,) = two_pin_between(nl, "PD_TIA", "PD_HYS")
    (r2,) = two_pin_between(nl, "PD_COMP", "PD_HYS")
    assert value_si(nl.comps[r1][0]) == D["pd_hys_in_kohm"] * 1e3
    assert value_si(nl.comps[r2][0]) == D["pd_hys_fb_kohm"] * 1e3
    assert {r for r, _ in nl.nets["PD_HYS"]} == {u, r1, r2}
    # PD_TIA: the TIA output, Rf, Cf, R1 and the bench's test pad (R130).
    assert len({r for r, _ in nl.nets["PD_TIA"]}) == 5
    assert ("TP5", "1") in nl.nets["PD_TIA"]


def test_threshold_is_a_trimmer_between_two_fixed_resistors(nl, refs):
    """Plan Task 4 / part-selection s8.1: the threshold is on a trimmer. The fixed ends keep
    the wiper inside the band the photocurrent range needs (test_spice_pd.py)."""
    pot = refs["VTH_POT"]
    assert nl.comps[pot][1] == "Device:R_Potentiometer_Trim"
    assert value_si(nl.comps[pot][0]) == D["pd_vth_pot_kohm"] * 1e3
    assert nl.net_of(pot, "2") == "PD_VTH"                       # the wiper
    top_end, bot_end = nl.net_of(pot, "1"), nl.net_of(pot, "3")
    (rt,) = two_pin_between(nl, "+3V3", top_end)
    (rb,) = two_pin_between(nl, bot_end, "GND")
    assert value_si(nl.comps[rt][0]) == D["pd_vth_top_kohm"] * 1e3
    assert value_si(nl.comps[rb][0]) == D["pd_vth_bottom_kohm"] * 1e3
    (cv,) = two_pin_between(nl, "PD_VTH", "GND", "Device:C")
    assert value_si(nl.comps[cv][0]) == pytest.approx(D["pd_vth_cap_nf"] * 1e-9)
    assert {r for r, _ in nl.nets["PD_VTH"]} == {pot, refs["CMP"], cv}


def test_pd_comp_is_the_comparator_output_its_feedback_and_pi_gpio20_only(nl, refs, pi):
    u = refs["CMP"]
    (r2,) = two_pin_between(nl, "PD_COMP", "PD_HYS")
    assert {r for r, _ in nl.nets["PD_COMP"]} == {u, r2, pi}
    assert (pi, phys(20)) in nl.nets["PD_COMP"]
    assert (u, CMP["OUT"]) in nl.nets["PD_COMP"]


# --- the lick front end --------------------------------------------------------------------

def test_lick_front_end_pullup_1k_bat54s_schmitt(nl, refs, pi):
    """part-selection s9.1: the open collector is pulled up on the carrier with 10 kOhm to
    +3V3, then 1 kOhm (ruling R52; was 100 Ohm) -> BAT54S -> 74LVC1G17 -> LICK. The 5 V never
    reaches the signal."""
    (rpu,) = two_pin_between(nl, "+3V3", "LICK_RAW")
    assert value_si(nl.comps[rpu][0]) == P["adafruit_breakbeam"]["pullup_suggested_kohm"] * 1e3
    (rs,) = two_pin_between(nl, "LICK_RAW", "LICK_IN")
    assert value_si(nl.comps[rs][0]) == D["lick_series_ohm"] == 1000.0
    assert {r for r, _ in nl.nets["LICK_RAW"]} == {refs["FRONT"], rpu, rs, refs["LICK_TVS"]}
    d = refs["LICK_CLAMP"]
    assert nl.comps[d] == ("BAT54S-7-F", "Diode:BAT54S")
    assert nl.net_of(d, B54S["COM"]) == "LICK_IN"
    assert nl.net_of(d, B54S["A"]) == "GND"
    assert nl.net_of(d, B54S["K"]) == "+3V3"
    u = refs["LICK_BUF"]
    assert nl.comps[u] == ("SN74LVC1G17DBVR", "74xGxx:74LVC1G17")
    assert nl.net_of(u, LVC["A"]) == "LICK_IN"
    assert nl.net_of(u, LVC["VCC"]) == "+3V3"
    assert {r for r, _ in nl.nets["LICK_IN"]} == {rs, d, u}
    assert nl.nets["LICK"] == {(u, LVC["Y"]), (pi, phys(24))}


# --- the camera exposure input (rulings R22, R26; part-selection s9.2) -------------------

LED_SIDE = {"CAM_IN_P", "CAM_IN_N", "CAM_LED_A"}


def test_camera_connector_carries_only_the_led_anode_and_cathode(nl, refs):
    j = refs["CAM_J"]
    assert nl.comps[j][1] == "Connector_Generic:Conn_01x02"
    assert {nl.net_of(j, "1"), nl.net_of(j, "2")} == {"CAM_IN_P", "CAM_IN_N"}


def test_camera_led_side_series_r_shunt_and_reverse_diode(nl, refs):
    (rs,) = two_pin_between(nl, "CAM_IN_P", "CAM_LED_A")
    assert value_si(nl.comps[rs][0]) == D["cam_in_rs_ohm"]
    (rsh,) = two_pin_between(nl, "CAM_LED_A", "CAM_IN_N")
    assert value_si(nl.comps[rsh][0]) == D["cam_in_rsh_ohm"]
    d = refs["CAM_DR"]
    assert nl.comps[d][0] == "BAT54-7-F"
    # Antiparallel to the LED: its anode on the LED's cathode, its cathode on the anode.
    assert nl.net_of(d, B54["A"]) == "CAM_IN_N"
    assert nl.net_of(d, B54["K"]) == "CAM_LED_A"
    assert nl.net_of(d, B54["NC"]).startswith("unconnected-")
    u = refs["CAM_OPTO"]
    assert nl.comps[u] == ("TLP291(GB-TP,SE", "Isolator:TLP291")
    assert nl.net_of(u, TLP["ANODE"]) == "CAM_LED_A"
    assert nl.net_of(u, TLP["CATHODE"]) == "CAM_IN_N"


def test_camera_input_has_a_t24lc_across_the_pair_and_nothing_to_carrier_ground(nl, refs):
    """R46: a bidirectional CDSOD323-T24LC from CAM_IN_P to CAM_IN_N at the connector. VWM
    24 V covers the 24 V input either way round; across the pair it leaves the input
    floating (the isolation walk below still passes)."""
    d = refs["CAM_TVS"]
    assert nl.comps[d] == ("CDSOD323-T24LC", "Device:D_TVS")
    assert {nl.net_of(d, "1"), nl.net_of(d, "2")} == {"CAM_IN_P", "CAM_IN_N"}
    t = P["cdsod323_t24lc"]
    assert t["bidirectional"] and t["vwm_v"] >= D["cam_in_vin_max_v"]
    assert g.build()[0].sch.footprints[d] == "Diode_SMD:D_SOD-323"


ESD321 = {k: str(v) for k, v in P["esd321"]["pins_dya"].items()}


@pytest.mark.parametrize("net,key", [("PD_K", "PD_K_ESD"), ("PD_BIAS", "PD_BIAS_ESD")])
def test_low_voltage_connector_lines_have_an_esd321_to_gnd(nl, refs, net, key):
    """R46: 0.9 pF, <= 50 nA across temperature. PD_K's figure is in test_spice_pd.py."""
    d = refs[key]
    assert nl.comps[d] == ("ESD321DYAR", "Device:D_TVS")
    assert nl.net_of(d, ESD321["IO"]) == net
    assert nl.net_of(d, ESD321["GND"]) == "GND"
    assert g.build()[0].sch.footprints[d] == "Diode_SMD:D_SOD-523"


@pytest.mark.parametrize("net,key", [("FM_5V", "FM_5V_TVS"), ("LICK_RAW", "LICK_TVS")])
def test_the_m12_lines_have_a_t08lc_to_gnd(nl, refs, net, key):
    """R46, R51: FM_5V (pin 3) and LICK_RAW (pin 5) share the M12 cable, so either may sit at
    5 V. Both get the T08LC: VWM 8 V, so a short between them leaves it off. (An ESD321,
    VBRF 4.5 V min, would be held in breakdown through the polyfuse.)"""
    d = refs[key]
    assert nl.comps[d] == ("CDSOD323-T08LC", "Device:D_TVS")
    assert {nl.net_of(d, "1"), nl.net_of(d, "2")} == {net, "GND"}
    assert g.build()[0].sch.footprints[d] == "Diode_SMD:D_SOD-323"
    assert P["cdsod323_t08lc"]["vwm_v"] > 5.25 > P["esd321"]["vbr_min_v"]


def test_the_lick_front_end_tolerates_5v_on_lick_raw(nl, refs):
    """R51, R52: a short from FM_5V (5.25 V taken) to LICK_RAW. The pull-up passes 0.2 mA
    back into +3V3. The 1 kOhm and the BAT54S's upper diode pass <= (5.25 - 3.25) / 1k =
    2.0 mA (the diode drop taken as 0; ~1.7 mA at a 0.3 V drop) and hold LICK_IN within 0.40 V
    of +3V3 (DS11005 VF <= 400 mV at 10 mA, which bounds the 2 mA case; the 1 mA row's 320 mV
    does not). The SN74LVC1G17's input takes 5.5 V at any VCC
    (SCES351Y s5.3), so even LICK_RAW itself would be in range. All the short costs +3V3 is
    <= 2.2 mA of back-feed, which the AP2112K cannot sink: at 100 Ohm it was ~20 mA."""
    v5, v33 = 5.25, 3.3 * 0.985
    (rpu,) = two_pin_between(nl, "+3V3", "LICK_RAW")
    (rs,) = two_pin_between(nl, "LICK_RAW", "LICK_IN")
    i_pu = (v5 - v33) / value_si(nl.comps[rpu][0])
    i_d = (v5 - v33) / value_si(nl.comps[rs][0])
    assert i_pu < 0.25e-3
    assert i_d == pytest.approx(2.0e-3, abs=0.01e-3)
    assert i_d < P["bat54s"]["io_ma"] * 1e-3
    assert i_pu + i_d < 2.25e-3                      # the whole back-feed into +3V3
    assert (v5 - v33 - 0.3) / value_si(nl.comps[rs][0]) == pytest.approx(1.7e-3, abs=0.01e-3)
    assert i_d < 10e-3                               # inside the 10 mA row's VF bound
    assert 3.3 * 1.015 + P["bat54s"]["vf_max_mv_10ma"] * 1e-3 < P["sn74lvc1g17"]["vi_max_v"]
    assert v5 < P["sn74lvc1g17"]["vi_max_v"]


def test_the_lick_series_resistor_leaves_the_edge_and_the_low_alone(nl):
    """R52: the 1 kOhm into LICK_IN's capacitance, the buffer's CI 4.5 pF (SCES351Y s5.5,
    typical: no maximum is given), the BAT54S's two diodes at 10 pF max each (DS11005 CT, VR 1 V)
    and 3 pF of trace (ASSUMED), is 1 kOhm x 27.5 pF = 28 ns, against a beam break that
    lasts milliseconds (and the 10 kOhm pull-up's own rise into the M12 cable, slower than
    that). The LOW: the buffer's II 5 uA and the BAT54S's IR 2 uA through 1 kOhm, 7 mV, against
    VT- min 0.89 V. A strike the T08LC clamps at 13.4 V (1 A) puts <= 10 mA into the BAT54S."""
    (rs,) = two_pin_between(nl, "LICK_RAW", "LICK_IN")
    r = value_si(nl.comps[rs][0])
    c = (P["sn74lvc1g17"]["ci_typ_pf"] + 2 * P["bat54s"]["ct_pf"] + D["lick_in_trace_pf"]) * 1e-12
    assert r * c == pytest.approx(27.5e-9, abs=0.1e-9)
    assert r * c < 1e-6
    drop = (P["sn74lvc1g17"]["ii_max_ua"] + P["bat54s"]["ir_max_ua_25v"]) * 1e-6 * r
    assert drop < 0.01 < P["sn74lvc1g17"]["vt_neg_min_v_3v"]
    i_strike = (P["cdsod323_t08lc"]["vc_max_v_1a"] - 3.3 * 1.015 - 0.25) / r
    assert i_strike < 10.5e-3 < P["bat54s"]["ifrm_ma"] * 1e-3


def test_camera_series_resistor_is_rated_for_24v(refs):
    """s9.2: 0.53 W at 24 V, so R_s is a 2512 rated >= 1 W [call]."""
    s, _ = g.build()
    assert s.sch.footprints[refs["CAM_RS"]] == "Resistor_SMD:R_2512_6332Metric"
    i_max = (D["cam_in_vin_max_v"] - P["tlp291"]["vf_min_v_10ma"]) / (D["cam_in_rs_ohm"] * 0.99)
    assert i_max * 1e3 == pytest.approx(D["cam_in_if_max_ma"], abs=0.1)
    assert i_max ** 2 * D["cam_in_rs_ohm"] < 1.0 / 1.5


def test_camera_led_side_is_isolated_from_every_carrier_net(nl, refs):
    """Walk from the connector through every part except the opto: the LED side reaches no
    carrier rail and no carrier signal. The opto is the only bridge."""
    opto = refs["CAM_OPTO"]
    nets_of: dict[str, set[str]] = {}
    for n, nodes in nl.nets.items():
        for r, _ in nodes:
            nets_of.setdefault(r, set()).add(n)
    seen, todo = set(), ["CAM_IN_P", "CAM_IN_N"]
    while todo:
        net = todo.pop()
        if net in seen:
            continue
        seen.add(net)
        for r, _ in nl.nets[net]:
            if r != opto:
                todo.extend(nets_of[r])
    assert {n for n in seen if not n.startswith("unconnected-")} == LED_SIDE
    assert not (seen & RAILS)


def test_camera_carrier_side_is_the_phototransistor_pulled_up_then_a_schmitt(nl, refs, pi):
    u = refs["CAM_OPTO"]
    assert nl.net_of(u, TLP["EMITTER"]) == "GND"
    assert nl.net_of(u, TLP["COLLECTOR"]) == "CAM_C"
    (rpu,) = two_pin_between(nl, "+3V3", "CAM_C")
    assert value_si(nl.comps[rpu][0]) == D["cam_in_pullup_kohm"] * 1e3
    b = refs["CAM_BUF"]
    assert nl.comps[b] == ("SN74LVC1G17DBVR", "74xGxx:74LVC1G17")
    assert nl.net_of(b, LVC["A"]) == "CAM_C"
    assert nl.net_of(b, LVC["VCC"]) == "+3V3"
    assert {r for r, _ in nl.nets["CAM_C"]} == {u, rpu, b}
    assert nl.nets["CAM_FRAME"] == {(b, LVC["Y"]), (pi, phys(27))}


def test_opto_footprint_is_toshibas_so4(refs):
    """TLP291 p.1 package drawing 11-3C1: 4.55 x 2.6 mm body, 1.27 mm pitch."""
    s, _ = g.build()
    assert s.sch.footprints[refs["CAM_OPTO"]] == "Package_SO:SOIC-4_4.55x2.6mm_P1.27mm"


# --- bypass and unused pins ---------------------------------------------------------------

@pytest.mark.parametrize("key,vcc_pin,uf", [
    ("TIA", ("opa376", "VPLUS"), ("opa376", "bypass_uf")),
    ("CMP", ("tlv3201", "VCC"), ("tlv3201", "bypass_uf")),
    ("LICK_BUF", ("sn74lvc1g17", "VCC"), ("sn74lvc1g17", "bypass_uf")),
    ("CAM_BUF", ("sn74lvc1g17", "VCC"), ("sn74lvc1g17", "bypass_uf")),
])
def test_every_ic_has_its_bypass_capacitor(nl, refs, key, vcc_pin, uf):
    u = refs[key]
    table = P[vcc_pin[0]].get("pins_dbv")
    rail = nl.net_of(u, str(table[vcc_pin[1]]))
    assert rail == "+3V3"
    c = refs["BYPASS"][key]
    assert (c, "1") in nl.nets[rail] or (c, "2") in nl.nets[rail]
    assert {nl.net_of(c, "1"), nl.net_of(c, "2")} == {rail, "GND"}
    assert value_si(nl.comps[c][0]) == pytest.approx(P[uf[0]][uf[1]] * 1e-6)


def test_lvc1g17_nc_pins_carry_no_connect(nl, refs):
    for key in ("LICK_BUF", "CAM_BUF"):
        assert nl.net_of(refs[key], LVC["NC"]).startswith("unconnected-"), key


# --- the sheet's nets ----------------------------------------------------------------------

def test_contract_nets_are_the_plans_sensors_class():
    assert g.CONTRACT_NETS == SENSOR_NETS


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


# --- ERC -----------------------------------------------------------------------------------

def test_root_erc_has_no_errors():
    errors = erc_violations("error")
    assert errors == [], [v["description"] for v in errors]


def test_no_sensor_net_is_an_isolated_label():
    isolated = [it["description"] for v in erc_violations("warning")
                if v["type"] == "isolated_pin_label" for it in v["items"]]
    for net in SENSOR_NETS:
        assert not any(f"'{net}'" in d for d in isolated), (net, isolated)


# --- Task 13: the two 2-pole connectors cannot be swapped (review K6) --------------------------

def test_camera_connector_is_a_different_pitch_from_the_12v_input(refs):
    """K6: J4 (+12V) and J11 (camera LED) are both 2-pole. J11 is Phoenix MSTBA 2,5/2-G-5,08
    (1757242), whose plug MSTB 2,5/2-ST-5,08 is 5.08 mm pitch (phoenix-1757019.pdf); the 12 V
    plug is MC 1,5/2-ST-3,81, 3.81 mm. Neither plug enters the other header."""
    import gen_carrier_power_light as pl
    s, refs = g.build()
    assert g.FP_CAM == ("Connector_Phoenix_MSTB:"
                        "PhoenixContact_MSTBA_2,5_2-G-5,08_1x02_P5.08mm_Horizontal")
    assert s.sch.footprints[refs["CAM_J"]] == g.FP_CAM
    twelve = pl.build()[0].sch.footprints[pl.build()[1]["J12V"]]
    assert "P3.81mm" in twelve and "P5.08mm" in g.FP_CAM
