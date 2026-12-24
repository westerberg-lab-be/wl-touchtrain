"""ESD on the mass-module BNC (ruling R42): hardware/spice/ch1_esd.cir under ngspice.

An IEC 61000-4-2 contact discharge (150 pF, 330 Ohm, +-8 kV) into the BNC centre, through the
scales sheet's ch1 front end. Every value is read from datasheet-params.toml and passed as a
.param. The claim tested is the one gen_carrier_scales.py and part-selection s16 make: with the
CDSOD323-T08LC, both ADC pins stay inside SBAS853A s6.1 (AGND - 1.6 V .. AVDD + 0.3 V) and
their AVDD diodes carry no current near 10 mA; without it, they do not.
"""
import re
import shutil
import subprocess
import tempfile
import tomllib
from functools import lru_cache
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CIR = REPO / "hardware" / "spice" / "ch1_esd.cir"
P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
D, A, TVS = P["design"], P["ads131m02"], P["cdsod323_t08lc"]
NGSPICE = shutil.which("ngspice") or "/opt/homebrew/bin/ngspice"

pytestmark = pytest.mark.skipif(not Path(NGSPICE).exists(), reason="ngspice not installed")

AVDD_MIN = 3.3 * (1 - P["ap2112k_3v3"]["vout_tol_pct"] / 100)
PIN_MIN, PIN_MAX = -1.6, AVDD_MIN + 0.3            # SBAS853A s6.1, Analog input voltage
I_PIN_MAX = A["input_current_abs_max_ma"] * 1e-3

SHEET = dict(
    vcl=TVS["vc_max_v_1a"],
    rd=(TVS["vc_typ_v_15a"] - TVS["vc_max_v_1a"]) / 14.0,
    avdd=AVDD_MIN,
    rser=D["ch1_series_ohm"], rtop=D["ch1_divider_top_kohm"] * 1e3,
    rbot=D["ch1_divider_bottom_kohm"] * 1e3, raaf=A["aaf_r_ohm"], caaf=A["aaf_c_nf"] * 1e-9,
    zin=A["zin_kohm_eq4"] * 1e3,
)


@lru_cache(maxsize=None)
def run(vesd: float, tvs: int) -> dict:
    text = CIR.read_text()
    for name, value in {**SHEET, "vesd": vesd, "tvs": tvs}.items():
        pat = re.compile(rf"^\.param {name}=\S+", re.M)
        assert pat.search(text), f"ch1_esd.cir has no .param {name}"
        text = pat.sub(f".param {name}={value!r}", text)
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "ch1_esd.cir").write_text(text)
        out = subprocess.run([NGSPICE, "-b", "ch1_esd.cir"], cwd=d, capture_output=True,
                             text=True)
        data = Path(d) / "ch1_esd.txt"
        assert data.exists(), out.stdout + out.stderr
        rows = [list(map(float, ln.split())) for ln in data.read_text().splitlines() if ln.strip()]
    names = ("bnc", "ainp", "ainn", "ip", "in", "vrtop")
    return {n: [r[i + 1] for r in rows] for i, n in enumerate(names)}


KV = TVS["esd_contact_min_kv"] * 1e3


def test_the_tvs_is_off_across_the_mass_modules_output():
    """VWM 8 V clears wl-xreward's +-5 V (its plan, Task M7 step 1) in both directions."""
    assert TVS["bidirectional"]
    assert TVS["vwm_v"] > 5.0


@pytest.mark.parametrize("vesd", [KV, -KV], ids=["+8kV", "-8kV"])
def test_contact_discharge_with_the_tvs_keeps_both_pins_inside_s6_1(vesd):
    w = run(vesd, 1)
    for pin in ("ainp", "ainn"):
        assert PIN_MIN < min(w[pin]) and max(w[pin]) < PIN_MAX, pin
        assert max(abs(v) for v in w[pin]) < 0.5, pin          # far inside, not just inside
    for i in ("ip", "in"):
        assert max(w[i]) < I_PIN_MAX / 100, i
    # The BNC is clamped to tens of volts, so the 0603 82.5k never sees the gun's kilovolts.
    assert max(abs(v) for v in w["bnc"]) < 30.0
    assert max(abs(v) for v in w["vrtop"]) < 30.0


@pytest.mark.parametrize("vesd", [KV, -KV], ids=["+8kV", "-8kV"])
def test_negative_control_without_the_tvs_the_pins_leave_s6_1(vesd):
    """The divider alone: the pin is driven past s6.1 (forward into the AVDD diode beyond
    10 mA on +, past AGND - 1.6 V on -), and the 82.5k sees kilovolts."""
    w = run(vesd, 0)
    if vesd > 0:
        assert max(w["ainp"]) > PIN_MAX
        assert max(w["ip"]) > I_PIN_MAX
    else:
        assert min(w["ainp"]) < PIN_MIN
    assert max(abs(v) for v in w["vrtop"]) > 1000.0
