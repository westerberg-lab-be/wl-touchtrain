"""Writes hardware/gen/cm5io.py, the CM5 IO Board's geometry, from Raspberry Pi's own KiCad
files for it (ruling R65: the recorder is a CM5 on the CM5 IO Board).

    KICAD_PY=/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/3.9/bin/python3.9
    $KICAD_PY -I hardware/gen/extract_cm5io.py <RP-008099-DD-1 zip> > hardware/gen/cm5io.py
    $KICAD_PY -I hardware/gen/extract_cm5io.py <zip> --check hardware/gen/cm5io.py

It needs KiCad's own Python (it imports pcbnew), because a footprint's extent is pcbnew's to
compute: a courtyard is not always a part's extent (wl-xshook lessons s3), so each part's box
here is the union of its courtyard and pcbnew's bounding box of the footprint (pads and
graphics, text excluded). The zip is RP-008099-DD-1, "CM5 IO Board, revision 2, KiCAD files"
(<https://rpltd.co/cm5io-design-files>, the link in the CM5 IO Board datasheet's Appendix A);
the copy used is kept, git-ignored, beside the other datasheets
(.superpowers/sdd/2026-12-06-carrier-and-bridge/datasheets/). tests/test_placement.py re-runs
this with --check when KiCad's Python and the zip are both present, and skips otherwise.

Coordinates are the IO Board's own KiCad coordinates (mm, y down). The carrier's frame is the
Pi frame; floorplan.md s2 gives the offset between the two.
"""
from __future__ import annotations

import hashlib
import math
import sys
import tempfile
import zipfile
from pathlib import Path

PCB_NAME = "CM5IO.kicad_pcb"


def _r(v: float) -> float:
    return round(v + 0.0, 4)


def _arc_extremes(c, r, start, mid, end) -> list:
    """The points of an arc that can bound it beyond its two ends: its centre +- r on each
    axis, wherever that point lies on the arc (the sweep from start through mid to end). The
    outline is then the arc's true extent, not its endpoints'."""
    def ang(p):
        return math.atan2(p[1] - c[1], p[0] - c[0]) % (2 * math.pi)
    a0, am, a1 = ang(start), ang(mid), ang(end)
    sweep = (a1 - a0) % (2 * math.pi)
    if (am - a0) % (2 * math.pi) > sweep:      # it runs the other way round
        a0, sweep = a1, (a0 - a1) % (2 * math.pi)
    out = []
    for k in range(4):
        t = k * math.pi / 2
        if (t - a0) % (2 * math.pi) <= sweep + 1e-12:
            out.append((c[0] + r * math.cos(t), c[1] + r * math.sin(t)))
    return out


