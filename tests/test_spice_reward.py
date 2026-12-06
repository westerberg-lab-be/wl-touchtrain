"""The two BNC loops between this carrier and wl-juicer, simulated under ngspice:
hardware/spice/dose_out.cir (our dose drive into wl-juicer's input) and
hardware/spice/witness_in.cir (wl-juicer's witness sink into our front end).

wl-juicer's side is its final Step 9f topology, read at wl-juicer-build efd5a27
(datasheet-params.toml [wl_juicer]; its spec s2.3, s4.1 and hardware/spice/bnc_loops.py).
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
    wl-juicer's IRED model), so the floor case holds the LED at wl-juicer s4.1's 1.2 V."""
    return i / math.exp((vf - i * rs) / (n * VT))


# --- the dose drive ------------------------------------------------------------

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


def test_dose_on_current():
    """OE enabled, input HIGH, the buffer at its guaranteed 3.8 V (SCLS380L s5.5, IOH -8 mA,
    VCC 4.5 V: the worst-case rail, R25), the LED at wl-juicer's 1.2 V: >= 0.68 mA."""
    floor = dose(voh=AHCT["voh_min_v_vcc4v5_ioh8ma"], led_is=led_is_for(J["input_led_vf_v"], 0.68e-3))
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
    """wl-juicer's R16 (100 kOhm to +5 V) needs 50 uA. At our floor current that is CTR
    ~7.4 %. Rank GB guarantees IC/IF(sat) >= 30 % at IF = 1 mA, VCE 0.4 V (TLP291
    2014-09-22 p.4, Coupled Electrical Characteristics, Rank GB row). Our floor lies BELOW
    that 1 mA test point, so the guarantee does not reach it: wl-juicer's s12 per-board row
    (switches at <= 0.5 mA) is the proof, and our floor is above that row."""
    i = dose(voh=AHCT["voh_min_v_vcc4v5_ioh8ma"],
             led_is=led_is_for(J["input_led_vf_v"], 0.68e-3))["iled_on"]
    need_pct = 100 * (5.0 / (J["input_collector_pullup_kohm"] * 1e3)) / i
    assert need_pct == pytest.approx(J["input_ctr_needed_pct_068ma"], abs=0.1)
    assert need_pct == pytest.approx(D["dose_ctr_needed_pct"], abs=0.1)
    assert need_pct < TLP["ctr_sat_min_pct_gb_1ma"]
    assert i < 1.0e-3                                        # below the guarantee point
    assert i > J["input_switch_max_ma"] * 1e-3               # above wl-juicer's s12 row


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


def sink(hot: bool) -> float:
    """U9's derated sink capability, amps: the GB CTR floor (>= 100 % at IF = 5 mA, p.2;
    no credit for the rise to 6.3 mA) at wl-juicer's weakest drive, times the IC-Ta
    reference factor at 66 C, times the LED-ageing factor [call]."""
    return (TLP["ctr_min_pct_gb_5ma"] / 100 * J["witness_if_worst_ma"] * 1e-3
            * k_temp(hot) * D["witness_k_age"])


def saturated_limit(hot: bool) -> float:
    """The most U9 may be asked for and still sit inside Toshiba's VCE(sat) <= 0.3 V
    guarantee: its forced ratio IC/IF = 0.3 (2.4 mA at 8 mA, p.4), at the weakest drive,
    scaled by the same temperature and ageing factors as the CTR."""
    return 0.3 * J["witness_if_worst_ma"] * 1e-3 * k_temp(hot) * D["witness_k_age"]


R_LOOP = D["witness_series_ohm"] + J["witness_series_ohm"]           # our 100 + wl-juicer's R20


def floor_ohms() -> dict[str, float]:
    """The pull-up floor, ohms, from each constraint at the hot corner (the binding one).
    A pull-up of R asks I = (rail - VCE) / (R + R_LOOP)."""
    v = RAIL_3V3_MAX - vsat(True)
    low_limit = (LOW_REQ - vsat(True)) / R_LOOP
    return {
        "sink": v / sink(True) - R_LOOP,
        "saturation": v / saturated_limit(True) - R_LOOP,
        "low_level": v / low_limit - R_LOOP,
    }


