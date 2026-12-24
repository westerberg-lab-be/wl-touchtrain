"""policy-v3.json is the scenario file the C core (plan Task 5) is held to.
These tests keep it true to the oracle, reproducible, readable without this
package, and covering the plan's Review Focus."""

from __future__ import annotations

import ast
import json
from collections import Counter
from functools import cache
from pathlib import Path
from typing import NamedTuple

import pytest

from wl_xarcade.bridge.policy import BridgeState, Inputs, tick
from wl_xarcade.bridge.protocol import Ack, DecodeError, Dose, State, decode_frame
from wl_xarcade.bridge.witness import (
    MIN_DOSE_US, READY_LIT_US, T_FAULT_US, fault, lit_for, step,
)
from wl_xarcade.bridge.vectors import (
    msg_from_json, msg_to_json, policy_vectors, render_policy,
)

ROOT = Path(__file__).resolve().parent.parent
VECTORS = ROOT / "docs" / "bridge-vectors" / "policy-v3.json"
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


# The fixed scenarios, by name: protocol 1's 21 (rewritten for protocol 2) and
# the protocol 2 additions. A scenario is added here and in vectors.py together.
FIXED = {
    # protocol 1's, kept
    "reset-state-is-disarmed", "dose-refused-when-closed",
    "open-heartbeat-dose-3-pulses", "burst-truncated-at-heartbeat-loss",
    "host-crash-mid-burst", "fresh-open-required-after-loss",
    "queue-full-nacks-without-dropping-queued", "back-to-back-codes",
    "adc-starts-on-open-stops-on-close", "adc-restart-refused-while-open",
    "adc-index-restarts-at-each-open", "hello-answered-by-helloack",
    "malformed-frames", "mcu-reset-mid-burst",
    "close-completes-pulse-and-discards-queue", "open-without-heartbeat-latches-loss",
    "hb-lost-before-first-arm", "light-host-silent-red-even-idle",
    "light-recorder-silent", "light-witness-fault-only-in-session",
    "state-on-change-and-1hz",
    # protocol 2's
    "owed-rises-at-pulse-and-falls-at-witnessed-dose", "cap-counts-queued-plus-owed",
    "high-pulse-is-counted-once-by-the-cap", "not-ready-while-dark",
    "not-ready-until-lit-more-than-60ms", "not-ready-while-owed-unknown-after-reset",
    "nack-precedence", "open-with-revs-0-or-5-is-revs-unknown",
    "valid-revs-1-to-4-and-close-ignores-revs",
    "resync-after-a-fault-moves-owed-to-unwitnessed",
    "floor-follows-owed-down-a-loss-after-the-dark-is-an-anomaly",
    "pulse-sent-while-the-dark-end-is-proven-is-not-explained",
    "pulse-rising-on-the-lit-edge-tick-is-not-explained",
    "open-on-the-proof-tick-reports-the-old-session-first",
    "open-on-the-resync-tick-reports-the-write-off-first",
    "open-on-the-resync-tick-reports-the-anomaly-first",
    "fault-dark-stops-sends-so-it-explains-only-prior-pulses",
    "witness-fault-discards-queue-and-sends-nothing-more",
    "stuck-lit-resync-latches-the-anomaly", "not-ready-while-anomaly",
    "anomaly-clears-only-at-a-new-open", "resync-timer-restarts-at-every-pulse",
    "reset-with-doses-held-refuses-until-350ms-lit",
    "open-while-dark-doses-start-60ms-after-rearm",
    "new-revs-at-open-with-owed-is-a-fault-resolved-by-rule-4",
    "same-dark-at-the-old-revs-is-a-witnessed-dose",
    "close-keeps-owed-and-clears-queued", "counters-reset-at-open",
    "dose-shaped-dark-with-owed-0-counts-nothing-and-explains",
    "witness-fault-before-any-revs-is-1450ms", "witness-fault-with-revs-1-is-500ms",
    "witness-fault-with-revs-4-is-1400ms", "witness-fault-flag-lags-the-open-by-one-tick",
    "bridged-dose-shaped-dark-explains-not-a-dose",
    "lit-pulse-of-35.0ms-does-not-end-a-dark", "lit-pulse-of-35.1ms-ends-a-dark",
    "busy-session-with-a-juicer",
    "dose-window-at-revs-1", "dose-window-at-revs-2", "dose-window-at-revs-3",
    "dose-window-at-revs-4",
    # R106's
    "stalled-start-refuses-a-dose-while-one-is-owed",
    "frame-terminator-refuses-a-dose-while-two-are-owed",
    "busy-session-with-a-juicer-that-starts-late",
    # protocol 3's
    "port-closes-with-pulses-queued", "port-closes-during-a-pulse",
    "port-closes-and-opens-within-a-second",
    "port-closes-on-the-tick-of-the-next-openings-frame",
    "port-closes-before-a-codes-answer", "port-closes-after-a-lost-heartbeat",
    "port-closes-and-the-counts-are-kept",
    "a-refused-code-is-nacked-and-the-next-goes-out", "hello-is-followed-by-a-state",
}


