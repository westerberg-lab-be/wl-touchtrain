"""The kiosk's front in plywood: to find where screen, opening, spout and camera belong, before any steel.

    python mechanical/mockup/mockup.py [--board 12.0] [--out DIR]

writes one DXF a part, a dimensioned PDF, and the assembled front as STEP. Millimetres throughout. x runs from the glass
toward the animal, y to the side, z up, all from the middle of the picture, which is taken as eye height.
"""

from __future__ import annotations

import argparse
import math
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import cadquery as cq

# The Beetronics 19TS7M with its mounting strips, from the drawing in the maker's datasheet (read 2026-12-23).
SCREEN = (480.7, 294.1)         # its body
STRIPS = 524.5                  # across both strips, which lie flush with the glass
STRIP_HOLES_Y = 506.5           # between the two rows of 4 mm holes
STRIP_HOLES_Z = (-125.9, 0.0, 125.9)
GLASS = (463.3, 276.3)
PICTURE = (436.2, 239.6)
SCREEN_DEPTH = (22.0, 45.4)     # its body, and with the box on its back

CAMERA_BODY = 29.0              # square, the maker's figure; the lens is thinner
LEAST_WOOD = 6.0                # left between cuts, and to an edge


@dataclass(frozen=True)
class Settings:
    """What may change. **Every one is a guess to be tried**, except `board`: measure the plywood, it is rarely 12.0."""

    board: float = 12.0
    eyes_x: float = 280.0       # the design's eye distance, §5.3
    spout_x: float = 240.0
    spout_z: float = -75.0
    camera_z: float = 184.0     # as low as the screen's body lets it, with the plate under the camera
    openings: tuple[tuple[float, float], ...] = ((160.0, 200.0), (190.0, 220.0), (220.0, 236.0))
    shown: int = 1              # the opening drawn in place
    inside_width: float = 460.0
    inside_top: float = 215.0
    inside_bottom: float = -175.0


@dataclass(frozen=True)
class Cut:
    """A hole, slot or window through a board, by its middle. `r` rounds the corners; half the shorter side makes a slot."""

    name: str
    x: float
    y: float
    w: float
    h: float
    r: float

    def box(self) -> tuple[float, float, float, float]:
        return self.x - self.w / 2, self.y - self.h / 2, self.x + self.w / 2, self.y + self.h / 2


def hole(name: str, x: float, y: float, d: float) -> Cut:
    return Cut(name, x, y, d, d, d / 2)


@dataclass(frozen=True)
class Part:
    """A flat board. `at` is its lower left corner in the front, `along` and `up` the ways its width and height run."""

    name: str
    width: float
    height: float
    cuts: tuple[Cut, ...]
    thick: float
    at: tuple[float, float, float]
    along: tuple[float, float, float]
    up: tuple[float, float, float]
    note: str = ""
    shown: bool = True          # False: a spare, drawn at its place but not in the assembled front

    def cut(self, name: str) -> Cut:
        return next(c for c in self.cuts if c.name == name)

    @lru_cache(maxsize=None)  # noqa: B019 -- a part never changes, and there are few
    def solid(self) -> cq.Shape:
        """The board in its place, its thickness toward `along` x `up`."""
        flat = cq.Workplane("XY").box(self.width, self.height, self.thick, centered=False)
        for c in self.cuts:
            tool = cq.Workplane("XY").center(c.x, c.y).rect(c.w, c.h).extrude(self.thick)
            if c.r >= min(c.w, c.h) / 2:
                tool = cq.Workplane("XY").center(c.x, c.y)
                tool = (tool.circle(c.r) if c.w == c.h else tool.slot2D(max(c.w, c.h), min(c.w, c.h), 0 if c.w > c.h else 90)
                        ).extrude(self.thick)
            elif c.r:
                tool = tool.edges("|Z").fillet(c.r)
            flat = flat.cut(tool)
        a, u = cq.Vector(*self.along), cq.Vector(*self.up)
        return flat.val().located(cq.Location(cq.Plane(origin=self.at, xDir=a, normal=a.cross(u))))


