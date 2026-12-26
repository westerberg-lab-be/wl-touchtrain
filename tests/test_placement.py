"""The carrier's placement (plan Task 13, Steps 1-2): hardware/carrier/carrier.kicad_pcb, written
by hardware/gen/gen_carrier_pcb.py from carrier.net.

Every figure is read back out of the board file (kicad_pcb.read_placed_pads and this file's
own small parser), not out of the generator's tables, so a test measures the artifact a
person will route. The Raspberry Pi figures are from Raspberry Pi's own documents
(hardware/carrier/floorplan.md s1 gives the citations):

- Pi 5 mechanical drawing: board 85 x 56; holes 3.5 from the edges on a 58 x 49 grid; the
  header's centre 29 mm right of the left hole line, on the top hole line.
- HAT+ specification (build 2024-12-05) ch.7: the HAT+ board is 65 x 56.5 and sits on the
  Pi's holes; 16 mm spacers.
- GPIO pinout figure: pin 1 is at the end away from the USB/Ethernet ports, odd pins on the
  row away from the board edge.

The carrier's frame puts the Pi's top-left corner (header edge, SD-card end) at (100, 100).
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "hardware" / "gen"))
sys.path.insert(0, str(REPO / "tests"))

import kicad_pcb  # noqa: E402
import kicad_pcb as _kicad_pcb_lib  # noqa: E402
_kicad_pcb_lib.LOCAL_FPROOT = Path(__file__).resolve().parents[1] / "hardware" / "lib"  # ruling R80: our library folder
from carrier_netlist import netlist  # noqa: E402

PCB = REPO / "hardware" / "carrier" / "carrier.kicad_pcb"
_PARAMS0 = tomllib.loads((REPO / "hardware" / "datasheet-params.toml").read_text())
# The fibre sheet's parts, by role: gen_carrier_fibre.build()'s refs (U15 the regulator, U16
# the reward Tx, U17 and U18 the receivers, J14 the status USB-C, ...), never guessed
import gen_carrier_fibre  # noqa: E402
FIB = gen_carrier_fibre.build()[1]
DRU = REPO / "hardware" / "carrier" / "carrier.kicad_dru"

# a mounting hole's footprint: revision 2 put every screw on our own, the stock 2.7 mm hole with
# the screw's keep-out in it (gen_xarcade_footprints.build_screw_hole)
HOLE_LIB = "wl-xarcade:MountingHole_2.7mm_M2.5_Clear3.5mm"
PI_X0, PI_Y0 = 100.0, 100.0
PI_HOLES = [(103.5, 103.5), (161.5, 103.5), (103.5, 152.5), (161.5, 152.5)]
HAT_PLUS = (100.0, 100.0, 165.0, 156.5)          # 65 x 56.5 from the Pi's top-left corner
# The Active Cooler's footprint over the Pi, which no through-hole tail may enter (the
# cooler is 13.7 mm tall under a 16 mm stack: floorplan.md s2).
COOLER_ZONE = (100.0, 106.0, 164.0, 149.0)


# --- reading the board file ----------------------------------------------------------------

def _footprints(text: str) -> dict[str, dict]:
    """{ref: {lib_id, layer, at: (x, y, rot), block}} for every placed footprint."""
    out = {}
    for m in re.finditer(r'\n\t\(footprint "([^"]+)"', text):
        block = kicad_pcb._find_balanced(text, m.start() + 2)
        ref = re.search(r'\(property "Reference" "([^"]+)"', block).group(1)
        layer = re.search(r'^\(footprint "[^"]+"\s*\(layer "([^"]+)"\)', block).group(1)
        at = re.search(r'\(at (-?[\d.]+) (-?[\d.]+)(?: (-?[\d.]+))?\)', block)
        out[ref] = {"lib_id": m.group(1), "layer": layer, "block": block,
                    "at": (float(at.group(1)), float(at.group(2)), float(at.group(3) or 0))}
    return out


def _pad_nets(block: str) -> dict[str, str]:
    out = {}
    for child in kicad_pcb._split_children(block):
        if kicad_pcb._child_tag(child) != "pad":
            continue
        num = re.match(r'\(pad "([^"]*)"', child).group(1)
        net = re.search(r'\(net \d+ "([^"]*)"\)', child)
        if net:
            out[num] = net.group(1)
    return out


def _pad_kinds(block: str) -> dict[str, str]:
    return {m.group(1): m.group(2)
            for m in re.finditer(r'\(pad "([^"]*)" (\w+)', block)}


@pytest.fixture(scope="module")
def text() -> str:
    return PCB.read_text()


@pytest.fixture(scope="module")
def fps(text):
    return _footprints(text)


@pytest.fixture(scope="module")
def pads(text):
    """Absolute pad centres, with a flipped footprint's local y negated as KiCad stores it."""
    return kicad_pcb.read_placed_pads(text)


@pytest.fixture(scope="module")
def outline(text):
    rects = [kicad_pcb._find_balanced(text, m.start()) for m in re.finditer(r"\(gr_rect", text)]
    edge = [r for r in rects if '(layer "Edge.Cuts")' in r]
    assert len(edge) == 1, "one rectangular Edge.Cuts outline"
    start = re.search(r"\(start (-?[\d.]+) (-?[\d.]+)\)", edge[0]).groups()
    end = re.search(r"\(end (-?[\d.]+) (-?[\d.]+)\)", edge[0]).groups()
    return tuple(float(v) for v in start + end)


def dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


# --- the file is the generator's -----------------------------------------------------------

def test_the_board_file_is_what_the_generator_writes_today():
    """Placement only. Once a person has routed the board (Step 3) it is theirs, and this
    comparison no longer applies; every other test here reads the routed file as well."""
    import gen_carrier_pcb as g
    if re.search(r"^\t\((segment|via|arc)\b", PCB.read_text(), re.M):
        pytest.skip("the board is routed: it is no longer the generator's output")
    board, _ = g.build()
    assert PCB.read_text() == board.render(), "re-run hardware/gen/gen_carrier_pcb.py"
    assert DRU.read_text() == g.rules_text()


def test_every_part_in_the_netlist_is_placed_with_its_netlist_nets(fps):
    nl = netlist()
    pin_nets: dict[str, dict[str, str]] = {r: {} for r in nl.comps}
    for net, nodes in nl.nets.items():
        for ref, pin in nodes:
            pin_nets[ref][pin] = net
    # the board's own: holes, spark gaps and, since revision 2, the assembler's fiducials
    placed = {r for r in fps if not re.match(r"^(H|SG|FID)\d+$", r)}
    assert placed == set(nl.comps)
    for ref, nets in pin_nets.items():
        board = _pad_nets(fps[ref]["block"])
        for pin, net in nets.items():
            if net.startswith("unconnected-"):
                assert pin not in board or board[pin].startswith("unconnected-"), (ref, pin)
            else:
                assert board.get(pin) == net, (ref, pin, board.get(pin), net)


# --- Step 1: the brief's geometry ----------------------------------------------------------

def test_the_outline_is_the_hat_plus_footprint_extended_left_up_and_down(outline):
    """A documented extension of the HAT+ (floorplan.md s3): it contains the 65 x 56.5 HAT+
    outline, keeps the HAT+'s right edge (so nothing overhangs the Pi's USB and Ethernet
    jacks), and grows left, up and down only."""
    x0, y0, x1, y1 = outline
    hx0, hy0, hx1, hy1 = HAT_PLUS
    assert x0 <= hx0 and y0 <= hy0 and y1 >= hy1
    assert x1 == pytest.approx(hx1)
    # R65: 98.5, not 96.5: the bottom-edge connectors moved 2 mm down, off the CM5 IO Board's
    # LEDs and HDMI receptacles (floorplan.md s3). R84 (the owner's decision, 2026-12-19): 135.5,
    # not 98.5: grown 37 mm down, so the three ST ports fit on the left edge below J5 and the
    # bottom row goes under them
    assert (x1 - x0, y1 - y0) == pytest.approx((89.0, 135.5))


def test_the_pi_mounting_holes_are_on_the_pi_5_grid(fps):
    holes = sorted(f["at"][:2] for r, f in fps.items() if f["lib_id"] == HOLE_LIB)
    for h in PI_HOLES:
        assert any(dist(h, p) < 1e-6 for p in holes), h
    # 58 x 49, 3.5 from the Pi's edges
    assert PI_HOLES[1][0] - PI_HOLES[0][0] == pytest.approx(58)
    assert PI_HOLES[2][1] - PI_HOLES[0][1] == pytest.approx(49)


def test_the_40_pin_socket_is_on_the_pi_header_grid_and_on_the_bottom_side(fps, pads):
    """The carrier is a HAT+ above the Pi (floorplan.md s2): its socket hangs from the
    BOTTOM side onto the Pi's header. Seen from above, pad n then sits over the Pi's pin n,
    which a footprint on the top side would not do: there the pattern is mirrored."""
    j1 = fps["J1"]
    assert j1["layer"] == "B.Cu"
    assert j1["lib_id"] == "Connector_PinSocket_2.54mm:PinSocket_2x20_P2.54mm_Vertical"
    left_hole_x, hole_line_y = PI_HOLES[0]
    for n in range(1, 41):
        col = (n - 1) // 2
        x = left_hole_x + 29 - 9.5 * 2.54 + col * 2.54
        y = hole_line_y + (1.27 if n % 2 else -1.27)   # odd pins on the inner row
        assert pads[("J1", str(n))] == pytest.approx((x, y), abs=1e-6), n
    # pin 1 is the square pad, at the SD-card end, and the header is centred 29 mm from
    # the left hole line
    assert re.search(r'\(pad "1" thru_hole rect', j1["block"])
    xs = [pads[("J1", str(n))][0] for n in range(1, 41)]
    assert (min(xs) + max(xs)) / 2 == pytest.approx(left_hole_x + 29)
    # the mirrored-pattern negative control: a top-side copy at the same (at) is wrong
    fx, fy, rot = j1["at"]
    top_pin2 = kicad_pcb.place_point(fx, fy, rot, -2.54, 0)
    top_pin3 = kicad_pcb.place_point(fx, fy, rot, 0, 2.54)
    assert top_pin3 != pytest.approx(pads[("J1", "3")])
    assert top_pin2 == pytest.approx(pads[("J1", "2")])


