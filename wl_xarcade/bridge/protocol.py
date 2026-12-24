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

PROTOCOL_VERSION = 4


class NackReason(IntEnum):
    BAD_VERSION = 1
    NOT_OPEN = 2
    NOT_ARMED = 3
    K_RANGE = 4
    BAD_ARG = 6
    JUICER_NOT_READY = 7
    CODE_REFUSED = 9
    BUSY = 10                       # a reward is running
    MINUTE_LIMIT = 11
    REPEATED = 12                   # this reward's number was used before
    WRONG_REWARD = 13               # not the reward that latched the anomaly
    # 5 (QUEUE_FULL) and 8 (REVS_UNKNOWN) were earlier versions'. Never use them again.


class RewardEnd(IntEnum):
    NONE = 0                        # no reward yet since the board started
    DONE = 1
    NOT_CONFIRMED = 2               # a dose is missing, and the light is on
    WENT_DARK = 3                   # a dose is missing, and it is dark
    CLOSED = 4                      # the host closed the session
    NO_HEARTBEAT = 5
    PORT_CLOSED = 6
    STOPPED = 7                     # by Stop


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


@dataclass(frozen=True)
class Heartbeat:
    pass


@dataclass(frozen=True)
class Code:
    word: int


@dataclass(frozen=True)
class Dose:
    reward: int
    k: int


@dataclass(frozen=True)
class Stop:
    pass


@dataclass(frozen=True)
class ClearAnomaly:
    reward: int


# MCU -> host
@dataclass(frozen=True)
class HelloAck:
    proto: int
    fw: int
    board_rev: int
    most_doses: int
    most_a_minute: int
    boot: int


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
    unsent: int
    witnessed: int
    unwitnessed: int
    last_witness_us: int


@dataclass(frozen=True)
class Reward:
    """How a reward ended. Final: no more doses of it can come."""
    boot: int
    reward: int
    asked: int
    sent: int
    confirmed: int
    end: RewardEnd
    odd_darks: int
    odd_lights: int
    ready: bool
    first_sent_us: int
    last_confirmed_us: int


Msg = (Hello | Session | Heartbeat | Code | Dose | Stop | ClearAnomaly | HelloAck
       | Ack | Nack | Scale | State | Reward)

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
T_STOP, T_CLEAR_ANOMALY = 0x06, 0x07
T_ACK, T_HELLO_ACK, T_SCALE, T_STATE, T_REWARD, T_NACK = (
    0x80, 0x81, 0x82, 0x83, 0x84, 0x8F)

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
        return T_SESSION, bytes([1 if msg.open else 0])
    if isinstance(msg, Heartbeat):
        return T_HEARTBEAT, b""
    if isinstance(msg, Code):
        return T_CODE, struct.pack("<H", _u(msg.word, 16, "word"))
    if isinstance(msg, Dose):
        if _u(msg.k, 8, "k") == 0:
            raise ValueError("Dose k=0")
        return T_DOSE, struct.pack("<IB", _u(msg.reward, 32, "reward"), msg.k)
    if isinstance(msg, Stop):
        return T_STOP, b""
    if isinstance(msg, ClearAnomaly):
        return T_CLEAR_ANOMALY, struct.pack("<I", _u(msg.reward, 32, "reward"))
    if isinstance(msg, HelloAck):
        return T_HELLO_ACK, struct.pack(
            "<BIBBHI", _u(msg.proto, 8, "proto"), _u(msg.fw, 32, "fw"),
            _u(msg.board_rev, 8, "board_rev"), _u(msg.most_doses, 8, "most_doses"),
            _u(msg.most_a_minute, 16, "most_a_minute"), _u(msg.boot, 32, "boot"))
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
            "<BBBBIHQ", flags, LightPattern(msg.light), _u(msg.owed, 8, "owed"),
            _u(msg.unsent, 8, "unsent"), _u(msg.witnessed, 32, "witnessed"), _u(msg.unwitnessed, 16, "unwitnessed"),
            _u(msg.last_witness_us, 64, "last_witness_us"))
    if isinstance(msg, Reward):
        return T_REWARD, struct.pack(
            "<IIBBBBBBBQQ", _u(msg.boot, 32, "boot"), _u(msg.reward, 32, "reward"),
            _u(msg.asked, 8, "asked"), _u(msg.sent, 8, "sent"),
            _u(msg.confirmed, 8, "confirmed"), RewardEnd(msg.end),
            _u(msg.odd_darks, 8, "odd_darks"), _u(msg.odd_lights, 8, "odd_lights"),
            1 if msg.ready else 0, _u(msg.first_sent_us, 64, "first_sent_us"),
            _u(msg.last_confirmed_us, 64, "last_confirmed_us"))
    raise ValueError(f"not a message: {msg!r}")


