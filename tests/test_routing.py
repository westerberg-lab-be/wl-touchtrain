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

import kicad_pcb  # noqa: E402
import kicad_pcb as _kicad_pcb_lib  # noqa: E402
_kicad_pcb_lib.LOCAL_FPROOT = Path(__file__).resolve().parents[1] / "hardware" / "lib"  # ruling R80: our library folder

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

def _differences(built: Path, committed: Path) -> list[str]:
    """The names that differ between two copies of the routed directory: files by content,
    links by what they point at. The library tables hold a path relative to their own
    directory, so that path alone is compared as if both stood in the committed place.
    (.kicad_prl is KiCad's own window state; git ignores it.)"""
    def read(d: Path) -> dict:
        lib = os.path.relpath(GEN.parent / "lib", d.resolve())
        out = {}
        for p in sorted(d.iterdir()):
            if p.suffix == ".kicad_prl":
                continue
            if p.is_symlink():
                out[p.name] = ("link", str(p.resolve()))
            else:
                t = p.read_text()
                out[p.name] = t.replace(lib, "<lib>") if p.name.endswith("lib-table") else t
        return out
    a, b = read(built), read(committed)
    return sorted(n for n in a.keys() | b.keys() if a.get(n) != b.get(n))


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("build") / "routed"
    subprocess.run([KICAD_PY, str(GEN / "route_carrier.py"), "build", "--out", str(out)],
                   check=True, capture_output=True, cwd=REPO)
    return out


def test_the_routed_board_is_what_the_build_writes_from_the_route_file(built):
    """route_carrier.py build, run again from the committed sources and route file, writes
    the committed board byte for byte (so nobody edited it, and the route file is not stale:
    the build refuses a route file stamped for another placement, rules or special copper),
    and every other file in routed/ too: the rules and the project decide what DRC reports."""
    assert (built / "carrier.kicad_pcb").read_text() == PCB.read_text()
    assert {"carrier.kicad_dru", "carrier.kicad_pro", "carrier.kicad_sch", "sheets",
            "fp-lib-table", "sym-lib-table"} <= {p.name for p in ROUTED.iterdir()}
    assert _differences(built, ROUTED) == []


def _project_stub(tmp_path: Path) -> str:
    from kicad_sch import write_project_stub
    import kicad_sch as _kicad_sch_lib  # noqa: E402
    _kicad_sch_lib.LOCAL_SYMDIR = Path(__file__).resolve().parents[1] / "hardware" / "lib"  # ruling R80: our library folder
    write_project_stub(tmp_path / "stub.kicad_pro")
    return (tmp_path / "stub.kicad_pro").read_text()


def test_the_project_files_are_the_generators_stub(tmp_path):
    """A .kicad_pro can set any DRC check to "ignore", and then the gate below passes on a
    board that fails it. Both project files say nothing at all, so DRC runs on KiCad's
    defaults plus carrier.kicad_dru."""
    stub = _project_stub(tmp_path)
    assert json.loads(stub) == {"board": {}, "schematic": {}}
    for d in (CARRIER, ROUTED):
        assert (d / "carrier.kicad_pro").read_text() == stub, d


def test_a_changed_project_or_rules_file_is_caught(built, tmp_path):
    """The negative check: a project that ignores clearance, and a rules file with one rule
    gone, each show up in the comparison above; and DRC's own report would name the check."""
    bad = built.parent / "tampered"        # beside the build, so its relative paths hold
    shutil.copytree(built, bad, symlinks=True)
    assert _differences(bad, ROUTED) == []
    (bad / "carrier.kicad_pro").write_text(json.dumps(
        {"board": {"design_settings": {"rule_severities": {"clearance": "ignore"}}},
         "schematic": {}}))
    assert _differences(bad, ROUTED) == ["carrier.kicad_pro"]
    assert (bad / "carrier.kicad_pro").read_text() != _project_stub(tmp_path)
    ignored = {c["key"] for c in _drc(bad / "carrier.kicad_pcb",
                                      tmp_path / "drc.json")["ignored_checks"]}
    assert ignored == IGNORED_BY_KICAD | {"clearance"}
    rules = (bad / "carrier.kicad_dru").read_text()
    (bad / "carrier.kicad_dru").write_text(rules[:rules.rindex("(rule ")])
    assert _differences(bad, ROUTED) == ["carrier.kicad_dru", "carrier.kicad_pro"]


