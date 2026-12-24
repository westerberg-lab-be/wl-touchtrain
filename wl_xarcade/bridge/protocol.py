"""Wire codec for the USB bridge between the kiosk host and the carrier MCU.

Frame on the wire: COBS(inner) followed by one 0x00 terminator.
Inner layout (integers little-endian):

    [ver u8][type u8][seq u16][payload ...][crc16 u16]

The CRC is CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, no reflection, no
final xor) over ver..payload.

decode() never raises on bad input: it returns a DecodeError. Checks run in a
fixed order (cobs, short, crc, bad_version, unknown_type, bad_length,
bad_arg), and nothing past the CRC is trusted until the CRC has passed. An
error found after the CRC passed carries the header's seq and type, so the
MCU can Nack that frame by its seq (interface note §3).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from enum import IntEnum

PROTOCOL_VERSION = 3


class NackReason(IntEnum):
    BAD_VERSION = 1
    NOT_OPEN = 2
    NOT_ARMED = 3
    K_RANGE = 4
    QUEUE_FULL = 5
    BAD_ARG = 6
    JUICER_NOT_READY = 7
    REVS_UNKNOWN = 8
    CODE_REFUSED = 9


class LightPattern(IntEnum):
    OFF = 0
    GREEN_SLOW = 1
    AMBER_IDLE = 2
    RED_FAST = 3


# Host -> MCU
@dataclass(frozen=True)
class Hello:
    pass


@dataclass(frozen=True)
class Session:
    open: bool
    revs: int = 0


@dataclass(frozen=True)
class Heartbeat:
    pass


@dataclass(frozen=True)
class Code:
    word: int


@dataclass(frozen=True)
class Dose:
    k: int


# MCU -> host
@dataclass(frozen=True)
class HelloAck:
    proto: int
    fw: int
    board_rev: int


@dataclass(frozen=True)
class Ack:
    seq: int
    t_mcu_us: int


@dataclass(frozen=True)
class Nack:
    seq: int
    reason: NackReason


@dataclass(frozen=True)
class Scale:
    index: int
    ch0: int
    ch1: int
    status: int


@dataclass(frozen=True)
class State:
    armed: bool
    session: bool
    hb_ok: bool
    recorder_ok: bool
    witness_fault: bool
    juicer_ready: bool
    witness_anomaly: bool
    light: LightPattern
    owed: int
    witnessed: int
    unwitnessed: int
    last_witness_us: int


Msg = (Hello | Session | Heartbeat | Code | Dose | HelloAck | Ack | Nack
       | Scale | State)

DECODE_ERROR_KINDS = ("cobs", "crc", "short", "bad_version", "unknown_type",
                      "bad_length", "bad_arg")


@dataclass(frozen=True)
class DecodeError:
    """Why a frame did not decode. `seq` and `type` are the header's, set
    only when the CRC passed (bad_version and later); None before that,
    because a header that failed its CRC cannot be trusted."""
    kind: str
    detail: str = ""
    seq: int | None = None
    type: int | None = None


T_HELLO, T_SESSION, T_HEARTBEAT, T_CODE, T_DOSE = 0x01, 0x02, 0x03, 0x04, 0x05
T_ACK, T_HELLO_ACK, T_SCALE, T_STATE, T_NACK = 0x80, 0x81, 0x82, 0x83, 0x8F

_HEADER = struct.Struct("<BBH")
_MIN_INNER = _HEADER.size + 2  # header + crc, empty payload
_STATE_FLAGS = ("armed", "session", "hb_ok", "recorder_ok", "witness_fault",
                "juicer_ready", "witness_anomaly")


def crc16_ccitt_false(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def _cobs_encode(data: bytes) -> bytes:
    out = bytearray()
    block = bytearray()
    for b in data:
        if b == 0:
            out.append(len(block) + 1)
            out += block
            block.clear()
        else:
            block.append(b)
            if len(block) == 254:
                out.append(0xFF)
                out += block
                block.clear()
    out.append(len(block) + 1)
    out += block
    return bytes(out)


def _cobs_decode(data: bytes) -> bytes | None:
    out = bytearray()
    i = 0
    n = len(data)
    while i < n:
        code = data[i]
        if code == 0 or i + code > n:
            return None
        out += data[i + 1:i + code]
        i += code
        if code != 0xFF and i < n:
            out.append(0)
    return bytes(out)


def _u(value: int, bits: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < (1 << bits):
        raise ValueError(f"{name}={value!r} does not fit u{bits}")
    return value


def _i32(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not -(1 << 31) <= value < (1 << 31):
        raise ValueError(f"{name}={value!r} does not fit i32")
    return value


def _pack(msg: Msg) -> tuple[int, bytes]:
    if isinstance(msg, Hello):
        return T_HELLO, b""
    if isinstance(msg, Session):
        return T_SESSION, bytes([1 if msg.open else 0, _u(msg.revs, 8, "revs")])
    if isinstance(msg, Heartbeat):
        return T_HEARTBEAT, b""
    if isinstance(msg, Code):
        return T_CODE, struct.pack("<H", _u(msg.word, 16, "word"))
    if isinstance(msg, Dose):
        if not (isinstance(msg.k, int) and 1 <= msg.k <= 15):
            raise ValueError(f"Dose k={msg.k!r} outside 1..15")
        return T_DOSE, bytes([msg.k])
    if isinstance(msg, HelloAck):
        return T_HELLO_ACK, struct.pack(
            "<BIB", _u(msg.proto, 8, "proto"), _u(msg.fw, 32, "fw"),
            _u(msg.board_rev, 8, "board_rev"))
    if isinstance(msg, Ack):
        return T_ACK, struct.pack("<HQ", _u(msg.seq, 16, "seq"),
                                  _u(msg.t_mcu_us, 64, "t_mcu_us"))
    if isinstance(msg, Nack):
        return T_NACK, struct.pack("<HB", _u(msg.seq, 16, "seq"),
                                   NackReason(msg.reason))
    if isinstance(msg, Scale):
        return T_SCALE, struct.pack(
            "<IiiB", _u(msg.index, 32, "index"), _i32(msg.ch0, "ch0"),
            _i32(msg.ch1, "ch1"), _u(msg.status, 8, "status"))
    if isinstance(msg, State):
        flags = 0
        for bit, name in enumerate(_STATE_FLAGS):
            if getattr(msg, name):
                flags |= 1 << bit
        return T_STATE, struct.pack(
            "<BBBIHQ", flags, LightPattern(msg.light), _u(msg.owed, 8, "owed"),
            _u(msg.witnessed, 32, "witnessed"), _u(msg.unwitnessed, 16, "unwitnessed"),
            _u(msg.last_witness_us, 64, "last_witness_us"))
    raise ValueError(f"not a message: {msg!r}")


def encode(msg: Msg, seq: int) -> bytes:
    """Frame `msg` with sequence number `seq`. Raises ValueError on a field
    that does not fit its wire type (including Dose k outside 1..15)."""
    _u(seq, 16, "seq")
    typ, payload = _pack(msg)
    body = _HEADER.pack(PROTOCOL_VERSION, typ, seq) + payload
    return _cobs_encode(body + struct.pack("<H", crc16_ccitt_false(body))) + b"\x00"


# type -> (payload struct or None for empty, builder(fields) -> Msg | DecodeError)
def _bad_arg(what: str) -> DecodeError:
    return DecodeError("bad_arg", what)


def _build_session(f):
    return Session(bool(f[0]), f[1]) if f[0] in (0, 1) else _bad_arg(f"session byte {f[0]}")


def _build_dose(f):
    return Dose(f[0]) if 1 <= f[0] <= 15 else _bad_arg(f"dose k {f[0]}")


def _build_nack(f):
    try:
        return Nack(f[0], NackReason(f[1]))
    except ValueError:
        return _bad_arg(f"nack reason {f[1]}")


def _build_state(f):
    flags, light, owed, witnessed, unwitnessed, last_witness_us = f
    if flags & ~0x7F:
        return _bad_arg(f"state flags {flags:#04x}")
    try:
        pattern = LightPattern(light)
    except ValueError:
        return _bad_arg(f"light pattern {light}")
    return State(*(bool(flags >> i & 1) for i in range(7)), pattern, owed, witnessed,
                 unwitnessed, last_witness_us)


_TABLE = {
    T_HELLO: (struct.Struct("<"), lambda f: Hello()),
    T_SESSION: (struct.Struct("<BB"), _build_session),
    T_HEARTBEAT: (struct.Struct("<"), lambda f: Heartbeat()),
    T_CODE: (struct.Struct("<H"), lambda f: Code(f[0])),
    T_DOSE: (struct.Struct("<B"), _build_dose),
    T_HELLO_ACK: (struct.Struct("<BIB"), lambda f: HelloAck(*f)),
    T_ACK: (struct.Struct("<HQ"), lambda f: Ack(*f)),
    T_NACK: (struct.Struct("<HB"), _build_nack),
    T_SCALE: (struct.Struct("<IiiB"), lambda f: Scale(*f)),
    T_STATE: (struct.Struct("<BBBIHQ"), _build_state),
}


def decode(frame: bytes) -> Msg | DecodeError:
    """Decode one frame, discarding its seq. Never raises."""
    result = decode_frame(frame)
    return result if isinstance(result, DecodeError) else result[1]


def decode_frame(frame: bytes) -> tuple[int, Msg] | DecodeError:
    """Decode one frame (COBS-encoded, 0x00-terminated) to (seq, msg).
    Never raises."""
    frame = bytes(frame)
    if not frame or frame[-1] != 0 or 0 in frame[:-1]:
        if frame == b"\x00":
            return DecodeError("short", "empty frame")
        return DecodeError("cobs", "missing terminator or interior zero")
    inner = _cobs_decode(frame[:-1])
    if inner is None:
        return DecodeError("cobs", "invalid COBS block")
    if len(inner) < _MIN_INNER:
        return DecodeError("short", f"{len(inner)} bytes")
    body, (crc,) = inner[:-2], struct.unpack("<H", inner[-2:])
    if crc16_ccitt_false(body) != crc:
        return DecodeError("crc")
    ver, typ, seq = _HEADER.unpack_from(body)
    if ver != PROTOCOL_VERSION:
        return DecodeError("bad_version", f"version {ver}", seq, typ)
    entry = _TABLE.get(typ)
    if entry is None:
        return DecodeError("unknown_type", f"type {typ:#04x}", seq, typ)
    layout, build = entry
    payload = body[_HEADER.size:]
    if len(payload) != layout.size:
        return DecodeError(
            "bad_length", f"type {typ:#04x}: {len(payload)} bytes, want {layout.size}",
            seq, typ)
    msg = build(layout.unpack(payload))
    if isinstance(msg, DecodeError):
        return DecodeError(msg.kind, msg.detail, seq, typ)
    return seq, msg
