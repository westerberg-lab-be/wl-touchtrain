"""Gate 7's read-back (the lab's board protocol): the files that go to the board house, read without KiCad's exporter.

    python3 hardware/gen/read_back.py          # exit code 1 on any fault

Takes the zip that is uploaded and the placement files, reads them with `fab_read` (this repository's own Gerber and drill
reader) and compares them with the board file and with the schematic's netlist:

- `layers`: every copper layer of the board is in the zip, once, in the board's order, with the masks, paste and outline;
- `copper`: each layer's copper, painted on a grid, is the board file's (pads, tracks, vias, saved zone fills);
- `nets`: the connections rebuilt from copper and plated holes alone are the netlist's, none open and none shorted;
- `drills`: the holes and slots are the board's, each plated one inside its pad on every layer with a ring round it;
- `outline`: closed, the board's, and no copper within `EDGE` of it;
- `placement`: each part of the position file, set down by the file's own place, angle and side, puts every pin on an open
  pad of the net the schematic gives that pin (the files name no pins, so the net is the rebuilt one); every part of the parts list is in it.

Each returns a list of faults, empty when all is well. `tests/test_read_back.py` plants a fault for each.

Forked from wl-xmultitap's tool of this name (wl.yaml, `tools:`). Changed here: one board, whose copper is in
`carrier/routed/` and whose one position file is `carrier-cpl.csv`; and the spark gaps are
in no schematic. A part underneath (J1) is set down as KiCad's position file means it (`set_down`); the original does the same since its e02ed36.
"""

from __future__ import annotations

import csv
import io
import math
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import numpy as np
from scipy import ndimage

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import board_read as br  # noqa: E402
import fab_read as fr  # noqa: E402

CARRIER = HERE.parent / "carrier"
BOARD = CARRIER / "routed" / "carrier.kicad_pcb"
FAB = CARRIER / "fab"
KICAD_CLI = shutil.which("kicad-cli") or "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
RES = 0.05  # mm; the least gap and width on these boards are 0.15
EDGE = 0.3  # mm, PCBWay's copper to edge (carrier.kicad_dru, pcbway_edge)
RING = 0.10  # mm, the least ring the grid can vouch for; the boards' own rule, 0.15, is DRC's


def netlist() -> dict:
    """The schematic's own netlist: the schematic's word, not the board file's."""
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "n.net"
        subprocess.run([KICAD_CLI, "sch", "export", "netlist", "--format", "kicadsexpr", "-o", str(out),
                        str(CARRIER / "carrier.kicad_sch")], check=True, capture_output=True)
        return br.netlist(out.read_text())


def unzip(data: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n).decode() for n in z.namelist()}


def _gerbers(files: dict[str, str]) -> dict[str, fr.Gerber]:
    return {n: fr.gerber(t) for n, t in files.items() if n.rsplit(".", 1)[-1].startswith("g") and not n.endswith((".gbrjob",))
            and "drl_map" not in n}


def _copper(gerbers: dict[str, fr.Gerber]) -> dict[int, str]:
    """Copper layer number -> file name, by what each file says it is."""
    return {int(g.function[1][1:]): n for n, g in gerbers.items() if g.function[:1] == ["Copper"]}


def layers(gerbers: dict[str, fr.Gerber], board: br.Board) -> list[str]:
    out = []
    n = len(board.copper)
    said = [g.function for g in gerbers.values() if g.function[:1] == ["Copper"]]
    want = [["Copper", f"L{i}", "Top" if i == 1 else "Bot" if i == n else "Inr"] for i in range(1, n + 1)]
    for w in want:
        if said.count(w) != 1:
            out.append(f"layer {w[1]} ({board.copper[int(w[1][1:]) - 1]}): {said.count(w)} files")
    out += [f"a copper file that is no layer of the board: {s}" for s in said if s not in want]
    for i, name in _copper(gerbers).items():
        if i <= n and f"-{board.copper[i - 1].replace('.', '_')}." not in name:
            out.append(f"{name} says it is layer L{i}, which is {board.copper[i - 1]}")
    for other in (["Soldermask", "Top"], ["Soldermask", "Bot"], ["Paste", "Top"], ["Legend", "Top"], ["Profile", "NP"]):
        if sum(g.function == other for g in gerbers.values()) != 1:
            out.append(f"not exactly one file for {other}")
    return out


