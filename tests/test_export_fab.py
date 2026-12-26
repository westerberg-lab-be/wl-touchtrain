"""The fab outputs, hardware/carrier/fab/ (hardware/gen/export_fab.py fab): the committed files
are the ones the committed board gives, and the exporter refuses a board it must not export.

The first follows wl-sync's tests/hardware/test_export_fab.py (a49ee29),
test_committed_outputs_are_the_boards: without it a re-routed board leaves the old Gerbers in
the folder that PCBWay is sent.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CARRIER = REPO / "hardware" / "carrier"
ROUTED = CARRIER / "routed"
FAB = CARRIER / "fab"
sys.path.insert(0, str(REPO / "hardware" / "gen"))

import export_fab as ef  # noqa: E402

pytestmark = pytest.mark.skipif(not Path(ef.KICAD_CLI).exists(), reason="kicad-cli not found")


def _stale(fresh: Path, committed: Path) -> list[str]:
    """The fab files that differ. DRC stamps its report with the time, and nothing else in any
    of them may differ."""
    def read(p: Path):
        if p.name != "drc.json":
            return p.read_bytes()
        d = json.loads(p.read_text())
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT[\d:]+.*", d.pop("date"))
        return d
    return [f for f in ef.expected_files() if read(fresh / f) != read(committed / f)]


def _board_copy(tmp: Path, change=lambda t: t) -> Path:
    """The routed board with `change` made to its text, and what DRC reads beside it."""
    d = tmp / "routed"
    d.mkdir()
    for n in ("carrier.kicad_dru", "carrier.kicad_pro", "fp-lib-table", "sym-lib-table"):
        shutil.copy(ROUTED / n, d / n)
    for n in ("carrier.kicad_sch", "sheets"):
        (d / n).symlink_to(CARRIER / n)
    text = (ROUTED / "carrier.kicad_pcb").read_text()
    (d / "carrier.kicad_pcb").write_text(change(text))
    return d / "carrier.kicad_pcb"


@pytest.fixture(scope="module")
def fresh(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("fab")
    ef.fab(force=False, out=out)
    return out


def test_the_fab_folder_holds_what_the_exporter_writes_and_nothing_else(fresh):
    for d in (fresh, FAB):
        assert sorted(p.name for p in d.iterdir()) == ef.expected_files(), d


def test_committed_outputs_are_the_boards(fresh):
    """Exported again from the committed board and schematic, every file is byte-identical to
    the committed one, but for the date in drc.json."""
    assert _stale(fresh, FAB) == [], "run hardware/gen/export_fab.py fab"


def test_a_board_that_moved_on_makes_the_outputs_stale(tmp_path):
    """The negative check: move one via 0.05 mm on the board and the committed files no longer
    match it: the copper it joins, the drill file and the archive PCBWay gets."""
    def move(text: str) -> str:
        m = re.search(r"\n\t\(via\n\t\t\(at ([\d.]+) ([\d.]+)\)", text)
        return text[:m.start(1)] + f"{float(m.group(1)) + 0.05:g}" + text[m.end(1):]
    out = tmp_path / "fab"
    ef.fab(force=True, pcb=_board_copy(tmp_path, move), out=out)
    stale = _stale(out, FAB)
    assert {"carrier-F_Cu.gtl", "carrier-B_Cu.gbl", "carrier-PTH.drl",
            "carrier-gerber.zip"} <= set(stale), stale
    assert "carrier-Edge_Cuts.gm1" not in stale and "carrier-bom-pcbway.csv" not in stale, stale


def test_a_difference_from_the_schematic_stops_the_export(tmp_path):
    """One footprint's value changed on the board: DRC has no error, only a parity fault, and
    nothing but the report is written."""
    def change(text: str) -> str:
        new = re.sub(r'(\(property "Value" ")1k(")', r"\g<1>2k2\2", text, count=1)
        assert new != text
        return new
    out = tmp_path / "fab"
    with pytest.raises(SystemExit, match=r"^not writing fab outputs: \d+ difference"):
        ef.fab(force=False, pcb=_board_copy(tmp_path, change), out=out)
    assert [p.name for p in out.iterdir()] == ["drc.json"]


@pytest.mark.parametrize("force", [False, True])
def test_a_drc_that_does_not_run_stops_the_export(tmp_path, monkeypatch, force):
    """With the last run's clean report already there, as it always is: kicad-cli fails, and
    the old report neither passes for a new one nor survives. --force does not help."""
    out = tmp_path / "fab"
    out.mkdir()
    shutil.copy(FAB / "drc.json", out / "drc.json")
    monkeypatch.setattr(ef, "KICAD_CLI", shutil.which("false"))
    with pytest.raises(SystemExit, match="DRC did not run"):
        ef.fab(force=force, out=out)
    assert list(out.iterdir()) == []


def test_a_board_with_no_schematic_beside_it_is_not_exported(tmp_path):
    """kicad-cli then reports no parity fault at all, so silence would read as a pass."""
    pcb = _board_copy(tmp_path)
    pcb.with_suffix(".kicad_sch").unlink()
    with pytest.raises(SystemExit, match="no schematic beside"):
        ef.fab(force=False, pcb=pcb, out=tmp_path / "fab")


# ---- every copper layer goes out: wl-pcbr's tests (28e0ccf), on this board --------------------
FOUR = ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"]
SIX = ["F.Cu", "In1.Cu", "In2.Cu", "In3.Cu", "In4.Cu", "B.Cu"]
ROWS = '(8 "In3.Cu" signal)\n\t\t(10 "In4.Cu" signal)\n\t\t'


def table(*names: str) -> str:
    rows = "".join(f'\t\t({2 * i} "{n}" signal)\n' for i, n in enumerate(names))
    return f'(kicad_pcb\n\t(layers\n{rows}\t\t(37 "F.SilkS" user "F.Silkscreen")\n\t)\n)\n'


def _six(rows: str = ROWS):
    """A change to the board's text: In3 and In4 in its layer table as `rows`, and one track of
    its own on each."""
    def change(text: str) -> str:
        assert ef.copper_layers(text) == FOUR
        row = '(6 "In2.Cu" '
        assert text.count(row) == 1
        text = text.replace(row, rows + row)
        tracks = "".join(
            f'\t(segment (start 125 {125 + i}) (end 127.{i} {125 + i}) (width 0.2) '
            f'(layer "In{i}.Cu") (net 0) (uuid "00000000-0000-4000-8000-00000000000{i}"))\n'
            for i in (3, 4))
        return text[:text.rstrip().rindex(")")] + tracks + ")\n"
    return change


@pytest.mark.parametrize("names", [["F.Cu", "B.Cu"], FOUR, SIX])
def test_copper_layers_come_from_the_board(names):
    assert ef.copper_layers(table(*names)) == names
    assert len([f for f in ef.gerber_files(names) if "_Cu." in f]) == len(names)


@pytest.mark.parametrize("names", [["F.Cu"], ["F.Cu", "In1.Cu", "In3.Cu", "B.Cu"], []])
def test_a_layer_table_it_cannot_name_is_refused(names):
    with pytest.raises(ef.FabError):
        ef.copper_layers(table(*names))
    with pytest.raises(ef.FabError):
        ef.copper_layers("(kicad_pcb)")


def test_a_pad_that_lists_every_inner_layer_is_not_copper_on_them():
    """KiCad's own mounting-hole footprints list In1 to In30 on any board."""
    every = " ".join(f'"In{i}.Cu"' for i in range(1, 31))
    text = table(*FOUR)
    text = (text[:text.rindex(")")] + f'\t(footprint "MountingHole"\n\t\t(pad "" np_thru_hole '
            f'circle (layers "*.Cu" {every})))\n)\n')
    assert ef.copper_layers(text) == FOUR
    track = '\t(segment (start 0 0) (end 1 1) (width 0.2) (layer "In3.Cu") (net 0))\n'
    with pytest.raises(ef.FabError, match="In3.Cu.*does not declare"):
        ef.copper_layers(text[:text.rindex(")")] + track + ")\n")