def test_v2_scenarios_cover_every_fixed_case_and_twenty_seeded():
    # Rewritten for protocol 2 (was test_forty_one_scenarios_twenty_seeded:
    # 41 scenarios, 20 seeded, so 21 fixed).
    scs = load()["scenarios"]
    names = [sc["name"] for sc in scs]
    assert len(set(names)) == len(names)
    assert {n for n in names if not n.startswith("random-")} == FIXED
    assert sum(n.startswith("random-") for n in names) == 20
    assert len(scs) == len(FIXED) + 20
    for sc in scs:
        assert sc["why"] and sc["ticks"] > 0


# Each protocol 2 test in tests/test_policy.py (those after `owed_series`, the
# first protocol 2 helper) names the scenario that covers it. A test that
# starts from an injected state the oracle cannot reach from reset() is not
# vectorised, and is listed in EXCLUDED with the reason.
TASK3_COVERED = {
    "test_owed_rises_at_each_pulses_leading_edge_and_falls_at_each_witnessed_dose":
        "owed-rises-at-pulse-and-falls-at-witnessed-dose",
    "test_cap_counts_queued_plus_owed": "cap-counts-queued-plus-owed",
    "test_a_high_pulse_is_counted_once_by_the_cap":          # ruling I
        "high-pulse-is-counted-once-by-the-cap",
    "test_not_ready_while_dark": "not-ready-while-dark",
    "test_not_ready_until_lit_more_than_60_ms": "not-ready-until-lit-more-than-60ms",
    "test_not_ready_while_owed_unknown_after_reset":
        "not-ready-while-owed-unknown-after-reset",
    "test_first_pulse_after_reset_waits_for_the_resync":
        "not-ready-while-owed-unknown-after-reset",
    "test_a_dose_is_refused_while_the_last_is_owed_in_a_stalled_start":       # R106
        "stalled-start-refuses-a-dose-while-one-is-owed",
    "test_a_dose_is_refused_in_the_frames_lit_terminator_while_doses_are_owed":
        "frame-terminator-refuses-a-dose-while-two-are-owed",
    "test_nack_precedence_is_the_designs": "nack-precedence",
    "test_open_with_revs_0_or_5_is_revs_unknown_and_opens_nothing":
        "open-with-revs-0-or-5-is-revs-unknown",
    "test_valid_revs_are_1_to_4_and_a_close_ignores_its_revs":
        "valid-revs-1-to-4-and-close-ignores-revs",
    "test_resync_after_a_fault_moves_owed_to_unwitnessed":
        "resync-after-a-fault-moves-owed-to-unwitnessed",
    "test_the_floor_follows_owed_down_so_a_loss_after_the_dark_is_an_anomaly":
        "floor-follows-owed-down-a-loss-after-the-dark-is-an-anomaly",
    "test_a_pulse_sent_while_the_dark_end_is_being_proven_is_not_explained":
        "pulse-sent-while-the-dark-end-is-proven-is-not-explained",
    "test_a_pulse_rising_on_the_lit_edge_tick_is_not_explained":
        "pulse-rising-on-the-lit-edge-tick-is-not-explained",
    "test_an_open_on_the_proof_tick_reports_the_old_session_first":      # ruling N
        "open-on-the-proof-tick-reports-the-old-session-first",
    "test_a_fault_dark_stops_sends_so_it_explains_only_the_pulses_sent_before_it":
        "fault-dark-stops-sends-so-it-explains-only-prior-pulses",
    "test_a_witness_fault_discards_the_queue_and_sends_nothing_more":   # ruling K
        "witness-fault-discards-queue-and-sends-nothing-more",
    "test_resync_with_no_explaining_dark_latches_the_anomaly":
        "stuck-lit-resync-latches-the-anomaly",
    "test_not_ready_while_anomaly": "not-ready-while-anomaly",
    "test_anomaly_clears_only_at_a_new_open": "anomaly-clears-only-at-a-new-open",
    "test_resync_timer_restarts_at_every_pulse": "resync-timer-restarts-at-every-pulse",
    "test_reset_with_doses_held_refuses_until_350_ms_lit_then_zeroes_quietly":
        "reset-with-doses-held-refuses-until-350ms-lit",
    "test_open_while_dark_is_accepted_and_doses_start_60_ms_after_rearm":
        "open-while-dark-doses-start-60ms-after-rearm",
    "test_new_revs_at_open_with_owed_switches_windows_and_resolves_by_rule_4":
        "new-revs-at-open-with-owed-is-a-fault-resolved-by-rule-4",
    "test_close_keeps_owed_and_clears_queued": "close-keeps-owed-and-clears-queued",
    # Injected in test_policy, but the same rule is reachable from reset():
    # a witnessed and a written-off pulse, then a close and an open.
    "test_counters_reset_at_open": "counters-reset-at-open",
    "test_state_goes_out_on_each_witnessed_dose":
        "owed-rises-at-pulse-and-falls-at-witnessed-dose",
    "test_a_dose_shaped_dark_with_owed_0_counts_nothing_and_explains":
        "dose-shaped-dark-with-owed-0-counts-nothing-and-explains",
    "test_witness_fault_uses_the_sessions_t_fault_and_1_45_s_before_any_revs":
        "witness-fault-before-any-revs-is-1450ms",       # and the revs 1 and 4 ones
    "test_invariants_hold_on_every_tick_with_a_juicer": "busy-session-with-a-juicer",
    "test_r106_invariants_hold_against_a_box_that_starts_late":
        "busy-session-with-a-juicer-that-starts-late",
}
DOSE_WINDOW = {r: f"dose-window-at-revs-{r}" for r in (1, 2, 3, 4)}
# Ruling N: the test's three cases each have a scenario, so the C core is held
# on each field the open resets (TASK3_COVERED names the first).
RULING_N = {
    "test_an_open_on_the_proof_tick_reports_the_old_session_first": (
        "open-on-the-proof-tick-reports-the-old-session-first",
        "open-on-the-resync-tick-reports-the-write-off-first",
        "open-on-the-resync-tick-reports-the-anomaly-first"),
}
EXCLUDED = {
    # An injected decoder lit since before the reset: from reset() the line has
    # been dark since the reset, and the 350.1 ms resync that gates every Dose
    # masks the 50 ms LOW the reset leaves, so it is unobservable.
    "test_the_reset_counts_as_the_dose_lines_last_fall":
        "injected lit-since-before-reset decoder; the 350.1 ms resync masks the 50 ms "
        "LOW, so it is unobservable from reset()",
    # Starts from a state with owed_floor 2 and a pulse queued behind the 50 ms
    # LOW, injected. From reset() a pulse can only be held that long by the
    # previous pulse, which a burst keeps sending, so the floor never sits at
    # `ours` when a late pulse lands; the Dose that could place one there needs
    # the line lit more than 60 ms, which a 152.6 ms dark rules out.
    "test_a_pulse_sent_while_a_doses_end_is_being_proven_is_not_under_the_floor":
        "injected owed_floor and queue; not reachable from reset()",
    # unwitnessed is 65534: it takes 65534 written-off pulses, hours of ticks.
    "test_unwitnessed_saturates_at_65535": "injected counter near its limit",
    # 0xFFFF doses witnessed, and a clock past 2**32 us (71.6 minutes, 43 million
    # ticks): too long to run tick by tick. Held by test_policy and the C core.
    "test_witnessed_counts_past_2_16_and_last_witness_us_past_the_u32_wrap":
        "injected counter and a clock past the u32 wrap",
    "test_witnessed_saturates_at_2_32_minus_1": "injected counter at its limit",
    # R106's gate on queued alone: from reset() a pulse queued with nothing owed
    # lasts only the tick its Dose is Acked on (the first pulse rises in step 6).
    "test_a_dose_is_refused_while_pulses_are_queued":
        "injected queued pulse with nothing owed; from reset() it never outlives its "
        "Dose's own tick",
}
REVIEW_FOCUS = {                                   # plan, "Review Focus"
    1: ["lit-pulse-of-35.0ms-does-not-end-a-dark", "lit-pulse-of-35.1ms-ends-a-dark"],
    2: ["reset-with-doses-held-refuses-until-350ms-lit"],
    3: ["open-while-dark-doses-start-60ms-after-rearm"],
    4: ["new-revs-at-open-with-owed-is-a-fault-resolved-by-rule-4",
        "same-dark-at-the-old-revs-is-a-witnessed-dose"],
    # Only the busy session itself: the counters' limits (65535, 2**16, the u32
    # wrap) are in EXCLUDED, and test_policy and the C core's own tests hold them.
    5: ["busy-session-with-a-juicer"],
}
ADDED_IN_REVIEW = {                                # rulings C, F, K and the fault-flag lag
    "bridged-dose-shaped-dark-explains-not-a-dose",
    "witness-fault-flag-lags-the-open-by-one-tick",
    "witness-fault-discards-queue-and-sends-nothing-more",
}
PROTOCOL_1_COVERAGE = {                            # the v1 list, still held
    "reset-state-is-disarmed",                 # Review Focus 4
    "dose-refused-when-closed",
    "open-heartbeat-dose-3-pulses",
    "burst-truncated-at-heartbeat-loss",       # Review Focus 1
    "host-crash-mid-burst",                    # Review Focus 1
    "fresh-open-required-after-loss",
    "queue-full-nacks-without-dropping-queued",
    "back-to-back-codes",                      # Review Focus 3
    "adc-starts-on-open-stops-on-close",
    "adc-restart-refused-while-open",          # Review Focus 5
    "malformed-frames",                        # Review Focus 2
    "mcu-reset-mid-burst",                     # Review Focus 4
    "light-host-silent-red-even-idle",
    "light-witness-fault-only-in-session",
    "hb-lost-before-first-arm",                # review fix A
}


