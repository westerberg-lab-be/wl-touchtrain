"""Gate 7's read-back (hardware/gen/read_back.py): the committed fab files say what the routed board says, and each planted fault is found.

The reader is the lab's own (hardware/gen/fab_read.py, wl.yaml `tools:`), not KiCad's; its shapes are held here to figures done by hand."""

import re
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "hardware" / "gen"))

import board_read as br  # noqa: E402
import fab_read as fr  # noqa: E402
import read_back as rb  # noqa: E402

CLI = pytest.mark.skipif(not Path(rb.KICAD_CLI).exists(), reason="no kicad-cli")


def _files():
    return rb.unzip((rb.FAB / "carrier-gerber.zip").read_bytes())


@pytest.fixture(scope="module")
def want():
    return rb.netlist()


HEAD = "%FSLAX46Y46*%\n%MOMM*%\n%LPD*%\n"


def test_gerber_shapes_by_hand():
    text = HEAD + "%AMBox*21,1,$1,$2,0,0,$3*%\n%ADD10C,1.0*%\n%ADD11R,2.0X1.0*%\n%ADD12Box,2X1X90*%\nD11*\nX0Y0D03*\nD12*\nX5000000Y0D03*\n" \
        "D10*\nX10000000Y0D02*\nX14000000Y0D01*\nG36*\nX0Y5000000D02*\nG01*\nX4000000D01*\nY9000000D01*\nX0D01*\nY5000000D01*\nG37*\nM02*\n"
    got = fr.gerber(text).shapes
    g = fr.Grid(-2, -2, 16, 10, 0.02)
    area = [g.raster([s]).sum() * g.res ** 2 for s in got]
    assert area == pytest.approx([2, 2, 4 + np.pi / 4, 16], rel=0.01)
    tall = g.raster([got[1]])
    assert tall.any(axis=1).sum() == 100 and tall.any(axis=0).sum() == 50  # turned by 90 degrees


def test_gerber_arc_and_clear():
    ring = HEAD + "%ADD10C,2.0*%\nG36*\nX2000000Y0D02*\nG75*\nG03*\nX2000000Y0I-2000000J0D01*\nG37*\n%LPC*%\nD10*\nX0Y0D03*\nM02*\n"
    g = fr.Grid(-3, -3, 3, 3, 0.01)
    assert g.raster(fr.gerber(ring).shapes).sum() * 1e-4 == pytest.approx(3 * np.pi, rel=0.01)


@pytest.mark.parametrize("bad", ["%SRX2Y2I1J1*%\n", "G74*\n", "%ADD10P,1X5*%\n", "%IPNEG*%\n"])
def test_an_unknown_command_stops_the_reader(bad):
    with pytest.raises(ValueError):
        fr.gerber(HEAD + bad)


@CLI
def test_the_files_are_the_board(want):
    got = rb.check(want=want)
    assert set(got) == {"layers", "copper", "drills", "outline", "nets", "placement"}
    assert not any(got.values()), got


@CLI
def test_a_missing_inner_layer_is_found(want):
    """The files of the board's first order lacked one [wl-pcbr 28e0ccf]."""
    files = _files()
    del files["carrier-In2_Cu.g2"]
    got = rb.check(files, want=want)
    assert got["layers"] == ["layer L3 (In2.Cu): 0 files"] and got["copper"]


@CLI
def test_two_layers_changed_over_are_found(want):
    files = _files()
    files["carrier-In1_Cu.g1"], files["carrier-In2_Cu.g2"] = files["carrier-In2_Cu.g2"], files["carrier-In1_Cu.g1"]
    assert len(rb.check(files, want=want)["layers"]) == 2
    # and with their headers changed as well, so only the copper can tell
    files = _files()
    a, b = files["carrier-In1_Cu.g1"], files["carrier-In2_Cu.g2"]
    files["carrier-In1_Cu.g1"], files["carrier-In2_Cu.g2"] = b.replace("Copper,L3", "Copper,L2"), a.replace("Copper,L2", "Copper,L3")
    got = rb.check(files, want=want)
    assert not got["layers"] and len(got["copper"]) == 2  # through holes join both ways, so the nets cannot tell


@CLI
def test_a_shifted_drill_file_is_found(want):
    files = _files()
    drl = "carrier-PTH.drl"
    files[drl] = re.sub(r"X(-?[\d.]+)Y", lambda m: f"X{float(m.group(1)) + 0.3:.3f}Y", files[drl])
    got = rb.check(files, want=want)
    assert any("no hole in the files" in f for f in got["drills"]) and any("not inside its pad" in f for f in got["drills"])


# J1 is underneath; the light and the receivers, a clamp, a FET, the USB chips, the module, a polar terminal
@CLI
@pytest.mark.parametrize("ref", ["J1", "U1", "U19", "U21", "U22", "U18", "Q5", "D16", "D1", "R42", "J9", "J14"])
def test_a_part_turned_by_180_degrees_is_found(ref, want):
    pos = rb.rows(rb.FAB / "carrier-cpl.csv")
    row = next(r for r in pos if r["Ref"] == ref)
    row["Rot"] = str((float(row["Rot"]) + 180) % 360)
    got = rb.check(pos=pos, want=want)["placement"]
    assert any(f.startswith(f"{ref}.") for f in got), got
    assert all(ref in f for f in got)


@CLI
def test_a_part_on_the_wrong_side_or_left_out_is_found(want):
    pos = rb.rows(rb.FAB / "carrier-cpl.csv")
    turned = [dict(r, Side="bottom") if r["Ref"] == "U21" else r for r in pos]
    assert any(f.startswith("U21") for f in rb.check(pos=turned, want=want)["placement"])
    assert "U21: bought, and not in the position file" in rb.check(pos=[r for r in pos if r["Ref"] != "U21"], want=want)["placement"]


@CLI
def test_a_cut_track_and_a_bridge_are_found(want):
    """In the files alone, across R42's two pads (PD_HYS and its other net): a connection opens, and two nets touch."""
    files, name = _files(), "carrier-F_Cu.gtl"
    b = br.read(rb.BOARD)
    one, two = (next(p for p in b.parts["R42"].pads if p.pin == n) for n in "12")
    at = "X{:.0f}Y{:.0f}D03*".format((one.x + two.x) / 2 * 1e6, (one.y + two.y) / 2 * 1e6)
    long = f"R,{abs(one.x - two.x) + 0.3:.3f}X{abs(one.y - two.y) + 0.3:.3f}"
    bridge = files[name].replace("M02*", f"%LPD*%\n%ADD99{long}*%\nD99*\n{at}\nM02*")
    assert any(f.startswith("shorted: ") and "PD_HYS" in f for f in rb.check(files | {name: bridge}, want=want)["nets"])
    ring = 6.0
    cut = files[name].replace("M02*", "%LPC*%\n%ADD98R,{0}X0.3*%\nD98*\nX{1:.0f}Y{2:.0f}D03*\nM02*".format(
        ring, one.x * 1e6, (one.y + 0.8) * 1e6))
    got = rb.check(files | {name: cut}, want=want)
    assert any(f.startswith("open: ") for f in got["nets"]) and got["copper"]


def test_the_board_reader_stops_at_what_it_does_not_know(tmp_path):
    text = rb.BOARD.read_text()
    f = tmp_path / "x.kicad_pcb"
    f.write_text(text.replace("smd roundrect", "smd trapezoid", 1))
    with pytest.raises(ValueError, match="trapezoid"):
        br.read(f)
