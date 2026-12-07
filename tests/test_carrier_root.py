"""The root sheet carries exactly the five hierarchical sheets and nothing else."""
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "hardware" / "gen"))
import gen_carrier  # noqa: E402


def test_root_sheet_has_the_five_named_sheets_and_no_components():
    text = gen_carrier.build().render(paper="A2")
    names = re.findall(r'\(property "Sheetname" "([^"]+)"', text)
    assert names == ["pi_mcu", "reward", "sensors", "scales", "power_light"]
    assert re.findall(r'\(property "Sheetfile" "([^"]+)"', text) == [
        f"sheets/{n}.kicad_sch" for n in names]
    assert "(lib_id" not in text and "(global_label" not in text


def test_sym_lib_table_names_every_library_and_points_the_custom_one_at_hardware_lib():
    table = gen_carrier.sym_lib_table()
    for n in gen_carrier.STOCK_LIBS:
        assert f'(name "{n}")' in table
    assert '(uri "${KIPRJMOD}/../lib/wl-touchtrain.kicad_sym")' in table
    assert (REPO / "hardware" / "lib" / "wl-touchtrain.kicad_sym").is_file()


def test_fp_lib_table_names_every_footprint_library_a_sheet_uses():
    table = gen_carrier.fp_lib_table()
    on_disk = (REPO / "hardware" / "carrier" / "fp-lib-table").read_text()
    assert on_disk == table
    used = set()
    for sheet in (REPO / "hardware" / "carrier" / "sheets").glob("*.kicad_sch"):
        used |= set(re.findall(r'\(property "Footprint" "([^":]+):', sheet.read_text()))
    for lib in used:
        assert f'(name "{lib}")' in table, lib
        if lib == "wl-touchtrain":   # Task 13: the carrier's own footprints, in hardware/lib
            assert (REPO / "hardware" / "lib" / "wl-touchtrain.pretty").is_dir()
            continue
        assert (Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints")
                / f"{lib}.pretty").is_dir(), lib


def test_fp_lib_table_points_the_custom_footprint_library_at_hardware_lib():
    # Task 13: PGA2350, the CDC6C's DLE land and the R50 spark gap live in
    # hardware/lib/wl-touchtrain.pretty, beside the custom symbols.
    table = gen_carrier.fp_lib_table()
    assert ('(lib (name "wl-touchtrain") (type "KiCad") '
            '(uri "${KIPRJMOD}/../lib/wl-touchtrain.pretty")') in table
    for name in ["PGA2350", "TI_DLE0004A_VSON-4_2.5x3.2mm", "SparkGap_0.2mm"]:
        assert (REPO / "hardware" / "lib" / "wl-touchtrain.pretty" / f"{name}.kicad_mod").is_file()
