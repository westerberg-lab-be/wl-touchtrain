"""Plugging J14 into a live USB port (ruling R133): hardware/spice/usb_hotplug.cir under ngspice.

A cable's inductance and the board's ceramic capacitors ring. U19's VBUS pin takes 5.8 V at most, and
the clamp at J14 acts at 13.4 V, far too late. R75 and C36 keep the ringing from the chip.
"""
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
sys.path.insert(0, str(REPO / "tests"))
sys.path.insert(0, str(REPO / "hardware" / "gen"))
from carrier_netlist import netlist  # noqa: E402
from check_carrier_netlist import ohms  # noqa: E402

CIR = REPO / "hardware" / "spice" / "usb_hotplug.cir"
P = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
D, U19 = P["design"], P["cp2105"]
NGSPICE = shutil.which("ngspice") or "/opt/homebrew/bin/ngspice"
LIMIT = U19["vbus_abs_max_v"]
L, R_WORST = D["usb_cable_uh"] * 1e-6, D["usb_loop_min_ohm"]


@lru_cache(maxsize=None)
def peaks(rloop: float, lcable: float, cbulk: float, rs: float, cchip: float) -> tuple[float, float]:
    """(peak at the bulk capacitor, peak at U19's pins), in volts."""
    if not Path(NGSPICE).exists():
        pytest.skip("ngspice not installed")
    text = CIR.read_text()
    for name, value in dict(v5=D["vbus_max_v"], lcable=lcable, rloop=rloop, cbulk=cbulk, rs=rs, cchip=cchip).items():
        text, n = re.subn(rf"^\.param {name}=\S+", f".param {name}={value!r}", text, flags=re.M)
        assert n == 1, name
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "usb_hotplug.cir").write_text(text)
        out = subprocess.run([NGSPICE, "-b", "usb_hotplug.cir"], cwd=d, capture_output=True, text=True)
        data = Path(d) / "usb_hotplug.txt"
        assert data.exists(), out.stdout + out.stderr
        rows = [[float(x) for x in ln.split()[:3]] for ln in data.read_text().splitlines() if ln.strip()]
    return max(r[1] for r in rows), max(r[2] for r in rows)


def board() -> tuple[float, float, float]:
    """(bulk farads, R75, C36) from the netlist: the resistor between +5V_USB and U19's own node."""
    from test_stop_budget import farads
    nl = netlist()
    node = nl.net_of("U19", str(U19["pins_qfn24"]["VBUS"]))
    assert node == nl.net_of("U19", str(U19["pins_qfn24"]["REGIN"]))
    c = lambda net: sum(farads(nl.comps[r][0]) for r, _ in nl.nets[net] if nl.comps[r][1] == "Device:C")  # noqa: E731
    rs = [ohms(nl.comps[r][0]) for r, _ in nl.nets[node] if nl.comps[r][1] == "Device:R"]
    if node == "+5V_USB":
        return c(node), 1e-3, 1e-12           # no resistor: the pins ride on the bulk
    assert len(rs) == 1
    return c("+5V_USB"), rs[0], c(node)


def test_the_simulation_repeats_the_reviewers_peaks_without_the_resistor():
    """A series RLC of 0.8 uH and 5 uF by itself: 5.27, 5.87 and 6.7 V."""
    for r, v in ((0.7, 5.27), (0.45, 5.87), (0.3, 6.72)):
        assert peaks(r, 0.8e-6, 5e-6, 1e-3, 1e-12)[0] == pytest.approx(v, abs=0.03)


def test_plugging_in_keeps_the_chips_pins_under_their_limit():
    cb, rs, cc = board()
    bulk, chip = peaks(R_WORST, L, cb, rs, cc)
    assert bulk > LIMIT                       # the case is a hard one: the light's capacitor does ring
    assert chip <= LIMIT - 0.4


@pytest.mark.parametrize("rloop", [0.15, R_WORST])
@pytest.mark.parametrize("cable", [0.5, 2.0])
@pytest.mark.parametrize("cb_frac,cc_frac", [(0.6, 0.6), (1.1, 0.6), (0.6, 1.1), (1.1, 1.1)])
def test_and_with_other_cables_and_capacitors_that_lost_their_value(rloop, cable, cb_frac, cc_frac):
    """Ceramics lose up to 40 % at 5 V and with age; the cable may have twice the inductance."""
    cb, rs, cc = board()
    assert peaks(rloop, cable * L, cb * cb_frac, rs, cc * cc_frac)[1] < LIMIT


def test_a_smaller_resistor_would_not_do():
    """Why 15 Ohm: with 4.7 a long cable and a tired C36 pass 5.8 V; with 10 only a loop of 0.15 Ohm does."""
    cb, _, cc = board()
    assert peaks(R_WORST, 2 * L, 1.1 * cb, 4.7, cc * 0.6)[1] > LIMIT
    assert peaks(0.15, 2 * L, 1.1 * cb, 10.0, cc * 0.6)[1] > LIMIT


def test_the_regulator_still_has_its_input():
    """R75 carries U19 and what its regulator feeds, not the light."""
    _, rs, _ = board()
    i = (U19["idd_max_ma"] + U19["ipu_max_ma"] + U19["vdd_reg_max_v"] * (
        1e3 / D["fib_status_pullup_ohm"] + 1 / D["stop_gate_pulldown_kohm"] + 1 / U19["rst_pullup_kohm"]
        + 1 / D["stop_txd_pullup_kohm"] + 1 / D["stop_awake_pulldown_kohm"])) / 1e3
    assert 0.020 < i < 0.026
    v = D["stop_vbus_min_v"] - D["stop_switch_drop_v"] - i * rs * 1.01
    assert v >= U19["vdd_reg_max_v"] + 0.3 > U19["regin_min_v"]
    assert i ** 2 * rs < 0.01                 # of the 0603's 100 mW
