"""Reads the camera program's log of its pictures (docs/picture-log-note.md)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Picture:
    frame: int | None           # None: a broken picture, whose number is not sure
    camera_ns: int | None       # None: the camera gave no time
    mono_ns: int
    utc_ns: int
    exposure_ns: int | None
    complete: bool | None


def _row(line: str) -> Picture | None:
    """Nothing for a line without exactly the right fields: a disk that was full may have kept part of a row."""
    if not re.fullmatch(r"\d*,(-?\d+)?,\d+,\d+,\d*,[01]?", line):
        return None
    *numbers, complete = line.split(",")
    return Picture(*(int(n) if n else None for n in numbers), {"": None, "0": False, "1": True}[complete])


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
    assert lines[1] == "frame,camera_ns,mono_ns,utc_ns,exposure_ns,complete"
    return Log(path, first["start"], [p for p in map(_row, lines[2:]) if p], last and last["stop"])
