"""The photodiode chain on the sensors sheet, simulated under ngspice: hardware/spice/pd_comp.cir
(large signal, in time) and hardware/spice/pd_loop.cir (the TIA's loop gain, small signal).

BPW34 (on the front module) -> its own shielded cable -> OPA376 transimpedance stage -> TLV3201
comparator with external hysteresis -> PD_COMP (Pi GPIO20). Every component value is read from
datasheet-params.toml [design] and passed to the .cir as a .param, so the bench simulates the
sheet as generated.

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

THE CABLE AND THE LOOP (ruling R44). PD_K and PD_BIAS run on their own Belden 8761 pair
(foil shield, drain to carrier GND only) through a Neutrik NC3FD-LX-BAG. PD_K's capacitance to
everything else is the sheet's 150 pF/m conductor-to-other-plus-shield, counted once, over the
run and the panel pigtail, plus the receptacle's 4 pF. The OPA376 drives its load through its
150 Ohm open-loop output impedance (SBOS406G s6.7 RO); the load is Cf in series with all of
PD_K's capacitance. pd_loop.cir breaks the loop behind that resistance and the phase margin is
asserted >= 45 deg (design.pd_pm_min_deg); a small-signal step at a 5 ns step cap checks the
same thing in time.

THE SERIES RESISTOR (ruling R49). 1 kOhm (design.pd_k_series_ohm) from PD_K to the OPA376's
IN-, Rf and Cf on the IN- side. It bounds what an ESD strike puts into IN- once the ESD321
clamps (test_the_series_resistor_bounds_the_in_minus_current_at_the_clamp). With PD_K's
capacitance behind it the loop gains margin (121 deg at 2.3 m, 119 deg at 25 m), and the
signal gains a pole, rk C(PD_K): 0.42 us at 2.3 m, 3.8 us at 25 m.

CF. The smallest E12 C0G value above two floors: the loop's (45 deg at the design run) and the
lick residual's (design.pd_lick_residual_pf, 1 pF, an ASSUMPTION: what couples LICK_RAW into
PD_K through two separate shielded cables, connectors and the board). 22 pF; Rf Cf = 4.4 us,
which with R49's pole delays both PD_COMP edges equally by 4.3-5.7 us at the 2.3 m run.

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
LOOP_CIR = REPO / "hardware" / "spice" / "pd_loop.cir"
P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
D, BPW, OPA, CMP = P["design"], P["bpw34"], P["opa376"], P["tlv3201"]
CABLE, XLR = P["belden_8761"], P["neutrik_nc3fd_lx_bag"]
ESD = P["esd321"]
NGSPICE = shutil.which("ngspice") or "/opt/homebrew/bin/ngspice"

pytestmark = pytest.mark.skipif(not Path(NGSPICE).exists(), reason="ngspice not installed")

VCC = 3.3
TAU = D["pd_rf_kohm"] * 1e3 * D["pd_cf_pf"] * 1e-12        # Rf Cf, 4.4 us
RF = D["pd_rf_kohm"] * 1e3
R1 = D["pd_hys_in_kohm"] * 1e3
R2 = D["pd_hys_fb_kohm"] * 1e3
VB = VCC * D["pd_bias_bottom_kohm"] / (D["pd_bias_top_kohm"] + D["pd_bias_bottom_kohm"])
HYST = VCC * R1 / R2                               # TLV3201 SBOS561C s8.1.2.2, Equation 6
SWING = OPA["swing_max_mv_10k"] * 1e-3
IPH_MIN = D["pd_iph_white_min_ua"] * 1e-6
IPH_MAX = D["pd_iph_white_max_ua"] * 1e-6
IPH_MID = math.sqrt(IPH_MIN * IPH_MAX)             # 10 uA: the geometric middle
RUN = D["pd_cable_len_m"] + D["pd_pigtail_len_m"]  # 2.3 m of 8761, panel pigtail included
E12 = [1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2]
E12_PF = [round(m * 10 ** k, 1) for k in range(0, 3) for m in E12]


def cable_c(length_m: float) -> float:
    """PD_K to everything else on the 8761: conductor to other conductor + shield, counted
    once (the other conductor is PD_BIAS, 1 uF to GND; the shield is GND)."""
    return CABLE["c_cond_other_shield_pf_per_m"] * 1e-12 * length_m


# The defaults the benches are run with: the sheet's values (design.*) and the datasheets'.
SHEET = dict(
    rf=RF, cf=D["pd_cf_pf"] * 1e-12, rin=R1, rh=R2,
    rb1=D["pd_bias_top_kohm"] * 1e3, rb2=D["pd_bias_bottom_kohm"] * 1e3,
    cb=D["pd_bias_cap_uf"] * 1e-6, cvth=D["pd_vth_cap_nf"] * 1e-9,
    cd=BPW["cd_pf_0v"] * 1e-12, tr=BPW["tr_ns"] * 1e-9,
    # Diode saturation current from the BPW34's open-circuit voltage: Vo 350 mV at
    # Ik 47 uA (Ee 1 mW/cm^2, 950 nm), n = 1. Only matters when the TIA saturates.
    isat=BPW["ik_ua_1mw"] * 1e-6 / math.exp(BPW["vo_mv_1mw"] * 1e-3 / 0.025693),
    gbw=OPA["gbw_mhz"] * 1e6, sr=OPA["sr_v_per_us"] * 1e6,
    fp2=OPA["excess_pole_mhz_fit"] * 1e6, rout=OPA["ro_ohm_typ"],
    ccm=OPA["cin_cm_pf"] * 1e-12, cdiff=OPA["cin_diff_pf"] * 1e-12,
    swing=SWING, tpd=CMP["tpd_max_ns_5v_20mv"] * 1e-9,
    ccable=cable_c(RUN), cconn=XLR["c_contacts_max_pf"] * 1e-12,
    # The ESD321 on PD_K and on PD_BIAS (ruling R46): its maximum capacitance and its
    # maximum leakage across temperature, in every case. tia_level() and the commissioning
    # rule include the same leakage (commissioning measures the levels it is in); the drift
    # between a commissioning with none and a run with all of it is its own test.
    cesd=ESD["cline_max_pf"] * 1e-12, iesd=ESD["ileak_max_na_vrwm_temp"] * 1e-9,
    # Ruling R49: 1 kOhm from PD_K to the OPA376's IN-; Rf and Cf return to IN-.
    rk=D["pd_k_series_ohm"],
)
LOOP_KEYS = ("rf", "cf", "rout", "cd", "ccable", "cconn", "gbw", "fp2", "ccm", "cdiff",
             "rin", "rh", "rb1", "rb2", "cb", "cesd", "rk")


def _substitute(cir: Path, params: dict) -> str:
    text = cir.read_text()
    for name, value in params.items():
        pat = re.compile(rf"^\.param {name}=\S+", re.M)
        assert pat.search(text), f"{cir.name} has no .param {name}"
        text = pat.sub(f".param {name}={value!r}", text)
    return text


def _ngspice(cir: Path, params: dict, out: str) -> list[list[float]]:
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / cir.name).write_text(_substitute(cir, params))
        res = subprocess.run([NGSPICE, "-b", cir.name], cwd=d, capture_output=True, text=True)
        data = Path(d) / out
        assert data.exists(), res.stdout + res.stderr
        return [list(map(float, ln.split())) for ln in data.read_text().splitlines()
                if ln.strip()]


def run(**params) -> dict:
    rows = _ngspice(CIR, {**SHEET, **params}, "pd_wave.txt")
    # wrdata with wr_singlescale: time, then comp, tia, k, hys, env, inn (the OPA376's IN-).
    t = [r[0] for r in rows]
    cols = {name: [r[i + 1] for r in rows]
            for i, name in enumerate(("comp", "tia", "k", "hys", "env", "inn"))}
    return {"t": t, **cols}


@lru_cache(maxsize=None)
def _loop(items: tuple) -> tuple[float, float]:
    """(phase margin in degrees, crossover in Hz) of the TIA loop, from pd_loop.cir."""
    params = {**{k: SHEET[k] for k in LOOP_KEYS}, **dict(items)}
    rows = _ngspice(LOOP_CIR, params, "pd_loop.txt")
    unwrapped = [rows[0][2]]
    for r in rows[1:]:
        step = r[2] - unwrapped[-1]
        step -= 2 * math.pi * round(step / (2 * math.pi))
        unwrapped.append(unwrapped[-1] + step)
    assert rows[0][1] > 1, "no loop gain at the bottom of the sweep"
    for i in range(1, len(rows)):
        if rows[i - 1][1] >= 1 > rows[i][1]:
            return 180 + math.degrees(unwrapped[i]), rows[i][0]
    raise AssertionError("the loop gain never crosses 1")


def loop(**params) -> tuple[float, float]:
    return _loop(tuple(sorted(params.items())))


def tia_level(iph: float, iesd: float | None = None) -> float:
    """The TIA's settled output for a photocurrent: VB + (I + the ESD321's leakage) Rf,
    limited by the swing."""
    iesd = SHEET["iesd"] if iesd is None else iesd
    return min(VB + (iph + iesd) * RF, VCC - SWING)


def commissioned_vth(iph_white: float, iesd: float | None = None) -> float:
    """The commissioning rule: centre the hysteresis band between the dark and white TIA
    levels, as measured with `iesd` of clamp leakage. Band edges (SBOS561C Eq. 4, 5):
    VIN1 = VREF (1 + R1/R2), VIN2 = VIN1 - HYST."""
    centre = (tia_level(0.0, iesd) + tia_level(iph_white, iesd)) / 2
    return (centre + HYST / 2) / (1 + R1 / R2)


def band(vth: float) -> tuple[float, float]:
    vin1 = vth * (1 + R1 / R2)
    return vin1 - HYST, vin1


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


# Dark until T_ON, the BPW34's 100 ns rise, white for 100 us, back to dark; 5 ns step cap.
T_ON = 20e-6
STEP = dict(ton=T_ON, twhite=100e-6, tstop=200e-6, tmax=5e-9)
T_OFF = T_ON + SHEET["tr"] + STEP["twhite"]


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


# --- the cable, the model, the loop (ruling R44) -------------------------------------------------

def test_the_cable_and_connector_are_cited_and_counted_once():
    """Belden 8761 (Electricals): 79 pF/m conductor to conductor, 150 pF/m conductor to the
    other conductor and the shield. PD_K's neighbours on the pair are PD_BIAS and the shield,
    both AC grounds, so the 150 pF/m figure is all of it and nothing is added for the
    conductor-to-conductor term. The NC3FD-LX-BAG adds <= 4 pF between contacts."""
    assert CABLE["c_cond_other_shield_pf_per_m"] == 150.0
    assert CABLE["c_cond_cond_pf_per_m"] == 79.0 and CABLE["pairs"] == 1
    assert XLR["c_contacts_max_pf"] == 4.0 and XLR["poles"] == 3
    assert SHEET["ccable"] == pytest.approx(150e-12 * RUN)
    assert SHEET["cconn"] == pytest.approx(4e-12)
    # The bench and the loop place no other capacitance from PD_K to anything but the
    # BPW34, the OPA376's inputs, Cf, the ESD321 (R46) and the lick residual: one CCABLE,
    # one CCONN, one CESDK.
    for cir in (CIR, LOOP_CIR):
        body = [ln for ln in cir.read_text().splitlines() if not ln.startswith(("*", "."))]
        assert sum(ln.startswith("CCABLE ") for ln in body) == 1
        assert sum(ln.startswith("CCONN ") for ln in body) == 1
        assert sum(ln.startswith("CESDK ") for ln in body) == 1


def test_the_opa376_model_has_the_cited_output_impedance_and_fits_figure_1():
    """RO 150 Ohm (SBOS406G s6.7, open-loop output impedance, typical), in both benches.
    The excess phase above 1 MHz is not tabulated; two poles at 22 MHz match Figure 1's
    phase at 2, 5 and 9 MHz within the 3 deg it can be read to."""
    assert SHEET["rout"] == 150.0
    for cir in (CIR, LOOP_CIR):
        assert re.search(r"^ROA \S+ \S+ \{rout\}$", cir.read_text(), re.M)
    fp2 = OPA["excess_pole_mhz_fit"]
    for f_mhz, read in OPA["fig1_phase_deg"].items():
        model = -90 - 2 * math.degrees(math.atan(float(f_mhz) / fp2))
        assert model == pytest.approx(read, abs=3), f_mhz


def test_the_loop_has_45_degrees_at_the_design_run():
    """Ruling R44 item 4: >= 45 deg with RO 150 Ohm and 2.3 m of 8761. With R49's 1 kOhm
    about 121 deg, crossing near 360 kHz (81 deg, 266 kHz without it)."""
    pm, fc = loop()
    assert pm >= D["pd_pm_min_deg"] + 30, (pm, fc)
    assert 100e3 < fc < 1e6


def test_the_loop_keeps_45_degrees_to_the_declared_cable_limit_and_far_beyond():
    """R44 put design.pd_cable_len_max_m where the 45 deg floor fell with no series resistor
    (met at 25 m, lost by 1.4x: the negative control below keeps that). R49's 1 kOhm puts
    PD_K's capacitance behind a resistor: the loop keeps ~119 deg at 25 m and well past 45 deg
    at 4x it. The limit now stands on the delay (rk x C(PD_K), 3.8 us at 25 m), not on
    stability: test_one_clean_edge_each_way_at_the_cable_limit."""
    lmax = D["pd_cable_len_max_m"]
    assert loop(ccable=cable_c(lmax))[0] >= D["pd_pm_min_deg"] + 60
    assert loop(ccable=cable_c(4 * lmax))[0] >= D["pd_pm_min_deg"] + 60
    # Negative control: R44's stage, without the series resistor, has the old limit.
    assert loop(ccable=cable_c(lmax), rk=0.0)[0] >= D["pd_pm_min_deg"]
    assert loop(ccable=cable_c(1.4 * lmax), rk=0.0)[0] < D["pd_pm_min_deg"]
    assert lmax >= RUN


def test_the_esd_clamp_on_pd_k_is_in_the_loop_and_keeps_45_degrees():
    """R46: the ESD321's 1.1 pF max at PD_K and at PD_BIAS. With them the loop keeps its
    margin at the design run and at the declared cable limit; for the record, what they
    move at the design run (a fraction of a degree; behind R49's 1 kOhm it adds margin)."""
    assert SHEET["cesd"] == pytest.approx(1.1e-12)
    pm, _ = loop()
    pm0, _ = loop(cesd=0.0)
    assert pm >= D["pd_pm_min_deg"] + 30
    assert abs(pm0 - pm) < 1.0
    assert loop(ccable=cable_c(D["pd_cable_len_max_m"]))[0] >= D["pd_pm_min_deg"]


def test_the_esd_clamp_leakage_moves_the_dark_level_by_10_mv_and_the_margins_hold():
    """R46: the ESD321's <= 50 nA across temperature (SLVSEN8C s5.6, at 3.6 V; PD_K sits at
    0.39 V, so this bounds it) is drawn out of PD_K and read as photocurrent: PD_TIA rises
    by 50 nA x 200 kOhm = 10 mV. Commissioning sets VTH from measured levels, so only the
    drift between commissioning and a run counts; taking all of it as drift, the weakest
    white's room to the band on the dark side falls from 0.275 V to 0.265 V and the lick
    residual still leaves design.pd_lick_margin_v. On PD_BIAS (882 Ohm Thevenin) the same
    50 nA is 44 uV."""
    shift = SHEET["iesd"] * RF
    assert shift == pytest.approx(0.010, abs=1e-6)
    # Commissioned with none, run with all of it. The rooms _lick_kick_room() measures:
    # the dark level up to VIN1, the white level down to VIN2.
    vth = commissioned_vth(IPH_MIN, iesd=0.0)
    lo, hi = band(vth)
    room_dark = hi - tia_level(0.0)
    room_white = tia_level(IPH_MIN) - lo                     # the leakage widens this one
    assert room_dark == pytest.approx(0.265, abs=0.003)
    kick = D["lick_dv_v"] * D["pd_lick_residual_pf"] / D["pd_cf_pf"]
    assert min(room_dark, room_white) - kick >= D["pd_lick_margin_v"]     # 0.115 V >= 0.1 V
    rth = 1 / (1 / SHEET["rb1"] + 1 / SHEET["rb2"])
    assert SHEET["iesd"] * rth == pytest.approx(44e-6, abs=1e-6)
    # The bench agrees: dark and settled, the leakage lifts PD_TIA by `shift`...
    dark = _case(0.0, vth, tstop=60e-6)["tia"][-1]
    dark0 = _case(0.0, vth, tstop=60e-6, iesd=0.0)["tia"][-1]
    assert dark - dark0 == pytest.approx(shift, abs=0.5e-3)
    # ...and the lick edges, patch dark, still give no PD_COMP edge with the margin kept.
    w = _case(0.0, vth, **lick(), **LICK_DARK)
    assert edges(w) == []
    assert max(w["tia"]) < hi - D["pd_lick_margin_v"]


def test_the_esd_clamp_leakage_drift_skews_the_two_latencies_by_under_a_microsecond():
    """For the record: under that full drift the band is 10 mV off centre, so at the weakest
    white the rise comes earlier and the fall later than as commissioned. The two differ by
    ~0.6 us (of ~5 us). Commissioning at the running temperature removes it."""
    vth = commissioned_vth(IPH_MIN, iesd=0.0)
    (t_r, _), (t_f, _) = edges(_case(IPH_MIN, vth, **STEP))
    assert abs((t_r - T_ON) - (t_f - T_OFF)) < 1e-6


# IEC 61000-4-2, level 4 (8 kV contact): first peak 30 A +- 15 % (the standard's Table 2).
IEC_8KV_PEAK_A = 30.0 * 1.15


def test_the_series_resistor_bounds_the_in_minus_current_at_the_clamp():
    """Ruling R49. Once the ESD321 on PD_K clamps, the OPA376's IN- sees the clamp voltage
    through the 1 kOhm. Its input pins are diode-clamped to the rails and limited to 10 mA
    (SBOS406G s6.1 Absolute Maximum Ratings, Signal input pin current, and note 2; s7.3.5).
    Before R49 nothing stood between the two: the input diode conducts from about
    V+ + 0.5 V = 3.8 V, below the ESD321's VBRF (4.5-7.5 V), so it took the strike first.

    The clamp at the strike: VCLAMP 6.8 V at 16 A TLP (I/O to GND) and 4.7 V the other way,
    carried up to the IEC 8 kV first peak (34.5 A with its +15 %) on the published RDYN
    (0.13 and 0.2 Ohm, 10-20 A TLP; typicals, extrapolated). IN- is held at V+ + 0.5 V or
    V- - 0.5 V, with V+ at 3.3 V (powered) or 0 V (unpowered, the worse case)."""
    assert SHEET["rk"] == 1000.0
    lim = OPA["iin_abs_max_ma"] * 1e-3
    v_pos = ESD["vclamp_typ_v_16a_tlp"] + ESD["rdyn_typ_ohm_io_gnd"] * (IEC_8KV_PEAK_A - 16)
    v_neg = ESD["vclamp_typ_v_16a_tlp_gnd_io"] + ESD["rdyn_typ_ohm_gnd_io"] * (IEC_8KV_PEAK_A - 16)
    i_16a_powered = (ESD["vclamp_typ_v_16a_tlp"] - (VCC + 0.5)) / SHEET["rk"]
    i_pos_powered = (v_pos - (VCC + 0.5)) / SHEET["rk"]
    i_pos_unpowered = (v_pos - 0.5) / SHEET["rk"]
    i_neg = (v_neg - 0.5) / SHEET["rk"]
    assert i_16a_powered == pytest.approx(3.0e-3, abs=0.05e-3)
    assert i_pos_powered == pytest.approx(5.4e-3, abs=0.1e-3)
    assert i_pos_unpowered == pytest.approx(8.7e-3, abs=0.1e-3)
    assert i_neg == pytest.approx(7.9e-3, abs=0.1e-3)
    assert max(i_16a_powered, i_pos_powered, i_pos_unpowered, i_neg) < lim
    # Without the resistor: only the ESD321's own dynamic resistance shares the current with
    # the input diode, so IN- would take most of the amps.
    assert (v_pos - (VCC + 0.5)) / ESD["rdyn_typ_ohm_io_gnd"] > 100 * lim


def _lick_kick_room(iph_white: float) -> float:
    """How far PD_TIA may move before it reaches the band, dark side and white side."""
    lo, hi = band(commissioned_vth(iph_white))
    return min(hi - tia_level(0.0), tia_level(iph_white) - lo)


def test_cf_is_the_smallest_e12_value_above_the_loop_and_lick_floors():
    """The loop floor: the smallest E12 Cf with >= 45 deg at the design run (4.7 pF with R49's
    1 kOhm; 6.8 pF without it). The lick
    floor: dV Cres / Cf must leave design.pd_lick_margin_v of the room to the band for the
    weakest commissioned white (18.9 pF). Cf is the smallest E12 value above both: 22 pF."""
    floor_loop = next(c for c in E12_PF
                      if loop(cf=c * 1e-12)[0] >= D["pd_pm_min_deg"])
    room = _lick_kick_room(IPH_MIN) - D["pd_lick_margin_v"]
    floor_lick = D["lick_dv_v"] * D["pd_lick_residual_pf"] / room
    want = next(c for c in E12_PF if c >= max(floor_loop, floor_lick))
    assert floor_loop < floor_lick
    assert D["pd_cf_pf"] == want == 22.0


def test_negative_control_the_r40_design_had_too_little_phase_margin():
    """The round-1 stage: Cf 3.3 nF and PD_K on the 2 m M12 cable, (125 + 2 x 80) pF/m.
    With the cited 150 Ohm it is under 45 deg (the review's finding); with the 10 Ohm the
    first model used it looked fine. The minimum-Cf rule passed it either way."""
    m12 = P["phoenix_1407285"]
    c_m12 = (m12["c_core_shield_pf_per_m"] + 2 * m12["c_core_core_pf_per_m"]) * 1e-12 * 2.0
    old = dict(cf=3.3e-9, ccable=c_m12, cconn=0.0, rk=0.0)
    assert loop(**old)[0] < D["pd_pm_min_deg"]
    assert loop(**old, rout=10.0)[0] > D["pd_pm_min_deg"]
    cin = BPW["cd_pf_0v"] * 1e-12 + c_m12 + (OPA["cin_cm_pf"] + OPA["cin_diff_pf"]) * 1e-12
    assert 3.3e-9 >= 2 * math.sqrt(cin / (2 * math.pi * RF * OPA["gbw_mhz"] * 1e6))


def _overshoot(length_m: float) -> tuple[float, float]:
    """A 0 -> 1 uA photocurrent step (the comparator held off), 5 ns step cap: PD_TIA's
    overshoot as a fraction of its step, and the time to settle within 1 %."""
    w = _case(1e-6, 3.0, ccable=cable_c(length_m), ton=5e-6, twhite=1.0, tstop=150e-6,
              tmax=5e-9)
    v0, v1 = tia_level(0.0), tia_level(1e-6)
    peak = max(w["tia"])
    late = [t for t, v in zip(w["t"], w["tia"]) if abs(v - v1) > 0.01 * (v1 - v0)]
    return (peak - v1) / (v1 - v0), late[-1] - 5e-6


def test_a_small_signal_step_settles_without_ringing_at_the_design_run():
    """The loop in time: no overshoot to speak of, settled to 1 % within 6 Rf Cf."""
    over, settle = _overshoot(RUN)
    assert over < 0.02
    assert settle < 6 * TAU


def test_a_small_signal_step_at_the_cable_limit_overshoots_but_settles():
    """At design.pd_cable_len_max_m, with R49's 1 kOhm, the loop crosses near 67 kHz with
    119 deg: about 7 % overshoot (before R49: 42 kHz, 49 deg, about 20 %), settled within
    three periods of the crossover."""
    over, settle = _overshoot(D["pd_cable_len_max_m"])
    pm, fc = loop(ccable=cable_c(D["pd_cable_len_max_m"]))
    assert over < 0.25
    assert settle < 3 / fc


# --- one clean edge each way: a 0 -> full-white step -----------------------------------------

@pytest.mark.parametrize("iph", [IPH_MIN, IPH_MID, IPH_MAX], ids=["2uA", "10uA", "50uA"])
def test_step_gives_one_clean_edge_each_way(iph):
    """Dark -> full white at T_ON (the BPW34's 100 ns rise), white for 100 us, back to dark.
    PD_COMP rises once and falls once; the TIA crosses the whole band each way. The edges
    follow the light within 2 Rf Cf (8.8 us). A white that saturates the TIA (above 14.5 uA)
    falls later, within 4 Rf Cf: the forward-biased photodiode has pulled PD_K 0.35 V down,
    and Rf must recharge PD_K's 0.4 nF before the output can leave the rail (about 9 us)."""
    vth = commissioned_vth(iph)
    w = _case(iph, vth, **STEP)
    e = edges(w)
    assert [k for _, k in e] == ["rise", "fall"], e
    lo, hi = band(vth)
    assert min(w["tia"]) < lo and max(w["tia"]) > hi
    (t_rise, _), (t_fall, _) = e
    saturates = VB + iph * RF > VCC - SWING
    assert T_ON < t_rise < T_ON + 2 * TAU
    assert T_OFF < t_fall < T_OFF + (4 if saturates else 2) * TAU


def c_pd_k(ccable: float = SHEET["ccable"]) -> float:
    """Everything at PD_K, the connector side of R49's resistor: the BPW34, the cable, the
    receptacle and the ESD321."""
    return SHEET["cd"] + ccable + SHEET["cconn"] + SHEET["cesd"]


def latency(iph: float, crossing: float, ccable: float = SHEET["ccable"]) -> float:
    """Time for VB -> tia_level(iph) to pass `crossing`: the TIA's Rf Cf and, behind R49's
    resistor, the pole rk C(PD_K) (0.42 us at the 2.3 m run), as two real poles:
    y(t) = 1 - (t1 e^-t/t1 - t2 e^-t/t2) / (t1 - t2)."""
    lo, hi = tia_level(0.0), tia_level(iph)
    frac = (crossing - lo) / (hi - lo)
    t1, t2 = TAU, SHEET["rk"] * c_pd_k(ccable)
    if t2 < 1e-12:
        return TAU * math.log(1 / (1 - frac))
    a, b = 0.0, 50 * TAU
    for _ in range(200):
        m = (a + b) / 2
        y = 1 - (t1 * math.exp(-m / t1) - t2 * math.exp(-m / t2)) / (t1 - t2)
        a, b = (a, m) if y > frac else (m, b)
    return (a + b) / 2


@pytest.mark.parametrize("iph", [IPH_MIN, IPH_MID], ids=["2uA", "10uA"])
def test_step_latency_is_the_tia_time_constant_and_equal_each_way(iph):
    """The photodiode delay. The spec states no numeric photodiode timing budget (its
    photodiode is the display-timing ground truth: s4.1, s6.3, Phase 0 and the clock-map
    rows); what it needs is a delay that is fixed and the same on onset and offset, so the
    stimulus duration is unbiased and the onset is one per-rig constant. With the band
    centred by the commissioning rule, rise and fall each follow Rf Cf (4.4 us) and R49's
    rk C(PD_K) (0.42 us) to VIN1: 5.6 us at 2 uA, 3.8 us at 10 uA (latency()). The loop's own
    response and the comparator add up to 0.5 us, the same each way: simulated 5.7 us and
    4.3 us."""
    vth = commissioned_vth(iph)
    (t_r, _), (t_f, _) = edges(_case(iph, vth, **STEP))
    lo, hi = band(vth)
    want = latency(iph, hi)
    assert t_r - T_ON == pytest.approx(want, rel=0.1, abs=0.5e-6)
    assert t_f - T_OFF == pytest.approx(want, rel=0.1, abs=0.5e-6)
    assert abs((t_r - T_ON) - (t_f - T_OFF)) < 0.05 * TAU
    assert 3e-6 < want < 6e-6


def test_saturating_white_keeps_the_tia_input_in_its_common_mode_range():
    """At the top of the range the TIA saturates. The excess current forward-biases the
    photodiode, and PD_BIAS keeps IN- above (V-) - 0.1 V (SBOS406G, VCM range): there is no
    phase-reversal question to ask of a part whose datasheet does not answer it."""
    w = _case(IPH_MAX, commissioned_vth(IPH_MAX), **STEP)
    assert max(w["tia"]) > VCC - 0.05                      # it does saturate
    assert min(w["inn"]) > -OPA["vcm_below_vminus_v"]       # the OPA376's own IN- pin


def test_a_brighter_screen_than_commissioned_still_gives_one_edge():
    """Trimmer set for the weakest white, the strongest arrives: one rise, one fall. The
    edges are no longer symmetric: the rise comes almost at once, the fall waits for the
    saturated TIA to recharge PD_K (about 9 us, test_step_gives_one_clean_edge_each_way) and
    then come down through the whole swing (about Rf Cf ln 23 = 14 us). The commissioning
    rule (bench row 12) is what keeps the two delays equal."""
    e = edges(_case(IPH_MAX, commissioned_vth(IPH_MIN), **STEP))
    assert [k for _, k in e] == ["rise", "fall"], e
    (t_r, _), (t_f, _) = e
    assert t_r - T_ON < 0.5 * TAU
    assert 2 * TAU < t_f - T_OFF < 6 * TAU


def test_one_clean_edge_each_way_at_the_cable_limit():
    """25 m of 8761: R49's pole is 3.8 us there, so the weakest white's edges come ~11.6 us
    after the light, still the same each way (within 0.1 us)."""
    e = edges(_case(IPH_MIN, commissioned_vth(IPH_MIN), ccable=cable_c(D["pd_cable_len_max_m"]),
                    **STEP))
    assert [k for _, k in e] == ["rise", "fall"], e
    (t_r, _), (t_f, _) = e
    assert abs((t_r - T_ON) - (t_f - T_OFF)) < 0.1e-6
    assert 10e-6 < t_r - T_ON < 13e-6
    assert SHEET["rk"] * c_pd_k(cable_c(D["pd_cable_len_max_m"])) == pytest.approx(3.8e-6,
                                                                                abs=0.05e-6)


# --- the lick edge: the residual coupling between the two cables (ruling R44 item 5) ---------------

def lick(cres_pf: float = D["pd_lick_residual_pf"]) -> dict:
    """LICK_RAW to PD_K and to PD_BIAS, each the residual (an ASSUMPTION, part-selection s16.4)."""
    c = cres_pf * 1e-12
    return dict(cck=c, ccb=c, ldv=D["lick_dv_v"], ledge=D["lick_edge_ns"] * 1e-9)


# Dark patch: no light at all; the lick beam breaks at 20 us and is restored at 60 us.
LICK_DARK = dict(tlf=20e-6, tlr=60e-6, tstop=100e-6, tmax=5e-9)
# White patch: white from 1 us to the end; the lick edges come after it has settled.
LICK_WHITE = dict(ton=1e-6, twhite=1.0, tlf=40e-6, tlr=80e-6, tstop=120e-6, tmax=5e-9)


def test_the_residual_kick_clears_the_band_by_arithmetic():
    """dV Cres / Cf against the dark and white room to the band for the weakest commissioned
    white: 0.15 V of 0.275 V, design.pd_lick_margin_v to spare."""
    kick = D["lick_dv_v"] * D["pd_lick_residual_pf"] / D["pd_cf_pf"]
    assert kick <= _lick_kick_room(IPH_MIN) - D["pd_lick_margin_v"]


@pytest.mark.parametrize("iph", [IPH_MIN, IPH_MID], ids=["2uA", "10uA"])
def test_lick_edges_with_the_patch_dark_give_no_pd_comp_edge(iph):
    """Threshold commissioned for `iph`, patch dark: the beam breaks (LICK_RAW falls, pulling
    PD_K down and PD_TIA up toward VIN1) and is restored. PD_COMP never moves, and PD_TIA
    stays design.pd_lick_margin_v below VIN1."""
    vth = commissioned_vth(iph)
    w = _case(0.0, vth, **lick(), **LICK_DARK)
    assert edges(w) == []
    assert max(w["tia"]) < band(vth)[1] - D["pd_lick_margin_v"]
    assert max(w["tia"]) > tia_level(0.0) + 0.05           # the kick did arrive


@pytest.mark.parametrize("iph", [IPH_MIN, IPH_MID], ids=["2uA", "10uA"])
def test_lick_edges_with_the_patch_white_give_no_pd_comp_edge(iph):
    """Threshold commissioned for `iph`, patch white: one rise for the light, then the beam
    breaks and is restored (LICK_RAW rising pulls PD_TIA down toward VIN2). No fall, and
    PD_TIA stays design.pd_lick_margin_v above VIN2."""
    vth = commissioned_vth(iph)
    w = _case(iph, vth, **lick(), **LICK_WHITE)
    e = edges(w)
    assert [k for _, k in e] == ["rise"], e
    assert e[0][0] < LICK_WHITE["tlf"]
    after = [v for t, v in zip(w["t"], w["tia"]) if t > LICK_WHITE["tlf"] - 5e-6]
    assert min(after) > band(vth)[0] + D["pd_lick_margin_v"]


def test_negative_control_at_the_loop_floor_cf_the_residual_eats_the_margin():
    """Cf at R44's loop floor (6.8 pF): the same 1 pF residual carries PD_TIA to within
    71 mV of VIN1 (0.21 V of kick with R49's 1 kOhm and the cable filtering it; the
    arithmetic bound, dV Cres / Cf, is 0.49 V and a faster loop would approach it). It
    does not fire here, but the margin is gone. This is why Cf is 22 pF and not the
    smallest stable value."""
    vth = commissioned_vth(IPH_MIN)
    w = _case(0.0, vth, cf=6.8e-12, **lick(), **LICK_DARK)
    assert max(w["tia"]) > band(vth)[1] - D["pd_lick_margin_v"]


# --- one clean edge each way: a slow ramp with ripple ------------------------------------------

RAMP = dict(ton=0.1e-3, tramp=5e-3, twhite=2e-3, tstop=12.5e-3, tmax=1e-7,
            ripple=D["pd_ripple_frac"], fripple=D["pd_ripple_hz"])


@pytest.mark.parametrize("fr", ["pd_ripple_hz", "pd_ripple_hz_low"])
@pytest.mark.parametrize("iph", [IPH_MIN, IPH_MID], ids=["2uA", "10uA"])
def test_slow_ramp_with_backlight_ripple_gives_one_edge_each_way(iph, fr):
    """A 5 ms transition each way (a slow LCD, or a fade) with the photocurrent modulated
    +-design.pd_ripple_frac at design.pd_ripple_hz (a backlight's PWM: ASSUMED, the panel's
    is unknown). The TIA output dwells in the band for milliseconds while ripple crosses
    the threshold many times; the hysteresis must hold it to one edge. With Rf Cf at
    4.4 us the TIA passes the ripple unfiltered."""
    vth = commissioned_vth(iph)
    w = _case(iph, vth, **{**RAMP, "fripple": D[fr]})
    e = edges(w)
    assert [k for _, k in e] == ["rise", "fall"], e


HARSH = {**RAMP, "ripple": 0.25, "fripple": 1000.0}


def test_harsh_ripple_with_hysteresis_still_gives_one_edge_each_way():
    """+-25 % at 1 kHz, five times the assumed ripple, unfiltered by the TIA: at the band
    the ripple is +-69 mV against the 150 mV band. One rise, one fall."""
    iph = IPH_MIN
    e = edges(_case(iph, commissioned_vth(iph), **HARSH))
    assert [k for _, k in e] == ["rise", "fall"], e


def test_negative_control_without_hysteresis_the_same_ramp_chatters():
    """The same harsh ramp with R2 -> 1 TOhm (no external hysteresis; the 1.2 mV internal is
    not modelled): many edges, so the bench can see chatter."""
    iph = IPH_MIN
    w = _case(iph, commissioned_vth(iph) * (1 + R1 / R2) - HYST / 2, rh=1e12, **HARSH)
    assert len(edges(w)) > 2          # more than one rise and one fall


def test_the_trip_points_are_where_equations_4_and_5_put_them():
    """Read the TIA voltage at each PD_COMP edge on the slow ramp without ripple: the rise
    is at VIN1, the fall at VIN2, within the TIA's settling on a 5 ms ramp."""
    iph = IPH_MID
    vth = commissioned_vth(iph)
    w = _case(iph, vth, **{**RAMP, "ripple": 0.0})
    lo, hi = band(vth)
    (t_r, _), (t_f, _) = edges(w)
    v_at = {t: v for t, v in zip(w["t"], w["tia"])}
    assert v_at[t_r] == pytest.approx(hi, abs=0.01)
    assert v_at[t_f] == pytest.approx(lo, abs=0.01)