def grid(board: br.Board, res: float = RES) -> fr.Grid:
    xs = [v for o in board.outline for v in (o[0], o[2])]
    ys = [v for o in board.outline for v in (o[1], o[3])]
    return fr.Grid(min(xs) - 1, min(ys) - 1, max(xs) + 1, max(ys) + 1, res)


def images(gerbers: dict[str, fr.Gerber], g: fr.Grid) -> list[np.ndarray]:
    files = _copper(gerbers)
    return [g.raster(gerbers[files[i]].shapes) for i in sorted(files)]


def copper(imgs: list[np.ndarray], board: br.Board, g: fr.Grid) -> list[str]:
    out = []
    if len(imgs) != len(board.copper):
        return [f"{len(imgs)} copper layers against the board's {len(board.copper)}"]
    for name, img in zip(board.copper, imgs):
        diff = img ^ g.raster(board.shapes[name])
        thick = ndimage.binary_erosion(diff)  # two drawings of one round edge differ by single pixels
        if thick.any():
            r, c = np.argwhere(thick)[0]
            out.append(f"{name}: {diff.sum() * g.res ** 2:.2f} mm2 differ, first at ({g.x0 + c * g.res:.2f}, {g.y0 + r * g.res:.2f})")
    return out


def connect(imgs: list[np.ndarray], holes: list[fr.Hole], g: fr.Grid) -> tuple[list[np.ndarray], np.ndarray]:
    """(labels per layer, root of each label): copper joined within a layer and through plated holes."""
    labels, base = [], 0
    for img in imgs:
        lab, n = ndimage.label(img)
        lab[lab > 0] += base
        base += n
        labels.append(lab)
    root = np.arange(base + 1)

    def find(i):
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i

    for h in holes:
        if not h.plated:
            continue
        w = g.window(fr.capsule(h.x, h.y, h.x if h.x2 is None else h.x2, h.y if h.y2 is None else h.y2, h.d + 2 * g.res))
        met = {find(i) for lab in labels for i in np.unique(lab[w[0], w[1]][w[2]]) if i}
        for m in met:
            root[find(m)] = find(min(met))
    return labels, np.array([find(i) for i in range(base + 1)])


def nets(imgs, holes, board: br.Board, want: dict, g: fr.Grid) -> tuple[list[str], list[np.ndarray]]:
    """The faults, and each layer's pixels numbered by the piece of copper they belong to."""
    labels, root = connect(imgs, holes, g)
    ties = {p.ref for p in board.parts.values() if p.tie}
    pieces: dict[int, set] = {}
    where: dict[str, set] = {}
    out, seen = [], set()
    for p in board.pads:
        if p.poly is None or not p.pin:
            continue
        key = (p.ref, p.pin)
        if key not in want:
            if p.net:
                out.append(f"{p.ref}.{p.pin} on {p.net}: not in the netlist")
            continue
        seen.add(key)
        r, c = g.cell(p.x, p.y)
        for layer in p.layers:
            i = root[labels[board.copper.index(layer)][r, c]]
            if not i:
                out.append(f"{p.ref}.{p.pin}: no copper at its pad on {layer}")
                continue
            pieces.setdefault(i, set()).add(want[key])
            where.setdefault(want[key], set()).add(i)
    out += [f"{r}.{p}: in the netlist, no pad on the board" for r, p in sorted(set(want) - seen)]
    joined = {frozenset(want[(r, p.pin)] for p in board.parts[r].pads) for r in ties}
    allowed: list[set] = []
    for j in joined:
        hit = [a for a in allowed if a & j]
        allowed = [a for a in allowed if not a & j] + [set(j).union(*hit)]
    for names in pieces.values():
        if len(names) > 1 and not any(names <= a for a in allowed):
            out.append(f"shorted: {', '.join(sorted(names))}")
    out += [f"open: {name} is in {len(s)} pieces" for name, s in sorted(where.items())
            if len(s) > 1 and not name.startswith("unconnected-")]  # a connector's two holding pads
    pinned = set(pieces)
    for name, lab in zip(board.copper, labels):
        sizes = np.bincount(lab.ravel())
        loose = [i for i in np.unique(lab) if i and root[i] not in pinned and sizes[i] * g.res ** 2 > 0.01]
        for i in loose:
            r, c = np.argwhere(lab == i)[0]
            x, y = g.x0 + c * g.res, g.y0 + r * g.res
            if not any(math.hypot(p.x - x, p.y - y) < 4 for p in board.pads if p.pin == "" or (p.ref, p.pin) not in want):
                out.append(f"{name}: {sizes[i] * g.res ** 2:.2f} mm2 of copper joined to no pin, at ({x:.1f}, {y:.1f})")
    return out, [root[lab] for lab in labels]


