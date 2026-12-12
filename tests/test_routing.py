"""The routed carrier (plan Task 13, Step 3): hardware/carrier/routed/carrier.kicad_pcb.

The routed board is a build product of hardware/gen/route_carrier.py (it replays the committed
route file; nothing is edited by hand), so the first test rebuilds it and compares. The rest
grade it against floorplan.md s5 from the board file itself: kicad-cli DRC with schematic
parity, and hardware/gen/judge_carrier.py's measurements under KiCad's Python. Neither trusts
what the router or the build said.

The placement, hardware/carrier/carrier.kicad_pcb, is untouched by routing and still graded
by tests/test_placement.py.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
GEN = REPO / "hardware" / "gen"
CARRIER = REPO / "hardware" / "carrier"
ROUTED = CARRIER / "routed"
PCB = ROUTED / "carrier.kicad_pcb"
PLACED = CARRIER / "carrier.kicad_pcb"
KICAD_PY = os.environ.get(
    "WL_KICAD_PYTHON",
    "/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/"
    "bin/python3")
KICAD_CLI = shutil.which("kicad-cli") or "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
CAMERA = ("CAM_IN_P", "CAM_IN_N", "CAM_LED_A")

sys.path.insert(0, str(GEN))

pytestmark = pytest.mark.skipif(not Path(KICAD_PY).exists(), reason="KiCad's Python not found")


def _drc(board: Path, out: Path) -> dict:
    subprocess.run([KICAD_CLI, "pcb", "drc", "--format", "json", "--severity-all",
                    "--schematic-parity", "-o", str(out), str(board)],
                   check=True, capture_output=True)
    return json.loads(out.read_text())


@pytest.fixture(scope="module")
def drc(tmp_path_factory) -> dict:
    return _drc(PCB, tmp_path_factory.mktemp("drc") / "drc.json")


@pytest.fixture(scope="module")
def facts() -> dict:
    r = subprocess.run([KICAD_PY, str(GEN / "judge_carrier.py"), str(PCB)],
                       check=True, capture_output=True, text=True)
    return json.loads(r.stdout)


def _footprints(text: str) -> dict[str, tuple[str, str]]:
    out = {}
    for m in re.finditer(r'\n\t\(footprint "([^"]+)"\n(.*?)\n\t\)', text, re.S):
        ref = re.search(r'\(property "Reference" "([^"]+)"', m.group(2)).group(1)
        at = [float(v) for v in re.search(r"\n\t\t\(at ([^)]*)\)", m.group(2)).group(1).split()]
        if len(at) == 3:    # KiCad saves 270 as -90: one angle, two spellings
            at[2] %= 360
        out[ref] = (m.group(1), " ".join(f"{v:g}" for v in at))
    return out


# --- the build ------------------------------------------------------------------------------

def test_the_routed_board_is_what_the_build_writes_from_the_route_file(tmp_path):
    """route_carrier.py build, run again from the committed sources and route file, writes
    the committed board byte for byte (so nobody edited it, and the route file is not stale:
    the build refuses a route file stamped for another placement, rules or special copper)."""
    out = tmp_path / "routed"
    subprocess.run([KICAD_PY, str(GEN / "route_carrier.py"), "build", "--out", str(out)],
                   check=True, capture_output=True, cwd=REPO)
    assert (out / "carrier.kicad_pcb").read_text() == PCB.read_text()


def test_the_routed_board_has_the_placements_footprints_where_the_placement_put_them():
    assert _footprints(PCB.read_text()) == _footprints(PLACED.read_text())


# The labels as they were until 2026-12-12, when the route files were made and their stamps
# hashed the whole placement text (x, y, turn, size). Parts covered seven of them.
OLD_LABELS = {
    "12V IN": (89.0, 119.5, 0, 1.0), "CAMERA": (137.5, 150.4, 0, 1.0),
    "LIGHT": (89.0, 151.2, 0, 1.0), "LOAD CELL": (92.0, 99.5, 0, 1.0),
    "PHOTODIODE": (153.0, 155.2, 0, 1.0), "FRONT MODULE": (112.0, 156.3, 0, 1.0),
    "USB": (89.0, 159.0, 0, 1.0), "MASS": (121.0, 73.5, 0, 1.0), "DOSE": (133.6, 73.5, 0, 1.0),
    "WITNESS": (146.2, 73.5, 0, 1.0), "BARCODE": (158.8, 73.5, 0, 1.0),
    "SWD": (105.8, 94.2, 0, 1.0)}
OLD_PLACEMENT_SHA256 = "20fcef6a932f48047204aac6b4bd8bc09146df4174c0011bfc8dc982d208649e"


def _without_labels(text: str) -> str:
    """route_carrier.without_silk_text, written again here (that file needs KiCad's Python)."""
    return re.sub(r'(?m)^\t\(gr_text "[^\n]*\n(?:\t\t(?!\(layer)[^\n]*\n)*'
                  r'\t\t\(layer "[FB]\.SilkS"\)\n(?:\t\t[^\n]*\n)*\t\)\n', "", text)


def test_the_placement_the_route_files_were_made_for_differs_only_in_its_labels():
    """Why the route files could be stamped again with no new search: put the twelve labels
    back where they were and today's placement is, to the byte, the one whose whole-text hash
    the route files carried. So nothing but those labels has changed since the search."""
    text = PLACED.read_text()
    for t, (x, y, turn, size) in OLD_LABELS.items():
        text, n = re.subn(rf'(\t\(gr_text "{t}"\n\t\t)\(at [^)]*\)(\n\t\t\(layer "F\.SilkS"\)\n'
                          r'\t\t\(uuid [^\n]*\n\t\t\(effects \(font )\(size [^)]*\)',
                          rf'\g<1>(at {x} {y} {turn})\g<2>(size {size} {size})', text)
        assert n == 1, t
    assert hashlib.sha256(text.encode()).hexdigest() == OLD_PLACEMENT_SHA256
    assert text != PLACED.read_text() and _without_labels(text) == _without_labels(PLACED.read_text())


def test_the_stamp_leaves_out_the_boards_labels_and_nothing_else():
    """Moving a label keeps the stamp; a footprint, the outline, another layer's text or a
    footprint's own silk does not."""
    text = PLACED.read_text()
    bare = _without_labels(text)
    assert text.count('\t(gr_text "') - bare.count('\t(gr_text "') == len(OLD_LABELS)
    assert len(re.findall(r'(?m)^\t\(gr_text ', bare)) == 2       # Cmts.User and Dwgs.User
    for old, new, same in (("(at 89.5 128.7 0)", "(at 89.6 128.7 0)", True),
                           ("(end 165.0 168.5)", "(end 165.1 168.5)", False),
                           ('(gr_text "CM5 IO Board', '(gr_text "The CM5 IO Board', False),
                           ('(footprint "', '(footprint "x', False),
                           ('(layer "F.SilkS")', '(layer "B.SilkS")', False)):
        assert old in text
        assert (_without_labels(text.replace(old, new, 1)) == bare) is same, old


def test_the_route_files_are_stamped_for_the_committed_placement_rules_and_code():
    """special.json was searched by today's route_carrier.py for today's placement (less its
    labels, which no router reads) and rules; freerouting.json was routed on top of exactly
    that special copper."""
    import hashlib

    def sha(t: str) -> str:
        return hashlib.sha256(t.encode()).hexdigest()
    import gen_carrier_pcb as gen
    board, _ = gen.build()
    special = json.loads((CARRIER / "routes" / "special.json").read_text())
    routed = json.loads((CARRIER / "routes" / "freerouting.json").read_text())
    for doc in (special, routed):
        assert doc["stamp"]["placement_less_labels_sha256"] == sha(_without_labels(board.render()))
        assert doc["stamp"]["rules_sha256"] == sha(gen.rules_text())
    src = (GEN / "route_carrier.py").read_text()
    code = src[src.index("NM = 1_000_000"):src.index("# Polygons: keepouts, rule areas and pours")]
    assert special["stamp"]["code_sha256"] == sha(code)
    body = {k: special[k] for k in ("tracks", "vias", "removed")}
    assert routed["stamp"]["special_sha256"] == sha(json.dumps(body, sort_keys=True))
    assert routed["tracks"] and routed["vias"] and routed["stitch"]


def test_the_route_files_leave_no_join_open_and_no_via_against_a_pad():
    """The route files' own record: every piece of a net that Freerouting left apart was
    joined, by finish or, for what finish left open, by wl-pcbr's stage (routes/pcbr.json,
    stamped for this very freerouting.json, its last stage complete); and fix_vias moved
    every via it set within 0.2 mm of an SMD pad. (DRC and the judge grade the board itself;
    this says the committed route files are the ones that did.)"""
    import hashlib
    text = (CARRIER / "routes" / "freerouting.json").read_text()
    routed = json.loads(text)
    left_open = sorted({f["net"] for f in routed["finished"] if not f["joined"]})
    pcbr = CARRIER / "routes" / "pcbr.json"
    if left_open:
        assert pcbr.exists(), f"finish left {left_open} open and there is no pcbr.json"
        pd = json.loads(pcbr.read_text())
        assert pd["stamp"]["freerouting_sha256"] == hashlib.sha256(text.encode()).hexdigest()
        assert pd["stages"][-1]["stop"] == "converged" and pd["stages"][-1]["hard_blocked"] == []
        assert set(left_open) <= {c["net"] for c in pd["connections"]}
    assert routed["unmoved_vias"] == []


# --- DRC: the gate --------------------------------------------------------------------------

def test_drc_finds_no_error_and_no_unconnected_item(drc):
    errors = [v for v in drc["violations"] if v["severity"] == "error"]
    assert errors == [], [(v["type"], v["description"],
                           [i["description"] for i in v["items"]]) for v in errors[:10]]
    assert drc["unconnected_items"] == []


def test_drc_finds_no_warning(drc):
    """This once allowed seven kinds of warning, six of them silkscreen. The 49 there were all
    came from connector labels that lay on parts and pads, so nothing is allowed now."""
    assert drc["violations"] == [], [(v["type"], [i["description"] for i in v["items"]])
                                     for v in drc["violations"][:10]]


def test_schematic_parity_is_clean_and_would_see_a_difference(drc, tmp_path):
    """Parity is 0; and on a copy with one footprint's value changed it is not, so the
    schematic was really read (kicad-cli reports no parity at all when it cannot find one)."""
    assert drc.get("schematic_parity", []) == []
    for name in ("carrier.kicad_dru", "carrier.kicad_pro", "fp-lib-table", "sym-lib-table"):
        shutil.copy(ROUTED / name, tmp_path / name)
    for name in ("carrier.kicad_sch", "sheets"):
        (tmp_path / name).symlink_to(CARRIER / name)
    text = PCB.read_text()
    changed = re.sub(r'(\(property "Value" ")1k(")', r"\g<1>2k2\2", text, count=1)
    assert changed != text
    (tmp_path / "carrier.kicad_pcb").write_text(changed)
    bad = _drc(tmp_path / "carrier.kicad_pcb", tmp_path / "drc.json")
    assert bad.get("schematic_parity"), "parity found nothing on a board that differs"


def test_no_via_or_track_dangles(drc):
    """Every via and track ends on something (floorplan s6 step 5: no via_dangling on the
    spark gaps' GND vias, which would leave a gap's GND point floating)."""
    dangling = [v for v in drc["violations"] if v["type"] in ("via_dangling", "track_dangling")]
    assert dangling == [], [(v["type"], [i["pos"] for i in v["items"]]) for v in dangling]


# --- floorplan s5, measured -----------------------------------------------------------------

def test_the_spark_gap_stubs_are_as_floorplan_prescribes(facts):
    """R50, R59: each line pad joined at its neck end by a straight 0.3 mm stub down to its
    J11 pin; each GND pad joined 0.1 mm inside its neck end by a 0.5 mm stub 1.5 mm outward,
    on the gap's axis, to a GND via that lands in the In1 plane."""
    from test_placement import _attach_local_x, _board_point
    import gen_carrier_pcb as gen
    rot = {"SG1": 180.0, "SG2": 0.0}
    j11 = {"SG1": (135.0, 158.0), "SG2": (140.08, 158.0)}
    for ref, sg in facts["spark_gaps"].items():
        at = (*sg["pos"], rot[ref])
        line = _board_point(at, _attach_local_x("1"))
        gnd = _board_point(at, _attach_local_x("2"))
        out = _board_point(at, _attach_local_x("2") + 1.5)
        stubs = sg["1"]["tracks"]
        assert any({tuple(t["start"]), tuple(t["end"])} == {tuple(round(v, 4) for v in line), j11[ref]}
                   and t["width"] == 0.3 for t in stubs), (ref, stubs)
        g = sg["2"]["tracks"]
        assert len(g) == 1 and g[0]["width"] == 0.5
        ends = {tuple(g[0]["start"]), tuple(g[0]["end"])}
        assert all(min(math.dist(e, p) for e in ends) < 1e-3 for p in (gnd, out)), (ref, g)
        assert [tuple(v) for v in sg["gnd_via"]] == [tuple(round(v, 4) for v in out)]
        assert sg["gnd_via_in_plane"] == [True]


def test_adc_miso_is_one_net_with_no_stub_over_10_mm_within_its_length(facts):
    """K11/R31: I10 to U13.15, then U14.15: the arm to U13.15 off the I10-U14 path is <= 10 mm,
    and the whole net is within adc_miso_length (150 mm)."""
    m = facts["adc_miso"]
    assert m["arms"]["U13.15"] <= 10.0, m
    assert m["length"] <= 150.0, m


def test_adc_clk_is_on_f_cu_with_no_via_and_short(facts):
    c = facts["adc_clk"]
    assert c["layers"] == ["F.Cu"] and c["vias"] == 0 and c["length"] <= 15.0, c


def test_the_kelvin_reference_runs_on_f_cu_and_the_net_ties_reach_only_j13(facts):
    """K3: LC_REFP/LC_REFN on F.Cu with no via; each net tie's supply pad joins its J13 pin
    by its stub and nothing else (no other pad, no via to a plane, no pour)."""
    for n, v in facts["lc_ref"].items():
        assert v["layers"] == ["F.Cu"] and v["vias"] == 0, (n, v)
    assert facts["kelvin"]["NT1.1"]["first_pads"] == ["J13.1"]
    assert facts["kelvin"]["NT2.1"]["first_pads"] == ["J13.2"]
    for k, v in facts["kelvin"].items():
        assert v["vias"] == 0 and not v["touches_pour"], (k, v)


def test_every_clamp_sits_between_its_connector_pin_and_the_line(facts):
    """R46: from each connector pin the copper meets the clamp's signal pad first, with no
    via on the way; the clamp's GND pad has its own via within 1.6 mm."""
    for pin, c in facts["clamps"].items():
        assert c["first_pads"] == [c["clamp"]] and c["vias"] == 0, (pin, c)
        assert c["gnd_via_mm"] and c["gnd_via_mm"][0] <= 1.6, (pin, c)


def test_usb_data_pads_reach_u2_before_u1(facts):
    """K2: each of J2's data pads (through J2's own pad of the same net) meets U2 first."""
    want = {"USB_DP": ["U2.3"], "USB_DM": ["U2.5"]}
    assert len(facts["usb"]) == 4
    for pad, u in facts["usb"].items():
        assert u["first_pads"] == want[u["net"]], (pad, u)


def test_pd_inn_is_short_on_f_cu_with_no_other_routing_within_1_mm(facts):
    p = facts["pd_inn"]
    assert p["layers"] == ["F.Cu"] and p["vias"] == 0 and p["length"] <= 10.0, p
    assert p["other_routing_within_1mm"] == [], p


def test_power_nets_are_at_least_0_5_mm_wide(facts):
    for net, w in facts["power_min_width"].items():
        assert w is None or w >= 0.5 - 1e-9, (net, w)


def test_the_critical_nets_run_over_unbroken_in1(facts):
    """s5: ADC SPI, ADC_CLK, the reference, PD_K, PD_INN, the witness, USB and the analog
    inputs: every point of their outer-layer tracks lies over In1's GND fill (via antipads,
    holes under 2 mm, do not count as a split)."""
    assert facts["off_in1"] == {}, facts["off_in1"]


def test_no_via_in_an_smd_pad_and_none_within_0_2_mm_of_a_pad(facts):
    assert facts["via_in_smd_pad"] == []
    assert facts["via_to_pad_under_0_2"] == []


def test_vias_are_0_6_over_0_3(facts):
    assert facts["via_sizes"] == [[0.6, 0.3]], facts["via_sizes"]


def test_gnd_is_stitched_along_every_edge_at_10_mm_or_less(facts):
    for edge, gap in facts["edge_stitch_max_gap_mm"].items():
        assert gap <= 10.0, (edge, gap)


def test_no_other_net_comes_within_the_camera_barrier(drc):
    """camera_barrier is a DRC rule; this names it so a failure says which rule broke."""
    assert not [v for v in drc["violations"] if "camera" in v.get("description", "").lower()
                and v["severity"] == "error"]


# --- ruling R75: VBUS_HOST's clamp at J2 ----------------------------------------------------
def test_vbus_host_meets_its_clamp_d14_first_and_r21_sits_at_j2(facts):
    """R75: from each of J2's VBUS pads (through J2's own VBUS pads) the copper meets D14's
    line pad first, with no via; D14's GND pad has its own via within 1.6 mm; the divider's
    top R21 is beside the receptacle, not by U1."""
    v = facts["vbus_clamp"]
    assert sorted(v["pads"]) == ["J2.A4", "J2.A9", "J2.B4", "J2.B9"], v
    for pad, c in v["pads"].items():
        assert c["first_pads"] == ["D14.1"] and c["vias"] == 0, (pad, c)
    assert v["gnd_via_mm"] and v["gnd_via_mm"][0] <= 1.6, v
    assert v["r21_from_j2_mm"] <= 12.0, v


# --- ruling R74: the inner layers ------------------------------------------------------------
IN2_ALLOWED = ("ADC_MISO", "ADC_MOSI", "ADC_SCLK", "LC_DRDY")


def test_the_in2_allowed_net_list_is_ruling_r74s():
    """R74 lets only the U14 crossing nets onto In2: route_carrier's list is pinned here, so
    no other net can drift onto In2 by a change to the router."""
    import ast
    src = (GEN / "route_carrier.py").read_text()
    (node,) = [n for n in ast.parse(src).body if isinstance(n, ast.Assign)
               and any(getattr(t, "id", "") == "IN2_NETS" for t in n.targets)]
    assert ast.literal_eval(node.value) == IN2_ALLOWED
    # and the grid router refuses In2 to any other net
    assert 'assert "In2.Cu" not in layers or net in IN2_NETS' in src


def test_nothing_is_routed_on_in1_and_only_the_r74_nets_on_in2(facts):
    assert facts["in1_tracks"] == [], facts["in1_tracks"]
    assert set(facts["in2_runs"]) <= set(IN2_ALLOWED), facts["in2_runs"]


IN2_RUN_CAP = 30.0     # ruling R74a (the controller, 2026-12-08); R74 had read 20 mm


def test_the_in2_run_cap_is_ruling_r74as():
    """R74a: an In2 run may be up to 30 mm, no more. wl-pcbr's finish refuses to write a
    longer one (pcbr_finish.IN2_RUN_CAP, pinned here); the grid router keeps its own 20 mm
    (route_carrier.IN2_MAX_RUN), the stricter."""
    import ast

    def const(path, name):
        (node,) = [n for n in ast.parse(path.read_text()).body if isinstance(n, ast.Assign)
                   and any(getattr(t, "id", "") == name for t in n.targets)]
        return ast.literal_eval(node.value)
    assert const(GEN / "pcbr_finish.py", "IN2_RUN_CAP") == IN2_RUN_CAP
    assert const(GEN / "route_carrier.py", "IN2_MAX_RUN") <= IN2_RUN_CAP


def test_in2_runs_are_short_and_adc_miso_uses_in2_only_on_its_i10_leg(facts):
    """R74, R74a: each In2 run is at most 30 mm; ADC_MISO's U14-to-U13 leg is whole without
    In2, so any ADC_MISO In2 copper is on the I10 leg."""
    for net, runs in facts["in2_runs"].items():
        for r in runs:
            assert r["length"] <= IN2_RUN_CAP, (net, r)
    assert "U13.15" in facts["adc_miso_u14_leg_without_in2"], facts


def test_the_in2_planes_have_no_island_and_reach_what_they_reached_without_the_runs(facts):
    """R74, R74a condition 1: the In2 runs cut no +3V3 or +12V region off its vias and pins:
    filled with the runs and without them, each pour's regions reach the same vias and pins,
    and no region reaches none."""
    pl = facts["in2_planes"]
    for net in ("+3V3", "+12V"):
        assert pl["islands"][net] == 0, pl
        assert pl["same_reach"][net], pl
        assert pl["regions"][net] == pl["regions_without_in2_tracks"][net], pl


FEED_LONGER_MAX = 10.0     # mm (ruling R74b)


def test_no_in2_run_cuts_a_feed_below_the_power_width(facts):
    """R74a condition 2 as ruling R74b measures it (the controller, 2026-12-12): with the runs
    in place, every via and drilled pad on the +3V3 and +12V In2 pours is reached from its
    source (U3's VOUT, D1's cathode) through copper at least 0.5 mm wide, the power_width
    floor. The board without the runs passes the same measure, so a failure is the runs'.

    This is a CHANGED criterion. This test first allowed the shortest path through the pour to
    grow by 0.36 mm, and the first complete board failed that: +5.03 mm (11 %) to R52's via,
    and four smaller. R74b replaced it, because path length does not measure a cut: those five
    feeds serve two 4.7 k pull-ups and two bypass capacitors. Growth is still bounded, at 10 mm."""
    pl = facts["in2_planes"]
    for net, n_items in (("+3V3", 37), ("+12V", 3)):
        for which in ("feed_wide_without_in2_tracks", "feed_wide"):
            f = pl[which][net]
            assert f["width_mm"] == 0.5 and f["items"] == n_items and f["source_pieces"] >= 1, f
            assert f["not_reached"] == [], (which, net, f)
        g = pl["feed_path_longer"][net]
        assert g["items"] == n_items and g["unreached"] == [] and g["longest_mm"], (net, g)
        assert g["mm"] <= FEED_LONGER_MAX, (net, g)


@pytest.mark.parametrize("x_end, regions, caught", [
    (165.0, 2, True),       # right across the +3V3 pour: it falls in two
    (163.9, 1, True),       # a neck under 0.5 mm: still one region, so only the width shows it
    (163.5, 1, False),      # a neck over 0.5 mm: no cut by R74b's measure
])
def test_the_feed_measure_catches_a_real_cut(x_end, regions, caught):
    """The negative check R74b asks for: a synthetic In2 track laid across the +3V3 feed at
    y 118, between U3 and the parts north of it, is caught, also where the pour stays
    connected through a neck that is too thin; and a neck that is wide enough is not."""
    r = subprocess.run([KICAD_PY, str(GEN / "judge_carrier.py"), str(PCB), "--cut", "76.0,118.0",
                        f"{x_end},118.0"], check=True, capture_output=True, text=True)
    d = json.loads(r.stdout[r.stdout.index("{"):])
    assert d["regions"] == regions, d
    assert (len(d["wide"]["not_reached"]) >= 20) if caught else d["wide"]["not_reached"] == [], d


def test_unbroken_in1_lies_over_every_in2_run(facts):
    """R74a condition 3: every In2 track's copper, at its full width, lies under In1's GND
    fill. The one exception is the hole In1 must have round a via the run itself ends on: a
    disc of that via's pad radius plus the pour's clearance, 0.3 + 0.2 = 0.5 mm, no more. An
    antipad or a thermal relief of anything else fails, however little of it. (An earlier form
    of this test let 1e-3 mm^2 through, and that hid a real 4e-4 mm^2: the next test.)"""
    for net, e in facts["in2_planes"]["in1_over_in2"].items():
        assert e["own_via_radius_mm"] in ([], [0.5]), (net, e)
        assert e["uncovered_mm2"] == 0 and e["at"] == [], (net, e)


def test_the_in1_measure_catches_a_run_that_clips_a_neighbours_antipad():
    """The negative check for condition 3: ADC_MOSI's first exit from its via at (110.85,
    107.9), as the search drew it, clipped the cusp In1 leaves open between that via's hole and
    CODE6's, 0.86 mm away, by 0.02 mm. pcbr_finish.IN2_EXITS redraws it. Laid back on the
    board, the old exit must fail."""
    r = subprocess.run([KICAD_PY, str(GEN / "judge_carrier.py"), str(PCB), "--in1-over",
                        "ADC_MOSI", "110.85,107.9", "109.7,106.75"],
                       check=True, capture_output=True, text=True)
    d = json.loads(r.stdout[r.stdout.index("{"):])
    assert d["ADC_MOSI"]["uncovered_mm2"] > 0, d["ADC_MOSI"]
    assert d["ADC_MOSI"]["at"] == [[[110.85, 107.9], [109.7, 106.75]]], d["ADC_MOSI"]
    assert d["LC_DRDY"]["uncovered_mm2"] == d["ADC_SCLK"]["uncovered_mm2"] == 0, d


# --- The connector labels on the assembled board ---------------------------------------------

def _labels_of(*extra) -> dict:
    r = subprocess.run([KICAD_PY, str(GEN / "judge_carrier.py"), str(PCB), "--labels", *extra],
                       check=True, capture_output=True, text=True)
    return json.loads(r.stdout[r.stdout.index("{"):])


def _label_faults(d: dict) -> dict:
    """{label: why}. The 12 V, light and load-cell terminals look alike and stand side by
    side, so a label that is hidden, or as near to the next connector, can put a plug in the
    wrong one. A label must be clear by 0.2 mm of every part's courtyard and body (its own
    connector's housing too), pad, mask opening, hole and other silk; be within 4 mm of its
    connector, with every other one at least 1.5 mm farther and 1.75 times as far; and not be
    under PCBWay's smallest legend, 0.8 mm characters with a 0.15 mm line
    (https://www.pcbway.com/capabilities.html, read 2026-12-12)."""
    faults = {}
    for t, e in d["labels"].items():
        # its connector by the schematic's own value ("12V_IN MC1,5/2-G-3,81"), not the generator
        (own,) = [r for r, v in d["connectors"].items() if v.replace("_", " ").startswith(t)]
        near = e["to"][own]
        other = min(v for r, v in e["to"].items() if r != own)
        why = [f"{k} {n}".strip() for k, n in e["hits"]]
        if near > 4 or other < near + 1.5 or other < 1.75 * near:
            why.append(f"{near} mm from {own}, {other} from another")
        if e["size_mm"] < 0.8 or e["line_mm"] < 0.15:
            why.append(f"{e['size_mm']} mm characters, {e['line_mm']} mm line")
        if why:
            faults[t] = why
    return faults


def test_every_connector_label_can_be_read_on_the_assembled_board():
    d = _labels_of()
    assert sorted(d["labels"]) == sorted(OLD_LABELS)
    # every connector on the top side has one (J1, the recorder's socket, is underneath)
    assert len(d["labels"]) == len(d["connectors"]) and "J1" not in d["connectors"]
    assert _label_faults(d) == {}


def test_the_old_label_positions_fail_the_label_test():
    """The negative check: the positions these replaced. Each of the seven that a part covered
    in the render fails, and for a part."""
    faults = _label_faults(_labels_of(json.dumps(OLD_LABELS)))
    for t in ("LOAD CELL", "12V IN", "LIGHT", "FRONT MODULE", "PHOTODIODE", "WITNESS", "SWD"):
        assert any(w.split()[0] in ("courtyard", "body") for w in faults[t]), (t, faults.get(t))
