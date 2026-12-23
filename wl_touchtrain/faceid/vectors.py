"""Conformance vectors for the identity feed, as JSON for programs that do not import this package.

    python -m wl_touchtrain.faceid.vectors

writes docs/identity-vectors/identity-v1.json. The same code always writes the same bytes, and a test
holds the file to it. docs/identity-feed-note.md says how to read the file.
"""

from __future__ import annotations

import base64
import dataclasses
import json
from pathlib import Path

from .answers import Answers, Look
from .feed import (
    MAX_LINE, PROTO, Dose, DoseEnd, Drank, Error, HostHello, Msg, Reading, ServiceHello, Unanswered,
    encode,
)

PATH = Path(__file__).resolve().parents[2] / "docs" / "identity-vectors" / f"identity-v{PROTO}.json"
MS = 1_000_000
T0 = 812_345_000_000_000            # an ordinary CLOCK_MONOTONIC, about nine days after boot
RUN = "20270301T081502Z-3f9a"
HELLO = {"session": "s1", "animals": ["m07", "m08"], "unanswered": []}


def to_json(msg: Msg) -> dict:
    """Every field of a decoded message, those the line left out included."""
    out = dataclasses.asdict(msg)
    if out.get("jpeg") is not None:
        out["jpeg"] = base64.b64encode(out["jpeg"]).decode("ascii")
    out["type"] = json.loads(encode(msg))["type"]
    return json.loads(json.dumps(out))          # tuples to lists


def line_of(vector: dict) -> bytes:
    """The bytes of a vector's line, newline included."""
    line = bytes.fromhex(vector["line_hex"]) if "line_hex" in vector else vector["line"].encode()
    return line.ljust(vector.get("pad_to", 0) - 1) + b"\n"


# --- Lines --------------------------------------------------------------------

def _valid() -> list[dict]:
    answered = dict(run=RUN, frames=(9120, 9211))
    drank = [
        Drank(41, T0, "animal", "m07", ("m07",), False, 0.97, None, **answered),
        Drank(41, T0, "nobody", None, (), False, None, None, **answered),
        Drank(41, T0, "not_judged", None, ("m07", "m08"), False, None, "several", **answered),
        Drank(41, T0, "not_judged", None, ("m07",), True, None, "several", **answered),
        Drank(41, T0, "not_judged", None, (), True, None, "not_enrolled", **answered),
        Drank(41, T0, "not_judged", None, ("m07",), True, None, "unsure", **answered),
        Drank(41, T0, "not_judged", None, (), False, None, "cut_short", **answered),
        Drank(41, T0, "not_judged", None, (), False, None, "view_blocked", **answered),
        Drank(41, T0, "not_judged", None, (), False, None, "camera_stopped", None, None),
        Drank(41, T0, "not_judged", None, (), False, None, "judge_off", None, None),
        Drank(41, T0, "not_judged", None, (), False, None, "restarted", None, None),
    ]
    messages: list[tuple[str, Msg]] = [
        ("host", HostHello("2027-03-01_cage4", "cage4", ("m07", "m08"))),
        ("host", HostHello("2027-03-01_cage4", "cage4", ())),
        ("host", HostHello("2027-03-01_cage4", "cage4", ("m07",),
                           (Unanswered(41, T0, T0 + 310 * MS), Unanswered(42, T0 + 900 * MS, None)))),
        ("host", Dose(41, T0)),
        ("host", Dose((1 << 63) - 1, 0)),
        *(("host", DoseEnd(41, T0 + 310 * MS, given)) for given in ("yes", "no", "uncertain")),
        ("service", ServiceHello("identity", "none", False, ("m08",), 2000, 2000)),
        ("service", Reading("confirmed", "m07", 0.97, T0, RUN, 9120)),
        ("service", Reading("nobody", None, None, T0, RUN, 9121)),
        ("service", Reading("unknown", None, None, T0, RUN, 9122, jpeg=b"\xff\xd8\xff\xd9")),
        ("service", Reading("several", None, None, T0, RUN, 9123, ("m07", "m08"))),
        ("service", Reading("several", None, None, T0, RUN, 9124)),
        *(("service", d) for d in drank),
        ("service", Error("replaced")),
    ]
    out = [{"sender": sender, "line": encode(msg)[:-1].decode(), "msg": to_json(msg)}
           for sender, msg in messages]
    dose = to_json(Dose(41, T0))
    line = encode(Dose(41, T0))[:-1].decode()
    out.append({"sender": "host", "line": line[:-1] + ',"later":[1]}', "msg": dose})
    out.append({"sender": "host", "line": line, "pad_to": MAX_LINE, "msg": dose})
    return out


