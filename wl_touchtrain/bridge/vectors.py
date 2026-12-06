"""Conformance vectors for the bridge, written as JSON for implementations
that do not import this package (wl-xcon's DIO Hardware form, the C core).

    python -m wl_touchtrain.bridge.vectors --protocol

writes docs/bridge-vectors/protocol-v1.json. The output is deterministic:
fixed inputs, a fixed random seed, sorted keys. Re-running it on an
unchanged codec reproduces the file byte for byte, and a test holds it to
that.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import random
import struct
from pathlib import Path

from .protocol import (
    PROTOCOL_VERSION, Ack, Code, Dose, Heartbeat, Hello, HelloAck,
    LightPattern, Msg, Nack, NackReason, Scale, Session, State,
    _cobs_decode, _cobs_encode, crc16_ccitt_false, decode, encode,
)

ROOT = Path(__file__).resolve().parents[2]
PROTOCOL_PATH = ROOT / "docs" / "bridge-vectors" / f"protocol-v{PROTOCOL_VERSION}.json"
SEED = 20261206

_TYPES = {cls.__name__: cls for cls in
          (Hello, Session, Heartbeat, Code, Dose, HelloAck, Ack, Nack, Scale, State)}
_ENUMS = {"reason": NackReason, "light": LightPattern}

I32_MIN, I32_MAX = -(1 << 31), (1 << 31) - 1
U32_MAX, U64_MAX = (1 << 32) - 1, (1 << 64) - 1


def msg_to_json(msg: Msg) -> dict:
    """{"type": <class name>, <field>: <value>, ...}; enums by member name."""
    out = {"type": type(msg).__name__}
    for f in dataclasses.fields(msg):
        value = getattr(msg, f.name)
        out[f.name] = value.name if f.name in _ENUMS else value
    return out


def msg_from_json(obj: dict) -> Msg:
    cls = _TYPES[obj["type"]]
    kwargs = {}
    for f in dataclasses.fields(cls):
        value = obj[f.name]
        kwargs[f.name] = _ENUMS[f.name][value] if f.name in _ENUMS else value
    return cls(**kwargs)


def _valid_messages() -> list[tuple[Msg, int]]:
    fixed: list[tuple[Msg, int]] = [
        (Hello(), 0),
        (Hello(), 0xFFFF),
        (Session(True), 1),
        (Session(False), 2),
        (Heartbeat(), 3),
        (Code(0x0000), 4),
        (Code(0xFFFF), 5),
        (Code(0x8001), 6),
        (Code(0x0100), 7),
        (Dose(1), 8),
        (Dose(15), 9),
        (HelloAck(1, 0, 0), 0),
        (HelloAck(1, 0xFFFFFFFF, 0xFF), 1),
        (HelloAck(1, 0x00010000, 1), 2),
        (Ack(0, 0), 3),
        (Ack(0xFFFF, U64_MAX), 4),
        (Ack(9, 1_234_567), 5),
        *[(Nack(0x0102, r), 6 + i) for i, r in enumerate(NackReason)],
        (Scale(0, 0, 0, 0), 12),
        (Scale(U32_MAX, I32_MIN, I32_MAX, 0x07), 13),
        (Scale(1, I32_MAX, I32_MIN, 0x01), 14),
        (Scale(2, -1, 1, 0x02), 15),
        (Scale(3, 0x7FFFFF, -0x800000, 0x04), 16),
        *[(State(i % 2 == 0, i % 3 == 0, True, i != 2, i == 3, p), 17 + i)
          for i, p in enumerate(LightPattern)],
        (State(False, False, False, False, False, LightPattern.OFF), 21),
        (State(True, True, True, True, True, LightPattern.RED_FAST), 0xFFFF),
    ]
    rng = random.Random(SEED)
    seeded: list[tuple[Msg, int]] = []
    for _ in range(20):
        kind = rng.randrange(5)
        if kind == 0:
            m = Code(rng.randrange(1 << 16))
        elif kind == 1:
            m = Dose(rng.randrange(1, 16))
        elif kind == 2:
            m = Scale(rng.randrange(1 << 32), rng.randrange(I32_MIN, I32_MAX + 1),
                      rng.randrange(I32_MIN, I32_MAX + 1), rng.randrange(8))
        elif kind == 3:
            m = Ack(rng.randrange(1 << 16), rng.randrange(1 << 64))
        else:
            m = Nack(rng.randrange(1 << 16), rng.choice(list(NackReason)))
        seeded.append((m, rng.randrange(1 << 16)))
    return fixed + seeded


def _raw(ver: int, typ: int, seq: int, payload: bytes, *, crc_xor: int = 0) -> bytes:
    """A frame with any header, a correct CRC unless crc_xor is set."""
    body = struct.pack("<BBH", ver, typ, seq) + payload
    crc = crc16_ccitt_false(body) ^ crc_xor
    return _cobs_encode(body + struct.pack("<H", crc)) + b"\x00"


def _flip_inner(frame: bytes, index: int) -> bytes:
    """Flip the low bit of inner byte `index` and re-COBS, so only the CRC
    can catch it."""
    inner = bytearray(_cobs_decode(frame[:-1]))
    inner[index] ^= 0x01
    return _cobs_encode(bytes(inner)) + b"\x00"


def _invalid_frames() -> list[tuple[bytes, str, str]]:
    dose1 = encode(Dose(1), seq=1)
    return [
        (dose1[:-1], "cobs", "no 0x00 terminator"),
        (dose1[:2] + b"\x00" + dose1[2:], "cobs", "a 0x00 inside the frame"),
        (bytes([0x05, 0x01]) + b"\x00", "cobs", "COBS code byte runs past the end of the frame"),
        (b"\x00", "short", "empty frame: the terminator alone"),
        (_cobs_encode(b"\x01\x05\x01\x00\x00") + b"\x00", "short",
         "5 inner bytes; the minimum is 6 (4 header + 2 CRC)"),
        (_flip_inner(dose1, 4), "crc", "Dose(1) with one payload bit flipped"),
        (_raw(1, 0x05, 1, b"\x01", crc_xor=0x8000), "crc", "Dose(1) with one CRC bit flipped"),
        (_raw(0, 0x03, 1, b""), "bad_version", "version byte 0"),
        (_raw(2, 0x05, 1, b"\x01"), "bad_version", "version byte 2"),
        (_raw(1, 0x00, 1, b""), "unknown_type", "type 0x00 is not assigned"),
        (_raw(1, 0x84, 1, b""), "unknown_type", "type 0x84 is not assigned"),
        (_raw(1, 0x01, 1, b"\x00"), "bad_length", "Hello with a 1-byte payload; Hello has none"),
        (_raw(1, 0x05, 1, b""), "bad_length", "Dose with no payload; Dose has 1 byte"),
        (_raw(1, 0x82, 1, bytes(12)), "bad_length", "Scale with 12 payload bytes; Scale has 13"),
        (_raw(1, 0x05, 1, b"\x00"), "bad_arg", "Dose k = 0; k is 1..15"),
        (_raw(1, 0x05, 1, b"\x10"), "bad_arg", "Dose k = 16; k is 1..15"),
        (_raw(1, 0x02, 1, b"\x02"), "bad_arg", "Session byte 2; open is 0 or 1"),
        (_raw(1, 0x8F, 1, b"\x01\x00\x00"), "bad_arg", "Nack reason 0 is not assigned"),
        (_raw(1, 0x83, 1, bytes([0x20, 0x01])), "bad_arg", "State flag bit 5 set; bits 5-7 are 0"),
        (_raw(1, 0x83, 1, bytes([0x00, 0x04])), "bad_arg", "State light 4 is not assigned"),
    ]


def protocol_vectors() -> dict:
    valid = []
    for msg, seq in _valid_messages():
        frame = encode(msg, seq=seq)
        valid.append({"msg": msg_to_json(msg), "seq": seq, "frame_hex": frame.hex(),
                      "inner_hex": _cobs_decode(frame[:-1]).hex()})
    invalid = []
    for frame, kind, why in _invalid_frames():
        got = decode(frame)
        if getattr(got, "kind", None) != kind:
            raise AssertionError(f"invalid vector {why!r}: codec says {got!r}, want {kind}")
        invalid.append({"frame_hex": frame.hex(), "kind": kind, "why": why})
    return {
        "protocol_version": PROTOCOL_VERSION,
        "generated_by": "python -m wl_touchtrain.bridge.vectors --protocol",
        "note": "docs/wl-xcon-interface-note.md",
        "valid": valid,
        "invalid": invalid,
    }


def render(data: dict) -> str:
    return json.dumps(data, indent=1, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m wl_touchtrain.bridge.vectors")
    parser.add_argument("--protocol", action="store_true",
                        help=f"write {PROTOCOL_PATH.relative_to(ROOT)}")
    args = parser.parse_args(argv)
    if not args.protocol:
        parser.error("choose what to write: --protocol")
    PROTOCOL_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROTOCOL_PATH.write_text(render(protocol_vectors()))
    print(PROTOCOL_PATH.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
