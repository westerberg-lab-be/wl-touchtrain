"""The scales sheet (hardware/gen/gen_carrier_scales.py): two ADCs on SPI0 (ruling R18).

- ch0, the drip-catch load cell: TI ADS1220, ratiometric, its reference taken from the
  bridge's excitation (part-selection s4.2);
- ch1, the mass module: TI ADS131M02 on a 8.192 MHz CDC6C clock, through 100 Ohm and an
  82.5k / 22.1k divider, with no clamp to AGND (part-selection s4.1);
- ADC_DRDY (the ADS131M02's) to MCU GPIO21 and Pi GPIO25; ADC_SYNC_RST_N pulled DOWN
  (ruling R33).

Connectivity is KiCad's own netlist of the whole carrier (carrier_netlist.py); the MCU and
Pi pins come from datasheet-params.toml, so these tests also check that the labels here meet
pi_mcu's at the right pads.
"""
import re
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "hardware" / "gen"))
sys.path.insert(0, str(REPO / "tests"))

import gen_carrier_scales as g  # noqa: E402
from carrier_netlist import erc_violations, netlist  # noqa: E402
from test_sheet_pi_mcu import PLAN_NETS  # noqa: E402
from test_sheet_sensors import other_end, two_pin_between, value_si  # noqa: E402

P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
D = P["design"]
SHEET = "scales.kicad_sch"
SCALE_NETS = {"ADC_DRDY", "ADC_SCLK", "ADC_MOSI", "ADC_MISO", "ADC_CS_N", "ADC_SYNC_RST_N",
              "LC_CS_N", "LC_DRDY"}
M02 = {k: str(v) for k, v in P["ads131m02"]["pins_tssop"].items()}
LC = {k: str(v) for k, v in P["ads1220"]["pins_tssop"].items()}
OSC = {k: str(v) for k, v in P["cdc6c_8m192"]["pins"].items()}
LCJ = {k: str(v) for k, v in D["loadcell_pins"].items()}


@pytest.fixture(scope="module")
def nl():
    return netlist()


@pytest.fixture(scope="module")
def refs():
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


def caps_between(nl, a: str, b: str) -> list[str]:
    return two_pin_between(nl, a, b, "Device:C")


# --- the two ADCs on SPI0 (ruling R18) ---------------------------------------------------

def test_the_two_adcs_are_the_ads131m02_and_the_ads1220(nl, refs):
    assert nl.comps[refs["M02"]] == ("ADS131M02IPWR", "wl-touchtrain:ADS131M02")
    assert nl.comps[refs["LC"]] == ("ADS1220IPWR", "wl-touchtrain:ADS1220")


def test_spi0_is_shared_on_mcu_gpio32_to_35(nl, refs, mcu):
    m, lc = refs["M02"], refs["LC"]
    assert nl.nets["ADC_SCLK"] == {(mcu, pad(34)), (m, M02["SCLK"]), (lc, LC["SCLK"])}
    assert nl.nets["ADC_MOSI"] == {(mcu, pad(35)), (m, M02["DIN"]), (lc, LC["DIN"])}
    assert nl.nets["ADC_MISO"] == {(mcu, pad(32)), (m, M02["DOUT"]), (lc, LC["DOUT_DRDY"])}


def test_both_douts_are_tri_state_so_erc_checks_the_shared_miso(nl, refs):
    """ADS131M02 s8.5.1.1 and ADS1220 s8.5.1.5: DOUT is high impedance while CS is high.
    Typed tri_state, two of them on one net pass ERC; two outputs would be an error."""
    assert nl.pintype[(refs["M02"], M02["DOUT"])] == "tri_state"
    assert nl.pintype[(refs["LC"], LC["DOUT_DRDY"])] == "tri_state"


