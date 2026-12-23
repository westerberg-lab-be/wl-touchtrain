"""The identity feed's messages, to and from lines of JSON.

The format is docs/superpowers/specs/2026-12-23-identity-feed-design.md §3 and §4. `encode` and
`decode` hold a message to the same rules (`_check`), so neither side can send or accept one that
could not be true: `nobody` naming an animal, or `several` with one drinker.

Both directions have a `hello`, so `decode` is told who sent the line. An unknown field is ignored.
An unknown type is an error, and so needs a new PROTO.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import MISSING, asdict, dataclass, field, fields

PROTO = 1
MAX_LINE = 512 * 1024           # bytes, the newline included
MAX_JPEG = 256 * 1024           # bytes, before base64
MAX_TEXT = 200                  # characters in a name, a session or a reason
INT_MAX = (1 << 63) - 1

SEEN = ("confirmed", "nobody", "unknown", "several")
GIVEN = ("yes", "no", "uncertain")
RESULTS = ("animal", "nobody", "not_judged")
REASONS = ("judge_off", "camera_stopped", "view_blocked", "unsure", "several", "not_enrolled",
           "cut_short", "restarted")
KINDS = ("too_long", "not_json", "unknown_type", "missing_field", "bad_value", "proto")
CLOSE_REASONS = (*KINDS, "no_hello", "replaced")     # what an `error` may say

_ID = re.compile(r"[a-z0-9]{1,8}")


class FeedError(ValueError):
    """A line or message that breaks the format. `kind` is one of KINDS."""

    def __init__(self, kind: str, why: str) -> None:
        super().__init__(f"{kind}: {why}")
        self.kind = kind


@dataclass(frozen=True, slots=True)
class Unanswered:
    """A reward wl-xcon has had no answer for, as it says so in its hello."""

    n: int
    at: int                         # its dose's
    end_at: int | None              # its dose_end's, if it has ended


@dataclass(frozen=True, slots=True)
class HostHello:
    session: str
    group: str
    animals: tuple[str, ...]        # the session's animals, new ones included
    unanswered: tuple[Unanswered, ...] = field(default=(), metadata={"required": True})
    proto: int = PROTO


@dataclass(frozen=True, slots=True)
class Dose:
    n: int                          # wl-xcon's reward number; (n, at) is the key
    at: int


@dataclass(frozen=True, slots=True)
class DoseEnd:
    n: int
    at: int                         # when wl-xcon learned the outcome
    given: str


@dataclass(frozen=True, slots=True)
class ServiceHello:
    service: str
    model: str
    judges_drinking: bool
    unknown_animals: tuple[str, ...]
    stale_ms: int
    answer_ms: int
    proto: int = PROTO


@dataclass(frozen=True, slots=True)
class Reading:
    seen: str
    animal: str | None
    confidence: float | None
    at: int                         # when the frame reached the PC
    run: str                        # names one unbroken frame count
    frame: int
    animals: tuple[str, ...] = ()   # recognized animals in view, for `several`
    jpeg: bytes | None = None


@dataclass(frozen=True, slots=True)
class Drank:
    n: int
    dose_at: int
    result: str
    animal: str | None
    animals: tuple[str, ...]        # recognized animals seen drinking
    unknown_drinker: bool           # another drinker was not recognized
    confidence: float | None
    reason: str | None
    run: str | None
    frames: tuple[int, int] | None  # first and last frame judged


@dataclass(frozen=True, slots=True)
class Error:
    reason: str


Msg = HostHello | Dose | DoseEnd | ServiceHello | Reading | Drank | Error

_BY_SENDER = {
    "host": {"hello": HostHello, "dose": Dose, "dose_end": DoseEnd},
    "service": {"hello": ServiceHello, "reading": Reading, "drank": Drank, "error": Error},
}
_NAME = {cls: name for types in _BY_SENDER.values() for name, cls in types.items()}


def _need(ok: bool, why: str) -> None:
    if not ok:
        raise FeedError("bad_value", why)


def check_int(value, name: str, least: int = 0) -> None:
    _need(type(value) is int and least <= value <= INT_MAX,
          f"{name} is a whole number from {least}, not {value!r:.60}")


def check_text(value, name: str) -> None:
    _need(isinstance(value, str) and 1 <= len(value) <= MAX_TEXT,
          f"{name} is a string of 1 to {MAX_TEXT} characters")


def _word(value, name: str, words: tuple[str, ...]) -> None:
    _need(isinstance(value, str) and value in words, f"{name} is one of {words}")


def check_bool(value, name: str) -> None:
    _need(isinstance(value, bool), f"{name} is true or false")


def _id(value) -> None:
    _need(isinstance(value, str) and _ID.fullmatch(value) is not None,
          "an animal ID is 1 to 8 lowercase letters or digits")


def check_ids(value, name: str) -> None:
    _need(isinstance(value, tuple), f"{name} is a list of animal IDs")
    for animal in value:
        _id(animal)
    _need(len(set(value)) == len(value), f"{name} repeats an animal")


def check_confidence(value) -> None:
    _need(type(value) in (int, float) and 0.0 <= value <= 1.0, "a confidence is 0 to 1")


def _check_reading(m: Reading) -> None:
    _word(m.seen, "seen", SEEN)
    check_int(m.at, "at")
    check_text(m.run, "run")
    check_int(m.frame, "frame")
    check_ids(m.animals, "animals")
    if m.seen == "confirmed":
        _id(m.animal)
        check_confidence(m.confidence)
    else:
        _need(m.animal is None and m.confidence is None,
              f"{m.seen} names no animal and has no confidence")
    _need(m.seen == "several" or not m.animals, "only several lists animals")
    _need(m.jpeg is None or (isinstance(m.jpeg, bytes) and 0 < len(m.jpeg) <= MAX_JPEG),
          f"a picture is 1 to {MAX_JPEG} bytes")


def _check_drank(m: Drank) -> None:
    check_int(m.n, "n", 1)
    check_int(m.dose_at, "dose_at")
    _word(m.result, "result", RESULTS)
    check_ids(m.animals, "animals")
    check_bool(m.unknown_drinker, "unknown_drinker")
    _need((m.run is None) == (m.frames is None), "run and frames come together")
    if m.frames is not None:
        check_text(m.run, "run")
        _need(isinstance(m.frames, tuple) and len(m.frames) == 2, "frames is first and last")
        for frame in m.frames:
            check_int(frame, "frames")
        _need(m.frames[0] <= m.frames[1], "frames are in order")
    drinkers = len(m.animals) + m.unknown_drinker
    if m.result == "animal":
        _id(m.animal)
        check_confidence(m.confidence)
        _need(m.animals == (m.animal,) and not m.unknown_drinker,
              "animal has that one drinker")
    else:
        _need(m.animal is None and m.confidence is None,
              f"{m.result} names no one animal and has no confidence")
    if m.result == "not_judged":
        _word(m.reason, "reason", REASONS)
        if m.reason == "several":
            _need(drinkers >= 2, "several has at least two drinkers")
        elif m.reason == "not_enrolled":
            _need(m.unknown_drinker and not m.animals, "not_enrolled has only unknown drinkers")
        elif m.reason == "unsure":
            _need(m.unknown_drinker, "unsure may always have an unknown drinker")
        else:
            _need(drinkers == 0, f"{m.reason} has no drinkers")
    else:
        _need(m.reason is None, "a reason is given only for not_judged")
        _need(m.frames is not None, f"{m.result} has the frames it was judged on")
        _need(m.result == "animal" or drinkers == 0, "nobody has no drinkers")


def _check(m: Msg) -> None:
    """Refuse a message that breaks the format, whichever way it is going."""
    if isinstance(m, (HostHello, ServiceHello)):
        if type(m.proto) is not int or m.proto != PROTO:
            raise FeedError("proto", f"this speaks proto {PROTO}, not {m.proto!r:.60}")
    if isinstance(m, HostHello):
        check_text(m.session, "session")
        check_text(m.group, "group")
        check_ids(m.animals, "animals")
        _need(isinstance(m.unanswered, tuple), "unanswered is a list")
        for u in m.unanswered:
            _need(isinstance(u, Unanswered), "unanswered lists rewards")
            check_int(u.n, "n", 1)
            check_int(u.at, "at")
            if u.end_at is not None:
                check_int(u.end_at, "end_at", u.at)
        _need(len({(u.n, u.at) for u in m.unanswered}) == len(m.unanswered),
              "unanswered repeats a reward")
    elif isinstance(m, Dose):
        check_int(m.n, "n", 1)
        check_int(m.at, "at")
    elif isinstance(m, DoseEnd):
        check_int(m.n, "n", 1)
        check_int(m.at, "at")
        _word(m.given, "given", GIVEN)
    elif isinstance(m, ServiceHello):
        check_text(m.service, "service")
        check_text(m.model, "model")
        check_bool(m.judges_drinking, "judges_drinking")
        check_ids(m.unknown_animals, "unknown_animals")
        check_int(m.stale_ms, "stale_ms", 1)
        check_int(m.answer_ms, "answer_ms", 1)
    elif isinstance(m, Reading):
        _check_reading(m)
    elif isinstance(m, Drank):
        _check_drank(m)
    else:
        check_text(m.reason, "reason")


def encode(msg: Msg) -> bytes:
    """One line, newline included. An empty `animals` or absent `jpeg` is left out of a reading."""
    _check(msg)
    out: dict = {"type": _NAME[type(msg)]}
    for f in fields(msg):
        value = getattr(msg, f.name)
        if isinstance(msg, Reading) and f.name in ("animals", "jpeg") and not value:
            continue
        if f.name == "jpeg":
            value = base64.b64encode(value).decode("ascii")
        if f.name == "unanswered":
            value = [asdict(u) for u in value]
        out[f.name] = value
    line = json.dumps(out, separators=(",", ":"), allow_nan=False).encode("ascii") + b"\n"
    if len(line) > MAX_LINE:
        raise FeedError("too_long", f"a line is at most {MAX_LINE} bytes")
    return line


def _no_constant(name: str):
    raise ValueError(f"{name} is not JSON")


def decode(line: bytes, sender: str) -> Msg:
    """The message in one line from `sender`, "host" or "service". Raises FeedError."""
    if len(line) > MAX_LINE:
        raise FeedError("too_long", f"a line is at most {MAX_LINE} bytes")
    try:
        obj = json.loads(line.decode("utf-8"), parse_constant=_no_constant)
    except (ValueError, RecursionError) as bad:
        raise FeedError("not_json", str(bad)[:200]) from None
    if not isinstance(obj, dict):
        raise FeedError("not_json", "a line is one JSON object")
    if "type" not in obj:
        raise FeedError("missing_field", "type")
    name = obj["type"]
    cls = _BY_SENDER[sender].get(name) if isinstance(name, str) else None
    if cls is None:
        raise FeedError("unknown_type", f"{name!r:.60} from the {sender}")
    if name == "hello":             # before the other fields: they may differ in another proto
        if "proto" not in obj:
            raise FeedError("missing_field", "proto")
        if type(obj["proto"]) is not int or obj["proto"] != PROTO:
            raise FeedError("proto", f"this speaks proto {PROTO}, not {obj['proto']!r:.60}")
    msg = _build(cls, obj)
    _check(msg)
    return msg


def _build(cls, obj: dict):
    """A message of this class from its JSON object, its values not yet checked."""
    values = {}
    for f in fields(cls):
        if f.name not in obj:
            if f.default is MISSING or f.metadata.get("required"):
                raise FeedError("missing_field", f"{cls.__name__} has no {f.name}")
            continue
        value = obj[f.name]
        if isinstance(value, list):
            value = tuple(value)
        if f.name == "unanswered":
            _need(isinstance(value, tuple) and all(isinstance(u, dict) for u in value),
                  "unanswered is a list of objects")
            value = tuple(_build(Unanswered, u) for u in value)
        if f.name == "jpeg" and value is not None:
            try:
                value = base64.b64decode(value, validate=True)
            except (TypeError, ValueError, binascii.Error):
                raise FeedError("bad_value", "jpeg is base64") from None
        values[f.name] = value
    return cls(**values)
