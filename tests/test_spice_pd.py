"""The photodiode chain on the sensors sheet, simulated under ngspice: hardware/spice/pd_comp.cir.

BPW34 (on the front module) -> OPA376 transimpedance stage -> TLV3201 comparator with external
hysteresis -> PD_COMP (Pi GPIO20). Every component value is read from datasheet-params.toml
[design] and passed to the .cir as a .param, so the bench simulates the sheet as generated.

THE PHOTOCURRENT IS AN ASSUMPTION. The screen (Beetronics 19TS7M, spec D11) has no opened
luminance figure, the front module's window is not designed, and the BPW34's only
illuminance rating is for illuminant A, whose spectrum is not an LCD's (part-selection
s8.1: UNVERIFIED). The design range for full white at the patch is
design.pd_iph_white_min_ua .. pd_iph_white_max_ua (2-50 uA):
  - the top: the BPW34 gives 75 uA at 1 klx of illuminant A (bpw34.ira_ua_1klx). A
    Lambertian screen of luminance L, filling the diode's +-65 deg view, gives
    E = pi L sin^2(65 deg) ~ 2.6 L lux: about 650 lx at 250 cd/m^2. Illuminant A puts much
    of its power in the near IR where the BPW34 peaks (900 nm), so an LCD's white gives
    less per lux. 50 uA is taken as the top;
  - the bottom: 25 times less, for the visible-only spectrum, a dimmer panel and the
    window's loss. 2 uA.
The bench checks the fitted chain at both ends and in the middle. The commissioning row
(firmware/README.md, bench) sets the trimmer from the measured dark and white levels.

THE LICK EDGE (ruling R40). LICK_RAW shares the front-module cable with PD_K. The cable is
Phoenix Contact 1407285 (M12 A-coded, 8 cores, shielded, 80 pF/m core-core; [phoenix_1407285]).
Its cores' order around the filler is not given, so LICK_RAW is taken to neighbour both PD_K
and PD_BIAS over the whole run (design.fm_cable_len_m, 2 m, an ASSUMPTION; 3 m also run).
The coupled charge moves PD_TIA by dV Cc / Cf; Cf is sized so that this stays clear of the
band (design.pd_cf_pf). The cost is the TIA's time constant, Rf Cf = 0.66 ms, which delays
both PD_COMP edges equally (test_step_latency_is_the_tia_time_constants_and_equal_each_way).

Each case writes a copy of the .cir with its .param lines replaced, runs `ngspice -b` in a
temporary directory, and reads back the waveform written by `wrdata`.
"""
import math
import re
import shutil
import subprocess
import tempfile
import tomllib
from functools import lru_cache
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CIR = REPO / "hardware" / "spice" / "pd_comp.cir"
P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
D, BPW, OPA, CMP = P["design"], P["bpw34"], P["opa376"], P["tlv3201"]
NGSPICE = shutil.which("ngspice") or "/opt/homebrew/bin/ngspice"

pytestmark = pytest.mark.skipif(not Path(NGSPICE).exists(), reason="ngspice not installed")

VCC = 3.3
TAU = D["pd_rf_kohm"] * 1e3 * D["pd_cf_pf"] * 1e-12        # Rf Cf, 0.66 ms
RF = D["pd_rf_kohm"] * 1e3
R1 = D["pd_hys_in_kohm"] * 1e3
R2 = D["pd_hys_fb_kohm"] * 1e3
VB = VCC * D["pd_bias_bottom_kohm"] / (D["pd_bias_top_kohm"] + D["pd_bias_bottom_kohm"])
HYST = VCC * R1 / R2                               # TLV3201 SBOS561C s8.1.2.2, Equation 6
SWING = OPA["swing_max_mv_10k"] * 1e-3
IPH_MIN = D["pd_iph_white_min_ua"] * 1e-6
IPH_MAX = D["pd_iph_white_max_ua"] * 1e-6
IPH_MID = math.sqrt(IPH_MIN * IPH_MAX)             # 10 uA: the geometric middle

