"""Direct current in a board's real copper: a resistor mesh solved on the shapes of the fabrication files (check E).

A net's copper, from the Gerbers `fab_read` reads, is cut into square cells of `h` mm on each layer. Neighboring cells are
joined by the sheet conductance of the copper on the side they share, sampled `K` times finer, so a track at any angle keeps
its width; a cut narrower than a cell could be missed, and `h` must stay under the least gap (0.15 mm on these boards). Each plated hole is one barrel: the cells round it on every layer are tied to it, and the
barrel's wall joins the layers. Currents enter and leave at pads. The solver is conjugate gradients under a small multigrid;
numpy and scipy only. `tests/test_power_mesh.py` holds it to bars, rings and barrels worked out by hand.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy import sparse
from scipy.sparse import linalg

import fab_read as fr

K = 4  # samples along a cell's side


@dataclass
class Stack:
    um: list[float]  # copper's least thickness, layer by layer
    z: list[float]  # each layer's height, mm
    barrel_um: float
    rho: float  # ohm mm, hot


class Mesh:
    """`shapes`: per layer, one net's shapes; `holes`: its plated holes."""

    def __init__(self, shapes: list[list[fr.Shape]], holes: list[fr.Hole], stack: Stack, h: float):
        pts = np.vstack([s.poly for layer in shapes for s in layer if s.dark])
        self.h, self.stack, self.holes = h, stack, holes
        res = h / K
        nx, ny = (int(math.ceil((pts[:, i].max() - pts[:, i].min()) / h)) + 2 for i in (0, 1))
        x0, y0 = pts[:, 0].min() - h, pts[:, 1].min() - h
        fine = fr.Grid(x0, y0, x0 + nx * h, y0 + ny * h, res)
        fine.nx, fine.ny = nx * K, ny * K
        self.grid = fr.Grid(x0, y0, x0 + nx * h, y0 + ny * h, h)
        self.grid.nx, self.grid.ny = nx, ny
        self.nl = len(shapes)
        self.shape = (self.nl, ny, nx)
        self.ids = np.full(self.shape, -1, np.int64)
        gx = np.zeros((self.nl, ny, nx - 1), np.float32)
        gy = np.zeros((self.nl, ny - 1, nx), np.float32)
        for i, layer in enumerate(shapes):
            f = fine.raster(layer)
            # the open part of the side two cells share, from the samples on both sides of it
            east, west = f[:, K - 1:-1:K], f[:, K::K]
            gx[i] = (east & west).reshape(ny, K, nx - 1).mean(axis=1)
            north, south = f[K - 1:-1:K, :], f[K::K, :]
            gy[i] = (north & south).reshape(ny - 1, nx, K).mean(axis=2)
        self.gx, self.gy = gx, gy
        used = np.zeros(self.shape, bool)
        used[:, :, :-1] |= gx > 0
        used[:, :, 1:] |= gx > 0
        used[:, :-1, :] |= gy > 0
        used[:, 1:, :] |= gy > 0
        self.used = used
        n = int(used.sum())
        self.ids[used] = np.arange(n)
        # each hole on each layer: its cells become one node
        alias = np.arange(n)
        self.via_node = np.full((len(holes), self.nl), -1, np.int64)
        for v, hole in enumerate(holes):
            end = (hole.x if hole.x2 is None else hole.x2, hole.y if hole.y2 is None else hole.y2)
            w = self.grid.window(fr.capsule(hole.x, hole.y, *end, max(hole.d, 1.5 * h)))
            for i in range(self.nl):
                k = self.ids[i][w[0], w[1]][w[2]]
                k = k[k >= 0]
                if len(k):
                    alias[k] = k.min()
                    self.via_node[v, i] = k.min()
        for _ in range(3):
            alias = alias[alias]
        keep, node = np.unique(alias, return_inverse=True)
        self.node = np.full(self.shape, -1, np.int64)
        self.node[used] = node
        self.via_node[self.via_node >= 0] = node[self.via_node[self.via_node >= 0]]
        self.n = len(keep)
        g = np.array([t * 1e-3 / stack.rho for t in stack.um], np.float64)[:, None, None]
        a, b, c = [], [], []
        for cond, lo, hi in ((gx, self.node[:, :, :-1], self.node[:, :, 1:]), (gy, self.node[:, :-1, :], self.node[:, 1:, :])):
            m = cond > 0
            a.append(lo[m])
            b.append(hi[m])
            c.append((cond * g)[m])
        self.barrels = []  # (hole, upper layer, lower layer, conductance)
        for v, hole in enumerate(holes):
            on = [i for i in range(self.nl) if self.via_node[v, i] >= 0]
            wall = stack.barrel_um * 1e-3
            round_ = math.pi * (hole.d + wall)
            if hole.x2 is not None:
                round_ += 2 * math.hypot(hole.x2 - hole.x, hole.y2 - hole.y)
            for i, j in zip(on, on[1:]):
                self.barrels.append((v, i, j, round_ * wall / (stack.rho * abs(stack.z[j] - stack.z[i]))))
        if self.barrels:
            v, i, j, q = (np.array(x) for x in zip(*self.barrels))
            a.append(self.via_node[v, i])
            b.append(self.via_node[v, j])
            c.append(q)
        a, b, c = np.concatenate(a), np.concatenate(b), np.concatenate(c)
        m = a != b
        a, b, c = a[m], b[m], c[m]
        off = sparse.coo_matrix((np.concatenate([-c, -c]), (np.concatenate([a, b]), np.concatenate([b, a]))), (self.n, self.n)).tocsr()
        self.lap = (off - sparse.diags(np.asarray(off.sum(axis=1)).ravel())).tocsr()
        self.group = sparse.csgraph.connected_components(off, directed=False)[1]
        self._levels = None

    def pad(self, poly: np.ndarray, layers: list[int], hole: tuple[float, float] | None = None) -> np.ndarray:
        """The nodes under a pad; a pin in a plated hole is its barrel's nodes."""
        if hole is not None:
            d = [math.hypot((h.x + (h.x2 or h.x)) / 2 - hole[0], (h.y + (h.y2 or h.y)) / 2 - hole[1]) for h in self.holes]
            v = int(np.argmin(d))
            if d[v] > 0.02:
                raise ValueError(f"no plated hole at {hole}")
            return self.via_node[v][self.via_node[v] >= 0]
        w = self.grid.window(poly)
        k = np.concatenate([self.node[i][w[0], w[1]][w[2]] for i in layers])
        k = k[k >= 0]
        if not len(k):
            raise ValueError(f"no copper under the pad at {poly.mean(axis=0)}")
        return k

    def _hierarchy(self):
        l, y, x = np.nonzero(self.used)
        place = np.zeros((self.n, 3), np.int64)
        place[self.node[self.used]] = np.column_stack([l, y, x])
        a = self.lap + sparse.diags(np.full(self.n, 1e-9 * self.lap.diagonal().mean()))
        a = a.tocsr()
        levels = []
        while a.shape[0] > 4000:
            place[:, 1:] //= 2
            _, first, agg = np.unique(place[:, 0] << 42 | place[:, 1] << 21 | place[:, 2], return_index=True, return_inverse=True)
            if len(first) > 0.9 * a.shape[0]:
                break
            p = sparse.csr_matrix((np.ones(len(agg)), (np.arange(len(agg)), agg)), (len(agg), len(first)))
            levels.append((a, 0.7 / a.diagonal(), p))
            a = (p.T @ a @ p).tocsr()
            place = place[first]
        self._levels = levels, linalg.splu(a.tocsc())

    def _cycle(self, r, i=0):
        levels, last = self._levels
        if i == len(levels):
            return last.solve(r)
        a, d, p = levels[i]
        x = d * r
        x += d * (r - a @ x)
        for _ in range(2 if i else 1):  # twice on the coarse levels: a third of the time on the hub's ground
            x += 1.4 * (p @ self._cycle(p.T @ (r - a @ x), i + 1))  # plain aggregates undershoot
        x += d * (r - a @ x)
        x += d * (r - a @ x)
        return x

    def solve(self, inject: np.ndarray, tol: float = 1e-7) -> np.ndarray:
        """Node voltages for the currents `inject` (A into each node); they must sum to nothing on each piece of copper."""
        per = np.bincount(self.group, inject)
        if np.abs(per).max() > 1e-6 * max(1e-9, np.abs(inject).sum()):
            raise ValueError("a current has no way back: the copper between its pads is open")
        return self.relax(inject, tol)

    def relax(self, inject: np.ndarray, tol: float = 1e-7) -> np.ndarray:
        if self._levels is None:
            self._hierarchy()
        x = np.zeros(self.n)
        if not inject.any():
            return x
        r = inject.astype(float).copy()
        z = self._cycle(r)
        p, rz, stop = z.copy(), r @ z, tol * np.linalg.norm(inject)
        for self.iterations in range(1, 2000):
            q = self.lap @ p
            alpha = rz / (p @ q)
            x += alpha * p
            r -= alpha * q
            if np.linalg.norm(r) < stop:
                break
            z = self._cycle(r)
            new = r @ z
            p = z + new / rz * p
            rz = new
        else:
            raise ArithmeticError("the solver did not converge")
        return x

    def sheet(self, v: np.ndarray) -> np.ndarray:
        """Each cell's current per mm of copper width, A/mm."""
        out = np.zeros(self.shape, np.float32)
        for i in range(self.nl):
            g = self.stack.um[i] * 1e-3 / self.stack.rho
            u = np.where(self.used[i], v[np.maximum(self.node[i], 0)], 0.0)
            jx = np.where(self.gx[i] > 0, np.abs(np.diff(u, axis=1)), 0) * g / self.h
            jy = np.where(self.gy[i] > 0, np.abs(np.diff(u, axis=0)), 0) * g / self.h
            kx, ky = np.zeros(self.shape[1:]), np.zeros(self.shape[1:])
            kx[:, :-1] = jx
            kx[:, 1:] = np.maximum(kx[:, 1:], jx)
            ky[:-1] = jy
            ky[1:] = np.maximum(ky[1:], jy)
            out[i] = np.hypot(kx, ky)
        return out

    def barrel_currents(self, v: np.ndarray) -> np.ndarray:
        """Per hole, the greatest current any part of its barrel carries, A."""
        out = np.zeros(len(self.holes))
        for h, i, j, g in self.barrels:
            out[h] = max(out[h], abs(v[self.via_node[h, i]] - v[self.via_node[h, j]]) * g)
        return out
