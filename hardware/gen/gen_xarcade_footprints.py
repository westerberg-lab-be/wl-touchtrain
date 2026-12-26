"""Generator for hardware/lib/wl-xarcade.pretty/*.kicad_mod: the carrier's custom
footprints, for the parts KiCad 10's installed libraries lack or draw wrongly (plan
Task 13; hardware/carrier/review.md K4, R50 and Task 13 item 8).

Written in wl-xreward's raw s-expression style (gen_wl_juicer_footprints.py): no uuid and no
net at library level, which are the instance-time fields kicad_pcb.Board.place() adds.
Every number below is from the document named beside it.

THE FOOTPRINTS (the HFBR ports and the mounting hole are described at their code, below)

1. PGA2350 -- Pimoroni PGA2350 (PIM722). Pimoroni's mechanical diagram (PGA2350 //
   MECHANICAL DIAGRAM, (c) 2024, the PDF hashed as datasheet_params.pga2350) gives a
   25.40 x 25.40 mm module on a 2.54 mm grid, ten by ten, two deep: 64 pads. Pimoroni's
   pinout diagram (top view) names them: row A is the outer row along the top edge, B the
   inner one under it, ... J the outer row along the bottom; column 1 is the left edge, 10
   the right. Its top edge reads, left to right, VBUS A3, 3V3 B4, 3V3_EN A4, ADC_VREF B5,
   RUN A5, SWCLK B6, USB_DP A6, SWDIO B7, USB_DM A7, BOOTSEL A8; its bottom edge GP18 J3,
   GP19 I3 ... GP31 I9; its right edge GP32 I10 ... GP45 B10, and GP46 is A9 on the top edge
   (part-selection s2, s14.1; the symbol's pin numbers).
   So pad <row><col> sits at ((col - 5.5) x 2.54, (row - 4.5) x 2.54) about the module
   centre, rows A..J counted 0..9, +y down: the KiCad top view of the module mounted
   component side up. The drawing gives no pad or drill size.
   MOUNTING (ruling R57). The drawing's second view shows the module's underside carrying an
   IC and passives, so it cannot sit on the carrier. It stands on four Samtec HTSW
   dual-row headers, which are the ring: HTSW-110-07-G-D on rows A-B and on rows I-J,
   HTSW-106-07-G-D on columns 1-2 and on columns 9-10 over rows C-H (64 pins). Samtec's
   TSW/HTSW catalog (F-226, sha256 3a5770b1...71bc): 0.025" (0.64 mm) square posts,
   insulator 2.54 mm, lead style -07 a 5.84 mm mating post and a 2.54 mm tail, and a
   recommended PCB hole of 1.02 +- 0.03 mm. So the drill is 1.02 mm; the 1.7 mm pad
   (KiCad's PinHeader_1x01_P2.54mm_Vertical land) leaves a 0.34 mm ring. The tails enter
   the carrier; the module sits on the insulators, 2.54 mm up. A1 is the square pad.

2. TI_DLE0004A_VSON-4_2.5x3.2mm -- the CDC6CE008192ADLER's DLE package, from SNAS843D
   p.55-56 (DLE0004A, 4225945/C 08/2025). Body 2.4-2.6 x 3.1-3.3 mm (package outline).
   The land pattern example (non-solder-mask defined, "preferred"): four 0.6 x 0.7 mm pads
   at x = +-0.8 (1.6 between centres) and y = +-1.05 (2.1); pin 1 top left, 2 bottom left,
   3 bottom right, 4 top right (top view); mask opening 0.07 mm max all round, 0.05 used.
   It replaces Oscillator_SMD_Abracon_ASE-4Pin_3.2x2.5mm, the Task 11 stand-in (K4), whose
   1.3 x 1.1 mm pads at (+-1.05, +-0.825) are an Abracon land in landscape: rotated a
   quarter turn its centres come within 0.03 mm of TI's, but each pad is about four times
   the area TI draws and runs 0.35 mm further under the body.

3. SparkGap_0.2mm -- ruling R50: a PCB spark gap of about 0.2 mm, mask open, from CAM_IN_P
   and from CAM_IN_N to carrier GND at J11. Two copper points, tip to tip 0.20 mm, each a
   1.0 mm wide triangle on a 0.5 mm anchor: pad 1 the protected line, pad 2 GND. No paste
   (solder in the gap would close it), and an F.Mask rectangle over the whole gap so the
   mask is open between the tips. It is a board-only footprint (kicad_pcb's
   board_only): no schematic symbol and no BOM or position-file line, as R50 says ("no
   netlist change, no part"). Its pads carry nets, so the ratsnest makes the router join
   pad 1 to the camera line and pad 2 to GND, and DRC reports them unconnected until it does.
   The footprint allows a solder-mask bridge: its one opening spans both nets on purpose.
   NECKS (ruling R59). The DRU relaxes the 2.5 mm camera barrier only between two items of
   the same gap, so a track joining a 1 mm point would sit 0.8 mm from the other point and
   break the barrier. Each point therefore carries a 0.5 mm wide copper neck along the axis
   to 3.2 mm from the centre (SPARK_NECK_END), part of the same pad: a track joins at the
   neck's end, 2.95 mm or more from the other tip for any track up to 0.5 mm wide. The
   necks are inside the footprint, so the relaxed rule covers them against the other point.
"""
from __future__ import annotations

