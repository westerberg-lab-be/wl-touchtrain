"""The camera program's model folder: three networks, the known animals' vectors, and model.json, which describes them.

The enrolling tool writes one; the camera program reads it (camera/src/model.cpp, held to this by tests/test_camera_model.py). Nothing
in it has a default. Whatever is missing, unknown, wrong or changed is refused by its name.
"""

from __future__ import annotations

import hashlib
import json
import math
import struct
from dataclasses import dataclass
from pathlib import Path

from .feed import FeedError, check_ids

FORMAT = 1
LENGTH = 384                                    # numbers in a vector
NETWORKS = ("faces", "landmarks", "vectors")
_ROW = struct.Struct(f"<I{LENGTH}f")            # which animal, and its picture's vector


class ModelError(Exception):
    """`field` is what is wrong, such as networks.faces.sha256."""

    def __init__(self, field: str, why: str) -> None:
        super().__init__(f"{field}: {why}")
        self.field = field


@dataclass(frozen=True)
class Model:
    folder: Path
    name: str
    sizes: dict[str, int]                       # each network's picture, in pixels a side
    animals: tuple[str, ...]
    known: tuple[tuple[int, tuple[float, ...]], ...]    # (index in animals, vector of length 1)
    face_least: float                           # a face's lowest score
    point_least: float                          # a point's lowest score, to count as seen
    unknown_beyond: float                       # a face farther than this from every animal is unknown
    nearest: int                                # an animal's distance is the mean of so many nearest pictures
    sure: tuple[tuple[float, float], ...]       # (margin over the second animal, confidence from there on), rising
    agree: int                                  # pictures in a row that name an animal before it has a confidence


_FIELDS = {"format", "name", "networks", "animals", "known", "face_least", "point_least", "unknown_beyond", "nearest", "sure", "agree"}


def _need(ok: bool, field: str, why: str) -> None:
    if not ok:
        raise ModelError(field, why)


def _object(value, fields: set[str], at: str) -> dict:
    _need(isinstance(value, dict), at or "model.json", "is an object")
    dot = f"{at}." if at else ""
    for key in sorted(fields - value.keys()):
        raise ModelError(dot + key, "is missing")
    for key in sorted(value.keys() - fields):
        raise ModelError(dot + key, "is not a field")
    return value


def _whole(value, field: str, most: int) -> int:
    _need(type(value) is int and 1 <= value <= most, field, f"is a whole number from 1 to {most}")
    return value


def _part(value, field: str, most: float = 1.0) -> float:
    _need(type(value) in (int, float) and 0 <= value <= most, field, f"is a number from 0 to {most:g}")
    return float(value)


def _file(folder: Path, value: dict, at: str) -> bytes:
    name = value["file"]
    _need(isinstance(name, str) and name not in ("", ".", "..") and not set(name) & set("/\\\0"), f"{at}.file", "is the name of a file in the folder")
    try:
        data = (folder / name).read_bytes()
    except OSError as e:
        raise ModelError(f"{at}.file", f"{name}: {e.strerror}") from None
    _need(value["sha256"] == hashlib.sha256(data).hexdigest(), f"{at}.sha256", f"{name} is not the file described")
    return data


def load_model(folder: Path) -> Model:
    try:
        told = json.loads((folder / "model.json").read_bytes())
    except (OSError, ValueError) as e:
        raise ModelError("model.json", str(e)) from None
    _object(told, _FIELDS, "")
    _need(type(told["format"]) is int and told["format"] == FORMAT, "format", f"is {FORMAT}")
    _need(isinstance(told["name"], str) and 0 < len(told["name"].encode()) <= 100, "name", "is 1 to 100 bytes of text")
    _object(told["networks"], set(NETWORKS), "networks")
    sizes = {}
    for which in NETWORKS:
        at = f"networks.{which}"
        _object(told["networks"][which], {"file", "sha256", "size"}, at)
        sizes[which] = _whole(told["networks"][which]["size"], f"{at}.size", 4096)
        _file(folder, told["networks"][which], at)
    animals = told["animals"]
    try:
        check_ids(tuple(animals) if isinstance(animals, list) else None, "animals")
    except FeedError as e:
        raise ModelError("animals", str(e)) from None
    _object(told["known"], {"file", "sha256"}, "known")
    data = _file(folder, told["known"], "known")
    _need(len(data) % _ROW.size == 0, "known", f"has rows of {_ROW.size} bytes")
    known = tuple((which, tuple(vector)) for which, *vector in _ROW.iter_unpack(data))
    _need({which for which, _ in known} == set(range(len(animals))), "known", "has pictures of each animal and of no other")
    _need(all(abs(math.fsum(v * v for v in vector) - 1) < 1e-3 for _, vector in known), "known", "has vectors of length 1")
    sure = told["sure"]
    _need(isinstance(sure, list) and all(isinstance(s, list) and len(s) == 2 for s in sure), "sure", "is a list of [margin, confidence]")
    steps = tuple((_part(m, "sure", 2), _part(c, "sure")) for m, c in sure)
    _need(all(a[0] < b[0] and a[1] <= b[1] for a, b in zip(steps, steps[1:])), "sure", "rises")
    return Model(folder, told["name"], sizes, tuple(animals), known, _part(told["face_least"], "face_least"), _part(told["point_least"], "point_least"),
                 _part(told["unknown_beyond"], "unknown_beyond", 2), _whole(told["nearest"], "nearest", 1000), steps, _whole(told["agree"], "agree", 1000))


def write_model(folder: Path, *, name: str, networks: dict[str, tuple[Path, int]], animals: list[str], known: list[tuple[int, list[float]]],
                **numbers) -> Model:
    """Make a new folder, and read it back. `networks` gives each one's file and size, `numbers` the other fields."""
    folder.mkdir(parents=True)

    def put(file: str, data: bytes) -> dict:
        (folder / file).write_bytes(data)
        return {"file": file, "sha256": hashlib.sha256(data).hexdigest()}

    told = {"format": FORMAT, "name": name,
            "networks": {which: {**put(f"{which}.onnx", Path(path).read_bytes()), "size": size} for which, (path, size) in networks.items()},
            "animals": animals, "known": put("known.bin", b"".join(_ROW.pack(which, *vector) for which, vector in known)), **numbers}
    (folder / "model.json").write_text(json.dumps(told, indent=2) + "\n")
    return load_model(folder)