def _invalid() -> list[dict]:
    hello = '{"type":"hello","proto":1,"session":"s","group":"g","animals":[],}'
    seen = '"at":1,"run":"r","frame":1}'
    drank = '{"type":"drank","n":41,"dose_at":1,"run":"r","frames":[1,2],'
    lines = [
        ("host", "{nope", "not_json"),
        ("host", "", "not_json"),
        ("host", "[1]", "not_json"),
        ("host", '{"type":"dose_late","n":41}', "unknown_type"),
        ("host", '{"type":"error","reason":"x"}', "unknown_type"),
        ("host", '{"n":41}', "missing_field"),
        ("host", '{"type":"dose","n":41}', "missing_field"),
        ("host", '{"type":"dose","n":0,"at":1}', "bad_value"),
        ("host", '{"type":"dose","n":true,"at":1}', "bad_value"),
        ("host", '{"type":"dose","n":41,"at":1.0}', "bad_value"),
        ("host", '{"type":"dose","n":41,"at":-1}', "bad_value"),
        ("host", '{"type":"dose_end","n":41,"at":1,"given":"partly"}', "bad_value"),
        ("host", hello[:-1].replace('"proto":1,', "") + '"unanswered":[]}', "missing_field"),
        ("host", hello[:-2] + "}", "missing_field"),
        ("host", hello[:-1] + '"unanswered":[{"n":41,"at":1}]}', "missing_field"),
        ("host", hello[:-1] + '"unanswered":[{"n":41,"at":5,"end_at":4}]}', "bad_value"),
        ("host", '{"type":"hello","proto":2}', "proto"),
        ("host", hello[:-1].replace("[]", '["M07"]') + '"unanswered":[]}', "bad_value"),
        ("host", hello[:-1].replace("[]", '["m07","m07"]') + '"unanswered":[]}', "bad_value"),
        ("service", '{"type":"dose","n":41,"at":1}', "unknown_type"),
        ("service", '{"type":"reading","seen":"confirmed","animal":null,"confidence":null,' + seen,
         "bad_value"),
        ("service", '{"type":"reading","seen":"nobody","animal":"m07","confidence":0.9,' + seen,
         "bad_value"),
        ("service", '{"type":"reading","seen":"confirmed","animal":"m07","confidence":NaN,' + seen,
         "not_json"),
        ("service", '{"type":"reading","seen":"confirmed","animal":"m07","confidence":1.5,' + seen,
         "bad_value"),
        ("service", drank + '"result":"nobody","animal":null,"animals":["m07"],'
         '"unknown_drinker":false,"confidence":null,"reason":null}', "bad_value"),
        ("service", drank + '"result":"not_judged","animal":null,"animals":["m07"],'
         '"unknown_drinker":false,"confidence":null,"reason":"several"}', "bad_value"),
        ("service", drank + '"result":"not_judged","animal":null,"animals":[],'
         '"unknown_drinker":false,"confidence":null,"reason":null}', "bad_value"),
    ]
    out: list[dict] = [{"sender": s, "line": line, "kind": kind} for s, line, kind in lines]
    out.append({"sender": "host", "line_hex": "ff", "kind": "not_json"})
    out.append({"sender": "host", "line": '{"type":"dose","n":41,"at":1}', "pad_to": MAX_LINE + 1,
                "kind": "too_long"})
    return out


# --- Scenarios ----------------------------------------------------------------

