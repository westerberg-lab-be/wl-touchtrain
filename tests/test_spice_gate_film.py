"""Moisture at the reward LED's gate (ruling R126): hardware/spice/gate_film.cir under ngspice.

The worst fault this board can make is an unrequested reward. With the dose buffer released, R32
alone holds the gate LOW, so a film of dirt and water between the gate and the +5V beside it works
against R32 only. The tests find the film that brings the gate to the FET's lowest threshold, for the
47 kOhm of board revision 1 and for the value on the board now.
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
CIR = REPO / "hardware" / "spice" / "gate_film.cir"
P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
D, FET, AHCT, LVC = P["design"], P["ao3400a"], P["sn74ahct1g126"], P["sn74lvc1g17"]
NGSPICE = shutil.which("ngspice") or "/opt/homebrew/bin/ngspice"
VTH = FET["vgs_th_min_v"]
LEAK_A = (AHCT["ioz_max_ua"] + LVC["ii_max_ua"] + FET["igss_max_na"] / 1e3) * 1e-6
NOW, REV1 = D["fib_gate_pulldown_kohm"] * 1e3, D["fib_gate_pulldown_rev1_kohm"] * 1e3


@lru_cache(maxsize=None)
def gate(rpd: float) -> list[tuple[float, float]]:
    """(film in ohm, volts at the gate), film falling."""
    if not Path(NGSPICE).exists():
        pytest.skip("ngspice not installed")
    text = CIR.read_text()
    for name, value in dict(v5=D["vbus_max_v"], rpd=rpd, ileak=LEAK_A).items():
        text, n = re.subn(rf"^\.param {name}=\S+", f".param {name}={value!r}", text, flags=re.M)
        assert n == 1, name
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "gate_film.cir").write_text(text)
        out = subprocess.run([NGSPICE, "-b", "gate_film.cir"], cwd=d, capture_output=True, text=True)
        data = Path(d) / "gate_film.txt"
        assert data.exists(), out.stdout + out.stderr
        rows = [tuple(map(float, ln.split()[:2])) for ln in data.read_text().splitlines() if ln.strip()]
    return sorted(rows, reverse=True)


def film_that_lights(rpd: float) -> float:
    """The highest film resistance that brings the gate to VGS(th) min."""
    return next(film for film, v in gate(rpd) if v >= VTH)


def test_the_simulation_agrees_with_the_node_equation():
    for rpd in (NOW, REV1):
        by_hand = (D["vbus_max_v"] - VTH) / (VTH / rpd - LEAK_A)
        assert film_that_lights(rpd) == pytest.approx(by_hand, rel=0.03)


def test_the_gate_stands_a_film_twenty_times_as_wet_as_revision_1s():
    assert NOW == 4.7e3 and REV1 == 47e3
    assert 700e3 < film_that_lights(REV1) < 780e3          # one film of 0.74 MOhm was enough
    assert 33e3 < film_that_lights(NOW) < 37e3             # now it takes 35 kOhm
    assert film_that_lights(REV1) / film_that_lights(NOW) > 20


def test_a_film_of_100_kohm_leaves_the_led_dark():
    """The case that lit the LED of revision 1: the gate then stood far over the threshold."""
    at = lambda rpd: dict(gate(rpd))[100e3]  # noqa: E731
    assert at(NOW) < 0.45 * VTH
    assert at(REV1) > VTH