def test_witness_pullup_floor_is_derived_and_10k_clears_it():
    """R21, R35, R36: our floor from the derated sink is the largest of the three
    constraints; the adopted floor is never below wl-juicer's 4.7 kOhm (R-L64); our 10 kOhm
    clears it."""
    f = floor_ohms()
    derived = max(f.values())
    adopted = max(derived, J["witness_pullup_floor_kohm"] * 1e3)
    assert adopted >= 4.7e3
    assert D["witness_pullup_kohm"] * 1e3 >= adopted
    assert J["witness_pullup_floor_kohm"] == 4.7
    # Record: the binding constraint is staying in saturation, ~4.0 kOhm.
    assert max(f, key=f.get) == "saturation"
    assert 3.5e3 < derived < 4.7e3


def witness(**kw) -> dict[str, float]:
    return run("witness_in.cir", **kw)


def test_witness_reads_fault_when_unplugged():
    """Nothing on the BNC: the 10 kOhm pull-up holds the node above VT+ max at the low rail,
    against every leakage drawn out of it, and the buffer output is HIGH (Fault)."""
    r = witness(vrail=RAIL_3V3_MIN, rcoax=1e9, ileak_in=7e-6)
    assert r["vin"] > VT_POS_MAX
    assert r["vy"] == pytest.approx(3.3)


def test_witness_reads_high_when_the_juicer_releases_it():
    """Juicer powered, U9 off (a dose, or a fault): IC(off) 10 uA (p.4, at VCE 48 V), the
    BAT54 D3 and TVS2 leakage (2 uA each) still read HIGH."""
    leak = (TLP["ic_off_max_ua"] + P["bat54s"]["ir_max_ua_25v"]
            + P["cdsod323_t08l"]["id_max_ua_vwm"]) * 1e-6
    r = witness(vrail=RAIL_3V3_MIN, armed=0, ioff=leak, ileak_in=7e-6)
    assert r["vin"] > VT_POS_MAX
    assert r["vy"] == pytest.approx(3.3)


@pytest.mark.parametrize("hot", [False, True], ids=["25C", "66C"])
@pytest.mark.parametrize("rpu_k", [10.0, 4.7])
def test_witness_reads_low_when_sunk(hot, rpu_k):
    """U9 sinking, at Toshiba's 0.3 V VCE(sat) guarantee (25 C) and scaled to 66 C
    (x1.20), its sink derated, the +3V3 rail at its +1.5 % high end, leakage sourced into
    our node: the LOW at the buffer input sits under VT- min 0.89 V less the 0.15 V guard."""
    r = witness(vrail=RAIL_3V3_MAX, rpu=rpu_k * 1e3, isink=sink(hot), vsat=vsat(hot),
                ileak_in=-7e-6)
    assert r["vin"] <= LOW_REQ
    assert r["vy"] == pytest.approx(0.0)
    # The loop current stays inside the saturation limit the floor is derived from.
    assert r["iloop"] <= saturated_limit(hot)
    # Our LOW is no worse than wl-juicer's own worst case at its 5.25 V rail (its s2.3).
    if rpu_k == 10.0:
        worst = J["witness_low_worst_66c_10k_v" if hot else "witness_low_worst_25c_10k_v"]
        assert r["vin"] <= worst + 0.005


def test_witness_low_numbers_for_the_record():
    """The four figures the counterpart note quotes, pinned so the note cannot drift."""
    got = {(rpu, hot): witness(vrail=RAIL_3V3_MAX, rpu=rpu * 1e3, isink=sink(hot),
                               vsat=vsat(hot), ileak_in=-7e-6)["vin"]
           for rpu in (10.0, 4.7) for hot in (False, True)}
    assert got[(10.0, False)] == pytest.approx(0.363, abs=0.003)
    assert got[(10.0, True)] == pytest.approx(0.4225, abs=0.003)
    assert got[(4.7, False)] == pytest.approx(0.430, abs=0.003)
    assert got[(4.7, True)] == pytest.approx(0.4885, abs=0.003)