# Two older tests that protocol 2 rewrote; Task 3 owns them too.
REWRITTEN_FOR_PROTOCOL_2 = {
    "test_first_pulse_after_reset_waits_for_the_resync",
    "test_the_reset_counts_as_the_dose_lines_last_fall",
}


def policy_test_names() -> list[str]:
    """The protocol 2 tests in test_policy.py: those after its `owed_series`
    (the first protocol 2 helper), and REWRITTEN_FOR_PROTOCOL_2."""
    tree = ast.parse((ROOT / "tests" / "test_policy.py").read_text())
    start = next(n.lineno for n in tree.body
                 if isinstance(n, ast.FunctionDef) and n.name == "owed_series")
    names = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)
             and n.name.startswith("test_") and n.lineno > start]
    present = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    assert REWRITTEN_FOR_PROTOCOL_2 <= present
    return names + sorted(REWRITTEN_FOR_PROTOCOL_2)


def test_covers_the_policy_tests_and_the_review_focus():
    names = {sc["name"] for sc in load()["scenarios"]}
    assert PROTOCOL_1_COVERAGE <= names
    tests = policy_test_names()
    assert len(tests) > 30
    assert not set(TASK3_COVERED) & set(EXCLUDED)
    # Every test is covered or excluded, by name; neither list names a test that is gone.
    assert set(tests) == set(TASK3_COVERED) | set(EXCLUDED)
    assert set(TASK3_COVERED.values()) <= names
    for test, scenarios in RULING_N.items():
        assert test in tests and TASK3_COVERED[test] == scenarios[0]
        assert set(scenarios) <= names
    assert {n for ns in REVIEW_FOCUS.values() for n in ns} <= names
    assert ADDED_IN_REVIEW <= names
    assert set(REVIEW_FOCUS) == {1, 2, 3, 4, 5}
    # The two other T_fault cases of the revs test have their own scenarios.
    assert {"witness-fault-with-revs-1-is-500ms", "witness-fault-with-revs-4-is-1400ms"} <= names


