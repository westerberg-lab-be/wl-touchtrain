"""Reads the camera program's log of its pictures (docs/picture-log-note.md)."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Picture:
    frame: int
    camera_ns: int
    mono_ns: int
    utc_ns: int
    exposure_ns: int
    complete: bool | None


@dataclass(frozen=True)
class Log:
    path: Path
    start: dict
    pictures: list[Picture]
    stop: dict | None       # None: the run was cut off


def read_log(path: Path) -> Log:
    # A power cut can leave the last line half written: only one that ends in a newline counts.
    lines = path.read_bytes().rpartition(b"\n")[0].decode().split("\n")
    first, last = json.loads(lines[0].removeprefix("# ")), None
    if lines[-1].startswith("# "):
        last = json.loads(lines.pop().removeprefix("# "))
    # Nor does one without exactly the right fields: a disk that was full may have kept part of a row.
    width = lines[1].count(",")
    rows = csv.DictReader([lines[1], *(r for r in lines[2:] if r.count(",") == width and all(v.isdigit() for v in r.split(",")[:-1]))])
    return Log(path, first["start"], [Picture(int(r["frame"]), int(r["camera_ns"]), int(r["mono_ns"]), int(r["utc_ns"]), int(r["exposure_ns"]),
                                              {"": None, "0": False, "1": True}[r["complete"]]) for r in rows],
               last and last["stop"])
