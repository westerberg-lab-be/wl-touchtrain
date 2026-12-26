"""Reads fabrication files back without the tool that wrote them: Gerber (RS-274X, X2) and Excellon.

Written from the formats' own rules for the lab's board protocol (check E and gate 7), not from KiCad's code: numpy and the
standard library only. `gerber` gives a file's shapes as polygons in mm, each with the net, part and pin its X2 attributes
name; `drill` gives holes and slots; `raster` paints polygons on a grid. A command this reader does not know stops it: it
never skips copper silently.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import numpy as np

ROUND = 48  # points on a full circle; at 0.6 mm its area is 0.3 % small


@dataclass
class Shape:
    poly: np.ndarray  # n x 2, mm, y up as in the file
    dark: bool
    kind: str  # flash, stroke, region
    net: str | None = None
    ref: str | None = None
    pin: str | None = None
    at: tuple[float, float] | None = None  # a flash's place


@dataclass
class Hole:
    x: float
    y: float
    d: float
    plated: bool
    x2: float | None = None  # a slot's other end
    y2: float | None = None
    via: bool = False


@dataclass
class Gerber:
    shapes: list[Shape]
    function: list[str] = field(default_factory=list)  # the %TF.FileFunction attribute


def circle(x: float, y: float, r: float, n: int = ROUND) -> np.ndarray:
    a = (np.arange(n) + 0.5) * 2 * math.pi / n
    return np.column_stack([x + r * np.cos(a), y + r * np.sin(a)])


def capsule(x1: float, y1: float, x2: float, y2: float, w: float) -> np.ndarray:
    """A round-ended line of width w."""
    if math.hypot(x2 - x1, y2 - y1) < 1e-9:
        return circle(x1, y1, w / 2)
    a = math.atan2(y2 - y1, x2 - x1)
    n = ROUND // 2
    t = np.linspace(-math.pi / 2, math.pi / 2, n + 1)
    r = w / 2
    one = np.column_stack([x2 + r * np.cos(a + t), y2 + r * np.sin(a + t)])
    two = np.column_stack([x1 + r * np.cos(a + math.pi + t), y1 + r * np.sin(a + math.pi + t)])
    return np.vstack([one, two])


def rect(w: float, h: float) -> np.ndarray:
    return np.array([[-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2]])


def _num(expr: str, args: list[float]) -> float:
    expr = re.sub(r"\$(\d+)", lambda m: repr(args[int(m.group(1)) - 1]) if int(m.group(1)) <= len(args) else "0.0", expr)
    if not re.fullmatch(r"[-+0-9.eExX/() ]+", expr):
        raise ValueError(f"macro expression {expr!r}")
    # "x" is the format's multiplication sign; what is left is digits and + - * / ( )
    return float(eval(expr.replace("x", "*").replace("X", "*"), {"__builtins__": {}}))  # noqa: S307


def _turn(p: np.ndarray, deg: float) -> np.ndarray:
    a = math.radians(deg)
    return p @ np.array([[math.cos(a), math.sin(a)], [-math.sin(a), math.cos(a)]])


def _macro(body: list[str], args: list[float]) -> list[np.ndarray]:
    """A macro aperture's primitives as polygons (their union is the shape)."""
    out = []
    for prim in body:
        if prim.startswith("0"):
            continue
        if "=" in prim:
            raise ValueError("macro variables are not read")
        v = [_num(e, args) for e in prim.split(",")]
        code = int(v[0])
        if code != 0 and v[1] != 1:
            raise ValueError("a macro primitive that clears")
        if code == 1:
            p = circle(v[3], v[4], v[2] / 2)
            out.append(_turn(p, v[5] if len(v) > 5 else 0))
        elif code == 4:
            n = int(v[2])
            pts = np.array(v[3:3 + 2 * (n + 1)]).reshape(-1, 2)
            out.append(_turn(pts, v[3 + 2 * (n + 1)] if len(v) > 3 + 2 * (n + 1) else 0))
        elif code == 20:
            w, a, b = v[2], np.array(v[3:5]), np.array(v[5:7])
            d = b - a
            length = float(np.hypot(*d))
            if length < 1e-9:
                continue
            nrm = np.array([-d[1], d[0]]) / length * w / 2
            out.append(_turn(np.array([a + nrm, b + nrm, b - nrm, a - nrm]), v[7] if len(v) > 7 else 0))
        elif code == 21:
            out.append(_turn(rect(v[2], v[3]) + np.array(v[4:6]), v[6] if len(v) > 6 else 0))
        else:
            raise ValueError(f"macro primitive {code}")
    return out