def _edge_of(p, outline, within=12.0) -> str:
    """The board edge `p` is nearest, which must also be within `within` mm."""
    x0, y0, x1, y1 = outline
    d = {"left": p[0] - x0, "top": p[1] - y0, "right": x1 - p[0], "bottom": y1 - p[1]}
    edge = min(d, key=d.get)
    return edge if d[edge] <= within else "none"


def test_the_bncs_are_on_one_edge(fps, outline):
    """In one row along the top edge, each within 12 mm of it. R65 put J8 at the top-right
    corner (J12 had to clear H5's post), nearer the right edge than the top, so the test asks
    for the top edge rather than for the nearest one. R77 retired J6 and J7 (fibre)."""
    bncs = ("J8", "J12")
    for r in bncs:
        assert fps[r]["at"][1] - outline[1] <= 12.0, r
    assert len({fps[r]["at"][1] for r in bncs}) == 1


def test_the_front_module_connector_and_usb_c_are_on_the_opposite_edge(pads, outline):
    for ref in ("J10", "J2"):
        for (r, num), p in pads.items():
            if r == ref and not num.startswith("S"):
                assert _edge_of(p, outline) == "bottom", (ref, num, p)


# --- carried requirement 1: every clamp within 10 mm of its connector pin (R46) ------------

CLAMPS = {   # clamp: (its signal pad, the connector, that connector's pin)
    # D2, D3 and D4 (J6's and J7's) retired with them (R77)
    "D5": ("2", "J8", "1"),      # ESD321, BARCODE_BNC
    "D6": ("2", "J9", "2"),      # ESD321, PD_K
    "D7": ("2", "J9", "3"),      # ESD321, PD_BIAS
    "D8": ("1", "J10", "5"),     # T08LC, LICK_RAW
    "D9": ("1", "J10", "3"),     # T08LC, FM_5V
    "D10": ("3", "J10", "5"),    # BAT54S on LICK_IN, behind the 1 kOhm
    "D11": ("1", "J11", "1"),    # T24LC across the camera pair
    "D13": ("1", "J12", "1"),    # T08LC, MASS_BNC
    "D14": ("1", "J2", "A9"),    # T08LC, VBUS_HOST (ruling R75)
    "D15": ("1", "J10", "4"),    # T08LC, LICK_MOD (revision 2)
    FIB["USB_STAT_TVS"]: ("1", FIB["JUSB_STAT"], "A9"),    # D16, USB_STAT_VBUS (revision 2)
    "U2": ("3", "J2", "A6"),     # TPD2E2U06, USB_DP
    # the status USB-C's TPD2E2U06 (R79), on USB_STAT_DP
    FIB["USB_STAT_ESD"]: (str(_PARAMS0["tpd2e2u06"]["pins_drl"]["IO1"]), FIB["JUSB_STAT"], "A6"),
}


@pytest.mark.parametrize("clamp", sorted(CLAMPS))
def test_every_esd_part_and_bat54s_is_within_10_mm_of_its_connector_pin(clamp, pads):
    pad, conn, pin = CLAMPS[clamp]
    d = dist(pads[(clamp, pad)], pads[(conn, pin)])
    assert d <= 10.0, f"{clamp} pad {pad} is {d:.1f} mm from {conn} pin {pin}"


def test_the_usb_clamp_covers_both_data_lines_near_the_receptacle(pads):
    assert dist(pads[("U2", "5")], pads[("J2", "A7")]) <= 10.0


@pytest.mark.parametrize("d", ["D5", "D6", "D7"])   # D3 retired with J7 (R77)
def test_the_esd321_pad_1_is_gnd(d, fps):
    """SLVSEN8C Table 4-2: DYA pin 1 is GND, pin 2 IO, and pin 1 is the end with the ID
    band (Figure 4-2). KiCad's D_SOD-523 draws its band at pad 1 (the cathode mark)."""
    assert fps[d]["lib_id"] == "Diode_SMD:D_SOD-523"
    assert _pad_nets(fps[d]["block"])["1"] == "GND"
    lib = kicad_pcb.extract_footprint("Diode_SMD", "D_SOD-523")
    p1 = kicad_pcb.footprint_pads("Diode_SMD", "D_SOD-523")["1"][0]
    assert p1[0] < 0      # the band side: KiCad's silk mark is drawn at x < 0
    assert re.search(r'\(fp_line\s*\(start (-[\d.]+) -[\d.]+\)\s*\(end \1 [\d.]+\)', lib)


# --- the fibre ports (carrier-fibre spec s4; ruling R84) ------------------------------------
#
# The three HFBR parts are horizontal, through-hole, threaded-ST. Each housing face must seat on
# the back box's wall, so all three faces lie on one board edge, which becomes that wall's
# inner face, with the noses pointing out through it. R84 (the owner's decision, 2026-12-19):
# the left edge, below J5, on an outline grown 37 mm down.

import gen_xarcade_footprints  # noqa: E402

# revision 2: the stop light's transmitter on top, in the load cell connector's old place
PORTS = (FIB["STOP_TX"], FIB["TX"], FIB["WIT_RX"], FIB["STAT_RX"])
PORT_FACE_X = gen_xarcade_footprints.hfbr_housing_face_x()    # footprint X; the nose is +X
PORT_HALF_W = _PARAMS0["hfbr_st_port"]["body_width_mm"] / 2
NUT_ACROSS_CORNERS_MM = _PARAMS0["ck_472706201"]["across_corners_mm"]
PORT_SUPPORT_MM = 10.0
# The regulator's copper (R82, R84): a square REG_ROOM_MM a side about U15 holds no part but
# U15 and its two capacitors, for the GND pour and thermal vias to In1 that the JEDEC
# 72.8 C/W figure assumes; and the regulator stays REG_CLEAR_OF_ADCS_MM from the scale ADCs
# and the load cell's input filter (floorplan.md: the 12 V entry and the analog corner).
REG_ROOM_MM = 10.0
REG_CLEAR_OF_ADCS_MM = 20.0
SCALE_PARTS = ("U13", "X1")      # U14 and its filter went with the load cell (R123)


def _edges(outline):
    """name -> (outward unit normal, a function giving a point's distance to that edge's line)."""
    x0, y0, x1, y1 = outline
    return {"left": ((-1.0, 0.0), lambda p: abs(p[0] - x0)),
            "right": ((1.0, 0.0), lambda p: abs(p[0] - x1)),
            "top": ((0.0, -1.0), lambda p: abs(p[1] - y0)),
            "bottom": ((0.0, 1.0), lambda p: abs(p[1] - y1))}


def _port_face(f):
    """The two ends of the housing face, and the nose's direction, in board coordinates."""
    fx, fy, rot = f["at"]
    ends = [kicad_pcb.place_point(fx, fy, rot, PORT_FACE_X, s * PORT_HALF_W) for s in (-1, 1)]
    a = kicad_pcb.place_point(fx, fy, rot, PORT_FACE_X, 0.0)
    b = kicad_pcb.place_point(fx, fy, rot, PORT_FACE_X + 1.0, 0.0)
    return ends, (b[0] - a[0], b[1] - a[1])


def test_the_st_ports_share_one_edge_with_their_housing_faces_flush(fps, outline):
    """Each housing face (hfbr_housing_face_x(), carried through the footprint's position and
    rotation) lies on the same outline edge within 0.2 mm along its whole width, and each nose
    points out of the board, along that edge's outward normal. The wall can stand there: the
    CM5 IO Board, and every part of it, lies wholly on the board side of the face line."""
    assert [fps[r]["lib_id"] for r in PORTS] == [
        "wl-xarcade:HFBR_ST_Tx", "wl-xarcade:HFBR_ST_Tx", "wl-xarcade:HFBR_ST_Rx",
        "wl-xarcade:HFBR_ST_Rx"]
    edges = _edges(outline)
    on = set()
    for r in PORTS:
        ends, nose = _port_face(fps[r])
        hits = [e for e, (_n, d) in edges.items() if all(d(p) <= 0.2 for p in ends)]
        assert len(hits) == 1, (r, ends)
        normal = edges[hits[0]][0]
        assert nose == pytest.approx(normal, abs=1e-6), (r, nose, hits[0])
        on.add(hits[0])
    assert len(on) == 1, on
    edge = on.pop()
    io = _io_box(cm5io.OUTLINE)
    io_parts = [_io_box(b) for _v, side, b in cm5io.PARTS.values() if side == "F"]
    x0, y0, x1, y1 = outline
    beyond = {"left": lambda b: b[0] < x0, "right": lambda b: b[2] > x1,
              "top": lambda b: b[1] < y0, "bottom": lambda b: b[3] > y1}[edge]
    assert not beyond(io) and not any(beyond(b) for b in io_parts), edge


def test_the_st_port_check_finds_a_face_off_the_edge(fps, outline):
    """Negative control: a port turned a quarter turn, or set 0.5 mm in from the edge, fails."""
    edges = _edges(outline)
    f = fps[PORTS[0]]
    fx, fy, rot = f["at"]
    for at in ((fx, fy, rot + 90), (fx + 0.5, fy, rot)):
        ends, nose = _port_face({**f, "at": at})
        ok = [e for e, (n, d) in edges.items()
              if all(d(p) <= 0.2 for p in ends) and nose == pytest.approx(n, abs=1e-6)]
        assert ok == [], at