def test_ruling_n_scenarios_send_the_old_sessions_state_before_the_opens_ack():
    # Each scenario has exactly one tick whose tx is [State, Ack, State]: the
    # closed session as it stood, the open's Ack, the open session.
    want = {  # (session, owed, witnessed, unwitnessed, anomaly) before / after
        "open-on-the-proof-tick-reports-the-old-session-first":
            ((False, 0, 1, 0, False), (True, 0, 0, 0, False)),
        "open-on-the-resync-tick-reports-the-write-off-first":
            ((False, 0, 0, 1, False), (True, 0, 0, 0, False)),
        "open-on-the-resync-tick-reports-the-anomaly-first":
            ((False, 1, 0, 0, True), (True, 1, 0, 0, False)),
    }
    assert set(want) == set(RULING_N["test_an_open_on_the_proof_tick_reports_the_old_session_first"])
    scs = {sc["name"]: sc for sc in load()["scenarios"]}

    def counts(m):
        return (m["session"], m["owed"], m["witnessed"], m["unwitnessed"], m["witness_anomaly"])

    for name, (before, after) in want.items():
        hits = [r["tx"] for r in scs[name]["outputs"]
                if [m["type"] for m in r["tx"]] == ["State", "Ack", "State"]]
        assert len(hits) == 1, name
        assert (counts(hits[0][0]), counts(hits[0][2])) == (before, after), name