def test_each_adc_has_its_own_chip_select_pulled_up(nl, refs, mcu):
    """ADC_CS_N (MCU GPIO33) to the ADS131M02 only; LC_CS_N (MCU GPIO23) to the ADS1220
    only. Each is pulled up [call], so a resetting or unflashed MCU, whose pads reset with
    a pull-down, selects neither ADC and the two DOUTs never fight on MISO."""
    for net, gpio, part, pin in (("ADC_CS_N", 33, refs["M02"], M02["CS"]),
                                 ("LC_CS_N", 23, refs["LC"], LC["CS"])):
        (rpu,) = two_pin_between(nl, "+3V3", net)
        assert value_si(nl.comps[rpu][0]) == D["adc_cs_pullup_kohm"] * 1e3
        assert {r for r, _ in nl.nets[net]} == {mcu, part, rpu}
        assert {(mcu, pad(gpio)), (part, pin)} <= nl.nets[net]


def test_cs_pullup_beats_the_rp2350_reset_pulldown_at_the_m02_vih():
    """The RP2350's reset pull-down is 36-113 kOhm (Table 1683). At its strongest the
    divider must still exceed the ADS131M02's VIH, 0.8 DVDD (s6.5), the stricter of the two
    (ADS1220: 0.7 DVDD). Both sides run from the same +3V3, so the ratio is enough."""
    rpd = P["rp2350"]["pulldown_min_kohm"]
    ratio = rpd / (rpd + D["adc_cs_pullup_kohm"])
    assert ratio > P["ads131m02"]["vih_frac_dvdd"] > P["ads1220"]["vih_frac_dvdd"]


def test_adc_drdy_is_the_m02s_to_mcu_gpio21_and_pi_gpio25_only(nl, refs, mcu, pi):
    assert nl.nets["ADC_DRDY"] == {(refs["M02"], M02["DRDY"]), (mcu, pad(21)), (pi, phys(25))}


def test_lc_drdy_is_the_ads1220s_to_mcu_gpio24_only(nl, refs, mcu):
    assert nl.nets["LC_DRDY"] == {(refs["LC"], LC["DRDY"]), (mcu, pad(24))}


def test_sync_reset_is_pulled_down_so_a_resetting_mcu_holds_the_m02_in_reset(nl, refs, mcu):
    """Ruling R33: 10 kOhm to GND, not merely no pull-up. With the MCU pad floating (reset,
    unflashed) the ADS131M02 stays in reset and nothing free-runs onto scale_drdy."""
    (rpd,) = two_pin_between(nl, "ADC_SYNC_RST_N", "GND")
    assert value_si(nl.comps[rpd][0]) == D["adc_sync_pulldown_kohm"] * 1e3 == 10e3
    assert two_pin_between(nl, "ADC_SYNC_RST_N", "+3V3") == []
    assert {(mcu, pad(22)), (refs["M02"], M02["SYNC_RESET"])} <= nl.nets["ADC_SYNC_RST_N"]
    # Every part on the net: the MCU, the ADC, the pull-down. No other path to a rail.
    assert {r for r, _ in nl.nets["ADC_SYNC_RST_N"]} == {mcu, refs["M02"], rpd}


# --- the ADS131M02: supplies, CAP, unused ch0, clock --------------------------------------

def test_m02_supplies_cap_and_grounds(nl, refs):
    m = refs["M02"]
    for pin in ("AVDD", "DVDD"):
        assert nl.net_of(m, M02[pin]) == "+3V3"
    for pin in ("AGND", "DGND"):
        assert nl.net_of(m, M02[pin]) == "GND"
    cap = nl.net_of(m, M02["CAP"])
    (c,) = caps_between(nl, cap, "GND")
    assert value_si(nl.comps[c][0]) == pytest.approx(P["ads131m02"]["cap_pin_nf"] * 1e-9)
    assert {r for r, _ in nl.nets[cap]} == {m, c}