import math
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kicad_pcb  # noqa: E402
import kicad_pcb as _kicad_pcb_lib  # noqa: E402
_kicad_pcb_lib.LOCAL_FPROOT = Path(__file__).resolve().parents[1] / "lib"  # ruling R80: our library folder

OUT_DIR = Path(__file__).resolve().parent.parent / "lib" / "wl-xarcade.pretty"
LIB = "wl-xarcade"

PGA_ROWS = "ABCDEFGHIJ"          # Pimoroni's row letters, top to bottom (I is used)
PGA_PITCH = 2.54
PGA_BODY = 25.40
PGA_PAD, PGA_DRILL = 1.7, 1.02   # Samtec F-226: hole 1.02 +- 0.03 mm (ruling R57)

DLE_PADS = {"1": (-0.8, -1.05), "2": (-0.8, 1.05), "3": (0.8, 1.05), "4": (0.8, -1.05)}
DLE_PAD_W, DLE_PAD_H = 0.6, 0.7
DLE_MASK = 0.05
DLE_BODY_W, DLE_BODY_H = 2.5, 3.2

SPARK_GAP = 0.20
# Ruling R59: each point carries a 0.5 mm copper neck out to |x| = SPARK_NECK_END, so a track
# joins the pad at least 2.5 mm (the camera barrier, which the DRU relaxes only between two
# items of one gap) from the other point's tip: a 0.5 mm track ending 0.1 mm inside the neck
# is 3.2 - 0.1 + 0.1 - 0.25 = 2.95 mm from it.
SPARK_NECK_END = 3.2
SPARK_NECK_W = 0.5

PARAMS = Path(__file__).resolve().parents[1] / "datasheet-params.toml"


def _fmt(v: float) -> str:
    s = f"{v:.6f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def pga_pad_names() -> list[str]:
    """The 64 pads of the two-deep ring, in row-major order."""
    return [f"{r}{c}" for i, r in enumerate(PGA_ROWS) for c in range(1, 11)
            if i in (0, 1, 8, 9) or c in (1, 2, 9, 10)]


def pga_pad_xy(name: str) -> tuple[float, float]:
    row, col = PGA_ROWS.index(name[0]), int(name[1:])
    return ((col - 5.5) * PGA_PITCH, (row - 4.5) * PGA_PITCH)


def th_pad(number: str, x: float, y: float, size: float, drill: float, shape: str) -> str:
    return (f'\t(pad "{number}" thru_hole {shape}\n\t\t(at {_fmt(x)} {_fmt(y)})\n'
            f"\t\t(size {_fmt(size)} {_fmt(size)})\n\t\t(drill {_fmt(drill)})\n"
            f'\t\t(layers "*.Cu" "*.Mask")\n\t\t(remove_unused_layers no)\n\t)')


def smd_pad(number: str, x: float, y: float, w: float, h: float, mask: float) -> str:
    return (f'\t(pad "{number}" smd roundrect\n\t\t(at {_fmt(x)} {_fmt(y)})\n'
            f"\t\t(size {_fmt(w)} {_fmt(h)})\n"
            f'\t\t(layers "F.Cu" "F.Mask" "F.Paste")\n\t\t(roundrect_rratio 0.1)\n'
            f"\t\t(solder_mask_margin {_fmt(mask)})\n\t)")


