"""The identity feed's codec (docs/superpowers/specs/2026-12-23-identity-feed-design.md §3, §4):
one JSON object a line, and nothing accepted that could not be true."""

import json
import math
from dataclasses import fields, replace

import pytest

from wl_touchtrain.faceid.feed import (
    Dose, DoseEnd, Drank, Error, FeedError, HostHello, Reading, ServiceHello, Unanswered, decode,
    encode,
)

NAMED = Drank(41, 5, "animal", "m07", ("m07",), False, 0.97, None, "r1", (3, 9))
NOBODY = Drank(41, 5, "nobody", None, (), False, None, None, "r1", (3, 9))
SEVERAL = Drank(41, 5, "not_judged", None, ("m07", "m08"), False, None, "several", "r1", (3, 9))
STRANGER = Drank(41, 5, "not_judged", None, (), True, None, "not_enrolled", "r1", (3, 9))
RESTARTED = Drank(41, 5, "not_judged", None, (), False, None, "restarted", None, None)
SEEN = Reading("confirmed", "m07", 0.5, 5, "r1", 3)

SAMPLES = [
    ("host", HostHello("s1", "cage4", ("m07", "m08"))),
    ("host", HostHello("s1", "cage4", ())),
    ("host", HostHello("s1", "cage4", (), (Unanswered(1, 5, 9), Unanswered(1, 7, None)))),
    ("host", Dose(41, 0)),
    ("host", DoseEnd(41, 5, "uncertain")),
    ("service", ServiceHello("standin", "none", False, ("m08",), 2000, 2000)),
    ("service", SEEN),
    ("service", Reading("nobody", None, None, 5, "r1", 3)),
    ("service", Reading("unknown", None, None, 5, "r1", 3, jpeg=b"\xff\xd8\x00\n")),
    ("service", Reading("several", None, None, 5, "r1", 3, ("m07", "m08"))),
    ("service", NAMED), ("service", NOBODY), ("service", SEVERAL),
    ("service", STRANGER), ("service", RESTARTED),
    ("service", replace(SEVERAL, animals=("m07",), unknown_drinker=True)),
    ("service", Error("replaced")),
]


def hello(**changes) -> bytes:
    return json.dumps({"type": "hello", "proto": 1, "session": "s", "group": "g", "animals": [],
                       "unanswered": [], **changes}).encode() + b"\n"


def kind(line: bytes, sender: str) -> str:
    with pytest.raises(FeedError) as caught:
        decode(line, sender)
    return caught.value.kind


@pytest.mark.parametrize("sender,msg", SAMPLES)
def test_every_message_survives_a_round_trip(sender, msg):
    line = encode(msg)
    assert line.endswith(b"\n") and line.count(b"\n") == 1
    assert decode(line, sender) == msg


def test_the_designs_example_line_decodes():
    line = (b'{"type":"drank","n":41,"dose_at":812345000000000,"result":"animal","animal":"m07",'
            b'"animals":["m07"],"unknown_drinker":false,"confidence":0.97,"reason":null,'
            b'"run":"20270301T081502Z-3f9a","frames":[9120,9211]}\n')
    assert decode(line, "service") == Drank(41, 812345000000000, "animal", "m07", ("m07",), False,
                                            0.97, None, "20270301T081502Z-3f9a", (9120, 9211))


def test_an_unknown_field_is_ignored_and_an_unknown_type_is_not():
    assert decode(b'{"type":"dose","n":1,"at":5,"new":true}\n', "host") == Dose(1, 5)
    assert kind(b'{"type":"dose_late","n":1}\n', "host") == "unknown_type"
    assert kind(b'{"type":"drank"}\n', "host") == "unknown_type"      # wrong direction
    assert kind(b'{"type":["dose"]}\n', "host") == "unknown_type"
    assert kind(b'{"n":1}\n', "host") == "missing_field"


@pytest.mark.parametrize("line,want", [
    (b"{nope\n", "not_json"), (b"[1]\n", "not_json"), (b"\xff\n", "not_json"), (b"\n", "not_json"),
    (b"[" * 100_000 + b"\n", "not_json"),
    (b'{"type":"dose","n":' + b"9" * 5000 + b',"at":5}\n', "not_json"),
    (b'{"type":"dose","n":1}\n', "missing_field"),
    (b'{"type":"dose","n":true,"at":5}\n', "bad_value"),
    (b'{"type":"dose","n":0,"at":5}\n', "bad_value"),
    (b'{"type":"dose","n":1,"at":-1}\n', "bad_value"),
    (b'{"type":"dose","n":1,"at":5.0}\n', "bad_value"),
    (b'{"type":"dose","n":1,"at":9223372036854775808}\n', "bad_value"),
    (b'{"type":"dose_end","n":1,"at":5,"given":"partly"}\n', "bad_value"),
    (b'{"type":"hello","proto":2}\n', "proto"),
    (b'{"type":"hello","proto":true}\n', "proto"),
    (b'{"type":"hello"}\n', "missing_field"),
    (b'{"type":"hello","proto":1,"session":"s","group":"g","animals":[]}\n', "missing_field"),
    (hello(session=""), "bad_value"),
    (hello(animals="m07"), "bad_value"),
    (hello(animals=[["m07"]]), "bad_value"),
    (hello(unanswered={}), "bad_value"),
    (hello(unanswered=[5]), "bad_value"),
    (hello(unanswered=[{"n": 1, "at": 5}]), "missing_field"),
    (hello(unanswered=[{"n": 0, "at": 5, "end_at": None}]), "bad_value"),
    (hello(unanswered=[{"n": 1, "at": 5, "end_at": 4}]), "bad_value"),
    (hello(unanswered=[{"n": 1, "at": 5, "end_at": 6}] * 2), "bad_value"),
])
def test_broken_host_lines(line, want):
    assert kind(line, "host") == want