@pytest.mark.parametrize("key,uf", [("M02_AVDD", "avdd_cap_uf"), ("M02_DVDD", "dvdd_cap_uf")])
def test_m02_avdd_and_dvdd_each_have_1uf(nl, refs, key, uf):
    """s10.3: 'AVDD and DVDD must each be decoupled with a 1-uF capacitor'."""
    c = refs["BYPASS"][key]
    assert {nl.net_of(c, "1"), nl.net_of(c, "2")} == {"+3V3", "GND"}
    assert value_si(nl.comps[c][0]) == pytest.approx(P["ads131m02"][uf] * 1e-6)


def test_m02_unused_ch0_inputs_go_to_agnd_and_nc_pins_are_flagged(nl, refs):
    m = refs["M02"]
    assert nl.net_of(m, M02["AIN0P"]) == "GND"           # s9.1.1, part-selection s4.1
    assert nl.net_of(m, M02["AIN0N"]) == "GND"
    for n in P["ads131m02"]["nc_pins_tssop"]:
        assert nl.net_of(m, str(n)).startswith("unconnected-"), n


def test_the_cdc6c_clocks_the_m02_clkin_only(nl, refs):
    x, m = refs["OSC"], refs["M02"]
    assert nl.comps[x] == ("CDC6CE008192ADLER", "wl-touchtrain:CDC6CE008192")
    clk = nl.net_of(x, OSC["CLK"])
    assert nl.nets[clk] == {(x, OSC["CLK"]), (m, M02["CLKIN"])}
    assert nl.net_of(x, OSC["VDD"]) == "+3V3"
    assert nl.net_of(x, OSC["GND"]) == "GND"
    # "E" option: OE active high or NC (SNAS843D Table 8-1). Tied high, not left to its
    # > 100 kOhm internal drive.
    assert nl.net_of(x, OSC["OE"]) == "+3V3"
    c = refs["BYPASS"]["OSC"]
    assert {nl.net_of(c, "1"), nl.net_of(c, "2")} == {"+3V3", "GND"}
    assert value_si(nl.comps[c][0]) == pytest.approx(P["cdc6c_8m192"]["bypass_uf"] * 1e-6)


def test_the_ads1220_runs_on_its_internal_oscillator(nl, refs):
    """s9.1.5: 'If the internal oscillator is used, tie the CLK pin to DGND.'"""
    assert nl.net_of(refs["LC"], LC["CLK"]) == "GND"


# --- ch1: the mass module ------------------------------------------------------------------

def test_ch1_chain_bnc_100_ohm_divider_antialias_to_ain1(nl, refs):
    m, j = refs["M02"], refs["MASS_BNC"]
    assert nl.comps[j][1] == "Connector:Conn_Coaxial"
    assert nl.net_of(j, "2") == "GND"                                   # the shell
    centre = nl.net_of(j, "1")
    (rs,) = [r for r, _ in nl.nets[centre] if nl.comps[r][1] == "Device:R"]
    assert value_si(nl.comps[rs][0]) == D["ch1_series_ohm"]
    a = other_end(nl, rs, centre)
    (rtop,) = [r for r, _ in nl.nets[a] if r != rs]
    assert value_si(nl.comps[rtop][0]) == D["ch1_divider_top_kohm"] * 1e3
    tap = other_end(nl, rtop, a)
    (rbot,) = two_pin_between(nl, tap, "GND")
    assert value_si(nl.comps[rbot][0]) == D["ch1_divider_bottom_kohm"] * 1e3
    # Antialiasing (s9.1.2, Figure 9-1): 1 kOhm in each leg, 10 nF C0G across the pins.
    ainp, ainn = nl.net_of(m, M02["AIN1P"]), nl.net_of(m, M02["AIN1N"])
    (rp,) = two_pin_between(nl, tap, ainp)
    (rn,) = two_pin_between(nl, "GND", ainn)
    for r in (rp, rn):
        assert value_si(nl.comps[r][0]) == P["ads131m02"]["aaf_r_ohm"]
    (cd,) = caps_between(nl, ainp, ainn)
    assert value_si(nl.comps[cd][0]) == pytest.approx(P["ads131m02"]["aaf_c_nf"] * 1e-9)
    assert "C0G" in nl.comps[cd][0]                                     # s11.1
    assert {r for r, _ in nl.nets[tap]} == {rtop, rbot, rp}
    assert {r for r, _ in nl.nets[ainp]} == {m, rp, cd}
    assert {r for r, _ in nl.nets[ainn]} == {m, rn, cd}


