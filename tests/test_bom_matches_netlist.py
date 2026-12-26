"""The carrier's BOM files must describe exactly the board the netlist describes (plan Task 13).

This follows wl-sync's `tests/hardware/test_bom_matches_netlist.py`. Its own docstring explains
why: a value corrected in the schematic but not in the BOM builds the wrong board, and no ERC,
netlist check or DRC reads a BOM. The carrier has three files:

- `carrier-bom.csv`, the raw `kicad-cli sch export bom` (export_fab.py `bom`). The MPN,
  Manufacturer and BOM Comments come from the schematic, so a re-export keeps them. The
  freshness test proves the committed file is the export.
- `carrier-bom-pcbway.csv`, the same lines in PCBWay's turnkey columns (ruling R53).
- `carrier-bom-order.csv`, the lab's buying file. It has one row per board line with an order
  code, plus the off-board items the board needs to be used: mating plugs, the front-module
  cables and panel connectors, and the standoffs.

It reads the committed `carrier.net`, which `test_netlist_contract.py` keeps fresh.
"""
from __future__ import annotations

import csv
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "hardware" / "gen"))

import carrier_parts  # noqa: E402
import export_fab  # noqa: E402

HW = REPO / "hardware" / "carrier"
NET = HW / "carrier.net"
RAW_BOM = HW / "carrier-bom.csv"
PCBWAY_BOM = HW / "carrier-bom-pcbway.csv"
ORDER_BOM = HW / "carrier-bom-order.csv"
PROCUREMENT = HW / "procurement-check.md"

_REF_RE = re.compile(r"^([A-Za-z#]+)(\d+)$")

# Copper, not parts: their symbols are out of the BOM. Pinned, so a new one is a decision (R130).
NOT_IN_BOM = {"TP1", "TP2", "TP3", "TP4", "TP5"}
# Lines with no orderable part. Each is a blocker in procurement-check.md. Pinned by
# reference, so a line that loses its MPN fails here instead of reaching an order. Empty since
# ruling R56 (CDIF1 is two orderable 0.47 uF C0G).
BLOCKED: set[str] = set()
# The off-board order codes the board cannot be used without (rulings R40, R44; part-selection
# §16.4). Every one must have a row.
OFF_BOARD_CODES = {
    "1803578", "1803594", "1803581", "1803633", "1757019",             # the five mating plugs
    "1407285",          # the front-module M12 cable, 2 m
    "1556854",          # the M12 panel feed-through
    "NC3FD-LX-BAG",     # the photodiode's XLR panel receptacle
    "NC3MXX",           # its XLR cable plug (K7: the shell must not link pin 1)
    "8761 06010000",    # Belden 8761, cut to length (the photodiode cable, <= 25 m)
    "GENERIC M2.5 x 16 mm standoff",
    # ruling R57: the PGA2350's 64 header pins, fitted to the consigned module by the lab
    "HTSW-110-07-G-D", "HTSW-106-07-G-D",
    # ruling R65: the recorder is a CM5 on the CM5 IO Board, as wl-sync's rig box: the module
    # (wl-sync's part), the IO Board, its NVMe SSD in the IO Board's M.2, the RTC battery, and
    # the module's cooler. R65 removed R55's PIM699 NVMe base.
    "CM5004000", "CM5 IO Board", "OM8SGP4256K2-A00", "CR2032", "CM5 Cooler",
    # R66, R67 (fix round 1): nylon standoffs at H5 and the BNC row's compression support,
    # their nylon screws, nuts for the bench stack, and the IO Board's 5 V 5 A supply
    "970160155", "GENERIC M2.5 nut",
    # R70: H5's top screw 5 mm, so it can never meet the floor stud inside H5; the support's
    # 6 mm; polyimide tape rings as the support's fine shim
    "50M025045P005", "50M025045P006", "5413 AMBER 1/2IN X 36YD",
    "27W USB-C Power Supply",
    # R68: the floor standoff under the IO Board's H7, male up into H5; R69: shims for the
    # R66 support
    "971100155", "MFW020A",
    # R76: the box's insulated BNC feedthroughs, the cables from the board's SMA jacks to them
    # (the one-piece PE3W01634-12 is the alternative, off the order), and the bench's adapter
    "NBB75FI", "415-0028-012", "SM-BF50+",
    # R77/R79 (carrier-fibre): the receivers' opaque ST dust caps, the threaded ports' nuts, the
    # fibre cords (duplex: reward and witness; simplex: status) and the status port's cable
    "DSTCP-ST", "472706201", "FODSTC50-03", "FCA-M2SR-STST-03M", "USB2AC1M",
    # board revision 2 (R131): the 12 V supply by name, and the camera's 5 V
    "GST18E12-P1J", "GENERIC USB-A to open wires",
}