# The defaults the .cir is run with: the sheet's values (design.*) and the datasheets'.
SHEET = dict(
    rf=RF, cf=D["pd_cf_pf"] * 1e-12, rin=R1, rh=R2,
    rb1=D["pd_bias_top_kohm"] * 1e3, rb2=D["pd_bias_bottom_kohm"] * 1e3,
    cb=D["pd_bias_cap_uf"] * 1e-6, cvth=D["pd_vth_cap_nf"] * 1e-9,
    cd=BPW["cd_pf_0v"] * 1e-12, tr=BPW["tr_ns"] * 1e-9,
    # Diode saturation current from the BPW34's open-circuit voltage: Vo 350 mV at
    # Ik 47 uA (Ee 1 mW/cm^2, 950 nm), n = 1. Only matters when the TIA saturates.
    isat=BPW["ik_ua_1mw"] * 1e-6 / math.exp(BPW["vo_mv_1mw"] * 1e-3 / 0.025693),
    gbw=OPA["gbw_mhz"] * 1e6, sr=OPA["sr_v_per_us"] * 1e6,
    ccm=OPA["cin_cm_pf"] * 1e-12, cdiff=OPA["cin_diff_pf"] * 1e-12,
    swing=SWING, tpd=CMP["tpd_max_ns_5v_20mv"] * 1e-9,
)


def tia_level(iph: float) -> float:
    """The TIA's settled output for a photocurrent: VB + I Rf, limited by the swing."""
    return min(VB + iph * RF, VCC - SWING)


def commissioned_vth(iph_white: float) -> float:
    """The commissioning rule: centre the hysteresis band between the dark and white TIA
    levels. Band edges (SBOS561C Eq. 4, 5): VIN1 = VREF (1 + R1/R2), VIN2 = VIN1 - HYST."""
    centre = (tia_level(0.0) + tia_level(iph_white)) / 2
    return (centre + HYST / 2) / (1 + R1 / R2)


def band(vth: float) -> tuple[float, float]:
    vin1 = vth * (1 + R1 / R2)
    return vin1 - HYST, vin1


def run(**params) -> dict:
    text = CIR.read_text()
    for name, value in {**SHEET, **params}.items():
        pat = re.compile(rf"^\.param {name}=\S+", re.M)
        assert pat.search(text), f"pd_comp.cir has no .param {name}"
        text = pat.sub(f".param {name}={value!r}", text)
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "pd_comp.cir").write_text(text)
        out = subprocess.run([NGSPICE, "-b", "pd_comp.cir"], cwd=d, capture_output=True,
                             text=True)
        data = Path(d) / "pd_wave.txt"
        assert data.exists(), out.stdout + out.stderr
        rows = [list(map(float, ln.split())) for ln in data.read_text().splitlines() if ln.strip()]
    # wrdata with wr_singlescale: time, then comp, tia, k, hys, env.
    t = [r[0] for r in rows]
    cols = {name: [r[i + 1] for r in rows]
            for i, name in enumerate(("comp", "tia", "k", "hys", "env"))}
    return {"t": t, **cols}


def edges(w: dict, level: float = VCC / 2) -> list[tuple[float, str]]:
    """Every crossing of `level` by PD_COMP: (time, 'rise' | 'fall')."""
    out, v = [], w["comp"]
    for i in range(1, len(v)):
        if v[i - 1] < level <= v[i]:
            out.append((w["t"][i], "rise"))
        elif v[i - 1] >= level > v[i]:
            out.append((w["t"][i], "fall"))
    return out


@lru_cache(maxsize=None)
def case(iph: float, vth: float, **kw) -> dict:
    return run(iph=iph, vth=vth, **kw)


def _case(iph, vth, **kw):
    return case(iph, vth, **dict(sorted(kw.items())))


# --- the arithmetic the sheet's values rest on ---------------------------------------------

def test_hysteresis_band_and_bias_from_the_sheet_values():
    """150 mV of band at the TIA output (Eq. 6), against the TLV3201's 1.2 mV internal
    hysteresis and 3 mV offset; the bias keeps the dark level 0.39 V above the swing limit."""
    assert HYST == pytest.approx(0.15, abs=1e-3)
    assert CMP["vio_max_mv"] * 1e-3 < HYST / 20             # the 3 mV offset: < 1/20 of the band
    assert VB == pytest.approx(0.388, abs=0.002)
    assert VB > SWING + 0.3


def test_the_weakest_white_clears_the_band_by_a_margin_each_side():
    lo, hi = band(commissioned_vth(IPH_MIN))
    assert hi < tia_level(IPH_MIN) - 0.1
    assert lo > tia_level(0.0) + 0.1


