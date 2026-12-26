"""The heat of a short neck, against cases with an answer in closed form (hardware/gen/neck_heat.py)."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hardware" / "gen"))

import neck_heat as nh  # noqa: E402

RHO, ALPHA = 1.724e-5, 0.0039


def test_copper_that_keeps_its_heat(monkeypatch):
    """No laminate to speak of: rho grows with the temperature, so (1 + a (T - 20)) grows as an exponential of J^2 t."""
    monkeypatch.setattr(nh, "FR4_K", 1e-12)
    n = np.ones((4, 40), bool)
    k = 5.0  # A/mm in 33.4 um: 150 A/mm2
    t = nh.rise([np.full(n.shape, k * k)], [n], [33.4], [], 0.05, 0.2, 86.0, RHO, ALPHA, steps=400)
    j = k / 0.0334
    per = (1 + ALPHA * 66) * math.exp(ALPHA * RHO * j * j * 0.2 / nh.CU_C)
    assert t - 86 == pytest.approx((per - 1) / ALPHA + 20 - 86, rel=0.01)


@pytest.mark.parametrize("seconds", [0.02, 0.2])
def test_a_wide_sheet_over_thick_laminate(seconds):
    """A sheet heated evenly on a half-space: 2 q sqrt(t / (pi k rho c)), less what the copper itself takes up (its closed form:
    q sqrt(..) and exp(b2 t) erfc(b sqrt t), b = sqrt(k rho c) / C)."""
    n = np.ones((3, 3), bool)
    k = 3.0
    q = k * k * RHO / 0.0334  # W/mm2
    e, cap = math.sqrt(nh.FR4_K * nh.FR4_C), nh.CU_C * 0.0334
    b = e / cap
    want = q / e * (2 * math.sqrt(seconds / math.pi) - (1 - math.exp(b * b * seconds) * math.erfc(b * math.sqrt(seconds))) / b)
    t = nh.rise([np.full(n.shape, k * k), np.zeros(n.shape)], [n, ~n], [33.4, 1e-3], [1.5], 0.1, seconds, 20.0, RHO, 0.0)
    assert t - 20 == pytest.approx(want, rel=0.05)


def test_a_neck_between_two_big_pads(monkeypatch):
    """Heat that can go only along the copper: a neck of length L between wide pads is warmer in its middle by J^2 rho L^2 / (8 k)."""
    monkeypatch.setattr(nh, "FR4_K", 1e-12)
    h, length = 0.05, 2.0
    ny, nx = 101, 160
    cu = np.ones((ny, nx), bool)
    a, z = nx // 2 - 20, nx // 2 + 20
    cu[:, a:z] = False
    cu[48:53, a:z] = True  # 0.25 mm wide
    k = np.zeros((ny, nx))
    k[48:53, a:z] = 8.0  # A/mm: 2 A
    x, _ = nh.rise([k * k], [cu], [33.4], [], h, 0.12, 20.0, RHO, 0.0, steps=120, whole=True)
    j = 8.0 / 0.0334
    mid, ends = x[0, 50, nx // 2], (x[0, 50, a] + x[0, 50, z - 1]) / 2
    assert mid - ends == pytest.approx(j * j * RHO * (length - h) ** 2 / 8 / nh.CU_K, rel=0.05)