def _expand(refs: str) -> set[str]:
    """"R1,R3-R5" -> {R1, R3, R4, R5}. A malformed range raises: a range that quietly
    expanded to nothing would make the whole comparison vacuous (wl-sync's own reason)."""
    out: set[str] = set()
    for part in (p.strip() for p in refs.split(",")):
        if not part:
            continue
        if "-" not in part:
            out.add(part)
            continue
        lo, hi = part.split("-", 1)
        m_lo, m_hi = _REF_RE.match(lo), _REF_RE.match(hi)
        assert m_lo and m_hi, f"malformed reference range {part!r}"
        assert m_lo.group(1) == m_hi.group(1), f"reference range {part!r} spans two prefixes"
        out |= {f"{m_lo.group(1)}{n}" for n in range(int(m_lo.group(2)), int(m_hi.group(2)) + 1)}
    return out


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as fh:
        return list(csv.DictReader(fh))


@pytest.fixture(scope="module")
def netlist() -> dict[str, dict[str, str]]:
    """ref -> value, lib:symbol, MPN, Manufacturer, from carrier.net."""
    text = NET.read_text()
    comps = text[text.index("\t(components"):text.index("\t(libparts")]
    out = {}
    for blk in re.split(r"\n\t\t\(comp\b", comps)[1:]:
        ref = re.search(r'\(ref "([^"]+)"\)', blk).group(1)
        lib = re.search(r'\(libsource\s+\(lib "([^"]*)"\)\s+\(part "([^"]*)"\)', blk)

        def prop(k: str) -> str | None:
            m = re.search(r'\(property\s+\(name "' + re.escape(k) + r'"\)\s+\(value "([^"]*)"\)',
                          blk)
            return m.group(1) if m else None

        out[ref] = {"value": re.search(r'\(value "([^"]*)"\)', blk).group(1),
                    "symbol": f"{lib.group(1)}:{lib.group(2)}",
                    "MPN": prop("MPN") or "", "Manufacturer": prop("Manufacturer") or ""}
    return out


@pytest.fixture(scope="module")
def bom_parts(netlist) -> dict[str, dict[str, str]]:
    assert NOT_IN_BOM == {r for r, c in netlist.items() if c["symbol"] == "Connector:TestPoint"}
    return {r: c for r, c in netlist.items() if r not in NOT_IN_BOM}


def _by_ref(rows, ref_col, value_col) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    dup = []
    for row in rows:
        for ref in _expand(row[ref_col]):
            if ref in out:
                dup.append(ref)
            out[ref] = row
    assert not dup, f"reference(s) {sorted(set(dup))} on more than one line"
    return out


def _compare(name, bom: dict[str, str], board: dict[str, str]) -> None:
    missing = sorted(set(board) - set(bom))
    extra = sorted(set(bom) - set(board))
    wrong = {r: (board[r], bom[r]) for r in sorted(set(board) & set(bom)) if board[r] != bom[r]}
    assert not missing, f"{name}: on the board but not in the BOM, so not ordered: {missing}"
    assert not extra, f"{name}: in the BOM but not on the board (stale lines): {extra}"
    assert not wrong, f"{name}: board value != BOM value: {wrong}"


