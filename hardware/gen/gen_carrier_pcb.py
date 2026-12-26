"""Generator for hardware/carrier/carrier.kicad_pcb and carrier.kicad_dru: the xarcade
carrier's placement (plan Task 13, Step 2). route_carrier.py routes it (Step 3).

    .venv/bin/python hardware/gen/gen_carrier_pcb.py            # writes both files
    .venv/bin/python hardware/gen/gen_carrier_pcb.py --force    # over a board with tracks

It reads hardware/carrier/carrier.net (exported fresh and checked by the Task 12 tests), so
every pad carries its schematic net and every footprint its schematic path. Its uuids are
seeded: the same sources give the same file, which tests/test_placement.py compares.

THE STACK (floorplan.md s2). The carrier is a HAT+ (Raspberry Pi HAT+ Specification, build
2024-12-05, ch.7) above the recorder. Ruling R65: the recorder is a Compute Module 5 on the
official CM5 IO Board, whose 40-pin header J8 and four HAT holes are a Pi 5's, at the same
place relative to its left and bottom edges (Raspberry Pi's KiCad files for the IO Board,
RP-008099-DD-1 revision 2, read into cm5io.py). An elevated 2x20 socket (Samtec ESQ-120-23-G-D,
part-selection s11) on the carrier's BOTTOM side takes that header, at about 16 mm board to
board, the HAT+ spacer height. A socket hung from the bottom side puts its pad n straight over
the header's pin n, so J1 is KiCad's own PinSocket_2x20 flipped to B.Cu, exactly as KiCad's
RaspberryPi-HAT template places it (template/RaspberryPi-HAT: B.Cu, at 108.37 48.77 -90 for a
board origin 100, 44). Review K10's "mounts under the Pi" (from the Task 9 report, which
itself left it to the mechanical choice) does not hold for a HAT: see floorplan.md s2.

THE FRAME. The Pi frame: a Pi 5's top-left corner (header edge, microSD end) is (100, 100).
Pi 5 drawing: 85 x 56; four 2.7 mm holes 3.5 mm in from the edges on a 58 x 49 grid; the
header centred 29 mm right of the left hole line on the top hole line, so pin 1 is
(108.37, 104.77) and pin 2 (108.37, 102.23) (odd pins on the inner row: Raspberry Pi's GPIO
pinout figure). The IO Board's KiCad coordinates plus IO_OFFSET (21, -4) are this frame: its
J8 and HAT holes land exactly on these (tests/test_placement.py), and it spans x 100..260,
y 66..156.

THE OUTLINE (floorplan.md s3): x 76..165, y 70..205.5, the HAT+'s 65 x 56.5 extended 24 mm
left, 30 mm up and 49 mm down, never right. Ruling R84 grew it 37 mm down (from y 168.5): the
three fibre ports' housing faces sit on the left edge below J5, which is the back box's wall
there, and the bottom-edge row (J14, J2, J10, J11, J9) moved down under them (floorplan.md
s8). The top extension lies over the IO Board, so its through-hole tails keep 1 mm in plan
from every IO Board part (cm5io.PARTS), and the post that carries the jack row's left end (H5) stands in the IO Board's own hole H7; its right end
bears on the IO Board through a compression-only support at the carrier's H7 (ruling R66).
Through-hole parts stay off COOLER_ZONE.

The placement is explicit for the connectors, the MCU, the ICs and every part a test names;
every other part is put at the free spot nearest the pad it serves (`Placer.near`).
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cm5io  # noqa: E402
import gen_carrier_fibre  # noqa: E402
from gen_xarcade_footprints import SCREW_CLEAR_MM, SCREW_HOLE, hfbr_housing_face_x  # noqa: E402
from kicad_pcb import (  # noqa: E402
    Board, _child_at, _child_tag, _find_balanced, _split_children, extract_footprint,
    footprint_courtyard_bbox, four_layer_stackup, place_point, seed_uuids, uid,
)
import kicad_pcb as _kicad_pcb_lib  # noqa: E402
_kicad_pcb_lib.LOCAL_FPROOT = Path(__file__).resolve().parents[1] / "lib"  # ruling R80: our library folder

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "hardware" / "carrier"
NET_PATH = OUT / "carrier.net"
PCB_PATH = OUT / "carrier.kicad_pcb"
DRU_PATH = OUT / "carrier.kicad_dru"

# --- the Pi and the outline ------------------------------------------------------------------
PI_X0, PI_Y0 = 100.0, 100.0
PI_HOLES = [(103.5, 103.5), (161.5, 103.5), (103.5, 152.5), (161.5, 152.5)]
# The CM5 IO Board (ruling R65), from Raspberry Pi's KiCad files for it (cm5io.py): the Pi
# frame is its KiCad frame plus IO_OFFSET, which puts its J8 pin 1 on the Pi 5's pin 1 and its
# four HAT holes on PI_HOLES (floorplan.md s2).
IO_OFFSET = (21.0, -4.0)


def io_point(p: tuple[float, float]) -> tuple[float, float]:
    return round(p[0] + IO_OFFSET[0], 4), round(p[1] + IO_OFFSET[1], 4)


# The extension's own posts (floorplan.md s3). H5 carries the jack row: a 16 mm standoff in the
# IO Board's own corner hole H7, the only IO Board hole under the top extension (R65). H6 is off
# the IO Board and stands on the back box. R84 moved H6 from the old
# bottom-left corner (80, 164.5), where the reward port now stands, to the status port's post:
# it is appended below, with the ports.
EXTRA_HOLES = [io_point(cm5io.HOLES["H7"])]
# Ruling R66: the jack row's right end, which no post can reach, gets a compression-only
# support: a 16 mm nylon female-female standoff screwed to the carrier from above through this
# NPTH (H7 on the carrier), its lower face bearing on bare IO Board PCB. It pushes and never
# pulls, so it does not over-constrain the HAT stack. Within SUPPORT_CLEAR_MM: no part and no
# copper on the carrier (a keepout on F.Cu and B.Cu), and the IO Board below is clear of parts
# (floorplan.md s3; tests/test_placement.py).
SUPPORT_AT = (161.5, 91.0)
SUPPORT_CLEAR_MM = 3.5
# Ruling R76: the SMA jacks (four until R77 retired J6 and J7). A mated plug's 5/16 in nut is
# 9.17 mm across its corners, wider than the jack's own courtyard (8.34 mm), so no other part comes within JACK_ROOM_MM of
# a jack's centre line, in x or in y: the nut turns freely and fingers or a wrench reach it.
# (It is also what the BNC jacks' courtyard kept, so the parts around them stay where the
# board was routed.)
JACKS = ("J12", "J8")
JACK_ROOM_MM = 5.5
OUTLINE = (76.0, 70.0, 165.0, 205.5)
# R84: how far the bottom grew. Everything placed against the old bottom edge moves by it.
GROW_DOWN = 37.0
DY = GROW_DOWN

# --- the fibre ports (ruling R84; carrier-fibre spec s4) -----------------------------------------
# The fibre sheet's parts by role, from its generator's own refs (U15 the regulator, U16 the
# reward Tx, U17 the witness Rx, U18 the status Rx, U19 the MCP2221A, J14 its USB-C, ...):
# resolved, never guessed. place_all() checks each one against the netlist.
FIB = gen_carrier_fibre.build()[1]
# The three HFBR parts' housing faces on the left edge, the back box's wall there: rot 180 turns
# the footprint's +X (the nose) to -x, so the face (footprint X hfbr_housing_face_x()) is at
# x = OUTLINE[0]. Top to bottom: the reward Tx, nearest the regulator and the +12V entry; the
# witness Rx; the status Rx, nearest its MCP2221A and USB-C at the bottom-left. Pitch: the C&K
# 472706201 nut across its corners plus 3 mm, a finger between two nuts. The first port's
# courtyard starts PORT_GAP under J5's, read from J5's own footprint and position (so moving J5
# moves the ports, never into it); the last ends 0.18 mm above J14's and J2's, which is what
# fixes GROW_DOWN (floorplan.md s8).
J5_AT = (84.5, 134.5, 270)
J5_LIB = "Connector_Phoenix_MC:PhoenixContact_MC_1,5_4-G-3.81_1x04_P3.81mm_Horizontal"


def _courtyard_extent(lib_id: str, at: tuple[float, float, float]) -> tuple[float, ...]:
    b = footprint_courtyard_bbox(*lib_id.split(":", 1))
    pts = [place_point(at[0], at[1], at[2], x, y) for x in (b[0], b[2]) for y in (b[1], b[3])]
    return (min(p[0] for p in pts), min(p[1] for p in pts),
            max(p[0] for p in pts), max(p[1] for p in pts))


PORT_ROT = 180
PORT_GAP = 0.15                     # the board's courtyard gap (COURTYARD_GAP)
PORT_X = round(OUTLINE[0] + hfbr_housing_face_x(), 4)
PORT_PITCH = round(gen_carrier_fibre.PARAMS["ck_472706201"]["across_corners_mm"] + 3.0, 4)
_PORT_HALF = (lambda b: b[3] - b[1])(_courtyard_extent("wl-xarcade:HFBR_ST_Tx",
                                                       (0.0, 0.0, PORT_ROT))) / 2
PORT_Y0 = round(_courtyard_extent(J5_LIB, J5_AT)[3] + PORT_GAP + _PORT_HALF, 4)
PORTS = {role: (PORT_X, round(PORT_Y0 + k * PORT_PITCH, 4), PORT_ROT)
         for k, role in enumerate(("TX", "WIT_RX", "STAT_RX"))}
# A post for each port (tests/test_placement.py: within 10 mm of its pin column), M2.5 standoffs
# to the back box's floor like H6: the ports' corner is off the IO Board (x < 100, y > 156).
# Each stands just clear of its port's courtyard (x 89.2 + 0.15 + the hole's 2.95):
# - H8, the reward port's, 6.25 mm above its axis, so the LED's FET (Q4) and resistor (R60) sit
#   at the cathode and anode pins below it (9.69 mm from the pin column);
# - H9, the witness port's, 3 mm above its axis (8.65 mm);
# - H6, the status port's, 3.89 mm below its axis and 0.19 mm above J14's courtyard, so it
#   also holds J14 (8.37 mm from the port; 9.98 mm from J14:
#   test_every_bottom_row_connector_is_near_a_support). It held J2 too until the final review.
# Revision 2: H8 stands 0.3 mm higher (9.89 mm), so that Q4 can stand higher too and keep the reward
# gate's pads 3 mm from R60's +5V_FIB one (moisture, floorplan.md s0).
PORT_POSTS = [(round(PORT_X + dx, 4), round(PORTS[role][1] + dy, 4))
              for role, (dx, dy) in (("TX", (7.41, -6.55)), ("WIT_RX", (8.11, -3.0)),
                                     ("STAT_RX", (7.41, 3.89)))]
EXTRA_HOLES.append(PORT_POSTS[2])            # H6
# R84, fix round 1: posts under the bottom row, which the move took 15-47 mm from any support.
# Each is off the IO Board, clear of every courtyard, within 10 mm of its connector's position
# (pin 1 for the headers): H10 above J10's left end, H11 between J10's right end and J11, H12
# above J9. J14 and J2 shared H6 (above) until the final review spread them (below). H6 now
# keeps J14 (9.98 mm), and H13, between U2 and D14 above J2, holds J2 (9.64 mm): its courtyard
# 0.2 mm left of H10's and 0.19 mm above R19's and R20's.
# The final review (R84, its placement notes): the row from J2 rightwards moves ROW_SHIFT right,
# with the parts that move with it, so the two USB-C receptacles stand 12.86 mm apart (USB
# Type-C r2.0 s3.10.2, Figure 3-79: at least 12.85 mm). H11 and H12 move with J11 and J9; H10
# stays, 6.13 mm from J10.
# Revision 2: no copper within 3.5 mm of a screw (SCREW_CLEAR_MM). H13 moves 0.5 mm right and H10 3 mm
# right, so that J2's USB pair passes between H6 and H13 (1.6 mm free), and VBUS_HOST between H13
# and H10. J2 is 9.87 mm from H13 and J10's pin 1 7.0 mm from H10.
ROW_SHIFT = 1.26
ROW_POSTS = [(109.5, 190.2), (135.5 + ROW_SHIFT, 187.3), (158.0 + ROW_SHIFT, 189.5),
             (100.9, 192.7)]     # H10, H11, H12, H13
# The stop port (revision 2, the fourth fibre): U22 on the left edge in J13's place, between U1 and
# J4. Its post H14 stands beside it (7.41 mm from its pin column), the LED's FET (Q5) above the post
# at the cathode pin, its resistor (R72) below it at the anode pins. The nut and a finger's
# 3 mm end 1.35 mm above J4's plug (tests/test_placement.py).
STOP_PORT = (PORT_X, 110.2, PORT_ROT)
STOP_POST = (round(PORT_X + 7.41, 4), 110.2)     # H14
# The regulator's copper (R82, R84): REG_ROOM_MM square about U15 holds only U15 and its two
# 10 uF capacitors, so the thermal pad's GND pour and its vias to In1 (the JEDEC high-K board
# its 72.8 C/W assumes) have room (Task 7 pours it). Off the IO Board, >= 41 mm from the scale
# ADCs and the load cell's filter.
REG_AT = (110.0, 163.0, 0)
REG_ROOM_MM = 10.0
ROOMS = {FIB["REG5"]: (REG_ROOM_MM / 2, {FIB["REG5_CIN"], FIB["REG5_COUT"]})}
# No through-hole tail over this zone. It was the Pi 5's Active Cooler; over the IO Board it
# keeps tails off BT1 (the CR2032 holder) and the HDMI receptacles' backs (floorplan.md s2).
COOLER_ZONE = (100.0, 106.0, 164.0, 149.0)
# KiCad's M2.5 hole with a keep-out for copper on every layer, SCREW_CLEAR_MM about its centre
HOLE_FP = f"wl-xarcade:{SCREW_HOLE}"
# Three fiducials for the assembly line (R130), board-only: not in a line, not symmetrical, 2 mm of
# bare board round each 1 mm dot.
FID_FP = "Fiducial:Fiducial_1mm_Mask2mm"
FIDUCIALS = {"FID1": (105.0, 72.2), "FID2": (162.6, 161.0), "FID3": (78.5, 164.68)}
J1_AT = (108.37, 104.77, 270)                     # pin 1; flipped to B.Cu

# PCBWay's own 1.6 mm four-layer build (procurement-check B6): "Stackup for 4, 6, 8,..., 18
# layers Multi-layer laminated structure" (pcbway.com/multi-layer-laminated-structure.html,
# read 2026-12-07), 4 layers entry 1, "4-layers PCB Regular, Thickness: 1.6MM Finished Outer
# Copper: 1OZ Inner Copper: 1OZ", residual copper 70 % (In1 is a solid plane): 7628 RC46 %
# prepreg 0.1855 mm after lamination (DK 4.74), core 1.03 mm (DK 4.6), 1 oz inner copper
# (0.035), outer 0.5 oz base plated to 1 oz. PCBWay lists no 1.6 mm build with 0.5 oz inner
# copper. One epsilon_r is written: the prepreg's 4.74, the dielectric under F.Cu and B.Cu.
# Nothing is impedance-controlled (USB is full speed). Mask thickness and loss tangent are not
# on PCBWay's page (kept as before). Confirm the build on the quote (floorplan.md s7).
STACKUP = four_layer_stackup(
    outer_cu=0.035, inner_cu=0.035, prepreg=0.1855, core=1.03,
    prepreg_material="7628 RC46% (PCBWay 4L 1.6 mm, entry 1)",
    core_material="FR4 core (PCBWay 4L 1.6 mm, entry 1)",
    epsilon_r=4.74, loss_tangent=0.02, mask=0.01524, finish="ENIG")

SCREWS = {**{f"H{k + 1}": p for k, p in enumerate(PI_HOLES + EXTRA_HOLES)}, "H7": SUPPORT_AT,
          **{f"H{8 + k}": p for k, p in enumerate(PORT_POSTS[:2] + ROW_POSTS)}, "H14": STOP_POST}

# Camera-side nets (ruling R26): isolated from everything else but the spark gaps (R50).
CAMERA_NETS = ("CAM_IN_P", "CAM_IN_N", "CAM_LED_A")
CAMERA_BARRIER_MM = 2.5
POWER_NETS = {"GND", "+3V3", "+5V", "+12V"}

# --- explicit placements: ref -> (x, y, rot) -------------------------------------------------
# rot 270 on an MC header turns its mating face (local +y) to -x: the left edge.
FIXED: dict[str, tuple[float, float, float]] = {
    # PGA2350: column 1-2 (code bus) down, rows G-I SPI up-right. x 89.5 keeps its right
    # column's tails 1.47 mm from the IO Board's J5 (R65)
    "U1": (89.5, 85.0, 90),
    # top edge: the SMA jacks (R76; BNCs until then, at the same centres), the mass input
    # nearest its ADC. R65: the row (y 81.5) keeps its tails off the IO Board's FPC
    # connectors, power button and R8. R67: J12 at x 121 cleared H5's post by 1.5 mm with a
    # BNC's GND pad, and clears it by more with an SMA's; the pitch was 12.6, so J8 stays at
    # x 158.8 (floorplan.md s3). R77 retired J6 and J7 (x 133.6, 146.2): those links are fibre
    "J12": (121.0, 81.5, 0), "J8": (158.8, 81.5, 0),
    # left edge: 12 V in, light (the stop port, in J13's place, is in FIXED_STOP)
    "J4": (84.5, 124.0, 270), "J5": J5_AT,
    # bottom edge: USB-C, front module, camera, photodiode. R65: 2 mm lower than on the Pi 5,
    # so J11's tails clear the IO Board's LEDs and HDMI1 by 1.2 mm. R84: all DY lower, under
    # the ports, and right (J2 8.8, J10 7.5, J11 5.5, J9 3 mm) to make room for the status
    # USB-C (J14, below) at the left of J2, whose pads must still be nearer the bottom edge
    # than the left, and within 10 mm of H6; courtyards 0.15-0.2 mm apart. The final review:
    # all four ROW_SHIFT further right, so J2 stands 12.86 mm from J14 (J9's courtyard
    # then ends 0.02 mm inside the right edge)
    "J2": (97.8 + ROW_SHIFT, 165.4 + DY, 0), "J10": (106.5 + ROW_SHIFT, 160.0 + DY, 0),
    "J11": (140.5 + ROW_SHIFT, 158.0 + DY, 0), "J9": (153.0 + ROW_SHIFT, 160.0 + DY, 0),
    "J3": (105.8, 85.5, 0),        # SWD (bench), between the MCU and the ADC
    # ICs
    "U13": (116.0, 91.5, 0),       # ADS131M02, under J12, beside the MCU's SPI corner
    "U3": (95.0, 132.0, 0),        # AP2112K
    "U4": (128.0, 89.0, 0), "U5": (128.0, 96.0, 0),   # dose buffer, dose copy
    "U6": (141.0, 89.0, 0), "U7": (154.0, 89.0, 0),   # witness, barcode
    # R84: the bottom row's front ends move with their connectors (DY down; J10's and J11's
    # x shifts too, and ROW_SHIFT since the final review), so every input run from J9, J10
    # and J11 is as short as it was
    "U8": (155.0 + ROW_SHIFT, 143.0 + DY, 0),       # PD TIA
    "U9": (148.0 + ROW_SHIFT, 136.0 + DY, 0),       # comparator
    "U10": (121.5 + ROW_SHIFT, 150.0 + DY, 0),      # lick buffer
    "U11": (143.0 + ROW_SHIFT, 140.0 + DY, 90),     # TLP291: LED pins 1-2 down (toward J11), 3-4 up
    "U12": (143.0 + ROW_SHIFT, 131.0 + DY, 0),      # CAM_FRAME buffer, carrier side
    "SW1": (116.0, 121.0, 0), "SW2": (116.0, 130.0, 0),
    # The camera's differential clamp between J11's two pins, so each spark gap's GND tip
    # keeps the 2.5 mm barrier from it (fix round 1: the old `||` rule hid a 1.72 mm gap).
    "D11": (143.04 + ROW_SHIFT, 154.4 + DY, 0),
}
# Moves made for routing, applied after every other part is placed, so nothing else moves
# with them.
ROUTING_MOVES: dict[str, tuple[float, float, float]] = {}
# Moisture (floorplan.md s0): bare copper of DOSE_5V 3 mm from any 5 V. U4's own pins 4 and 5 are
# neighbours; C4, its bypass on +5V, stands above the package, and TP1 beside U5's input.
FIXED_DOSE: dict[str, tuple[float, float, float]] = {
    "C4": (129.9, 85.6, 0), "TP1": (124.3, 96.3, 0),
}
FIXED.update(FIXED_DOSE)
# Between U1 and U22, y 98.4 to 103.3: one row of upright 0603s, the code bus's 33 Ohm resistors in the
# order of U1's pads above them, pad 1 (the MCU's end) up; and below it at the left RUN's pull-up and
# capacitor (R128), 16 mm from U1's pad A5. Under the module there is no room (its underside carries
# parts). R15 to R17 (rows H and I) go right of U1.
FIXED_RUN: dict[str, tuple[float, float, float]] = {
    "R68": (81.4, 102.35, 180), "C35": (78.3, 102.35, 180),
    **{ref: (round(77.95 + 1.62 * k, 2), 99.98, 270) for k, ref in enumerate(
        ("R2", "R1", "R3", "R4", "R5", "R6", "R7", "R8", "R9", "R10", "R11", "R12", "R13", "R14"))},
}
FIXED.update(FIXED_RUN)
# Ruling R75 (the user's decision): VBUS_HOST's clamp D14 (CDSOD323-T08LC) at J2, pad 1
# (VBUS_HOST) toward the receptacle's A9/B4 pins, and the VBUS_SENSE divider's top, R21
# (47 kOhm), beside it, pad 1 (VBUS_HOST) toward D14. R21 was about 80 mm away by U1, so a
# strike on VBUS crossed the board before it met 47 kOhm (review.md UC-002); now the long run
# to GPIO25 is VBUS_SENSE, behind both. R22 (68 kOhm) stays by U1.
# U2 (TPD2E2U06, the USB data clamp) 6 mm north of J2, on the way to U1's A6/A7, so that each
# data line runs J2 -> U2 -> U1 and none forks at J2 (Task 13). NEAR had put it against J2's
# pins, where U1's run joined the line before the clamp.
# R84: all three move with J2 (DY down; U2 8.8 mm right, as J2; D14 and R21 8.6, clear of J10).
# The final review: J2's own post H13 now stands where U2 and D14 were. U2 turns a quarter and
# stands in the 2.2 mm between H6 and H13, its IO pads 5.75 and 7.66 mm from J2's A6 and A7,
# on the way to U1. Revision 2 (3.5 mm bare round each post): D14 stands right of H13, pad 1
# (VBUS_HOST) toward J2's A9 (`test_every_esd_part_and_bat54s_is_within_10_mm_of_its_connector_pin`),
# and R21 above H13; R19 (CC1) went from above A6-A7, the pair's way up, to the gap between the
# two receptacles' shells, under D16; R20 (CC2) stands above B5.
FIXED_J2: dict[str, tuple[float, float, float]] = {
    "D14": (105.1, 192.9, 90), "R21": (101.6, 188.3, 180),
    # revision 2: above the gap between H6's and H13's bare circles, which the pair comes through
    "U2": (96.6, 190.2, 90),
    "R19": (92.63, 203.72, 270), "R20": (102.54, 196.72, 0),
}
FIXED.update(FIXED_J2)
# The fibre sheet (R84): the three ports; the status USB-C (J14) at the left of J2, in its row,
# with its TPD2E2U06 in the strip between J14 and the left edge (H6 holds the space north-east
# of J14), 6 mm from A6; the MCP2221A between the status port and the USB-Cs; the regulator in
# its copper room with its input and output capacitors across IN/EN and OUT. Fix round 1: the
# LED's switched loop (C30 -> R60 -> U16 -> Q4 -> GND) kept small: Q4 turned so its drain
# (pin 3) faces U16's cathode (pin 3), just right of the port's courtyard, and R60 below it,
# its FIB_LED_A pad (2) toward the anode pins, under H8.
FIXED_FIBRE: dict[str, tuple[float, float, float]] = {
    **{FIB[role]: at for role, at in PORTS.items()},
    FIB["TX_Q"]: (91.4, 154.35, 180),
    FIB["TX_R"]: (93.6, 158.55, 180),
    # the gate pull-down: revision 2 moved it up, 3 mm from R60's +5V_FIB pad (moisture)
    "R32": (95.4, 153.3, 0),
    FIB["TX_C_HF"]: (96.6, 161.25, 180),
    # The final review: J14 0.8 mm further left than R84 put it (R88), the most that keeps it
    # within 10 mm of H6 (9.98 mm) and its pads nearer the bottom edge than the left, so the
    # receptacles stand 12.86 mm apart; its TPD2E2U06 0.55 mm left with it
    FIB["JUSB_STAT"]: (86.2, 165.4 + DY, 0),
    FIB["USB_STAT_ESD"]: (79.65, 199.2, 270),   # turned: the pair passes it without crossing
    # Task 7 fix round 1: J14's CC2 Rd in the board's bottom-left corner, its CC2 pad toward J14,
    # under J14's STATUS label. NEAR had put it north-east of B5, over J2, where it took the only
    # room for J2's USB label.
    FIB["JUSB_STAT_RD_CC2"]: (77.9, 204.5, 180),
    FIB["JUSB_STAT_RD"]: (79.2, 201.6, 180),
    # revision 2: J14's 5 V meets its clamp (D16), right of J14, before the fuse (F3), above H6;
    # U18's buffer U23 stands in the 3.63 mm between the witness and status ports, R62 beside it
    FIB["USB_STAT_TVS"]: (92.65, 200.6, 270),
    FIB["USB_STAT_FUSE"]: (93.6, 184.9, 0),
    FIB["STAT_BUF"]: (86.4, 181.965, 0), FIB["STAT_RX_PU"]: (80.6, 181.965, 0),
    FIB["REG5"]: REG_AT,
    FIB["REG5_CIN"]: (REG_AT[0] - 3.1, REG_AT[1], 90),
    FIB["REG5_COUT"]: (REG_AT[0] + 3.1, REG_AT[1], 90),
}
FIXED.update(FIXED_FIBRE)
# The stop light's sender (R124, R125, R132, R133), beside its port: Q5 and R72 at the cathode and
# anode pins, R73 and U21 at the gate (STOP_GATE 5 mm long), U19 below U21 turned so that its data
# pins face down, where the pair comes from, and its supply pins right.
FIXED_STOP: dict[str, tuple[float, float, float]] = {
    # C41's supply pad on the right: the way to U21's pin 5 is then inside U21, and STOP_GATE's,
    # from pin 4 straight to R73, is free
    FIB["STOP_AND_C"]: (97.11, 104.05, 180),
    FIB["STOP_TX"]: STOP_PORT,
    FIB["STOP_Q"]: (91.4, 105.1, 180), FIB["STOP_R"]: (93.4, 115.7, 180),
    FIB["STOP_GATE_PD"]: (94.75, 104.2, 90), FIB["STOP_AND"]: (98.0, 106.8, 180),
    FIB["USBSER"]: (101.5, 114.4, 90),
    # REGIN and VBUS (pins 7, 8) with 1 uF and the 15 Ohm; RST (9) with its pull-up; VIO and VDD (5, 6)
    # with 100 nF, then the two 1 uF
    FIB["USBSER_C_REGIN"]: (106.0, 115.75, 0), FIB["USBSER_R"]: (106.0, 114.2, 180),
    FIB["USBSER_RST_PU"]: (106.0, 112.65, 180),
    FIB["USBSER_C_VDD"]: (103.3, 118.65, 270),
    FIB["USBSER_C_BULK"][0]: (104.95, 118.65, 270), FIB["USBSER_C_BULK"][1]: (106.6, 118.65, 270),
}
FIXED.update(FIXED_STOP)
# The spark gaps (R50), (net, x, y, rot): beside J11's pins, pad 1 (the line) toward the pin
# and pad 2 (GND) pointing outward, away from J11 and D11, so the GND tip keeps the 2.5 mm
# barrier (fix round 1).
# Ruling R59: each line pad's neck ends 3.2 mm from the gap centre, directly above its J11
# pin (x 135 and 140.08), so the stub to the pin runs straight down.
# R84: with J11, 5.5 mm right and DY down.
SPARK_GAPS = {"SG1": ("CAM_IN_P", 137.3 + ROW_SHIFT, 154.5 + DY, 180),
              "SG2": ("CAM_IN_N", 148.78 + ROW_SHIFT, 154.5 + DY, 0)}

# Parts placed beside a given pad (ref -> (owner, owner pad)), in this order, before the rest.
NEAR: dict[str, tuple[str, str]] = {
    # clamps at their connector pins (R46: "within a few mm")
    # (D2, D3, D4 and R33, J6's and J7's, retired with them: R77)
    "D13": ("J12", "1"), "D5": ("J8", "1"),
    "D6": ("J9", "2"), "D7": ("J9", "3"), "D8": ("J10", "5"), "D9": ("J10", "3"),
    "R46": ("J10", "5"), "D10": ("J10", "5"),
    # U2 (the USB clamp) is in FIXED_J2
    "X1": ("U13", "17"),
    # camera, LED side, between U11's pins 1-2 and J11
    "R47": ("U11", "1"), "R48": ("U11", "2"), "D12": ("U11", "2"),
    # the PD_INN node, tight at U8's -IN (R49)
    "R40": ("U8", "4"), "R39": ("U8", "4"), "C10": ("U8", "4"),
    # power entry
    "F1": ("J4", "1"), "D1": ("F1", "2"), "C1": ("J5", "1"), "F2": ("J10", "3"),
    # decoupling (by sheet order, as the schematic's BYPASS tables give them)
    "C2": ("U3", "1"), "C3": ("U3", "5"), "C5": ("U5", "5"),
    "C6": ("U6", "5"), "C7": ("U7", "5"), "C9": ("U8", "5"), "C11": ("U9", "5"),
    "C13": ("U10", "5"), "C14": ("U12", "5"), "C15": ("U13", "1"), "C16": ("U13", "20"),
    "C18": ("X1", "4"),
    # revision 2: the hysteresis resistor at the comparator's input (it stood at J1, 70 mm away), the
    # lick modulation's resistor at the module and its clamp and pull-down at J10, WITNESS's pull-up at
    # the recorder's header, and the test pads: PD_TIA at U8's output, never on its input nodes
    "R42": ("U9", "3"), "R41": ("U9", "3"),
    "R69": ("U1", "I5"), "D15": ("J10", "4"), "R70": ("J10", "4"), "R71": ("J1", "16"),
    "TP5": ("U8", "1"), "TP3": ("U6", "2"), "TP4": ("U6", "3"),
    # the fibre sheet (R84): each receiver's 100 nF at its VCC pin (contract s2.2: leads
    # <= 20 mm), the LED's resistor, FET and capacitors at the transmitter, R32 (the gate's
    # 47 kOhm, R81) at the FET's gate, the pull-ups at each DATA pin, the MCP2221A's parts at
    # their pins and the Rd pair at J14's CC pins (CC2's fixed in the board's corner, Task 7)
    FIB["WIT_RX_C"]: (FIB["WIT_RX"], "2"), FIB["STAT_RX_C"]: (FIB["STAT_RX"], "2"),
    FIB["TX_C_BULK"]: (FIB["TX_R"], "1"),
    FIB["WIT_RX_PU"]: (FIB["WIT_RX"], "6"), FIB["STAT_BUF_C"]: (FIB["STAT_BUF"], "5"),
    FIB["TP_+5V_FIB"]: (FIB["REG5_COUT"], "1"),
    FIB["STOP_C_HF"]: (FIB["STOP_R"], "1"), FIB["STOP_C_BULK"]: (FIB["STOP_R"], "1"),
    FIB["STOP_AWAKE_PD"]: (FIB["STOP_AND"], "1"),
    FIB["STOP_TXD_PU"]: (FIB["STOP_AND"], "6"),
}
COURTYARD_GAP = 0.15
FIELDS = ("MPN", "Manufacturer", "BOM Comments")   # carried onto each footprint (parity)


# =============================================================================================
# The netlist
# =============================================================================================
def _sexpr_blocks(text: str, tag: str) -> list[str]:
    out, i = [], 0
    pat = re.compile(r"\(" + tag + r"\b")
    while True:
        m = pat.search(text, i)
        if not m:
            return out
        b = _find_balanced(text, m.start())
        out.append(b)
        i = m.start() + len(b)


def load_netlist(path: Path = NET_PATH) -> tuple[dict[str, dict], dict[str, dict[str, str]]]:
    """(components, pin nets) from KiCad's exported netlist."""
    text = path.read_text()
    comps: dict[str, dict] = {}
    comp_sec = _find_balanced(text, text.index("(components"))
    for blk in _sexpr_blocks(comp_sec[1:], "comp"):
        ref = re.search(r'\(ref "([^"]+)"\)', blk).group(1)
        names = re.search(r'\(sheetpath\s*\(names "([^"]+)"\)\s*\(tstamps "([^"]+)"\)', blk)
        stamp = re.search(r'\n\t\t\t\(tstamps "([0-9a-f-]{36})"\)', blk).group(1)
        comps[ref] = {
            "value": re.search(r'\(value "([^"]*)"\)', blk).group(1),
            "lib_id": re.search(r'\(footprint "([^"]*)"\)', blk).group(1),
            "sheetname": names.group(1),
            "sheetfile": re.search(r'\(name "Sheetfile"\)\s*\(value "([^"]+)"\)', blk).group(1),
            "path": names.group(2) + stamp,
            "dnp": '(name "dnp")' in blk,
            "fields": {k: re.search(r'\(name "' + k + r'"\)\s*\(value "([^"]*)"\)', blk).group(1)
                       for k in FIELDS},
        }
    pin_nets: dict[str, dict[str, str]] = {r: {} for r in comps}
    nets_sec = _find_balanced(text, text.index("(nets"))
    for blk in _sexpr_blocks(nets_sec[1:], "net"):
        name = re.search(r'\(name "([^"]*)"\)', blk).group(1)
        for nd in _sexpr_blocks(blk, "node"):
            ref = re.search(r'\(ref "([^"]+)"\)', nd).group(1)
            pin = re.search(r'\(pin "([^"]+)"\)', nd).group(1)
            assert pin not in pin_nets[ref], f"{ref}.{pin} on two nets"
            pin_nets[ref][pin] = name
    return comps, pin_nets