def replay(scenario: dict) -> list[dict]:
    """The answers a scenario's events give, each with the `now` of the event that gave it."""
    answers = Answers(scenario["started_at"], scenario["judges_drinking"])
    got = []
    for event in scenario["events"]:
        now, due = event["now"], []
        if "hello" in event:
            hello = event["hello"]
            due = answers.connect(now, hello["session"], hello["animals"],
                                  [Unanswered(**u) for u in hello["unanswered"]])
        elif "disconnect" in event:
            answers.disconnect()
        elif "dose" in event:
            due = answers.dose(Dose(**event["dose"]), now)
        elif "dose_end" in event:
            due = answers.dose_end(DoseEnd(**event["dose_end"]), now)
        elif "look" in event:
            look = dict(event["look"], drinkers=tuple(event["look"]["drinkers"]))
            due = answers.look(Look(**look), now)
        else:
            due = answers.tick(now)
        got += [{"now": now, "drank": to_json(d)} for d in due]
    return got


def _scenario(name: str, why: str, script: list[tuple], *, until: float, saw=(), blind=None,
              judges: bool = True, started: float = 0.0) -> dict:
    """`script` holds (time, kind, body) in seconds. A look comes every 0.5 s from 0 to `until`,
    except inside `blind`, where a tick does; `saw` holds (time, changes to that look)."""
    def at(t: float) -> int:
        return T0 + round(t * 1000) * MS

    changes = dict(saw)
    events = [(t, 0, {kind: body}) for t, kind, body in script]
    for k in range(round(until * 2) + 1):
        t = k / 2
        if blind is not None and blind[0] < t < blind[1]:
            events.append((t, 1, {"tick": True}))
            continue
        look = {"at": at(t), "run": RUN, "frame": 100 + k, "spout_seen": True, "drinkers": [],
                "unknown_drinker": False, "unsure": False, "confidence": None,
                **changes.pop(t, {})}
        events.append((t, 1, {"look": look}))
    assert not changes, (name, changes)
    out = {"name": name, "why": why, "judges_drinking": judges, "started_at": at(started),
           "events": [{"now": T0, "hello": HELLO}]}
    out["events"] += [{"now": at(t), **event} for t, _, event in sorted(events, key=lambda e: e[:2])]
    out["answers"] = replay(out)
    return out


