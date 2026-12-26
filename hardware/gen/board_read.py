"""Reads a .kicad_pcb and its netlist as text, for the read-back checks (check E, gate 7): the pads, tracks, vias and filled
zones as the file holds them, each as polygons in the Gerbers' frame (y up), without KiCad. A shape it does not know stops it.

Forked from wl-xmultitap's tool of this name (wl.yaml, `tools:`). Added here: custom pads (the spark gaps') and `board_only`.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

import fab_read as fr


def sexpr(text: str):
    stack: list[list] = [[]]
    for m in re.finditer(r'"((?:[^"\\]|\\.)*)"|([()])|([^\s()"]+)', text):
        if m.group(2) == "(":
            stack.append([])
        elif m.group(2) == ")":
            x = stack.pop()
            stack[-1].append(x)
        else:
            stack[-1].append(re.sub(r"\\(.)", r"\1", m.group(1)) if m.group(1) is not None else m.group(3))
    if len(stack) != 1 or len(stack[0]) != 1:
        raise ValueError("unbalanced file")
    return stack[0][0]


def kids(node, tag):
    return [k for k in node if isinstance(k, list) and k and k[0] == tag]


def kid(node, tag):
    return next(iter(kids(node, tag)), None)


@dataclass
class Pad:
    ref: str
    pin: str
    net: str | None
    x: float
    y: float
    poly: np.ndarray | None  # None: a hole without copper
    layers: tuple[str, ...]  # copper layers
    drill: tuple[float, float] | None
    plated: bool
    rot: float
    local: tuple[float, float]  # in the footprint's own frame, y up


@dataclass
class Part:
    ref: str
    value: str
    lib: str
    x: float
    y: float
    rot: float
    side: str
    pads: list[Pad]
    tie: bool
    board_only: bool = False  # in no schematic


@dataclass
class Board:
    copper: list[str]
    parts: dict[str, Part]
    shapes: dict[str, list[fr.Shape]]  # layer -> copper, with nets
    vias: list[tuple]  # x, y, size, drill, net
    outline: list[tuple]  # Edge.Cuts lines: x1, y1, x2, y2

    @property
    def pads(self) -> list[Pad]:
        return [p for part in self.parts.values() for p in part.pads]


def _shape(kind: str, w: float, h: float, rr: float) -> np.ndarray:
    if kind == "circle":
        return fr.circle(0, 0, w / 2)
    if kind == "rect" or (kind == "roundrect" and rr == 0):
        return fr.rect(w, h)
    if kind == "oval":
        s = abs(w - h) / 2
        return fr.capsule(-s, 0, s, 0, h) if w >= h else fr.capsule(0, -s, 0, s, w)
    if kind == "roundrect":
        r = rr * min(w, h)
        t = np.linspace(0, math.pi / 2, 9)
        return np.vstack([np.column_stack([cx + r * np.cos(t + q * math.pi / 2), cy + r * np.sin(t + q * math.pi / 2)])
                          for q, (cx, cy) in enumerate([(w / 2 - r, h / 2 - r), (r - w / 2, h / 2 - r),
                                                        (r - w / 2, r - h / 2), (w / 2 - r, r - h / 2)])])
    raise ValueError(f"pad shape {kind}")


def _rot(p: np.ndarray, deg: float) -> np.ndarray:
    a = math.radians(deg)
    return np.column_stack([p[:, 0] * math.cos(a) - p[:, 1] * math.sin(a), p[:, 0] * math.sin(a) + p[:, 1] * math.cos(a)])


def _drawn(prims, ref: str) -> list[np.ndarray]:
    """A custom pad's filled polygons and rectangles, in the pad's own frame, y up."""
    out = []
    for g in prims[1:]:
        if float(kid(g, "width")[1]) or kid(g, "fill")[1] != "yes" or g[0] not in ("gr_poly", "gr_rect"):
            raise ValueError(f"{ref}: a custom pad with {g[0]}")
        if g[0] == "gr_poly":
            out.append(np.array([[float(q[1]), -float(q[2])] for q in kids(kid(g, "pts"), "xy")]))
        else:
            (x1, y1), (x2, y2) = ([float(v) for v in kid(g, t)[1:3]] for t in ("start", "end"))
            out.append(np.array([[x1, -y1], [x2, -y1], [x2, -y2], [x1, -y2]]))
    return out


def read(path: Path) -> Board:
    tree = sexpr(path.read_text())
    names = [x[1] for x in kid(tree, "layers")[1:]]
    inner = sorted((n for n in names if re.fullmatch(r"In\d+\.Cu", n)), key=lambda n: int(n[2:-3]))
    copper = ["F.Cu", *inner, "B.Cu"]
    out = Board(copper, {}, {c: [] for c in copper}, [], [])

    def on(node):
        want = kid(node, "layers")[1:] if kid(node, "layers") else kid(node, "layer")[1:]
        return tuple(c for c in copper if c in want or "*.Cu" in want or (c in ("F.Cu", "B.Cu") and "F&B.Cu" in want))

    def net(node):
        n = kid(node, "net")
        return n[-1] if n and n[-1] else None

    for fp in kids(tree, "footprint"):
        at = [float(v) for v in kid(fp, "at")[1:]]
        x0, y0, rot = at[0], at[1], at[2] if len(at) > 2 else 0.0
        props = {p[1]: p[2] for p in kids(fp, "property")}
        ref = props["Reference"]
        while ref in out.parts:  # board-only pieces may share a name
            ref += "'"
        part = Part(ref, props.get("Value", ""), fp[1], x0, -y0, rot % 360, kid(fp, "layer")[1], [], bool(kid(fp, "net_tie_pad_groups")),
                    "board_only" in (kid(fp, "attr") or []))
        a = math.radians(rot)
        for p in kids(fp, "pad"):
            pat = [float(v) for v in kid(p, "at")[1:]]
            px, py, pr = pat[0], pat[1], pat[2] if len(pat) > 2 else 0.0  # the pad's angle is the board's, not the part's
            bx = x0 + px * math.cos(a) + py * math.sin(a)
            by = y0 - px * math.sin(a) + py * math.cos(a)
            w, h = (float(v) for v in kid(p, "size")[1:3])
            d = kid(p, "drill")
            nums = [float(v) for v in (d or [])[1:] if isinstance(v, str) and v != "oval"]
            if d and kid(d, "offset"):
                raise ValueError(f"{ref}: a pad off its hole")
            drill = (nums[0], nums[-1]) if nums else None
            plated = p[2] != "np_thru_hole"
            layers = on(p)
            bare = not plated and drill and drill[0] >= w - 1e-6
            poly = None
            if layers and not bare:
                rr = float(kid(p, "roundrect_rratio")[1]) if kid(p, "roundrect_rratio") else 0.0
                if kid(p, "chamfer_ratio"):
                    raise ValueError(f"{ref}: a chamfered pad")
                kind = p[3]
                if kind == "custom":  # its anchor is the pad; what is drawn on it is copper of the same pin
                    kind = {"rect": "rect", "circle": "circle"}[kid(kid(p, "options"), "anchor")[1]]
                    for s in _drawn(kid(p, "primitives"), ref):
                        for c in layers:
                            out.shapes[c].append(fr.Shape(_rot(s, pr) + np.array([bx, -by]), True, "region", net(p), ref, p[1]))
                poly = _rot(_shape(kind, w, h, rr), pr) + np.array([bx, -by])
                for c in layers:
                    out.shapes[c].append(fr.Shape(poly, True, "flash", net(p), ref, p[1], (bx, -by)))
            part.pads.append(Pad(ref, p[1], net(p), bx, -by, poly, layers, drill, plated, pr % 360, (px, -py)))
        for g in kids(fp, "fp_poly"):
            if kid(g, "layer")[1] in copper:
                pts = np.array([[float(q[1]), float(q[2])] for q in kids(kid(g, "pts"), "xy")])
                b = np.column_stack([x0 + pts[:, 0] * math.cos(a) + pts[:, 1] * math.sin(a),
                                     -(y0 - pts[:, 0] * math.sin(a) + pts[:, 1] * math.cos(a))])
                out.shapes[kid(g, "layer")[1]].append(fr.Shape(b, True, "region", None, ref))
        for tag in ("fp_line", "fp_rect", "fp_circle", "fp_arc"):
            if any(kid(g, "layer") and kid(g, "layer")[1] in copper for g in kids(fp, tag)):
                raise ValueError(f"{ref}: {tag} on copper")
        out.parts[ref] = part
    for s in kids(tree, "segment"):
        (x1, y1), (x2, y2) = ([float(v) for v in kid(s, t)[1:3]] for t in ("start", "end"))
        out.shapes[kid(s, "layer")[1]].append(fr.Shape(fr.capsule(x1, -y1, x2, -y2, float(kid(s, "width")[1])), True, "stroke", net(s)))
    if kids(tree, "arc"):
        raise ValueError("arc tracks are not read")
    for v in kids(tree, "via"):
        x, y = (float(t) for t in kid(v, "at")[1:3])
        size, d = float(kid(v, "size")[1]), float(kid(v, "drill")[1])
        if on(v) != ("F.Cu", "B.Cu"):
            raise ValueError("a via that is not a through via")
        out.vias.append((x, -y, size, d, net(v)))
        for c in copper:
            out.shapes[c].append(fr.Shape(fr.circle(x, -y, size / 2), True, "flash", net(v), None, None, (x, -y)))
    for z in kids(tree, "zone"):
        for f in kids(z, "filled_polygon"):
            pts = np.array([[float(q[1]), -float(q[2])] for q in kids(kid(f, "pts"), "xy")])
            out.shapes[kid(f, "layer")[1]].append(fr.Shape(pts, True, "region", net(z)))
    for tag in ("gr_line", "gr_rect", "gr_arc", "gr_circle", "gr_poly", "gr_curve"):
        for g in kids(tree, tag):
            layer = kid(g, "layer")[1]
            if layer in copper or (layer == "Edge.Cuts" and tag not in ("gr_line", "gr_rect")):
                raise ValueError(f"{tag} on {layer}")
            if layer == "Edge.Cuts":
                (x1, y1), (x2, y2) = ([float(v) for v in kid(g, t)[1:3]] for t in ("start", "end"))
                if tag == "gr_line":
                    out.outline.append((x1, -y1, x2, -y2))
                else:
                    c = [(x1, -y1), (x2, -y1), (x2, -y2), (x1, -y2)]
                    out.outline += [(*c[i], *c[(i + 1) % 4]) for i in range(4)]
    return out


def netlist(text: str) -> dict[tuple[str, str], str]:
    """(reference, pin) -> net, from `kicad-cli sch export netlist --format kicadsexpr`."""
    out = {}
    for n in kids(kid(sexpr(text), "nets"), "net"):
        for node in kids(n, "node"):
            out[kid(node, "ref")[1], kid(node, "pin")[1]] = kid(n, "name")[1]
    return out