@dataclass(frozen=True)
class Front:
    settings: Settings
    parts: tuple[Part, ...]
    spout_reach_x: tuple[float, float]
    spout_reach_z: tuple[float, float]

    def part(self, name: str) -> Part:
        return next(p for p in self.parts if p.name == name)

    def sight_line(self, target: str) -> cq.Shape:
        """A 4 mm rod from the camera's lens, behind the screen board, to just short of the eyes or the spout."""
        s = self.settings
        a = cq.Vector(0, 0, s.camera_z)
        b = cq.Vector(s.eyes_x, 0, 0) if target == "eyes" else cq.Vector(s.spout_x, 0, s.spout_z)
        return cq.Solid.makeCylinder(2.0, (b - a).Length - 8.0, a, b - a)


def screen_solid(s: Settings) -> cq.Shape:
    """The screen behind its board: its strips, body and back box."""
    def block(w, h, x0, x1):
        return cq.Workplane("XY").box(x1 - x0, w, h).translate(((x0 + x1) / 2, 0, 0))
    return block(STRIPS, SCREEN[1], -1.5, 0).union(block(*SCREEN, -SCREEN_DEPTH[0], 0)).union(
        block(329.0, 155.0, -SCREEN_DEPTH[1], -SCREEN_DEPTH[0])).val()