def test_the_st_ports_are_spaced_for_the_nut_and_a_finger(fps):
    """Centre to centre (port axis to port axis) at least the C&K 472706201 nut's width across
    its corners plus 3 mm, so each nut turns past its neighbour's with a finger between."""
    axes = [kicad_pcb.place_point(*fps[r]["at"], 0.0, 0.0) for r in PORTS]
    need = NUT_ACROSS_CORNERS_MM + 3.0
    for i in range(len(axes)):
        for j in range(i + 1, len(axes)):
            assert dist(axes[i], axes[j]) >= need - 1e-6, (PORTS[i], PORTS[j])


def test_the_ports_run_stop_reward_witness_status_from_the_top(fps):
    """R84's order along the left edge, top to bottom, under the stop port: the reward transmitter nearest the
    regulator, the status receiver nearest its own USB-C at the bottom-left."""
    ys = [fps[r]["at"][1] for r in PORTS]
    assert ys == sorted(ys)


def test_every_st_port_is_near_a_support(fps, pads):
    """As test_every_bnc_is_near_a_support: a support is a mounting post (a carrier hole on a
    standoff, H7 the R66 compression support among them) or a J1 pin. A threaded ST port takes
    a nut's torque and a plug's push and twist, and the ports' corner of the board is off the
    IO Board, so each port has a post within PORT_SUPPORT_MM of its axis's pin column."""
    supports = [f["at"][:2] for f in fps.values() if f["lib_id"] == HOLE_LIB]
    supports += [pads[("J1", str(n))] for n in range(1, 41)]
    for ref in PORTS:
        c = fps[ref]["at"][:2]
        d = min(dist(c, s) for s in supports)
        assert d <= PORT_SUPPORT_MM, f"{ref} is {d:.1f} mm from its nearest support"


BOTTOM_ROW = ("J14", "J2", "J10", "J11", "J9")
BOTTOM_ROW_SUPPORT_MM = 10.0


def test_every_bottom_row_connector_is_near_a_support(fps, pads):
    """R84 moved the bottom row 37 mm down, off the IO Board and away from the posts that held
    it (9-27 mm before; 15-47 mm with none added). As the jack and port tests count supports (a
    mounting post or a J1 pin, from each footprint's own position), each bottom-row connector
    has one within BOTTOM_ROW_SUPPORT_MM: the plugs are pushed and pulled there by hand."""
    assert BOTTOM_ROW[0] == FIB["JUSB_STAT"]
    supports = [f["at"][:2] for f in fps.values() if f["lib_id"] == HOLE_LIB]
    supports += [pads[("J1", str(n))] for n in range(1, 41)]
    for ref in BOTTOM_ROW:
        c = fps[ref]["at"][:2]
        d = min(dist(c, s) for s in supports)
        assert d <= BOTTOM_ROW_SUPPORT_MM, f"{ref} is {d:.1f} mm from its nearest support"


# The bottom row's mating plugs (the final review), each as its width along the edge, centred as
# its connector's pins are. USB-C: the spec's largest overmold (Figure 3-3 cont., p.47), centred on
# the receptacle. The terminal blocks: each mating plug's body from its own data sheet. MC 1,5/n-ST-
# 3,81 is a + 4.6 wide, a = (n - 1) x 3.81, from 2.3 mm before pin 1 (phoenix-mc-1803zzz.pdf p.3);
# MSTB 2,5/2-ST-5,08 is 10.16 wide, 2.54 mm beyond each pin (phoenix-1757019.pdf p.4).
_USBC = _PARAMS0["usb_typec"]
USBC_PITCH_MIN_MM = _USBC["side_by_side_pitch_min_mm"]
_MC = _PARAMS0["phoenix_mc_st_3v81"]
_MSTB = _PARAMS0["phoenix_1757019"]


def _plug_span(f) -> tuple[float, float]:
    """The x extent of the plug mated on bottom-row connector `f` (every one faces the bottom
    edge at rot 0, the plug pushed in along +y)."""
    lib = f["lib_id"].split(":")[1]
    x, _y, rot = f["at"]
    assert rot == 0, f["lib_id"]
    if lib.startswith("USB_C_Receptacle_GCT_USB4105"):
        w = _USBC["plug_overmold_max_w_mm"]
        return x - w / 2, x + w / 2
    m = re.match(r"PhoenixContact_MC_1,5_(\d+)-G-3\.81_", lib)
    if m:
        w = (int(m.group(1)) - 1) * 3.81 + _MC["body_extra_mm"]
        return x - _MC["body_beyond_pin1_mm"], x - _MC["body_beyond_pin1_mm"] + w
    if lib.startswith("PhoenixContact_MSTBA_2,5_2-G-5,08"):
        pitch = 5.08
        return x + pitch / 2 - _MSTB["width_mm"] / 2, x + pitch / 2 + _MSTB["width_mm"] / 2
    raise AssertionError(f"no plug model for {lib}")


def _plug_overlaps(fps) -> list:
    spans = sorted((_plug_span(fps[r]) + (r,) for r in BOTTOM_ROW))
    return [(a[2], b[2], round(a[1] - b[0], 3)) for a, b in zip(spans, spans[1:]) if a[1] > b[0]]


def test_bottom_row_plugs_mate_side_by_side(fps):
    """The final review. With a plug mated on every bottom-row connector at once, no two plug
    bodies overlap along the edge. Height is not modelled: every body spans the board's top
    surface level (the USB-C overmold is 6.5 mm thick about the receptacle's centre line, the
    terminal plugs 11.1 and 15 mm tall above the board), so checking only along the edge can
    find more clashes than there are, never fewer. A courtyard check (DRC) does not see this:
    the old pitch's courtyards were 0.16 mm apart while the plugs overlapped."""
    assert set(BOTTOM_ROW) == {"J14", "J2", "J10", "J11", "J9"}
    assert _USBC["plug_overmold_max_t_mm"] == 6.5
    assert _plug_overlaps(fps) == []
    spans = {r: _plug_span(fps[r]) for r in BOTTOM_ROW}
    assert round(spans["J2"][1] - spans["J2"][0], 3) == 12.35
    assert round(spans["J10"][1] - spans["J10"][0], 3) == 31.27     # 8-pos: 7 x 3.81 + 4.6
    assert round(spans["J9"][1] - spans["J9"][0], 3) == 12.22       # 3-pos: 2 x 3.81 + 4.6
    assert round(spans["J11"][1] - spans["J11"][0], 3) == 10.16


def test_the_plug_check_fails_at_the_old_usb_c_pitch(fps):
    """The negative control: the receptacles where R84 put them, J14 at x 87.0 and J2 at 97.8
    (10.8 mm apart), give two full-size USB-C plugs 1.55 mm of overlap; and J2's plug and J10's,
    with J10 pushed 0.3 mm left, overlap too."""
    old = {**fps, "J14": {**fps["J14"], "at": (87.0, *fps["J14"]["at"][1:])},
           "J2": {**fps["J2"], "at": (97.8, *fps["J2"]["at"][1:])},
           "J10": {**fps["J10"], "at": (106.5, *fps["J10"]["at"][1:])}}
    assert _plug_overlaps(old) == [("J14", "J2", 1.55)]
    x10 = fps["J10"]["at"][0]
    gap = _plug_span(fps["J10"])[0] - _plug_span(fps["J2"])[1]
    near = {**fps, "J10": {**fps["J10"], "at": (x10 - gap - 0.3, *fps["J10"]["at"][1:])}}
    assert [(a, b) for a, b, _o in _plug_overlaps(near)] == [("J2", "J10")]


def test_the_status_usb_c_is_on_the_bottom_edge_beside_j2(fps, pads, outline):
    """[call] Both USB cables go to the kiosk PC (the IO Board's ports face the same way), so
    the status USB-C (R79) sits on the bottom edge, in the row with J2 and next to it: its
    non-shield pads on the bottom edge, at J2's height, with no other part between them."""
    j = FIB["JUSB_STAT"]
    assert fps[j]["lib_id"] == fps["J2"]["lib_id"]
    for (r, num), p in pads.items():
        if r == j and num and not num.startswith("S"):
            assert _edge_of(p, outline) == "bottom", (num, p)
    (ax, ay, arot), (bx, by, brot) = fps[j]["at"], fps["J2"]["at"]
    assert (ay, arot) == (by, brot)
    lo, hi = sorted((ax, bx))
    # The final review: side-by-side USB-C receptacles at least 12.85 mm apart (USB Type-C r2.0
    # s3.10.2, Figure 3-79, p.136), and no further than 13.0, still beside J2. Until then
    # `hi - lo <= 12.0`, which put the plugs 1.55 mm into each other
    # (test_bottom_row_plugs_mate_side_by_side).
    assert USBC_PITCH_MIN_MM <= hi - lo <= 13.0, hi - lo
    # revision 2: the clamp on J14's own 5 V and J2's CC1 resistor stand in the 2 mm between the
    # two shells, inside the board, where no plug reaches; nothing else may
    own = (j, "J2", FIB["USB_STAT_TVS"], "R19")
    between = [r for r, f in fps.items() if r not in own
               and lo < f["at"][0] < hi and abs(f["at"][1] - ay) < 4.0]
    assert between == [], between