def drills(holes: list[fr.Hole], board: br.Board, imgs, g: fr.Grid) -> list[str]:
    want = [(v[0], v[1], v[3], v[3], True) for v in board.vias]
    for p in board.pads:
        if p.drill:
            a, b = p.drill if round(p.rot) % 180 != 90 else p.drill[::-1]
            want.append((p.x, p.y, a, b, p.plated))
    got = [(h.x, h.y, h.d, h.d, h.plated) if h.x2 is None else
           ((h.x + h.x2) / 2, (h.y + h.y2) / 2, abs(h.x2 - h.x) + h.d, abs(h.y2 - h.y) + h.d, h.plated) for h in holes]
    out, left = [], list(got)
    for w in want:
        hit = next((k for k in left if k[4] == w[4] and max(abs(a - b) for a, b in zip(k[:4], w[:4])) < 0.011), None)
        if hit:
            left.remove(hit)
        else:
            out.append(f"no hole in the files for the board's {w[2]:g} mm at ({w[0]:.3f}, {w[1]:.3f})")
    out += [f"a hole of {k[2]:g} mm at ({k[0]:.3f}, {k[1]:.3f}) that the board does not have" for k in left]
    for h in holes:
        end = (h.x if h.x2 is None else h.x2, h.y if h.y2 is None else h.y2)
        w = g.window(fr.capsule(h.x, h.y, *end, h.d + 2 * RING))
        for name, img in zip(board.copper, imgs):
            on = img[w[0], w[1]][w[2]]
            if h.plated and not on.all():
                out.append(f"plated hole at ({h.x:g}, {h.y:g}), {h.d:g} mm: not inside its pad on {name}")
            if not h.plated and on.any():
                out.append(f"bare hole at ({h.x:g}, {h.y:g}), {h.d:g} mm: copper at its edge on {name}")
    return out


def outline(gerbers, board: br.Board, imgs, g: fr.Grid) -> list[str]:
    prof = next((x for x in gerbers.values() if x.function[:1] == ["Profile"]), None)
    if prof is None:
        return ["no outline file"]
    pts = np.vstack([s.poly for s in prof.shapes])
    half = 0.075  # the outline is drawn 0.15 mm wide
    box = [pts[:, 0].min() + half, pts[:, 1].min() + half, pts[:, 0].max() - half, pts[:, 1].max() - half]
    xs = [v for o in board.outline for v in (o[0], o[2])]
    ys = [v for o in board.outline for v in (o[1], o[3])]
    out = []
    if not np.allclose(box, [min(xs), min(ys), max(xs), max(ys)], atol=0.01):
        out.append(f"the outline is {box}, the board's {[min(xs), min(ys), max(xs), max(ys)]}")
    _, n = ndimage.label(~g.raster(prof.shapes))
    if n != 2:
        out.append(f"the outline makes {n} areas, not an inside and an outside")
    r0, c0 = g.cell(box[0] + EDGE, box[1] + EDGE)
    r1, c1 = g.cell(box[2] - EDGE, box[3] - EDGE)
    for name, img in zip(board.copper, imgs):
        inside = img.copy()
        inside[r0:r1 + 1, c0:c1 + 1] = False
        if inside.any():
            out.append(f"{name}: copper within {EDGE} mm of the edge")
    return out


def set_down(part: br.Part, x: float, y: float, rot: float):
    """The part's pads by pin, where (x, y, rot) puts them. One formula for both sides: for a part underneath, KiCad's file
    gives the board's own angle (kicad-cli 10.0.5, tried at 0, 30 and 270), and the board file holds its pads turned over."""
    a = math.radians(rot)
    for p in part.pads:
        lx, ly = p.local
        yield p, x + lx * math.cos(a) - ly * math.sin(a), y + lx * math.sin(a) + ly * math.cos(a)