def test_scenarios_exercise_every_answer_and_light():
    seen_tx, lights, kinds = set(), set(), set()
    for sc in load()["scenarios"]:
        for r in sc["outputs"]:
            lights.add(r["light"])
            for m in r["tx"]:
                seen_tx.add(m.get("reason", m["type"]))
        for r in sc["inputs"]:
            if "rx" in r and "error" in r["rx"]:
                kinds.add(r["rx"]["error"]["kind"])
    # R106: a Dose is accepted only with nothing owed or queued, and k is at
    # most 15, so the cap (QUEUE_FULL) cannot fire; it was in this set before.
    assert {"Ack", "HelloAck", "State", "NOT_OPEN", "NOT_ARMED", "K_RANGE",
            "BAD_ARG", "BAD_VERSION", "JUICER_NOT_READY", "REVS_UNKNOWN"} <= seen_tx
    assert "QUEUE_FULL" not in seen_tx
    assert lights == {"GREEN_SLOW", "AMBER_IDLE", "RED_FAST"}
    assert kinds == {"cobs", "short", "crc", "bad_version", "unknown_type", "bad_length",
                     "bad_arg"}


def test_the_anomaly_alone_turns_the_light_red_in_a_scenario():
    # RED_FAST for the anomaly and nothing else: the heartbeat and recorder are
    # alive, the session is open and armed, and there is no witness fault.
    sc = next(s for s in load()["scenarios"]
              if s["name"] == "stuck-lit-resync-latches-the-anomaly")
    hit = [m for _, m in audit(sc["name"]).states
           if m.witness_anomaly and m.light.name == "RED_FAST" and m.hb_ok and m.recorder_ok
           and m.session and m.armed and not m.witness_fault]
    assert hit


def scenario(name):
    return next(s for s in load()["scenarios"] if s["name"] == name)