def test_each_receivers_bypass_capacitor_is_within_10_mm_of_its_vcc_pin(fps, pads):
    """Contract s2.2: 100 nF from VCC (pin 2) to COMMON (pin 3), leads <= 20 mm. Placement
    keeps each of the capacitor's pads within 10 mm of its pin; Task 7 checks the tracks."""
    rx = _PARAMS0["hfbr_2412tz"]["pins"]
    for rec, cap in (("WIT_RX", "WIT_RX_C"), ("STAT_RX", "STAT_RX_C")):
        u, c = FIB[rec], FIB[cap]
        nets = _pad_nets(fps[c]["block"])
        on = {n: p for p, n in nets.items()}
        assert set(on) == {"+5V_FIB", "GND"}
        assert dist(pads[(c, on["+5V_FIB"])], pads[(u, str(rx["vcc"]))]) <= 10.0, rec
        common = min(dist(pads[(c, on["GND"])], pads[(u, str(p))]) for p in rx["common"])
        assert common <= 10.0, rec


def test_the_regulator_has_its_copper_and_is_clear_of_the_scale_adcs(fps, pads):
    """R82, R84: the TPS7B8150's 0.80 W at 72.8 C/W rests on its thermal pad soldered to GND
    copper with vias to In1 (the JEDEC high-K board). A REG_ROOM_MM square about it holds no
    other part than its own two capacitors, so that copper has room; and it keeps
    REG_CLEAR_OF_ADCS_MM from the scale ADCs and the load cell's filter."""
    u = FIB["REG5"]
    assert _pad_nets(fps[u]["block"])["7"] == "GND"            # the thermal pad
    cx, cy = fps[u]["at"][:2]
    h = REG_ROOM_MM / 2
    room = (cx - h, cy - h, cx + h, cy + h)
    mine = {u, FIB["REG5_CIN"], FIB["REG5_COUT"]}
    inside = []
    for r, f in fps.items():
        b = _courtyard_box(f)
        if r in mine or b is None or f["layer"] != "F.Cu":
            continue
        if not (b[2] <= room[0] or b[0] >= room[2] or b[3] <= room[1] or b[1] >= room[3]):
            inside.append(r)
    assert inside == [], inside
    for r in SCALE_PARTS:
        b = _courtyard_box(fps[r])
        gap = _circle_to_box((cx, cy), 0.0, b) - h
        assert gap >= REG_CLEAR_OF_ADCS_MM, (r, round(gap, 2))


# --- carried requirement 2: the camera's spark gaps (R50) ----------------------------------

def test_the_camera_has_a_spark_gap_from_each_line_to_gnd_at_j11(fps, pads):
    gaps = {r: f for r, f in fps.items() if f["lib_id"] == "wl-xarcade:SparkGap_0.2mm"}
    assert len(gaps) == 2
    lines = set()
    for ref, f in gaps.items():
        nets = _pad_nets(f["block"])
        assert nets["2"] == "GND"
        lines.add(nets["1"])
        j11_pin = {"CAM_IN_P": "1", "CAM_IN_N": "2"}[nets["1"]]
        assert dist(pads[(ref, "1")], pads[("J11", j11_pin)]) <= 6.0, ref
        assert "board_only" in f["block"] and "exclude_from_bom" in f["block"]
    assert lines == {"CAM_IN_P", "CAM_IN_N"}


def test_the_spark_gap_footprint_is_0_2_mm_tip_to_tip_mask_open_and_unpasted():
    text = (REPO / "hardware" / "lib" / "wl-xarcade.pretty" / "SparkGap_0.2mm.kicad_mod").read_text()
    tips = []
    for child in kicad_pcb._split_children(kicad_pcb._find_balanced(text, 0)):
        if kicad_pcb._child_tag(child) != "pad":
            continue
        ax, ay, _ = kicad_pcb._child_at(child)
        xs = [float(v) for v in re.findall(r'\(xy (-?[\d.]+) -?[\d.]+\)', child)]
        tips.append(ax + (max(xs) if ax < 0 else min(xs)))
        assert '"F.Paste"' not in child and '"F.Mask"' in child
    assert abs(tips[1] - tips[0]) == pytest.approx(0.20)
    rects = [kicad_pcb._find_balanced(text, m.start()) for m in re.finditer(r"\(fp_rect", text)]
    (mask,) = [r for r in rects if '(layer "F.Mask")' in r and "(fill yes)" in r]
    mx0 = float(re.search(r"\(start (-?[\d.]+)", mask).group(1))
    mx1 = float(re.search(r"\(end (-?[\d.]+)", mask).group(1))
    assert mx0 < min(tips) and mx1 > max(tips)
    assert "allow_soldermask_bridges" in text     # the one opening spans both nets


def test_the_camera_barrier_and_its_spark_gap_exception_are_drc_rules():
    rules = DRU.read_text()
    assert re.search(r'\(rule "camera_barrier"\s*\(constraint clearance \(min 2.5mm\)\)', rules)
    # the exception comes later, so it outranks the barrier (KiCad: later rules win)
    assert rules.index('"camera_barrier"') < rules.index('"camera_spark_gap"')
    # Fix round 1: the relaxed clearance applies only across one gap -- both items in the
    # same spark gap -- never between a spark gap and anything else (an `||` here relaxed
    # the barrier for every pair with one end in an SG footprint). R59: each point's neck
    # is in the footprint, so this covers the necks; tracks join at the neck ends, outside
    # it, and keep 2.5 mm (test_the_spark_gaps_route_as_floorplan_prescribes_...).
    cond = re.search(r'\(rule "camera_spark_gap".*?\(condition "([^"]+)"\)', rules, re.S).group(1)
    assert "||" not in cond.replace(") || (", ")|(")
    assert cond == ("(A.memberOfFootprint('SG1') && B.memberOfFootprint('SG1')) || "
                    "(A.memberOfFootprint('SG2') && B.memberOfFootprint('SG2'))")


# --- 3: the ADS131M02's MISO path (K11, R31) -----------------------------------------------

def test_the_adcs_sit_near_the_mcus_spi_pads(pads):
    """K11: MISO flight time <= 10 ns. At FR-4's 7 ps/mm (stripline, er 4.4) that is over a
    metre; the placement keeps each DOUT within 60 mm of GP32 (pad I10) and the DRC rule
    bounds the routed net at 150 mm, a tenfold margin (floorplan.md s5)."""
    gp32 = pads[("U1", "I10")]
    dout = pads[("U13", "15")]          # U14 went with the load cell (R123)
    assert abs(dout[0] - gp32[0]) + abs(dout[1] - gp32[1]) <= 60.0
    assert re.search(r"\(rule \"adc_miso_length\"\s*\(constraint length \(max 150mm\)\)",
                     DRU.read_text())


def test_the_adc_clock_is_beside_clkin(pads):
    assert dist(pads[("X1", "3")], pads[("U13", "17")]) <= 8.0


# --- 5: the CDC6C land pattern (K4) --------------------------------------------------------

def test_the_oscillator_is_on_tis_dle0004a_land_pattern(fps):
    assert fps["X1"]["lib_id"] == "wl-xarcade:TI_DLE0004A_VSON-4_2.5x3.2mm"
    p = kicad_pcb.footprint_pads("wl-xarcade", "TI_DLE0004A_VSON-4_2.5x3.2mm")
    assert {n: v[0][:2] for n, v in p.items()} == {
        "1": (-0.8, -1.05), "2": (-0.8, 1.05), "3": (0.8, 1.05), "4": (0.8, -1.05)}
    lib = kicad_pcb.extract_footprint("wl-xarcade", "TI_DLE0004A_VSON-4_2.5x3.2mm")
    assert lib.count("(size 0.6 0.7)") == 4


# --- 6: the two 2-pole connectors cannot be swapped (K6) -----------------------------------

def test_j4_and_j11_have_different_pitches(pads):
    assert dist(pads[("J4", "1")], pads[("J4", "2")]) == pytest.approx(3.81)
    assert dist(pads[("J11", "1")], pads[("J11", "2")]) == pytest.approx(5.08)


def test_j4_and_j11_are_labelled_on_the_silkscreen(text):
    assert '"12V IN"' in text and '"CAMERA"' in text


# --- 8: the PGA2350 pad ring ---------------------------------------------------------------

def test_the_pga2350_pads_are_on_pimoronis_grid(fps, pads):
    rows = "ABCDEFGHIJ"
    lib = kicad_pcb.footprint_pads("wl-xarcade", "PGA2350")
    assert len(lib) == 64
    for name, [(x, y, _)] in lib.items():
        r, c = rows.index(name[0]), int(name[1:])
        assert r in (0, 1, 8, 9) or c in (1, 2, 9, 10), name
        assert (x, y) == pytest.approx(((c - 5.5) * 2.54, (r - 4.5) * 2.54)), name
    # Pimoroni's top edge, left to right: A3 VBUS ... A8 BOOTSEL; its right edge GP32 = I10
    nets = _pad_nets(fps["U1"]["block"])
    assert (nets["A3"], nets["A8"], nets["I10"], nets["A1"]) == (
        "+5V", "MCU_BOOTSEL", "ADC_MISO", "GND")
    fx, fy, rot = fps["U1"]["at"]
    assert pads[("U1", "A1")] == pytest.approx(kicad_pcb.place_point(fx, fy, rot, -11.43, -11.43))


# --- the stack: nothing through-hole over the Active Cooler --------------------------------

def test_no_through_hole_pad_is_over_the_active_cooler(fps, pads):
    x0, y0, x1, y1 = COOLER_ZONE
    for ref, f in fps.items():
        for num, kind in _pad_kinds(f["block"]).items():
            if kind not in ("thru_hole", "np_thru_hole"):
                continue
            px, py = pads[(ref, num)]
            assert not (x0 < px < x1 and y0 < py < y1), (ref, num, (px, py))


def test_only_the_socket_is_on_the_bottom_side(fps):
    assert {r for r, f in fps.items() if f["layer"] == "B.Cu"} == {"J1"}


# --- routing-facing separations -------------------------------------------------------------