def extract(pcb_path: str) -> dict:
    import pcbnew  # KiCad's own module: run this under KiCad's Python

    mm = pcbnew.ToMM
    board = pcbnew.LoadBoard(pcb_path)
    xs, ys = [], []
    for d in board.GetDrawings():
        if d.GetLayer() != pcbnew.Edge_Cuts or not hasattr(d, "GetStart"):
            continue           # PCB_TARGET, the fab's alignment mark, has no outline
        shape = d.GetShape()
        assert shape in (pcbnew.SHAPE_T_SEGMENT, pcbnew.SHAPE_T_ARC), (
            f"Edge_Cuts shape {d.ShowShape()}: only segments and arcs are handled")
        pts = [d.GetStart(), d.GetEnd()]
        if shape == pcbnew.SHAPE_T_ARC:
            pts = [(mm(p.x), mm(p.y)) for p in pts]
            c, mid = d.GetCenter(), d.GetArcMid()
            pts += _arc_extremes((mm(c.x), mm(c.y)), mm(d.GetRadius()), pts[0],
                                 (mm(mid.x), mm(mid.y)), pts[1])
        else:
            pts = [(mm(p.x), mm(p.y)) for p in pts]
        for x, y in pts:
            xs.append(x)
            ys.append(y)
    parts, holes, j8 = {}, {}, {}
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        if ref == "REF**":          # the KiCad logo on the silkscreen, not a part
            continue
        flipped = fp.IsFlipped()
        boxes = []
        cy = fp.GetCourtyard(pcbnew.B_CrtYd if flipped else pcbnew.F_CrtYd)
        if cy.OutlineCount():
            b = cy.BBox()
            boxes.append((mm(b.GetLeft()), mm(b.GetTop()), mm(b.GetRight()), mm(b.GetBottom())))
        b = fp.GetBoundingBox(False)
        boxes.append((mm(b.GetLeft()), mm(b.GetTop()), mm(b.GetRight()), mm(b.GetBottom())))
        box = (min(v[0] for v in boxes), min(v[1] for v in boxes),
               max(v[2] for v in boxes), max(v[3] for v in boxes))
        parts[ref] = (fp.GetValue(), "B" if flipped else "F", tuple(_r(v) for v in box))
        if ref.startswith("H") and "MountingHole" in str(fp.GetFPID().GetLibItemName()):
            pos = fp.GetPosition()
            holes[ref] = (_r(mm(pos.x)), _r(mm(pos.y)))
        if ref == "J8":
            for pad in fp.Pads():
                p = pad.GetPosition()
                shape = pad.GetShape(pcbnew.F_Cu) if hasattr(pcbnew, "F_Cu") else pad.GetShape()
                j8[pad.GetNumber()] = (_r(mm(p.x)), _r(mm(p.y)),
                                       "rect" if shape == pcbnew.PAD_SHAPE_RECT else "other")
    return {"outline": (_r(min(xs)), _r(min(ys)), _r(max(xs)), _r(max(ys))),
            "parts": parts, "holes": holes, "j8": j8}


def render(data: dict, zip_sha: str) -> str:
    def key(r):
        head = r.rstrip("0123456789")
        tail = r[len(head):]
        return (head, int(tail) if tail else 0)
    lines = [
        '"""The CM5 IO Board\'s geometry, in its own KiCad coordinates (mm, y down). GENERATED by',
        "hardware/gen/extract_cm5io.py from Raspberry Pi's RP-008099-DD-1 (\"CM5 IO Board, revision",
        '2, KiCAD files\"), CM5IO.kicad_pcb. Do not edit: re-run the extractor.',
        "",
        "PARTS: ref -> (value, side, (x0, y0, x1, y1)), the union of the courtyard and pcbnew's",
        "bounding box of the footprint. HOLES: the eight M2.5 mounting holes. J8_PADS: the 40-pin",
        'header, pad -> (x, y, shape)."""',
        "",
        f'SOURCE_ZIP_SHA256 = "{zip_sha}"',
        f"OUTLINE = {data['outline']!r}",
        "",
        "HOLES = {",
    ]
    for ref in sorted(data["holes"], key=key):
        lines.append(f"    {ref!r}: {data['holes'][ref]!r},")
    lines += ["}", "", "J8_PADS = {"]
    for num in sorted(data["j8"], key=int):
        lines.append(f"    {num!r}: {data['j8'][num]!r},")
    lines += ["}", "", "PARTS = {"]
    for ref in sorted(data["parts"], key=key):
        lines.append(f"    {ref!r}: {data['parts'][ref]!r},")
    lines += ["}", ""]
    return "\n".join(lines)


def main(argv: list) -> int:
    src = Path(argv[0])
    sha = hashlib.sha256(src.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(src) as z:
            (name,) = [n for n in z.namelist() if n.endswith("/" + PCB_NAME) or n == PCB_NAME]
            z.extract(name, tmp)
        text = render(extract(str(Path(tmp) / name)), sha)
    if "--check" in argv:
        target = Path(argv[argv.index("--check") + 1])
        if target.read_text() != text:
            print(f"{target} differs from what {src.name} gives: re-run the extractor")
            return 1
        print(f"{target} matches {src.name}")
        return 0
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