def fp_line(x1, y1, x2, y2, layer, width=0.12) -> str:
    return (f"\t(fp_line\n\t\t(start {_fmt(x1)} {_fmt(y1)})\n\t\t(end {_fmt(x2)} {_fmt(y2)})\n"
            f'\t\t(stroke (width {_fmt(width)}) (type solid))\n\t\t(layer "{layer}")\n\t)')


def fp_rect(x1, y1, x2, y2, layer, width=0.12, fill="no") -> str:
    return (f"\t(fp_rect\n\t\t(start {_fmt(x1)} {_fmt(y1)})\n\t\t(end {_fmt(x2)} {_fmt(y2)})\n"
            f"\t\t(stroke (width {_fmt(width)}) (type solid))\n\t\t(fill {fill})\n"
            f'\t\t(layer "{layer}")\n\t)')


def fp_text(kind: str, text: str, x: float, y: float, layer: str) -> str:
    return (f'\t(fp_text {kind} "{text}"\n\t\t(at {_fmt(x)} {_fmt(y)} 0)\n\t\t(layer "{layer}")\n'
            f"\t\t(effects (font (size 0.8 0.8) (thickness 0.12)))\n\t)")


def assemble(modname: str, descr: str, tags: str, attr: str, elements: list[str]) -> str:
    return (f'(footprint "{modname}"\n\t(version 20241229)\n\t(generator "wl-xarcade-gen")\n'
            f'\t(generator_version "10.0")\n\t(layer "F.Cu")\n\t(descr "{descr}")\n'
            f'\t(tags "{tags}")\n\t(attr {attr})\n\t(duplicate_pad_numbers_are_jumpers no)\n'
            + "\n".join(elements) + "\n\t(embedded_fonts no)\n)\n")


def build_pga2350() -> str:
    h = PGA_BODY / 2
    els = [fp_text("reference", "REF**", 0, -h - 1.2, "F.SilkS"),
           fp_text("value", "PGA2350", 0, h + 1.2, "F.Fab")]
    for n in pga_pad_names():
        x, y = pga_pad_xy(n)
        els.append(th_pad(n, x, y, PGA_PAD, PGA_DRILL, "rect" if n == "A1" else "circle"))
    els += [fp_rect(-h, -h, h, h, "F.Fab", 0.1),
            fp_rect(-h - 0.12, -h - 0.12, h + 0.12, h + 0.12, "F.SilkS"),
            # pin-1 cue on the silkscreen: a short bar outside the A1 corner
            fp_line(-h - 0.6, -h - 0.6, -h + 2.0, -h - 0.6, "F.SilkS", 0.2),
            fp_line(-h - 0.6, -h - 0.6, -h - 0.6, -h + 2.0, "F.SilkS", 0.2),
            fp_rect(-h - 0.5, -h - 0.5, h + 0.5, h + 0.5, "F.CrtYd", 0.05)]
    return assemble(
        "PGA2350",
        "Pimoroni PGA2350 (PIM722), 25.4 x 25.4 mm, 64 pads A1..J10 on a 2.54 mm grid, two deep. "
        "Pimoroni mechanical diagram (2024) and pinout diagram; on 4 Samtec HTSW headers (R57), "
        "pads 1.7 mm, drill 1.02 mm (Samtec F-226 recommended hole)",
        "PGA2350 RP2350B Pimoroni pin grid array", "through_hole", els)


def build_dle() -> str:
    w, hh = DLE_BODY_W / 2, DLE_BODY_H / 2
    els = [fp_text("reference", "REF**", 0, -hh - 1.0, "F.SilkS"),
           fp_text("value", "DLE0004A", 0, hh + 1.0, "F.Fab")]
    for n, (x, y) in DLE_PADS.items():
        els.append(smd_pad(n, x, y, DLE_PAD_W, DLE_PAD_H, DLE_MASK))
    els += [fp_rect(-w, -hh, w, hh, "F.Fab", 0.1),
            fp_line(-w - 0.15, -hh - 0.15, w + 0.15, -hh - 0.15, "F.SilkS"),
            fp_line(-w - 0.15, hh + 0.15, w + 0.15, hh + 0.15, "F.SilkS"),
            fp_line(-w - 0.45, -hh - 0.15, -w - 0.45, -0.6, "F.SilkS"),   # pin-1 side mark
            fp_rect(-w - 0.25, -hh - 0.25, w + 0.25, hh + 0.25, "F.CrtYd", 0.05)]
    return assemble(
        "TI_DLE0004A_VSON-4_2.5x3.2mm",
        "TI DLE0004A VSON-4, 2.5 x 3.2 mm (CDC6Cx). Land pattern example, SNAS843D p.56 "
        "(4225945/C 08/2025): 0.6 x 0.7 mm pads at +-0.8, +-1.05; NSMD, mask 0.05",
        "VSON DLE CDC6C oscillator TI", "smd", els)


