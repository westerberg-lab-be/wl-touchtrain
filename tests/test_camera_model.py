"""The model folder: the C++ (camera/src/model.cpp) and the Python (wl_xarcade/faceid/model.py) take and refuse the same ones."""

import hashlib
import json
import random
import struct

import pytest

from camera_build import Check
from wl_xarcade.faceid.model import LENGTH, ModelError, load_model, write_model

NUMBERS = {"face_least": 0.5, "point_least": 0.2, "unknown_beyond": 0.4, "nearest": 5, "sure": [[0.05, 0.5], [0.2, 0.99]], "agree": 3}


@pytest.fixture(scope="module")
def check():
    c = Check("judge-check")
    yield c
    c.close()


def axis(i, sign=1.0):
    return [sign if k == i else 0.0 for k in range(LENGTH)]


def make(folder, animals=("a01", "a02"), known=((0, axis(0)), (1, axis(1)), (1, axis(2))), **changed):
    networks = {}
    for k, which in enumerate(("faces", "landmarks", "vectors")):
        path = folder.parent / f"{which}.in"
        path.write_bytes(which.encode() * 40)
        networks[which] = (path, 100 + k)
    return write_model(folder, name="made up", networks=networks, animals=list(animals), known=list(known), **{**NUMBERS, **changed})


def ask(check, folder):
    [reply] = check.many([{"op": "model", "folder": str(folder), "spout": [0, 0, 1]}])
    return reply


def refused(check, folder):
    with pytest.raises(ModelError) as e:
        load_model(folder)
    reply = ask(check, folder)
    assert reply.get("field") == e.value.field, (reply, str(e.value))
    return e.value.field


def test_the_checksum_is_sha256(check):
    texts = ["", "abc", *("x" * n for n in (55, 56, 63, 64, 65, 119, 120, 1000))]
    assert check.many([{"op": "sha256", "text": t} for t in texts]) == [hashlib.sha256(t.encode()).hexdigest() for t in texts]


def test_both_read_the_same(check, tmp_path):
    m = make(tmp_path / "m")
    assert ask(check, m.folder) == {"name": "made up", "animals": ["a01", "a02"], "known": 3, "sizes": [100, 101, 102], "sure": [[0.05, 0.5], [0.2, 0.99]],
                                    "numbers": [0.5, 0.2, 0.4, 5, 3]}


def test_a_folder_with_no_known_animals_is_a_good_one(check, tmp_path):
    m = make(tmp_path / "m", animals=(), known=(), sure=[])
    assert ask(check, m.folder)["animals"] == [] and m.known == ()


def paths(told, at=()):
    for key, value in told.items():
        yield (*at, key)
        if isinstance(value, dict):
            yield from paths(value, (*at, key))


def change(folder, at, value=None, remove=False):
    told = json.loads((folder / "model.json").read_text())
    part = told
    for key in at[:-1]:
        part = part[key]
    if remove:
        del part[at[-1]]
    else:
        part[at[-1]] = value
    (folder / "model.json").write_text(json.dumps(told))


def test_every_field_is_needed_and_no_other_is_taken(check, tmp_path):
    m = make(tmp_path / "m")
    whole = (m.folder / "model.json").read_text()
    every = list(paths(json.loads(whole)))
    assert len(every) == 11 + 3 + 9 + 2
    for at in every:
        change(m.folder, at, remove=True)
        assert refused(check, m.folder) == ".".join(at)
        (m.folder / "model.json").write_text(whole)
        change(m.folder, (*at[:-1], "more"), 1)
        assert refused(check, m.folder) == ".".join((*at[:-1], "more"))
        (m.folder / "model.json").write_text(whole)
        change(m.folder, at, None)
        assert refused(check, m.folder).startswith(".".join(at))
        (m.folder / "model.json").write_text(whole)


@pytest.mark.parametrize("at, value", [
    ("format", 2), ("format", True), ("format", 1.0), ("name", ""), ("name", "x" * 101), ("networks.faces.size", 0), ("networks.faces.size", 224.0), ("networks.faces.size", 5000),
    ("networks.vectors.file", "../vectors.in"), ("networks.vectors.file", ".."), ("networks.vectors.file", "gone.onnx"), ("networks.landmarks.sha256", "0" * 64),
    ("animals", ["a01"]), ("animals", ["a01", "a02", "a03"]), ("animals", ["a01", "a01"]), ("animals", ["a01", "A 2"]), ("animals", "a01"), ("known.sha256", "0" * 64),
    ("face_least", 1.1), ("face_least", -0.1), ("face_least", "0.5"), ("face_least", True), ("point_least", 2), ("unknown_beyond", 2.1), ("nearest", 0), ("nearest", 1.5),
    ("agree", 0), ("sure", [[0.1]]), ("sure", [[0.1, 0.5], [0.1, 0.6]]), ("sure", [[0.1, 0.5], [0.2, 0.4]]), ("sure", [[0.1, 1.5]]), ("sure", {"0.1": 1})])
def test_a_field_that_makes_no_sense_is_refused_alike(check, tmp_path, at, value):
    m = make(tmp_path / "m")
    change(m.folder, at.split("."), value)
    field = refused(check, m.folder)
    assert field == at or (at == "animals" and field == "known")


def test_a_file_missing_changed_or_cut_short_is_refused(check, tmp_path):
    m = make(tmp_path / "m")
    for file in ("faces.onnx", "landmarks.onnx", "vectors.onnx", "known.bin", "model.json"):
        path = m.folder / file
        whole = path.read_bytes()
        named = {"known.bin": "known", "model.json": "model.json"}.get(file, f"networks.{file[:-5]}")
        for bad in (whole[:-1], whole[:-1] + bytes([whole[-1] ^ 1]), None):
            path.unlink()
            if bad is not None:
                path.write_bytes(bad)
            if not (file == "model.json" and bad == whole[:-1]):       # only its last newline is gone
                assert refused(check, m.folder).startswith(named)
            path.write_bytes(whole)
    load_model(m.folder)


@pytest.mark.parametrize("rows", [[(0, 1.0), (1, 0.9)], [(0, 1.0), (1, float("nan"))], [(0, 1.0), (2, 1.0)], b"short"])
def test_known_pictures_that_make_no_sense_are_refused(check, tmp_path, rows):
    m = make(tmp_path / "m")
    data = rows if isinstance(rows, bytes) else b"".join(struct.pack(f"<I{LENGTH}f", which, *axis(0, length)) for which, length in rows)
    (m.folder / "known.bin").write_bytes(data)
    change(m.folder, ("known", "sha256"), hashlib.sha256(data).hexdigest())
    assert refused(check, m.folder) == "known"


def test_random_damage_is_judged_alike(check, tmp_path):
    m = make(tmp_path / "m")
    whole = (m.folder / "model.json").read_bytes()
    r, odd = random.Random(1), []
    for k in range(400):
        bad = bytearray(whole)
        for _ in range(r.randint(1, 2)):
            bad[r.randrange(len(bad))] = r.choice(b'0159.-e"{}[]:, atn')
        (m.folder / "model.json").write_bytes(bad)
        try:
            load_model(m.folder)
            mine = None
        except ModelError as e:
            mine = e.field
        theirs = ask(check, m.folder).get("field")
        if (mine is None) != (theirs is None):
            odd.append((bytes(bad), mine, theirs))
    assert not odd, odd[:3]