def test_pd_k_enters_far_from_lick_raw(pads):
    assert dist(pads[("J9", "2")], pads[("J10", "5")]) >= 10.0


# --- DRC ------------------------------------------------------------------------------------

def test_drc_finds_nothing_but_the_unrouted_connections(tmp_path):
    """Placement-only: every DRC error except unconnected items (Step 3 routes them) is
    zero, with the footprint-library check on (a hand-flipped J1 that KiCad would not draw
    the same way fails it)."""
    out = tmp_path / "drc.json"
    subprocess.run(["kicad-cli", "pcb", "drc", "--format", "json", "--severity-all",
                    "--schematic-parity", "-o", str(out), str(PCB)],
                   check=True, capture_output=True)
    report = json.loads(out.read_text())
    errors = [v for v in report["violations"] if v["severity"] == "error"]
    assert errors == [], [(v["type"], v["description"],
                           [i["description"] for i in v["items"]]) for v in errors[:10]]
    assert not [v for v in report["violations"]
                if v["type"] in ("lib_footprint_mismatch", "lib_footprint_issues")]
    assert report.get("schematic_parity", []) == []
    assert len(report["unconnected_items"]) > 0


# --- R59: the spark gaps can be routed as floorplan.md s5 prescribes ----------------------

SPARK_MOD = REPO / "hardware" / "lib" / "wl-xarcade.pretty" / "SparkGap_0.2mm.kicad_mod"


def _attach_local_x(pad: str) -> float:
    """Where a track may join a spark-gap pad: 0.1 mm inside the pad copper's outer end,
    on the footprint's axis (local x; pad 1 negative, pad 2 positive). Read from the
    footprint file, so the check follows whatever the footprint draws."""
    text = SPARK_MOD.read_text()
    block = re.search(r'\(pad "' + pad + r'" smd custom.*?\n\t\)', text, re.S).group(0)
    ax = float(re.search(r"\(at ([-\d.]+) 0\)", block).group(1))
    xs = [ax + float(x) for x, _ in re.findall(r"\(xy ([-\d.]+) ([-\d.]+)\)", block)]
    xs += [ax + float(x) for x in re.findall(r"\((?:start|end) ([-\d.]+) [-\d.]+\)", block)]
    outer = max(xs) if ax > 0 else min(xs)
    return outer - 0.1 if ax > 0 else outer + 0.1


def _board_point(at, lx, ly=0.0):
    fx, fy, rot = at
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    return fx + lx * c + ly * s, fy - lx * s + ly * c


def _segment(a, b, width, net_code):
    import uuid
    return (f'\t(segment\n\t\t(start {a[0]:.4f} {a[1]:.4f})\n\t\t(end {b[0]:.4f} {b[1]:.4f})\n'
            f'\t\t(width {width})\n\t\t(layer "F.Cu")\n\t\t(net {net_code})\n'
            f'\t\t(uuid "{uuid.uuid4()}")\n\t)\n')


def _via(p, net_code):
    import uuid
    return (f'\t(via\n\t\t(at {p[0]:.4f} {p[1]:.4f})\n\t\t(size 0.6)\n\t\t(drill 0.3)\n'
            f'\t\t(layers "F.Cu" "B.Cu")\n\t\t(net {net_code})\n\t\t(uuid "{uuid.uuid4()}")\n\t)\n')


def test_the_spark_gaps_route_as_floorplan_prescribes_without_a_barrier_violation(tmp_path):
    """Ruling R59. The DRU relaxes the 2.5 mm camera barrier only between two items of one
    gap footprint, so a track joining a gap pad is held to 2.5 mm from the gap's other pad.
    On a scratch copy of the board, add what floorplan.md s5 prescribes: a 0.3 mm stub from
    each line pad's attach point to its J11 pin, and a 0.5 mm GND stub from each GND pad's
    attach point 1.5 mm outward along the gap's axis to a via. DRC must find no error on any
    of them, and no stub may dangle (each really joins its pad)."""
    text = PCB.read_text()
    fps = _footprints(text)
    codes = {name: int(code) for code, name in re.findall(r'^\t\(net (\d+) "([^"]*)"\)', text, re.M)}
    j11_nets = _pad_nets(fps["J11"]["block"])
    j11_xy = {}
    for child in kicad_pcb._split_children(fps["J11"]["block"]):
        if kicad_pcb._child_tag(child) == "pad":
            num = re.match(r'\(pad "([^"]*)"', child).group(1)
            lx, ly = map(float, re.search(r"\(at ([-\d.]+) ([-\d.]+)", child).groups())
            j11_xy[j11_nets[num]] = _board_point(fps["J11"]["at"], lx, ly)
    x1, x2 = _attach_local_x("1"), _attach_local_x("2")
    extra = ""
    for ref in ("SG1", "SG2"):
        at = fps[ref]["at"]
        nets = _pad_nets(fps[ref]["block"])
        line = _board_point(at, x1)
        gnd = _board_point(at, x2)
        out = _board_point(at, x2 + 1.5)
        extra += _segment(line, j11_xy[nets["1"]], 0.3, codes[nets["1"]])
        extra += _segment(gnd, out, 0.5, codes["GND"])
        extra += _via(out, codes["GND"])
    i = text.rindex("\n)")
    board = tmp_path / "carrier.kicad_pcb"
    board.write_text(text[:i] + "\n" + extra + text[i + 1:])
    for suffix in (".kicad_pro", ".kicad_dru"):
        (tmp_path / f"carrier{suffix}").write_text(PCB.with_suffix(suffix).read_text())
    out = tmp_path / "drc.json"
    subprocess.run(["kicad-cli", "pcb", "drc", "--format", "json", "--severity-all",
                    "-o", str(out), str(board)], check=True, capture_output=True)
    report = json.loads(out.read_text())
    ours = lambda v: any(i["description"].startswith(("Track", "Via")) for i in v["items"])
    bad = [(v["type"], v["description"], [i["description"] for i in v["items"]])
           for v in report["violations"]
           if ours(v) and (v["severity"] == "error" or v["type"] == "track_dangling")]
    assert bad == [], bad


# --- ruling R65: the recorder is a CM5 on the CM5 IO Board ---------------------------------
#
# The IO Board's geometry is Raspberry Pi's own KiCad files for it (RP-008099-DD-1, revision
# 2), read by hardware/gen/extract_cm5io.py into hardware/gen/cm5io.py, in the IO Board's own
# KiCad coordinates. The Pi frame is those coordinates plus IO_OFFSET: that puts the IO
# Board's J8 pin 1 on the Pi 5's pin 1 (floorplan.md s2). The checks below are plan view.

import cm5io  # noqa: E402

IO_OFFSET = (21.0, -4.0)
# A through-hole tail is no wider than its hole, so a tail's extent is its drill (an oval
# drill as a circle of its long axis). It must keep TAIL_CLEARANCE_MM, in plan, from every
# top-side part of the IO Board. The SMA jacks' tails are 3.94 mm (Wurth 60312002114503's
# drawing, ruling R76), so they end about 2.3 mm under the carrier; but the IO Board's part
# heights are UNCONFIRMED, so no vertical margin is counted on.
TAIL_CLEARANCE_MM = 1.0
# A post is an M2.5 standoff, 5 mm across the flats (ASSUMED: the order line is generic), so
# a circle of 2.89 mm, its corners. It keeps POST_CLEARANCE_MM from every IO Board part but
# the hole it stands in.
POST_RADIUS_MM = 5.0 / math.sqrt(3)
POST_CLEARANCE_MM = 1.0
# J12 to H5's post on the IO Board's H7 (ruling R67): measured from J12's pads (copper, not
# drill), to a 5.5 mm hex (the nylon standoff ordered is 5 mm across the flats: 0.5 mm of
# margin) or an M2.5 washer, ISO 7089, whose outside diameter is 6.0 mm at most (ISO 7089,
# M2.5 row: d2 5.7-6), whichever reaches further.
H5_KEEP_RADIUS_MM = max(5.5 / math.sqrt(3), 6.0 / 2)
J12_H7_CLEARANCE_MM = 1.5
# Ruling R66: the jack row's (J12, J6, J7, J8) right end gets a compression-only nylon support, a 16 mm
# female-female standoff screwed to the carrier from above, its lower face bearing on the IO
# Board's PCB. SUPPORT_REF is its hole. On the carrier, a circle SUPPORT_CLEAR_MM in radius
# holds no part's courtyard and no copper on either outer layer (the standoff's 5 mm hex face
# below, 2.89 mm to its corners; an M2.5 pan head, 5 mm, above). On the IO Board, no top-side
# part within POST_CLEARANCE_MM of the hex face's corners.
SUPPORT_REF = "H7"
SUPPORT_CLEAR_MM = 3.5
# Each jack within this distance of a support: a post, or a J1 pin (J1 is soldered to the
# carrier and mated on the IO Board's J8 between the two upper HAT standoffs). The R55 layout
# on the Pi 5 had 25.2 mm (J12, J6 and J7 to J1's pins); floorplan.md s3.
JACK_SUPPORT_MM = 22.0
# Ruling R76: what a mated plug needs round each jack. The SMA plug's nut is 5/16 in hex, 7.94 mm
# across the flats (Pasternack PE3W01634's drawing: "5/16 HEX"), so 9.17 mm across the corners.
# A 5/16 open-end wrench's head is taken as 15.8 mm wide, scaled from Fairview ST-SMA-516-BO5's
# drawing, which does not dimension it: ASSUMED. The nut's underside is never lower than the top
# of the jack's flange, 1.66 mm (the jack's drawing). A BNC plug is 14.5 mm (Pasternack PE3067:
# "0.571 in [14.5 mm]").
JACKS = ("J12", "J8")      # J6 and J7 retired (R77): the dose and witness links are fibre
_PARAMS = tomllib.loads((REPO / "hardware" / "datasheet-params.toml").read_text())
SMA_NUT_MM = _PARAMS["sma_bnc_cable"]["sma_nut_in"] * 25.4 / math.cos(math.pi / 6)
SMA_WRENCH_MM = 15.8
SMA_FLANGE_TOP_MM = _PARAMS["sma_jack"]["flange_top_mm"]
BNC_PLUG_MM = 14.5
# The height of each kind of part that stands within a wrench's reach of a jack, at most: the
# package standards' maxima (MO-178 SOT-23-5, MO-153 TSSOP, TO-236 SOT-23, "VSON" = 1.0 at most).
LOW_PARTS_MM = {"C_0603_1608Metric": 1.0, "R_0603_1608Metric": 0.55, "D_SOD-323": 1.1,
                "D_SOD-523": 0.8, "SOT-23": 1.12, "SOT-23-5": 1.45,
                "TSSOP-20_4.4x6.5mm_P0.65mm": 1.2, "Fiducial_1mm_Mask2mm": 0.0, "TI_DLE0004A_VSON-4_2.5x3.2mm": 1.0}