def encode(msg: Msg, seq: int) -> bytes:
    """Frame `msg` with sequence number `seq`. Raises ValueError on a field
    that does not fit its wire type (including Dose k=0)."""
    _u(seq, 16, "seq")
    typ, payload = _pack(msg)
    body = _HEADER.pack(PROTOCOL_VERSION, typ, seq) + payload
    return _cobs_encode(body + struct.pack("<H", crc16_ccitt_false(body))) + b"\x00"


# type -> (payload struct or None for empty, builder(fields) -> Msg | DecodeError)
def _bad_arg(what: str) -> DecodeError:
    return DecodeError("bad_arg", what)


def _build_session(f):
    return Session(bool(f[0])) if f[0] in (0, 1) else _bad_arg(f"session byte {f[0]}")


def _build_dose(f):
    return Dose(*f) if f[1] else _bad_arg("dose k 0")


def _build_nack(f):
    try:
        return Nack(f[0], NackReason(f[1]))
    except ValueError:
        return _bad_arg(f"nack reason {f[1]}")


def _build_reward(f):
    *counts, end, odd_darks, odd_lights, ready, first, last = f
    if ready > 1:
        return _bad_arg(f"reward ready {ready}")
    try:
        return Reward(*counts, RewardEnd(end), odd_darks, odd_lights, bool(ready), first, last)
    except ValueError:
        return _bad_arg(f"reward end {end}")


def _build_state(f):
    flags, light, owed, unsent, witnessed, unwitnessed, last_witness_us = f
    if flags & ~0x7F:
        return _bad_arg(f"state flags {flags:#04x}")
    try:
        pattern = LightPattern(light)
    except ValueError:
        return _bad_arg(f"light pattern {light}")
    return State(*(bool(flags >> i & 1) for i in range(7)), pattern, owed, unsent,
                 witnessed, unwitnessed, last_witness_us)


_TABLE = {
    T_HELLO: (struct.Struct("<"), lambda f: Hello()),
    T_SESSION: (struct.Struct("<B"), _build_session),
    T_HEARTBEAT: (struct.Struct("<"), lambda f: Heartbeat()),
    T_CODE: (struct.Struct("<H"), lambda f: Code(f[0])),
    T_DOSE: (struct.Struct("<IB"), _build_dose),
    T_STOP: (struct.Struct("<"), lambda f: Stop()),
    T_CLEAR_ANOMALY: (struct.Struct("<I"), lambda f: ClearAnomaly(f[0])),
    T_HELLO_ACK: (struct.Struct("<BIBBHI"), lambda f: HelloAck(*f)),
    T_ACK: (struct.Struct("<HQ"), lambda f: Ack(*f)),
    T_NACK: (struct.Struct("<HB"), _build_nack),
    T_SCALE: (struct.Struct("<IiiB"), lambda f: Scale(*f)),
    T_STATE: (struct.Struct("<BBBBIHQ"), _build_state),
    T_REWARD: (struct.Struct("<IIBBBBBBBQQ"), _build_reward),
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