def test_the_fault_flag_lags_the_open_by_one_tick():
    # Dark for 700 ms with no revs known (the fault is 1.45 s), then an open at
    # revs 1 (T_fault 500 ms). The flag is computed before the open sets revs:
    # the open's own tick reports False, and the next tick True.
    sc = scenario("witness-fault-flag-lags-the-open-by-one-tick")
    [open_i] = [r["i"] for r in sc["inputs"] if r.get("rx", {}).get("msg", {}).get("open")]
    flags = {i: m.witness_fault for i, m in audit(sc["name"]).states}
    assert flags[open_i] is False and flags[open_i + 1] is True
    assert sc["tick_us"] * open_i == 700_000


def witnessed_at_end(name) -> tuple[int, int]:
    final = audit(name).final
    return final.witnessed, final.owed


def test_lit_pulse_of_35_ms_does_not_end_a_dark_and_35_1_does():
    # Review Focus 1: the same 300 ms dark holds one 35.0 ms lit pulse, or one
    # 35.1 ms pulse. The first stays one glitched interval (explains; no dose);
    # the second ends it at the pulse's lit edge, and the 164.9 ms dark after
    # it is a dose.
    assert witnessed_at_end("lit-pulse-of-35.0ms-does-not-end-a-dark") == (0, 0)
    assert witnessed_at_end("lit-pulse-of-35.1ms-ends-a-dark") == (1, 0)


