"""The two BNC loops between this carrier and wl-juicer, simulated under ngspice:
hardware/spice/dose_out.cir (our dose drive into wl-juicer's input) and
hardware/spice/witness_in.cir (wl-juicer's witness sink into our front end).

wl-juicer's side is its Step 9f topology, read at wl-juicer-build a7c1132 (Step 9i merged;
pushed since: origin/wl-juicer-build at 134ff0a contains it), with the designators of its hardware/gen/bnc_designators.py
(datasheet-params.toml [wl_juicer]; its spec s2.3, s4.1, s12 and hardware/spice/bnc_loops.py).
Every level is referenced to the BNC shell, which is our DGND: node 0 in both benches.

Each .cir carries its defaults as `.param` lines; a case overrides some of them, writes a
copy, runs `ngspice -b`, and reads back the `name = value` lines its .control block prints
(the same batch-mode pattern as wl-juicer's hardware/spice/bnc_loops.py). The numbers are
asserted, not plotted.
"""
import math
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from functools import lru_cache
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SPICE = REPO / "hardware" / "spice"
sys.path.insert(0, str(REPO))

from wl_touchtrain.bridge.policy import DOSE_HIGH_US, DOSE_LOW_MIN_US  # noqa: E402

P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
D, J = P["design"], P["wl_juicer"]
AHCT, LVC, TLP = P["sn74ahct1g126"], P["sn74lvc1g17"], P["tlp291"]
NGSPICE = shutil.which("ngspice") or "/opt/homebrew/bin/ngspice"

pytestmark = pytest.mark.skipif(not Path(NGSPICE).exists(), reason="ngspice not installed")

VT = 1.380649e-23 * 300.15 / 1.602176634e-19       # kT/q at ngspice's default 27 C
RAIL_3V3_MAX = 3.3 * (1 + P["ap2112k_3v3"]["vout_tol_pct"] / 100)   # 3.3495 V
RAIL_3V3_MIN = 3.3 * (1 - P["ap2112k_3v3"]["vout_tol_pct"] / 100)   # 3.2505 V
VT_NEG_MIN = LVC["vt_neg_min_v_3v"]       # 0.89 V: the lowest falling threshold (part-selection s6)
VT_POS_MAX = LVC["vt_pos_max_v_4v5"]      # 2.74 V: the highest rising threshold
LOW_REQ = VT_NEG_MIN - D["witness_low_guard_v"]   # 0.74 V


def run(cir: str, **params) -> dict[str, float]:
    text = (SPICE / cir).read_text()
    for name, value in params.items():
        pat = re.compile(rf"^\.param {name}=\S+", re.M)
        assert pat.search(text), f"{cir} has no .param {name}"
        text = pat.sub(f".param {name}={value!r}", text)
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / cir
        path.write_text(text)
        out = subprocess.run([NGSPICE, "-b", str(path)], capture_output=True, text=True)
    res = {}
    for line in out.stdout.splitlines():
        m = re.match(r"\s*(\w+)\s+=\s+([-+\d.eE]+)", line)
        if m:
            res[m.group(1).lower()] = float(m.group(2))
    assert res, out.stdout + out.stderr
    return res


@lru_cache(maxsize=None)
def dose(**kw) -> dict[str, float]:
    return run("dose_out.cir", **kw)


def led_is_for(vf: float, i: float, n: float = 2.0, rs: float = 2.0) -> float:
    """Saturation current that puts the dose LED at `vf` volts at `i` amps (same N and RS as
    wl-juicer's IRED model). The model's VF then rises with current above `i`."""
    return i / math.exp((vf - i * rs) / (n * VT))


# The bounded LED forward voltage (ruling R37): TLP291 p.3 VF max 1.4 V is stated at IF 10 mA,
# 25 C; p.5's IF-VF curves rise with IF, so it bounds VF at our ~0.6 mA. The lab's cold
# corner (wl-juicer spec s6.4: 25 +- 15 C, so 10 C) adds 15 K x 1.9 mV/K, read off p.5's
# dVF/dTa-IF curve near 0.6 mA (a reference curve, not a guarantee): 1.4285 V.
COLD_K = 25.0 - J["lab_ambient_min_c"]
VF_BOUNDED = TLP["vf_max_v_10ma"] + COLD_K * abs(TLP["vf_dvdt_mv_c_06ma"]) * 1e-3
TOL = D["dose_r_tol_pct"] / 100
# Pinned at the 0.5 mA requirement, so the model's VF is at least VF_BOUNDED at every current
# the bounded case can reach (it can only be higher).
BOUNDED = dict(voh=AHCT["voh_min_v_vcc4v5_ioh8ma"],
               led_is=led_is_for(VF_BOUNDED, J["input_switch_max_ma"] * 1e-3),
               rser=D["dose_series_ohm"] * (1 + TOL),
               rpdb=D["dose_bnc_pulldown_kohm"] * 1e3 * (1 - TOL),
               r17=J["input_series_ohm"] * (1 + J["input_r_tol_pct"] / 100),
               r18=J["input_led_ohm"] * (1 + J["input_r_tol_pct"] / 100))
