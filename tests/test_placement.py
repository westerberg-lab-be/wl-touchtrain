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
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "hardware" / "gen"))
sys.path.insert(0, str(REPO / "tests"))

import kicad_pcb  # noqa: E402
from carrier_netlist import netlist  # noqa: E402

PCB = REPO / "hardware" / "carrier" / "carrier.kicad_pcb"
DRU = REPO / "hardware" / "carrier" / "carrier.kicad_dru"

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
    placed = {r for r in fps if not re.match(r"^(H|SG)\d+$", r)}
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
    assert (x1 - x0, y1 - y0) == pytest.approx((89.0, 96.5))


def test_the_pi_mounting_holes_are_on_the_pi_5_grid(fps):
    holes = sorted(f["at"][:2] for r, f in fps.items() if f["lib_id"].startswith("MountingHole:"))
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
    edges = {r: _edge_of(fps[r]["at"], outline) for r in ("J6", "J7", "J8", "J12")}
    assert set(edges.values()) == {"top"}, edges


def test_the_front_module_connector_and_usb_c_are_on_the_opposite_edge(pads, outline):
    for ref in ("J10", "J2"):
        for (r, num), p in pads.items():
            if r == ref and not num.startswith("S"):
                assert _edge_of(p, outline) == "bottom", (ref, num, p)


# --- carried requirement 1: every clamp within 10 mm of its connector pin (R46) ------------

CLAMPS = {   # clamp: (its signal pad, the connector, that connector's pin)
    "D2": ("1", "J6", "1"),      # T08LC, DOSE_BNC
    "D3": ("2", "J7", "1"),      # ESD321, WITNESS_BNC
    "D4": ("3", "J7", "1"),      # BAT54S on WITNESS_IN, behind the 100 Ohm
    "D5": ("2", "J8", "1"),      # ESD321, BARCODE_BNC
    "D6": ("2", "J9", "2"),      # ESD321, PD_K
    "D7": ("2", "J9", "3"),      # ESD321, PD_BIAS
    "D8": ("1", "J10", "5"),     # T08LC, LICK_RAW
    "D9": ("1", "J10", "3"),     # T08LC, FM_5V
    "D10": ("3", "J10", "5"),    # BAT54S on LICK_IN, behind the 1 kOhm
    "D11": ("1", "J11", "1"),    # T24LC across the camera pair
    "D13": ("1", "J12", "1"),    # T08LC, MASS_BNC
    "U2": ("3", "J2", "A6"),     # TPD2E2U06, USB_DP
}


@pytest.mark.parametrize("clamp", sorted(CLAMPS))
def test_every_esd_part_and_bat54s_is_within_10_mm_of_its_connector_pin(clamp, pads):
    pad, conn, pin = CLAMPS[clamp]
    d = dist(pads[(clamp, pad)], pads[(conn, pin)])
    assert d <= 10.0, f"{clamp} pad {pad} is {d:.1f} mm from {conn} pin {pin}"


def test_the_usb_clamp_covers_both_data_lines_near_the_receptacle(pads):
    assert dist(pads[("U2", "5")], pads[("J2", "A7")]) <= 10.0


@pytest.mark.parametrize("d", ["D3", "D5", "D6", "D7"])
def test_the_esd321_pad_1_is_gnd(d, fps):
    """SLVSEN8C Table 4-2: DYA pin 1 is GND, pin 2 IO, and pin 1 is the end with the ID
    band (Figure 4-2). KiCad's D_SOD-523 draws its band at pad 1 (the cathode mark)."""
    assert fps[d]["lib_id"] == "Diode_SMD:D_SOD-523"
    assert _pad_nets(fps[d]["block"])["1"] == "GND"
    lib = kicad_pcb.extract_footprint("Diode_SMD", "D_SOD-523")
    p1 = kicad_pcb.footprint_pads("Diode_SMD", "D_SOD-523")["1"][0]
    assert p1[0] < 0      # the band side: KiCad's silk mark is drawn at x < 0
    assert re.search(r'\(fp_line\s*\(start (-[\d.]+) -[\d.]+\)\s*\(end \1 [\d.]+\)', lib)


# --- carried requirement 2: the camera's spark gaps (R50) ----------------------------------

def test_the_camera_has_a_spark_gap_from_each_line_to_gnd_at_j11(fps, pads):
    gaps = {r: f for r, f in fps.items() if f["lib_id"] == "wl-touchtrain:SparkGap_0.2mm"}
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
    text = (REPO / "hardware" / "lib" / "wl-touchtrain.pretty" / "SparkGap_0.2mm.kicad_mod").read_text()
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
    for ref in ("U13", "U14"):
        dout = pads[(ref, "15")]
        assert abs(dout[0] - gp32[0]) + abs(dout[1] - gp32[1]) <= 60.0, ref
    assert re.search(r"\(rule \"adc_miso_length\"\s*\(constraint length \(max 150mm\)\)",
                     DRU.read_text())


def test_the_adc_clock_is_beside_clkin(pads):
    assert dist(pads[("X1", "3")], pads[("U13", "17")]) <= 8.0


# --- 4: the Kelvin reference (K3) ----------------------------------------------------------

def test_the_reference_net_ties_sit_on_the_load_cell_connectors_excitation_pins(fps, pads):
    assert fps["NT1"]["lib_id"] == fps["NT2"]["lib_id"] == "NetTie:NetTie-2_SMD_Pad0.5mm"
    nt1, nt2 = _pad_nets(fps["NT1"]["block"]), _pad_nets(fps["NT2"]["block"])
    p1 = next(p for p, n in nt1.items() if n == "+3V3")
    p2 = next(p for p, n in nt2.items() if n == "GND")
    assert dist(pads[("NT1", p1)], pads[("J13", "1")]) <= 4.0     # EXC+
    assert dist(pads[("NT2", p2)], pads[("J13", "2")]) <= 4.0     # EXC-
    assert "net_tie_pad_groups" in fps["NT1"]["block"]


# --- 5: the CDC6C land pattern (K4) --------------------------------------------------------

def test_the_oscillator_is_on_tis_dle0004a_land_pattern(fps):
    assert fps["X1"]["lib_id"] == "wl-touchtrain:TI_DLE0004A_VSON-4_2.5x3.2mm"
    p = kicad_pcb.footprint_pads("wl-touchtrain", "TI_DLE0004A_VSON-4_2.5x3.2mm")
    assert {n: v[0][:2] for n, v in p.items()} == {
        "1": (-0.8, -1.05), "2": (-0.8, 1.05), "3": (0.8, 1.05), "4": (0.8, -1.05)}
    lib = kicad_pcb.extract_footprint("wl-touchtrain", "TI_DLE0004A_VSON-4_2.5x3.2mm")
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
    lib = kicad_pcb.footprint_pads("wl-touchtrain", "PGA2350")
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

SPARK_MOD = REPO / "hardware" / "lib" / "wl-touchtrain.pretty" / "SparkGap_0.2mm.kicad_mod"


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
