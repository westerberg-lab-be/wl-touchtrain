"""policy-v1.json is the scenario file the C core (plan Task 5) is held to.
These tests keep it true to the oracle, reproducible, readable without this
package, and covering the plan's Review Focus."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

from wl_touchtrain.bridge.policy import BridgeState, Inputs, tick
from wl_touchtrain.bridge.protocol import DecodeError, decode_frame
from wl_touchtrain.bridge.vectors import (
    msg_from_json, msg_to_json, policy_vectors, render_policy,
)

ROOT = Path(__file__).resolve().parent.parent
VECTORS = ROOT / "docs" / "bridge-vectors" / "policy-v1.json"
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


def replay(sc) -> list[dict]:
    """Play a scenario from its JSON alone, the way the C test will."""
    tick_us = sc["tick_us"]
    inputs = {r["i"]: r for r in sc["inputs"]}
    s, base, level, out = BridgeState.reset(), 0, False, []
    for i in range(sc["ticks"]):
        r = inputs.get(i, {})
        if r.get("reset"):
            s, base = BridgeState.reset(), i
        level = r.get("witness_high", level)
        inp = Inputs((i - base) * tick_us, rx_from_json(r.get("rx")), level,
                     r.get("barcode_edge", False), r.get("adc_drdy", False))
        s, o = tick(s, inp)
        out.append(outputs_json(o))
    return out


def test_file_is_what_the_generator_writes():
    assert VECTORS.read_text() == render_policy(generated())


def test_rendering_is_plain_json():
    data = generated()
    assert json.loads(render_policy(data)) == data


def test_every_scenario_replays_tick_for_tick_from_the_file_alone():
    for sc in load()["scenarios"]:
        assert replay(sc) == expand_outputs(sc), sc["name"]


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


def test_forty_one_scenarios_twenty_seeded():
    # 40 per the brief, plus hb-lost-before-first-arm from review fix A.
    scs = load()["scenarios"]
    assert len(scs) == 41
    assert len({sc["name"] for sc in scs}) == 41
    assert sum(sc["name"].startswith("random-") for sc in scs) == 20
    for sc in scs:
        assert sc["why"] and sc["ticks"] > 0


def test_covers_the_policy_tests_and_the_review_focus():
    names = {sc["name"] for sc in load()["scenarios"]}
    assert {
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
    } <= names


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
    assert {"Ack", "HelloAck", "State", "NOT_OPEN", "NOT_ARMED", "K_RANGE", "QUEUE_FULL",
            "BAD_ARG", "BAD_VERSION"} <= seen_tx
    assert lights == {"GREEN_SLOW", "AMBER_IDLE", "RED_FAST"}
    assert kinds == {"cobs", "short", "crc", "bad_version", "unknown_type", "bad_length",
                     "bad_arg"}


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


def test_invariants_hold_on_every_tick():
    for sc in load()["scenarios"]:
        for r in sc["outputs"]:
            assert not (r["dose_mcu"] and not r["dose_oe"]), sc["name"]
            assert r["strobe"] == (r["code_word"] is not None), sc["name"]
            assert r["light"] != "OFF"
            for m in r["tx"]:
                if m["type"] == "State":           # review fix A
                    assert not (m["armed"] and not m["hb_ok"]), sc["name"]