def test_tia_is_stable_with_the_photodiode_and_a_long_cable():
    """Cf >= sqrt(Cin / (2 pi Rf GBW)) for 45 deg of phase margin (the single-pole TIA
    rule). Cin is the BPW34 at 0 V, the OPA376's input capacitance and the cable: 1 nF
    (design.pd_cable_pf_max) bounds the cited 1407285 up to 3.5 m. Since ruling R40 Cf is
    set by the lick edge and sits far above this minimum."""
    cin = (BPW["cd_pf_0v"] + OPA["cin_cm_pf"] + OPA["cin_diff_pf"] + D["pd_cable_pf_max"]) * 1e-12
    cf_min = math.sqrt(cin / (2 * math.pi * RF * OPA["gbw_mhz"] * 1e6))
    assert D["pd_cf_pf"] * 1e-12 >= 2 * cf_min


def test_trimmer_reaches_every_commissioned_threshold():
    """With the 1 % fixed resistors, the trimmer at +-20 % (ASSUMED: no trimmer datasheet
    was opened, part-selection s16) and the +3V3 rail at +-1.5 % (ap2112k_3v3.vout_tol_pct),
    the wiper's range must cover the threshold for the weakest and the strongest white."""
    need_lo = commissioned_vth(IPH_MIN)
    need_hi = commissioned_vth(IPH_MAX)
    tol = P["ap2112k_3v3"]["vout_tol_pct"] / 100
    worst_lo, worst_hi = 0.0, 10.0
    for rail in (VCC * (1 - tol), VCC * (1 + tol)):
        for k_pot in (0.8, 1.2):
            for k_r in (0.99, 1.01):
                rt = D["pd_vth_top_kohm"] * k_r
                rb = D["pd_vth_bottom_kohm"] / k_r
                rp = D["pd_vth_pot_kohm"] * k_pot
                s = rt + rp + rb
                worst_lo = max(worst_lo, rail * rb / s)        # highest bottom of range
                worst_hi = min(worst_hi, rail * (rb + rp) / s)  # lowest top of range
    assert worst_lo < need_lo
    assert worst_hi > need_hi


# --- one clean edge each way: a 0 -> full-white step -----------------------------------------

@pytest.mark.parametrize("iph", [IPH_MIN, IPH_MID, IPH_MAX], ids=["2uA", "10uA", "50uA"])
def test_step_gives_one_clean_edge_each_way(iph):
    """Dark -> full white at 1 ms (the BPW34's 100 ns rise), white for 3 ms, back to dark.
    PD_COMP rises once and falls once; the TIA crosses the whole band each way."""
    vth = commissioned_vth(iph)
    w = _case(iph, vth)
    e = edges(w)
    assert [k for _, k in e] == ["rise", "fall"], e
    lo, hi = band(vth)
    assert min(w["tia"]) < lo and max(w["tia"]) > hi
    # The edges follow the light, within 2 Rf Cf (1.3 ms) of each transition.
    (t_rise, _), (t_fall, _) = e
    assert 1e-3 < t_rise < 1e-3 + 2 * TAU
    assert 4e-3 < t_fall < 4e-3 + 2 * TAU


def latency(iph: float, crossing: float) -> float:
    """First-order TIA: time for VB -> tia_level(iph) to pass `crossing`."""
    lo, hi = tia_level(0.0), tia_level(iph)
    return TAU * math.log((hi - lo) / (hi - crossing))


@pytest.mark.parametrize("iph", [IPH_MIN, IPH_MID], ids=["2uA", "10uA"])
def test_step_latency_is_the_tia_time_constants_and_equal_each_way(iph):
    """The latency R40 adds. The spec states no numeric photodiode timing budget (its
    photodiode is the display-timing ground truth: s4.1, s6.3, Phase 0 and the clock-map
    rows); what it needs is a delay that is fixed and the same on onset and offset, so the
    stimulus duration is unbiased and the onset is one per-rig constant. With the band
    centred by the commissioning rule, rise and fall are each Rf Cf ln((W - D)/(W - VIN1)):
    0.77 ms at 2 uA, 0.51 ms at 10 uA."""
    vth = commissioned_vth(iph)
    (t_r, _), (t_f, _) = edges(_case(iph, vth))
    lo, hi = band(vth)
    want = latency(iph, hi)
    assert t_r - 1e-3 == pytest.approx(want, rel=0.1)
    assert t_f - (1e-3 + SHEET["tr"] + 3e-3) == pytest.approx(want, rel=0.1)
    assert abs((t_r - 1e-3) - (t_f - 4e-3)) < 0.02e-3