def _io(p):
    return p[0] + IO_OFFSET[0], p[1] + IO_OFFSET[1]


def _io_box(box):
    return (box[0] + IO_OFFSET[0], box[1] + IO_OFFSET[1],
            box[2] + IO_OFFSET[0], box[3] + IO_OFFSET[1])


def _circle_to_box(c, r, box) -> float:
    """Plan-view gap from a circle to a box; negative if they overlap."""
    dx = max(box[0] - c[0], 0.0, c[0] - box[2])
    dy = max(box[1] - c[1], 0.0, c[1] - box[3])
    return math.hypot(dx, dy) - r


def _tails(fps) -> list[tuple[str, str, tuple[float, float], float]]:
    """(ref, pad, centre, radius) for every through-hole pad on the board, read from the board
    file: J1 excluded (its pins go into the IO Board's J8), mounting holes too (posts, below)."""
    out = []
    for ref, f in fps.items():
        if ref == "J1" or f["lib_id"] == HOLE_LIB:
            continue
        fx, fy, rot = f["at"]
        for child in kicad_pcb._split_children(f["block"]):
            if kicad_pcb._child_tag(child) != "pad":
                continue
            m = re.match(r'\(pad "([^"]*)" (thru_hole|np_thru_hole)', child)
            if not m:
                continue
            lx, ly = map(float, re.search(r"\(at (-?[\d.]+) (-?[\d.]+)", child).groups())
            d = re.search(r"\(drill (?:oval )?([\d.]+)(?: ([\d.]+))?\)", child)
            r = max(float(d.group(1)), float(d.group(2) or 0)) / 2
            out.append((ref, m.group(1), kicad_pcb.place_point(fx, fy, rot, lx, ly), r))
    assert len(out) > 100, "the tail reader found too few through-hole pads"
    return out


def _io_parts_under(outline):
    """IO Board parts (Pi frame) on its top side whose box meets the carrier's outline, but J8,
    which J1 mates on purpose."""
    out = {}
    for ref, (_value, side, box) in cm5io.PARTS.items():
        b = _io_box(box)
        if side != "F" or ref == "J8":
            continue
        if b[2] < outline[0] or b[0] > outline[2] or b[3] < outline[1] or b[1] > outline[3]:
            continue
        out[ref] = b
    return out


def _clashes(tails, parts, clearance):
    return sorted((round(_circle_to_box(c, r, b), 2), ref, pad, ioref)
                  for ref, pad, c, r in tails for ioref, b in parts.items()
                  if _circle_to_box(c, r, b) < clearance)


def test_the_socket_and_hat_holes_land_on_the_io_boards_j8_and_hat_holes(fps, pads):
    """J1 and the four HAT holes, checked against the Pi frame above, are also exactly on the
    IO Board's J8 and its HAT holes (H2-H5 in RP-008099-DD-1) at IO_OFFSET, pin 1 on pin 1."""
    assert len(cm5io.J8_PADS) == 40
    for n in range(1, 41):
        x, y, _shape = cm5io.J8_PADS[str(n)]
        assert pads[("J1", str(n))] == pytest.approx(_io((x, y)), abs=1e-6), n
    # pin 1 is the square pad on both boards, and the only one
    assert [n for n, v in cm5io.J8_PADS.items() if v[2] == "rect"] == ["1"]
    assert re.search(r'\(pad "1" thru_hole rect', fps["J1"]["block"])
    hat = sorted(_io(cm5io.HOLES[h]) for h in ("H2", "H3", "H4", "H5"))
    for got, want in zip(hat, sorted(PI_HOLES)):
        assert got == pytest.approx(want, abs=1e-6)
    for h in PI_HOLES:   # and the carrier has a hole on each
        assert any(dist(h, f["at"][:2]) < 1e-6 for f in fps.values()
                   if f["lib_id"] == HOLE_LIB)
    # the IO Board's left and bottom edges are the Pi 5's (x 100, y 156)
    assert _io_box(cm5io.OUTLINE) == pytest.approx((100.0, 66.0, 260.0, 156.0))


def test_no_through_hole_tail_lands_on_an_io_board_part(fps, outline):
    clashes = _clashes(_tails(fps), _io_parts_under(outline), TAIL_CLEARANCE_MM)
    assert clashes == [], clashes


def test_the_tail_check_finds_a_tail_on_an_io_board_part(outline):
    """Negative control: a tail at the IO Board's H7 (where J12's pin stood before R65), and
    one on its J5 connector, are both found."""
    parts = _io_parts_under(outline)
    tails = [("X", "1", _io(cm5io.HOLES["H7"]), 0.5),
             ("X", "2", (109.83, 73.83), 0.762)]
    assert {c[3] for c in _clashes(tails, parts, TAIL_CLEARANCE_MM)} == {"H7", "J5"}


def test_every_post_needs_no_io_board_hole_it_does_not_have(fps, outline):
    """Each carrier mounting hole is a post. Off the IO Board, it stands on the back box; on
    it, it must stand in one of the IO Board's own holes. A post in an IO hole other than the
    four HAT holes (Raspberry Pi's own HAT standoff positions) keeps POST_CLEARANCE_MM from
    every other part."""
    io_holes = {h: _io(p) for h, p in cm5io.HOLES.items()}
    x0, y0, x1, y1 = _io_box(cm5io.OUTLINE)
    parts = _io_parts_under(outline)
    for ref, f in fps.items():
        if not f["lib_id"] == HOLE_LIB:
            continue
        c = f["at"][:2]
        on = [h for h, p in io_holes.items() if dist(p, c) < 1e-6]
        if ref == SUPPORT_REF:      # bears on the IO Board's PCB: its own test, below
            continue
        if not on:
            gap = _circle_to_box(c, POST_RADIUS_MM, (x0, y0, x1, y1))
            assert gap >= POST_CLEARANCE_MM, f"{ref} at {c} needs an IO Board hole ({gap:.2f})"
            continue
        if on[0] in ("H2", "H3", "H4", "H5"):
            continue
        near = [(round(_circle_to_box(c, POST_RADIUS_MM, b), 2), io)
                for io, b in parts.items() if io != on[0]
                and _circle_to_box(c, POST_RADIUS_MM, b) < POST_CLEARANCE_MM]
        assert near == [], (ref, near)


def test_the_bnc_row_post_stands_in_the_io_boards_h7(fps):
    """H5 carries the jack row (floorplan.md s3). R65: on the IO Board's own corner hole H7,
    the only IO Board hole under the top extension."""
    assert fps["H5"]["at"][:2] == pytest.approx(_io(cm5io.HOLES["H7"]))


def _pad_circles(f) -> list[tuple[str, tuple[float, float], float]]:
    """(pad, centre, radius) for each copper pad of a placed footprint: a round or oval pad
    as the circle of its long axis, a rectangle as the circle through its corners."""
    out = []
    fx, fy, rot = f["at"]
    for child in kicad_pcb._split_children(f["block"]):
        if kicad_pcb._child_tag(child) != "pad":
            continue
        m = re.match(r'\(pad "([^"]*)" (\w+) (\w+)', child)
        if m.group(2) == "np_thru_hole":
            continue
        lx, ly = map(float, re.search(r"\(at (-?[\d.]+) (-?[\d.]+)", child).groups())
        w, h = map(float, re.search(r"\(size ([\d.]+) ([\d.]+)\)", child).groups())
        r = max(w, h) / 2 if m.group(3) in ("circle", "oval") else math.hypot(w, h) / 2
        out.append((m.group(1), kicad_pcb.place_point(fx, fy, rot, lx, ly), r))
    return out


def test_j12_clears_the_io_boards_h7(fps):
    """Ruling R67: J12's nearest copper, its GND shell pad (2.25 mm, ruling R76), keeps
    J12_H7_CLEARANCE_MM from H5's post: a 5.5 mm hex or an M2.5 washer."""
    h5 = fps["H5"]["at"][:2]
    assert h5 == pytest.approx(_io(cm5io.HOLES["H7"]))
    pads = _pad_circles(fps["J12"])
    assert len(pads) == 5 and max(r for _p, _c, r in pads) == pytest.approx(1.125)
    gap = min(dist(c, h5) - r - H5_KEEP_RADIUS_MM for _p, c, r in pads)
    assert gap >= J12_H7_CLEARANCE_MM, f"J12's pad is {gap:.2f} mm from H5's hex or washer"