# =============================================================================================
# Footprint geometry
# =============================================================================================
_GEOM: dict[str, dict] = {}


def geom(lib_id: str) -> dict:
    """Courtyard box and pads (number, x, y, half-w, half-h) of a library footprint. A
    footprint with no courtyard (the net tie) gets its pads' extent."""
    if lib_id not in _GEOM:
        lib, mod = lib_id.split(":", 1)
        pads = []
        for child in _split_children(extract_footprint(lib, mod)):
            if _child_tag(child) != "pad":
                continue
            num = re.match(r'\(pad "([^"]*)"', child).group(1)
            x, y, ang = _child_at(child)
            w, h = (float(v) for v in re.search(r"\(size (-?[\d.]+) (-?[\d.]+)\)", child).groups())
            if ang % 180 == 90:
                w, h = h, w
            pads.append((num, x, y, w / 2, h / 2))
        box = footprint_courtyard_bbox(lib, mod)
        if box is None:
            box = (min(p[1] - p[3] for p in pads) - 0.1, min(p[2] - p[4] for p in pads) - 0.1,
                   max(p[1] + p[3] for p in pads) + 0.1, max(p[2] + p[4] for p in pads) + 0.1)
        _GEOM[lib_id] = {"pads": pads, "box": box,
                         "th": bool(re.search(r'\(pad "[^"]*" (np_)?thru_hole',
                                              extract_footprint(lib, mod)))}
    return _GEOM[lib_id]