def _arc(x0, y0, x1, y1, i, j, cw) -> np.ndarray:
    cx, cy = x0 + i, y0 + j
    r = math.hypot(i, j)
    a0, a1 = math.atan2(y0 - cy, x0 - cx), math.atan2(y1 - cy, x1 - cx)
    if cw and a1 >= a0 - 1e-12:
        a1 -= 2 * math.pi
    if not cw and a1 <= a0 + 1e-12:
        a1 += 2 * math.pi
    n = max(2, int(abs(a1 - a0) / (2 * math.pi) * ROUND * 2) + 1)
    t = np.linspace(a0, a1, n + 1)[1:]
    return np.column_stack([cx + r * np.cos(t), cy + r * np.sin(t)])


def gerber(text: str) -> Gerber:
    out = Gerber([])
    macros: dict[str, list[str]] = {}
    apertures: dict[str, list[np.ndarray]] = {}
    round_width: dict[str, float] = {}
    scale = unit = None
    dark, mode, cur, tool = True, "G01", (0.0, 0.0), None
    region: list[list[tuple[float, float]]] | None = None
    attr: dict[str, list[str]] = {}

    def emit(poly, kind, at=None):
        pin = attr.get(".P")
        out.shapes.append(Shape(np.asarray(poly, float), dark, kind, (attr.get(".N") or [None])[0],
                                pin[0] if pin else (attr.get(".C") or [None])[0], pin[1] if pin and len(pin) > 1 else None, at))

    def attribute(s: str):
        kind, rest = s[:2], s[2:]
        parts = [re.sub(r"\\u([0-9A-Fa-f]{4})", lambda m: chr(int(m.group(1), 16)), p) for p in rest.split(",")]
        if kind == "TO":
            attr[parts[0]] = parts[1:]
        elif kind == "TD":
            attr.pop(parts[0], None) if parts[0] else attr.clear()
        elif kind == "TF" and parts[0] == ".FileFunction":
            out.function = parts[1:]

    # statements: %...% blocks, and words ended by *
    for m in re.finditer(r"%([^%]*)%|([^%*]+)\*", text.replace("\n", "").replace("\r", "")):
        if m.group(1) is not None:
            words = [w for w in m.group(1).split("*") if w]
            head = words[0]
            if head.startswith("FS"):
                f = re.fullmatch(r"FSLAX(\d)(\d)Y(\d)(\d)", head)
                if not f or f.group(1, 2) != f.group(3, 4):
                    raise ValueError(head)
                scale = 10.0 ** -int(f.group(2))
            elif head.startswith("MO"):
                unit = {"MOMM": 1.0, "MOIN": 25.4}[head]
            elif head.startswith("AM"):
                macros[head[2:]] = words[1:]
            elif head.startswith("AD"):
                a = re.fullmatch(r"ADD(\d+)([A-Za-z_.$][\w.$-]*)(?:,(.*))?", head)
                code, name, args = a.group(1), a.group(2), [float(x) for x in (a.group(3) or "").split("X") if x]
                if name == "C":
                    apertures[code] = [circle(0, 0, args[0] / 2)] if args[0] else []
                    round_width[code] = args[0]
                elif name == "R":
                    apertures[code] = [rect(args[0], args[1])]
                elif name == "O":
                    w, h = args[:2]
                    s = abs(w - h) / 2
                    apertures[code] = [capsule(-s, 0, s, 0, h) if w >= h else capsule(0, -s, 0, s, w)]
                elif name in macros:
                    apertures[code] = _macro(macros[name], args)
                else:
                    raise ValueError(f"aperture {head}")
                if len(args) > {"C": 1, "R": 2, "O": 2}.get(name, 99):
                    raise ValueError(f"an aperture with a hole: {head}")
            elif head.startswith("LP"):
                dark = {"LPD": True, "LPC": False}[head]
            elif head[:2] in ("TF", "TA", "TO", "TD"):
                attribute(head)
            else:
                raise ValueError(f"%{head}%")
            continue
        w = m.group(2).strip()
        if w.startswith("G04"):
            c = re.match(r"G04 #@! (T[FAOD].*)", w)
            if c:
                attribute(c.group(1))
            continue
        if w in ("G01", "G02", "G03"):
            mode = w
        elif w in ("G75", "M02"):
            pass
        elif w == "G36":
            region = []
        elif w == "G37":
            for ring in region:
                if len(ring) > 2:
                    emit(ring, "region")
            region = None
        elif re.fullmatch(r"D\d\d+", w):
            tool = w[1:]
            if tool not in apertures:
                raise ValueError(f"aperture D{tool} is not defined")
        else:
            c = re.fullmatch(r"(G0[123])?(?:X(-?\d+))?(?:Y(-?\d+))?(?:I(-?\d+))?(?:J(-?\d+))?D0?([123])", w)
            if not c:
                raise ValueError(f"unknown word {w!r}")
            mode = c.group(1) or mode
            k = scale * unit
            new = (int(c.group(2)) * k if c.group(2) else cur[0], int(c.group(3)) * k if c.group(3) else cur[1])
            i, j = (int(c.group(n) or 0) * k for n in (4, 5))
            op = c.group(6)
            if op == "2" and region is not None:
                region.append([new])
            elif op == "1":
                path = [new] if mode == "G01" else [tuple(p) for p in _arc(*cur, *new, i, j, mode == "G02")]
                if region is not None:
                    if not region:
                        region.append([cur])
                    region[-1] += path
                else:
                    if tool not in round_width:
                        raise ValueError("a line drawn with an aperture that is not round")
                    a = cur
                    for b in path:
                        if round_width[tool]:
                            emit(capsule(*a, *b, round_width[tool]), "stroke")
                        a = b
            elif op == "3":
                for p in apertures[tool]:
                    emit(p + np.array(new), "flash", new)
            cur = new
    if scale is None or unit is None:
        raise ValueError("no format or unit: not a Gerber file")
    return out