NOMINAL_VF = dict(voh=AHCT["voh_min_v_vcc4v5_ioh8ma"],
                  led_is=led_is_for(J["input_led_vf_v"], 0.68e-3))


def ctr_needed_pct(i_led: float) -> float:
    """wl-juicer's R19 (100 kOhm to +5 V) needs 50 uA from U6's collector."""
    return 100 * (5.0 / (J["input_collector_pullup_kohm"] * 1e3)) / i_led


# --- the dose drive ------------------------------------------------------------

# Our CDSOD323-T08LC on DOSE_BNC (ruling R46). Bourns gives ID <= 2 uA at VWM 8 V and 25 C
# only. ASSUMED hot: x16 (doubling every 10 K from 25 C to wl-juicer's 66 C), drawn from the
# line, in the ON cases where it costs current. In the released and unplugged cases it is
# left at 0: it can only draw the line down, which helps those.
T08 = P["cdsod323_t08lc"]
ILEAK_TVS_HOT = T08["id_max_ua_vwm"] * 16 * 1e-6                 # 32 uA, ASSUMED
LEAK_OE = P["rp2350"]["iin_max_ua"] + AHCT["ii_max_ua"]          # 2 uA into DOSE_OE
LEAK_5V = AHCT["ioz_max_ua"] + LVC["ii_max_ua"]                   # 7.5 uA into DOSE_5V


def test_dose_low_with_oe_released():
    """DOSE_OE floating at the MCU (reset, or unflashed), DOSE_MCU driven HIGH (the worst
    pad state), every leakage sourced into the line, wl-juicer's TVS leakage included: the
    buffer stays Hi-Z and the LED current stays under 10 uA for the whole run."""
    r = dose(roe=1e9, ileak_oe=LEAK_OE * 1e-6, ileak_5v=LEAK_5V * 1e-6)
    assert r["voe_max"] < AHCT["vil_max_v"] - 0.5          # ~20 mV against VIL 0.8 V
    assert r["iled_max"] < 10e-6
    # RWD_CMD's tap reads LOW: the recorder sees no command.
    assert r["v5_max"] < VT_NEG_MIN


def test_dose_line_reads_low_with_the_juicer_unplugged():
    """No juicer on the BNC: only our 47 kOhm holds the line. RWD_CMD must still read LOW."""
    r = dose(roe=1e9, rcoax=1e9, ileak_oe=LEAK_OE * 1e-6, ileak_5v=LEAK_5V * 1e-6)
    assert r["v5_max"] < VT_NEG_MIN - 0.5                   # 7.5 uA x 47k = 0.35 V


def test_dose_on_current_bounded_worst_case():
    """Ruling R37. The requirement is wl-juicer s12's per-board row: its input switches at
    <= 0.5 mA, at ambient and at the hot soak (spec s12, wl-juicer-build a7c1132).

    The bounded case: the buffer at its guaranteed VOH 3.8 V (SCLS380L s5.5, IOH -8 mA, VCC
    4.5 V, -40 to 125 C); the LED at VF_BOUNDED (TLP291 p.3 max plus the 10 C cold corner);
    our 100 Ohm and wl-juicer's R17 100 Ohm and R18 3.6 kOhm at +1 %; our 47 kOhm at -1 %
    (the most it takes from the line).

    ASSUMPTIONS, stated because no source gives them: (1) the buffer's VCC, the recorder header's +5V
    at the carrier, is >= 4.5 V under load. R65: that is the CM5's own 5 V input, which the
    CM5 datasheet s3.1 holds "at least 4.75 V" in operation, so only the J8/J1 and trace drop
    (<= 0.25 V) is assumed; bench-day step 13 measures it. (wl-juicer's R17 and R18 are 1 %
    parts: its spec s4.1 and their Values, "100 1%" and "3.6k 1%", ruling R-L66.)"""
    r = dose(**BOUNDED, ileak_tvs=ILEAK_TVS_HOT)
    i = r["iled_on"]
    assert i > J["input_switch_max_ma"] * 1e-3
    assert r["iled_idle"] < 10e-6                            # LOW before the pulse
    # For the record: ~0.613 mA, ~23 % over the requirement, CTR needed ~8.2 %. Our T08LC's
    # 32 uA (assumed hot) costs ~0.8 uA: the 100 Ohm from a stiff 3.8 V barely moves.
    assert i == pytest.approx(0.613e-3, abs=0.003e-3)
    assert (i / (J["input_switch_max_ma"] * 1e-3) - 1) == pytest.approx(0.225, abs=0.01)
    assert ctr_needed_pct(i) == pytest.approx(8.16, abs=0.1)