# ---------------------------------------------------------------------------------------------
# References and values, in all three files
# ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("path,ref_col", [(RAW_BOM, "Reference"), (PCBWAY_BOM, "Designator"),
                                          (ORDER_BOM, "Reference")],
                         ids=["raw", "pcbway", "order"])
def test_bom_matches_netlist(path, ref_col, bom_parts):
    rows = [r for r in _rows(path) if r[ref_col] != "--"]
    assert rows, f"{path.name} has no board lines"
    by_ref = _by_ref(rows, ref_col, "Value")
    value_of = (lambda row: row["Value"]) if "Value" in rows[0] else (
        lambda row: row["Description"].split("; ")[0])
    _compare(path.name, {r: value_of(row) for r, row in by_ref.items()},
             {r: c["value"] for r, c in bom_parts.items()})


def test_bom_check_fires_on_a_value_that_drifted(bom_parts):
    """Negative control: a value changed on one side only."""
    board = {r: c["value"] for r, c in bom_parts.items()}
    bom = dict(board)
    bom["R47"] = "1k"
    with pytest.raises(AssertionError, match="R47"):
        _compare("control", bom, board)


def test_bom_check_fires_on_a_missing_part(bom_parts):
    """Negative control: a part on the board with no BOM line."""
    board = {r: c["value"] for r, c in bom_parts.items()}
    bom = dict(board)
    del bom["U13"]
    with pytest.raises(AssertionError, match="U13"):
        _compare("control", bom, board)


def test_a_malformed_range_raises():
    assert _expand("C4-C7,C9") == {"C4", "C5", "C6", "C7", "C9"}
    with pytest.raises(AssertionError):
        _expand("C4-R7")


# ---------------------------------------------------------------------------------------------
# Sourcing: every line carries the buying decision carrier_parts records
# ---------------------------------------------------------------------------------------------
def test_every_part_carries_the_mpn_from_carrier_parts(bom_parts):
    raw = _by_ref(_rows(RAW_BOM), "Reference", "Value")
    for ref, c in bom_parts.items():
        mpn, mfr, _ = carrier_parts.PARTS[(c["symbol"], c["value"])]
        assert (c["MPN"], c["Manufacturer"]) == (mpn, mfr), f"{ref}: schematic != carrier_parts"
        assert (raw[ref]["MPN"], raw[ref]["Manufacturer"]) == (mpn, mfr), f"{ref}: BOM"


def test_the_only_lines_without_an_mpn_are_the_pinned_blockers():
    blank = set()
    for row in _rows(RAW_BOM):
        if not row["MPN"].strip():
            blank |= _expand(row["Reference"])
            assert "BLOCKED" in row["BOM Comments"], row
    assert blank == BLOCKED
    text = PROCUREMENT.read_text()
    for ref in BLOCKED:
        assert re.search(rf"\b{ref}\b", text), f"{ref} is not a blocker in {PROCUREMENT.name}"


def test_the_raw_bom_is_todays_kicad_export(tmp_path):
    """The committed file is the export, so a re-export cannot silently blank anything
    (the wl-sync failure: hand-added sourcing a re-export erased)."""
    if not Path(export_fab.KICAD_CLI).exists() and not shutil.which("kicad-cli"):
        pytest.skip("kicad-cli not installed")
    fresh = export_fab.export_bom(tmp_path / "bom.csv")
    assert fresh.read_text() == RAW_BOM.read_text(), (
        "carrier-bom.csv is stale: run `python hardware/gen/export_fab.py bom`")


