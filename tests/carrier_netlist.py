"""The carrier's netlist as KiCad itself computes it, for the sheet contract tests.

`kicad-cli sch export netlist --format kicadxml` on the root schematic, parsed into
{net: {(ref, pin)}} and {ref: (value, lib_id)}. Reading KiCad's own netlist rather than
the generator's intentions is the point: a label one grid step off its pin, or two pins on
one coordinate, shows up here and nowhere else.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ROOT = REPO / "hardware" / "carrier" / "carrier.kicad_sch"
KICAD_CLI = shutil.which("kicad-cli")


@dataclass(frozen=True)
class Netlist:
    nets: dict[str, frozenset[tuple[str, str]]]
    comps: dict[str, tuple[str, str]]       # ref -> (value, lib:part)
    sheet_of: dict[str, str]                # ref -> sheet file name ("pi_mcu.kicad_sch")
    pintype: dict[tuple[str, str], str]     # (ref, pin) -> electrical type ("power_out", ...)

    def net_of(self, ref: str, pin: str) -> str:
        hits = [n for n, nodes in self.nets.items() if (ref, pin) in nodes]
        assert len(hits) == 1, f"{ref}.{pin} on {hits}"
        return hits[0]

    def refs(self, lib_part: str, sheet: str | None = None) -> list[str]:
        return sorted(r for r, (_, lp) in self.comps.items()
                      if lp == lib_part and (sheet is None or self.sheet_of[r] == sheet))


@lru_cache(maxsize=1)
def netlist() -> Netlist:
    assert KICAD_CLI, "kicad-cli not on PATH"
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "carrier.xml"
        subprocess.run([KICAD_CLI, "sch", "export", "netlist", "--format", "kicadxml",
                        "-o", str(out), str(ROOT)], check=True, capture_output=True)
        root = ET.parse(out).getroot()
    comps, sheet_of = {}, {}
    for c in root.find("components"):
        lib = c.find("libsource")
        comps[c.get("ref")] = (c.findtext("value"), f'{lib.get("lib")}:{lib.get("part")}')
        sheet_of[c.get("ref")] = Path(c.find("sheetpath").get("names").strip("/") or "root").name
        sp = c.find("property[@name='Sheetfile']")
        if sp is not None:
            sheet_of[c.get("ref")] = Path(sp.get("value")).name
    nets, pintype = {}, {}
    for n in root.find("nets"):
        nodes = n.findall("node")
        nets[n.get("name")] = frozenset((nd.get("ref"), nd.get("pin")) for nd in nodes)
        pintype.update({(nd.get("ref"), nd.get("pin")): nd.get("pintype") for nd in nodes})
    return Netlist(nets, comps, sheet_of, pintype)


@lru_cache(maxsize=1)
def erc() -> dict:
    assert KICAD_CLI, "kicad-cli not on PATH"
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "erc.json"
        subprocess.run([KICAD_CLI, "sch", "erc", "--format", "json", "--severity-all",
                        "-o", str(out), str(ROOT)], check=True, capture_output=True)
        return json.loads(out.read_text())


def erc_violations(severity: str) -> list[dict]:
    return [v for s in erc()["sheets"] for v in s["violations"] if v["severity"] == severity]