def test_our_dose_tvs_costs_the_led_almost_nothing():
    """R46. The T08LC at the BNC: VWM 8 V against the <= 5.25 V the buffer can put there, so
    it never conducts in use; its leakage is drawn through our 100 Ohm from a stiff source.
    A full 1 mA of leakage (500 x Bourns' 25 C maximum) still leaves the bounded case above
    wl-juicer's 0.5 mA row."""
    base = dose(**BOUNDED)["iled_on"]
    hot = dose(**BOUNDED, ileak_tvs=ILEAK_TVS_HOT)["iled_on"]
    assert 0 <= base - hot < 1e-6
    assert dose(**BOUNDED, ileak_tvs=1e-3)["iled_on"] > J["input_switch_max_ma"] * 1e-3
    assert T08["vwm_v"] > AHCT["vcc_max_v"]
    most = dose(voh=AHCT["vcc_max_v"])
    assert most["v5_max"] < T08["vbr_min_v_1ma"]


def test_dose_on_current():
    """NOMINAL VF (wl-juicer s4.1 arithmetic): the buffer at its guaranteed 3.8 V, the LED
    at wl-juicer s4.1's 1.2 V, nominal resistors: >= 0.68 mA (R25). This is not a worst case:
    the LED's VF is pinned at its nominal value (ruling R37; the bounded case is above)."""
    floor = dose(**NOMINAL_VF)
    assert floor["iled_on"] >= D["dose_led_floor_ma"] * 1e-3
    assert floor["iled_idle"] < 10e-6                        # LOW before the pulse
    # Nominal (VOH ~5 V, the IRED model of bnc_loops.py) and the most it can be (VCC 5.5 V,
    # no output drop), against the opto's 50 mA absolute maximum (TLP291 p.3).
    nominal = dose(voh=5.0)
    assert 0.95e-3 <= nominal["iled_on"] <= 1.10e-3
    most = dose(voh=AHCT["vcc_max_v"])
    assert most["iled_on"] <= TLP["if_max_ma"] * 1e-3
    assert most["iled_on"] < 1.25e-3


def test_dose_ctr_needed_against_the_gb_guarantee():
    """wl-juicer's R19 (100 kOhm to +5 V) needs 50 uA. At the nominal-VF current that is CTR
    ~7.4 % (our R25 figure, which wl-juicer s4.1 quoted until its Step 9h); at the bounded
    worst case ~8.2 % (its s4.1 now). Rank GB
    guarantees IC/IF(sat) >= 30 % at IF = 1 mA, VCE 0.4 V (TLP291 2014-09-22 p.4, Coupled
    Electrical Characteristics, Rank GB row). Both currents lie BELOW that 1 mA test point,
    so the guarantee does not reach them: wl-juicer's s12 per-board row (switches at <= 0.5
    mA) is the proof, and the bounded case is above that row."""
    i = dose(**NOMINAL_VF)["iled_on"]
    assert ctr_needed_pct(i) == pytest.approx(J["input_ctr_needed_pct_068ma"], abs=0.1)
    assert ctr_needed_pct(i) == pytest.approx(D["dose_ctr_needed_pct"], abs=0.1)
    worst = dose(**BOUNDED)["iled_on"]
    for cur in (i, worst):
        assert ctr_needed_pct(cur) < TLP["ctr_sat_min_pct_gb_1ma"]
        assert cur < 1.0e-3                                  # below the guarantee point
        assert cur > J["input_switch_max_ma"] * 1e-3         # above wl-juicer's s12 row


def test_dose_line_falls_within_microseconds_and_the_low_meets_5_ms():
    """wl-juicer's input turns off in ~2 ms, so it needs >= 5 ms LOW between commands (its
    s3.1, s4.1). Our own edge is fast (the LED is out 100 us after the fall) and the bridge
    holds the line LOW for DOSE_LOW_MIN_US = 50 ms: ten times the rule."""
    r = dose()
    assert r["iled_after"] < 10e-6
    assert DOSE_LOW_MIN_US >= 10 * J["input_min_low_between_commands_ms"] * 1000
    assert DOSE_HIGH_US >= 1000                              # spec s3.5: pulses >= 1 ms


# --- the witness ---------------------------------------------------------------

def k_temp(hot: bool) -> float:
    return J["witness_ic_k_66c"] if hot else 1.0


def vsat(hot: bool) -> float:
    return J["witness_vce_sat_worst_v"] * (J["witness_vce_sat_k_66c"] if hot else 1.0)