def _gap_pad(number: str, side: int) -> str:
    """A triangular point: anchor 0.5 mm square, tip toward the centre at x = side*gap/2."""
    tip = side * SPARK_GAP / 2
    base = side * (SPARK_GAP / 2 + 1.0)
    ax = side * (SPARK_GAP / 2 + 0.75)
    pts = [(base - ax, -0.5), (base - ax, 0.5), (tip - ax, 0)]
    poly = " ".join(f"(xy {_fmt(x)} {_fmt(y)})" for x, y in pts)
    neck_a, neck_b = base - ax, side * SPARK_NECK_END - ax
    hw = SPARK_NECK_W / 2
    neck = (f"(gr_rect (start {_fmt(min(neck_a, neck_b))} {_fmt(-hw)}) "
            f"(end {_fmt(max(neck_a, neck_b))} {_fmt(hw)}) (width 0) (fill yes))")
    return (f'\t(pad "{number}" smd custom\n\t\t(at {_fmt(ax)} 0)\n\t\t(size 0.5 0.5)\n'
            f'\t\t(layers "F.Cu" "F.Mask")\n\t\t(options (clearance outline) (anchor rect))\n'
            f"\t\t(primitives\n\t\t\t(gr_poly (pts {poly}) (width 0) (fill yes))\n"
            f"\t\t\t{neck}\n\t\t)\n\t)")


def build_spark_gap() -> str:
    half = SPARK_GAP / 2 + 1.0
    els = [fp_text("reference", "REF**", 0, -1.3, "F.SilkS"),
           fp_text("value", "SparkGap_0.2mm", 0, 1.3, "F.Fab"),
           _gap_pad("1", -1), _gap_pad("2", 1),
           fp_rect(-half - 0.1, -0.6, half + 0.1, 0.6, "F.Mask", 0.05, "yes"),
           fp_rect(-SPARK_NECK_END - 0.3, -0.8, SPARK_NECK_END + 0.3, 0.8, "F.CrtYd", 0.05)]
    return assemble(
        "SparkGap_0.2mm",
        "PCB spark gap, 0.20 mm tip to tip, mask open, no paste (ruling R50: CAM_IN_P/N to GND "
        "at J11). Pad 1 the protected line, pad 2 GND, each with a 0.5 mm neck to 3.2 mm from "
        "the centre: join tracks at the neck ends (R59). Board-only: no symbol, no BOM line",
        "spark gap ESD", "smd exclude_from_pos_files exclude_from_bom allow_soldermask_bridges",
        els)


# ---------------------------------------------------------------------------
# HFBR_ST_Tx / HFBR_ST_Rx -- Broadcom HFBR-1414TZ / HFBR-2412TZ, threaded ST port.
# Ported from wl-sync, hardware/gen/gen_wl_sync_footprints.py lines 708-770 at sha
# 0567003ec5b5712f661c455a0b927e596c1f1f91. Geometry unchanged; the numbers are read from
# datasheet-params.toml [hfbr_st_port] (AV02-0176EN p.10) and each was checked against the
# rendered drawing. Differences from wl-sync: the descriptive text names the C&K 472706201 nut
# ([ck_472706201]) where wl-sync's names the HFBR-4411Z washer and nut, and one F.Fab line is
# added on the housing face so the face is a line, not only the edge of the body rectangle.
#
# Two rows of four pins, 2.54 mm pitch, symmetric about the port axis; column A (pins 1-4)
# 3.81 mm from the body's back face, column B (pins 8-5) 2.54 mm nearer the port (p.10; p.25
# bottom view for the numbering). Origin: pin column A on the port axis; +X toward the port.
# The body's front face (the thread's root, 8.89 mm from column A) is the board's EDGE DATUM:
# the board edge and the box wall's inner face sit there, and the 5.1 mm thread passes the wall
# and the nut. Pins 1, 4, 5 and 8 are the data sheet's NC pins; the transmitter and receiver
# share the drawing, so one builder serves both. Every hole is the board's 1.1 mm (p.10 asks
# for 1.02 mm minimum).
# ---------------------------------------------------------------------------
def _toml() -> dict:
    with open(PARAMS, "rb") as f:
        return tomllib.load(f)


