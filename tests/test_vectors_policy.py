"""policy-v4.json is the scenario file the C core (plan Task 5) is held to.
These tests keep it true to the oracle, reproducible, readable without this
package, and covering the plan's Review Focus."""

from __future__ import annotations

import json
from collections import Counter
from functools import cache
from pathlib import Path
from typing import NamedTuple

import pytest

from wl_xarcade.bridge.policy import BridgeState, Inputs, tick
from wl_xarcade.bridge.protocol import Ack, DecodeError, Dose, NackReason, Reward, RewardEnd, State, decode_frame
from wl_xarcade.bridge.vectors import (
    msg_from_json, msg_to_json, policy_vectors, render_policy,
)

ROOT = Path(__file__).resolve().parent.parent
VECTORS = ROOT / "docs" / "bridge-vectors" / "policy-v4.json"
OUTPUT_FIELDS = {"tx", "code_word", "strobe", "dose_mcu", "dose_oe", "adc_run", "light",
                 "scale_index"}


@cache
def load():
    return json.loads(VECTORS.read_text())


@cache
def generated() -> dict:
    return policy_vectors()


def rx_from_json(obj):
    if obj is None:
        return None
    if "error" in obj:
        e = obj["error"]
        return DecodeError(e["kind"], seq=e["seq"], type=e["type"])
    return obj["seq"], msg_from_json(obj["msg"])


def outputs_json(o) -> dict:
    return {"tx": [msg_to_json(m) for m in o.tx], "code_word": o.code_word,
            "strobe": o.strobe, "dose_mcu": o.dose_mcu, "dose_oe": o.dose_oe,
            "adc_run": o.adc_run, "light": o.light.name, "scale_index": o.scale_index}


def expand_outputs(sc) -> list[dict]:
    """The run-length records back to one full record per tick."""
    recs = {r["i"]: {k: v for k, v in r.items() if k != "i"} for r in sc["outputs"]}
    out, cur = [], None
    for i in range(sc["ticks"]):
        cur = recs.get(i, cur)
        out.append(cur)
    return out


class Tick(NamedTuple):
    i: int
    now: int
    rx: object
    reset: bool
    before: BridgeState | None      # None on a reset tick
    after: BridgeState
    out: object
    level: bool                     # the witness line, True when dark


def walk(sc):
    """Play a scenario from its JSON alone, the way the C test will."""
    tick_us = sc["tick_us"]
    inputs = {r["i"]: r for r in sc["inputs"]}
    s, base, level = BridgeState.reset(), 0, False
    for i in range(sc["ticks"]):
        r = inputs.get(i, {})
        before = s
        if r.get("reset"):
            s, base, before = BridgeState.reset(), i, None
        level = r.get("witness_high", level)
        now, rx = (i - base) * tick_us, rx_from_json(r.get("rx"))
        inp = Inputs(now, rx, level, r.get("barcode_edge", False), r.get("adc_drdy", False),
                     r.get("port_closed", False), r.get("code_refused", False))
        s, o = tick(s, inp)
        yield Tick(i, now, rx, bool(r.get("reset")), before, s, o, level)


def test_file_is_what_the_generator_writes():
    assert VECTORS.read_text() == render_policy(generated())


def test_rendering_is_plain_json():
    data = generated()
    assert json.loads(render_policy(data)) == data


def test_every_scenario_replays_tick_for_tick_from_the_file_alone():
    for name in all_names():
        assert audit(name).mismatch == [], name


def test_output_records_are_full_and_start_at_tick_zero():
    for sc in load()["scenarios"]:
        assert sc["outputs"][0]["i"] == 0
        for r in sc["outputs"]:
            assert set(r) == OUTPUT_FIELDS | {"i"}


def test_frames_decode_to_the_rx_they_carry():
    for sc in load()["scenarios"]:
        for r in sc["inputs"]:
            if "frame_hex" in r:
                got, want = decode_frame(bytes.fromhex(r["frame_hex"])), rx_from_json(r["rx"])
                if isinstance(got, DecodeError):    # `detail` is prose, not in the file
                    got = DecodeError(got.kind, seq=got.seq, type=got.type)
                assert got == want
            else:
                assert "rx" not in r