K_AGE = D["witness_k_age"]                    # 0.25: the design case (ruling R38(b))
K_AGE_REPORTED = D["witness_k_age_reported"]  # 0.5: reported beside it, not designed to


def sink(hot: bool, k_age: float = K_AGE) -> float:
    """U9's derated sink capability, amps: the GB CTR floor (>= 100 % at IF = 5 mA, p.2;
    no credit for the rise to 6.3 mA) at wl-juicer's weakest drive, times the IC-Ta
    reference factor at 66 C, times the LED-ageing factor (x0.25 design case, R38(b))."""
    return (TLP["ctr_min_pct_gb_5ma"] / 100 * J["witness_if_worst_ma"] * 1e-3
            * k_temp(hot) * k_age)


def saturated_limit(hot: bool, k_age: float = K_AGE) -> float:
    """The most U9 may be asked for and still sit inside Toshiba's VCE(sat) <= 0.3 V
    guarantee: its forced ratio IC/IF = 0.3 (2.4 mA at 8 mA, p.4), at the weakest drive,
    scaled by the same temperature and ageing factors as the CTR."""
    return 0.3 * J["witness_if_worst_ma"] * 1e-3 * k_temp(hot) * k_age


R_LOOP = D["witness_series_ohm"] + J["witness_series_ohm"]           # our 100 + wl-juicer's R23


def floor_ohms(k_age: float = K_AGE) -> dict[str, float]:
    """The pull-up floor, ohms, from each constraint at the hot corner (the binding one).
    A pull-up of R asks I = (rail - VCE) / (R + R_LOOP)."""
    v = RAIL_3V3_MAX - vsat(True)
    low_limit = (LOW_REQ - vsat(True)) / R_LOOP
    return {
        "sink": v / sink(True, k_age) - R_LOOP,
        "saturation": v / saturated_limit(True, k_age) - R_LOOP,
        "low_level": v / low_limit - R_LOOP,
    }


def test_witness_pullup_floor_is_derived_and_10k_clears_it():
    """R21, R35, R36, R38: the fitted pull-up must clear max(our derived floor, wl-juicer's
    floor). Our derived floor, at the x0.25 ageing design case and 66 C, is set by keeping U9
    in saturation: ~8.2 kOhm. wl-juicer's is now 10 kOhm nominal, a requirement, with +-1 %
    allowed, so >= 9.90 kOhm actual (its spec s2.3, rulings R-L65 and R-L71; 4.7 kOhm under
    R-L64). It is the larger, so it binds; R34 (10 kOhm, 0.1 % since ruling R71:
    9.99-10.01 kOhm) meets it."""
    f = floor_ohms()
    derived = max(f.values())
    theirs = J["witness_pullup_floor_kohm"] * 1e3
    theirs_min = theirs * (1 - J["witness_pullup_floor_tol_pct"] / 100)
    assert J["witness_pullup_floor_kohm"] == 10.0 and theirs_min == pytest.approx(9.90e3)
    required = max(derived, theirs)
    assert required == theirs                                # wl-juicer's binds now
    assert R_PU >= required                                  # nominal against nominal
    assert R_PU_MIN >= theirs_min - 1e-6                     # 9.99 kOhm against 9.90 kOhm
    assert R_PU_MIN >= derived                               # and against ours, at -0.1 %
    assert max(f, key=f.get) == "saturation"
    assert derived == pytest.approx(8.24e3, abs=0.05e3)
    # Reported beside it (R38(b)): at x0.5 the derived floor would be ~4.0 kOhm.
    assert max(floor_ohms(K_AGE_REPORTED).values()) == pytest.approx(4.02e3, abs=0.05e3)


def witness(**kw) -> dict[str, float]:
    return run("witness_in.cir", **kw)


def test_witness_reads_fault_when_unplugged():
    """Nothing on the BNC: the 10 kOhm pull-up holds the node above VT+ max at the low rail,
    against every leakage drawn out of it, and the buffer output is HIGH (Fault)."""
    r = witness(**ESD321, vrail=RAIL_3V3_MIN, rcoax=1e9, ileak_in=7e-6)
    assert r["vin"] > VT_POS_MAX
    assert r["vy"] == pytest.approx(3.3)


NX, TVS = P["nexperia_bat54"], P["cdsod323_t08l"]
# Our ESD321 at the witness BNC (ruling R46): 1.1 pF, <= 50 nA across temperature.
ESD321 = dict(cesd=P["esd321"]["cline_max_pf"] * 1e-12,
              iesd=P["esd321"]["ileak_max_na_vrwm_temp"] * 1e-9)
LEAK_OURS = LVC["ii_max_ua"] + P["bat54s"]["ir_max_ua_25v"]          # 7 uA, our side