# What KiCad 10 leaves out of DRC when the project says nothing.
IGNORED_BY_KICAD = {"missing_courtyard", "track_not_centered_on_via",
                    "tuning_profile_track_geometries", "footprint_filters_mismatch",
                    "footprint_type_mismatch"}


def test_drc_ran_every_check_kicad_runs_by_default(drc):
    assert {c["key"] for c in drc["ignored_checks"]} == IGNORED_BY_KICAD


def test_the_routed_board_has_the_placements_footprints_where_the_placement_put_them():
    assert _footprints(PCB.read_text()) == _footprints(PLACED.read_text())


# The labels' positions before 2026-12-12, which parts covered (the negative check below). DOSE
# and WITNESS went with J6 and J7 (R77, the fibre revision); STATUS came with J14 (R79). R84 moved
# the bottom row down 37 mm and J2, J9, J10 and J11 across (gen_carrier_pcb.PLACEMENT): their four
# old labels moved with them, so each stays where it was against its own connector.
OLD_LABELS = {
    "12V IN": (89.0, 119.5, 0, 1.0), "CAMERA": (137.5 + 5.5, 150.4 + 37, 0, 1.0),
    "LIGHT": (89.0, 151.2, 0, 1.0), "LOAD CELL": (92.0, 99.5, 0, 1.0),
    "PHOTODIODE": (153.0 + 3.0, 155.2 + 37, 0, 1.0),
    "FRONT MODULE": (112.0 + 7.5, 156.3 + 37, 0, 1.0),
    "USB": (89.0 + 8.8, 159.0 + 37, 0, 1.0), "MASS": (121.0, 73.5, 0, 1.0),
    "BARCODE": (158.8, 73.5, 0, 1.0), "SWD": (105.8, 94.2, 0, 1.0)}
LABELS = sorted(OLD_LABELS) + ["STATUS"]


def _without_labels(text: str) -> str:
    """route_carrier.without_silk_text, written again here (that file needs KiCad's Python)."""
    return re.sub(r'(?m)^\t\(gr_text "[^\n]*\n(?:\t\t(?!\(layer)[^\n]*\n)*'
                  r'\t\t\(layer "[FB]\.SilkS"\)\n(?:\t\t[^\n]*\n)*\t\)\n', "", text)


def _without_notes(text: str) -> str:
    """The other half of route_carrier.routing_text: what each BOM note says, not that it is
    there."""
    return re.sub(r'(?m)^(\t\t\(property "BOM Comments" )"(?:[^"\\\n]|\\.)*"$', r'\1""', text)


# The pin key (R76) on the three terminal blocks a person wires.
KEY = {"WL-TOUCHTRAIN CARRIER REV 1": (None, []),        # the board's name, then each block's pins
       "12V IN: 1 +12V, 2 GND": ("J4", ["VIN_12V_RAW", "GND"]),
       "LIGHT: 1 +12V, 2 RED, 3 AMBER, 4 GREEN":
           ("J5", ["+12V", "LIGHT_R_SINK", "LIGHT_A_SINK", "LIGHT_G_SINK"]),
       "LOAD CELL: 1 E+, 2 E-, 3 S+, 4 S-, 5 SHIELD":
           ("J13", ["+3V3", "GND", "LC_SIG_P", "LC_SIG_N", "GND"])}