def test_ch1_has_no_clamp_to_agnd_only_the_bnc_tvs(nl, refs):
    """part-selection s4.1, SBAS853A s8.3.1: shunt diodes to AGND 'cannot be used to clamp
    excessive negative input voltages', and the mass module's -5 to -0.5 V band means
    'alive but not valid'. The one diode on ch1 is the BNC's bidirectional TVS (R42), centre
    to shell, off below 8 V either way; no diode of any kind from the 100 Ohm onward."""
    j = refs["MASS_BNC"]
    centre = nl.net_of(j, "1")
    tvs = refs["MASS_TVS"]
    assert nl.comps[tvs] == ("CDSOD323-T08LC", "Device:D_TVS")
    assert {nl.net_of(tvs, "1"), nl.net_of(tvs, "2")} == {centre, "GND"}
    assert {r for r, _ in nl.nets[centre]} == {j, tvs, refs["MASS_SER"]}
    seen, todo = set(), [other_end(nl, refs["MASS_SER"], centre)]
    while todo:
        net = todo.pop()
        if net in seen or net in ("GND", "+3V3", centre):
            continue
        seen.add(net)
        for r, p in nl.nets[net]:
            assert not nl.comps[r][1].startswith("Diode:"), (net, r)
            assert not nl.comps[r][1].startswith("Device:D"), (net, r)
            if nl.comps[r][1] in ("Device:R", "Device:C"):
                todo.append(other_end(nl, r, net))
    assert len(seen) == 4     # after 100 Ohm, tap, AIN1P, AIN1N


def ch1_ratio() -> float:
    a = P["ads131m02"]
    zin = a["zin_kohm_eq4"] * 1e3 + 2 * a["aaf_r_ohm"]       # the pin plus both AAF legs
    bot = 1 / (1 / (D["ch1_divider_bottom_kohm"] * 1e3) + 1 / zin)
    top = D["ch1_divider_top_kohm"] * 1e3 + D["ch1_series_ohm"]
    return (top + bot) / bot


def test_ch1_ratio_and_input_resistance():
    """s4.1: ratio ~4.98 (measured per board) and >= 100 kOhm to the module."""
    assert ch1_ratio() == pytest.approx(D["ch1_divider_ratio_nominal"], abs=0.01)
    a = P["ads131m02"]
    bot = 1 / (1 / (D["ch1_divider_bottom_kohm"] * 1e3) + 1 / (a["zin_kohm_eq4"] * 1e3))
    assert D["ch1_divider_top_kohm"] * 1e3 + D["ch1_series_ohm"] + bot >= 100e3