def test_saturating_white_keeps_the_tia_input_in_its_common_mode_range():
    """At the top of the range the TIA saturates. The excess current forward-biases the
    photodiode, and PD_BIAS keeps IN- above (V-) - 0.1 V (SBOS406G, VCM range): there is no
    phase-reversal question to ask of a part whose datasheet does not answer it."""
    w = _case(IPH_MAX, commissioned_vth(IPH_MAX))
    assert max(w["tia"]) > VCC - 0.05                      # it does saturate
    assert min(w["k"]) > -OPA["vcm_below_vminus_v"]


def test_a_brighter_screen_than_commissioned_still_gives_one_edge():
    """Trimmer set for the weakest white, the strongest arrives: one rise, one fall. The
    edges are no longer symmetric: the rise comes almost at once, the fall waits for the
    saturated TIA to come down through the whole swing (about Rf Cf ln 23 = 2.1 ms). The
    commissioning rule (bench row 12) is what keeps the two delays equal."""
    e = edges(_case(IPH_MAX, commissioned_vth(IPH_MIN), tstop=10e-3))
    assert [k for _, k in e] == ["rise", "fall"], e
    (t_r, _), (t_f, _) = e
    assert t_r - 1e-3 < 0.1e-3
    assert 1.5e-3 < t_f - 4e-3 < 3e-3


def test_one_edge_with_the_longest_assumed_cable():
    e = edges(_case(IPH_MIN, commissioned_vth(IPH_MIN), ccable=D["pd_cable_pf_max"] * 1e-12))
    assert [k for _, k in e] == ["rise", "fall"], e


# --- the lick edge on the shared cable (ruling R40) ---------------------------------------------

CABLE = P["phoenix_1407285"]


def coupling(length_m: float) -> dict:
    """LICK_RAW adjacent to PD_K and to PD_BIAS over the whole run (worst neighbour)."""
    c = CABLE["c_core_core_pf_per_m"] * 1e-12 * length_m
    pd_k_total = (CABLE["c_core_shield_pf_per_m"] + 2 * CABLE["c_core_core_pf_per_m"]) \
        * 1e-12 * length_m
    return dict(cck=c, ccb=c, ccable=pd_k_total, ldv=D["lick_dv_v"],
                ledge=D["lick_edge_ns"] * 1e-9)


# Dark patch: no light at all; the lick beam breaks at 1 ms and is restored at 3 ms.
LICK_DARK = dict(tlf=1e-3, tlr=3e-3, tstop=5e-3)
# White patch: white from 0.1 ms to the end; the lick edges come after it has settled.
LICK_WHITE = dict(ton=0.1e-3, twhite=1.0, tlf=4e-3, tlr=6e-3, tstop=8e-3)


def test_the_cable_and_its_length_are_cited():
    """Phoenix 1407285, p.3: 80 pF core-core, 125 pF core-shield; the run is 2 m."""
    assert CABLE["c_core_core_pf_per_m"] == 80.0 and CABLE["cores"] == 8
    assert D["fm_cable_len_m"] <= CABLE["length_m"]
    # The cable's total capacitance at PD_K sits inside the TIA's stability bound.
    assert coupling(D["fm_cable_len_check_m"])["ccable"] < D["pd_cable_pf_max"] * 1e-12


def test_cf_keeps_the_coupled_step_clear_of_the_band_by_arithmetic():
    """dV Cc / Cf at the design run, against the dark and white margins to the band for the
    weakest commissioned white, with 0.1 V to spare."""
    cc = coupling(D["fm_cable_len_m"])["cck"]
    kick = D["lick_dv_v"] * cc / (D["pd_cf_pf"] * 1e-12)
    lo, hi = band(commissioned_vth(IPH_MIN))
    assert tia_level(0.0) + kick < hi - 0.1
    assert tia_level(IPH_MIN) - kick > lo + 0.1


@pytest.mark.parametrize("length", ["fm_cable_len_m", "fm_cable_len_check_m"])
@pytest.mark.parametrize("iph", [IPH_MIN, IPH_MID], ids=["2uA", "10uA"])
def test_lick_edges_with_the_patch_dark_give_no_pd_comp_edge(iph, length):
    """Threshold commissioned for `iph`, patch dark: the beam breaks (LICK_RAW falls, pulling
    PD_K down and PD_TIA up toward VIN1) and is restored. PD_COMP never moves."""
    vth = commissioned_vth(iph)
    w = _case(0.0, vth, **coupling(D[length]), **LICK_DARK)
    assert edges(w) == []
    assert max(w["tia"]) < band(vth)[1]