def _footprint_blocks(text: str) -> dict:
    out = {}
    for m in re.finditer(r'(?m)^\t\(footprint "', text):
        block = kicad_pcb._find_balanced(text, m.start() + 1)
        out[re.search(r'\(property "Reference" "([^"]+)"', block).group(1)] = block
    return out


def test_the_route_was_searched_on_this_board_and_carries_nothing():
    """The fibre revision's route (Task 7) was searched on today's placement, with the SMA jacks
    in place: freerouting.json records no `carry` (ruling R76 carried the route searched on the
    BNC board; R77 retired two of those jacks and R84 moved the bottom row), and build redraws no
    run beside a jack."""
    import ast
    doc = json.loads((CARRIER / "routes" / "freerouting.json").read_text())
    assert "carried" not in doc
    src = (GEN / "route_carrier.py").read_text()
    (node,) = [n for n in ast.parse(src).body if isinstance(n, ast.AnnAssign)
               and getattr(n.target, "id", "") == "JACK_REDRAWS"]
    assert ast.literal_eval(node.value) == []


def test_the_stamp_leaves_out_what_the_bom_notes_say_and_nothing_else():
    """Rewording a note keeps the stamp. Losing the property, renaming it, or changing any
    other property (an MPN, a value) does not. Every part has a note, and all are found; the
    fifteen footprints with none (thirteen mounting holes since the final review's H13; twelve
    after R84's bottom-row posts; two spark gaps) are on no BOM."""
    text = PLACED.read_text()
    bare = _without_notes(text)
    assert bare.count('(property "BOM Comments" ""\n') == text.count('(property "BOM Comments"')
    assert len(re.findall(r'\n\t\(footprint "', text)) - text.count('(property "BOM Comments"') == 15
    for old, new, same in (("ORIENTATION: module pad A1", "ORIENTATION: pad A1", True),
                           ('(property "BOM Comments" "0603', '(property "Comments" "0603', False),
                           ('(property "MPN" "ESQ-120-23-G-D"', '(property "MPN" "X"', False),
                           ('(property "Value" "1k"', '(property "Value" "2k2"', False)):
        assert old in text, old
        assert (_without_notes(text.replace(old, new, 1)) == bare) is same, old


def test_the_stamp_leaves_out_the_boards_labels_and_nothing_else():
    """Moving a label keeps the stamp; a footprint, the outline, another layer's text or a
    footprint's own silk does not."""
    text = PLACED.read_text()
    bare = _without_labels(text)
    assert text.count('\t(gr_text "') - bare.count('\t(gr_text "') == len(LABELS) + len(KEY)
    assert len(re.findall(r'(?m)^\t\(gr_text ', bare)) == 2       # Cmts.User and Dwgs.User
    for old, new, same in (("(at 89.5 128.7 0)", "(at 89.6 128.7 0)", True),
                           ("(end 165.0 205.5)", "(end 165.1 205.5)", False),     # R84
                           ('(gr_text "CM5 IO Board', '(gr_text "The CM5 IO Board', False),
                           ('(footprint "', '(footprint "x', False),
                           ('(layer "F.SilkS")', '(layer "B.SilkS")', False)):
        assert old in text
        assert (_without_labels(text.replace(old, new, 1)) == bare) is same, old


def test_the_route_files_are_stamped_for_the_committed_placement_rules_and_code():
    """special.json was searched by today's route_carrier.py for today's placement (less its
    labels and BOM notes, which no router reads) and rules; freerouting.json was routed on top of exactly
    that special copper."""
    import hashlib

    def sha(t: str) -> str:
        return hashlib.sha256(t.encode()).hexdigest()
    import gen_carrier_pcb as gen
    board, _ = gen.build()
    special = json.loads((CARRIER / "routes" / "special.json").read_text())
    routed = json.loads((CARRIER / "routes" / "freerouting.json").read_text())
    for doc in (special, routed):
        assert doc["stamp"]["placement_less_labels_and_notes_sha256"] == sha(
            _without_notes(_without_labels(board.render())))
        assert doc["stamp"]["rules_sha256"] == sha(gen.rules_text())
    src = (GEN / "route_carrier.py").read_text()
    code = src[src.index("NM = 1_000_000"):src.index("# Polygons: keepouts, rule areas and pours")]
    assert special["stamp"]["code_sha256"] == sha(code)
    body = {k: special[k] for k in ("tracks", "vias", "removed")}
    assert routed["stamp"]["special_sha256"] == sha(json.dumps(body, sort_keys=True))
    assert routed["tracks"] and routed["vias"] and routed["stitch"]