# ---------------------------------------------------------------------------------------------
# PCBWay (ruling R53: PCBWay, 5 boards, 1 assembled; MPNs for turnkey)
# ---------------------------------------------------------------------------------------------
def test_the_pcbway_bom_has_pcbways_columns_and_is_todays(tmp_path):
    rows = _rows(PCBWAY_BOM)
    assert list(rows[0]) == export_fab.PCBWAY_COLUMNS
    assert [r["Line#"] for r in rows] == [str(n) for n in range(1, len(rows) + 1)]
    fresh = tmp_path / "pcbway.csv"
    export_fab.write_pcbway_bom(fresh)
    assert fresh.read_text() == PCBWAY_BOM.read_text(), (
        "carrier-bom-pcbway.csv is stale: run `python hardware/gen/export_fab.py bom`")


def test_the_pcbway_bom_marks_mount_type_and_the_consigned_module():
    rows = {r["Designator"]: r for r in _rows(PCBWAY_BOM)}
    assert rows["U1"]["Type"] == "THT" and "SUPPLIED BY THE LAB" in rows["U1"]["Description"]
    assert "PRE-PINNED" in rows["U1"]["Description"] and "HTSW" in rows["U1"]["Description"]
    assert rows["J1"]["Type"] == "THT" and "BOTTOM SIDE" in rows["J1"]["Description"]
    assert rows["U13"]["Type"] == "SMD"
    # carrier-fibre: the four HFBR parts are through-hole and PCBWay assembles them (only U1 is
    # consigned); the second USB-C is surface-mount like J2
    for d in ("U16,U22", "U17,U18"):
        assert rows[d]["Type"] == "THT" and "SUPPLIED BY THE LAB" not in rows[d]["Description"], d
        assert rows[d]["MPN"] in ("HFBR-1414TZ", "HFBR-2412TZ"), d
    assert rows["J2,J14"]["Type"] == "SMD"
    assert rows["U19"]["Type"] == "SMD" and rows["U19"]["MPN"] == "CP2105-F01-GM"
    assert not [d for d, r in rows.items() if r["MPN"] == "NONE (BLOCKED)"]
    for d, r in rows.items():
        assert r["Type"] in ("SMD", "THT"), d
        assert int(r["Qty"]) == len(d.split(",")), d


def test_u1s_orientation_is_said_wherever_pcbway_reads_about_it():
    """The PGA2350 fits its holes four ways round and three of them put +5V on a GPIO. The
    same words stand in the BOM comment, PCBWay's BOM, the order file and the assembly note,
    and they are true of the footprint: A1 is its only square pad, and the silkscreen's corner
    mark is round that corner and no other."""
    from carrier_parts import U1_ORIENTATION
    assert "module pad A1" in U1_ORIENTATION and "square pad" in U1_ORIENTATION
    u1 = lambda p, k: next(r for r in _rows(p) if U1_ORIENTATION in " ".join(r.values())) [k]  # noqa: E731
    assert u1(RAW_BOM, "Reference") == u1(ORDER_BOM, "Reference") == "U1"
    assert u1(PCBWAY_BOM, "Designator") == "U1"
    assert u1(REPO / "hardware" / "carrier" / "fab" / "carrier-bom-pcbway.csv", "Designator") == "U1"
    assert U1_ORIENTATION in (REPO / "hardware" / "carrier" / "procurement-check.md").read_text()
    fp = (REPO / "hardware" / "lib" / "wl-xarcade.pretty" / "PGA2350.kicad_mod").read_text()
    pads = re.findall(r'\(pad "([A-J]\d+)" thru_hole (\w+)\s+\(at (\S+) (\S+)\)', fp)
    assert len(pads) == 64
    assert [p[0] for p in pads if p[1] != "circle"] == ["A1"]
    (ax, ay), = [(float(x), float(y)) for n, _, x, y in pads if n == "A1"]
    lines = re.findall(r'\(fp_line\s+\(start (\S+) (\S+)\)\s+\(end (\S+) (\S+)\)(?:(?!fp_line).)*?'
                       r'\(layer "F\.SilkS"\)', fp, re.S)
    ends = [(float(x), float(y)) for a in lines for x, y in (a[:2], a[2:])]
    assert len(lines) == 2 and all(abs(x - ax) < 2.6 and abs(y - ay) < 2.6 for x, y in ends), ends


