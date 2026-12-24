"""The protocol vector file is the conformance test wl-xcon builds against.
These tests keep it true to the codec, complete, and reproducible."""

import json
from pathlib import Path

from wl_xarcade.bridge.protocol import (
    DECODE_ERROR_KINDS, DecodeError, RewardEnd, decode, decode_frame, encode,
)
from wl_xarcade.bridge.vectors import (
    msg_from_json, msg_to_json, protocol_vectors, render,
)

ROOT = Path(__file__).resolve().parent.parent
VECTORS = ROOT / "docs" / "bridge-vectors" / "protocol-v4.json"


def load():
    return json.loads(VECTORS.read_text())


def test_vector_file_matches_codec():
    data = load()
    for v in data["valid"]:
        assert encode(msg_from_json(v["msg"]), seq=v["seq"]).hex() == v["frame_hex"]
    for v in data["invalid"]:
        assert decode(bytes.fromhex(v["frame_hex"])).kind == v["kind"]


def test_valid_vectors_decode_back_to_their_message_and_seq():
    for v in load()["valid"]:
        assert decode_frame(bytes.fromhex(v["frame_hex"])) == (v["seq"], msg_from_json(v["msg"]))
        assert msg_to_json(msg_from_json(v["msg"])) == v["msg"]


def test_file_is_what_the_generator_writes():
    assert VECTORS.read_text() == render(protocol_vectors())


def test_valid_vectors_cover_every_type_and_the_boundaries():
    msgs = [v["msg"] for v in load()["valid"]]
    seqs = {v["seq"] for v in load()["valid"]}
    types = {m["type"] for m in msgs}
    assert types == {"Hello", "Session", "Heartbeat", "Code", "Dose",
                     "Stop", "ClearAnomaly", "HelloAck", "Ack", "Nack", "Scale", "State", "Reward"}
    assert {0, 0xFFFF} <= seqs
    assert {m["word"] for m in msgs if m["type"] == "Code"} >= {0, 0xFFFF}
    assert {m["k"] for m in msgs if m["type"] == "Dose"} >= {1, 137}
    assert {m["open"] for m in msgs if m["type"] == "Session"} == {True, False}
    states = [m for m in msgs if m["type"] == "State"]
    assert 2 in {m["owed"] for m in states}
    assert 0xFFFF in {m["unwitnessed"] for m in states}
    assert (1 << 64) - 1 in {m["last_witness_us"] for m in states}
    assert {m["juicer_ready"] for m in states} == {True, False}
    assert {m["witness_anomaly"] for m in states} == {True, False}
    scales = [m for m in msgs if m["type"] == "Scale"]
    for ch in ("ch0", "ch1"):
        assert {-(1 << 31), (1 << 31) - 1} <= {m[ch] for m in scales}
    assert {0, (1 << 32) - 1} <= {m["index"] for m in scales}
    assert {m["reason"] for m in msgs if m["type"] == "Nack"} == {
        "BAD_VERSION", "NOT_OPEN", "NOT_ARMED", "K_RANGE", "BAD_ARG",
        "JUICER_NOT_READY", "CODE_REFUSED", "BUSY", "MINUTE_LIMIT", "REPEATED", "WRONG_REWARD"}
    assert {m["end"] for m in msgs if m["type"] == "Reward"} == {e.name for e in RewardEnd}
    assert {m["light"] for m in msgs if m["type"] == "State"} == {
        "OFF", "GREEN_SLOW", "AMBER_IDLE", "RED_FAST"}


def test_invalid_frames_cover_every_decode_error_kind():
    invalid = load()["invalid"]
    assert len(invalid) == 31
    assert {v["kind"] for v in invalid} == set(DECODE_ERROR_KINDS)
    for v in invalid:
        assert v["why"]
        assert isinstance(decode(bytes.fromhex(v["frame_hex"])), DecodeError)


def test_inner_hex_is_the_frame_before_cobs():
    from wl_xarcade.bridge.protocol import _cobs_decode
    for v in load()["valid"]:
        frame = bytes.fromhex(v["frame_hex"])
        assert _cobs_decode(frame[:-1]).hex() == v["inner_hex"]