def build(s: Settings = Settings()) -> Front:
    t = s.board
    cage_x = s.eyes_x - 12.0 - t                # the cage board's inner face: the eyes 12 mm beyond its outer one
    depth = cage_x - t                          # between the screen board and the cage board
    outer_w, inner_h = s.inside_width + 2 * t, s.inside_top - s.inside_bottom
    outer_h = inner_h + 2 * t
    bottom = s.inside_bottom - t

    parts: list[Part] = []

    # The screen's board: the glass lies against its back.
    w = STRIPS + 40.0
    zb, zt = bottom - LEAST_WOOD, s.inside_top + t + LEAST_WOOD
    z = -zb                                     # the picture's middle, from this board's lower edge
    cuts = [Cut("screen", w / 2, z, PICTURE[0] + 2, PICTURE[1] + 2, 3.0),
            Cut("camera", w / 2, z + s.camera_z - 5.0, 70.0, 56.0, 3.0)]
    cuts += [hole("strip", w / 2 + y, z + zz, 4.0) for y in (-STRIP_HOLES_Y / 2, STRIP_HOLES_Y / 2) for zz in STRIP_HOLES_Z]
    cuts += [hole("ear", w / 2 + y, z + s.camera_z - 5.0 + k, 4.0) for y in (-45.0 - t / 2, 45.0 + t / 2) for k in (-14.0, 14.0)]
    edge = s.inside_width / 2 + t / 2
    cuts += [hole("screw", w / 2 + y, z + k, 4.0) for y in (-edge, edge) for k in (-160.0, -60.0, 60.0, 195.0)]
    cuts += [hole("screw", w / 2 + y, z + k, 4.0) for y in (-150.0, 0.0, 150.0)
             for k in (s.inside_bottom - t / 2, s.inside_top + t / 2)]
    parts.append(Part("screen board", w, zt - zb, tuple(cuts), t, (0, -w / 2, zb), (0, 1, 0), (0, 0, 1),
                      "The screen sits behind it, glass against the board, held by M3 bolts and washers through its strips."))

    # The box between: two sides, a top and a floor.
    for side, y in (("left side", -s.inside_width / 2 - t), ("right side", s.inside_width / 2)):
        parts.append(Part(side, depth, inner_h, (
            Cut("hand", depth / 2, inner_h / 2, 100.0, 34.0, 17.0),
        ), t, (t, y + t, s.inside_bottom), (1, 0, 0), (0, 0, 1),
            "The hand hole lets you move the spout, and shows a side view of the head."))
    slot = (24.0, depth - 16.0)                 # how far the spout's foot can move, from this board's near edge
    floor_cuts = [Cut("foot slot", (slot[0] + slot[1]) / 2, outer_w / 2 + y, slot[1] - slot[0], 6.5, 3.25) for y in (-30.0, 30.0)]
    over_sides = tuple(hole("screw", x, y, 4.0) for x in (40.0, depth / 2, depth - 40.0) for y in (t / 2, outer_w - t / 2))
    floor_cuts += [*over_sides, hole("drain", depth - 40.0, outer_w / 2, 25.0)]
    parts.append(Part("floor", depth, outer_w, tuple(floor_cuts), t, (t, -outer_w / 2, bottom), (1, 0, 0), (0, 1, 0),
                      "The spout's foot slides in the two slots, on M6 bolts."))
    parts.append(Part("top", depth, outer_w, over_sides, t, (t, -outer_w / 2, s.inside_top), (1, 0, 0), (0, 1, 0)))

    # Toward the cage: a board with one large window, and inserts that narrow it.
    insert = (300.0, 300.0)
    window = (insert[0] - 50.0, insert[1] - 50.0)
    mid = -10.0                                 # the openings' middle: a little below the eyes, for the chin
    cw, chh = outer_w + 100.0, outer_h + 100.0
    cz = bottom - 50.0
    corner = [(y, k) for y in (-137.0, 137.0) for k in (-137.0, 137.0)]
    cuts = [Cut("window", cw / 2, mid - cz, *window, 3.0)]
    cuts += [hole("insert", cw / 2 + y, mid - cz + k, 6.5) for y, k in corner]
    cuts += [Cut("cage slot", x, y, 8.5, 60.0, 4.25) for x in (22.0, cw - 22.0) for y in (70.0, chh / 2, chh - 70.0)]
    cuts += [Cut("cage slot", x, y, 60.0, 8.5, 4.25) for x in (cw / 2 - 120.0, cw / 2 + 120.0) for y in (22.0, chh - 22.0)]
    cuts += [hole("screw", cw / 2 + y, k - cz, 4.0) for y in (-edge, edge) for k in (-140.0, 0.0, 180.0)]
    cuts += [hole("screw", cw / 2 + y, k - cz, 4.0) for y in (-150.0, 0.0, 150.0)
             for k in (s.inside_bottom - t / 2, s.inside_top + t / 2)]
    parts.append(Part("cage board", cw, chh, tuple(cuts), t, (cage_x, -cw / 2, cz), (0, 1, 0), (0, 0, 1),
                      "Slots for M8 bolts, clamps or straps around the edge, since the cage is not measured. Trim it to suit."))
    for k, (ow, oh) in enumerate(s.openings):
        parts.append(Part(f"insert {ow:.0f} x {oh:.0f}", *insert, (
            Cut("head", insert[0] / 2, insert[1] / 2, ow, oh, 40.0),
            *(hole("insert", insert[0] / 2 + y, insert[1] / 2 + z2, 6.5) for y, z2 in corner),
        ), t, (cage_x - t, -insert[0] / 2, mid - insert[1] / 2), (0, 1, 0), (0, 0, 1),
            "Try each: one head at a time. Round the edges on the animal's side.", shown=k == s.shown))

    # The spout: an upright on a foot. The spout goes through a small block, which slides in the upright's slot.
    foot = 60.0
    ux = s.spout_x - 30.0 - t                   # the upright stands behind the spout's tip
    z0 = s.inside_bottom + t
    # It ends 6 mm under the animal's line of sight to the picture's lower edge.
    up_h = -PICTURE[1] / 2 * (s.eyes_x - ux) / s.eyes_x - 6.0 - z0
    up_slot = (40.0, up_h - LEAST_WOOD - 2.0)
    parts.append(Part("spout foot", foot, 90.0, (hole("foot", 18.0, 15.0, 6.5), hole("foot", 18.0, 75.0, 6.5)), t,
                      (ux - 34.0, -45.0, s.inside_bottom), (1, 0, 0), (0, 1, 0), "Bolted through the floor's slots."))
    parts.append(Part("spout upright", 60.0, up_h, (Cut("height slot", 30.0, sum(up_slot) / 2, 8.5, up_slot[1] - up_slot[0], 4.25),),
                      t, (ux, -30.0, z0), (0, 1, 0), (0, 0, 1),
                      "Glued and screwed to the foot. The slot sets the spout's height."))

    # The camera: a plate between two ears, which tilts.
    plate_z = s.camera_z - CAMERA_BODY / 2 - t          # the plate's underside, the camera standing on it
    ear_w, ear_z, ear_top = 60.0, SCREEN[1] / 2 + 1.5, s.camera_z + 20.0
    for side, y in (("left camera ear", -45.0 - t), ("right camera ear", 45.0)):
        parts.append(Part(side, ear_w, ear_top - ear_z, (hole("pivot", 30.0, plate_z + t / 2 - ear_z, 4.5),), t,
                          (-ear_w, y + t, ear_z), (1, 0, 0), (0, 0, 1),
                          "Screwed on from the front of the screen board. One screw each side into the plate clamps its tilt."))
    parts.append(Part("camera plate", 45.0, 90.0, (Cut("camera slot", 22.5, 45.0, 30.0, 6.5, 3.25),), t,
                      (-52.5, -45.0, plate_z), (1, 0, 0), (0, 1, 0),
                      "Drawn level; tilt it. The camera's own holes are to be checked before drilling for them."))

    # How far the tip can go: the foot's bolts run in the slots until its front edge meets the insert.
    bolt = ux - 34.0 + 18.0
    furthest = min(t + slot[1], cage_x - t - (foot - 18.0))
    reach_x = (s.spout_x + t + slot[0] - bolt, s.spout_x + furthest - bolt)
    return Front(s, tuple(parts), reach_x, (z0 + up_slot[0], z0 + up_slot[1]))