def placed_box(lib_id: str, x: float, y: float, rot: float, flip: bool = False):
    b = geom(lib_id)["box"]
    ys = (b[1], b[3]) if not flip else (-b[3], -b[1])
    pts = [place_point(x, y, rot, cx, cy) for cx in (b[0], b[2]) for cy in ys]
    return (min(p[0] for p in pts), min(p[1] for p in pts),
            max(p[0] for p in pts), max(p[1] for p in pts))


def placed_pads(lib_id: str, x: float, y: float, rot: float, flip: bool = False):
    out = {}
    for num, lx, ly, hw, hh in geom(lib_id)["pads"]:
        px, py = place_point(x, y, rot, lx, -ly if flip else ly)
        if rot % 180 == 90:
            hw, hh = hh, hw
        out.setdefault(num, []).append((px, py, hw, hh))
    return out


def screw_hits(ref: str, pads: dict) -> list[tuple[str, str, float]]:
    """Pads whose copper is within SCREW_CLEAR_MM of a screw's centre: (pad, hole, distance)."""
    if ref.startswith("H") and ref[1:].isdigit():
        return []
    out = []
    for h, (hx, hy) in SCREWS.items():
        for num, ps in pads.items():
            for px, py, hw, hh in ps:
                d = math.hypot(max(abs(px - hx) - hw, 0), max(abs(py - hy) - hh, 0))
                if d < SCREW_CLEAR_MM:
                    out.append((num, h, d))
    return sorted(out, key=lambda x: x[2])


