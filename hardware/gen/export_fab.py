"""The carrier's BOM files, and after routing its fabrication outputs for PCBWay (plan Task 13).

    python hardware/gen/export_fab.py bom          # any time: the two schematic BOMs
    python hardware/gen/export_fab.py fab          # after routing: Gerbers, drill, CPL, BOM

`fab` reads the routed board, hardware/carrier/routed/carrier.kicad_pcb, which
hardware/gen/route_carrier.py builds from the placement (`--board` names another).

`bom` writes:

- `hardware/carrier/carrier-bom.csv`. This is `kicad-cli sch export bom` exactly, with the MPN,
  Manufacturer and BOM Comments properties that `carrier_parts.PARTS` puts on every symbol.
  Unlike wl-sync's breakout BOM, nothing is added by hand. Re-running this command is how the
  file is meant to change.
- `hardware/carrier/carrier-bom-pcbway.csv`. The same lines in the columns PCBWay's turnkey
  assembly asks for (kicad-happy `pcbway` skill): Line#, Qty, Designator, MPN, Manufacturer,
  Description, Package, Type. Type (SMD or THT) comes from the footprint's attribute on the
  placed board.

`fab` needs a routed board. It runs DRC and refuses to write anything while DRC reports an
error, an unconnected item or a difference from the schematic, or while any BOM line has no
MPN. `--force` overrides these, for a look at the outputs, never for an order. Nothing
overrides a DRC that did not run: the last run's report is deleted first, so it cannot pass
for this one's. tests/test_export_fab.py holds the committed files to the committed board.
It writes into `hardware/carrier/fab/`:

- Gerbers for every copper layer the board declares, both masks, both silks, both pastes and
  the outline, with Protel extensions, and the job file;
- Excellon drill files (PTH and NPTH separate, mm, decimal, absolute origin, alternate mode
  for oval holes) with Gerber maps;
- `carrier-gerber.zip`, the Gerbers and drill files for PCBWay's upload;
- the position file (CPL), both sides, in mm;
- the PCBWay BOM again, and the DRC report.

The Gerber and drill steps, the fixed stamps and the zip are wl-sync's (hardware/gen/
export_fab.py at a49ee29). wl-pcbr took that module over (wl_pcbr/export_fab.py), and wl.yaml
`tools:` follows it there, reconciled at 28e0ccf. Carried from it: the copper layers are read
from the board (copper_layers), never listed here, because a fixed list of four once sent a
six-layer board out without two of its planes; copper on a layer the board does not declare is
refused; KiCad's own count of the layers, in the job file, is compared (check_job_layers); and
a failed run leaves no old zip to send. Its other fixes since a49ee29 are to code this file
does not have: the hand-kept parts map (two Specs on one MPN, PENDING and NO MPN markers), the
KINDS descriptions, and the back-side check for an assembly drawing. KiCad stamps each file with the time
it was written, and this rewrites the stamps to a fixed one (STAMP), so the same board gives
the same bytes and a stale output shows in a diff. Its BOM side (a hand-kept LCSC map) is
not used: this board's BOM is the schematic's own MPN properties, as above.

PCBWay's order (lab standard, ruling R53): 5 boards, 1 of them assembled. Partial turnkey,
because the PGA2350 module (PIM722) is supplied by the lab, pre-pinned on its four Samtec
HTSW headers (ruling R57). See procurement-check.md.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from carrier_parts import U1_ORIENTATION  # noqa: E402

CARRIER = HERE.parent / "carrier"
SCH = CARRIER / "carrier.kicad_sch"
PCB = CARRIER / "carrier.kicad_pcb"
ROUTED_PCB = CARRIER / "routed" / "carrier.kicad_pcb"
BOM = CARRIER / "carrier-bom.csv"
PCBWAY_BOM = CARRIER / "carrier-bom-pcbway.csv"
FAB = CARRIER / "fab"
KICAD_FOOTPRINTS = Path(os.environ.get("KICAD10_FOOTPRINT_DIR",
                                       "/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints"))

KICAD_PY = os.environ.get("WL_KICAD_PYTHON", "/Applications/KiCad/KiCad.app/Contents/Frameworks/"
                          "Python.framework/Versions/Current/bin/python3")
KICAD_CLI = shutil.which("kicad-cli") or "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
BOM_FIELDS = "Reference,Value,Footprint,MPN,Manufacturer,${QUANTITY},BOM Comments"
BOM_LABELS = "Reference,Value,Footprint,MPN,Manufacturer,Qty,BOM Comments"
PCBWAY_COLUMNS = ["Line#", "Qty", "Designator", "MPN", "Manufacturer", "Description", "Package",
                  "Type"]
# the layers every board has besides copper; the copper ones come from the board
TECH = ["F.Mask", "B.Mask", "F.Silkscreen", "B.Silkscreen", "F.Paste", "B.Paste", "Edge.Cuts"]
NAME = "carrier"
# from wl-sync's export_fab.py (a49ee29): what kicad-cli names each layer's file, with Protel
# extensions (inner copper: gerber_name), the drill files, and the fixed stamp
GERBERS = {"F.Cu": "F_Cu.gtl", "B.Cu": "B_Cu.gbl", "F.Paste": "F_Paste.gtp", "B.Paste": "B_Paste.gbp",
           "F.Silkscreen": "F_Silkscreen.gto", "B.Silkscreen": "B_Silkscreen.gbo",
           "F.Mask": "F_Mask.gts", "B.Mask": "B_Mask.gbs", "Edge.Cuts": "Edge_Cuts.gm1"}
DRILLS = ["PTH.drl", "NPTH.drl", "PTH-drl_map.gbr", "NPTH-drl_map.gbr"]
STAMP = "2000-01-01T00:00:00"    # what every write-time stamp is rewritten to
DRILL_FILES = [f"{NAME}-{d}" for d in DRILLS]
_STAMPS = [
    # the Gerber comment and attribute, the drill-file header, the job file
    (re.compile(r"(G04 Created by KiCad \([^)]*\) date )[0-9-]+ [0-9:]+"),
     r"\g<1>" + STAMP.replace("T", " ")),
    (re.compile(r"(TF\.CreationDate,)[^*\n]*"), r"\g<1>" + STAMP),
    (re.compile(r"(; DRILL file .* date )\S+"), r"\g<1>" + STAMP),
    (re.compile(r'("CreationDate":\s*")[^"]*(")'), r"\g<1>" + STAMP + r"\g<2>"),
]
CONSIGNED = {"PIM722": "SUPPLIED BY THE LAB (consigned), PRE-PINNED on 2 x HTSW-110-07-G-D + "
                       "2 x HTSW-106-07-G-D (ruling R57): insert the pinned module's 2.54 mm "
                       "tails into U1 and solder them (THT). " + U1_ORIENTATION}


_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[()]')
_COPPER_ROW = re.compile(r'\(\s*\d+\s+"([^"]+\.Cu)"')


class FabError(SystemExit):
    """The board cannot be exported; the message says why."""


# ---- the board's copper: wl-pcbr's (28e0ccf) -------------------------------------------------
def gerber_name(layer: str) -> str:
    """What kicad-cli calls `layer`'s Gerber, after the board's name."""
    m = re.fullmatch(r"In(\d+)\.Cu", layer)
    return f"In{m.group(1)}_Cu.g{m.group(1)}" if m else GERBERS[layer]


def gerber_files(copper: list[str]) -> list[str]:
    return [f"{NAME}-{gerber_name(x)}" for x in copper + TECH] + [f"{NAME}-job.gbrjob"]


def copper_layers(board_text: str) -> list[str]:
    """The copper layers the board declares, in its layer table's order. A table this cannot
    read, or one that is not F.Cu, In1.Cu to InN.Cu and B.Cu, is refused: a copper layer with
    no Gerber would be made as bare laminate, or not at all."""
    m = re.search(r"\(layers\s*\(\s*\d", board_text)
    if not m:
        raise FabError("not writing fab outputs: the board has no layer table")
    depth = 0
    for tok in _TOKEN.finditer(board_text, m.start()):
        depth += {"(": 1, ")": -1}.get(tok.group(0), 0)
        if depth == 0:
            break
    have = _COPPER_ROW.findall(board_text[m.start():tok.end()])
    want = ["F.Cu"] + [f"In{i}.Cu" for i in range(1, len(have) - 1)] + ["B.Cu"]
    if len(have) < 2 or sorted(have) != sorted(want):
        raise FabError(f"not writing fab outputs: the board's copper layers are {have}, not a "
                       f"stack this can name")
    # items on one layer only (tracks, arcs, fills): a library pad's (layers ...) list may name
    # all thirty inner layers whatever the board has
    used = set(re.findall(r'\(layer\s+"((?:F|B|In\d+)\.Cu)"\s*\)', board_text)) - set(have)
    if used:
        raise FabError(f"not writing fab outputs: the board has copper on {sorted(used)}, which "
                       f"its layer table ({have}) does not declare: KiCad would drop it")
    return have


def check_job_layers(job: Path, copper: list[str]) -> None:
    """KiCad's own count of the board's copper layers, from the job file it wrote, against the
    layers plotted: a second reader of the board, so a table misread here does not pass."""
    n = json.loads(job.read_text())["GeneralSpecs"]["LayerNumber"]
    if n != len(copper):
        raise FabError(f"KiCad counts {n} copper layers; this plotted {len(copper)}: {copper}")


def run(*args: str) -> None:
    subprocess.run([KICAD_CLI, *args], check=True, capture_output=True, text=True)


def run_kicad(script: Path, *args: str) -> str:
    """One of our scripts under KiCad's own Python, which has pcbnew."""
    return subprocess.run([KICAD_PY, str(script), *args], check=True, capture_output=True, text=True).stdout


