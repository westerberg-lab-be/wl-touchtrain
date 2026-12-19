"""The root sheet carries exactly the six hierarchical sheets and nothing else (five until the
fibre revision added `fibre`)."""
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "hardware" / "gen"))
import gen_carrier  # noqa: E402


def test_root_sheet_has_the_five_named_sheets_and_no_components():
    text = gen_carrier.build().render(paper="A2")
    names = re.findall(r'\(property "Sheetname" "([^"]+)"', text)
    assert names == ["pi_mcu", "reward", "sensors", "scales", "power_light", "fibre"]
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


def test_a_reworded_note_keeps_the_sheets_ids_and_a_new_part_does_not():
    """The generators mint random ids, and the board links its footprints by them. A sheet
    written again with only parts' text changed keeps its ids, so the links hold; one whose
    parts, references or nets changed is a new sheet."""
    import gen_carrier_pi_mcu as g
    from carrier_sheet import _ID, keep_ids
    old = (REPO / "hardware" / "carrier" / "sheets" / "pi_mcu.kicad_sch").read_text()
    sch = g.build()[0].sch
    new = sch.render(paper="A2")
    assert set(_ID.findall(new)) & set(_ID.findall(old)) == set(
        _ID.findall(sch.instance_path_prefix)), "only the root's path is the same in both"
    assert keep_ids(new, old) == old
    note = new.replace('(property "BOM Comments" "BOTTOM SIDE', '(property "BOM Comments" "UNDERSIDE', 1)
    assert note != new and keep_ids(note, old) == old.replace(
        '(property "BOM Comments" "BOTTOM SIDE', '(property "BOM Comments" "UNDERSIDE', 1)
    for a, b in (('(property "Reference" "U1"', '(property "Reference" "U99"'),
                 ('(global_label "CODE0"', '(global_label "CODE99"')):
        other = new.replace(a, b, 1)
        assert other != new and keep_ids(other, old) == other, a


# The root's own id and its five sheets' ids at 4e3acd1, the base of the fibre revision
# (carrier-fibre Task 3). Every child sheet's instance paths and the board's footprint links
# carry them, so a regenerated root must keep them.
BASE_ROOT_UUID = "0249d05f-c095-4244-a4e0-c2fe4ac2d544"
BASE_SHEET_UUIDS = {
    "pi_mcu": "3f57de7c-768d-40bf-9e4d-330f4c4a2a51",
    "reward": "3f0da633-6c58-490c-9efa-fdfd19883bf8",
    "sensors": "43a333d1-6b03-46db-8fa2-855fcdb022d0",
    "scales": "d3da831b-8c0f-436d-b9fd-115cbc5119be",
    "power_light": "deb58dc9-a9c7-4b98-a834-74336c381412",
}


def _sheet_uuids(text: str) -> dict[str, str]:
    return dict((n, u) for u, n in re.findall(
        r'\(uuid "([0-9a-f-]{36})"\)\n\t\t\(property "Sheetname" "([^"]+)"', text))


def test_regenerating_the_root_keeps_the_existing_sheets_ids():
    first = gen_carrier.build().render(paper="A2")
    second = gen_carrier.build().render(paper="A2")
    assert first == second
    assert re.search(r'\(uuid "([0-9a-f-]{36})"\)', first).group(1) == BASE_ROOT_UUID
    ids = _sheet_uuids(first)
    assert {n: ids[n] for n in BASE_SHEET_UUIDS} == BASE_SHEET_UUIDS
    assert set(ids) == set(BASE_SHEET_UUIDS) | {"fibre"}
    assert ids["fibre"] not in BASE_SHEET_UUIDS.values()
    # The committed root is what build() reproduces.
    assert (REPO / "hardware" / "carrier" / "carrier.kicad_sch").read_text() == first


def test_the_fibre_sheet_is_the_sixth_and_last():
    assert gen_carrier.SHEET_NAMES == ["pi_mcu", "reward", "sensors", "scales", "power_light",
                                       "fibre"]
    assert "Package_SON" in gen_carrier.FOOTPRINT_LIBS     # the TPS7B8150's WSON-6