def drill(text: str) -> list[Hole]:
    lines = [ln.strip() for ln in text.splitlines()]
    if "METRIC" not in lines or "M48" not in lines:
        raise ValueError("not a metric Excellon file")
    func = next((ln for ln in lines if "TF.FileFunction" in ln), "")
    plated = ",Plated," in func.replace("FileFunction,", ",")
    if not plated and "NonPlated" not in func:
        raise ValueError("neither plated nor non-plated")
    tools, vias, tool, out, last, body = {}, set(), None, [], "", False
    for ln in lines:
        if not body:
            t = re.fullmatch(r"T(\d+)C([\d.]+)", ln)
            if t:
                tools[t.group(1)] = float(t.group(2))
                if "ViaDrill" in last:
                    vias.add(t.group(1))
            last, body = ln, ln == "%"
            continue
        if re.fullmatch(r"T\d+", ln):
            tool = ln[1:]
            continue
        c = re.fullmatch(r"X(-?[\d.]+)Y(-?[\d.]+)(?:G85X(-?[\d.]+)Y(-?[\d.]+))?", ln)
        if c:
            x, y, x2, y2 = (float(v) if v is not None else None for v in c.groups())
            out.append(Hole(x, y, tools[tool], plated, x2, y2, tool in vias))
        elif ln and ln not in ("G90", "G05", "M30", "T0"):
            raise ValueError(f"unknown drill line {ln!r}")
    return out


class Grid:
    """Square pixels of `res` mm; pixel (row, col)'s center is (x0 + (col + 1/2) res, y0 + (row + 1/2) res)."""

    def __init__(self, x0: float, y0: float, x1: float, y1: float, res: float):
        self.x0, self.y0, self.res = x0, y0, res
        self.nx, self.ny = int(math.ceil((x1 - x0) / res - 1e-9)), int(math.ceil((y1 - y0) / res - 1e-9))

    def empty(self) -> np.ndarray:
        return np.zeros((self.ny, self.nx), bool)

    def cell(self, x: float, y: float) -> tuple[int, int]:
        return int(math.floor((y - self.y0) / self.res)), int(math.floor((x - self.x0) / self.res))

    def window(self, poly: np.ndarray):
        """The polygon's pixels: (row slice, column slice, mask), by even-odd crossings of each row's center line."""
        x = (poly[:, 0] - self.x0) / self.res - 0.5
        y = (poly[:, 1] - self.y0) / self.res - 0.5
        r0, r1 = max(0, int(math.ceil(y.min()))), min(self.ny - 1, int(math.floor(y.max())))
        c0, c1 = max(0, int(math.ceil(x.min()))), min(self.nx - 1, int(math.floor(x.max())))
        if r1 < r0 or c1 < c0:
            return None
        xb, yb = np.roll(x, -1), np.roll(y, -1)
        lo, hi = np.minimum(y, yb), np.maximum(y, yb)
        first = np.maximum(np.ceil(lo), r0).astype(int)
        end = np.minimum(np.ceil(hi), r1 + 1).astype(int)  # half open: a vertex on a line counts once
        n = np.maximum(end - first, 0)
        e = np.repeat(np.arange(len(x)), n)
        if not len(e):
            return None
        row = first[e] + (np.arange(len(e)) - np.repeat(np.cumsum(n) - n, n))
        cross = x[e] + (row - y[e]) * (xb[e] - x[e]) / (yb[e] - y[e])
        col = np.clip(np.ceil(cross).astype(int), c0, c1 + 1)
        flip = np.zeros((r1 - r0 + 1, c1 - c0 + 2), np.int32)
        np.add.at(flip, (row - r0, col - c0), 1)
        return slice(r0, r1 + 1), slice(c0, c1 + 1), (np.cumsum(flip, axis=1)[:, :-1] & 1).astype(bool)

    def paint(self, img: np.ndarray, poly: np.ndarray, value=True) -> None:
        w = self.window(poly)
        if w:
            img[w[0], w[1]][w[2]] = value

    def raster(self, shapes: list[Shape]) -> np.ndarray:
        img = self.empty()
        for s in shapes:
            self.paint(img, s.poly, s.dark)
        return img