def placement(gerbers, board: br.Board, pieces, want: dict, g: fr.Grid, pos: list[dict], bom: list[dict]) -> list[str]:
    out = []
    name = {}  # piece of copper -> net, by where most of its pins are
    for p in board.pads:
        if p.poly is not None and (p.ref, p.pin) in want:
            i = pieces[board.copper.index(p.layers[0])][g.cell(p.x, p.y)]
            name.setdefault(i, []).append(want[p.ref, p.pin])
    name = {i: max(set(v), key=v.count) for i, v in name.items()}
    ties = {want.get((p.ref, p.pin)) for part in board.parts.values() if part.tie for p in part.pads}
    masks = {side: g.raster(x.shapes) for side, word in (("top", "Top"), ("bottom", "Bot"))
             for x in gerbers.values() if x.function == ["Soldermask", word]}
    at = {r["Ref"]: r for r in pos}
    if len(at) != len(pos):
        out.append("a part twice in the position file")
    for ref, r in at.items():
        if ref not in board.parts:
            out.append(f"{ref}: not on the board")
            continue
        open_, shut = set(), set()  # a pin may be several pads, its heat's holes under the mask
        for p, x, y in set_down(board.parts[ref], float(r["PosX"]), float(r["PosY"]), float(r["Rot"])):
            if p.poly is None or (ref, p.pin) not in want:
                continue
            net, spot = want[ref, p.pin], g.cell(x, y)
            inside = 0 <= spot[0] < g.ny and 0 <= spot[1] < g.nx
            got = name.get(pieces[0 if r["Side"] == "top" else -1][spot]) if inside else None
            if got != net and not {got, net} <= ties:
                out.append(f"{ref}.{p.pin} ({net}): set down at ({x:.2f}, {y:.2f}), on {got or 'no pad'}")
                break
            (open_ if masks[r["Side"]][spot] else shut).add(p.pin)
        out += [f"{ref}.{pin}: its pad is under the solder mask" for pin in sorted(shut - open_)]
    fitted = {d for b in bom for d in b["Designator"].split(",")}
    out += [f"{r}: bought, and not in the position file" for r in sorted(fitted - set(at))]
    return out


def rows(path: Path) -> list[dict]:
    return list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))


def check(files: dict[str, str] | None = None, pos: list[dict] | None = None, want: dict | None = None,
          bom: list[dict] | None = None) -> dict[str, list[str]]:
    """Every check, by name; `files`, `pos`, `want` and `bom` stand in for the committed ones (the controls)."""
    board = br.read(BOARD)
    files = files or unzip((FAB / "carrier-gerber.zip").read_bytes())
    gerbers = _gerbers(files)
    holes = [h for n, t in files.items() if n.endswith(".drl") for h in fr.drill(t)]
    g = grid(board)
    out = {"layers": layers(gerbers, board)}
    imgs = images(gerbers, g)
    out["copper"] = copper(imgs, board, g)
    whole = len(imgs) == len(board.copper)
    out["drills"] = drills(holes, board, imgs, g) if whole else ["not checked: a layer is missing"]
    out["outline"] = outline(gerbers, board, imgs, g)
    if not whole:
        return out | {"nets": ["not checked: a layer is missing"], "placement": ["not checked: a layer is missing"]}
    want = dict(want or netlist())
    # the spark gaps are in no schematic: the board's word for their two nets, and the copper must agree
    want |= {(p.ref, p.pin): p.net for part in board.parts.values() if part.board_only for p in part.pads if p.net}
    out["nets"], pieces = nets(imgs, holes, board, want, g)
    out["placement"] = placement(gerbers, board, pieces, want, g, pos or rows(FAB / "carrier-cpl.csv"),
                                 bom or rows(FAB / "carrier-bom-pcbway.csv"))
    return out


def main() -> int:
    bad = 0
    for what, faults in check().items():
        print(f"{what}: " + ("ok" if not faults else f"{len(faults)} faults"))
        for f in faults:
            print("   ", f)
        bad += len(faults)
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