def _overlap(a, b, gap: float) -> bool:
    return not (a[2] + gap <= b[0] or b[2] + gap <= a[0] or a[3] + gap <= b[1] or b[3] + gap <= a[1])


# =============================================================================================
# The placer
# =============================================================================================
class Placer:
    def __init__(self, comps, pin_nets):
        self.comps, self.pin_nets = comps, pin_nets
        self.at: dict[str, tuple[float, float, float]] = {}
        self.boxes: dict[str, tuple] = {}            # top-side keep-clear boxes
        self.bottom: dict[str, tuple] = {}
        self.pads: dict[str, dict] = {}
        self.camera: set[str] = set()

    def is_camera(self, ref: str) -> bool:
        nets = {n for n in self.pin_nets.get(ref, {}).values()
                if not n.startswith("unconnected-")}
        return bool(nets) and nets <= set(CAMERA_NETS)

    def put(self, ref: str, x: float, y: float, rot: float, lib_id: str | None = None,
            flip: bool = False) -> None:
        lib_id = lib_id or self.comps[ref]["lib_id"]
        box = placed_box(lib_id, x, y, rot, flip)
        pads = placed_pads(lib_id, x, y, rot, flip)
        if flip:
            # Only its pads are on the top side; the socket body is underneath.
            allp = [p for v in pads.values() for p in v]
            top = (min(p[0] - p[2] for p in allp) - 0.25, min(p[1] - p[3] for p in allp) - 0.25,
                   max(p[0] + p[2] for p in allp) + 0.25, max(p[1] + p[3] for p in allp) + 0.25)
            self.bottom[ref] = box
            box = top
        if ref in JACKS:
            box = (x - JACK_ROOM_MM, y - JACK_ROOM_MM, x + JACK_ROOM_MM, y + JACK_ROOM_MM)
        if ref in ROOMS:
            h = ROOMS[ref][0]
            box = (x - h, y - h, x + h, y + h)
        hit = [r for r, b in self.boxes.items() if _overlap(box, b, 0.0)
               and ref not in ROOMS.get(r, (0, ()))[1] and r not in ROOMS.get(ref, (0, ()))[1]]
        assert not hit, f"{ref} at ({x}, {y}, {rot}) overlaps {hit}"
        bad = screw_hits(ref, pads)
        assert not bad, f"{ref} at ({x}, {y}, {rot}): pad {bad[0][0]} is {bad[0][2]:.2f} mm from {bad[0][1]}"
        if geom(lib_id)["th"] and not flip:
            for v in pads.values():
                for px, py, _, _ in v:
                    cx0, cy0, cx1, cy1 = COOLER_ZONE
                    assert not (cx0 < px < cx1 and cy0 < py < cy1), (
                        f"{ref}: a through-hole pad over the Active Cooler")
        self.at[ref] = (x, y, rot)
        self.boxes[ref] = box
        self.pads[ref] = pads
        if ref in self.comps and self.is_camera(ref):
            self.camera.add(ref)

    def pad(self, ref: str, num: str) -> tuple[float, float]:
        (p,) = self.pads[ref][num]
        return p[0], p[1]

    def fits(self, ref: str, lib_id: str, x: float, y: float, rot: float) -> tuple | None:
        box = placed_box(lib_id, x, y, rot)
        x0, y0, x1, y1 = OUTLINE
        if box[0] < x0 + 0.5 or box[1] < y0 + 0.5 or box[2] > x1 - 0.5 or box[3] > y1 - 0.5:
            return None
        if screw_hits(ref, placed_pads(lib_id, x, y, rot)):
            return None
        cam = self.is_camera(ref)
        for r, b in self.boxes.items():
            gap = COURTYARD_GAP
            # the barrier is between copper: not to U11 (it spans it), the spark gaps (R50)
            # or a mounting hole (an NPTH, no copper)
            if r not in ("U11",) and not r.startswith(("SG", "H")) and (r in self.camera) != cam:
                gap = CAMERA_BARRIER_MM
            if _overlap(box, b, gap):
                return None
        return box

    def near(self, ref: str, tx: float, ty: float, step: float = 0.25, rmax: float = 40.0):
        lib_id = self.comps[ref]["lib_id"]
        k = 0
        while k * step <= rmax:
            ring = self._ring(k)
            best = None
            for dx, dy in ring:
                x, y = round(tx + dx * step, 3), round(ty + dy * step, 3)
                for rot in (0, 90):
                    if self.fits(ref, lib_id, x, y, rot):
                        d = math.hypot(dx, dy)
                        if best is None or d < best[0]:
                            best = (d, x, y, rot)
            if best:
                self.put(ref, best[1], best[2], best[3])
                return
            k += 1
        raise AssertionError(f"no room for {ref} within {rmax} mm of ({tx}, {ty})")

    @staticmethod
    def _ring(k: int) -> list[tuple[int, int]]:
        if k == 0:
            return [(0, 0)]
        pts = []
        for i in range(-k, k + 1):
            pts += [(i, -k), (i, k)]
        for j in range(-k + 1, k):
            pts += [(-k, j), (k, j)]
        return pts

    def owner_target(self, ref: str) -> tuple[float, float]:
        """The pad this part serves: the nearest placed pad sharing a signal net, the MCU's
        pad for the code-bus resistors (33 Ohm at the MCU end, review.md s3)."""
        mine = self.pin_nets[ref]
        best = None
        for pin, net in mine.items():
            if net in POWER_NETS or net.startswith("unconnected-"):
                continue
            for other, nets in self.pin_nets.items():
                if other == ref or other not in self.at:
                    continue
                for opin, onet in nets.items():
                    if onet != net:
                        continue
                    score = 0 if other == "U1" else 1
                    p = self.pad(other, opin) if len(self.pads[other][opin]) == 1 else \
                        self.pads[other][opin][0][:2]
                    if best is None or score < best[0]:
                        best = (score, p)
        assert best, f"{ref}: no placed part shares a signal net"
        return best[1]