def _scenarios() -> list[dict]:
    def dose(t, n=1, own=None):
        return (t, "dose", {"n": n, "at": T0 + round((t if own is None else own) * 1000) * MS})

    def end(t, n=1, own=None):
        return (t, "dose_end", {"n": n, "at": T0 + round((t if own is None else own) * 1000) * MS,
                                "given": "yes"})

    def hello(t, *rewards):
        def ns(at):
            return T0 + round(at * 1000) * MS
        return (t, "hello", {**HELLO, "unanswered": [
            {"n": n, "at": ns(at), "end_at": ns(end_at)} for n, at, end_at in rewards]})

    m07 = {"drinkers": ["m07"], "confidence": 0.9}
    m08 = {"drinkers": ["m08"], "confidence": 0.8}
    one = [dose(1.0), end(1.5)]                 # judged from 1.0 to 4.5, answered at 5
    s = _scenario
    return [
        s("animal", "One animal is seen drinking, twice; the better confidence is given.", one,
          until=5, saw=[(2.0, m07), (3.0, {**m07, "confidence": 0.95})]),
        s("nobody", "The spout is in view throughout and nobody drinks.", one, until=5),
        s("view_blocked", "One look without the spout is enough not to say nobody.", one, until=5,
          saw=[(2.0, {"spout_seen": False})]),
        s("stall", "The camera stops inside the window and recovers: a gap over 2 s is not nobody.",
          one, until=5, blind=(1.5, 4.0)),
        s("cut_short", "The next dose ends the first one's window with nobody seen.",
          [*one, dose(2.5, 2), end(3.0, 2)], until=7),
        s("animal_then_cut_short", "Seen drinking before the next dose: named all the same.",
          [*one, dose(2.5, 2), end(3.0, 2)], until=7, saw=[(2.0, m07)]),
        s("next_dose_at_the_end", "A next dose exactly at the window's end cuts nothing.",
          [*one, dose(4.5, 2), end(5.0, 2)], until=9),
        s("next_dose_before_this_dose_end", "Each dose_end finds its own dose by n.",
          [dose(1.0), dose(2.25, 2), end(2.4), end(2.8, 2)], until=7, saw=[(1.5, m07), (3.0, m08)]),
        s("several", "Two animals in one window, in different looks.", one, until=5,
          saw=[(2.0, m07), (3.0, m08)]),
        s("several_with_an_unknown", "One known, one not: unknown_drinker is true.", one, until=5,
          saw=[(2.0, m07), (3.0, {"unknown_drinker": True})]),
        s("unsure", "A look that could not be told leaves nobody named.", one, until=5,
          saw=[(2.0, m07), (3.0, {"unsure": True})]),
        s("unknown_face", "Only an unrecognized face drinks.", one, until=5,
          saw=[(2.0, {"unknown_drinker": True})]),
        s("outside_the_session", "An animal the model knows but hello did not list is unknown.",
          one, until=5, saw=[(2.0, {"drinkers": ["zz9"], "confidence": 0.9})]),
        s("missing_dose_end", "Without a dose_end, 30 s after the dose stands in for it.",
          [dose(1.0)], until=35),
        s("no_looks", "No camera at all: answered at the deadline, 2 s after the window.", one,
          until=7, blind=(-1, 99)),
        s("judge_off", "With judging off the answer comes with the dose_end.", one, until=2,
          judges=False),
        s("restarted", "A dose from before the service started.", [dose(1.0, own=0.25)], until=2,
          started=0.5),
        s("resend", "A resent dose gets the same answer again; its late dose_end changes nothing.",
          [*one, dose(6.0, own=1.0), end(6.0, own=5.0)], until=7, saw=[(2.0, m07)]),
        s("reused_number", "The same n with another time is another reward.",
          [*one, dose(6.0), end(6.5)], until=10, saw=[(2.0, m07)]),
        s("new_session", "A new session forgets the reward still open; its own n starts again.",
          [*one, (2.0, "hello", {**HELLO, "session": "s2"}), dose(2.25), end(2.5)],
          until=6),
        s("reconnect_two_rewards",
          "Two rewards while disconnected. The hello gives both, so the second one's drink is not "
          "credited to the first as well.",
          [(0.75, "disconnect", True), hello(8.25, (1, 1.0, 1.5), (2, 2.5, 3.0))], until=9,
          saw=[(3.5, m08)]),
        s("reconnect_missed_dose_end",
          "The dose_end was lost with the connection. The hello gives it, so a drink long after the "
          "reward's time is not credited to it.",
          [dose(1.0), (1.25, "disconnect", True), hello(40.25, (1, 1.0, 1.5))], until=41,
          saw=[(20.0, m08)]),
        s("reconnect_answer_lost", "Asked again for an answer already given: the same one.",
          [*one, (6.25, "disconnect", True), hello(7.25, (1, 1.0, 1.5))], until=8,
          saw=[(2.0, m07)]),
    ]


def identity_vectors() -> dict:
    return {"proto": PROTO, "valid": _valid(), "invalid": _invalid(), "scenarios": _scenarios()}


def render(data: dict) -> str:
    """Sorted keys, and one line per vector or event, so a change reads well in a diff."""
    def flat(obj) -> str:
        return json.dumps(obj, sort_keys=True)

    def block(items: list, indent: str) -> str:
        return "[\n" + ",\n".join(indent + i for i in items) + "\n" + indent[:-1] + "]"

    scenarios = []
    for s in data["scenarios"]:
        rows = [f'{flat(k)}: ' + (block([flat(e) for e in s[k]], "    ")
                                  if k in ("answers", "events") else flat(s[k])) for k in sorted(s)]
        scenarios.append("{\n   " + ",\n   ".join(rows) + "\n  }")
    return (f'{{\n "invalid": {block([flat(v) for v in data["invalid"]], "  ")},\n'
            f' "proto": {data["proto"]},\n'
            f' "scenarios": {block(scenarios, "  ")},\n'
            f' "valid": {block([flat(v) for v in data["valid"]], "  ")}\n}}\n')


def main() -> int:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(render(identity_vectors()))
    print(PATH)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
