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
    rule). Cin is the BPW34 at 0 V, the OPA376's input capacitance and the cable. The cable
    is not chosen: design.pd_cable_pf_max is an assumption, and the SPICE runs it."""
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
    # The edges follow the light: within 50 us of each transition.
    (t_rise, _), (t_fall, _) = e
    assert 1e-3 < t_rise < 1.05e-3
    assert 4e-3 < t_fall < 4.05e-3


def test_saturating_white_keeps_the_tia_input_in_its_common_mode_range():
    """At the top of the range the TIA saturates. The excess current forward-biases the
    photodiode, and PD_BIAS keeps IN- above (V-) - 0.1 V (SBOS406G, VCM range): there is no
    phase-reversal question to ask of a part whose datasheet does not answer it."""
    w = _case(IPH_MAX, commissioned_vth(IPH_MAX))
    assert max(w["tia"]) > VCC - 0.05                      # it does saturate
    assert min(w["k"]) > -OPA["vcm_below_vminus_v"]


def test_a_brighter_screen_than_commissioned_still_gives_one_edge():
    """Trimmer set for the weakest white, the strongest arrives: one rise, one fall."""
    e = edges(_case(IPH_MAX, commissioned_vth(IPH_MIN)))
    assert [k for _, k in e] == ["rise", "fall"], e


def test_one_edge_with_the_longest_assumed_cable():
    e = edges(_case(IPH_MIN, commissioned_vth(IPH_MIN), ccable=D["pd_cable_pf_max"] * 1e-12))
    assert [k for _, k in e] == ["rise", "fall"], e


# --- one clean edge each way: a slow ramp with ripple ------------------------------------------

RAMP = dict(tramp=20e-3, twhite=10e-3, tstop=60e-3, ripple=D["pd_ripple_frac"],
            fripple=D["pd_ripple_hz"])


@pytest.mark.parametrize("iph", [IPH_MIN, IPH_MID], ids=["2uA", "10uA"])
def test_slow_ramp_with_backlight_ripple_gives_one_edge_each_way(iph):
    """A 20 ms transition each way (a slow LCD, or a fade) with the photocurrent modulated
    +-design.pd_ripple_frac at design.pd_ripple_hz (a backlight's PWM: ASSUMED, the panel's
    is unknown). The TIA output dwells in the band for milliseconds while ripple crosses
    the threshold hundreds of times; the hysteresis must hold it to one edge."""
    vth = commissioned_vth(iph)
    w = _case(iph, vth, **RAMP)
    e = edges(w)
    assert [k for _, k in e] == ["rise", "fall"], e


def test_negative_control_without_hysteresis_the_same_ramp_chatters():
    """R2 -> 1 TOhm removes the external hysteresis (1.2 mV internal is not modelled): the
    same ramp now gives many edges. The bench above can therefore see chatter."""
    iph = IPH_MIN
    w = _case(iph, commissioned_vth(iph) * (1 + R1 / R2) - HYST / 2, rh=1e12, **RAMP)
    assert len(edges(w)) > 4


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
