"""Protocol 4's messages (docs/superpowers/specs/2026-12-24-protocol-4-fast-pump-design.md, "Frames")."""

import hashlib
import re
import struct
from pathlib import Path

import pytest

from wl_xarcade.bridge import protocol as p

RESULT = p.Reward(boot=0xDEADBEEF, reward=70_000, asked=137, sent=12, confirmed=10, end=p.RewardEnd.WENT_DARK,
                  odd_darks=1, odd_lights=2, ready=False, first_sent_us=5_000_000_000, last_confirmed_us=5_000_700_000)
STATE = p.State(True, True, True, True, False, False, False, p.LightPattern.GREEN_SLOW, owed=2, unsent=130, witnessed=5,
                unwitnessed=0, last_witness_us=9)


@pytest.mark.parametrize("msg, kind, size", [
    (p.Session(True), 0x02, 1), (p.Session(False), 0x02, 1), (p.Dose(0xFFFF_FFFF, 255), 0x05, 5), (p.Stop(), 0x06, 0),
    (p.ClearAnomaly(70_000), 0x07, 4), (p.HelloAck(4, 1, 2, 137, 275, 0xDEADBEEF), 0x81, 13), (STATE, 0x83, 18),
    (RESULT, 0x84, 31)])
def test_each_message_comes_back_as_it_was_sent(msg, kind, size):
    frame = p.encode(msg, 513)
    inner = p._cobs_decode(frame[:-1])
    assert (inner[0], inner[1], len(inner) - 6) == (4, kind, size)
    assert p.decode_frame(frame) == (513, msg)


def raw(kind, payload):
    body = struct.pack("<BBH", p.PROTOCOL_VERSION, kind, 7) + payload
    return p.decode(p._cobs_encode(body + struct.pack("<H", p.crc16_ccitt_false(body))) + b"\0")


def test_what_no_message_can_mean_is_refused():
    good = p._pack(RESULT)[1]
    for kind, payload in [(0x05, struct.pack("<IB", 1, 0)), (0x02, b"\2"), (0x84, good[:11] + b"\x08" + good[12:]),
                          (0x84, good[:14] + b"\2" + good[15:]), (0x8F, struct.pack("<HB", 1, 5)), (0x8F, struct.pack("<HB", 1, 8))]:
        got = raw(kind, payload)
        assert isinstance(got, p.DecodeError) and (got.kind, got.seq, got.type) == ("bad_arg", 7, kind)
    assert raw(0x02, b"\1\4").kind == "bad_length"          # version 3's open, with its turns
    with pytest.raises(ValueError):
        p.encode(p.Dose(1, 0), 0)


def test_the_reasons_of_a_refusal():
    assert {r.name: r.value for r in p.NackReason} == {
        "BAD_VERSION": 1, "NOT_OPEN": 2, "NOT_ARMED": 3, "K_RANGE": 4, "BAD_ARG": 6, "JUICER_NOT_READY": 7, "CODE_REFUSED": 9,
        "BUSY": 10, "MINUTE_LIMIT": 11, "REPEATED": 12, "WRONG_REWARD": 13}


def test_the_ways_a_reward_ends():
    assert {e.name: e.value for e in p.RewardEnd} == {
        "NONE": 0, "DONE": 1, "NOT_CONFIRMED": 2, "WENT_DARK": 3, "CLOSED": 4, "NO_HEARTBEAT": 5, "PORT_CLOSED": 6, "STOPPED": 7}


def test_what_a_weighing_rests_on_has_its_own_firmware_number():
    """wl-xcon keeps a weighing and the bench's record under HelloAck.fw (interface note, section 4). So the number stands for the code that counts and
    paces the doses, without its comments and spaces. Changed that code? Give the firmware the next number (firmware/target/CMakeLists.txt) and add a
    line here. A line may be replaced only while no board has run its number; none has yet (2026-12-24)."""
    firmware = Path(__file__).resolve().parents[1] / "firmware"
    number = int(re.search(r"set\(BC_FW_VERSION (\d+) CACHE", (firmware / "target/CMakeLists.txt").read_text())[1])
    code = "".join((firmware / name).read_text() for name in ("core/bridge_core.h", "core/bridge_core.c", "target/dose.c", "target/main.c"))
    code = re.sub(r"\s+", "", re.sub(r"/\*.*?\*/|//[^\n]*", "", code, flags=re.S))
    assert {1: "573f2f845e3ab5d0"}[number] == hashlib.sha256(code.encode()).hexdigest()[:16]