def write_dxf(front: Front, out: Path) -> list[Path]:
    """One file a part, the outline and cuts on layer CUT."""
    import ezdxf

    paths = []
    for p in front.parts:
        doc = ezdxf.new("R2010", units=4)
        doc.layers.add("CUT")
        space = doc.modelspace()
        for w, h, x, y, r in [(p.width, p.height, p.width / 2, p.height / 2, 0.0)] + [(c.w, c.h, c.x, c.y, c.r) for c in p.cuts]:
            if r and w == h == 2 * r:
                space.add_circle((x, y), r, dxfattribs={"layer": "CUT"})
                continue
            space.add_lwpolyline(_outline(w, h, x, y, r), format="xyb", close=True, dxfattribs={"layer": "CUT"})
        paths.append(out / f"{p.name.replace(' ', '-')}.dxf")
        doc.saveas(paths[-1])
    return paths


def _outline(w: float, h: float, x: float, y: float, r: float) -> list[tuple[float, float, float]]:
    """A rectangle with rounded corners as (x, y, bulge), counterclockwise."""
    a, b = w / 2, h / 2
    if not r:
        return [(x + i, y + j, 0.0) for i, j in ((-a, -b), (a, -b), (a, b), (-a, b))]
    q = math.tan(math.pi / 8)                   # a quarter circle's bulge
    return [(x + i, y + j, k) for i, j, k in (
        (-a + r, -b, 0), (a - r, -b, q), (a, -b + r, 0), (a, b - r, q),
        (a - r, b, 0), (-a + r, b, q), (-a, b - r, 0), (-a, -b + r, q))]