R_PU = D["witness_pullup_kohm"] * 1e3                                # R34, 10 kOhm nominal
R_PU_MAX = R_PU * (1 + D["witness_pullup_tol_pct"] / 100)            # 10.01 kOhm: the HIGH's corner
R_PU_MIN = R_PU * (1 - D["witness_pullup_tol_pct"] / 100)            # 9.99 kOhm: the LOW's corner
R_PU_1PCT = R_PU * 1.01      # the 1 % part's +1 % end, R34 until ruling R71 (for the record)


def released_budget_ua() -> tuple[float, float]:
    """(in all, wl-juicer's share) in uA: the most that may leak out of our node with the
    line released and leave it at VT+ max, at the +3V3 rail's low end, with R34 at its
    +0.1 % end (10.01 kOhm, ruling R71). A larger pull-up drops more per uA, so the tolerance
    end, not the nominal value, sets the budget: 51.00 uA in all, 44.00 uA for wl-juicer
    (s15.4)."""
    in_all = (RAIL_3V3_MIN - VT_POS_MAX) / R_PU_MAX * 1e6
    return in_all, in_all - LEAK_OURS


def iceo_66c_interpolated() -> float:
    """uA. TLP291 p.3's guaranteed hot row (ICEO <= 50 uA at Ta 85 C, VCE 48 V), carried
    down to 66 C along p.6's ICEO-Ta reference curve, which is a straight line on its log
    axis from 0 to 110 C (0.0435 decades per K): 50 x 10^(-0.0435 x 19) = 7.5 uA. The
    interpolation uses a reference curve; the guaranteed row itself is 50 uA."""
    return TLP["iceo_max_ua_85c"] * 10 ** (-TLP["iceo_dec_per_c"] * (85 - J["interior_max_c"]))


def d5_66c_scaled() -> float:
    """uA. wl-juicer's D5 (D3 before its Step 9g renumbering) is a Nexperia BAT54,215. Its
    data sheet gives only a maximum, IR <= 2 uA at VR 25 V, 25 C (Table 7), and no typical.
    Fig 2 (typical) gives 0.42 uA at 25 C and 24 uA at 85 C at VR 3.3 V; log-interpolated to
    66 C that is ~6.7 uA typical, scaled by Table 7's 2 uA maximum over Fig 2's own 1.6 uA
    typical reading at 25 V, 25 C (x1.25) to ~8.3 uA. A typical curve times a ratio: not a
    guarantee (wl-juicer part-selection s13.3 reads it the same way)."""
    lo, hi = NX["ir_typ_ua_3v3_25c"], NX["ir_typ_ua_3v3_85c"]
    typ = lo * (hi / lo) ** ((J["interior_max_c"] - 25) / 60)
    return typ * NX["ir_max_ua_25v_25c"] / NX["ir_typ_ua_25v_25c"]


def test_witness_reads_high_when_the_juicer_releases_it():
    """Juicer powered, U9 off (a dose, or a fault), at 25 C: IC(off) 10 uA (p.4, at VCE 48 V),
    D5 (Nexperia BAT54, Table 7: 2 uA) and TVS2 (2 uA at VWM) still read HIGH, with R34 at
    nominal and at its +0.1 % end (10.01 kOhm)."""
    leak = (TLP["ic_off_max_ua"] + NX["ir_max_ua_25v_25c"] + TVS["id_max_ua_vwm"]) * 1e-6
    for rpu in (R_PU, R_PU_MAX):
        r = witness(**ESD321, vrail=RAIL_3V3_MIN, rpu=rpu, armed=0, ioff=leak,
                    ileak_in=LEAK_OURS * 1e-6)
        assert r["vin"] > VT_POS_MAX
        assert r["vy"] == pytest.approx(3.3)


def test_witness_reads_high_when_released_at_66c():
    """R38(c). The same release with wl-juicer's interior at 66 C and the +3V3 rail at its
    low end. U9's dark current is iceo_66c_interpolated() (7.5 uA), D5's is d5_66c_scaled()
    (8.3 uA). TVS2: Bourns gives ID <= 2 uA at VWM 8 V and 25 C only and no temperature
    data, so ASSUMED: its leakage at 3.3 V and 66 C does not exceed that 2 uA. Our side,
    on the carrier at lab ambient (<= 40 C, assumed): LVC II 5 uA + BAT54S 2 uA.

    The node clears VT+ max with this sum, with R34 at nominal and at its +0.1 % end
    (10.01 kOhm, the released HIGH's corner). How much the unsourced terms may grow is
    test_witness_released_66c_headroom_for_the_record."""
    leak = iceo_66c_interpolated() + d5_66c_scaled() + TVS["id_max_ua_vwm"]
    for rpu, vin in ((R_PU, 2.991), (R_PU_MAX, 2.991)):
        r = witness(**ESD321, vrail=RAIL_3V3_MIN, rpu=rpu, armed=0, ioff=leak * 1e-6,
                    ileak_in=LEAK_OURS * 1e-6)
        assert r["vin"] > VT_POS_MAX
        assert r["vy"] == pytest.approx(3.3)
        assert r["vin"] == pytest.approx(vin, abs=0.005)


