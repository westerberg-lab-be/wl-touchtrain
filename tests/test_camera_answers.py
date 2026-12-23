"""The C++ judge of who drank (camera/src/answers.cpp) answers as the Python does (wl_xarcade/faceid/answers.py)."""

import json
import random
from pathlib import Path

import pytest

from camera_build import Check
from wl_xarcade.faceid.answers import ANSWER_NS, STALE_NS, Answers, Look
from wl_xarcade.faceid.feed import REASONS, RESULTS, Dose, DoseEnd, Unanswered
from wl_xarcade.faceid.vectors import to_json

VECTORS = json.loads((Path(__file__).resolve().parents[1] / "docs/identity-vectors/identity-v1.json").read_text())
S = 1_000_000_000


@pytest.fixture(scope="module")
def check():
    c = Check()
    yield c
    c.close()


def test_every_scenario_is_answered_the_same(check):
    for scenario in VECTORS["scenarios"]:
        asked = [{"op": "new", "started_at": scenario["started_at"], "judges": scenario["judges_drinking"]}]
        for event in scenario["events"]:
            [(name, body)] = [(k, v) for k, v in event.items() if k != "now"]
            asked.append({"op": "tick" if name == "tick" else name, "now": event["now"], **(body if isinstance(body, dict) else {})})
        got = [{"now": a["now"], "drank": d} for a, reply in zip(asked, check.many(asked), strict=True) if a["op"] != "new"
               for d in reply["due"]]
        assert got == scenario["answers"], scenario["name"]


def a_day(r: random.Random) -> tuple[list[dict], list[list[dict]]]:
    """A random run of events, and what the Python answers to each."""
    now = r.randrange(1, 10**6) * S
    judges = r.random() < 0.9
    ref = Answers(now, judges)
    asked, want = [{"op": "new", "started_at": now, "judges": judges}], [[]]
    n, frame, run, open_, connected, session = 0, 0, "r1", [], False, 1
    # What the camera sees here: each day leans to one thing, so that every reason comes up.
    mood = r.choice(["m07", "nobody", "stranger", "unsure", "mixed", "blocked"])

    def tell(op, due, **body):
        asked.append({"op": op, "now": now, **body})
        want.append([to_json(d) for d in due])

    for _ in range(80):
        now += int(r.choice([0.01, 0.1, 0.3, 0.5, 1.0, 1.9, 2.5, 12.0 if r.random() < 0.1 else 0.4]) * r.uniform(0.5, 1.2) * S)
        what = r.random()
        if not connected or what < 0.03:
            if connected and r.random() < 0.6:
                connected = False
                ref.disconnect()
                tell("disconnect", [])
                continue
            if r.random() < 0.15:
                session, open_ = session + 1, []
            connected = True
            animals = r.choice([["m07", "m08"], ["m07", "m08"], ["m07"], []])
            missed = r.sample(open_, r.randrange(len(open_) + 1))
            if r.random() < 0.2:
                n += 1
                missed.append((n, now - r.randrange(40) * S // 10, None))
                open_.append(missed[-1])
            missed = [m for m in missed if m[1] >= 0]
            tell("hello", ref.connect(now, f"s{session}", animals, [Unanswered(*m) for m in missed]), session=f"s{session}",
                 animals=animals, unanswered=[{"n": a, "at": b, "end_at": c} for a, b, c in missed])
        elif what < 0.15:
            again = open_ and r.random() < 0.2
            if again:
                d = r.choice(open_)
            else:
                n = 1 if r.random() < 0.05 else n + 1
                d = (n, now - r.choice([0, 0, 0, 5_000_000]), None)
                open_.append(d)
            tell("dose", ref.dose(Dose(d[0], d[1]), now), n=d[0], at=d[1])
        elif what < 0.27 and open_:
            k = r.randrange(len(open_))
            number, at, _ = open_[k]
            end = now if r.random() < 0.9 else max(0, at - S)
            open_[k] = (number, at, end if end >= at else None)
            tell("dose_end", ref.dose_end(DoseEnd(number, end, "yes"), now), n=number, at=end, given="yes")
        elif what < 0.93:
            if r.random() < 0.02:
                run, frame = f"{run}n", 0           # a run's name is never used again
            frame += r.randrange(1, 4)
            see = r.choice(["m07", "nobody", "nobody", "stranger", "unsure", "m08", "both", "blocked"]) if mood == "mixed" else \
                r.choice([mood, "nobody", "nobody"])
            who = {"m07": ("m07",), "m08": ("m08",), "both": ("m07", "m08")}.get(see, ())
            body = {"at": now - r.choice([0, 0, 40_000_000, 3 * S if r.random() < 0.1 else 0]), "run": run, "frame": frame,
                    "spout_seen": see != "blocked", "drinkers": list(who), "unknown_drinker": see == "stranger",
                    "unsure": see == "unsure", "confidence": r.choice([0.5, 0.75, 1.0]) if who else None}
            look = Look(**{**body, "drinkers": who})
            tell("look", ref.look(look, now), **body)
        else:
            tell("tick", ref.tick(now))
    return asked, want


def test_random_days_are_answered_the_same(check):
    seen = set()
    for seed in range(300):
        asked, want = a_day(random.Random(seed))
        for k, (a, w, got) in enumerate(zip(asked, want, check.many(asked), strict=True)):
            assert got.get("due", []) == w, f"seed {seed}, event {k}: {a}"
            seen |= {d["reason"] or d["result"] for d in w}
    assert seen == {*REASONS, *RESULTS} - {"not_judged"}, "the days did not reach every kind of answer"


@pytest.mark.parametrize("bad", [{"drinkers": ["M07"]}, {"drinkers": ["m07", "m07"]}, {"drinkers": ["m07"], "confidence": None},
                                 {"confidence": 1.5}, {"run": ""}, {"frame": -1}, {"at": -1}])
def test_a_look_that_could_not_become_an_answer_is_refused(check, bad):
    body = {"at": S, "run": "r1", "frame": 1, "spout_seen": True, "drinkers": [], "unknown_drinker": False, "unsure": False,
            "confidence": 0.5 if bad.get("drinkers") else None, **bad}
    assert check.many([{"op": "new", "started_at": 0, "judges": True}, {"op": "look", "now": S, **body}])[1] == {"kind": "bad_value"}


def test_the_last_possible_time_does_not_overflow(check):
    end = 2**63 - 1
    asked = [{"op": "new", "started_at": 0, "judges": True}, {"op": "hello", "now": 1, "session": "s", "animals": [], "unanswered": []},
             {"op": "dose", "now": 2, "n": 1, "at": end}, {"op": "tick", "now": 3}]
    assert [r.get("due", []) for r in check.many(asked)] == [[], [], [], []]


def test_the_times_the_hello_states(check):
    assert check.many([{"op": "times"}]) == [{"stale_ms": STALE_NS // 10**6, "answer_ms": ANSWER_NS // 10**6}]