@pytest.mark.parametrize("length", ["fm_cable_len_m", "fm_cable_len_check_m"])
@pytest.mark.parametrize("iph", [IPH_MIN, IPH_MID], ids=["2uA", "10uA"])
def test_lick_edges_with_the_patch_white_give_no_pd_comp_edge(iph, length):
    """Threshold commissioned for `iph`, patch white: one rise for the light, then the beam
    breaks and is restored (LICK_RAW rising pulls PD_TIA down toward VIN2). No fall."""
    vth = commissioned_vth(iph)
    w = _case(iph, vth, **coupling(D[length]), **LICK_WHITE)
    e = edges(w)
    assert [k for _, k in e] == ["rise"], e
    assert e[0][0] < 3e-3


def test_negative_control_the_old_cf_fires_on_a_lick_edge():
    """Cf 33 pF (the first round's value): the same dark-patch lick edge fires PD_COMP. The
    reviewer's scratch bench saw this at 5 pF of coupling; here it is 160 pF."""
    vth = commissioned_vth(IPH_MIN)
    w = _case(0.0, vth, cf=33e-12, **coupling(D["fm_cable_len_m"]), **LICK_DARK)
    assert len(edges(w)) >= 1


# --- one clean edge each way: a slow ramp with ripple ------------------------------------------

RAMP = dict(tramp=20e-3, twhite=10e-3, tstop=60e-3, ripple=D["pd_ripple_frac"],
            fripple=D["pd_ripple_hz"])


@pytest.mark.parametrize("fr", ["pd_ripple_hz", "pd_ripple_hz_low"])
@pytest.mark.parametrize("iph", [IPH_MIN, IPH_MID], ids=["2uA", "10uA"])
def test_slow_ramp_with_backlight_ripple_gives_one_edge_each_way(iph, fr):
    """A 20 ms transition each way (a slow LCD, or a fade) with the photocurrent modulated
    +-design.pd_ripple_frac at design.pd_ripple_hz (a backlight's PWM: ASSUMED, the panel's
    is unknown). The TIA output dwells in the band for milliseconds while ripple crosses
    the threshold hundreds of times; the hysteresis must hold it to one edge."""
    vth = commissioned_vth(iph)
    w = _case(iph, vth, **{**RAMP, "fripple": D[fr]})
    e = edges(w)
    assert [k for _, k in e] == ["rise", "fall"], e


HARSH = {**RAMP, "ripple": 0.25, "fripple": 1000.0}


def test_harsh_ripple_with_hysteresis_still_gives_one_edge_each_way():
    """+-25 % at 1 kHz: five times the assumed ripple, at a frequency the 0.66 ms TIA passes
    at about x0.23. With the 150 mV band: one rise, one fall."""
    iph = IPH_MIN
    e = edges(_case(iph, commissioned_vth(iph), **HARSH))
    assert [k for _, k in e] == ["rise", "fall"], e


def test_negative_control_without_hysteresis_the_same_ramp_chatters():
    """The same harsh ramp with R2 -> 1 TOhm (no external hysteresis; the 1.2 mV internal is
    not modelled): many edges, so the bench can see chatter. The milder assumed ripple
    cannot show it here: the TIA's Rf Cf caps the ripple's slope at PD_TIA below the ramp's
    own, so it would not chatter even without hysteresis."""
    iph = IPH_MIN
    w = _case(iph, commissioned_vth(iph) * (1 + R1 / R2) - HYST / 2, rh=1e12, **HARSH)
    assert len(edges(w)) > 2          # more than one rise and one fall


def test_the_trip_points_are_where_equations_4_and_5_put_them():
    """Read the TIA voltage at each PD_COMP edge on the slow ramp without ripple: the rise
    is at VIN1, the fall at VIN2, within the TIA's settling on a 20 ms ramp."""
    iph = IPH_MID
    vth = commissioned_vth(iph)
    w = _case(iph, vth, **{**RAMP, "ripple": 0.0})
    lo, hi = band(vth)
    (t_r, _), (t_f, _) = edges(w)
    v_at = {t: v for t, v in zip(w["t"], w["tia"])}
    assert v_at[t_r] == pytest.approx(hi, abs=0.01)
    assert v_at[t_f] == pytest.approx(lo, abs=0.01)