def test_witness_released_66c_headroom_for_the_record():
    """R38(c), reported not designed around. (1) The juicer-side leakage that puts our node
    exactly at VT+ max, low rail, R34 at its +0.1 % end (10.01 kOhm): ~44.00 uA (43.5 uA at
    the 1 % part's 10.1 kOhm, the figure of counterpart note r2 before ruling R71). (2) With only the
    guaranteed rows taken at face value -- ICEO 50 uA (p.3, 85 C) and D5 on Fig 2's 85 C
    curve x 1.25 (30 uA),
    TVS 2 uA -- the node sits at ~2.35 V, BELOW VT+ max 2.74 V: the HIGH is then not proven.
    No pull-up both clears the x0.25 floor (8.24 kOhm) and holds that case HIGH (it needs
    <= ~5.7 kOhm)."""
    assert released_budget_ua()[1] == pytest.approx(44.00, abs=0.01)
    rows = (TLP["iceo_max_ua_85c"]
            + NX["ir_typ_ua_3v3_85c"] * NX["ir_max_ua_25v_25c"] / NX["ir_typ_ua_25v_25c"]
            + TVS["id_max_ua_vwm"])
    r = witness(**ESD321, vrail=RAIL_3V3_MIN, armed=0, ioff=rows * 1e-6,
                ileak_in=LEAK_OURS * 1e-6)
    assert r["vin"] == pytest.approx(2.351, abs=0.01)
    assert r["vin"] < VT_POS_MAX
    r_max = (RAIL_3V3_MIN - VT_POS_MAX) / ((rows + LEAK_OURS) * 1e-6)
    assert r_max < max(floor_ohms().values())


