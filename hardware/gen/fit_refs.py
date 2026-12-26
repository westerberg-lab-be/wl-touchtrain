"""The parts' names on the top silkscreen (board revision 2), put where they fit.

    <KiCad python> hardware/gen/fit_refs.py          # writes hardware/carrier/ref_silk.json

Run it after `route_carrier.py build`: it reads the routed board, and looks for a place beside each part for its name (0.8 mm,
PCBWay's smallest legend), upright or turned a quarter, clear by 0.2 mm of everything judge_carrier.py's label check knows on
the top side (courtyards, bodies, pads, mask, holes, drills, other print, the edge), and nearer to its own part than to any
other. A test pad's name has its net with it, where that fits ("TP1 DOSE_5V"). A part without such a place goes without, and the assembly drawing (fab/carrier-assembly.pdf) names it. Then
gen_carrier_pcb.py prints them, and `route_carrier.py build` makes the board again: no router reads them, so no route goes stale.
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).resolve().parent))
import judge_carrier as judge  # noqa: E402

OUT = judge.ROOT / "hardware" / "carrier" / "ref_silk.json"
NM = judge.NM
SIZE = 0.8
FAR = 1.6           # mm from its part, at most
CLOSER = 0.3        # mm nearer to its own part than to any other, at least
STEP = 0.2
WORDS = 0.6         # more room to a connector's label, or "C34" beside "BOOTSEL" reads as one word
SKIP = {"U18"}      # its only room is beside U23, a chip without a name; its port says STATUS


def _tup(bb) -> tuple:
    return bb.GetX() / NM, bb.GetY() / NM, bb.GetRight() / NM, bb.GetBottom() / NM


def _gap(a, b) -> float:
    return math.hypot(max(b[0] - a[2], a[0] - b[2], 0), max(b[1] - a[3], a[1] - b[3], 0))


def fit(b) -> dict[str, list[float]]:
    things, _ = judge._top_side(b)
    names = {f.GetReference() for f in b.GetFootprints()}
    for d in b.GetDrawings():
        if d.Type() == pcbnew.PCB_TEXT_T and d.GetLayer() == pcbnew.F_SilkS and d.GetText().split()[0] not in names:
            things.append(("label", d.GetText(), judge._box(judge._poly(d, pcbnew.F_SilkS).BBox(), int(WORDS * NM))))
    solid = [(_tup(ps.BBox()), ps) for _, _, ps in things]
    cys = {name: _tup(ps.BBox()) for kind, name, ps in things if kind == "courtyard"}
    edge = _tup(b.GetBoardEdgesBoundingBox())
    gap = judge.LABEL_GAP + 0.001
    out: dict[str, list[float]] = {}

    def key(r):
        m = re.fullmatch(r"([A-Z]+)(\d+)", r)
        return m.group(1), int(m.group(2))
    # the parts one looks for by name first
    order = sorted((r for r in cys if re.fullmatch(r"(?!H\d|FID)[A-Z]+\d+", r) and r not in SKIP),
                   key=lambda r: ("UQDFJXSTPRC".find(r[0]), key(r)))
    nets = {f.GetReference(): f.Pads()[0].GetNetname() for f in b.GetFootprints() if re.fullmatch(r"TP\d+", f.GetReference())}
    for ref, net in [(r, n) for r in order for n in ([nets[r], None] if r in nets else [None])]:
        if ref in out:
            continue
        t = pcbnew.PCB_TEXT(b)
        t.SetText(f"{ref} {net}" if net else ref)
        t.SetLayer(pcbnew.F_SilkS)
        t.SetTextSize(pcbnew.VECTOR2I(int(SIZE * NM), int(SIZE * NM)))
        t.SetTextThickness(int(0.15 * NM))
        own, spots = cys[ref], []
        cx, cy = (own[0] + own[2]) / 2, (own[1] + own[3]) / 2
        reach = (own[0] - 14, own[1] - 14, own[2] + 14, own[3] + 14)    # "TP2 +5V_FIB" is 9 mm long
        others = [c for r, c in cys.items() if r != ref and _gap(c, reach) == 0]
        close = [(o, ps) for o, ps in solid if _gap(o, reach) == 0]
        for turn in (0, 90):
            t.SetPosition(pcbnew.VECTOR2I(0, 0))
            t.SetTextAngleDegrees(turn)
            bb = _tup(judge._poly(t, pcbnew.F_SilkS).BBox())
            nx = int(((own[2] - own[0]) / 2 + FAR + (bb[2] - bb[0]) / 2) / STEP) + 1
            ny = int(((own[3] - own[1]) / 2 + FAR + (bb[3] - bb[1]) / 2) / STEP) + 1
            for i in range(-nx, nx + 1):
                for j in range(-ny, ny + 1):
                    x, y = round(cx + i * STEP, 3), round(cy + j * STEP, 3)
                    at = (bb[0] + x, bb[1] + y, bb[2] + x, bb[3] + y)
                    near = _gap(at, own)
                    if gap <= near <= FAR:      # near its part, in line with its middle, upright
                        spots.append((near + 0.15 * min(abs(i), abs(j)) * STEP + (0.4 if turn else 0), x, y, turn, at))
        for _, x, y, turn, at in sorted(spots):
            grown = (at[0] - gap, at[1] - gap, at[2] + gap, at[3] + gap)
            if min((_gap(at, o) for o in others), default=9) < _gap(at, own) + CLOSER:
                continue
            if grown[0] < edge[0] or grown[1] < edge[1] or grown[2] > edge[2] or grown[3] > edge[3]:
                continue
            hit = [ps for o, ps in close if _gap(o, grown) == 0]
            if hit:
                room = _rect(grown)
                if any(_meet(room, ps) for ps in hit):
                    continue
            out[ref] = [x, y, turn, net] if net else [x, y, turn]
            solid.append((at, _rect(at)))
            break
    return out


def _rect(r) -> "pcbnew.SHAPE_POLY_SET":
    ps = pcbnew.SHAPE_POLY_SET()
    ps.NewOutline()
    for x, y in ((r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])):
        ps.Append(int(x * NM), int(y * NM))
    return ps


def _meet(a, b) -> bool:
    x = pcbnew.SHAPE_POLY_SET(a)
    x.BooleanIntersection(b)
    return x.OutlineCount() > 0


if __name__ == "__main__":
    board = pcbnew.LoadBoard(sys.argv[1] if len(sys.argv) > 1 else str(judge.BOARD))
    got = fit(board)
    parts = sum(1 for f in board.GetFootprints() if re.fullmatch(r"(?!H\d|FID|SG)[A-Z]+\d+", f.GetReference()))
    rows = ",\n".join(f"  {json.dumps(r)}: {json.dumps(v)}" for r, v in sorted(got.items()))
    (Path(sys.argv[2]) if len(sys.argv) > 2 else OUT).write_text("{\n" + rows + "\n}\n")
    print(f"{len(got)} of {parts} parts have their name on the board")