def test_no_copper_of_a_six_layer_board_is_lost(tmp_path):
    """Each planted inner track is looked for in its own Gerber, in the zip that is sent."""
    out = tmp_path / "fab"
    ef.fab(force=True, pcb=_board_copy(tmp_path, _six()), out=out)
    with zipfile.ZipFile(out / "carrier-gerber.zip") as z:
        assert len([n for n in z.namelist() if "_Cu." in n]) == 6
        for i in (3, 4):
            assert f"X127{i}00000Y" in z.read(f"carrier-In{i}_Cu.g{i}").decode()


def _old_zip(out: Path) -> Path:
    out.mkdir()
    (out / "carrier-gerber.zip").write_bytes(b"old")
    return out / "carrier-gerber.zip"


def test_undeclared_copper_is_refused_and_no_old_zip_is_left(tmp_path):
    old = _old_zip(tmp_path / "fab")
    with pytest.raises(ef.FabError, match="In3.Cu.*does not declare"):
        ef.fab(force=True, pcb=_board_copy(tmp_path, _six("")), out=old.parent)
    assert not old.exists()


def test_a_layer_list_shorter_than_kicads_count_is_refused(tmp_path, monkeypatch):
    """The planted fault is the old one: a list of four for a board of six."""
    pcb = _board_copy(tmp_path, _six())
    old = _old_zip(tmp_path / "fab")
    monkeypatch.setattr(ef, "copper_layers", lambda text: FOUR)
    with pytest.raises(ef.FabError, match="KiCad counts 6"):
        ef.fab(force=True, pcb=pcb, out=old.parent)
    assert not old.exists()


def test_no_name_on_the_assembly_drawing_lies_on_a_hole_or_on_another(tmp_path):
    """The control is the board before fab_names.py: U17's name lies on R61's, and H9's on its own hole."""
    copy = tmp_path / "b.kicad_pcb"
    copy.write_text(ef.one_name(ef.ROUTED_PCB.read_text()))
    script = ef.HERE / "fab_names.py"
    before = json.loads(ef.run_kicad(script, str(copy), "--check"))
    assert "name R61" in before["U17"] and before["H9"] == ["hole H9"]
    ef.run_kicad(script, str(copy))
    assert json.loads(ef.run_kicad(script, str(copy), "--check")) == {}
