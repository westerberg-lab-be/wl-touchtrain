import hashlib
import random
import struct
from pathlib import Path

import pytest

from wl_xarcade.bridge.protocol import (
    Ack, Code, DecodeError, Dose, Heartbeat, Hello, HelloAck, LightPattern,
    Nack, NackReason, PROTOCOL_VERSION, Scale, Session, State, _cobs_decode,
    _cobs_encode, decode, decode_frame, encode,
)


def cobs_encode(data: bytes) -> bytes:
    out = bytearray()
    idx = 0
    while True:
        end = idx
        while end < len(data) and data[end] != 0 and end - idx < 254:
            end += 1
        out.append(end - idx + 1)
        out += data[idx:end]
        if end >= len(data):
            break
        if data[end] == 0:
            end += 1
            if end == len(data):
                out.append(1)
                break
        idx = end
    return bytes(out)


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def raw_frame(ver: int, typ: int, seq: int, payload: bytes) -> bytes:
    """A COBS frame with an arbitrary version byte and a correct CRC."""
    body = struct.pack("<BBH", ver, typ, seq) + payload
    return cobs_encode(body + struct.pack("<H", crc16(body))) + b"\x00"


ALL = [Hello(), Session(True, 3), Heartbeat(), Code(0x8001), Dose(3),
       HelloAck(3, 0x00010000, 1), Ack(7, 123456), Nack(7, NackReason.NOT_ARMED),
       Scale(42, -1_000_000, 2_000_000, 0),
       State(True, True, True, True, False, True, False, LightPattern.GREEN_SLOW,
             3, 1000, 7, 5_000_000)]


def test_protocol_version():
    assert PROTOCOL_VERSION == 3


def test_roundtrip_every_type():
    for m in ALL:
        assert decode(encode(m, seq=7)) == m


def test_crc_check_value():
    assert crc16(b"123456789") == 0x29B1


def test_known_frame_layout():
    assert encode(Dose(3), seq=1) == raw_frame(3, 0x05, 1, b"\x03")
    assert encode(Code(0x8001), seq=0x0102) == raw_frame(3, 0x04, 0x0102, b"\x01\x80")
    st = State(True, False, True, False, True, False, False, LightPattern.RED_FAST,
               0, 0, 0, 0)
    assert encode(st, seq=2) == raw_frame(3, 0x83, 2, bytes([0b10101, 3]) + bytes(15))
    assert encode(Scale(1, -1, 2, 9), seq=0) == raw_frame(
        3, 0x82, 0, struct.pack("<IiiB", 1, -1, 2, 9))


def test_frame_has_no_interior_zero_and_ends_with_zero():
    f = encode(Code(0x0000), seq=0)
    assert f[-1] == 0 and 0 not in f[:-1]


def test_crc_error_is_decode_error():
    f = bytearray(encode(Dose(1), seq=1)); f[3] ^= 0x01
    assert isinstance(decode(bytes(f)), DecodeError)


def test_wrong_version_is_decode_error_bad_version():
    assert decode(raw_frame(ver=1, typ=0x05, seq=1, payload=b"\x01")).kind == "bad_version"


def test_unknown_type_and_bad_length_and_bad_arg():
    assert decode(raw_frame(3, 0x7E, 0, b"")).kind == "unknown_type"
    assert decode(raw_frame(3, 0x05, 0, b"")).kind == "bad_length"
    assert decode(raw_frame(3, 0x01, 0, b"\x00")).kind == "bad_length"
    assert decode(raw_frame(3, 0x02, 0, b"\x01")).kind == "bad_length"  # v1 Session
    assert decode(raw_frame(3, 0x83, 0, bytes([1, 1]))).kind == "bad_length"  # v1 State
    assert decode(raw_frame(3, 0x05, 0, b"\x00")).kind == "bad_arg"
    assert decode(raw_frame(3, 0x05, 0, b"\x10")).kind == "bad_arg"
    assert decode(raw_frame(3, 0x02, 0, b"\x02\x01")).kind == "bad_arg"
    assert decode(raw_frame(3, 0x8F, 0, b"\x00\x00\x63")).kind == "bad_arg"
    assert decode(raw_frame(3, 0x83, 0, bytes([0x80, 0]) + bytes(15))).kind == "bad_arg"
    assert decode(raw_frame(3, 0x83, 0, bytes([0, 9]) + bytes(15))).kind == "bad_arg"