def test_pcbway_rows_refuse_a_line_of_mixed_mount_types():
    with pytest.raises(AssertionError):
        export_fab.pcbway_rows([{"Reference": "J1,J2", "Value": "x", "Footprint": "a:b",
                                 "MPN": "m", "Manufacturer": "n", "Qty": "2",
                                 "BOM Comments": ""}], {"J1": "THT", "J2": "SMD"})


# ---------------------------------------------------------------------------------------------
# The lab's order file
# ---------------------------------------------------------------------------------------------
def test_every_order_line_has_an_order_code():
    for row in _rows(ORDER_BOM):
        assert row["Order Code"].strip(), row
        assert row["Note"].strip() or row["Reference"] != "--", row


def test_the_order_codes_are_the_schematic_mpns(bom_parts):
    rows = _by_ref([r for r in _rows(ORDER_BOM) if r["Reference"] != "--"], "Reference", "Value")
    for ref, c in bom_parts.items():
        code = rows[ref]["Order Code"]
        if ref in BLOCKED:
            assert code.startswith("BLOCKED"), ref
        else:
            assert code == c["MPN"], f"{ref}: order code {code!r} != schematic MPN {c['MPN']!r}"


def test_the_off_board_items_are_in_the_order():
    off = [r for r in _rows(ORDER_BOM) if r["Reference"] == "--"]
    codes = {r["Order Code"] for r in off}
    assert OFF_BOARD_CODES <= codes, f"missing: {sorted(OFF_BOARD_CODES - codes)}"
    assert len(off) == len(OFF_BOARD_CODES), f"unpinned off-board rows: {codes - OFF_BOARD_CODES}"
    note = {r["Order Code"]: r["Note"] for r in off}
    assert "25 m" in note["8761 06010000"]
    assert "pin 1" in note["NC3MXX"] and "shell" in note["NC3MXX"]
    qty = {r["Order Code"]: int(r["Qty"]) for r in off}
    off_value = {r["Order Code"]: r["Value"] for r in off}
    assert qty["HTSW-110-07-G-D"] * 20 + qty["HTSW-106-07-G-D"] * 12 == 64  # R57
    assert "PIM722" in note["HTSW-110-07-G-D"]
    # R76: one feedthrough and one cable for each of J12 and J8 (J6 and J7 are fibre since R77); the feedthrough's shell is
    # off the panel, and neither is bought before the box is measured. Never the alternative too
    assert qty["NBB75FI"] == 2 and "insulated from the panel" in note["NBB75FI"]
    assert qty["415-0028-012"] == 2 and "PE3W01634-12" not in codes
    assert all("BUY NOTHING until the box's depth" in note[c] for c in ("NBB75FI", "415-0028-012"))
    # R77: J6 and J7 are fibre now, so two feedthroughs and two cables (J12, J8), not four.
    # Fibre parts: opaque caps on the receivers' ports (a clear cap lets room light read as
    # "armed, idle", contract s4), one nut a port, a duplex cord and a simplex cord, both
    # 50/125 OM2 ST-ST, and a USB-A to USB-C cable (the IO Board's host ports are Type-A)
    assert qty["DSTCP-ST"] == 2 and "opaque (metal or black)" in note["DSTCP-ST"]
    assert "never clear" in note["DSTCP-ST"]
    assert qty["472706201"] == 4 and "2.81" in note["472706201"]
    assert qty["FODSTC50-03"] == 1 and "duplex" in off_value["FODSTC50-03"]
    assert "50/125" in off_value["FODSTC50-03"] and "ST-ST" in off_value["FODSTC50-03"]
    assert qty["FCA-M2SR-STST-03M"] == 2 and "stop light" in note["FCA-M2SR-STST-03M"]    # R125
    assert "simplex" in off_value["FCA-M2SR-STST-03M"]
    assert "50/125" in off_value["FCA-M2SR-STST-03M"] and "ST-ST" in off_value["FCA-M2SR-STST-03M"]
    assert qty["USB2AC1M"] == 1 and "A male to C male" in off_value["USB2AC1M"]
    assert "KIOSK PC, not of the recorder" in note["USB2AC1M"]                            # R124
    # R131: the 12 V supply's rule stands on its line, for whoever buys another one
    for words in ("safety-isolated", "12 V +-5 %", "at most 2 A", "NEVER 24 V"):
        assert words in note["GST18E12-P1J"], words
    assert "never to the board's GND" in note["GENERIC USB-A to open wires"]
    # R65/R67: four metal 16 mm standoffs at the HAT holes; H5 (on the IO Board's H7) and
    # the R66 support are nylon, Wurth 970160155, female-female, 16 mm, 5 mm hex
    assert qty["GENERIC M2.5 x 16 mm standoff"] == 4
    assert qty["970160155"] == 2
    assert "H5" in note["970160155"] and "R66" in note["970160155"]
    assert qty["50M025045P005"] == 1 and "H5" in note["50M025045P005"]          # R70
    assert qty["50M025045P006"] == 1 and "R66" in note["50M025045P006"]
    assert "0.07" in note["5413 AMBER 1/2IN X 36YD"] and "R70" in note["5413 AMBER 1/2IN X 36YD"]
    assert "H7" in note["971100155"] and "box" in note["971100155"]    # R68
    assert "5.99" in note["MFW020A"] and "R69" in note["MFW020A"]      # OD <= ISO 7089's 6.0
    assert qty["GENERIC M2.5 nut"] == 4
    assert "5.0A" in note["27W USB-C Power Supply"] and "5000" in note["27W USB-C Power Supply"]
    assert "passive" in note["CM5 Cooler"]
    assert "2280" in note["OM8SGP4256K2-A00"] and "M.2" in note["OM8SGP4256K2-A00"]
    assert not any("PIM699" in n for n in note.values())