def _hfbr_params() -> dict:
    return _toml()["hfbr_st_port"]


def hfbr_st_pad_positions(p: dict | None = None) -> dict[str, tuple[float, float]]:
    p = p or _hfbr_params()
    pitch, col_b = p["pin_pitch_mm"], p["row_spacing_mm"]
    ys = [-1.5 * pitch, -0.5 * pitch, 0.5 * pitch, 1.5 * pitch]
    pos = {str(i + 1): (0.0, y) for i, y in enumerate(ys)}            # 1..4, column A
    pos.update({str(8 - i): (col_b, y) for i, y in enumerate(ys)})    # 8..5, column B
    return pos


def hfbr_housing_face_x() -> float:
    """The footprint X (along the port axis, +X) of the housing face that seats on the wall."""
    return _hfbr_params()["column_a_to_body_front_mm"]


def build_hfbr_st(kind: str) -> str:
    assert kind in ("tx", "rx"), kind
    p = _hfbr_params()
    nut = _toml()["ck_472706201"]
    modname = "HFBR_ST_Tx" if kind == "tx" else "HFBR_ST_Rx"
    part = "HFBR-1414TZ transmitter" if kind == "tx" else "HFBR-2412TZ receiver"
    drill, pad = p["board_drill_mm"], p["board_pad_mm"]
    back = -p["back_face_to_column_a_mm"]
    datum = hfbr_housing_face_x()
    half_w = p["body_width_mm"] / 2
    thread_end = datum + p["thread_length_mm"]
    nose_end = datum + p["nose_beyond_datum_mm"]
    port_r = p["port_diameter_mm"] / 2
    els = [fp_text("reference", "REF**", datum / 2, -half_w - 1.5, "F.SilkS"),
           fp_text("value", modname, datum / 2, half_w + 1.5, "F.Fab")]
    for num, (x, y) in hfbr_st_pad_positions(p).items():
        els.append(th_pad(num, x, y, pad, drill, "rect" if num == p["square_pad"] else "circle"))
    els += [
        fp_rect(back, -half_w, datum, half_w, "F.Fab", 0.1),                 # body
        fp_line(datum, -half_w, datum, half_w, "F.Fab", 0.1),                # housing face (the wall's seat)
        fp_rect(datum, -port_r, thread_end, port_r, "F.Fab", 0.1),           # thread
        fp_rect(thread_end, -port_r * 0.7, nose_end, port_r * 0.7, "F.Fab", 0.1),  # nose
        fp_line(datum, -half_w - 2.0, datum, half_w + 2.0, "Dwgs.User", 0.15),     # edge datum
        fp_text("user", "ST datum: board edge", datum + 0.8, -half_w - 2.5, "Dwgs.User"),
        fp_rect(back - 0.5, -half_w - 0.5, datum, half_w + 0.5, "F.CrtYd", 0.05),
        # the silk outline stops 0.4 mm inside the face: the face is the board edge (R84), and
        # silk there is clipped by PCBWay and warned by DRC (0.3 mm, pcbway_edge, plus the line)
        fp_rect(back - 0.12, -half_w - 0.12, datum - 0.4, half_w + 0.12, "F.SilkS", 0.12),
    ]
    descr = (f"Broadcom {part}, threaded ST port (3/8-32 UNEF), 8 pins 2.54 mm, "
             f"AV02-0176EN p.10; body front face = board edge datum at x = {datum:g} mm; "
             f"thread {p['thread_length_mm']:g} mm passes a wall up to {nut['max_wall_mm']:g} mm "
             f"with the C&K 472706201 nut")
    return assemble(modname, descr, "fiber optic ST HFBR Broadcom", "through_hole", els)