def test_cobs_short_and_unterminated():
    assert decode(b"\x00").kind == "short"
    assert decode(b"\x02\x01\x00").kind == "short"
    assert decode(encode(Hello(), 0)[:-1]).kind == "cobs"
    assert decode(b"\x05\x01\x00").kind == "cobs"  # length byte overruns the frame


def test_dose_k_outside_1_15_rejected_at_encode():
    with pytest.raises(ValueError): encode(Dose(0), seq=0)
    with pytest.raises(ValueError): encode(Dose(16), seq=0)


def test_encode_rejects_out_of_range_fields():
    with pytest.raises(ValueError): encode(Hello(), seq=0x10000)
    with pytest.raises(ValueError): encode(Code(0x10000), seq=0)
    with pytest.raises(ValueError): encode(Code(-1), seq=0)


def test_fuzzed_frames_never_decode_to_dose():
    rng = random.Random(0)
    for _ in range(200_000):
        junk = bytes(rng.randrange(256) for _ in range(rng.randrange(1, 24))) + b"\x00"
        assert not isinstance(decode(junk), Dose)


def test_cobs_roundtrip_across_block_boundaries():
    rng = random.Random(1)
    for n in range(600):
        for zero_p in (0, 0.01, 0.5, 1):
            d = bytes(0 if rng.random() < zero_p else rng.randrange(1, 256) for _ in range(n))
            e = _cobs_encode(d)
            assert 0 not in e and _cobs_decode(e) == d


def test_decode_frame_returns_seq_and_msg():
    assert decode_frame(encode(Dose(2), seq=513)) == (513, Dose(2))
    for m in ALL:
        assert decode_frame(encode(m, seq=65535)) == (65535, m)


def test_decode_frame_errors_match_decode():
    bad = [b"\x00", b"\x02\x01\x00", b"\x05\x01\x00", encode(Hello(), 0)[:-1],
           raw_frame(1, 0x05, 1, b"\x01"), raw_frame(3, 0x7E, 0, b""),
           raw_frame(3, 0x05, 0, b""), raw_frame(3, 0x05, 0, b"\x00"),
           bytes(bytearray(encode(Dose(1), 1)) [:3] + b"\x77" + encode(Dose(1), 1)[4:])]
    kinds = set()
    for f in bad:
        d = decode_frame(f)
        assert isinstance(d, DecodeError) and d == decode(f)
        kinds.add(d.kind)
    assert kinds >= {"cobs", "short", "crc", "bad_version", "unknown_type", "bad_length", "bad_arg"}


# --- Ruling R10: the header seq and type of a frame that passed its CRC -------

def test_post_crc_errors_carry_the_frame_seq_and_type():
    cases = [
        (raw_frame(1, 0x05, 7, b"\x01"), "bad_version", 7, 0x05),
        (raw_frame(3, 0x7E, 8, b""), "unknown_type", 8, 0x7E),
        (raw_frame(3, 0x05, 9, b""), "bad_length", 9, 0x05),
        (raw_frame(3, 0x05, 10, b"\x00"), "bad_arg", 10, 0x05),
        (raw_frame(3, 0x02, 0xFFFF, b"\x02\x01"), "bad_arg", 0xFFFF, 0x02),
    ]
    for frame, kind, seq, typ in cases:
        d = decode_frame(frame)
        assert (d.kind, d.seq, d.type) == (kind, seq, typ)
        assert decode(frame) == d


def test_errors_before_the_crc_passes_carry_no_seq_or_type():
    crc_bad = bytearray(encode(Dose(1), seq=3)); crc_bad[3] ^= 0x01
    for frame in (b"\x00", b"\x02\x01\x00", b"\x05\x01\x00", encode(Hello(), 0)[:-1],
                  bytes(crc_bad)):
        d = decode_frame(frame)
        assert d.kind in ("cobs", "short", "crc")
        assert d.seq is None and d.type is None


# --- Protocol 2 ----------------------------------------------------------------