def _courtyard_box(f):
    lib, mod = f["lib_id"].split(":")
    bx = kicad_pcb.footprint_courtyard_bbox(lib, mod)
    if bx is None:
        return None
    fx, fy, rot = f["at"]
    if f["layer"] == "B.Cu":                  # flipped: local y negated
        bx = (bx[0], -bx[3], bx[2], -bx[1])
    pts = [kicad_pcb.place_point(fx, fy, rot, x, y) for x in bx[0::2] for y in bx[1::2]]
    return (min(p[0] for p in pts), min(p[1] for p in pts),
            max(p[0] for p in pts), max(p[1] for p in pts))


def _screw_clear(f, c) -> float:
    """The radius of the circle about `c` that a hole footprint's own rule area shuts to tracks,
    vias and pours on every copper layer; 0 if it does not. (Pads: _screw_hits.)"""
    zones = [z for z in kicad_pcb._split_children(f["block"]) if kicad_pcb._child_tag(z) == "zone"]
    if len(zones) != 1 or not all(f"({k} not_allowed)" in zones[0]
                                  for k in ("tracks", "vias", "copperpour")):
        return 0.0
    layers = re.search(r"\(layers ([^)]*)\)", zones[0]).group(1)
    if "*.Cu" not in layers and not all(f'"{l}"' in layers for l in
                                        ("F.Cu", "In1.Cu", "In2.Cu", "B.Cu")):
        return 0.0
    xy = [tuple(map(float, m.groups())) for m in re.finditer(r"\(xy (-?[\d.]+) (-?[\d.]+)\)", zones[0])]
    # a regular polygon about c holds the circle that touches its sides
    return min(dist(p, c) for p in xy) * math.cos(math.pi / len(xy)) if len(xy) >= 8 else 0.0


def _screw_hits(fps, radius=SUPPORT_CLEAR_MM) -> list:
    """(hole, part, pad, gap): every copper pad nearer a screw's centre than `radius`."""
    holes = {h: f["at"][:2] for h, f in fps.items() if f["lib_id"] == HOLE_LIB}
    return [(h, ref, pad, round(_circle_to_box(c, 0.0, box), 2))
            for ref, pad, _net, *box in _pad_boxes(fps) for h, c in holes.items()
            if _circle_to_box(c, 0.0, box) < radius]


def _pad_boxes(fps) -> list[tuple]:
    """(part, pad, net, x0, y0, x1, y1) for every pad with a net or a plated hole, as the box that
    holds it (every part here stands at a quarter turn)."""
    out = []
    for ref, f in fps.items():
        nets = _pad_nets(f["block"])
        fx, fy, rot = f["at"]
        for child in kicad_pcb._split_children(f["block"]):
            m = re.match(r'\(pad "([^"]*)" (\w+)', child) if kicad_pcb._child_tag(child) == "pad" else None
            if not m or m.group(2) == "np_thru_hole":
                continue
            lx, ly = map(float, re.search(r"\(at (-?[\d.]+) (-?[\d.]+)", child).groups())
            w, h = map(float, re.search(r"\(size ([\d.]+) ([\d.]+)\)", child).groups())
            pts = [kicad_pcb.place_point(fx, fy, rot, lx + a * w / 2, ly + b * h / 2)
                   for a in (-1, 1) for b in (-1, 1)]
            out.append((ref, m.group(1), nets.get(m.group(1), ""), min(p[0] for p in pts),
                        min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)))
    return out


def test_every_screw_keeps_copper_off_its_hardware_on_every_layer(fps):
    """Revision 2's second finding: under a metal standoff or a screw's head, solder mask alone
    parts it from the copper. No copper of any net, GND included, within 3.5 mm of a screw's
    centre: the hole's own footprint shuts that circle on all four layers, and no pad is in it.
    At H1 too: the 40-pin header's nearest pad is outside, so no screw needs to be nylon for it."""
    holes = sorted(r for r, f in fps.items() if f["lib_id"] == HOLE_LIB)
    assert holes == sorted(f"H{k}" for k in range(1, 15))
    for h in holes:
        assert _screw_clear(fps[h], fps[h]["at"][:2]) >= SUPPORT_CLEAR_MM - 1e-6, h
    assert _screw_hits(fps) == []


def test_the_screw_check_finds_a_pad_and_a_hole_without_its_keep_out(fps):
    """Negative controls: a resistor put at H1, and a hole whose keep-out lets a pour in or leaves
    out an inner layer."""
    r1 = {**fps["R1"], "at": (*PI_HOLES[0], 0.0)}
    assert {(h, r) for h, r, _p, _g in _screw_hits({**fps, "R1": r1})} == {("H1", "R1")}
    f = fps["H1"]
    c = f["at"][:2]
    pour = {**f, "block": f["block"].replace("(copperpour not_allowed)", "(copperpour allowed)")}
    inner = {**f, "block": f["block"].replace('"In1.Cu" ', "")}
    assert _screw_clear(pour, c) == 0.0 and _screw_clear(inner, c) == 0.0


# --- revision 2 ----------------------------------------------------------------------------

R42_MAX_MM = 3.0        # R42's PD_HYS pad to U9's + input (pin 3)
RUN_MAX_MM = 6.0        # the RUN pull-up and capacitor to U1's RUN pad


def test_the_comparators_feedback_resistor_and_the_run_parts_are_at_their_pins(pads):
    """Findings 12 and 7 of the design's section 2. The first board had R42 20 mm from U9."""
    assert dist(pads[("R42", "2")], pads[("U9", "3")]) <= R42_MAX_MM
    assert dist(pads[("R41", "2")], pads[("U9", "3")]) <= 2 * R42_MAX_MM
    # RUN's pad is in U1's outer column, so its parts stand off the module's end: along the edge
    assert dist(pads[("C35", "1")], pads[("R68", "2")]) <= 2.0


# Moisture (floorplan.md section 0): the reward gate's nets, by bare copper: >= 3 mm from the
# board's and the PC's 5 V, >= 8 mm from 12 V and the light's switched lines.
GATE_NETS = ("DOSE_5V", "STOP_GATE")
FIVE_V = ("+5V", "+5V_FIB", "FM_5V", "+5V_USB", "USBSER_5V", "USB_STAT_VBUS", "VBUS_HOST")
TWELVE_V = ("+12V", "VIN_12V_RAW", "VIN_12V_FUSED", "LIGHT_R_SINK", "LIGHT_G_SINK", "LIGHT_A_SINK")


def _pad_gaps(fps) -> list:
    """(gate pad, other pad, gap in mm, floor) for every pair under its floor: pads as boxes."""
    boxes = _pad_boxes(fps)
    out = []
    for a in boxes:
        if a[2] not in GATE_NETS:
            continue
        for b in boxes:
            floor = 3.0 if b[2] in FIVE_V else 8.0 if b[2] in TWELVE_V else None
            if floor is None:
                continue
            dx, dy = max(b[3] - a[5], a[3] - b[5], 0.0), max(b[4] - a[6], a[4] - b[6], 0.0)
            if math.hypot(dx, dy) < floor:
                out.append((f"{a[0]}.{a[1]}", f"{b[0]}.{b[1]}", round(math.hypot(dx, dy), 2), floor))
    return out


# U4 is a 5-pin gate: its output (4) and its supply (5) are 1.3 mm apart in the package
GATE_EXCEPTION = {("U4.4", "U4.5")}


def test_a_drop_of_water_cannot_reach_from_a_supply_to_the_reward_or_stop_gate(fps):
    assert {(a, b) for a, b, _g, _f in _pad_gaps(fps)} == GATE_EXCEPTION, _pad_gaps(fps)


def test_the_moisture_check_finds_a_5_v_part_beside_the_gate_resistor(fps):
    """Negative control: C30 (+5V_FIB) put beside R32 (DOSE_5V)."""
    x, y, _r = fps["R32"]["at"]
    near = {**fps, FIB["TX_C_HF"]: {**fps[FIB["TX_C_HF"]], "at": (x, y + 2.0, 0.0)}}
    assert {a for a, _b, _g, _f in _pad_gaps(near)} >= {"R32.1"}


MC_PLUG_BEFORE_PIN1 = _MC["body_beyond_pin1_mm"]


def _stop_port_gaps(fps) -> tuple[float, float]:
    """Room along the left edge between the stop port's nut, with a finger round it, and (above)
    U1's body, (below) the 12 V plug mated in J4."""
    y = fps[FIB["STOP_TX"]]["at"][1]
    reach = NUT_ACROSS_CORNERS_MM / 2 + 3.0
    return (y - reach - _courtyard_box(fps["U1"])[3],
            fps["J4"]["at"][1] - MC_PLUG_BEFORE_PIN1 - (y + reach))


def test_the_stop_ports_nut_turns_between_the_module_and_the_12_v_plug(fps):
    """J4's plug body starts 2.3 mm before pin 1 (phoenix-mc-1803zzz.pdf p.3), and pin 1 is J4's
    upper one."""
    assert min(_stop_port_gaps(fps)) >= 0, _stop_port_gaps(fps)
    f = fps[FIB["STOP_TX"]]
    low = {**fps, FIB["STOP_TX"]: {**f, "at": (f["at"][0], f["at"][1] + 2.0, f["at"][2])}}
    assert min(_stop_port_gaps(low)) < 0


def test_the_board_has_three_fiducials_far_apart(fps):
    """The assembler's machine finds the board by them; three, not in line."""
    f = [v["at"][:2] for r, v in sorted(fps.items()) if re.match(r"FID\d$", r)]
    assert len(f) == 3
    (ax, ay), (bx, by), (cx, cy) = f
    assert abs((bx - ax) * (cy - ay) - (by - ay) * (cx - ax)) / 2 >= 1000.0       # mm2