def check_fibre_refs(comps) -> None:
    """Every fibre role resolves to a part of the fibre sheet in this netlist, with the
    footprint the placement assumes for the ports."""
    for role, ref in ((role, r) for role, v in FIB.items() for r in (v if isinstance(v, list) else [v])):
        assert ref in comps and comps[ref]["sheetfile"].endswith("fibre.kicad_sch"), (role, ref)
    assert comps[FIB["TX"]]["lib_id"] == "wl-xarcade:HFBR_ST_Tx"
    assert comps[FIB["WIT_RX"]]["lib_id"] == comps[FIB["STAT_RX"]]["lib_id"] == "wl-xarcade:HFBR_ST_Rx"
    assert comps[FIB["JUSB_STAT"]]["lib_id"] == comps["J2"]["lib_id"]


def place_all(comps, pin_nets) -> Placer:
    check_fibre_refs(comps)
    assert comps["J5"]["lib_id"] == J5_LIB, "PORT_Y0 is read from J5's footprint"
    pl = Placer(comps, pin_nets)
    for (x, y) in PI_HOLES + EXTRA_HOLES:
        ref = f"H{len([r for r in pl.at if r.startswith('H')]) + 1}"
        pl.put(ref, x, y, 0, lib_id=HOLE_FP)
    # R66: the compression support's hole, its clear circle reserved as a box
    sx, sy = SUPPORT_AT
    pl.put("H7", sx, sy, 0, lib_id=HOLE_FP)
    pl.boxes["H7"] = (sx - SUPPORT_CLEAR_MM, sy - SUPPORT_CLEAR_MM,
                      sx + SUPPORT_CLEAR_MM, sy + SUPPORT_CLEAR_MM)
    # R84: the reward and witness ports' posts (the status port's is H6, above), then the
    # bottom row's (fix round 1)
    for k, (x, y) in enumerate(PORT_POSTS[:2] + ROW_POSTS):
        pl.put(f"H{8 + k}", x, y, 0, lib_id=HOLE_FP)
    pl.put("H14", *STOP_POST, 0, lib_id=HOLE_FP)
    pl.put("J1", *J1_AT, flip=True)
    for ref, (x, y) in FIDUCIALS.items():
        pl.put(ref, x, y, 0, lib_id=FID_FP)
    for ref, (x, y, rot) in FIXED.items():
        pl.put(ref, x, y, rot)
    for ref, (_net, x, y, rot) in SPARK_GAPS.items():
        pl.put(ref, x, y, rot, lib_id="wl-xarcade:SparkGap_0.2mm")
        pl.camera.discard(ref)
    for ref, (owner, pin) in NEAR.items():
        pl.near(ref, *pl.pad(owner, pin))

    def key(r):
        m = re.match(r"([A-Z]+)(\d+)", r)
        return (m.group(1), int(m.group(2)))
    todo = sorted((r for r in comps if r not in pl.at), key=key)
    while todo:
        later = []
        for ref in todo:
            try:
                tgt = pl.owner_target(ref)
            except AssertionError:
                later.append(ref)
                continue
            pl.near(ref, *tgt)
        assert len(later) < len(todo), f"nothing to place beside: {later}"
        todo = later
    for ref in ROUTING_MOVES:
        del pl.boxes[ref]
    for ref, (x, y, rot) in ROUTING_MOVES.items():
        lib_id = comps[ref]["lib_id"]
        assert pl.fits(ref, lib_id, x, y, rot), f"{ref}: the routing move to ({x}, {y}) is not free"
        pl.put(ref, x, y, rot)
    return pl


