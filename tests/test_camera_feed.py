"""The C++ feed (camera/src/feed.cpp) judges every line as the Python does (wl_xarcade/faceid/feed.py)."""

import base64
import json
import random
from pathlib import Path

import pytest

from camera_build import Check
from wl_xarcade.faceid.feed import KINDS, MAX_LINE, FeedError, decode, encode
from wl_xarcade.faceid.vectors import line_of

VECTORS = json.loads((Path(__file__).resolve().parents[1] / "docs/identity-vectors/identity-v1.json").read_text())


@pytest.fixture(scope="module")
def check():
    c = Check()
    yield c
    c.close()


def ask(sender: str, line: bytes) -> dict:
    return {"op": "decode", "sender": sender, "line_b64": base64.b64encode(line).decode()}


def python(sender: str, line: bytes) -> dict:
    try:
        return {"again": json.loads(encode(decode(line, sender)))}
    except FeedError as bad:
        return {"kind": bad.kind}


def test_every_valid_line_reads_and_writes_the_same(check):
    asked = [ask(v["sender"], line_of(v)) for v in VECTORS["valid"]]
    for v, got in zip(VECTORS["valid"], check.many(asked), strict=True):
        assert got == python(v["sender"], line_of(v)), v["line"]
        assert "again" in got


def test_every_invalid_line_is_refused_for_the_same_reason(check):
    asked = [ask(v["sender"], line_of(v)) for v in VECTORS["invalid"]]
    for v, got in zip(VECTORS["invalid"], check.many(asked), strict=True):
        assert got == {"kind": v["kind"]}, v


ODD = [None, True, False, 0, 1, -1, 1.0, 0.5, 1.5, 2**63 - 1, 2**63, 2**64, 10**30, "", "m07", "M07", "m07m07m07", "é", "x" * 200,
       "é" * 200, "x" * 201, "\x7f\x00", [], ["m07"], ["m07", "m07"], ["m07", 3], [1, 2], [2, 1], [[1]], {}, {"n": 1}, "yes",
       "nobody", "several", "unsure", "/9j/", "/9j", "/9j/=", "====", "!!!!", "YQ==", "YR=="]


def damaged(r: random.Random) -> tuple[str, bytes]:
    """An example line with something wrong with it, or not."""
    v = r.choice(VECTORS["valid"])
    line = v["line"].encode()
    if r.random() < 0.25:
        k = r.randrange(len(line))
        line = line[:k] + bytes([r.randrange(256)]) * r.randrange(3) + line[k + r.randrange(2):]
        return v["sender"], line
    obj = json.loads(line)
    for _ in range(r.randrange(1, 3)):
        name = r.choice(list(obj)) if obj else "type"
        what = r.randrange(4)
        if what == 0:
            obj.pop(name, None)
        elif what == 1:
            obj["not_ours"] = r.choice(ODD)
        else:
            obj[name] = r.choice(ODD)
    return r.choice((v["sender"], v["sender"], "host", "service")), json.dumps(obj, ensure_ascii=r.random() < 0.5).encode()


def too_large(line: bytes) -> bool:
    """Whether it holds a number too large for any float: the known difference below."""
    try:
        return "Infinity" in json.dumps(json.loads(line))
    except ValueError:
        return False


def test_random_damage_is_judged_alike(check):
    r = random.Random(20261223)
    made = [damaged(r) for _ in range(3000)]
    lines = [k for k in made if not too_large(k[1])]
    assert len(lines) > 2990
    want = [python(*k) for k in lines]
    for k, w, got in zip(lines, want, check.many([ask(*k) for k in lines]), strict=True):
        assert got == w, k
    seen = {w.get("kind", "fine") for w in want}
    assert seen == {"fine", *KINDS} - {"too_long"}, "the damage did not reach every kind"


@pytest.mark.parametrize("line, want", [
    (b" " * MAX_LINE + b"\n", "too_long"),
    (b"\xef\xbb\xbf" + VECTORS["valid"][0]["line"].encode(), "not_json"),       # a byte order mark
    (b'{"type":"dose","n":NaN,"at":1}', "not_json"),
    (b'{"type":"dose","n":Infinity,"at":1}', "not_json"),
])
def test_lines_that_parsers_often_treat_differently(check, line, want):
    assert check.many([ask("host", line)]) == [{"kind": want}] == [python("host", line)]


def test_the_two_known_differences_are_only_these(check):
    """Python's reader takes half a surrogate pair, and a number too large for any float; the C++ one calls both not JSON.
    wl-xcon sends neither."""
    for line in (b'{"type":"hello","session":"\\ud800","group":"g","animals":[],"unanswered":[],"proto":1}',
                 b'{"type":"dose","n":1,"at":1,"extra":1e999}'):
        assert "again" in python("host", line)
        assert check.many([ask("host", line)]) == [{"kind": "not_json"}]