def test_released_high_budget_is_taken_at_the_pullups_tolerance_end():
    """Part-selection s15.4, ruling R71. The released HIGH is the pull-up less what leaks out
    of our node, so the LARGER the pull-up, the less may leak: the budget belongs at R34's
    tolerance end, not at its nominal 10 kOhm. Since R71 R34 is a 0.1 % thin-film part
    (YAGEO RT0603BRB0710KL), so the end is 10.01 kOhm: 51.00 uA in all and 44.00 uA once our
    own 7 uA is out. Nominal would say 51.05 / 44.05 uA (s15.4 until counterpart note r2);
    the 1 % part's 10.1 kOhm said 50.54 / 43.54 uA (r2 until R71). wl-juicer's promise (its
    spec s12 and s14, ruling R-L71: <= 43 uA at 66 C, measured on every board) is a hard
    ceiling with about 0.95 uA (about 9.5 mV) left, and SPICE at 10.01 kOhm with exactly that
    leakage must still read HIGH."""
    bom = (REPO / "hardware" / "carrier" / "carrier-bom-order.csv").read_text().splitlines()
    r34 = [row for row in bom if re.search(r"\bR34\b", row.split('"')[1] if '"' in row else "")]
    assert len(r34) == 1 and D["witness_pullup_mpn"] in r34[0] and "0.1 %" in r34[0]
    assert r34[0].startswith('"R34","10k 0.1%"')              # its own line, not the 1 % 10k
    assert D["witness_pullup_mpn"] == "RT0603BRB0710KL"       # YAGEO RT: B = 0.1 %, B = 10 ppm/K
    assert D["witness_pullup_tol_pct"] == 0.1

    r_max = R_PU_MAX
    in_all, theirs = released_budget_ua()
    assert in_all == pytest.approx((RAIL_3V3_MIN - VT_POS_MAX) / r_max * 1e6)
    assert in_all == pytest.approx(51.00, abs=0.01)
    assert theirs == pytest.approx(44.00, abs=0.01)
    nominal_theirs = (RAIL_3V3_MIN - VT_POS_MAX) / R_PU * 1e6 - LEAK_OURS
    one_pct_theirs = (RAIL_3V3_MIN - VT_POS_MAX) / R_PU_1PCT * 1e6 - LEAK_OURS
    assert theirs < nominal_theirs                       # the tolerance end is the binding one
    assert nominal_theirs == pytest.approx(44.05, abs=0.01)    # neither of the superseded
    assert one_pct_theirs == pytest.approx(43.54, abs=0.01)    # figures passes the asserts above
    # R34's TCR (10 ppm/K) on the carrier at <= 40 C, assumed: <= 0.015 %, about 8 nA.
    r_hot = r_max * (1 + D["witness_pullup_tcr_ppm"] * 1e-6 * (D["carrier_ambient_max_c"] - 25))
    assert in_all - (RAIL_3V3_MIN - VT_POS_MAX) / r_hot * 1e6 < 0.01

    promise = J["witness_leak_promise_ua_66c"]
    assert promise == 43.0
    assert promise <= theirs
    # Our ESD321 at J7 (R46, <= 50 nA) is outside s15.4's 7 uA; it still fits. What is left
    # is the headroom R71 asks to be stated: about 0.95 uA, about 9.5 mV at 10.01 kOhm.
    esd = P["esd321"]["ileak_max_na_vrwm_temp"] * 1e-3
    headroom = in_all - promise - LEAK_OURS - esd
    assert headroom == pytest.approx(0.95, abs=0.01)
    assert headroom * 1e-6 * r_max * 1e3 == pytest.approx(9.5, abs=0.1)    # mV
    # The promise is wl-juicer's measured TOTAL at J5 (its s12 fixture reads all of it), so
    # the bench's own juicer-side leaks (the 2.75 MOhm TVS shunt, D5's model current) are
    # switched off here rather than counted twice.
    once = dict(ESD321, vrail=RAIL_3V3_MIN, rpu=r_max, armed=0, rlk2=1e15, ad5=1e-9,
                ileak_in=LEAK_OURS * 1e-6)
    r = witness(**once, ioff=promise * 1e-6)
    assert r["vin"] > VT_POS_MAX
    assert r["vin"] == pytest.approx(2.7495, abs=0.001)   # about 9.5 mV over VT+ max
    assert r["vy"] == pytest.approx(3.3)
    # One more uA than the headroom and the node is under VT+ max: the ceiling is hard.
    assert witness(**once, ioff=(promise + 1.0) * 1e-6)["vin"] < VT_POS_MAX
    # For the record: wl-juicer's Step 9h promise (44 uA, its R-L69, taken from our nominal
    # figure) would NOT have held at the 1 % part's 10.1 kOhm. That is why R-L71 replaced it.
    assert witness(**dict(once, rpu=R_PU_1PCT), ioff=44e-6)["vin"] < VT_POS_MAX

    # The document carries the tolerance-end figures, not the nominal or the 1 % ones.
    ps = (REPO / "hardware" / "part-selection.md").read_text()
    s154 = " ".join(ps[ps.index("### 15.4"):ps.index("\n---", ps.index("### 15.4"))].split())
    assert "at most **51.00 µA in all, 44.00 µA** once our own 7 µA" in s154
    assert "at most **50.5 µA in all" not in s154 and "at most 51 µA in all" not in s154
    assert "**43 µA is a hard ceiling**" in s154


def test_no_fallback_receiver_is_verified_yet():
    """Rulings R71, R72 (part-selection s6, s15.4; counterpart note r2 s3). A receiver with a
    lower guaranteed threshold is the fallback if a board's measured leakage does not fit,
    but none is verified yet. The SN74LVC1G34 (SCES519O) is unusable on this line: no
    hysteresis, and s5.3 limits the input edge to 10 ns/V at 3.3 V, while U9's release
    through 10 kOhm takes ~150 us (TLP291 p.7, our reading): tens of us per volt. The
    SN74LVC1G14 (SCES218AA s5.5) has the 1G17's 2.74 V bound at our rail and inverts. The
    SN74AUP1G17 (SCES579J) is the candidate: same DBV pinout, non-inverting Schmitt, but its
    highest threshold row is VCC 3 V and VCC max is 3.6 V, so VT+ at 3.3 V is unbounded."""
    g34, g14, aup = P["sn74lvc1g34"], P["sn74lvc1g14"], P["sn74aup1g17"]
    # LVC1G34: ~150 us over a ~3 V swing is ~50 000 ns/V, against a 10 ns/V limit.
    release_ns_per_v = 150e3 / 3.0
    assert g34["dt_dv_max_ns_per_v_3v3"] == 10.0
    assert release_ns_per_v > 1000 * g34["dt_dv_max_ns_per_v_3v3"]
    # LVC1G14: the only bound covering our rail is the 4.5 V row, the same as the 1G17's.
    assert g14["vt_pos_max_v_4v5"] == VT_POS_MAX and g14["inverting"]
    # AUP1G17: same pinout; its rows stop at 3 V and VCC max is 3.6 V, so nothing brackets
    # our rail from above. What it does say: II <= 0.5 uA, +-4 mA at 3 V.
    assert aup["pins_dbv"] == LVC["pins_dbv"]
    assert (aup["vt_pos_min_v_3v"], aup["vt_pos_max_v_3v"]) == (1.88, 2.29)
    assert aup["vcc_max_v"] == 3.6 and RAIL_3V3_MAX < aup["vi_max_v"]
    assert not any(k.startswith("vt_pos_max_v_") and k != "vt_pos_max_v_3v" for k in aup)
    assert aup["ii_max_ua_85c"] == 0.5 and aup["ioh_max_ma_3v"] == 4.0

    # The documents say so, and no longer quote a budget for the LVC1G34.
    ps = (REPO / "hardware" / "part-selection.md").read_text()
    note = (REPO / "docs" / "wl-juicer-counterpart-note.md").read_text()
    s154 = " ".join(ps[ps.index("### 15.4"):ps.index("\n---", ps.index("### 15.4"))].split())
    for doc in (s154, " ".join(note.split())):
        assert "No verified fallback receiver exists yet" in doc
        assert "SN74AUP1G17" in doc
        assert "121.9" not in doc and "124.9" not in doc
    assert "none verified yet" in " ".join(ps[ps.index("## 6."):ps.index("## 7.")].split())