# =============================================================================================
# The board
# =============================================================================================
_FLIP_LAYER = {"F": "B", "B": "F"}


def flip_footprint(block: str, fx: float, fy: float) -> str:
    """Turn a footprint Board.place() wrote on F.Cu into the same part on B.Cu, the way
    pcbnew stores a flipped footprint (checked against KiCad's RaspberryPi-HAT template):
    every child's local y negated, F.* layers to B.*, and mirrored text. The pads' angles
    are unchanged here because every pad of the socket is at 0 degrees in the library
    (asserted). `kicad-cli pcb drc`'s lib_footprint_mismatch check compares the result with
    the library part and finds no difference (tests/test_placement.py)."""
    assert not re.search(r'\(pad "[^"]*" \w+ \w+\s*\(at -?[\d.]+ -?[\d.]+ (?!270\))', block), (
        "flip_footprint handles only pads at 0 degrees in the library")
    head, rest = block.split("\n", 1)
    # negate local y everywhere below the footprint's own (at ...)
    at_end = rest.index("\n", rest.index("\t\t(at "))
    top, body = rest[:at_end], rest[at_end:]

    def neg(m):
        y = -float(m.group(3))
        ys = f"{y:.6f}".rstrip("0").rstrip(".")
        ys = "0" if ys in ("-0", "") else ys
        return f"({m.group(1)} {m.group(2)} {ys}{m.group(4)}"
    body = re.sub(r"\((at|start|end|center|mid|xy) (-?[\d.]+) (-?[\d.]+)([ )])", neg, body)
    body = re.sub(r'"([FB])\.(SilkS|Fab|CrtYd|Mask|Paste|Cu|Adhes)"',
                  lambda m: f'"{_FLIP_LAYER[m.group(1)]}.{m.group(2)}"', body)
    body = _mirror_effects(body)
    assert "(pad " in body
    return head + "\n" + top + body


def _mirror_effects(text: str) -> str:
    """Add (justify mirror) to every (effects ...) block, as pcbnew writes back-side text."""
    out, i = [], 0
    while True:
        k = text.find("(effects", i)
        if k < 0:
            return "".join(out) + text[i:]
        blk = _find_balanced(text, k)
        if "mirror" not in blk:
            blk = blk[:-1] + " (justify mirror))"
        out += [text[i:k], blk]
        i = k + len(_find_balanced(text, k))


def add_fields(block: str, fields: dict[str, str], bom: bool) -> str:
    """The symbol's MPN, Manufacturer and BOM Comments as hidden footprint properties (KiCad's
    parity check asks for them), and a net tie's exclude_from_bom, as its symbol has."""
    props = "".join(
        f'\n\t\t(property "{k}" "{_q(v)}"\n\t\t\t(at 0 0 0)\n\t\t\t(layer "F.Fab")\n'
        f'\t\t\t(hide yes)\n\t\t\t(effects (font (size 1 1) (thickness 0.15)))\n\t\t)'
        for k, v in fields.items())
    k = block.index('\t\t(property "Description"')
    end = k + len(_find_balanced(block, k + 2)) + 2
    block = block[:end] + props + block[end:]
    if not bom:
        block = re.sub(r"\(attr ([^)]*)\)", lambda m: f"(attr {m.group(1)} exclude_from_bom)"
                       if "exclude_from_bom" not in m.group(1) else m.group(0), block, count=1)
    return block


def zones_to_board(block: str, x: float, y: float) -> str:
    """A footprint's rule area as pcbnew writes it in a placed (unturned) footprint: its outline in
    board coordinates, unlike everything else in the footprint, the board's own copper layers for
    `*.Cu`, and an id. Checked against a board pcbnew saved; DRC's lib_footprint_mismatch, which
    compares with the library, holds it."""
    k = block.index("(zone")
    z = _find_balanced(block, k)
    new = re.sub(r"\(xy (-?[\d.]+) (-?[\d.]+)\)",
                 lambda m: f"(xy {float(m.group(1)) + x:.4f} {float(m.group(2)) + y:.4f})", z)
    new = new.replace('(layers "*.Cu")', '(layers "F.Cu" "B.Cu" "In1.Cu" "In2.Cu")'
                      f'\n\t\t(uuid "{uid()}")')
    assert new != z and "uuid" in new
    return block[:k] + new + block[k + len(z):]


def _q(v: str) -> str:
    return v.replace("\\", "\\\\").replace('"', '\\"')


def ref_to_fab(block: str) -> str:
    """Put the Reference text on F.Fab (B.Fab for a flipped part): a 0603-dense board's
    references printed in silk land on the neighbours' pads. Connectors get a silk label
    from the generator instead (LABELS)."""
    return re.sub(r'(\(property "Reference" "[^"]+"\n\t\t\t\(at [^)]*\)\n\t\t\t\(layer ")([FB])\.SilkS"',
                  r'\1\2.Fab"', block)