def write_pdf(front: Front, path: Path) -> None:
    """A page a part, to scale only by its numbers: every cut's middle from the lower left corner."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.figure import Figure
    from matplotlib.patches import Circle, FancyBboxPatch, Rectangle

    ink, grid = "#16202E", "#8894A6"
    with PdfPages(path) as pdf:
        pdf.savefig(_side_view(front, Figure(figsize=(11.69, 8.27), facecolor="white")))
        for p in front.parts:
            fig = Figure(figsize=(11.69, 8.27), facecolor="white")
            ax = fig.add_axes((0.05, 0.08, 0.55, 0.78))
            ax.add_patch(Rectangle((0, 0), p.width, p.height, fill=False, ec=ink, lw=1.2))
            for n, c in enumerate(p.cuts, 1):
                x0, y0, _, _ = c.box()
                ax.add_patch(Circle((c.x, c.y), c.r, fill=False, ec=ink, lw=0.9) if c.w == c.h == 2 * c.r else FancyBboxPatch((x0, y0), c.w, c.h, boxstyle=f"round,pad=0,rounding_size={c.r}", fill=False, ec=ink, lw=0.9))
                ax.annotate(str(n), (c.x, c.y), color=ink, fontsize=7, ha="center", va="center",
                            xytext=(0, 0) if min(c.w, c.h) > 25 else (8, 6), textcoords="offset points")
            ax.set(xlim=(-15, p.width + 15), ylim=(-15, p.height + 15), aspect="equal")
            ax.tick_params(colors=ink, labelsize=7)
            for edge in ax.spines.values():
                edge.set_color(grid)
            fig.text(0.05, 0.94, p.name, fontsize=16, color=ink)
            fig.text(0.05, 0.905, f"{p.width:.1f} x {p.height:.1f} mm, board {p.thick:g} mm.  {p.note}", fontsize=8.5, color=ink)
            rows = [f"{'':>3} {'':<12}{'x':>7}{'y':>7}   size"]
            for n, c in enumerate(p.cuts, 1):
                size = f"dia {c.w:g}" if c.w == c.h == 2 * c.r else f"{c.w:g} x {c.h:g}, corners {c.r:g}"
                rows.append(f"{n:>3} {c.name:<12}{c.x:7.1f}{c.y:7.1f}   {size}")
            fig.text(0.63, 0.86, "\n".join(rows), family="monospace", fontsize=6.8, va="top", color=ink)
            fig.text(0.05, 0.02, "Millimetres, from the lower left corner. Check one measure against the board before cutting.", fontsize=7.5, color=ink)
            pdf.savefig(fig)


def _side_view(front: Front, fig):
    """The assembled front cut through its middle, the animal on the right."""
    from matplotlib.patches import Rectangle

    ink, gray, accent, s = "#16202E", "#55606F", "#C9187B", front.settings
    ax = fig.add_axes((0.06, 0.07, 0.9, 0.8))
    middle = cq.Workplane("XY").box(2000, 0.2, 2000).val()
    shown = [(p.name, p.solid()) for p in front.parts if p.shown] + [("screen", screen_solid(s))]
    for name, solid in shown:
        for piece in solid.intersect(middle).Solids():
            b = piece.BoundingBox()
            ax.add_patch(Rectangle((b.xmin, b.zmin), b.xlen, b.zlen, fc="#030711" if name == "screen" else "#E4DCCB", ec=ink, lw=0.7))
    eyes, spout, lens = (s.eyes_x, 0.0), (s.spout_x, s.spout_z), (0.0, s.camera_z)
    for (x, z), what in ((eyes, "eyes"), (spout, "spout tip"), (lens, "camera")):
        ax.plot(x, z, "o", color=ink, ms=5)
        ax.annotate(f"{what}\n{x:g}, {z:g}", (x, z), xytext=(9, 4), textcoords="offset points", fontsize=8, color=ink)
        if what != "camera":
            ax.plot((lens[0], x), (lens[1], z), color=accent, lw=1.0)
    ax.plot((0, eyes[0]), (0, 0), color=gray, lw=0.8, ls="--")
    ax.set(xlim=(-90, 420), ylim=(s.inside_bottom - 80, s.inside_top + 80), aspect="equal")
    ax.tick_params(colors=gray, labelsize=7)
    fig.text(0.05, 0.94, "The front from the side, cut through its middle", fontsize=16, color=ink)
    fig.text(0.05, 0.905, "Millimetres from the glass (across) and from the middle of the picture (up). The cage is on the right. "
                          "Every place but the screen's own sizes is a guess to be tried.", fontsize=8.5, color=ink)
    return fig


def main() -> None:
    ask = argparse.ArgumentParser(description="Write the plywood mock-up's cutting files.")
    ask.add_argument("--board", type=float, default=Settings.board, help="the plywood's measured thickness, mm (default 12)")
    ask.add_argument("--out", type=Path, default=Path(__file__).parent / "out")
    a = ask.parse_args()
    front = build(replace(Settings(), board=a.board))
    a.out.mkdir(parents=True, exist_ok=True)
    write_dxf(front, a.out)
    write_pdf(front, a.out / "mockup.pdf")
    whole = cq.Assembly()
    for p in front.parts:
        if p.shown:
            whole.add(p.solid(), name=p.name.replace(" ", "_"), color=cq.Color(0.80, 0.66, 0.45))
    whole.add(screen_solid(front.settings), name="screen", color=cq.Color(0.012, 0.027, 0.067))
    whole.export(str(a.out / "mockup.step"))
    print(f"{len(front.parts)} parts in {a.out}")


if __name__ == "__main__":
    main()