def test_ch1_protected_range_is_the_pin_window_over_the_divider_capped_by_the_tvs():
    """Ruling R42, fix round 2. SBAS853A s6.1 bounds AIN1P to AGND - 1.6 V .. AVDD + 0.3 V (the
    current limit, +-10 mA, is the looser of the two here), and s8.3.1 gives no negative clamp
    short of the AVDD diode's unstated reverse breakdown. With nothing conducting, the pin is
    the BNC over the divider: [-1.6, AVDD_min + 0.3] x ratio = -7.97 .. +17.7 V (AVDD at the
    AP2112's -1.5 %). The BNC's CDSOD323-T08LC conducts from VBR 8.5 V (min) and is rated for
    8/20 us pulses only, so the sustained window is capped at its VWM, 8 V, each way:
    -7.97 .. +8 V. The intended source, wl-juicer's mass module, spans -5.0 .. +5.0 V (its
    plan, Task M7 step 1): inside, with 2.97 V and 3.0 V to spare. A 24 V source is NOT
    protected."""
    r = ch1_ratio()
    tvs = P["cdsod323_t08lc"]
    avdd_min = 3.3 * (1 - P["ap2112k_3v3"]["vout_tol_pct"] / 100)
    pin_lo, pin_hi = -1.6 * r, (avdd_min + 0.3) * r
    assert pin_lo == pytest.approx(D["ch1_protect_min_v"], abs=0.02)
    assert pin_hi == pytest.approx(D["ch1_pin_window_max_v"], abs=0.05)
    assert tvs["bidirectional"] and tvs["vwm_v"] < tvs["vbr_min_v_1ma"]
    lo, hi = max(pin_lo, -tvs["vwm_v"]), min(pin_hi, tvs["vwm_v"])
    assert lo == pytest.approx(D["ch1_protect_min_v"], abs=0.02)
    assert hi == D["ch1_protect_max_v"] == tvs["vwm_v"] == 8.0
    assert hi < tvs["vbr_min_v_1ma"] < pin_hi          # without the cap the TVS would conduct
    assert lo < -5.0 and hi > 5.0                            # the module's whole output
    assert not (lo < 24.0 < hi) and not (lo < -24.0 < hi)    # a 24 V fault is out of scope
    # Inside the window the pin current is the input's own, far under 10 mA.
    i_pin = max(abs(lo), hi) / r / (P["ads131m02"]["zin_kohm_eq4"] * 1e3)
    assert i_pin < P["ads131m02"]["input_current_abs_max_ma"] * 1e-3 / 100


def test_ch1_with_the_carrier_off_and_the_module_on_draws_microamps():
    """Fix round 2: AVDD near 0 V, +5 V at the BNC forward-biases the AIN1P-to-AVDD diode
    (taken at 0.45 V) from the divider's Thevenin source: about 33 uA, under 1/100 of the
    +-10 mA continuous input current SBAS853A s6.1 allows."""
    top = D["ch1_divider_top_kohm"] * 1e3 + D["ch1_series_ohm"]
    bot = D["ch1_divider_bottom_kohm"] * 1e3
    v_th = 5.0 * bot / (top + bot)
    r_th = top * bot / (top + bot) + P["ads131m02"]["aaf_r_ohm"]
    i = (v_th - 0.45) / r_th
    assert i == pytest.approx(33e-6, rel=0.05)
    assert i < P["ads131m02"]["input_current_abs_max_ma"] * 1e-3 / 100


def test_tvs_leakage_error_is_the_leakage_times_the_source_resistance():
    """Fix round 2: the TVS shunts the BNC upstream of the divider, so a ratio measured from
    a stiff source never sees it; in use the error is I_leak x R_source. 2 uA (the datasheet's
    bound at 8 V) x 100 Ohm (ASSUMED: this repository's house panel series value; the
    module's plan gives none) is 0.2 mV, 0.004 % of 5 V."""
    i_leak = P["cdsod323_t08lc"]["id_max_ua_vwm"] * 1e-6
    err = i_leak * D["barcode_series_ohm"]
    assert err == pytest.approx(0.2e-3)
    assert err / 5.0 < 1e-4


# --- ch0: the load cell, ratiometric -------------------------------------------------------

