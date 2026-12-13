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