# The scenarios of rewards and the light, by name, and each one's results:
# (number, asked, sent, confirmed, end), read off the scenario's own "why" by hand,
# not copied from the model. A Hello repeats the last one, so repeats are dropped.
REWARDS = {
    "reward-of-1": [(1, 1, 1, 1, "DONE")],
    "reward-of-3": [(1, 3, 3, 3, "DONE")],
    "reward-of-40": [(1, 40, 40, 40, "DONE")],
    "only-pulses-sent-in-the-last-minute-count": [
        (1, 137, 137, 137, "DONE"), (2, 137, 137, 137, "DONE"), (3, 1, 1, 1, "DONE"), (4, 1, 1, 1, "DONE")],
    "nack-precedence": [(5, 1, 1, 1, "DONE")],
    "ready-once-lit-for-more-than-200-ms": [(1, 1, 1, 1, "DONE"), (2, 1, 1, 1, "DONE")],
    "stop-leaves-the-session-open": [(1, 100, 7, 7, "STOPPED")],
    "stop-with-all-sent-is-done": [(1, 2, 2, 2, "DONE")],
    "close-ends-a-reward": [(1, 5, 1, 1, "CLOSED")],
    "port-closes-during-a-reward": [(1, 30, 6, 6, "PORT_CLOSED")],
    "heartbeat-lost-during-a-reward": [(1, 100, 17, 17, "NO_HEARTBEAT")],
    "a-missing-dose-ends-the-reward": [(1, 10, 4, 2, "WENT_DARK"), (2, 1, 1, 1, "DONE")],
    "a-stuck-light-latches-until-the-reward-is-named": [(7, 30, 2, 0, "NOT_CONFIRMED"), (8, 1, 1, 0, "NOT_CONFIRMED")],
    "counts-reset-at-an-open-and-are-reported-first": [(1, 1, 1, 1, "DONE")],
    "dark-of-59.9-ms-after-a-long-light-is-no-dose": [(1, 1, 1, 0, "NOT_CONFIRMED")],
    "dark-of-60-ms-after-a-long-light-is-a-dose": [(1, 1, 1, 1, "DONE")],
    "a-light-back-just-in-time-is-a-dose": [(1, 1, 1, 1, "DONE")],
    "a-light-back-too-late-is-a-stall": [(1, 1, 1, 0, "WENT_DARK")],
    "a-middle-dose-needs-30-ms": [(1, 2, 2, 2, "DONE")],
    "a-light-under-18-ms-belongs-to-the-dark": [(1, 1, 1, 1, "DONE")],
    "a-late-pulses-dose-needs-55-ms": [(1, 3, 3, 2, "NOT_CONFIRMED")],
    "a-late-pulses-dose-at-55-ms": [(1, 3, 3, 3, "DONE")],
    "the-minute-counts-61-whole-seconds": [(1, 137, 137, 137, "DONE"), (2, 137, 137, 137, "DONE"), (3, 1, 1, 1, "DONE"), (4, 1, 1, 1, "DONE")],
    "a-dose-with-nothing-outstanding-counts-nothing": [],
    "the-first-dose-after-the-rest-needs-70-ms": [(1, 17, 17, 16, "NOT_CONFIRMED")],
    "the-first-dose-after-the-rest-at-70-ms": [(1, 17, 17, 17, "DONE")],
    "mcu-reset-during-a-reward": [],
}
# Those of the link, the session, the lights, the codes and the scale: their outputs are the replay's to check.
LINK = {
    "reset-state-is-disarmed", "dose-refused-when-closed", "fresh-open-required-after-loss", "back-to-back-codes",
    "adc-starts-on-open-stops-on-close", "adc-restart-refused-while-open", "adc-index-restarts-at-each-open",
    "hello-is-followed-by-the-last-reward-and-a-state", "malformed-frames", "open-without-heartbeat-latches-loss",
    "hb-lost-before-first-arm", "light-host-silent-red-even-idle", "light-recorder-silent",
    "a-long-dark-is-shown-while-it-lasts", "state-on-change-and-1hz",
    "port-closes-on-the-tick-of-the-next-openings-frame", "port-closes-before-a-codes-answer",
    "port-closes-after-a-lost-heartbeat", "a-refused-code-is-nacked-and-the-next-goes-out",
}