# ---------------------------------------------------------------------------
# MountingHole_2.7mm_M2.5_Clear3.5mm -- KiCad's MountingHole_2.7mm_M2.5 with the screw's room in
# it (board revision 2; the lab's board protocol, gate 6: "best as a keep-out in the footprint
# itself"). The largest hardware on an M2.5 screw is the ISO 7089 washer, 6.0 mm across, or a
# 5.5 mm hex standoff, 6.35 mm across its corners: 3.18 mm. SCREW_CLEAR_MM leaves 0.3 mm more. No
# track, via or pour on any copper layer inside it: a rule area on *.Cu whose inscribed circle is
# SCREW_CLEAR_MM. The courtyard stays the stock one (2.95 mm).
SCREW_CLEAR_MM = 3.5
SCREW_HOLE = "MountingHole_2.7mm_M2.5_Clear3.5mm"


def screw_keepout_points(n: int = 32) -> list[tuple[float, float]]:
    rr = SCREW_CLEAR_MM / math.cos(math.pi / n) + 0.005
    return [(round(rr * math.cos(2 * math.pi * k / n), 4), round(rr * math.sin(2 * math.pi * k / n), 4))
            for k in range(n)]


def build_screw_hole() -> str:
    def circle(r, layer, w):
        return (f'\t(fp_circle\n\t\t(center 0 0)\n\t\t(end {_fmt(r)} 0)\n'
                f'\t\t(stroke (width {w}) (type solid))\n\t\t(fill no)\n\t\t(layer "{layer}")\n\t)')
    pts = " ".join(f"(xy {_fmt(x)} {_fmt(y)})" for x, y in screw_keepout_points())
    els = [fp_text("reference", "REF**", 0, -4.3, "F.SilkS"),
           fp_text("value", SCREW_HOLE, 0, 4.3, "F.Fab"),
           circle(SCREW_CLEAR_MM, "Cmts.User", 0.15), circle(2.95, "F.CrtYd", 0.05),
           '\t(pad "" np_thru_hole circle\n\t\t(at 0 0)\n\t\t(size 2.7 2.7)\n\t\t(drill 2.7)\n'
           '\t\t(layers "*.Cu" "*.Mask")\n\t)',
           '\t(zone\n\t\t(net 0)\n\t\t(net_name "")\n\t\t(layers "*.Cu")\n'
           '\t\t(name "screw: no copper")\n\t\t(hatch edge 0.5)\n'
           '\t\t(connect_pads\n\t\t\t(clearance 0)\n\t\t)\n\t\t(min_thickness 0.25)\n'
           '\t\t(keepout\n\t\t\t(tracks not_allowed)\n\t\t\t(vias not_allowed)\n'
           '\t\t\t(pads allowed)\n\t\t\t(copperpour not_allowed)\n'
           '\t\t\t(footprints allowed)\n\t\t)\n'
           '\t\t(fill\n\t\t\t(thermal_gap 0.5)\n\t\t\t(thermal_bridge_width 0.5)\n\t\t)\n'
           f'\t\t(polygon\n\t\t\t(pts\n\t\t\t\t{pts}\n\t\t\t)\n\t\t)\n\t)']
    return assemble(SCREW_HOLE, "M2.5 mounting hole, 2.7 mm, not plated, with a keep-out for copper "
                    "on every layer, 3.5 mm about its centre: the largest washer or standoff and "
                    "clearance", "mounting hole M2.5", "exclude_from_pos_files exclude_from_bom", els)


FOOTPRINTS = {
    SCREW_HOLE: (build_screw_hole, 1),
    "PGA2350": (build_pga2350, 64),
    "TI_DLE0004A_VSON-4_2.5x3.2mm": (build_dle, 4),
    "SparkGap_0.2mm": (build_spark_gap, 2),
    "HFBR_ST_Tx": (lambda: build_hfbr_st("tx"), 8),
    "HFBR_ST_Rx": (lambda: build_hfbr_st("rx"), 8),
}


def self_check(modname: str, text: str, expected_pads: int) -> None:
    """Round-trip through kicad_pcb.py's own parser, as wl-xreward's generator does."""
    assert text.startswith(f'(footprint "{modname}"'), modname
    block = kicad_pcb._find_balanced(text, 0)
    pads = [c for c in kicad_pcb._split_children(block) if kicad_pcb._child_tag(c) == "pad"]
    assert len(pads) == expected_pads, (modname, len(pads))


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, (build, n) in FOOTPRINTS.items():
        text = build()
        self_check(name, text, n)
        (OUT_DIR / f"{name}.kicad_mod").write_text(text)
        print(f"wrote {OUT_DIR / (name + '.kicad_mod')}")


if __name__ == "__main__":
    main()