def export_bom(out: Path = BOM) -> Path:
    run("sch", "export", "bom", "--fields", BOM_FIELDS, "--labels", BOM_LABELS,
        "--group-by", "Value,Footprint,MPN", "-o", str(out), str(SCH))
    return out


def _expand(refs: str) -> list[str]:
    """kicad-cli's "C4-C7,C9" -> [C4, C5, C6, C7, C9]."""
    out: list[str] = []
    for part in (p.strip() for p in refs.split(",") if p.strip()):
        m = re.fullmatch(r"([A-Za-z]+)(\d+)-\1(\d+)", part)
        if m:
            out += [f"{m.group(1)}{n}" for n in range(int(m.group(2)), int(m.group(3)) + 1)]
        else:
            out.append(part)
    return out


def footprint_types(pcb_text: str) -> dict[str, str]:
    """Reference -> "SMD" or "THT", from each footprint's (attr ...) on the board."""
    types: dict[str, str] = {}
    for block in re.split(r"\n\t\(footprint ", pcb_text)[1:]:
        ref = re.search(r'\(property "Reference" "([^"]+)"', block)
        attr = re.search(r"\(attr ([a-z_]+)", block)
        if ref and attr:
            types[ref.group(1)] = {"smd": "SMD", "through_hole": "THT"}.get(attr.group(1), "")
    return types