def low(rpu_k: float, hot: bool, k_age: float = K_AGE) -> dict[str, float]:
    return witness(vrail=RAIL_3V3_MAX, rpu=rpu_k * 1e3, isink=sink(hot, k_age),
                   vsat=vsat(hot), ileak_in=-LEAK_OURS * 1e-6)


@pytest.mark.parametrize("hot", [False, True], ids=["25C", "66C"])
@pytest.mark.parametrize("rpu", [R_PU, R_PU_MIN], ids=["10k", "9k99"])
def test_witness_reads_low_when_sunk(hot, rpu):
    """The fitted 10 kOhm, U9 sinking at Toshiba's 0.3 V VCE(sat) guarantee (25 C) and
    scaled to 66 C (x1.20), its sink derated at the x0.25 ageing design case (R38(b)), the
    +3V3 rail at its +1.5 % high end, leakage sourced into our node: the LOW at the buffer
    input sits under VT- min 0.89 V less the 0.15 V guard, and the loop current stays inside
    the saturation limit the floor is derived from. Also at R34's -0.1 % end, 9.99 kOhm (the
    LOW's corner: the lower the pull-up, the more U9 must sink)."""
    r = low(rpu / 1e3, hot)
    assert r["vin"] <= LOW_REQ
    assert r["vy"] == pytest.approx(0.0)
    assert r["iloop"] <= saturated_limit(hot)
    # Our LOW is no worse than wl-juicer's own worst case at its 5.25 V rail (its s2.3).
    worst = J["witness_low_worst_66c_10k_v" if hot else "witness_low_worst_25c_10k_v"]
    assert r["vin"] <= worst + 0.005


@pytest.mark.parametrize("hot", [False, True], ids=["25C", "66C"])
def test_witness_4k7_leaves_saturation_at_the_design_ageing(hot):
    """4.7 kOhm was wl-juicer's floor under its R-L64 (retired by R-L65), never our design
    (R38(b)). At x0.25 a 4.7 kOhm
    pull-up asks U9 for more than the saturation limit at both temperatures, so no LOW
    figure is claimed for it at x0.25; its LOWs are reported at x0.5 only."""
    assert low(4.7, hot)["iloop"] > saturated_limit(hot)


def test_witness_low_numbers_for_the_record():
    """The figures the counterpart note quotes, pinned so the note cannot drift.
    10 kOhm at the x0.25 design case; 10 kOhm and 4.7 kOhm at x0.5, reported."""
    g = {(rpu, hot, k): low(rpu, hot, k)
         for rpu in (10.0, 4.7) for hot in (False, True) for k in (K_AGE, K_AGE_REPORTED)}
    assert g[(10.0, False, K_AGE)]["vin"] == pytest.approx(0.366, abs=0.003)
    assert g[(10.0, True, K_AGE)]["vin"] == pytest.approx(0.425, abs=0.003)
    assert g[(10.0, True, K_AGE)]["iloop"] == pytest.approx(0.299e-3, abs=0.003e-3)
    assert saturated_limit(True) == pytest.approx(0.354e-3, abs=0.001e-3)
    assert g[(10.0, False, K_AGE_REPORTED)]["vin"] == pytest.approx(0.363, abs=0.003)
    assert g[(10.0, True, K_AGE_REPORTED)]["vin"] == pytest.approx(0.4225, abs=0.003)
    assert g[(4.7, False, K_AGE_REPORTED)]["vin"] == pytest.approx(0.430, abs=0.003)
    assert g[(4.7, True, K_AGE_REPORTED)]["vin"] == pytest.approx(0.4885, abs=0.003)
