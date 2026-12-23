"""Counts for comparing routed carrier boards (how Task 13 chose between routers).

Forked from wl-sync's hardware/breakout/bakeoff/count_drc.py at a49ee29, where it compared
the breakout's routing candidates. wl-pcbr took that tool over (wl_pcbr/count_drc.py), and
wl.yaml `tools:` follows it there, reconciled at b0f0358: its warning for a missing library
table is carried; its caller-supplied regions, plane nets and names are not, being fixed
here. Kept: the per-layer track count, the via count, the inner-layer signal length, the
rule areas and the staged DRC counted by class and by the rule a clearance names. Changed
for the carrier: the stage is hardware/carrier/'s project, rules and library tables; the
plane nets are the carrier's (GND, +3V3, +12V); the breakout's split at J45 and its
optocoupler field, places on that board, are gone. Added: the track length per layer, the
DRC classes split by severity, and the count of unconnected items, which the breakout's
candidates never had.

Run with KiCad's Python from the repository root, on any candidate boards:

    /Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3 \\
        hardware/gen/count_drc.py hardware/carrier/routed/carrier.kicad_pcb [OTHER.kicad_pcb ...]

For each board it prints one JSON object. `drc` refills the zones, as the judge's DRC does
not need to (the routed board is filled when built), so a candidate from another router is
graded on the same fill.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
CARRIER = REPO / "hardware" / "carrier"
CLI = shutil.which("kicad-cli") or "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
PLANE_NETS = frozenset({"GND", "+3V3", "+12V"})


def staged_drc(board: Path) -> dict:
    work = Path(tempfile.mkdtemp(prefix="count-drc-"))
    try:
        c = work / "hardware" / "carrier"
        c.mkdir(parents=True)
        os.symlink(REPO / "hardware" / "lib", work / "hardware" / "lib")
        for name in ("carrier.kicad_pro", "carrier.kicad_dru", "fp-lib-table", "sym-lib-table"):
            if (CARRIER / name).exists():
                shutil.copyfile(CARRIER / name, c / name)
            else:    # from wl-pcbr c7fc8f5
                print(f"count_drc: no {name} in {CARRIER}; DRC runs without it", file=sys.stderr)
        pcb = c / "carrier.kicad_pcb"
        shutil.copyfile(board, pcb)
        out = c / "drc.json"
        subprocess.run([CLI, "pcb", "drc", "--severity-all", "--refill-zones", "--format",
                        "json", "-o", str(out), str(pcb)], check=True, capture_output=True)
        d = json.loads(out.read_text())
    finally:
        shutil.rmtree(work, ignore_errors=True)
    classes, rules = {}, {}
    for v in d["violations"]:
        key = f"{v['type']} ({v['severity']})"
        classes[key] = classes.get(key, 0) + 1
        if v["type"] != "clearance":
            continue
        m = re.search(r"rule '([^']+)'|netclass '([^']+)'", v["description"])
        r = (m.group(1) or f"netclass {m.group(2)}") if m else v["description"]
        rules[r] = rules.get(r, 0) + 1
    return {"classes": dict(sorted(classes.items())), "clearance_by_rule": rules,
            "unconnected": len(d.get("unconnected_items", []))}


def count(board: Path) -> dict:
    import pcbnew
    b = pcbnew.LoadBoard(str(board))
    mm = pcbnew.ToMM
    canon = {pcbnew.F_Cu: "F.Cu", pcbnew.In1_Cu: "In1.Cu", pcbnew.In2_Cu: "In2.Cu",
             pcbnew.B_Cu: "B.Cu"}
    tracks, vias, length = {}, 0, {}
    inner = {"In1.Cu": 0.0, "In2.Cu": 0.0}
    for t in b.GetTracks():
        if t.GetClass() == "PCB_VIA":
            vias += 1
            continue
        ln = canon.get(t.GetLayer(), b.GetLayerName(t.GetLayer()))
        tracks[ln] = tracks.get(ln, 0) + 1
        length[ln] = length.get(ln, 0.0) + mm(t.GetLength())
        if ln in inner and t.GetNetname() not in PLANE_NETS:
            inner[ln] += mm(t.GetLength())
    areas = {}
    for z in b.Zones():
        if z.GetIsRuleArea():
            areas[z.GetZoneName()] = sorted(canon[l] for l in canon if z.GetLayerSet().Contains(l))
    return {"board": str(board), "tracks_by_layer": dict(sorted(tracks.items())), "vias": vias,
            "track_mm_by_layer": {k: round(v, 1) for k, v in sorted(length.items())},
            "inner_signal_mm": {k: round(v, 1) for k, v in inner.items()},
            "rule_areas": dict(sorted(areas.items())), "drc": staged_drc(board)}


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        print(json.dumps(count(Path(arg).resolve()), indent=1), flush=True)