def test_state_v2_is_17_bytes_in_the_designs_order():
    st = State(True, False, True, False, True, True, False, LightPattern.AMBER_IDLE,
               9, 0x01020304, 0x0506, 0x0708090A0B0C0D0E)
    seq, msg = decode_frame(encode(st, seq=5))
    assert msg == st
    payload = _cobs_decode(encode(st, seq=5)[:-1])[4:-2]
    assert len(payload) == 17
    flags, light, owed, witnessed, unwitnessed, last = struct.unpack("<BBBIHQ", payload)
    assert (flags, light, owed, witnessed, unwitnessed, last) == (
        0b0010101 | 0b0100000, 2, 9, 0x01020304, 0x0506, 0x0708090A0B0C0D0E)


def test_state_flags_bits_5_and_6_are_juicer_ready_and_witness_anomaly():
    def flags(**kw):
        base = dict(armed=False, session=False, hb_ok=False, recorder_ok=False,
                    witness_fault=False, juicer_ready=False, witness_anomaly=False,
                    light=LightPattern.OFF, owed=0, witnessed=0, unwitnessed=0,
                    last_witness_us=0)
        base.update(kw)
        return _cobs_decode(encode(State(**base), seq=0)[:-1])[4]
    assert flags(juicer_ready=True) == 1 << 5
    assert flags(witness_anomaly=True) == 1 << 6
    assert flags(juicer_ready=True, witness_anomaly=True) == 0x60


def test_session_carries_revs_and_round_trips():
    for revs in range(256):
        assert decode_frame(encode(Session(True, revs), seq=1)) == (1, Session(True, revs))
        assert decode_frame(encode(Session(False, revs), seq=1)) == (1, Session(False, revs))
    assert Session(True) == Session(True, 0)
    assert raw_frame(3, 0x02, 1, bytes([1, 4])) == encode(Session(True, 4), seq=1)


def test_nack_reasons_include_juicer_not_ready_and_revs_unknown():
    assert NackReason.JUICER_NOT_READY == 7 and NackReason.REVS_UNKNOWN == 8
    for r in (NackReason.JUICER_NOT_READY, NackReason.REVS_UNKNOWN):
        assert decode(encode(Nack(1, r), seq=0)) == Nack(1, r)


def test_a_version_1_frame_is_bad_version():
    d = decode_frame(raw_frame(1, 0x05, 4, b"\x01"))
    assert (d.kind, d.seq, d.type) == ("bad_version", 4, 0x05)


def test_the_v1_vector_files_are_frozen():
    root = Path(__file__).resolve().parent.parent / "docs" / "bridge-vectors"
    assert hashlib.sha256((root / "protocol-v1.json").read_bytes()).hexdigest() == (
        "e4c96e231898e70b1c7cca14a029cb75a48cd0c748a11bf7cb9c1d97a335fc25")
    assert hashlib.sha256((root / "policy-v1.json").read_bytes()).hexdigest() == (
        "e279495b0a56d742c4c78cf6f11e3f1e8e5cb6ba606407629ebbc04240f4427b")


def test_state_round_trips_u64_time_past_the_u32_wrap_and_u16_saturated_unwitnessed():
    st = State(False, False, False, False, False, False, False, LightPattern.OFF,
               15, 0xFFFFFFFF, 0xFFFF, (1 << 64) - 1)
    assert decode(encode(st, seq=0)) == st
    past = State(True, True, True, True, False, True, False, LightPattern.GREEN_SLOW,
                 0, 1, 0, (1 << 32) + 12345)
    assert decode(encode(past, seq=0)) == past
    with pytest.raises(ValueError):
        encode(State(False, False, False, False, False, False, False, LightPattern.OFF,
                     0, 0, 0x10000, 0), seq=0)


def test_a_version_2_frame_is_bad_version_and_its_vectors_are_frozen():
    d = decode_frame(raw_frame(2, 0x05, 4, b"\x01"))
    assert (d.kind, d.seq, d.type) == ("bad_version", 4, 0x05)
    root = Path(__file__).resolve().parent.parent / "docs" / "bridge-vectors"
    assert hashlib.sha256((root / "protocol-v2.json").read_bytes()).hexdigest() == (
        "8eadab4ead4aea4f69d85cb84e753905392c85a3eb19ad97aee52faf746524ea")
    assert hashlib.sha256((root / "policy-v2.json").read_bytes()).hexdigest() == (
        "d3102de9bf6fc261ced1f3bec9630aad0e95d7bc27be85a2c24d29ba9a6c0d53")