def test_loadcell_connector_excitation_is_the_ads1220_reference(nl, refs):
    """s4.2: REFP0/REFN0 taken from the bridge's excitation at the connector, AVDD to GND.

    Task 13 (review K3, Kelvin): the reference is its own net from the connector's EXC pins,
    joined to +3V3 and GND only by a net tie at J13. Without the ties the reference would be
    just another +3V3/GND node and nothing would stop the router from feeding REFP0 off the
    plane, which puts supply-current drops inside the ratiometric loop."""
    j, lc = refs["LC_J"], refs["LC"]
    assert nl.comps[j][1] == "Connector_Generic:Conn_01x05"
    assert nl.net_of(j, LCJ["EXC_P"]) == nl.net_of(lc, LC["AVDD"]) == "+3V3"
    assert nl.net_of(j, LCJ["EXC_N"]) == "GND"
    assert nl.net_of(lc, LC["REFP0"]) == "LC_REFP"
    assert nl.net_of(lc, LC["REFN0"]) == "LC_REFN"
    for tie, (a, b) in (("LC_NT_P", ("+3V3", "LC_REFP")), ("LC_NT_N", ("GND", "LC_REFN"))):
        nt = refs[tie]
        assert nl.comps[nt][1] == "Device:NetTie_2"
        assert {nl.net_of(nt, "1"), nl.net_of(nt, "2")} == {a, b}
    # Each reference net is the tie, the ADC pin and the filter capacitor: nothing else.
    for net, pin in (("LC_REFP", "REFP0"), ("LC_REFN", "REFN0")):
        assert sorted(r for r, _ in nl.nets[net]) == sorted(
            [refs["LC"], refs["LC_CREF"], refs["LC_NT_P" if net == "LC_REFP" else "LC_NT_N"]])
    assert nl.net_of(j, LCJ["SHIELD"]) == "GND"
    (cref,) = [c for c in caps_between(nl, "LC_REFP", "LC_REFN") if c == refs["LC_CREF"]]
    assert value_si(nl.comps[cref][0]) == pytest.approx(D["lc_cref_uf"] * 1e-6)


def test_loadcell_signal_reaches_ain1_and_ain2_as_the_firmware_muxes_it(nl, refs):
    """firmware/target/adc.c LC_REG0 0x3E: MUX 0011b, AINP = AIN1, AINN = AIN2 (SBAS501D
    Table 8-10). The signal pair must land there, through Figure 9-11's input filter."""
    src = (REPO / "firmware" / "target" / "adc.c").read_text()
    reg0 = int(re.search(r"#define LC_REG0 (0x[0-9A-Fa-f]+)u", src).group(1), 16)
    assert reg0 >> 4 == 0b0011
    j, lc = refs["LC_J"], refs["LC"]
    for sig, ain in (("SIG_P", "AIN1"), ("SIG_N", "AIN2")):
        net = nl.net_of(j, LCJ[sig])
        (rf,) = [r for r, _ in nl.nets[net] if r != j]
        assert value_si(nl.comps[rf][0]) == D["lc_rf_ohm"]
        assert other_end(nl, rf, net) == nl.net_of(lc, LC[ain])
        (ccm,) = caps_between(nl, nl.net_of(lc, LC[ain]), "GND")
        assert value_si(nl.comps[ccm][0]) == pytest.approx(D["lc_ccm_nf"] * 1e-9)
    cdif = caps_between(nl, nl.net_of(lc, LC["AIN1"]), nl.net_of(lc, LC["AIN2"]))
    assert sorted(cdif) == sorted(refs["LC_CDIF"])
    assert sum(value_si(nl.comps[c][0]) for c in cdif) == pytest.approx(D["lc_cdif_uf"] * 1e-6)


def test_loadcell_input_filter_corner_follows_s9_1_2():
    """SBAS501D s9.1.2: a first-order RC 'with a cutoff frequency set at the output data rate
    or 10 times higher'. Differential corner 1/(2 pi 2R (Cdif + Ccm/2)); Cdif >= 10 Ccm so
    common-mode mismatch stays small."""
    import math
    r, cdif, ccm = D["lc_rf_ohm"], D["lc_cdif_uf"] * 1e-6, D["lc_ccm_nf"] * 1e-9
    f = 1 / (2 * math.pi * 2 * r * (cdif + ccm / 2))
    dr = P["ads1220"]["data_rate_sps"]
    assert dr <= f <= 10 * dr
    assert f == pytest.approx(80.4, abs=0.1)  # ruling R56: 1/(2 pi 2 kOhm 0.99 uF)
    # s9.2.1.2: "Limit the filter resistor values to below 1kOhm, if possible."
    assert r <= 1000.0
    # s9.2.1.2 asks CDIF >= 10 CCM; ruling R56 accepts 9.4 (two 0.47 uF C0G against 100 nF).
    assert cdif / ccm == pytest.approx(9.4)