def test_scenarios_are_the_fixed_ones_and_twenty_seeded():
    scs = load()["scenarios"]
    names = [sc["name"] for sc in scs]
    assert len(set(names)) == len(names) == len(REWARDS) + len(LINK) + 21
    assert {n for n in names if not n.startswith("random-")} == set(REWARDS) | LINK | {"busy-session"}
    assert sum(n.startswith("random-") for n in names) == 20
    for sc in scs:
        assert sc["why"] and sc["ticks"] > 0


def results(name) -> list[tuple]:
    out = []
    for m in audit(name).results:
        r = (m.reward, m.asked, m.sent, m.confirmed, m.end.name)
        if m.reward and r not in out:
            out.append(r)
    return out


@pytest.mark.parametrize("name", REWARDS)
def test_each_reward_ends_as_its_description_says(name):
    assert results(name) == REWARDS[name]


def test_the_file_has_no_reward_of_another_board_or_number_twice():
    for name in all_names():
        got = results(name)
        assert [r[0] for r in got] == sorted({r[0] for r in got}), name


def test_scenarios_exercise_every_answer_light_and_end():
    seen_tx, lights, kinds, ends = set(), set(), set(), set()
    for sc in load()["scenarios"]:
        for r in sc["outputs"]:
            lights.add(r["light"])
            for m in r["tx"]:
                seen_tx.add(m.get("reason", m["type"]))
                ends.add(m.get("end"))
        for r in sc["inputs"]:
            if "rx" in r and "error" in r["rx"]:
                kinds.add(r["rx"]["error"]["kind"])
    assert {"Ack", "HelloAck", "State", "Reward"} | {r.name for r in NackReason} <= seen_tx
    assert ends == {None} | {e.name for e in RewardEnd}
    assert lights == {"GREEN_SLOW", "AMBER_IDLE", "RED_FAST"}
    assert kinds == {"cobs", "short", "crc", "bad_version", "unknown_type", "bad_length",
                     "bad_arg"}


def test_the_anomaly_alone_turns_the_light_red_in_a_scenario():
    # RED_FAST for the anomaly and nothing else: the heartbeat and recorder are
    # alive, the session is open and armed, and the line is not dark for long.
    assert [m for _, m in audit("a-stuck-light-latches-until-the-reward-is-named").states
            if m.witness_anomaly and m.light.name == "RED_FAST" and m.hb_ok and m.recorder_ok
            and m.session and m.armed and not m.witness_fault]


def scenario(name):
    return next(s for s in load()["scenarios"] if s["name"] == name)


def test_every_high_run_is_exactly_10ms_unless_a_reset_falls_inside_it():
    # Ruling R24: heartbeat loss and close never cut a started pulse; only
    # an MCU reset (the hardware pull-down) does.
    for sc in load()["scenarios"]:
        ticks = expand_outputs(sc)
        resets = {r["i"] for r in sc["inputs"] if r.get("reset")}
        rise = None
        for i, r in enumerate(ticks):
            if r["dose_mcu"] and rise is None:
                rise = i
            elif not r["dose_mcu"] and rise is not None:
                if not any(rise < k <= i for k in resets):
                    assert (i - rise) * sc["tick_us"] == 10_000, (sc["name"], rise)
                rise = None