# Silkscreen: what each off-board conductor is (review K6: 12 V and camera labelled), as (text,
# connector, x, y, turn, size in mm). The 12 V, light and load-cell terminals are look-alike
# blocks side by side, so a label under a part is a wrong-plug risk: each one is clear of every
# part, pad, hole, mask opening and other silk, and clearly nearest to its own connector
# (tests/test_routing.py measures both on the routed board). None is under PCBWay's smallest
# legend, characters 0.8 mm high with a 0.15 mm line
# (https://www.pcbway.com/capabilities.html, read 2026-12-12). R84 moved LIGHT (the reward port
# stands where it was), USB and the bottom row's labels with their connectors, retired DOSE and
# WITNESS with J6 and J7, and added STATUS for J14; the fibre ports' names belong on the box
# wall, which covers them (floorplan.md s8). Task 7 moved LIGHT, PHOTODIODE, MASS, BARCODE, SWD
# and LOAD CELL off what the fibre revision's parts and routing put under them (LIGHT, PHOTODIODE
# and LOAD CELL at PCBWay's 0.8 mm, the largest that fits clear). The final review moved MASS
# 0.4 mm right, off a via wl-pcbr set (wl-pcbr does not see the labels).
# Moving a label does not make the route files stale (route_carrier.without_silk_text). But
# route's fix_vias moves a via out from under a label (STATUS's, Task 7), so after moving one,
# re-run `route_carrier.py route --ses hardware/carrier/routes/freerouting.ses --seed N` (the
# committed session, N the route file's item_order_seed; see route_carrier.routing_text).
LABELS = [
    ("12V IN", "J4", 89.5, 128.7, 0, 1.0), ("CAMERA", "J11", 143.2 + ROW_SHIFT, 152.7 + DY, 0, 1.0),
    ("LIGHT", "J5", 88.65, 141.785, 0, 0.8),
    ("PHOTODIODE", "J9", 154.25 + ROW_SHIFT, 152.5 + DY, 90, 0.8),
    ("FRONT MODULE", "J10", 128.5 + ROW_SHIFT, 151.9 + DY, 90, 1.0),
    ("USB", "J2", 99.6, 196.7, 0, 0.8), ("MASS", "J12", 115.05, 75.95, 90, 1.0),
    # R79's USB-C (R84), 0.8 mm text (PCBWay's smallest legend) in the board's corner. It said
    # STATUS until revision 2, when that name went to its fibre port, U18; this one carries both
    # of the pump's lines to the kiosk PC
    ("PUMP", FIB["JUSB_STAT"], 78.6, 203.05, 0, 0.8),
    # (PUMP USB is too long for the corner.) Revision 2: the four fibre ports, each at its own port's body, and the two buttons
    ("STOP", FIB["STOP_TX"], 82.0, 118.0, 0, 1.0), ("REWARD", FIB["TX"], 91.95, 162.9, 0, 0.8),
    ("READY LIGHT", FIB["WIT_RX"], 94.1, 178.4, 0, 0.8),
    ("STATUS", FIB["STAT_RX"], 92.6, 187.64, 0, 0.8),
    ("BOOTSEL", "SW1", 106.4, 122.3, 0, 1.0), ("RUN", "SW2", 108.2, 130.0, 0, 1.0),
    ("BARCODE", "J8", 157.75, 89.4, 90, 1.0), ("SWD", "J3", 110.0, 95.0, 0, 1.0),
]

# The board's name and revision (the bridge's `board_rev`, 1), and which pin is which on the
# three terminal blocks a person wires: one line each, centred on KEY_AT, 1.7 mm apart. They
# stand in clear board, not at the pins: the parts beside J4, J5 and J13 leave no room for a mark
# at every one. KiCad's footprint prints a triangle at pin 1 of each block.
# tests/test_routing.py checks the pins against the netlist, and the room round each line.
KEY_AT = (141.0, 121.6)
KEY = [
    "WL-XARCADE CARRIER REV 2",
    "12V IN: 1 +12V, 2 GND",
    "LIGHT: 1 +12V, 2 RED, 3 AMBER, 4 GREEN",
    "FRONT MODULE: 3 +5V, 4 MOD, 5 LICK, 7 + 8 GND",
    "FRONT MODULE: 1 + 2 + 6 UNUSED",
    "CAMERA: 1 +, 2 -",
    "PHOTODIODE: 1 SHIELD, 2 K, 3 A",
    "SWD: 1 SWCLK, 2 GND, 3 SWDIO",
]


# Revision 2: each part's name on the top side, where one fits: {ref: [x, y, turn]}, by fit_refs.py from
# the routed board. Like the labels, they make no route stale.
REF_SILK = json.loads((OUT / "ref_silk.json").read_text()) if (OUT / "ref_silk.json").exists() else {}


# The solder mask's openings (ruling R140). PCBWay's capabilities page (read 2026-12-26): an opening 2 mil wider than its pad on each side
# in normal quality, 1.5 in medium, 1 in high; a web of mask of 4 mil (0.1016 mm) between two openings. So 0.05 mm, and less at the
# parts whose pads stand 0.2 mm apart or closer, that each web keeps 4 mil. CP2105 (U19, Rev. 1.2 p.11): at least 0.06 mm all
# round; its centre pad, 0.2 mm from the others, gets what the web leaves. The TPD2E2U06 (U2, U20; 0.07 at most) has pads 0.15 mm apart.
MASK_MM = 0.05
MASK_OWN = [("J2", None, 0.045), (FIB["JUSB_STAT"], None, 0.045), ("U15", None, 0.045), ("U2", None, 0.024),
            (FIB["USB_STAT_ESD"], None, 0.024), ("U19", None, 0.06), ("U19", "25", 0.038)]


class MaskedBoard(Board):
    """The vendored Board with mask openings MASK_MM wider than their pads; a footprint's or a rule's own value outranks it (R140)."""

    def render(self) -> str:
        text = super().render()
        assert text.count("(pad_to_mask_clearance 0)") == 1
        return text.replace("(pad_to_mask_clearance 0)", f"(pad_to_mask_clearance {MASK_MM:g})")


def build(net_path: Path = NET_PATH):
    seed_uuids("carrier")
    comps, pin_nets = load_netlist(net_path)
    pl = place_all(comps, pin_nets)

    x0, y0, x1, y1 = OUTLINE
    b = MaskedBoard(project="carrier", width=x1 - x0, height=y1 - y0,
                    sch_filename="carrier.kicad_sch", copper_layers=4, stackup=STACKUP,
                    silk_stroke_min=0.15)
    b.edge_rect(x0, y0, x1, y1)

    def key(r):
        m = re.match(r"([A-Z]+)(\d+)", r)
        return (m.group(1), int(m.group(2)))
    for ref in sorted(pl.at, key=key):
        x, y, rot = pl.at[ref]
        if ref.startswith("H") and ref not in comps:
            b.place(*HOLE_FP.split(":", 1), ref, "M2.5", x, y, rot=rot, board_only=True,
                    ref_angle=0)
            b.footprints_text[-1] = zones_to_board(ref_to_fab(b.footprints_text[-1]), x, y)
            continue
        if ref in FIDUCIALS:
            b.place(*FID_FP.split(":", 1), ref, "Fiducial", x, y, board_only=True, ref_angle=0)
            b.footprints_text[-1] = ref_to_fab(b.footprints_text[-1])
            continue
        if ref in SPARK_GAPS:
            net = SPARK_GAPS[ref][0]
            b.place("wl-xarcade", "SparkGap_0.2mm", ref, "SparkGap_0.2mm", x, y, rot=rot,
                    pad_nets={"1": net, "2": "GND"}, board_only=True, ref_angle=0)
            b.footprints_text[-1] = ref_to_fab(b.footprints_text[-1])
            continue
        c = comps[ref]
        lib, mod = c["lib_id"].split(":", 1)
        flip = ref == "J1"
        b.place(lib, mod, ref, c["value"], x, y, rot=rot, pad_nets=pin_nets[ref],
                layer="B.Cu" if flip else "F.Cu", ref_angle=0, sch_path=c["path"],
                sheetname=c["sheetname"], sheetfile=c["sheetfile"], dnp=c["dnp"])
        fp = add_fields(b.footprints_text[-1], c["fields"], bom=not re.fullmatch(r"TP\d+", ref))
        if flip:
            fp = flip_footprint(fp, x, y)
        b.footprints_text[-1] = ref_to_fab(fp)

    # R66: no track, via or pour under the support, on either outer layer: a 16-gon whose
    # inscribed circle is SUPPORT_CLEAR_MM
    n, (sx, sy) = 16, SUPPORT_AT
    rr = SUPPORT_CLEAR_MM / math.cos(math.pi / n) + 0.01
    b.keepout_poly([(round(sx + rr * math.cos(2 * math.pi * k / n), 4),
                     round(sy + rr * math.sin(2 * math.pi * k / n), 4)) for k in range(n)],
                   name="BNC row support (R66): bare both sides", layers=("F.Cu", "B.Cu"))
    for text, _ref, tx, ty, turn, size in LABELS:
        b.silk_text(text, tx, ty, size=size)
        if turn:     # kicad_pcb.silk_text (wl-sync's) writes upright text only
            at = f"(at {tx} {ty} 0)"
            assert b.graphics_text[-1].count(at) == 1
            b.graphics_text[-1] = b.graphics_text[-1].replace(at, f"(at {tx} {ty} {turn})")
    # the HAT frame and the tail keep-out zone, on a drawing layer, for whoever reads the board
    b.drawing_rect(PI_X0, PI_Y0, PI_X0 + 85, PI_Y0 + 56, layer="Cmts.User")
    b.drawing_rect(*COOLER_ZONE, layer="Cmts.User")
    b.silk_text("HAT frame (a Pi 5's 85 x 56); zone: no THT tails (floorplan.md s2)",
                132.5, 110.0, size=1.0, layer="Cmts.User")
    # the CM5 IO Board below (R65): its outline, and every top-side part under the carrier,
    # from RP-008099-DD-1 (cm5io.py). No through-hole tail within 1 mm of one (floorplan s3)
    io = (*io_point(cm5io.OUTLINE[:2]), *io_point(cm5io.OUTLINE[2:]))
    b.drawing_rect(*io, layer="Dwgs.User")
    for ref, (_value, side, box) in sorted(cm5io.PARTS.items()):
        bx = (*io_point(box[:2]), *io_point(box[2:]))
        if side != "F" or bx[2] < x0 or bx[0] > x1 or bx[3] < y0 or bx[1] > y1:
            continue
        b.drawing_rect(*bx, layer="Dwgs.User", width=0.1)
    b.silk_text("CM5 IO Board below (RP-008099-DD-1): its parts under the carrier "
                "(floorplan.md s2, s3)", 132.5, 67.5, size=1.0, layer="Dwgs.User")
    for k, text in enumerate(KEY):      # last, so the ids of all the above stay as they were
        b.silk_text(text, KEY_AT[0], round(KEY_AT[1] + 1.7 * (k - (len(KEY) - 1) / 2), 3), size=1.0)
    for ref, (tx, ty, turn, *net) in REF_SILK.items():  # the parts' names, where fit_refs.py found room
        b.silk_text(" ".join([ref, *net]), tx, ty, size=0.8)
        at = f"(at {tx} {ty} 0)"
        assert ref in pl.at and b.graphics_text[-1].count(at) == 1
        b.graphics_text[-1] = b.graphics_text[-1].replace(at, f"(at {tx} {ty} {turn})")
    return b, pl