def test_a_picture_that_is_not_base64_is_refused():
    line = b'{"type":"reading","seen":"unknown","animal":null,"confidence":null,"at":1,' \
           b'"run":"r","frame":1,"jpeg":"***"}\n'
    assert kind(line, "service") == "bad_value"


def test_size_limits():
    big = Reading("unknown", None, None, 1, "r", 1, jpeg=b"x" * 262144)
    assert len(encode(big)) <= 524288
    assert decode(encode(big), "service") == big
    with pytest.raises(FeedError):
        encode(replace(big, jpeg=b"x" * 262145))
    assert kind(b" " * 524289, "host") == "too_long"


IMPOSSIBLE = {
    "confirmed without an animal": replace(SEEN, animal=None),
    "confirmed without a confidence": replace(SEEN, confidence=None),
    "nobody naming an animal": Reading("nobody", "m07", None, 5, "r1", 3),
    "nobody with a confidence": Reading("nobody", None, 0.5, 5, "r1", 3),
    "animals on a reading that is not several": replace(SEEN, animals=("m07",)),
    "a word seen does not have": replace(SEEN, seen="maybe"),
    "confidence above 1": replace(SEEN, confidence=1.01),
    "confidence below 0": replace(SEEN, confidence=-0.01),
    "an ID in capitals": replace(SEEN, animal="M07"),
    "an ID of nine characters": replace(SEEN, animal="abcdefghi"),
    "an ID with a newline": replace(SEEN, animal="m07\n"),
    "a repeated ID": Reading("several", None, None, 5, "r1", 3, ("m07", "m07")),
    "an empty run": replace(SEEN, run=""),
    "animal with a reason": replace(NAMED, reason="unsure"),
    "animal without a confidence": replace(NAMED, confidence=None),
    "animal beside another drinker": replace(NAMED, animals=("m07", "m08")),
    "animal and an unknown drinker": replace(NAMED, unknown_drinker=True),
    "nobody with a drinker": replace(NOBODY, animals=("m07",)),
    "nobody with an unknown drinker": replace(NOBODY, unknown_drinker=True),
    "nobody with a reason": replace(NOBODY, reason="cut_short"),
    "nobody without frames": replace(NOBODY, run=None, frames=None),
    "not_judged without a reason": replace(RESTARTED, reason=None),
    "a reason not in the list": replace(RESTARTED, reason="tired"),
    "several with one drinker": replace(SEVERAL, animals=("m07",)),
    "not_enrolled without an unknown drinker": replace(STRANGER, unknown_drinker=False),
    "not_enrolled naming an animal": replace(STRANGER, animals=("m07",)),
    "unsure with every drinker named": replace(RESTARTED, reason="unsure", animals=("m07",)),
    "restarted naming a drinker": replace(RESTARTED, animals=("m07",)),
    "frames out of order": replace(NAMED, frames=(9, 3)),
    "frames without a run": replace(NAMED, run=None),
    "a result not in the list": replace(NOBODY, result="none"),
}


def raw(msg) -> bytes:
    """The line a sender with no checks would write."""
    out = {"type": "drank" if isinstance(msg, Drank) else "reading"}
    out.update({f.name: getattr(msg, f.name) for f in fields(msg) if f.name != "jpeg"})
    return json.dumps(out).encode() + b"\n"


@pytest.mark.parametrize("name", IMPOSSIBLE)
def test_combinations_that_cannot_be_true_are_refused(name):
    msg = IMPOSSIBLE[name]
    with pytest.raises(FeedError) as caught:
        encode(msg)
    assert caught.value.kind == "bad_value"
    assert kind(raw(msg), "service") == "bad_value"


def test_the_raw_writer_above_writes_lines_that_decode():
    """The control for the test above: its lines are refused for the combination alone."""
    assert decode(raw(NAMED), "service") == NAMED
    assert decode(raw(SEEN), "service") == SEEN


def test_nan_is_refused_both_ways():
    with pytest.raises(FeedError):
        encode(replace(SEEN, confidence=math.nan))
    assert kind(raw(SEEN).replace(b"0.5", b"NaN"), "service") == "not_json"
    assert kind(raw(SEEN).replace(b"0.5", b"1e999"), "service") == "bad_value"
