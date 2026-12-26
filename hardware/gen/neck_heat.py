"""How hot a short neck of copper gets while a fault lasts: heat in three dimensions, step by step (check E's shorts).

A formula for an endless track (IPC-2221), or for copper that keeps all its heat (Onderdonk), says nothing of the pad or the pour a neck
opens into. Here a window of the board round the neck is cut into cells: every copper layer with the copper it has there, the laminate
between them in thin layers. Each cell of copper is heated by the current the resistor mesh gives it, with copper's resistance at its
temperature then, and gives heat to its neighbors, to the laminate and to the next layer. Nothing leaves the window, by its sides or to
the air, and vias are left out: each of these makes the answer too hot, not too cold. `tests/test_neck_heat.py` holds it to three cases with an
answer in closed form.
"""

from __future__ import annotations

import numpy as np

CU_K, CU_C = 0.390, 3.45e-3  # W/(mm K), J/(mm3 K)
FR4_K, FR4_C = 0.3e-3, 1.9e-3  # through the glass; along it FR-4 conducts better [call: the lower for both]
CORE = (0.02, 0.04, 0.08, 0.16)  # the first cells of a thick layer, from each copper face, mm; the rest is one cell


def cells(thick: float) -> list[float]:
    """A dielectric's cells from face to face, thin at the copper."""
    if thick <= 0.4:
        return [thick * f for f in (0.1, 0.2, 0.4, 0.2, 0.1)]
    ends = [c for c in CORE]
    return [*ends, thick - 2 * sum(ends), *ends[::-1]]


def rise(source, copper, um, gaps, h, seconds, start, rho_20, alpha, steps=60, tol=1e-6, whole=False):
    """The hottest cell of copper, degC, after `seconds`.

    source: per copper layer, (sheet current in A/mm) squared, an array over the window; copper: per layer, where there is copper;
    um: each copper layer's thickness; gaps: the laminate's thickness between them, mm; h: a cell's side, mm."""
    thick, kind = [], []  # every sheet of cells from the top: its thickness, and the copper layer it is (or -1)
    for i, t in enumerate(um):
        thick.append(t * 1e-3)
        kind.append(i)
        if i < len(gaps):
            for c in cells(gaps[i]):
                thick.append(c)
                kind.append(-1)
    ny, nx = copper[0].shape
    k = np.full((len(thick), ny, nx), FR4_K)
    c = np.full_like(k, FR4_C)
    q = np.zeros_like(k)
    for z, i in enumerate(kind):
        if i >= 0:
            k[z][copper[i]] = CU_K
            c[z][copper[i]] = CU_C
            q[z] = np.where(copper[i], source[i], 0) * rho_20 / thick[z] * h * h  # W at 20 degC
    t = np.array(thick)[:, None, None]
    mean = lambda a, b: 2 * a * b / (a + b)  # noqa: E731
    gx = mean(k[:, :, :-1], k[:, :, 1:]) * t
    gy = mean(k[:, :-1], k[:, 1:]) * t
    gz = h * h / (t[:-1] / 2 / k[:-1] + t[1:] / 2 / k[1:])
    cap = c * t * h * h
    hot = q > 0

    def flow(x):
        out = np.zeros_like(x)
        d = gx * (x[:, :, 1:] - x[:, :, :-1])
        out[:, :, :-1] -= d
        out[:, :, 1:] += d
        d = gy * (x[:, 1:] - x[:, :-1])
        out[:, :-1] -= d
        out[:, 1:] += d
        d = gz * (x[1:] - x[:-1])
        out[:-1] -= d
        out[1:] += d
        return out

    diag = flow_diag(gx, gy, gz, k.shape)
    x = np.zeros_like(k)  # over `start`
    at = seconds * (np.arange(steps + 1) / steps) ** 2
    for dt in np.diff(at):
        a = cap / dt
        w = q * (1 + alpha * (start + x - 20))
        b = a * x + w
        pre = 1 / (a + diag)
        y = x.copy()
        r = b - a * y - flow(y)
        z = pre * r
        p, rz = z.copy(), (r * z).sum()
        stop = tol * np.sqrt((b * pre * b).sum()) + 1e-30
        for _ in range(2000):
            if np.sqrt(abs(rz)) < stop:
                break
            ap = a * p + flow(p)
            s = rz / (p * ap).sum()
            y += s * p
            r -= s * ap
            z = pre * r
            new = (r * z).sum()
            p = z + new / rz * p
            rz = new
        else:
            raise ArithmeticError("the heat solver did not converge")
        x = y
        if x.max() > 5000:
            break
    if whole:
        return start + x, kind
    return start + (float(x[hot].max()) if hot.any() else 0.0)


def flow_diag(gx, gy, gz, shape):
    d = np.zeros(shape)
    d[:, :, :-1] += gx
    d[:, :, 1:] += gx
    d[:, :-1] += gy
    d[:, 1:] += gy
    d[:-1] += gz
    d[1:] += gz
    return d