def test_a_dose_shaped_dark_with_a_short_lit_pulse_explains_but_is_not_a_dose():
    # Ruling C: a 200 ms dark with a 20 ms lit pulse inside is not a dose.
    st = audit("bridged-dose-shaped-dark-explains-not-a-dose").final
    assert (st.witnessed, st.owed, st.unwitnessed, st.anomaly) == (0, 0, 1, False)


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
    """The promise wl-juicer relies on: the reward line is driven HIGH only
    inside a pulse of an acknowledged dose. `records` are the ticks where
    something that matters happens: {"reset", "rise", "acked_k", "discarded",
    "dose_mcu", "dose_oe"}. The dose line implies its enable on every tick. A
    pulse is outstanding from the Ack of its Dose until it rises, is discarded
    (a close, a heartbeat loss, a witness fault: ruling K) or the MCU resets;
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
        # A close, a heartbeat loss or a fault discards 2; the line then comes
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
    final: BridgeState
    facts: Counter


@cache
def audit(name: str) -> Audit:
    """Walk one scenario once, for every test that needs it: the replay against
    the file's outputs, the per-tick invariants, the dose-line records, the
    States sent and the counts of what the scenario exercises."""
    sc = scenario(name)
    recs = {r["i"]: {k: v for k, v in r.items() if k != "i"} for r in sc["outputs"]}
    want, mismatch, fails, records, states, facts = None, [], [], [], [], Counter()
    prev_hi, last, last_k = False, None, 0
    for t in walk(sc):
        i, now, rx, reset, before, s, o = t.i, t.now, t.rx, t.reset, t.before, t.after, t.out
        last = s
        if reset:                   # the MCU reset comes first in its tick
            last_k = 0
        want = recs.get(i, want)
        if outputs_json(o) != want:
            mismatch.append(i)
        states += [(i, m) for m in o.tx if isinstance(m, State)]
        if not 0 <= s.owed <= 15:
            fails.append(f"{i}: owed {s.owed}")
        if s.queued + s.owed > 15:
            fails.append(f"{i}: queued {s.queued} + owed {s.owed}")
        if before is not None and before.session and s.session \
                and s.witnessed < before.witnessed:
            fails.append(f"{i}: witnessed fell")
        acked_k = 0
        if rx is not None and not isinstance(rx, DecodeError) and isinstance(rx[1], Dose) \
                and any(isinstance(m, Ack) and m.seq == rx[0] for m in o.tx):
            acked_k = last_k = rx[1].k
            # The gate as step 5 saw it: the witness and the count are final
            # after step 1, so the tick's end shows them (juicer_ready(s) is
            # now False after every Ack: the pulse is queued or owed).
            if not (lit_for(s.wit, now) > READY_LIT_US and not s.owed_unknown
                    and not s.anomaly):
                fails.append(f"{i}: a Dose Acked while not juicer_ready")
            # R106: nothing owed or queued just before; step 6 only moves a
            # pulse from queued to owed.
            if s.queued + s.owed != acked_k:
                fails.append(f"{i}: a Dose({acked_k}) Acked with queued {s.queued} "
                             f"+ owed {s.owed}")
        # R78's bound, true since R106: never more than the last reward's k.
        if s.queued + s.owed > last_k:
            fails.append(f"{i}: queued {s.queued} + owed {s.owed} > last k {last_k}")
        rise = o.dose_mcu and not (prev_hi and not reset)
        prev_hi = o.dose_mcu
        # Pulses not started are discarded by a close, a heartbeat loss or a
        # witness fault, and by nothing else; none of them starts a pulse.
        q0 = 0 if before is None else before.queued
        discarded = q0 if q0 > 0 and s.queued == 0 and not rise else 0
        faulted = before is not None and fault(s.wit, now, before.revs)
        if rise and faulted:
            fails.append(f"{i}: a pulse rose while the witness is in fault")
        if before is not None:
            _count(facts, t, rise, faulted, discarded)
        if reset or rise or acked_k or discarded or (o.dose_mcu and not o.dose_oe):
            records.append({"reset": reset, "rise": rise, "acked_k": acked_k,
                            "discarded": discarded, "dose_mcu": o.dose_mcu,
                            "dose_oe": o.dose_oe})
    return Audit(mismatch, fails, records, states, last, facts)


def _count(facts: Counter, t: Tick, rise: bool, faulted: bool, discarded: int) -> None:
    """What a tick exercises, for the coverage the seeded scenarios must give."""
    before, s = t.before, t.after
    facts["rise"] += rise
    facts["write_off"] += s.unwitnessed > before.unwitnessed
    facts["anomaly"] += s.anomaly and not before.anomaly
    if discarded and faulted:
        facts["fault_discard"] += 1
    _, ev = step(before.wit, t.now, t.level, before.revs)
    if ev is not None:
        # a pulse sent after the dark ended, before the decoder proved its end
        facts["late_pulse"] += before.last_send_us is not None \
            and before.last_send_us >= ev.end_us
        if (ev.kind == "dark_explains" and before.wit.glitched and before.revs
                and MIN_DOSE_US[before.revs] <= ev.end_us - ev.start_us < T_FAULT_US[before.revs]):
            facts["bridged_run"] += 1
        if s.witnessed > before.witnessed:
            facts[f"dose_revs{before.revs}"] += 1
            facts["dose"] += 1


def all_names() -> list[str]:
    return [sc["name"] for sc in load()["scenarios"]]


def test_the_dose_line_is_high_only_inside_an_acked_pulse():
    # Ruling F. wl-juicer relies on this: the reward line goes HIGH only inside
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


@pytest.mark.parametrize("revs", [1, 2, 3, 4])
def test_the_dose_window_is_pinned_at_every_revs(revs):
    # Four darks: min_dose - 100 us (not a dose) and then T_fault (a fault:
    # explains) on one pulse, min_dose and T_fault - 100 us (doses) on one
    # each. Witnessed 2 and written off 1 pin all four edges: a window off by
    # one tick at either end changes the count. R106 (one reward at a time)
    # gives the first pulse both darks; before it, four pulses ended (2, 2).
    final = audit(DOSE_WINDOW[revs]).final
    assert (final.witnessed, final.unwitnessed, final.owed, final.anomaly) == (2, 1, 0, False)
    assert final.revs == revs


def seeded() -> list[str]:
    return [n for n in all_names() if n.startswith("random-")]


def test_every_seeded_scenario_that_raises_a_pulse_witnesses_a_dose():
    for name in seeded():
        facts = audit(name).facts
        assert facts["rise"] == 0 or facts["dose"] > 0, name


def test_the_seeded_scenarios_count_every_kind_of_event():
    total = Counter()
    for name in seeded():
        total.update(audit(name).facts)
    for kind in ("write_off", "anomaly", "late_pulse", "fault_discard", "bridged_run",
                 "dose_revs1", "dose_revs2", "dose_revs3", "dose_revs4"):
        assert total[kind] > 0, (kind, dict(total))
