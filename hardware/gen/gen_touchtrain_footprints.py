"""Generator for hardware/lib/wl-touchtrain.pretty/*.kicad_mod: the carrier's custom
footprints, for the parts KiCad 10's installed libraries lack or draw wrongly (plan
Task 13; hardware/carrier/review.md K4, R50 and Task 13 item 8).

Written in wl-juicer's raw s-expression style (gen_wl_juicer_footprints.py): no uuid and no
net at library level, which are the instance-time fields kicad_pcb.Board.place() adds.
Every number below is from the document named beside it.

THREE FOOTPRINTS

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

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kicad_pcb  # noqa: E402
import kicad_pcb as _kicad_pcb_lib  # noqa: E402
_kicad_pcb_lib.LOCAL_FPROOT = Path(__file__).resolve().parents[1] / "lib"  # ruling R80: our library folder

OUT_DIR = Path(__file__).resolve().parent.parent / "lib" / "wl-touchtrain.pretty"
LIB = "wl-touchtrain"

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
    return (f'(footprint "{modname}"\n\t(version 20241229)\n\t(generator "wl-touchtrain-gen")\n'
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


FOOTPRINTS = {
    "PGA2350": (build_pga2350, 64),
    "TI_DLE0004A_VSON-4_2.5x3.2mm": (build_dle, 4),
    "SparkGap_0.2mm": (build_spark_gap, 2),
}


def self_check(modname: str, text: str, expected_pads: int) -> None:
    """Round-trip through kicad_pcb.py's own parser, as wl-juicer's generator does."""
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