def check_dose_line(records) -> None:
    """The promise wl-xreward relies on: the reward line is driven HIGH only
    inside a pulse of an acknowledged dose. `records` are the ticks where
    something that matters happens: {"reset", "rise", "acked_k", "discarded",
    "dose_mcu", "dose_oe"}. The dose line implies its enable on every tick. A
    pulse is outstanding from the Ack of its Dose until it rises, is discarded
    (a stop, a close, a heartbeat loss, a missing dose) or the MCU resets;
    a rise needs one outstanding, so pulses discarded are never sent later."""
    outstanding = 0
    for n, r in enumerate(records):
        if r["reset"]:
            outstanding = 0
        assert not (r["dose_mcu"] and not r["dose_oe"]), ("line HIGH, enable low", n)
        outstanding += r["acked_k"]
        assert r["discarded"] <= outstanding, ("discarded more than outstanding", n)
        outstanding -= r["discarded"]
        if r["rise"]:
            assert outstanding > 0, ("a rise with nothing outstanding", n)
            outstanding -= 1


def rec(*, reset=False, rise=False, acked_k=0, discarded=0, dose_mcu=False, dose_oe=True):
    return {"reset": reset, "rise": rise, "acked_k": acked_k, "discarded": discarded,
            "dose_mcu": dose_mcu, "dose_oe": dose_oe}


def test_the_dose_line_check_rejects_a_corrupted_trace():
    # Negative control: hand-built traces the checker must refuse, each for
    # its own reason, and ones it must accept.
    good = [rec(acked_k=3), rec(rise=True, dose_mcu=True), rec(discarded=2),
            rec(acked_k=1), rec(rise=True, dose_mcu=True), rec(reset=True)]
    check_dose_line(good)
    for bad, why in (
        ([rec(rise=True, dose_mcu=True)], "nothing outstanding"),            # a rise, no Ack
        ([rec(acked_k=1), rec(rise=True), rec(rise=True)], "nothing outstanding"),
        # A stop, a close or a heartbeat loss discards 2; the line then comes
        # back lit and the same pulses are sent anyway.
        ([rec(acked_k=3), rec(rise=True), rec(discarded=2), rec(rise=True)],
         "nothing outstanding"),
        ([rec(acked_k=1), rec(dose_mcu=True, dose_oe=False)], "enable low"),
        ([rec(acked_k=1), rec(reset=True), rec(rise=True)], "nothing outstanding"),
        ([rec(acked_k=1), rec(discarded=2)], "discarded more than outstanding"),
    ):
        with pytest.raises(AssertionError, match=why):
            check_dose_line(bad)


class Audit(NamedTuple):
    mismatch: list          # ticks where the replay differs from the file's outputs
    fails: list             # per-tick invariant failures
    records: list           # dose-line records, only the ticks where something happens
    states: list            # (i, State) for every State sent
    results: list           # every Reward sent, a Hello's repeats too
    facts: Counter