def test_special_json_is_what_the_search_finds(tmp_path):
    """Searched again and compared to the byte. The stamps hold only what the search was run on,
    and a hand edit can set freerouting.json's hash of the copper as well: narrower clamp stubs
    with the hashes put right once passed every other test here. About 40 s of CPU."""
    out = tmp_path / "special.json"
    r = subprocess.run([KICAD_PY, str(GEN / "route_carrier.py"), "special", "--out", str(out)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    assert out.read_bytes() == (CARRIER / "routes" / "special.json").read_bytes()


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


def test_the_route_files_name_the_pinned_wl_pcbr_and_freerouting():
    """pcbr.json was searched by the wl-pcbr commit that wl.yaml pins; and route_carrier takes
    no Freerouting jar but the pinned release's, by its sha256 and not by its name."""
    manifest = (REPO / "wl.yaml").read_text()
    pin = re.search(r"- name: wl-pcbr\n(?:    .*\n)*?    pinned_at: ([0-9a-f]{40})\n", manifest).group(1)
    # pcbr_finish writes no pcbr.json when finish left nothing open (the fibre revision's
    # search, Task 7 fix round 1); then no net may be open
    pcbr = CARRIER / "routes" / "pcbr.json"
    if pcbr.exists():
        assert json.loads(pcbr.read_text())["stamp"]["wl_pcbr"] == pin
    else:
        routed = json.loads((CARRIER / "routes" / "freerouting.json").read_text())
        assert all(f["joined"] for f in routed["finished"]), routed["finished"]
    src = (GEN / "route_carrier.py").read_text()
    jar = re.search(r'^FREEROUTING_JAR_SHA256 = "([0-9a-f]{64})"$', src, re.M).group(1)
    fr = json.loads((CARRIER / "routes" / "freerouting.json").read_text())["freerouting"]
    assert fr == {"jar": "freerouting-2.6.0.jar", "sha256": jar}
    assert re.search(r'- name: freerouting\n    constraint: "==2\.6\.0"', manifest)


def test_the_route_file_was_written_by_the_search_with_the_jars_hash():
    """The fibre revision's search (Task 7) recorded the jar's name and sha256 itself, so its
    route file says nothing of `record-jar`, which added a hash to the first search's file."""
    doc = json.loads((CARRIER / "routes" / "freerouting.json").read_text())
    assert "record-jar" not in doc["what"] and "added after the search" not in doc["what"]
    assert doc["freerouting"]["sha256"] and doc["max_passes"] >= 1


def test_record_jar_refuses_a_jar_that_only_has_the_right_name(tmp_path):
    (tmp_path / "freerouting-2.6.0.jar").write_bytes(b"not the jar")
    route = CARRIER / "routes" / "freerouting.json"
    before = route.read_bytes()
    r = subprocess.run([KICAD_PY, str(GEN / "route_carrier.py"), "record-jar", "--jar",
                        str(tmp_path / "freerouting-2.6.0.jar"), "--was", str(route)],
                       capture_output=True, text=True)
    assert r.returncode and "is not freerouting-2.6.0.jar" in r.stderr
    assert route.read_bytes() == before


def test_route_refuses_a_jar_that_only_has_the_right_name(tmp_path):
    (tmp_path / "freerouting-2.6.0.jar").write_bytes(b"not the jar")
    before = (CARRIER / "routes" / "freerouting.json").read_bytes()
    r = subprocess.run([KICAD_PY, str(GEN / "route_carrier.py"), "route", "--jar",
                        str(tmp_path / "freerouting-2.6.0.jar")], capture_output=True, text=True)
    assert r.returncode and "is not freerouting-2.6.0.jar" in r.stderr
    assert (CARRIER / "routes" / "freerouting.json").read_bytes() == before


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
    # R84: J11 moved with the bottom row; the final review 1.26 mm further right (ROW_SHIFT),
    # from (140.5, 195.0) and (145.58, 195.0)
    j11 = {"SG1": (141.76, 195.0), "SG2": (146.84, 195.0)}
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


def _fibre_refs() -> dict:
    """The fibre parts' designators by role, from the fibre sheet's generator."""
    import gen_carrier_fibre
    return gen_carrier_fibre.build()[1]


def test_status_usb_data_pads_reach_their_esd_before_the_mcp2221a(facts):
    """R79, as K2 for J2: each of the status USB-C's data pads (through its own pad of the same
    net) meets the TPD2E2U06's IO pad first, not the MCP2221A."""
    f = _fibre_refs()
    j, esd = f["JUSB_STAT"], f["USB_STAT_ESD"]
    want = {"USB_STAT_DP": [f"{esd}.3"], "USB_STAT_DM": [f"{esd}.5"]}
    assert sorted(facts["usb_stat"]) == sorted(f"{j}.{p}" for p in ("A6", "A7", "B6", "B7"))
    for pad, u in facts["usb_stat"].items():
        assert u["first_pads"] == want[u["net"]], (pad, u)


BYPASS_LEAD_MAX = 20.0      # mm: the contract (spec s2), "100 nF to pin 3, leads <= 20 mm"


def test_each_receivers_bypass_track_is_at_most_20_mm(facts):
    """Each receiver's 100 nF: the track from its VCC pin (2) to the capacitor, and from the
    capacitor's GND pad to the receiver's pin 3 (the contract: "100 nF pin 2 to pin 3"; not to
    pin 7, its other GND pin), each at most 20 mm of copper (a plane does not count: both legs
    are tracks)."""
    f = _fibre_refs()
    assert sorted(facts["rx_bypass"]) == sorted((f["WIT_RX"], f["STAT_RX"]))
    for rx in ("WIT_RX", "STAT_RX"):
        b = facts["rx_bypass"][f[rx]]
        assert b["cap"] == f[f"{rx}_C"], b
        assert b["gnd_pin"] == f"{f[rx]}.3 GND", b
        for leg in ("vcc_mm", "gnd_mm"):
            assert b[leg] is not None and b[leg] <= BYPASS_LEAD_MAX, (rx, leg, b)


MCP_BYPASS_MAX = 5.0       # mm: the final review's bound for the MCP2221A's capacitors


def test_each_mcp2221a_capacitor_has_its_own_short_track_to_its_pin(facts):
    """The final review: the 470 nF at VUSB (pin 11; DS20005565C s1.6.2.1, p.17) and the
    100 nF at VDD (pin 1; s1.6, p.16, "locally bypassed"), each joined to its own pin by at
    most 5 mm of track, measured as the receivers' bypass is (a plane does not count)."""
    f = _fibre_refs()
    u = f["USBSER"]
    assert sorted(facts["mcp_bypass"]) == sorted((f["USBSER_C"], f["USBSER_C_VDD"]))
    for cap, pin in (("USBSER_C", "11"), ("USBSER_C_VDD", "1")):
        m = facts["mcp_bypass"][f[cap]]
        assert m["pin"] == f"{u}.{pin}", m
        assert m["mm"] is not None and m["mm"] <= MCP_BYPASS_MAX, (cap, m)


def test_the_judge_measures_the_outline_the_placement_draws(facts):
    """R84 grew the board 37 mm down: the judge reads the outline (for the edge stitching) from
    the board, not from a copy of the old one."""
    import gen_carrier_pcb as gen
    assert tuple(facts["outline"]) == tuple(gen.OUTLINE)


def test_pd_inn_is_short_on_f_cu_with_no_other_routing_within_1_mm(facts):
    p = facts["pd_inn"]
    assert p["layers"] == ["F.Cu"] and p["vias"] == 0 and p["length"] <= 10.0, p
    assert p["other_routing_within_1mm"] == [], p


POWER_NETS = ("+12V", "VIN_12V_RAW", "VIN_12V_FUSED", "+5V", "LIGHT_R_SINK", "LIGHT_G_SINK",
              "LIGHT_A_SINK",
              # the fibre revision: the regulator's output and the reward LED's switched loop
              "+5V_FIB", "FIB_LED_A", "FIB_LED_K")


def test_power_nets_are_at_least_0_5_mm_wide(facts):
    import ast
    src = (GEN / "route_carrier.py").read_text()
    (node,) = [n for n in ast.parse(src).body if isinstance(n, ast.Assign)
               and any(getattr(t, "id", "") == "POWER_NETS" for t in n.targets)]
    assert ast.literal_eval(node.value) == POWER_NETS      # Freerouting's power class
    assert set(POWER_NETS) <= set(facts["power_min_width"]), facts["power_min_width"]
    for net, w in facts["power_min_width"].items():
        assert w is None or w >= 0.5 - 1e-9, (net, w)
    for net in ("+5V_FIB", "FIB_LED_A", "FIB_LED_K"):     # routed, so measured
        assert facts["power_min_width"][net] is not None, net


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


def _runs_with(net: str, *lines) -> list[dict]:
    """The judge's runs of `net` on the committed board with more In2 tracks of it laid in, in
    board with no hole or In2 track near (KiCad gives a track that meets another net that net)."""
    pts = [f"{x},{y}" for line in lines for x, y in line]
    r = subprocess.run([KICAD_PY, str(GEN / "judge_carrier.py"), str(PCB), "--in2-runs", net, *pts],
                       check=True, capture_output=True, text=True)
    return json.loads(r.stdout[r.stdout.index("{"):])[net]


# Task 7 fix round 1: 1.5 mm left and 2.5 mm down of where they were, and on ADC_SCLK, to stay in
# clear In2 on the fibre revision's board (the old lines met a CAM_FRAME via, and ADC_MISO has an
# In2 run of its own now). The final review: on ADC_MOSI, at the same places, because the final
# route gave ADC_SCLK an In2 run of its own (the judge reported it as a third run). ADC_MOSI has
# no In2 copper and no via on the board.
@pytest.mark.parametrize("second, whole", [
    (((141.55, 108.55), (141.55, 124.5)), True),    # ends 0.07 mm apart, copper overlapping
    (((133.5, 108.6), (133.5, 124.5)), True),       # a tee on the middle of the first
    (((141.9, 108.5), (141.9, 124.5)), False),      # a real gap: two runs
])
def test_pieces_whose_copper_overlaps_are_one_in2_run(second, whole):
    """The negative check: two ADC_MOSI pieces that touch without sharing an end, 16 mm each,
    are one run over the 30 mm cap. Joined by their ends only, as the judge once did, they were
    two runs under it (and LC_DRDY's one 26.3 mm run was reported as 2.657 and 23.565). The net
    is one with no In2 run of its own on the board (ADC_MISO, until the fibre revision's search
    gave it one, Task 7 fix round 1; then ADC_SCLK, until the final route gave it one)."""
    runs = _runs_with("ADC_MOSI", ((125.5, 108.5), (141.5, 108.5)), second)
    if whole:
        (r,) = runs
        assert r["pieces"] == 2 and r["length"] > IN2_RUN_CAP, r
    else:
        assert len(runs) == 2 and all(r["length"] < IN2_RUN_CAP for r in runs), runs


IN2_WINDOW = (95.0, 88.0, 122.0, 112.0)     # floorplan s5: In2 signal copper only inside it


def _outside(runs: list[dict]) -> list[dict]:
    x0, y0, x1, y1 = IN2_WINDOW
    return [r for r in runs if r["extent"][0] < x0 or r["extent"][1] < y0
            or r["extent"][2] > x1 or r["extent"][3] > y1]


def test_every_in2_run_lies_in_floorplans_window(facts):
    """floorplan s5: In2 carries signals only at x 95-122, y 88-112. Every run's copper, at
    its full width, lies inside, and the routers are held to the same window."""
    import ast
    assert facts["in2_runs"], "no In2 run measured"
    for net, runs in facts["in2_runs"].items():
        assert _outside(runs) == [], (net, runs)
    src = (GEN / "route_carrier.py").read_text()
    (node,) = [n for n in ast.parse(src).body if isinstance(n, ast.Assign)
               and any(getattr(t, "id", "") == "IN2_AREA" for t in n.targets)]
    assert ast.literal_eval(node.value) == IN2_WINDOW


def test_the_window_check_catches_a_run_whose_edge_leaves_it():
    """The negative check: a track with its centre line inside the window and 0.05 mm of its
    copper outside is caught; one that stops on the line is not. ADC_MOSI has no In2 run of
    its own on the board (ADC_MISO, the net here until Task 7 fix round 1, has one now, and so
    has ADC_SCLK, the net here until the final route), and y 100.5 is clear In2 to the window's
    edge (at y 100 the track met GND copper there)."""
    (r,) = _runs_with("ADC_MOSI", ((118.0, 100.5), (121.95, 100.5)))
    assert _outside([r]) == [r], r
    (r,) = _runs_with("ADC_MOSI", ((118.0, 100.5), (121.9, 100.5)))
    assert _outside([r]) == [], r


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
    # +3V3: 37 on the first board; 43 since the fibre revision (Task 7's search, with U19, R61 to
    # R65 and the regulator room's vias on the pour); 42 on the final route (seed 2 and wl-pcbr,
    # the final review): 41 vias and J13.1, against 42 and J13.1, one via fewer: C33's fanout,
    # which the final review replaced with a track to its own pin when C33 moved to VUSB (R88)
    for net, n_items in (("+3V3", 42), ("+12V", 3)):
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
    """The negative check for condition 3: an In2 run that leaves its own via and grazes a
    neighbour's antipad must fail, by an area under 1e-3 mm^2, the size of the real one the
    first board had (ADC_MOSI's exit from (110.85, 107.9) across the cusp beside CODE6's via,
    about 4e-4 mm^2). That via went with the first board's search (Task 7 fix round 1: ADC_MOSI's
    U13-to-U14 leg is special F.Cu copper now). Here a CODE9 run, 1.8006 mm long, starts in
    CODE9's own via at (97.2882, 99.7922), so the own-via exemption takes the hole round it (the
    run's raw uncovered area is ~0.12 mm^2), and passes 0.597 mm from CODE12_MCU's via at
    (98.204, 101.149), on its right: its 0.1 mm half width reaches 0.003 mm into that via's
    0.5 mm In1 antipad. CODE9 has no In2 run of its own, and its via no other hole within 2 mm
    but that one. (Until the final review the run was ADC_MOSI's, from its via at
    (104.28, 91.843) past CODE15's at (104.39, 93.248), the same length, gap and side; the final
    route has no ADC_MOSI via, and no via pair at that offset, so the run was turned about the
    new via, not moved.) The board's own In2 runs are covered."""
    a, c = (97.2882, 99.7922), (97.682, 101.549)
    r = subprocess.run([KICAD_PY, str(GEN / "judge_carrier.py"), str(PCB), "--in1-over",
                        "CODE9", f"{a[0]},{a[1]}", f"{c[0]},{c[1]}"],
                       check=True, capture_output=True, text=True)
    d = json.loads(r.stdout[r.stdout.index("{"):])
    e = d["CODE9"]
    assert 0 < e["uncovered_mm2"] < 1e-3, e
    assert e["at"] == [[list(a), list(c)]], e
    assert e["own_via_radius_mm"] == [0.5] and e["raw_mm2"] > 0.1, e     # the exemption ran
    assert d["LC_DRDY"]["uncovered_mm2"] == 0, d
    assert d["ADC_MISO"]["uncovered_mm2"] == 0 and d["ADC_SCLK"]["uncovered_mm2"] == 0, d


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
    named = d.get("named", {})
    for t, e in d["labels"].items():
        # its connector by the schematic's own value ("12V_IN MC1,5/2-G-3,81"), not the generator;
        # the status USB-C is J2's part, so its label names its role (judge NAMED_LABELS), and
        # USB is then J2's
        (own,) = [named[t]] if t in named else [
            r for r, v in d["connectors"].items()
            if v.replace("_", " ").startswith(t) and r not in named.values()]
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
    assert sorted(d["labels"]) == sorted(LABELS)
    assert d["named"] == {"STATUS": _fibre_refs()["JUSB_STAT"]}      # R79: J2's part, by role
    # every connector on the top side has one (J1, the recorder's socket, is underneath)
    assert len(d["labels"]) == len(d["connectors"]) and "J1" not in d["connectors"]
    assert _label_faults(d) == {}


def test_the_pin_key_is_readable_and_says_what_the_netlist_says():
    """The board's name, and which pin is which on J4, J5 and J13 (a wrong wire there puts 12 V
    on the load cell or the lamp's sinks). Each line meets the same room and size rules as a
    connector's label, names its connector as the label does, and gives each pin, in order, the
    name of the net the routed board has on it."""
    d = _labels_of()
    assert sorted(d["key"]) == sorted(KEY)
    for t, e in d["key"].items():
        assert e["hits"] == [] and e["size_mm"] >= 1.0 and e["line_mm"] >= 0.15, (t, e)
    says = {"+12V": ("VIN_12V_RAW", "+12V"), "GND": ("GND",), "RED": ("LIGHT_R_SINK",),
            "AMBER": ("LIGHT_A_SINK",), "GREEN": ("LIGHT_G_SINK",), "E+": ("+3V3",), "E-": ("GND",),
            "S+": ("LC_SIG_P",), "S-": ("LC_SIG_N",), "SHIELD": ("GND",)}
    blocks = _footprint_blocks(PCB.read_text())
    for t, (ref, want) in KEY.items():
        if ref is None:
            continue
        name, pins = t.split(": ")
        assert d["connectors"][ref].replace("_", " ").startswith(name)
        nets = {re.match(r'\(pad "(\d)" ', c).group(1):
                re.search(r'\(net (?:\d+ )?"([^"]+)"\)', c).group(1)
                for c in kicad_pcb._split_children(blocks[ref]) if c.startswith('(pad "')}
        assert [nets[str(k + 1)] for k in range(len(want))] == want and len(nets) == len(want), ref
        for k, pin in enumerate(pins.split(", ")):
            n, word = pin.split(" ")
            assert n == str(k + 1) and want[k] in says[word], (t, pin)


def test_the_old_label_positions_fail_the_label_test():
    """The negative check: the positions these replaced. Each of the six that a part covered
    in the render fails, and for a part (seven until WITNESS went with J7, R77)."""
    faults = _label_faults(_labels_of(json.dumps(OLD_LABELS)))
    for t in ("LOAD CELL", "12V IN", "LIGHT", "FRONT MODULE", "PHOTODIODE", "SWD"):
        assert any(w.split()[0] in ("courtyard", "body") for w in faults[t]), (t, faults.get(t))
