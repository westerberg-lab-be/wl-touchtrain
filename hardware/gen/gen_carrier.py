"""Generator for hardware/carrier/carrier.kicad_sch: the root sheet of the kiosk
carrier's schematic hierarchy (a HAT+ on the recorder's 40-pin header: a CM5 on the CM5 IO
Board since ruling R65).

Six hierarchical sheet symbols and nothing else, the division of labour wl-xreward's
gen_juicer.py established: no components, no nets, no lib_symbols. Tasks 9-11 each write
one generator per sheet (hardware/carrier/sheets/<name>.kicad_sch); the fibre revision adds
the sixth, `fibre`, last. Global labels join nets across sheets by name, so this root needs
no hierarchical sheet pins.

THE IDS ARE KEPT (carrier-fibre Task 3). kicad_sch mints fresh uuids on every run, but every
child sheet's instance paths are /<this root's uuid>/<its sheet symbol's uuid>, and the board
links each footprint to its symbol by that path. So build() reads the committed root and
reuses its own uuid and each named sheet's uuid; only a sheet the committed root does not yet
name gets a fresh one. Run it only when the set of sheets changes.
"""
import re
from pathlib import Path

from kicad_sch import Sch, find_root_uuid, write_project_stub
import kicad_sch as _kicad_sch_lib  # noqa: E402
_kicad_sch_lib.LOCAL_SYMDIR = Path(__file__).resolve().parents[1] / "lib"  # ruling R80: our library folder

OUT = Path(__file__).resolve().parent.parent / "carrier"

SHEET_NAMES = ["pi_mcu", "reward", "sensors", "scales", "power_light", "fibre"]
assert len(SHEET_NAMES) == 6

# Stock KiCad libraries the carrier's sheets draw from (Tasks 9-11), plus its own. Without a
# row here `kicad-cli sch erc` warns lib_symbol_issues for every placed symbol.
STOCK_LIBS = [
    "Device", "power", "74xGxx", "Amplifier_Operational", "Analog_ADC", "Comparator",
    "Connector", "Connector_Generic", "Diode", "Interface_USB", "Isolator",
    "Sensor_Optical", "Transistor_FET", "Regulator_Linear", "Switch", "Power_Protection",
]


def sym_lib_table() -> str:
    rows = [
        f'\t(lib (name "{n}") (type "KiCad") '
        f'(uri "${{KICAD10_SYMBOL_DIR}}/{n}.kicad_sym") (options "") (descr ""))'
        for n in STOCK_LIBS
    ]
    rows.append(
        '\t(lib (name "wl-xarcade") (type "KiCad") '
        '(uri "${KIPRJMOD}/../lib/wl-xarcade.kicad_sym") (options "") '
        '(descr "wl-xarcade custom symbols: PGA2350, ADS131M02, TLV3201, CDC6C, AO3400A, CP2105"))'
    )
    return "(sym_lib_table\n\t(version 7)\n" + "\n".join(rows) + "\n)\n"


# Stock footprint libraries the sheets name (Task 9 on). Without a row here ERC warns
# footprint_link_issues for every placed part, and Task 13's PCB generator cannot resolve
# them. A sheet that names a new library adds it here; tests/test_carrier_root.py checks.
FOOTPRINT_LIBS = [
    "Resistor_SMD", "Capacitor_SMD", "Diode_SMD", "Fuse", "Package_TO_SOT_SMD",
    "Connector_USB", "Connector_PinSocket_2.54mm", "Connector_PinHeader_2.54mm",
    "Connector_Phoenix_MC", "Button_Switch_SMD", "Connector_Coaxial",
    "Package_SO", "Potentiometer_SMD", "Connector_Phoenix_MSTB", "NetTie", "MountingHole",
    "Package_SON", "Package_DFN_QFN", "TestPoint", "Fiducial",
]


def fp_lib_table() -> str:
    rows = [
        f'\t(lib (name "{n}") (type "KiCad") '
        f'(uri "${{KICAD10_FOOTPRINT_DIR}}/{n}.pretty") (options "") (descr ""))'
        for n in FOOTPRINT_LIBS
    ]
    # Task 13: the carrier's own footprints (gen_xarcade_footprints.py): the PGA2350, the
    # CDC6C's DLE land (review K4) and the R50 spark gap.
    rows.append(
        '\t(lib (name "wl-xarcade") (type "KiCad") '
        '(uri "${KIPRJMOD}/../lib/wl-xarcade.pretty") (options "") '
        '(descr "wl-xarcade custom footprints: PGA2350, TI DLE0004A, spark gap"))'
    )
    return "(fp_lib_table\n\t(version 7)\n" + "\n".join(rows) + "\n)\n"


BOX_W, BOX_H = 76.2, 38.1
X0, Y0 = 20.32, 20.32
COL_PITCH = 88.9


_SHEET_ID = re.compile(r'\(uuid "([0-9a-f-]{36})"\)\n\t\t\(property "Sheetname" "([^"]+)"')


def committed_ids(text: str) -> tuple[str, dict[str, str]]:
    """(the root's own uuid, {sheet name: its sheet symbol's uuid}) from a rendered root."""
    return find_root_uuid(text), {n: u for u, n in _SHEET_ID.findall(text)}


def build() -> Sch:
    sch = Sch(project="carrier")
    sheet_ids: dict[str, str] = {}
    root = OUT / "carrier.kicad_sch"
    if root.exists():
        text = root.read_text()
        sch.root_uuid, sheet_ids = committed_ids(text)
        # Fail loudly rather than mint fresh ids: every sheet the root names must be recovered.
        named = re.findall(r'\(property "Sheetname" "([^"]+)"', text)
        assert named and sorted(sheet_ids) == sorted(named), (
            f"committed_ids recovered {sorted(sheet_ids)} of the root's sheets {named}")
        sch.instance_path_prefix = f"/{sch.root_uuid}"
    for i, name in enumerate(SHEET_NAMES):
        new = sch.sheet(name, f"sheets/{name}.kicad_sch", X0 + i * COL_PITCH, Y0, BOX_W, BOX_H)
        if name in sheet_ids:
            assert sch.body[-1].count(new) == 1
            sch.body[-1] = sch.body[-1].replace(new, sheet_ids[name])
    return sch


def main() -> None:
    sch = build()
    OUT.mkdir(parents=True, exist_ok=True)
    sch_path = OUT / "carrier.kicad_sch"
    sch_path.write_text(sch.render(paper="A2"))
    write_project_stub(OUT / "carrier.kicad_pro")
    (OUT / "sym-lib-table").write_text(sym_lib_table())
    (OUT / "fp-lib-table").write_text(fp_lib_table())
    print(f"wrote {sch_path} ({sch_path.stat().st_size} bytes)")
    print(f"{len(SHEET_NAMES)} sheet symbols placed: {SHEET_NAMES}")


if __name__ == "__main__":
    main()