def library_type(footprint: str) -> str:
    """"SMD" or "THT" from the library footprint's own (attr ...), for a part the board has not
    placed yet. The placed footprint is a copy of the library's, so the two agree; a placed
    part is always read from the board."""
    lib, name = footprint.split(":", 1)
    if lib == "wl-xarcade":
        path = HERE.parent / "lib" / "wl-xarcade.pretty" / f"{name}.kicad_mod"
    else:
        path = KICAD_FOOTPRINTS / f"{lib}.pretty" / f"{name}.kicad_mod"
    attr = re.search(r"\(attr ([a-z_]+)", path.read_text())
    return {"smd": "SMD", "through_hole": "THT"}.get(attr.group(1), "") if attr else ""


def pcbway_rows(bom_rows: list[dict[str, str]], types: dict[str, str]) -> list[dict[str, str]]:
    rows = []
    for n, r in enumerate(bom_rows, 1):
        refs = _expand(r["Reference"])
        kinds = sorted({types[x] for x in refs})
        assert len(kinds) == 1 and kinds[0], f"{r['Reference']}: mount type {kinds}"
        note = CONSIGNED.get(r["MPN"], r["BOM Comments"])
        desc = r["Value"] + (f"; {note}" if note else "")
        rows.append({"Line#": str(n), "Qty": r["Qty"], "Designator": ",".join(refs),
                     "MPN": r["MPN"] or "NONE (BLOCKED)", "Manufacturer": r["Manufacturer"],
                     "Description": desc, "Package": r["Footprint"].split(":", 1)[1],
                     "Type": kinds[0]})
    return rows


