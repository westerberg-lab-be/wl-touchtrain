"""The assembly drawing's names, each put where nothing covers it (export_fab.write_drawings runs this on its copy of the board).

    <KiCad python> hardware/gen/fab_names.py BOARD [--check]

A name that lies on a hole, on another name or on another part's body moves: into its own body, or beside it, nearer to its own
part than to any other. `--check` moves nothing and prints {name: what it lies on} as JSON.
"""
from __future__ import annotations

import json
import math
import sys

import pcbnew

NM = 1_000_000
GAP = 0.12          # mm round a name
FAR = 3.0           # mm from its body, at most
STEP = 0.2


def _poly(it, layer, grow=0.0) -> "pcbnew.SHAPE_POLY_SET":
    ps = pcbnew.SHAPE_POLY_SET()
    it.TransformShapeToPolygon(ps, layer, int(grow * NM), 5000, pcbnew.ERROR_OUTSIDE)
    return ps


def _box(bb) -> tuple:
    return bb.GetX() / NM, bb.GetY() / NM, bb.GetRight() / NM, bb.GetBottom() / NM


def _rect(r) -> "pcbnew.SHAPE_POLY_SET":
    ps = pcbnew.SHAPE_POLY_SET()
    ps.NewOutline()
    for x, y in ((r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])):
        ps.Append(int(x * NM), int(y * NM))
    return ps


def _gap(a, b) -> float:
    return math.hypot(max(b[0] - a[2], a[0] - b[2], 0), max(b[1] - a[3], a[1] - b[3], 0))


def _meet(a, b) -> bool:
    x = pcbnew.SHAPE_POLY_SET(a)
    x.BooleanIntersection(b)
    return x.OutlineCount() > 0


def names(b, side) -> dict:
    """Each part's one name on the drawing: the text ${REFERENCE} in its body, or its own Reference."""
    out = {}
    for f in b.GetFootprints():
        if f.GetLayer() != (pcbnew.F_Cu if side == pcbnew.F_Fab else pcbnew.B_Cu):
            continue
        texts = [t for t in f.GraphicalItems() if t.Type() == pcbnew.PCB_TEXT_T and t.GetLayer() == side
                 and t.GetText() == "${REFERENCE}"]
        out[f.GetReference()] = (f, texts[0] if texts else f.Reference())
    return out


def things(b, side) -> list[tuple]:
    """What a name may not lie on: (kind, part, shape, box). A part's drawing on the fabrication layer, and every hole."""
    out = []
    for f in b.GetFootprints():
        ref = f.GetReference()
        for g in f.GraphicalItems():
            if g.Type() == pcbnew.PCB_SHAPE_T and g.GetLayer() == side:
                ps = _poly(g, side)
                out.append(("body", ref, ps, _box(ps.BBox())))
        for p in f.Pads():
            if p.HasHole():
                ps = pcbnew.SHAPE_POLY_SET()
                p.TransformHoleToPolygon(ps, 0, 5000, pcbnew.ERROR_OUTSIDE)
                out.append(("hole", ref, ps, _box(ps.BBox())))
    return out


def _hits(ref, box, solid, said, own=False) -> list[str]:
    """`own`: its own body's lines count too, for a name that is being put anew."""
    r = (box[0] - GAP, box[1] - GAP, box[2] + GAP, box[3] + GAP)
    near = [t for t in solid if _gap(t[3], r) == 0]
    shape = _rect(r)
    out = [f"{kind} {name}" for kind, name, ps, _ in near if (own or (kind, name) != ("body", ref)) and _meet(shape, ps)]
    return sorted({*out, *(f"name {n}" for n, o in said.items() if n != ref and _gap(o, r) == 0)})


def check(b) -> dict:
    out = {}
    for side in (pcbnew.F_Fab, pcbnew.B_Fab):
        got, solid = names(b, side), things(b, side)
        said = {r: _box(_poly(t, side).BBox()) for r, (_, t) in got.items()}
        out |= {r: h for r in got if (h := _hits(r, said[r], solid, said))}
    return out


def settle(b) -> None:
    for side in (pcbnew.F_Fab, pcbnew.B_Fab):
        got, solid = names(b, side), things(b, side)
        said = {r: _box(_poly(t, side).BBox()) for r, (_, t) in got.items()}
        bad = [r for r in sorted(got) if _hits(r, said[r], solid, {})]          # on a hole or a body: moved for certain
        rest = {r: v for r, v in said.items() if r not in bad}
        for r in sorted(rest):                                                    # then the one of two names that meet
            if _hits(r, rest[r], [], rest):
                bad.append(r)
                del rest[r]
        bodies = {}
        for _, r, _, o in solid:
            q = bodies.get(r, o)
            bodies[r] = (min(q[0], o[0]), min(q[1], o[1]), max(q[2], o[2]), max(q[3], o[3]))
        for ref in bad:
            f, t = got[ref]
            own = bodies.get(ref, _box(f.GetBoundingBox(False)))
            cx, cy = (own[0] + own[2]) / 2, (own[1] + own[3]) / 2
            best = None
            for size in sorted({min(1.0, t.GetTextSize().y / NM), 0.8, 0.6}, reverse=True):
                t.SetTextSize(pcbnew.VECTOR2I(int(size * NM), int(size * NM)))
                t.SetTextThickness(int(0.15 * size * NM))
                t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_CENTER)
                t.SetVertJustify(pcbnew.GR_TEXT_V_ALIGN_CENTER)
                for turn in (0, 90):
                    t.SetKeepUpright(False)
                    t.SetTextAngleDegrees(turn)
                    t.SetPosition(pcbnew.VECTOR2I(0, 0))
                    z = _box(_poly(t, side).BBox())
                    nx = int(((own[2] - own[0]) / 2 + FAR) / STEP) + 1
                    ny = int(((own[3] - own[1]) / 2 + FAR) / STEP) + 1
                    for i in range(-nx, nx + 1):
                        for j in range(-ny, ny + 1):
                            x, y = cx + i * STEP, cy + j * STEP
                            at = (z[0] + x, z[1] + y, z[2] + x, z[3] + y)
                            inside = own[0] < at[0] and own[1] < at[1] and own[2] > at[2] and own[3] > at[3]
                            d = _gap(at, own)
                            if not inside and not 0 < d <= FAR:     # half over its own outline
                                continue
                            cost = (0 if inside else 1 + d) + 0.05 * math.hypot(i, j) * STEP + (0.3 if turn else 0)
                            if best and best[0] <= cost:
                                continue
                            if not inside and min((_gap(at, o) for r, o in bodies.items() if r != ref), default=9) < d:
                                continue
                            if _hits(ref, at, solid, rest, own=True):
                                continue
                            best = (cost, x, y, turn, at, size)
                if best:
                    break
            if not best:
                raise SystemExit(f"{ref}: no room for its name on the assembly drawing")
            _, x, y, turn, at, size = best
            t.SetTextAngleDegrees(turn)
            t.SetPosition(pcbnew.VECTOR2I(int(x * NM), int(y * NM)))
            rest[ref] = at


if __name__ == "__main__":
    board = pcbnew.LoadBoard(sys.argv[1])
    if "--check" in sys.argv:
        print(json.dumps(check(board)))
    else:
        settle(board)
        left = check(board)
        if left:
            raise SystemExit(f"names still covered: {left}")
        pcbnew.SaveBoard(sys.argv[1], board)