def test_the_bnc_rows_compression_support_is_clear_on_both_boards(fps):
    """Ruling R66. The support's hole is an NPTH at the jack row's right end, beside J8. On the
    carrier: no other part's courtyard or copper within SUPPORT_CLEAR_MM, and a keepout on
    every copper layer over it, so routing keeps off it too. On the IO Board below: no top-side
    part within POST_CLEARANCE_MM of the standoff's hex face, so it bears on bare PCB."""
    f = fps[SUPPORT_REF]
    c = f["at"][:2]
    assert f["lib_id"] == HOLE_LIB
    assert _pad_kinds(f["block"]) == {"": "np_thru_hole"}
    j8 = fps["J8"]["at"][:2]
    assert c[0] >= j8[0] and dist(c, j8) <= 10.0, (c, j8)
    near = []
    for ref, g in fps.items():
        if ref == SUPPORT_REF:
            continue
        for pad, pc, r in _pad_circles(g):
            if dist(pc, c) - r < SUPPORT_CLEAR_MM:
                near.append((ref, pad, round(dist(pc, c) - r, 2)))
        bx = _courtyard_box(g)
        if bx is not None and _circle_to_box(c, SUPPORT_CLEAR_MM, bx) < 0:
            near.append((ref, "courtyard", round(_circle_to_box(c, SUPPORT_CLEAR_MM, bx), 2)))
    assert near == [], near
    # its keep-out, like every other screw's, is in its footprint (test_every_screw_...)
    assert _screw_clear(f, c) >= SUPPORT_CLEAR_MM - 1e-6
    # the IO Board under it
    io = [(round(_circle_to_box(c, POST_RADIUS_MM, b), 2), r)
          for r, (_v, side, box) in cm5io.PARTS.items() if side == "F"
          for b in [_io_box(box)] if _circle_to_box(c, POST_RADIUS_MM, b) < POST_CLEARANCE_MM]
    assert io == [], io
    x0, y0, x1, y1 = _io_box(cm5io.OUTLINE)
    assert x0 + POST_RADIUS_MM <= c[0] <= x1 - POST_RADIUS_MM
    assert y0 + POST_RADIUS_MM <= c[1] <= y1 - POST_RADIUS_MM


def _plug_clashes(fps, plug_mm, wrench_mm=0.0) -> list:
    """What stops a plug `plug_mm` across, turned with a wrench `wrench_mm` wide, from mating on
    each of JACKS while its neighbours are mated: a neighbour's plug nearer than the wrench (or
    the plug itself) reaches, a courtyard or a mounting screw's head (5 mm) under the plug, or a
    part under the wrench that is not known to be lower than the jack's flange."""
    out = []
    for j in JACKS:
        c = fps[j]["at"][:2]
        for k in JACKS:
            if k != j:
                gap = dist(c, fps[k]["at"][:2]) - plug_mm / 2 - max(plug_mm, wrench_mm) / 2
                if gap < 0:
                    out.append((j, k, "plug", round(gap, 2)))
        for ref, f in fps.items():
            if ref in JACKS or f["layer"] != "F.Cu":
                continue
            kind = f["lib_id"].split(":")[1]
            if kind.startswith("MountingHole"):
                gap = dist(c, f["at"][:2]) - 2.5
            else:
                box = _courtyard_box(f)
                if box is None:
                    continue
                gap = _circle_to_box(c, 0.0, box)
            if gap < plug_mm / 2:
                out.append((j, ref, "under the plug", round(gap, 2)))
            elif gap < wrench_mm / 2 and not kind.startswith("MountingHole") and \
                    LOW_PARTS_MM.get(kind, 99.0) >= SMA_FLANGE_TOP_MM:
                out.append((j, ref, "under the wrench", round(gap, 2)))
    return out


def test_a_plug_mates_on_every_jack_with_its_neighbours_mated(fps):
    """Ruling R76. Both SMA plugs (J12's and J8's; four until R77 retired J6 and J7) on at
    once, the last of them tightened with a wrench. The first-choice cable's nut is no larger
    than the one measured here."""
    assert _PARAMS["sma_bnc_patch"]["sma_nut_in"] <= _PARAMS["sma_bnc_cable"]["sma_nut_in"]
    assert _plug_clashes(fps, SMA_NUT_MM, SMA_WRENCH_MM) == []


def test_the_plug_check_fails_for_the_bnc_row_it_replaced(fps):
    """The negative checks. The jacks stand where the BNCs stood, at the old row's 12.6 mm
    pitch apart: with J8 moved to J12's old neighbour's centre, a BNC's plug on each overlaps
    the other's by 1.9 mm. And a tall part under an SMA plug's nut, or under the wrench, is
    found. (Before R77 the four-jack row itself was the overlap; J6 and J7 are gone.)"""
    x12, y12 = fps["J12"]["at"][:2]
    row = {**fps, "J8": {**fps["J8"], "at": (x12 + 12.6, y12, fps["J8"]["at"][2])}}
    got = [x for x in _plug_clashes(row, BNC_PLUG_MM) if x[2] == "plug"]
    assert got == [("J12", "J8", "plug", -1.9), ("J8", "J12", "plug", -1.9)]
    assert [x for x in _plug_clashes(fps, BNC_PLUG_MM) if x[2] == "plug"] == []
    x, y = fps["J12"]["at"][:2]
    for dy, why in ((-5.0, "under the plug"), (-13.0, "under the wrench")):
        tall = {**fps["J3"], "at": (x, y + dy, *fps["J3"]["at"][2:]), "layer": "F.Cu"}
        got = _plug_clashes({**fps, "J3": tall}, SMA_NUT_MM, SMA_WRENCH_MM)
        assert [(a, b, w) for a, b, w, _g in got] == [("J12", "J3", why)], (dy, got)


def test_every_bnc_is_near_a_support(fps, pads):
    supports = [f["at"][:2] for f in fps.values() if f["lib_id"] == HOLE_LIB]
    supports += [pads[("J1", str(n))] for n in range(1, 41)]
    for ref in ("J12", "J8"):      # J6 and J7 retired (R77)
        c = fps[ref]["at"][:2]
        d = min(dist(c, s) for s in supports)
        assert d <= JACK_SUPPORT_MM, f"{ref} is {d:.1f} mm from its nearest support"


def test_the_io_board_table_is_raspberry_pis_kicad_file():
    """hardware/gen/cm5io.py is what extract_cm5io.py reads from RP-008099-DD-1. Runs when
    KiCad's Python (for pcbnew) and the zip are both present; skips otherwise."""
    kpy = Path("/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/"
               "Versions/3.9/bin/python3.9")
    z = (REPO / ".superpowers" / "sdd" / "2026-12-06-carrier-and-bridge" / "datasheets" /
         "cm5io-rev2-kicad-RP-008099-DD-1.zip")
    if not kpy.exists() or not z.exists():
        pytest.skip("KiCad's Python or the RP-008099-DD-1 zip is absent")
    import hashlib
    assert hashlib.sha256(z.read_bytes()).hexdigest() == cm5io.SOURCE_ZIP_SHA256
    r = subprocess.run([str(kpy), "-I", str(REPO / "hardware" / "gen" / "extract_cm5io.py"),
                        str(z), "--check", str(REPO / "hardware" / "gen" / "cm5io.py")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_io_board_is_drawn_on_a_drawing_layer(text):
    """The IO Board's outline and the parts under the carrier, on Dwgs.User for the person
    routing (floorplan.md s2)."""
    rects = [kicad_pcb._find_balanced(text, m.start()) for m in re.finditer(r"\(gr_rect", text)]
    dwgs = [r for r in rects if '(layer "Dwgs.User")' in r]
    got = {tuple(float(v) for v in re.search(r"\(start (-?[\d.]+) (-?[\d.]+)\)", r).groups() +
                 re.search(r"\(end (-?[\d.]+) (-?[\d.]+)\)", r).groups()) for r in dwgs}
    assert (100.0, 66.0, 260.0, 156.0) in got
    assert tuple(round(v, 4) for v in _io_box(cm5io.PARTS["H7"][2])) in got
    assert tuple(round(v, 4) for v in _io_box(cm5io.PARTS["J5"][2])) in got


def test_the_generator_refuses_to_overwrite_a_routed_board(tmp_path, monkeypatch):
    """A routed board is a person's work: main() leaves it alone unless --force is given."""
    import gen_carrier_pcb as g
    board = tmp_path / "carrier.kicad_pcb"
    text = PCB.read_text()
    i = text.rindex("\n)")
    routed = text[:i] + "\n" + _segment((100.0, 100.0), (101.0, 100.0), 0.3, 0) + text[i + 1:]
    board.write_text(routed)
    monkeypatch.setattr(g, "PCB_PATH", board)
    monkeypatch.setattr(g, "DRU_PATH", tmp_path / "carrier.kicad_dru")
    assert g.main([]) == 1
    assert board.read_text() == routed
    assert not (tmp_path / "carrier.kicad_dru").exists()


def test_the_io_board_outline_takes_an_arcs_full_extent():
    """extract_cm5io.py bounds an Edge_Cuts arc by its true extent, not its two ends: a half
    circle from (0, 0) to (2, 0) bulging to y -1 reaches y -1, whichever way it is drawn. The
    IO Board's four arcs are quarter-circle corners, whose extent is their ends."""
    import extract_cm5io as x
    for a, b in (((0, 0), (2, 0)), ((2, 0), (0, 0))):
        ys = [p[1] for p in x._arc_extremes((1, 0), 1, a, (1, -1), b)]
        assert min(ys) == pytest.approx(-1)
    # RP-008099-DD-1's top-left corner: (79, 73.5) to (82.5, 70) about (82.5, 73.5)
    pts = x._arc_extremes((82.5, 73.5), 3.5, (79, 73.5), (80.025, 71.025), (82.5, 70))
    assert all(79 - 1e-9 <= p[0] and 70 - 1e-9 <= p[1] for p in pts)
