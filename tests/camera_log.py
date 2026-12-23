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
    complete: bool | None


@dataclass(frozen=True)
class Log:
    path: Path
    start: dict
    pictures: list[Picture]
    stop: dict | None       # None: the run was cut off


def read_log(path: Path) -> Log:
    lines = path.read_text().splitlines()
    first, last = json.loads(lines[0].removeprefix("# ")), None
    if lines[-1].startswith("# "):
        last = json.loads(lines.pop().removeprefix("# "))
    rows = csv.DictReader(lines[1:])
    return Log(path, first["start"], [Picture(int(r["frame"]), int(r["camera_ns"]), int(r["mono_ns"]), int(r["utc_ns"]),
                                              {"": None, "0": False, "1": True}[r["complete"]]) for r in rows],
               last and last["stop"])