def test_the_swd_header_is_lead_free_solderable_on_its_unchanged_footprint(bom_parts):
    """Ruling R58: Samtec's TSW/HTSW catalog (F-226) rates TSW (PBT) "Lead Wave Only" and
    HTSW (LCP) lead-free solderable; PCBWay assembles lead-free. J3 is HTSW-103-07-G-S on the
    same KiCad PinHeader_1x03 footprint, whose 1.0 mm drill is inside F-226's recommended
    1.02 +- 0.03 mm hole for both series."""
    raw = _by_ref(_rows(RAW_BOM), "Reference", "Value")
    assert raw["J3"]["MPN"] == "HTSW-103-07-G-S"
    assert raw["J3"]["Footprint"] == "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical"
    for row in _rows(RAW_BOM) + _rows(ORDER_BOM):
        assert not row.get("MPN", row.get("Order Code", "")).startswith("TSW-"), row


def test_the_inverter_and_the_buffer_are_two_lines(bom_parts):
    """R125: U21 (inverting) and U23 (not) share a package and a pin table. One MPN for both would
    light the stop light at rest, so the words that tell them apart stand on the line PCBWay reads."""
    order = _by_ref([r for r in _rows(ORDER_BOM) if r["Reference"] != "--"], "Reference", "Value")
    assert order["U21"]["Order Code"] == "SN74LVC1G14DBVR" and order["U23"]["Order Code"] == "SN74LVC1G17DBVR"
    (line,) = [r for r in _rows(PCBWAY_BOM) if r["Designator"] == "U21"]
    assert "INVERTING" in line["Description"] and "U23" in line["Description"]