def write_pcbway_bom(out: Path = PCBWAY_BOM) -> Path:
    with BOM.open(newline="") as fh:
        bom_rows = list(csv.DictReader(fh))
    types = footprint_types(PCB.read_text())
    for r in bom_rows:      # a part not yet placed on the board: its library footprint's type
        for ref in _expand(r["Reference"]):
            if ref not in types:
                types[ref] = library_type(r["Footprint"])
    rows = pcbway_rows(bom_rows, types)
    with out.open("w", newline="") as fh:
        w = csv.DictWriter(fh, PCBWAY_COLUMNS, quoting=csv.QUOTE_ALL, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return out


def fix_stamps(path: Path) -> None:
    """wl-sync's (a49ee29): the write-time stamps, rewritten to STAMP."""
    text = path.read_text()
    for pat, rep in _STAMPS:
        text = pat.sub(rep, text)
    path.write_text(text)


def zip_gerbers(gdir: Path, dest: Path, copper: list[str]) -> None:
    """wl-sync's (a49ee29): the Gerbers and drill files, in a zip with fixed member times and
    order."""
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(gerber_files(copper) + DRILL_FILES):
            info = zipfile.ZipInfo(f, date_time=(2000, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, (gdir / f).read_bytes())


def run_drc(pcb: Path, report: Path) -> dict:
    """DRC with schematic parity on `pcb`, into `report`; stops if it did not run."""
    report.unlink(missing_ok=True)
    if not pcb.with_suffix(".kicad_sch").exists():    # kicad-cli would report no difference
        sys.exit(f"not writing fab outputs: no schematic beside {pcb} to compare it with")
    r = subprocess.run([KICAD_CLI, "pcb", "drc", "--format", "json", "--severity-all",
                        "--schematic-parity", "-o", str(report), str(pcb)],
                       capture_output=True, text=True)
    if r.returncode or not report.exists():
        sys.exit(f"not writing fab outputs: DRC did not run (exit {r.returncode}): "
                 f"{(r.stderr or r.stdout).strip()[-300:]}")
    drc = json.loads(report.read_text())
    missing = {"violations", "unconnected_items", "schematic_parity"} - set(drc)
    if missing:
        sys.exit(f"not writing fab outputs: the DRC report has no {sorted(missing)}")
    return drc


DRAWINGS = {f"{NAME}-assembly-top.pdf": ("F.Fab,Edge.Cuts", []),        # the back as seen from the back
            f"{NAME}-assembly-bottom.pdf": ("B.Fab,Edge.Cuts", ["--mirror"])}
TOP_FILES = [f"{NAME}-gerber.zip", "carrier-cpl.csv", "carrier-bom-pcbway.csv", *DRAWINGS]


def one_name(text: str) -> str:
    """The board with each part's name once on its fabrication layer: where the library draws ${REFERENCE}
    in the body, the footprint's own Reference beside it is hidden."""
    def hide(m: re.Match) -> str:
        block = m.group(0)
        if "${REFERENCE}" not in block:
            return block
        return re.sub(r'(\(property "Reference" .*?\(uuid "[^"]*"\))', r"\1\n\t\t\t(hide yes)", block, count=1,
                      flags=re.S)
    return re.sub(r"(?ms)^\t\(footprint .*?^\t\)$", hide, text)


def write_drawings(pcb: Path, out: Path) -> None:
    """The assembly drawings: every part's body and name, from above and from below, no name on a hole or on another (fab_names.py)."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / pcb.name
        copy.write_text(one_name(pcb.read_text()))
        run_kicad(HERE / "fab_names.py", str(copy))
        for name, (layers, more) in DRAWINGS.items():
            run("pcb", "export", "pdf", "--mode-single", "--layers", layers, "--black-and-white",
                "--scale", "0", "--no-property-popups", *more, "-o", str(out / name), str(copy))
            data = (out / name).read_bytes()        # the date, as long as it was: the PDF counts bytes
            data, n = re.subn(rb"/CreationDate \(D:[\d:]{19}\)", b"/CreationDate (D:2000:01:01:00:00:00)", data)
            if n != 1:
                raise FabError(f"{name}: {n} creation dates")
            (out / name).write_bytes(data)


def expected_files(pcb: Path = ROUTED_PCB) -> list[str]:
    """Everything `fab` writes for `pcb`."""
    return sorted(gerber_files(copper_layers(pcb.read_text())) + DRILL_FILES + TOP_FILES
                  + ["drc.json"])


def fab(force: bool, pcb: Path = ROUTED_PCB, out: Path = FAB) -> None:
    FAB, PCB = out, pcb  # noqa: N806 (where to, and the routed board, for every export below)
    FAB.mkdir(exist_ok=True)
    for f in TOP_FILES:                     # a failed run must leave no old zip to send
        (FAB / f).unlink(missing_ok=True)
    copper = copper_layers(PCB.read_text())
    drc = run_drc(PCB, FAB / "drc.json")
    errors = [v for v in drc["violations"] if v["severity"] == "error"]
    unconnected, parity = drc["unconnected_items"], drc["schematic_parity"]
    with BOM.open(newline="") as fh:
        blank = [r["Reference"] for r in csv.DictReader(fh) if not r["MPN"].strip()]
    problems = []
    if errors:
        problems.append(f"{len(errors)} DRC error(s)")
    if unconnected:
        problems.append(f"{len(unconnected)} unconnected item(s): the board is not routed")
    if parity:
        problems.append(f"{len(parity)} difference(s) from the schematic")
    if blank:
        problems.append(f"BOM line(s) with no MPN: {blank} (procurement-check.md)")
    if problems and not force:
        sys.exit("not writing fab outputs: " + "; ".join(problems))
    run("pcb", "export", "gerbers", "--layers", ",".join(copper + TECH),
        "--subtract-soldermask", "--no-x2", "--no-netlist", "-o", str(FAB) + "/", str(PCB))
    run("pcb", "export", "drill", "--format", "excellon", "--drill-origin", "absolute",
        "--excellon-zeros-format", "decimal", "--excellon-oval-format", "alternate",
        "--excellon-units", "mm", "--excellon-separate-th", "--generate-map",
        "--map-format", "gerberx2", "-o", str(FAB) + "/", str(PCB))
    for f in gerber_files(copper) + DRILL_FILES:
        if not (FAB / f).exists():
            raise FabError(f"kicad-cli wrote no {f}")
        fix_stamps(FAB / f)
    check_job_layers(FAB / f"{NAME}-job.gbrjob", copper)
    zip_gerbers(FAB, FAB / f"{NAME}-gerber.zip", copper)
    run("pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both",
        "-o", str(FAB / "carrier-cpl.csv"), str(PCB))
    write_pcbway_bom(FAB / "carrier-bom-pcbway.csv")
    write_drawings(PCB, FAB)
    for p in problems:
        print("WARNING (forced):", p)
    print("wrote", FAB, "copper", ", ".join(copper))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("what", choices=["bom", "fab"])
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--board", type=Path, default=ROUTED_PCB,
                    help="the routed board (default: hardware/carrier/routed/carrier.kicad_pcb)")
    a = ap.parse_args()
    if a.what == "bom":
        print("wrote", export_bom())
        print("wrote", write_pcbway_bom())
    else:
        fab(a.force, a.board)


if __name__ == "__main__":
    main()
