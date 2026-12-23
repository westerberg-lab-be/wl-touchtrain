"""One answer per reward (design §4.3): who drank it, or why nobody can say.

Times in these tests are seconds; `run` turns them into the nanoseconds the code uses. Unless a test
says otherwise the camera gives a look every 0.1 s, with the spout in view and nobody drinking."""

import random

import pytest

from wl_touchtrain.faceid.answers import (
    ANSWER_NS, DECIDE_NS, KEEP_LOOKS_NS, NO_END_NS, SETTLE_NS, STALE_NS, WINDOW_NS, Answers, Look,
)
from wl_touchtrain.faceid.feed import Dose, DoseEnd, Unanswered, decode, encode

S = 1_000_000_000


def ns(seconds: float) -> int:
    return round(seconds * S)


def drinks(*who, t, until=None, unknown=False, unsure=False, confidence=0.9):
    """Looks in [t, until] see `who` drinking."""
    return ("drinks", t, t if until is None else until,
            dict(drinkers=who, unknown_drinker=unknown, unsure=unsure,
                 confidence=confidence if who else None))


def run(events, *, until=12.0, blind=(), hidden=(), judges=True, started=0.0, tick=0.05, down=()):
    """Play `events` against a camera looking every 0.1 s, and return [(when, Drank)].

    An event is ("dose", t, n), ("end", t, n) or `drinks(...)`; a dose or end may name another time
    of its own as a fourth item, being then sent at t about that time. `blind` holds (from, to)
    spans with no looks at all, `hidden` ones where the spout is out of view. `down` holds spans
    with no connection: what falls inside one reaches the service in the next hello, as the note asks
    of wl-xcon."""
    answers = Answers(ns(started), judges)
    answers.connect(0, "s1")
    connected, sent_doses, ends = True, {}, {}
    got = []
    queue = sorted((e for e in events if e[0] != "drinks"), key=lambda e: e[1])
    seen = [e for e in events if e[0] == "drinks"]
    for step in range(round(until / tick) + 1):
        t = round(step * tick, 6)
        if connected != (not any(a <= t < b for a, b in down)):
            connected = not connected
            if connected:
                answered = {(d.n, d.dose_at) for _, d in got}
                got += [(t, d) for d in answers.connect(ns(t), "s1", None, tuple(
                    Unanswered(n, at, ends.get((n, at))) for n, at in sent_doses
                    if (n, at) not in answered))]
            else:
                answers.disconnect()
        while queue and queue[0][1] <= t:
            what, sent, n, *own = queue.pop(0)
            at = own[0] if own else sent
            now = ns(sent)
            if what == "dose":
                sent_doses.setdefault((n, ns(at)))
            elif (fits := [k for k in sent_doses if k[0] == n]) and ns(at) >= max(fits)[1]:
                ends.setdefault(max(fits), ns(at))
            if not connected:
                continue
            got += [(sent, d) for d in (answers.dose(Dose(n, ns(at)), now) if what == "dose" else
                                        answers.dose_end(DoseEnd(n, ns(at), "yes"), now))]
        if step % 2 == 0 and not any(a < t < b for a, b in blind):
            saw = {}
            for _, a, b, what in seen:
                if a <= t <= b:
                    saw = what
            look = Look(ns(t), "r1", step // 2, not any(a <= t <= b for a, b in hidden), **saw)
            got += [(t, d) for d in answers.look(look, ns(t))]
        got += [(t, d) for d in answers.tick(ns(t))]
    for _, drank in got:
        assert decode(encode(drank), "service") == drank       # every answer can be sent
    return got


def only(got):
    assert len(got) == 1, got
    return got[0][1]


ONE = [("dose", 1.0, 1), ("end", 1.5, 1)]       # judged from 1.0 to 4.5


def test_the_constants_are_the_designs():
    assert (WINDOW_NS, NO_END_NS, ANSWER_NS, STALE_NS) == (3 * S, 30 * S, 2 * S, 2 * S)
    assert KEEP_LOOKS_NS == 600 * S and SETTLE_NS == S // 2
    assert DECIDE_NS + 200_000_000 < ANSWER_NS          # decided early enough to be sent in time


def test_the_animal_seen_drinking_is_named():
    got = run([*ONE, drinks("m07", t=2.0, until=2.4, confidence=0.8),
               drinks("m07", t=3.0, confidence=0.95)])
    d = only(got)
    assert (d.n, d.dose_at, d.result, d.animal, d.animals) == (1, ns(1), "animal", "m07", ("m07",))
    assert (d.confidence, d.reason, d.run, d.frames) == (0.95, None, "r1", (10, 45))
    assert got[0][0] == 5.0                     # settled, and well before the deadline


@pytest.mark.parametrize("t", [0.9, 4.6])
def test_drinking_outside_the_window_is_not_this_rewards(t):
    assert only(run([*ONE, drinks("m07", t=t)])).result == "nobody"


@pytest.mark.parametrize("t", [1.0, 4.5])
def test_drinking_on_the_windows_edges_is(t):
    assert only(run([*ONE, drinks("m07", t=t)])).animal == "m07"


def test_nobody_needs_the_whole_window_in_view():
    d = only(run(ONE))
    assert (d.result, d.reason, d.frames) == ("nobody", None, (10, 45))
    assert only(run(ONE, hidden=[(2.0, 2.0)])).reason == "view_blocked"
    assert only(run(ONE, hidden=[(0.0, 0.9)])).result == "nobody"


def test_a_stall_inside_the_window_is_not_nobody():
    assert only(run(ONE, blind=[(1.5, 3.6)])).reason == "camera_stopped"
    assert only(run(ONE, blind=[(1.5, 3.4)])).result == "nobody"


@pytest.mark.parametrize("blind", [(0.0, 3.2), (2.4, 5.0)])
def test_a_stall_over_either_edge_is_not_nobody(blind):
    assert only(run(ONE, blind=[blind])).reason == "camera_stopped"


def test_an_animal_seen_before_a_stall_still_drank():
    assert only(run([*ONE, drinks("m07", t=1.2)], blind=[(1.5, 6.0)])).animal == "m07"


def test_a_next_dose_cuts_the_window():
    two = [*ONE, ("dose", 2.5, 2), ("end", 3.0, 2)]
    first, second = (d for _, d in run(two))
    assert (first.n, first.result, first.reason) == (1, "not_judged", "cut_short")
    assert (second.n, second.result) == (2, "nobody")
    first, second = (d for _, d in run([*two, drinks("m07", t=2.0)]))
    assert (first.animal, second.result) == ("m07", "nobody")


def test_a_next_dose_exactly_at_the_end_does_not_cut_it():
    first, second = (d for _, d in run([*ONE, ("dose", 4.5, 2), ("end", 5.0, 2)]))
    assert (first.n, first.result, second.n) == (1, "nobody", 2)


def test_a_next_dose_too_soon_for_any_look_is_cut_short_not_a_stopped_camera():
    first, second = (d for _, d in run([("dose", 1.02, 1), ("dose", 1.06, 2), ("end", 1.5, 1),
                                        ("end", 1.6, 2)]))
    assert (first.n, first.reason, first.frames) == (1, "cut_short", None)
    assert (second.n, second.result) == (2, "nobody")


def test_the_next_dose_may_come_before_this_dose_end():
    got = [d for _, d in run([("dose", 1.0, 1), ("dose", 2.0, 2), ("end", 2.2, 1), ("end", 2.8, 2),
                              drinks("m07", t=1.5), drinks("m08", t=3.0)])]
    assert [(d.n, d.animal) for d in got] == [(1, "m07"), (2, "m08")]


def test_two_drinkers():
    d = only(run([*ONE, drinks("m08", t=2.0), drinks("m07", t=3.0)]))
    assert (d.reason, d.animals, d.unknown_drinker) == ("several", ("m07", "m08"), False)
    d = only(run([*ONE, drinks("m07", "m08", t=2.0)]))
    assert (d.reason, d.animals, d.unknown_drinker) == ("several", ("m07", "m08"), False)
    d = only(run([*ONE, drinks("m07", t=2.0), drinks(t=3.0, unknown=True)]))
    assert (d.reason, d.animals, d.unknown_drinker) == ("several", ("m07",), True)


def test_several_with_an_unsure_look_does_not_claim_every_drinker_is_named():
    d = only(run([*ONE, drinks("m07", "m08", t=2.0), drinks(t=3.0, unsure=True)]))
    assert (d.reason, d.animals, d.unknown_drinker) == ("several", ("m07", "m08"), True)


def test_an_unsure_look_names_nobody():
    d = only(run([*ONE, drinks("m07", t=2.0), drinks(t=3.0, unsure=True)]))
    assert (d.result, d.reason, d.animal) == ("not_judged", "unsure", None)
    assert d.unknown_drinker                    # so nobody reads m07 as every drinker


def test_only_an_unknown_face_drank():
    d = only(run([*ONE, drinks(t=2.0, unknown=True)]))
    assert (d.reason, d.animals, d.unknown_drinker) == ("not_enrolled", (), True)


def test_a_missing_dose_end():
    (when, d), = run([("dose", 1.0, 1), drinks("m07", t=33.9)], until=40)
    assert d.animal == "m07" and when == 34.5
    (when, d), = run([("dose", 1.0, 1)], until=40, blind=[(1.0, 99)])
    assert d.reason == "camera_stopped" and when == 35.7


def test_a_dose_end_after_the_stand_in_does_not_stretch_the_window():
    (when, d), = run([("dose", 1.0, 1), ("end", 33.0, 1)], until=40)
    assert d.result == "nobody" and when == 34.5


def test_the_deadline_holds_with_no_looks_at_all():
    (when, d), = run(ONE, blind=[(-1, 99)])
    assert d.reason == "camera_stopped" and d.frames is None
    assert when == 6.2


def test_judging_off_answers_at_dose_end():
    (when, d), = run([*ONE, drinks("m07", t=1.2)], judges=False)
    assert (when, d.reason, d.animals) == (1.5, "judge_off", ())
    (when, d), = run([("dose", 1.0, 1)], judges=False, until=40)
    assert (when, d.reason) == (31.0, "judge_off")


def test_a_dose_from_before_this_service_started():
    (when, d), = run([("dose", 3.0, 1, 1.0)], started=2.0)
    assert (when, d.reason, d.dose_at) == (3.0, "restarted", ns(1))
    assert only(run([("dose", 3.0, 1, 2.0), ("end", 3.0, 1)], started=2.0)).result == "nobody"


def test_a_resend_gets_the_same_answer():
    got = run([*ONE, drinks("m07", t=2.0), ("end", 6.0, 1), ("dose", 7.0, 1, 1.0),
               ("end", 7.0, 1, 1.5)])
    assert [when for when, _ in got] == [5.0, 7.0]
    assert got[0][1] == got[1][1]


def test_a_resend_while_open_answers_nothing_yet():
    assert [when for when, _ in run([*ONE, ("dose", 2.0, 1, 1.0)])] == [5.0]


def test_a_reused_number_is_a_new_reward():
    got = run([*ONE, drinks("m07", t=2.0), ("dose", 6.0, 1), ("end", 6.5, 1), drinks("m08", t=7.0),
               ("dose", 11.0, 1, 1.0)])
    assert [(d.n, d.dose_at, d.animal) for _, d in got] == [
        (1, ns(1), "m07"), (1, ns(6), "m08"), (1, ns(1), "m07")]


def test_a_dose_end_that_fits_no_dose_changes_nothing():
    (when, _), = run([*ONE, ("end", 1.2, 9), ("end", 1.3, 1, 0.5)])
    assert when == 5.0


def test_a_new_session_forgets_and_the_same_session_does_not():
    answers = Answers(0, True)
    answers.connect(0, "s1")
    answers.dose(Dose(1, ns(1)), ns(1))
    first, = answers.tick(ns(60))
    assert answers.connect(ns(60), "s1") == []
    assert answers.dose(Dose(1, ns(1)), ns(61)) == [first]
    answers.dose(Dose(2, ns(62)), ns(62))
    answers.connect(ns(63), "s2")
    assert answers.tick(ns(200)) == []
    assert answers.dose(Dose(1, ns(201)), ns(201)) == []


@pytest.mark.parametrize("bad", [
    dict(drinkers=("m07",)),                            # no confidence
    dict(drinkers=("m07",), confidence=95),
    dict(drinkers=("M07",), confidence=0.9),
    dict(drinkers=["m07"], confidence=0.9),
    dict(at=1.5), dict(run=""), dict(frame=-1), dict(spout_seen=1), dict(unsure=None),
])
def test_a_look_that_could_not_become_an_answer_is_refused(bad):
    with pytest.raises(ValueError):
        Look(**{"at": 1, "run": "r1", "frame": 1, "spout_seen": True, **bad})


def test_a_changed_run_reports_the_last_runs_frames():
    answers = Answers(0, True)
    answers.connect(0, "s1")
    answers.dose(Dose(1, 0), 0)
    answers.dose_end(DoseEnd(1, 0, "yes"), 0)
    got = []
    for k in range(36):
        run_name, frame = ("a", 900 + k) if k < 20 else ("b", k - 20)
        got += answers.look(Look(ns(k / 10), run_name, frame, True), ns(k / 10))
    assert (only([(0, d) for d in got]).run, got[0].frames) == ("b", (0, 10))


def test_every_dose_gets_exactly_one_answer_by_its_deadline():
    for seed in range(500):
        rng = random.Random(seed)
        events, doses, t = [], [], 1.0
        for n in range(1, rng.randint(2, 6)):
            dose = round(t, 2)
            doses.append((n, dose))
            events.append(("dose", dose, n))
            if rng.random() < 0.8:
                events.append(("end", round(dose + rng.uniform(-0.3, 4), 2), n))
            if rng.random() < 0.3:
                events.append(("dose", round(dose + rng.uniform(0, 8), 2), n, dose))
            t += rng.choice([0.05, 0.4, 2.0, 5.0])
        blind = [(a, a + rng.uniform(0, 6)) for a in (rng.uniform(0, 20) for _ in range(3))]
        got = run(events, until=t + 40, blind=blind)
        ends = {}
        for what, sent, n, *own in events:
            if what == "end" and sent >= dict(doses)[n]:
                ends.setdefault(n, sent)
        for k, (n, dose) in enumerate(doses):
            answers = {d for _, d in got if (d.n, d.dose_at) == (n, ns(dose))}
            assert len(answers) == 1, (seed, n)
            end = min(ends.get(n, dose + 30), dose + 30) + 3
            if k + 1 < len(doses):
                end = min(end, doses[k + 1][1])
            first = min(when for when, d in got if (d.n, d.dose_at) == (n, ns(dose)))
            assert first <= end + 2, (seed, n)


@pytest.mark.parametrize("who,want", [
    (("m07",), ("animal", None, ("m07",), False)),
    (("zz9",), ("not_judged", "not_enrolled", (), True)),
    (("m07", "zz9"), ("not_judged", "several", ("m07",), True)),
])
def test_an_animal_outside_the_session_is_an_unknown_drinker(who, want):
    """Judged by the session's list as it is then, so looks from before its hello count too."""
    answers = Answers(0, True)
    answers.look(Look(ns(1), "r1", 1, True, who, confidence=0.9), ns(1))
    answers.connect(ns(1), "s1", ("m07", "m08"))
    answers.dose(Dose(1, ns(0.5)), ns(1.1))
    answers.dose_end(DoseEnd(1, ns(0.6), "yes"), ns(1.1))
    d, = answers.tick(ns(9))
    assert (d.result, d.reason, d.animals, d.unknown_drinker) == want


def by_reward(got):
    return {(d.n, d.dose_at): d for _, d in got}


@pytest.mark.parametrize("down", [(0.5, 9.0), (2.0, 9.0), (2.0, 5.0), (1.2, 1.4)])
def test_a_drink_is_credited_once_whatever_the_connection_missed(down):
    """Reward 2's drink. With reward 2 unknown to the service it falls in reward 1's time too."""
    events = [("dose", 1.0, 1), ("end", 1.5, 1), ("dose", 2.5, 2), ("end", 3.0, 2),
              drinks("m08", t=3.5)]
    got = by_reward(run(events, down=[down]))
    assert got == by_reward(run(events))
    assert [(d.reason, d.animal) for d in got.values()] == [("cut_short", None), (None, "m08")]


@pytest.mark.parametrize("down", [(0.5, 40.0), (1.2, 40.0), (1.2, 300.0)])
def test_a_late_drink_is_not_credited_after_a_long_outage(down):
    """The dose_end missed in the outage still ends the reward's time."""
    got = run([*ONE, drinks("m08", t=20.0)], down=[down], until=301)
    assert only(got).result == "nobody" and got[0][0] == down[1]


def test_nothing_is_answered_while_disconnected():
    (when, d), = run([*ONE, drinks("m07", t=2.0)], down=[(3.0, 9.0)])
    assert (when, d.animal) == (9.0, "m07")


def test_a_next_dose_still_on_its_way_cuts_the_window():
    """Sent at 4.4 and heard at 4.8, after a look past the first reward's end."""
    first, second = (d for _, d in run([*ONE, ("dose", 4.8, 2, 4.4), ("end", 5.0, 2),
                                        drinks("m08", t=4.5)]))
    assert (first.reason, second.animal) == ("cut_short", "m08")


def test_a_reward_older_than_the_looks_kept_is_not_blamed_on_the_camera():
    d = only(run([*ONE, drinks("m07", t=2.0)], down=[(0.5, 1300.0)], until=1301))
    assert (d.reason, d.frames) == ("restarted", None)


def test_a_reward_heard_of_late_ends_at_one_already_known():
    first, second, = (d for _, d in run([("dose", 1.0, 2), ("dose", 1.4, 1, 0.5), ("end", 1.5, 2),
                                         ("end", 1.6, 1), drinks("m08", t=2.0)]))
    assert (first.n, first.reason, second.n, second.animal) == (1, "cut_short", 2, "m08")


def test_an_outage_changes_no_answer():
    for seed in range(300):
        rng = random.Random(seed)
        events, t, names = [], 1.0, ("m07", "m08")
        for n in range(1, rng.randint(2, 6)):
            events.append(("dose", round(t, 2), n))
            if rng.random() < 0.8:
                events.append(("end", round(t + rng.uniform(0, 4), 2), n))
            t += rng.choice([0.4, 2.0, 5.0, 9.0])
        for _ in range(rng.randint(0, 4)):
            events.append(drinks(rng.choice(names), t=round(rng.uniform(0, t + 5), 1)))
        blind = [(a, a + rng.uniform(0, 5)) for a in (rng.uniform(0, t),)]
        down = [(a, a + rng.uniform(0.1, 30)) for a in (rng.uniform(0, t + 5),)]
        kw = dict(until=t + 80, blind=blind)
        assert by_reward(run(events, **kw)) == by_reward(run(events, down=down, **kw)), seed