def rules_text() -> str:
    """carrier.kicad_dru. In a KiCad rules file a later rule outranks an earlier one."""
    cam = " || ".join(f"A.NetName == '{n}'" for n in CAMERA_NETS)
    not_cam = " && ".join(f"B.NetName != '{n}'" for n in CAMERA_NETS)
    not_cam += " && B.NetName != '' && B.NetName != 'unconnected-*'"
    sg_cond = " || ".join(f"(A.memberOfFootprint('{sg}') && B.memberOfFootprint('{sg}'))"
                          for sg in SPARK_GAPS)

    def within(*refs):     # both items in one of these footprints
        return " || ".join(f"(A.memberOfFootprint('{r}') && B.memberOfFootprint('{r}'))"
                           for r in refs)
    sot553 = within("U2", FIB["USB_STAT_ESD"])       # R79: the status USB-C's TPD2E2U06 too
    usb4105 = within("J2", FIB["JUSB_STAT"])         # and its USB4105
    mask = "\n".join(f"""(rule "mask_{ref}{'_' + pad if pad else ''}"
	(constraint solder_mask_expansion (opt {grow}mm))
	(condition "A.memberOfFootprint('{ref}'){f" && A.Pad_Number == '{pad}'" if pad else ''}"))""" for ref, pad, grow in MASK_OWN)
    return f"""(version 1)

# Generated by hardware/gen/gen_carrier_pcb.py; hardware/carrier/floorplan.md explains each rule.

# PCBWay: copper >= 0.3 mm from the board edge.
(rule "pcbway_edge"
	(constraint edge_clearance (min 0.3mm)))

# The camera input is isolated (ruling R26): its copper keeps {CAMERA_BARRIER_MM} mm from every
# other net, about ten times the spark gaps, so a common-mode strike fires at a gap.
(rule "camera_barrier"
	(constraint clearance (min {CAMERA_BARRIER_MM}mm))
	(condition "({cam}) && {not_cam}"))

# ...except across each spark gap (R50), 0.2 mm to GND by design: both items in the same
# gap footprint, and nothing else.
(rule "camera_spark_gap"
	(constraint clearance (min 0.15mm))
	(condition "{sg_cond}"))

# Stock footprints whose own geometry is finer than the board default, and inside PCBWay's
# four-layer minimums (0.09 mm spacing): the SOT-553 at 0.5 mm pitch, and the USB4105's
# shell pads beside its locating holes (GCT's land pattern).
(rule "sot553_pitch"
	(constraint clearance (min 0.125mm))
	(condition "{sot553}"))
(rule "usb4105_shell"
	(constraint hole_clearance (min 0.19mm))
	(condition "{usb4105}"))

# K11, ruling R31: MISO flight time <= 10 ns. 150 mm is under 1.1 ns at 7 ps/mm.
(rule "adc_miso_length"
	(constraint length (max 150mm))
	(condition "A.NetName == 'ADC_MISO'"))

# The 8.192 MHz clock from the CDC6C's unterminated 50 Ohm output: keep it short.
(rule "adc_clk_length"
	(constraint length (max 15mm))
	(condition "A.NetName == 'ADC_CLK'"))

# The 12 V input and the light's sinks carry up to 0.5 A; revision 2 adds the two transmitters'
# supplies and loops.
(rule "power_width"
	(constraint track_width (min 0.5mm))
	(condition "A.NetName == '+12V' || A.NetName == 'VIN_12V_RAW' || A.NetName == 'VIN_12V_FUSED' || A.NetName == '+5V' || A.NetName == 'LIGHT_R_SINK' || A.NetName == 'LIGHT_G_SINK' || A.NetName == 'LIGHT_A_SINK' || A.NetName == '+5V_FIB' || A.NetName == 'FIB_LED_*' || A.NetName == '+5V_USB' || A.NetName == 'STOP_LED_*'"))

# Thermal reliefs for the 0603 parts (revision 2): the outer GND pours meet every other pad solid,
# and a 0603 with one pad in a pour stands up in the oven or solders badly.
(rule "relief_0603"
	(constraint zone_connection thermal_reliefs)
	(condition "A.Type == 'Pad' && A.Pad_Type == 'SMD' && (A.memberOfFootprint('Resistor_SMD:R_0603*') || A.memberOfFootprint('Capacitor_SMD:C_0603*'))"))

# No via in an SMD pad, and 0.2 mm from a via's copper to every SMD pad, its own net's
# included, but for the ground vias in U19's centre pad (R141): a solder-mask web between the pad's opening and the tented via (wl-sync's rule
# N-16, hardware/breakout/constraints.md; physical_clearance holds within a net).
(rule "via_clear_of_smd_pads"
	(constraint physical_clearance (min 0.2mm))
	(condition "A.Type == 'Via' && B.Type == 'Pad' && B.Pad_Type == 'SMD' && !(B.memberOfFootprint('U19') && (B.Pad_Number == '25' || B.Pad_Number == ''))"))

# One bridge from the reward's gate line to a net that is or can be high, or from its LED's cathode to one that is low, may light the
# reward (R141): 1 mm, pours, tracks, vias and pads. GND may come near DOSE_5V: it holds it down.
(rule "reward_gate"
	(constraint clearance (min 1mm))
	(condition "A.NetName == 'DOSE_5V' && B.NetName != 'DOSE_5V' && B.NetName != 'GND' && B.NetName != '' && (B.NetName != 'unconnected-*' || B.NetName == 'unconnected-(J1-3V3*')"))
(rule "reward_cathode"
	(constraint clearance (min 1mm))
	(condition "A.NetName == 'FIB_LED_K' && B.NetName != 'FIB_LED_K' && B.NetName != 'FIB_LED_A' && B.NetName != '' && B.NetName != 'unconnected-*'"))
# ...except between the pins of one part, which the part sets,
(rule "reward_one_part"
	(constraint clearance (min 0.3mm))
	(condition "A.Type == 'Pad' && B.Type == 'Pad' && ({within("Q4", "U4", "U5", FIB["TX"])}) && (A.NetName == 'DOSE_5V' || A.NetName == 'FIB_LED_K')"))
# ...beside the recorder's header, where it has to pass between R71, J1's pins 16 to 18, STROBE's line and CODE11's via,
(rule "reward_at_r71"
	(constraint clearance (min 0.5mm))
	(condition "A.NetName == 'DOSE_5V' && A.intersectsArea('reward gap at R71') && B.intersectsArea('reward gap at R71') && B.NetName != 'GND'"))
# ...and between two rows of the header's pads: they leave 0.84 mm, and the line takes 0.2.
(rule "reward_at_j1"
	(constraint clearance (min 0.3mm))
	(condition "A.NetName == 'DOSE_5V' && A.intersectsArea('reward gap at J1') && B.intersectsArea('reward gap at J1') && B.NetName != 'GND'"))

# The parts whose mask openings are not the board's {MASK_MM} mm wider than their pads (gen_carrier_pcb.MASK_OWN, ruling R140).
{mask}
"""


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if PCB_PATH.exists() and "--force" not in argv:
        routed = len(re.findall(r"^\t\((segment|via|arc)\b", PCB_PATH.read_text(), re.M))
        if routed:
            print(f"error: {PCB_PATH} has {routed} routed items; regenerating discards them. "
                  f"Pass --force to do it anyway.")
            return 1
    b, pl = build()
    PCB_PATH.write_text(b.render())
    DRU_PATH.write_text(rules_text())
    print(f"wrote {PCB_PATH} ({len(b.footprints_text)} footprints, {len(b.net_codes) - 1} nets)")
    print(f"wrote {DRU_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