def test_cdif_is_two_orderable_c0g_parts_in_parallel(nl, refs):
    """Ruling R56: no single orderable 1 uF C0G was found at Task 13; CDIF1 is two Murata
    GRM31C5C1E474JE01L (0.47 uF, C0G, 25 V, 1206; DigiKey Active, 76 160 in stock,
    2026-12-07) in parallel."""
    import carrier_parts
    assert len(refs["LC_CDIF"]) == 2
    for c in refs["LC_CDIF"]:
        assert nl.comps[c][0] == "470nF C0G"
    assert carrier_parts.PARTS[("Device:C", "470nF C0G")][:2] == (
        "GRM31C5C1E474JE01L", "Murata Electronics")
    assert ("Device:C", "1uF C0G") not in carrier_parts.PARTS


def test_ads1220_unused_inputs_float_and_supplies_are_bypassed(nl, refs):
    """s9.1.5: leave AIN3/REFN1 floating; unused analog inputs float. s9.3.3: AVDD and
    DVDD each at least 0.1 uF."""
    lc = refs["LC"]
    assert nl.net_of(lc, LC["AIN3_REFN1"]).startswith("unconnected-")
    assert nl.net_of(lc, LC["AIN0_REFP1"]).startswith("unconnected-")
    for pin in ("AVDD", "DVDD"):
        assert nl.net_of(lc, LC[pin]) == "+3V3"
    for pin in ("AVSS", "DGND"):
        assert nl.net_of(lc, LC[pin]) == "GND"
    for key in ("LC_AVDD", "LC_DVDD"):
        c = refs["BYPASS"][key]
        assert {nl.net_of(c, "1"), nl.net_of(c, "2")} == {"+3V3", "GND"}
        assert value_si(nl.comps[c][0]) >= P["ads1220"]["bypass_uf"] * 1e-6


# --- the sheet's nets ------------------------------------------------------------------------

def test_contract_nets_are_the_plans_scales_class():
    assert g.CONTRACT_NETS == SCALE_NETS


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


# --- ERC: the last sheet, so nothing may be left isolated -------------------------------------

def test_root_erc_has_no_errors():
    errors = erc_violations("error")
    assert errors == [], [v["description"] for v in errors]


def test_no_label_anywhere_is_isolated():
    """pi_mcu labelled every MCU and Pi pin for the scales and sensors nets. With both sheets
    in, root ERC has no isolated label left."""
    isolated = [it["description"] for v in erc_violations("warning")
                if v["type"] == "isolated_pin_label" for it in v["items"]]
    assert isolated == []


def test_root_erc_has_no_warnings_at_all():
    warnings = erc_violations("warning")
    assert warnings == [], [(v["type"], v["description"]) for v in warnings]


def test_loadcell_common_mode_caps_are_an_orderable_c0g_1206(refs):
    """Task 13: no 100 nF C0G in 0805 was orderable at DigiKey or Newark (2026-12-07). The
    [call] package moves to 1206, where TDK C3216C0G1H104J160AA (C0G, 50 V, 5 %) is
    Active; the value and dielectric, which are the design, are unchanged."""
    import carrier_parts
    s, refs = g.build()
    for key in ("LC_CCM_P", "LC_CCM_N"):
        assert s.sch.footprints[refs[key]] == "Capacitor_SMD:C_1206_3216Metric"
    assert carrier_parts.PARTS[("Device:C", "100nF C0G")][:2] == ("C3216C0G1H104J160AA", "TDK")