@cache
def audit(name: str) -> Audit:
    """Walk one scenario once, for every test that needs it: the replay against
    the file's outputs, the per-tick invariants, the dose-line records, the
    States sent and the counts of what the scenario exercises."""
    sc = scenario(name)
    recs = {r["i"]: {k: v for k, v in r.items() if k != "i"} for r in sc["outputs"]}
    want, mismatch, fails, records, states, results, facts = None, [], [], [], [], [], Counter()
    prev_hi, rises = False, []
    for t in walk(sc):
        i, now, rx, reset, before, s, o = t.i, t.now, t.rx, t.reset, t.before, t.after, t.out
        want = recs.get(i, want)
        if outputs_json(o) != want:
            mismatch.append(i)
        states += [(i, m) for m in o.tx if isinstance(m, State)]
        results += [m for m in o.tx if isinstance(m, Reward)]
        if before is not None and before.session and s.session and s.witnessed < before.witnessed:
            fails.append(f"{i}: witnessed fell")
        acked_k = 0
        if rx is not None and not isinstance(rx, DecodeError) and isinstance(rx[1], Dose) \
                and any(isinstance(m, Ack) and m.seq == rx[0] for m in o.tx):
            acked_k = rx[1].k
            if before is None or before.reward or before.sends or before.unsent or before.anomaly_reward \
                    or rx[1].reward <= before.last_number or t.level:
                fails.append(f"{i}: a Dose Acked while the last was not over, or its number was used, or it is dark")
        rise = o.dose_mcu and not (prev_hi and not reset)
        prev_hi = o.dose_mcu
        if reset:
            rises = []
        if rise:
            rises = [r for r in rises if r > now - 60_000_000] + [now]
            if len(rises) > 275:
                fails.append(f"{i}: {len(rises)} pulses in a minute")
        # A pulse not started is dropped at a stop, or when a dose is missing.
        waiting = 0 if before is None else before.unsent
        discarded = waiting if waiting and not s.unsent and not rise else 0
        if len(s.sends) > 2 or s.confirmed > s.sent or s.sent + s.unsent > s.asked:
            fails.append(f"{i}: {s.sends} outstanding, {s.confirmed} of {s.sent} of {s.asked}")
        if before is not None:
            facts["rise"] += rise
            facts["dose"] += s.confirmed > before.confirmed
            facts["odd_dark"] += s.odd_darks > before.odd_darks
            facts["odd_light"] += s.odd_lights > before.odd_lights
            facts["write_off"] += s.unwitnessed > before.unwitnessed
            facts["anomaly"] += s.anomaly_reward > before.anomaly_reward
            facts["cleared"] += s.anomaly_reward < before.anomaly_reward
            facts["discard"] += discarded > 0
        if reset or rise or acked_k or discarded or (o.dose_mcu and not o.dose_oe):
            records.append({"reset": reset, "rise": rise, "acked_k": acked_k,
                            "discarded": discarded, "dose_mcu": o.dose_mcu,
                            "dose_oe": o.dose_oe})
    return Audit(mismatch, fails, records, states, results, facts)


def all_names() -> list[str]:
    return [sc["name"] for sc in load()["scenarios"]]


def test_the_dose_line_is_high_only_inside_an_acked_pulse():
    # Ruling F. wl-xreward relies on this: the reward line goes HIGH only inside
    # a pulse of an acknowledged dose, and a pulse discarded is never sent.
    acked = 0
    for name in all_names():
        records = audit(name).records
        check_dose_line(records)
        acked += sum(r["acked_k"] for r in records)
    assert acked > 100          # the scenarios do dose


def test_invariants_hold_on_every_tick():
    for name in all_names():
        assert not audit(name).fails[:5], name
    for sc in load()["scenarios"]:
        for r in sc["outputs"]:
            assert not (r["dose_mcu"] and not r["dose_oe"]), sc["name"]
            assert r["strobe"] == (r["code_word"] is not None), sc["name"]
            assert r["light"] != "OFF"
            for m in r["tx"]:
                if m["type"] == "State":           # review fix A
                    assert not (m["armed"] and not m["hb_ok"]), sc["name"]


def test_the_seeded_scenarios_meet_every_kind_of_event():
    total = Counter()
    for name in all_names():
        if name.startswith("random-"):
            total.update(audit(name).facts)
    for kind in ("rise", "dose", "odd_dark", "odd_light", "write_off", "anomaly", "cleared", "discard"):
        assert total[kind] > 0, (kind, dict(total))


# wl-xcon, 2026-12-24: a stand-in for the board passed every scenario without these two rules.

def test_a_board_without_the_55_ms_fails_its_scenario(monkeypatch):
    from wl_xarcade.bridge import witness
    monkeypatch.setattr(witness, "DARK_MIN_LATE_US", witness.DARK_MIN_US)
    audit.cache_clear()
    try:
        assert audit("a-late-pulses-dose-needs-55-ms").mismatch
    finally:
        audit.cache_clear()


def test_the_minutes_scenario_refuses_on_the_last_tick_and_takes_on_the_next():
    """A board that counts 59 s takes the first, and one that counts 61 refuses the second."""
    answers = [(r["i"] * 100, m["reason"]) for r in scenario("the-minute-counts-61-whole-seconds")["outputs"] for m in r["tx"] if m["type"] == "Nack"]
    assert answers == [(60_999_900, "MINUTE_LIMIT")]
