"""Conformance vectors for the bridge, written as JSON for implementations
that do not import this package (wl-xcon's DIO Hardware form, the C core).

    python -m wl_xarcade.bridge.vectors --protocol
    python -m wl_xarcade.bridge.vectors --policy

write docs/bridge-vectors/protocol-v4.json (the codec) and policy-v4.json
(the policy tick's scenarios). The output is deterministic: fixed inputs,
fixed random seeds, sorted keys. Re-running it on an unchanged codec and
policy reproduces the files byte for byte, and tests hold them to that.

The paths follow PROTOCOL_VERSION. The files of versions 1 to 3 are frozen:
nothing here writes them, and a test pins their hashes.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import random
import struct
from pathlib import Path

from . import policy
from .policy import TICK_US, BridgeState, Inputs, Outputs, tick
from . import witness
from .fast_pump import FastPump
from .protocol import (
    PROTOCOL_VERSION, Ack, ClearAnomaly, Code, DecodeError, Dose, Heartbeat, Hello,
    HelloAck, LightPattern, Msg, Nack, NackReason, Reward, RewardEnd, Scale, Session,
    State, Stop,
    _cobs_decode, _cobs_encode, crc16_ccitt_false, decode, decode_frame,
    encode,
)

ROOT = Path(__file__).resolve().parents[2]
PROTOCOL_PATH = ROOT / "docs" / "bridge-vectors" / f"protocol-v{PROTOCOL_VERSION}.json"
POLICY_PATH = ROOT / "docs" / "bridge-vectors" / f"policy-v{PROTOCOL_VERSION}.json"
SEED = 20261206
POLICY_SEED = 20261207

_TYPES = {cls.__name__: cls for cls in
          (Hello, Session, Heartbeat, Code, Dose, Stop, ClearAnomaly, HelloAck, Ack, Nack,
           Scale, State, Reward)}
_ENUMS = {"reason": NackReason, "light": LightPattern, "end": RewardEnd}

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
        (Dose(1, 1), 8),
        (Dose(U32_MAX, 255), 9),
        (Dose(0, 137), 10),
        (Stop(), 11),
        (ClearAnomaly(1), 12),
        (ClearAnomaly(U32_MAX), 13),
        (HelloAck(4, 0, 0, 0, 0, 0), 0),
        (HelloAck(4, U32_MAX, 0xFF, 0xFF, 0xFFFF, U32_MAX), 1),
        (HelloAck(4, 0x00010000, 1, 137, 275, 0x12345678), 2),
        (Ack(0, 0), 3),
        (Ack(0xFFFF, U64_MAX), 4),
        (Ack(9, 1_234_567), 5),
        *[(Nack(0x0102, r), 6 + i) for i, r in enumerate(NackReason)],
        (Scale(0, 0, 0, 0), 12),
        (Scale(U32_MAX, I32_MIN, I32_MAX, 0x07), 13),
        (Scale(1, I32_MAX, I32_MIN, 0x01), 14),
        (Scale(2, -1, 1, 0x02), 15),
        (Scale(3, 0x7FFFFF, -0x800000, 0x04), 16),
        *[(State(i % 2 == 0, i % 3 == 0, True, i != 2, i == 3, i % 2 == 1, i == 2, p,
                 i, 10 * i, 1000 * i, i, 1_000_000 * i), 17 + i)
          for i, p in enumerate(LightPattern)],
        (State(False, False, False, False, False, False, False, LightPattern.OFF,
               0, 0, 0, 0, 0), 21),
        (State(True, True, True, True, True, True, True, LightPattern.RED_FAST,
               0xFF, 0xFF, U32_MAX, 0xFFFF, U64_MAX), 0xFFFF),
        (State(True, True, True, True, False, True, False, LightPattern.GREEN_SLOW,
               2, 135, 0, 0xFFFF, (1 << 32) + 1), 26),
        *[(Reward(0x12345678, 100 + e, 137, 12 + e, 10 + e, e, e, 2 * e, e % 2 == 1,
                  5_000_000_000 + e, 5_000_700_000 + e), 30 + e) for e in RewardEnd],
        (Reward(0, 0, 0, 0, 0, RewardEnd.NONE, 0, 0, False, 0, 0), 40),
        (Reward(U32_MAX, U32_MAX, 0xFF, 0xFF, 0xFF, RewardEnd.STOPPED, 0xFF, 0xFF, True,
                U64_MAX, U64_MAX), 41),
    ]
    rng = random.Random(SEED)
    seeded: list[tuple[Msg, int]] = []
    for _ in range(20):
        kind = rng.randrange(5)
        if kind == 0:
            m = Code(rng.randrange(1 << 16))
        elif kind == 1:
            m = Dose(rng.randrange(1 << 32), rng.randrange(1, 256))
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
    dose1 = encode(Dose(1, 1), seq=1)
    return [
        (dose1[:-1], "cobs", "no 0x00 terminator"),
        (dose1[:2] + b"\x00" + dose1[2:], "cobs", "a 0x00 inside the frame"),
        (bytes([0x05, 0x01]) + b"\x00", "cobs", "COBS code byte runs past the end of the frame"),
        (b"\x00", "short", "empty frame: the terminator alone"),
        (_cobs_encode(b"\x01\x05\x01\x00\x00") + b"\x00", "short",
         "5 inner bytes; the minimum is 6 (4 header + 2 CRC)"),
        (_flip_inner(dose1, 4), "crc", "Dose(1, 1) with one payload bit flipped"),
        (_raw(4, 0x05, 1, b"\x01\x00\x00\x00\x01", crc_xor=0x8000), "crc", "Dose(1, 1) with one CRC bit flipped"),
        (_raw(0, 0x03, 1, b""), "bad_version", "version byte 0"),
        (_raw(1, 0x05, 1, b"\x01"), "bad_version", "version byte 1, protocol 1"),
        (_raw(2, 0x05, 1, b"\x01"), "bad_version", "version byte 2, protocol 2"),
        (_raw(3, 0x05, 1, b"\x01"), "bad_version", "version byte 3, protocol 3"),
        (_raw(4, 0x00, 1, b""), "unknown_type", "type 0x00 is not assigned"),
        (_raw(4, 0x08, 1, b""), "unknown_type", "type 0x08 is not assigned"),
        (_raw(4, 0x85, 1, b""), "unknown_type", "type 0x85 is not assigned"),
        (_raw(4, 0x01, 1, b"\x00"), "bad_length", "Hello with a 1-byte payload; Hello has none"),
        (_raw(4, 0x05, 1, b""), "bad_length", "Dose with no payload; Dose has 5 bytes"),
        (_raw(4, 0x05, 1, b"\x01"), "bad_length", "Dose with the 1-byte protocol 3 payload; Dose has 5"),
        (_raw(4, 0x02, 1, b"\x01\x01"), "bad_length", "Session with the 2-byte protocol 3 payload; Session has 1"),
        (_raw(4, 0x06, 1, b"\x00"), "bad_length", "Stop with a 1-byte payload; Stop has none"),
        (_raw(4, 0x07, 1, b""), "bad_length", "ClearAnomaly with no payload; it has 4 bytes"),
        (_raw(4, 0x83, 1, bytes(17)), "bad_length", "State with the 17-byte protocol 3 payload; State has 18"),
        (_raw(4, 0x82, 1, bytes(12)), "bad_length", "Scale with 12 payload bytes; Scale has 13"),
        (_raw(4, 0x05, 1, b"\x01\x00\x00\x00\x00"), "bad_arg", "Dose k = 0; k is 1..255 on the wire"),
        (_raw(4, 0x02, 1, b"\x02"), "bad_arg", "Session open byte 2; open is 0 or 1"),
        (_raw(4, 0x8F, 1, b"\x01\x00\x00"), "bad_arg", "Nack reason 0 is not assigned"),
        (_raw(4, 0x8F, 1, b"\x01\x00\x05"), "bad_arg", "Nack reason 5 was protocol 3's; it is not used again"),
        (_raw(4, 0x8F, 1, b"\x01\x00\x08"), "bad_arg", "Nack reason 8 was protocol 3's; it is not used again"),
        (_raw(4, 0x84, 1, bytes(11) + b"\x08" + bytes(19)), "bad_arg", "Reward end 8 is not assigned"),
        (_raw(4, 0x84, 1, bytes(14) + b"\x02" + bytes(16)), "bad_arg", "Reward ready 2; ready is 0 or 1"),
        (_raw(4, 0x83, 1, bytes([0x80, 0x01]) + bytes(16)), "bad_arg", "State flag bit 7 set; bit 7 is 0"),
        (_raw(4, 0x83, 1, bytes([0x00, 0x04]) + bytes(16)), "bad_arg", "State light 4 is not assigned"),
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
        "generated_by": "python -m wl_xarcade.bridge.vectors --protocol",
        "note": "docs/wl-xcon-interface-note.md",
        "valid": valid,
        "invalid": invalid,
    }


def render(data: dict) -> str:
    return json.dumps(data, indent=1, sort_keys=True) + "\n"


# --- Policy scenarios ---------------------------------------------------------
#
# A scenario is a run of the tick from BridgeState.reset(), one tick per
# TICK_US. Its inputs are scripted, and its outputs are the oracle's.

POLICY_FORMAT = (
    "Each scenario runs `ticks` ticks of `tick_us` from BridgeState.reset(). Tick i has "
    "now_us = (i - r) * tick_us, where r is the index of the last input record with "
    "\"reset\": true (an MCU reset: the state returns to reset() and the clock restarts), "
    "or 0. `inputs` lists only the ticks where something happens: \"rx\" is the host frame "
    "the tick receives, as {\"seq\", \"msg\"} or {\"error\": {\"kind\", \"seq\", \"type\"}} "
    "(seq and type are null unless the CRC passed), with its wire bytes in \"frame_hex\"; "
    "\"barcode_edge\", \"adc_drdy\", \"port_closed\" (the host's port closed since the last tick; "
    "a frame on that tick is of its next opening) and \"code_refused\" (the output stage refused "
    "the word that the last tick handed over) are true on that tick only; \"witness_high\" is a level "
    "that holds until the next record that sets it (it starts false). Unlisted ticks have no "
    "frame and no edges. `outputs` is run-length coded: a record holds every output field "
    "for its tick and for each following tick up to the next record. Records start at "
    "tick 0. \"tx\" holds the frames the tick sends, in order; \"light\" is a LightPattern "
    "name; \"scale_index\" is the index of the sample whose ADC_DRDY edge the tick counted.")

_TICK_FIELDS = ("tx", "code_word", "strobe", "dose_mcu", "dose_oe", "adc_run", "light",
                "scale_index")


# The light is on from t=0 (a vector's witness_high starts false). T0 is the first
# tick at which a bridge accepts a Dose after a reset, and LIT the wait for it.
T0 = policy.AFTER_RESET_US
LIT = ("wait", T0)
OPEN, CLOSE = Session(True), Session(False)
HB = 250_000                        # the heartbeat period of scripts that need one


def _dark(start: int, length: int) -> list[tuple[int, bool]]:
    """A script fragment of the light: dark from `start` for `length`, then lit."""
    return [(start, True), (start + length, False)]


@dataclasses.dataclass
class _Scenario:
    name: str
    why: str
    ticks: int
    frames: dict[int, bytes]
    witness: dict[int, bool]
    barcode: set[int]
    drdy: set[int]
    resets: set[int]
    closed: set[int] = dataclasses.field(default_factory=set)
    refused: set[int] = dataclasses.field(default_factory=set)


def _every(period: int | None, start: int, end: int) -> list[int]:
    return [] if not period else list(range(start, end, period))


def _scenario(name: str, why: str, end_us: int, script=(), *, at=(), hb_every=None,
              hb_from=None, hb_until=None, barcode_every=1_000_000, barcode_until=None,
              drdy_every=None, witness=()) -> _Scenario:
    """`script` items go one per tick from t=0: a Msg, raw frame bytes,
    ("wait", us), ("reset",), or ("closed",) and ("refused",): the port closed,
    or the last tick's word was refused, each with a Msg after it if the tick
    has one too. `at` is [(t_us, item)] at fixed times, put
    on the next free tick. Heartbeats go every `hb_every` from `hb_from`
    (default: one period in) to `hb_until`, each on the next free tick.
    Host frames are numbered seq 1, 2, ... in time order."""
    end_tick = end_us // TICK_US
    items: dict[int, object] = {}

    def place(t_us: int, item) -> None:
        i = t_us // TICK_US
        while i in items:
            i += 1
        if i < end_tick:
            items[i] = item

    t = 0
    for item in script:
        if isinstance(item, tuple) and item[0] == "wait":
            t += item[1]
            continue
        place(t, item)
        t += TICK_US
    for t_us, item in at:
        place(t_us, item)
    if hb_every:
        start = hb_every if hb_from is None else hb_from
        for t_us in _every(hb_every, start, min(end_us, hb_until or end_us)):
            place(t_us, Heartbeat())
    frames, resets, seq = {}, set(), 0
    told: dict[str, set[int]] = {"closed": set(), "refused": set()}
    for i in sorted(items):
        item = items[i]
        if isinstance(item, tuple) and item[0] in told:
            told[item[0]].add(i)
            if len(item) == 1:
                continue
            item = item[1]
        if isinstance(item, tuple) and item[0] == "reset":
            resets.add(i)
        elif isinstance(item, bytes):
            frames[i] = item
        else:
            seq = seq % 0xFFFF + 1
            frames[i] = encode(item, seq=seq)
    barcode = {t // TICK_US for t in _every(barcode_every, 0, min(end_us, barcode_until
                                                                  or end_us))}
    drdy = {t // TICK_US for t in _every(drdy_every, 0, end_us)}
    return _Scenario(name, why, end_tick, frames, {t // TICK_US: v for t, v in witness},
                     barcode, drdy, resets, told["closed"], told["refused"])


def _rx_json(rx) -> dict:
    if isinstance(rx, DecodeError):
        return {"error": {"kind": rx.kind, "seq": rx.seq, "type": rx.type}}
    seq, msg = rx
    return {"seq": seq, "msg": msg_to_json(msg)}


def _outputs_json(o: Outputs) -> dict:
    out = {f: getattr(o, f) for f in _TICK_FIELDS}
    out["tx"] = [msg_to_json(m) for m in o.tx]
    out["light"] = o.light.name
    return out


def _play(sc: _Scenario) -> dict:
    s, base, level = BridgeState.reset(), 0, False
    inputs, outputs, prev = [], [], None
    for i in range(sc.ticks):
        rec: dict = {}
        if i in sc.resets:
            s, base = BridgeState.reset(), i
            rec["reset"] = True
        if i in sc.witness and sc.witness[i] != level:
            level = sc.witness[i]
            rec["witness_high"] = level
        rx = None
        if i in sc.frames:
            rx = decode_frame(sc.frames[i])
            rec["frame_hex"] = sc.frames[i].hex()
            rec["rx"] = _rx_json(rx)
        edge, drdy = i in sc.barcode, i in sc.drdy
        if edge:
            rec["barcode_edge"] = True
        if drdy:
            rec["adc_drdy"] = True
        if i in sc.closed:
            rec["port_closed"] = True
        if i in sc.refused:
            rec["code_refused"] = True
        if rec:
            inputs.append({"i": i, **rec})
        s, o = tick(s, Inputs((i - base) * TICK_US, rx, level, edge, drdy, i in sc.closed,
                              i in sc.refused))
        out = _outputs_json(o)
        if out != prev:
            outputs.append({"i": i, **out})
            prev = out
    return {"name": sc.name, "why": sc.why, "tick_us": TICK_US, "ticks": sc.ticks,
            "inputs": inputs, "outputs": outputs}


def _fixed_scenarios() -> list[_Scenario]:
    # The protocol file's pre-CRC failures, then post-CRC failures, each with
    # its own seq so the Nack visibly carries the frame's.
    malformed = [f for f, kind, _ in _invalid_frames() if kind in ("cobs", "short", "crc")] + [
        _raw(0, 0x03, 101, b""), _raw(3, 0x05, 102, b"\x01"),
        _raw(4, 0x00, 103, b""), _raw(4, 0x85, 104, b""),
        _raw(4, 0x01, 105, b"\x00"), _raw(4, 0x05, 106, b""),
        _raw(4, 0x05, 107, bytes(5)), _raw(4, 0x02, 108, b"\x02"),
        _raw(4, 0x83, 109, bytes([0x80, 0x01]) + bytes(16)),
        encode(Ack(1, 2), seq=111),
        encode(State(True, True, True, True, False, False, False, LightPattern.GREEN_SLOW,
                     0, 0, 0, 0, 0), seq=112),
        encode(Scale(0, 0, 0, 0), seq=113), encode(HelloAck(4, 0, 1, 137, 275, 0), seq=114),
        encode(Nack(1, NackReason.BAD_ARG), seq=115),
        encode(Reward(0, 1, 1, 1, 1, RewardEnd.DONE, 0, 0, True, 1, 2), seq=116)]
    ready = [LIT, OPEN, Heartbeat()]
    return [
        # --- The link, the session, the lights: as in protocol 3.
        _scenario("reset-state-is-disarmed",
                  "Power-up is closed and disarmed, the dose line LOW, the ADC stopped; State goes "
                  "out on the first tick and at 1 Hz; the light is red until a heartbeat arrives.",
                  2_100_000, barcode_every=None),
        _scenario("dose-refused-when-closed", "A Dose with no session is Nack(NOT_OPEN).",
                  1_000, [Dose(1, 1), Dose(2, 137)]),
        _scenario("fresh-open-required-after-loss",
                  "After heartbeat loss a heartbeat does not re-arm; a close and an open do, "
                  "and the scale index restarts at 0.",
                  T0 + 1_400_000, [*ready, ("wait", 1_100_000), Heartbeat(), Dose(1, 1), OPEN,
                                   CLOSE, OPEN, Heartbeat(), Dose(1, 1)], drdy_every=100_000),
        _scenario("back-to-back-codes",
                  "Codes on consecutive ticks are handed one per tick, in order, each Acked on the "
                  "tick after it is handed; a Code is not gated on the session.",
                  2_000, [Code(1), Code(2), Code(3), OPEN, Code(0), Code(0xFFFF), Hello(),
                          Code(0x8001)]),
        _scenario("adc-starts-on-open-stops-on-close",
                  "The ADC runs from the open to the close; an ADC_DRDY edge on the open's own "
                  "tick is not sample 0; edges while stopped are not counted.",
                  30_000, [("wait", 2_000), OPEN, ("wait", 10_000), CLOSE], drdy_every=1_000),
        _scenario("adc-restart-refused-while-open",
                  "A second open is Nack(BAD_ARG) and the sample index carries on.",
                  12_000, [OPEN, ("wait", 4_000), OPEN], drdy_every=1_000),
        _scenario("adc-index-restarts-at-each-open",
                  "Each open starts a new run of sample indices at 0.",
                  20_000, [OPEN, ("wait", 5_000), CLOSE, ("wait", 5_000), OPEN], drdy_every=1_000),
        _scenario("hello-is-followed-by-the-last-reward-and-a-state",
                  "A HelloAck is followed by the last Reward, number 0 if there was none since the "
                  "board started, and by a State, though nothing changed.",
                  5_000, [Hello(), CLOSE, OPEN, ("wait", 2_000), Hello(), CLOSE, CLOSE]),
        _scenario("malformed-frames",
                  "While armed: cobs, short and crc failures get no answer; bad_version is "
                  "Nack(BAD_VERSION); Dose k 0 is Nack(K_RANGE); every other error after the CRC, "
                  "and a board-to-host type, is Nack(BAD_ARG). None moves the dose line.",
                  20_000, [OPEN, Heartbeat(), *malformed], hb_every=HB),
        _scenario("open-without-heartbeat-latches-loss",
                  "An open whose first heartbeat does not come within 1 s is disarmed for good.",
                  1_300_000, [Heartbeat(), OPEN, ("wait", 1_050_000), Heartbeat(), Dose(1, 1)],
                  hb_every=HB, hb_from=1_100_000),
        _scenario("hb-lost-before-first-arm",
                  "A Heartbeat, an open 0.9 s later, then silence: at 1 s hb_ok goes false and the "
                  "loss latches with it, until a close and an open.",
                  1_600_000, [Heartbeat(), ("wait", 899_900), OPEN, ("wait", 599_900), Heartbeat(),
                              Dose(1, 1), CLOSE, OPEN, Heartbeat()]),
        _scenario("light-host-silent-red-even-idle",
                  "Heartbeat silence is red while idle; heartbeats make it amber; a session that "
                  "lost its heartbeat is red, and green only after a close and an open.",
                  4_000_000, [("wait", 500_000), Heartbeat(), ("wait", 1_200_000), Heartbeat(),
                              OPEN, Heartbeat()],
                  at=[(3_000_000, Heartbeat()), (3_200_000, CLOSE), (3_200_100, OPEN),
                      (3_200_200, Heartbeat())]),
        _scenario("light-recorder-silent",
                  "No barcode edge within 2.5 s is red, idle or in an armed session.",
                  6_000_000, [Heartbeat()], hb_every=HB, barcode_until=1_000_001,
                  at=[(5_000_000, OPEN)]),
        _scenario("a-long-dark-is-shown-while-it-lasts",
                  "Dark for 500 ms or more is witness_fault, red only in a session. It does not "
                  "latch, and a Dose is taken once the light has been on for 200 ms.",
                  4_500_000, [Heartbeat()], hb_every=HB,
                  at=[(1_000_000, OPEN), (4_100_000, Dose(1, 1)), (4_201_000, Dose(1, 1))],
                  witness=_dark(500_000, 700_000) + _dark(1_500_000, 2_500_000)),
        _scenario("state-on-change-and-1hz",
                  "State goes out on every change and at 1 Hz otherwise.",
                  3_500_000, [Heartbeat(), OPEN, Heartbeat()], hb_every=HB,
                  at=[(1_500_000, CLOSE), (1_500_100, Code(7))]),
        _scenario("port-closes-on-the-tick-of-the-next-openings-frame",
                  "R112: the closing comes before the tick's frame, which is the next opening's: an "
                  "open on that tick is Acked, and is not the old session, so nothing is armed.",
                  T0 + 100_000, [*ready, ("wait", 20_000), ("closed", OPEN)]),
        _scenario("port-closes-before-a-codes-answer",
                  "R112: a Code is handed over and the port closes on the next tick. Its answer is "
                  "forgotten, so the next opening never reads it.",
                  2_000, [OPEN, Code(7), ("closed",), Hello()]),
        _scenario("port-closes-after-a-lost-heartbeat",
                  "R112: the loss ends with its session, and after a new open a Heartbeat arms.",
                  1_400_000, [OPEN, Heartbeat(), ("wait", 1_200_000), ("closed",), Hello(), CLOSE,
                              OPEN, Heartbeat()]),
        _scenario("a-refused-code-is-nacked-and-the-next-goes-out",
                  "R113: the output stage refuses the first of three words: Nack(CODE_REFUSED), on "
                  "the tick its Ack was due. The two behind it go out and are Acked.",
                  2_000, [OPEN, Code(7), ("refused", Code(8)), Code(9)]),

        # --- Rewards with a healthy pump.
        *[_pump_scenario(f"reward-of-{k}", why, T0 + k * 75_000 + 400_000, [*ready, Dose(1, k)])
          for k, why in [
              (1, "One dose: one pulse, and DONE 18 ms after the light's return."),
              (3, "Pulse 2 comes 60 ms after pulse 1, and pulse 3 after the first confirmation: "
                  "never more than two are outstanding."),
              (40, "Doses run on, 22.5 ms of light between them, with the pump's rest after each "
                   "16th. All are counted.")]],
        _pump_scenario("only-pulses-sent-in-the-last-minute-count",
                       "Two rewards of 137 doses, then 2 are Nack(MINUTE_LIMIT) and 1 is taken: "
                       "275 in a minute. More are taken once the first are over 60 s old.",
                       73_000_000, [*ready, Dose(1, 137)], barcode_every=None,
                       at=[(T0 + 10_500_000, Dose(2, 137)), (T0 + 21_000_000, Dose(3, 2)),
                           (T0 + 21_000_100, Dose(3, 1)), (60_500_000, Dose(4, 100)),
                           (72_000_000, Dose(4, 1))]),
        _pump_scenario("the-minute-counts-61-whole-seconds",
                       "275 doses, the first of them in second 0 of the board's clock. That second still counts all "
                       "through second 60: one more is Nack(MINUTE_LIMIT) at 60.9999 s and taken at 61 s.",
                       61_400_000, [*ready, Dose(1, 137)], barcode_every=None,
                       at=[(T0 + 10_500_000, Dose(2, 137)), (T0 + 21_000_000, Dose(3, 1)),
                           (60_999_900, Dose(4, 1)), (61_000_000, Dose(4, 1))]),
        _pump_scenario("nack-precedence",
                       "K_RANGE, NOT_OPEN, NOT_ARMED, REPEATED, BUSY, JUICER_NOT_READY: each Dose "
                       "also fails later tests. A number that was refused may be used again.",
                       T0 + 500_000,
                       [Dose(0, 138), Dose(0, 1), OPEN, Dose(0, 1), Heartbeat(), Dose(0, 1),
                        Dose(1, 1), LIT, Dose(5, 1), Dose(5, 1), Dose(6, 1), ("wait", 110_000),
                        Dose(5, 1), Dose(6, 1)], hb_every=HB),
        _pump_scenario("ready-once-lit-for-more-than-200-ms",
                       "Not at exactly 200 ms after the light's return, but on the next tick.",
                       T0 + 600_000, [*ready, Dose(1, 1)],
                       after_dose=[(1, 200_000, Dose(2, 1)), (1, 200_100, Dose(2, 1))]),

        # --- Ends.
        _pump_scenario("stop-leaves-the-session-open",
                       "Stop drops what is not sent. The two outstanding doses come and are "
                       "counted, the result is STOPPED, and codes go on. A Stop with nothing "
                       "running is Acked.",
                       T0 + 900_000, [Stop(), *ready, Dose(1, 100)],
                       at=[(T0 + 400_000, Stop()), (T0 + 420_000, Code(3)), (T0 + 800_000, Stop())]),
        _pump_scenario("stop-with-all-sent-is-done", "Nothing is left to stop: the result is DONE.",
                       T0 + 500_000, [*ready, Dose(1, 2), ("wait", 100_000), Stop()]),
        _pump_scenario("close-ends-a-reward",
                       "A close drops what is not sent and disarms; a HIGH pulse runs its full 10 ms "
                       "with the enable held (R24). A new open while doses are outstanding is taken, "
                       "a Dose is BUSY, and the result comes once the last dose is counted.",
                       T0 + 500_000, [*ready, Dose(1, 5), ("wait", 4_700), CLOSE, OPEN, Heartbeat(),
                                      Dose(2, 1)]),
        _pump_scenario("port-closes-during-a-reward",
                       "R112: nobody is there when the last dose is counted. The result stands "
                       "behind the next HelloAck.",
                       T0 + 1_500_000, [*ready, Dose(1, 30), ("wait", 300_000), ("closed",),
                                        ("wait", 1_000_000), Hello(), CLOSE, OPEN], hb_until=1),
        _pump_scenario("heartbeat-lost-during-a-reward",
                       "1 s after the last heartbeat nothing more is sent, the outstanding doses "
                       "are counted, and heartbeats that resume do not re-arm.",
                       T0 + 2_200_000, [*ready, Dose(1, 100)],
                       at=[(T0 + 1_600_000, Heartbeat()), (T0 + 1_600_100, Dose(2, 1))],
                       hb_until=1),
        _pump_scenario("a-missing-dose-ends-the-reward",
                       "The third dose fails: the pump goes dark for 5 s. 300 ms after the last "
                       "rise the result is WENT_DARK, two doses unknown. The pump recovers by "
                       "itself: that light is no dose, nothing more is sent, and a new Dose is taken.",
                       7_000_000, [*ready, Dose(1, 10)], stall_at=[3], at=[(6_500_000, Dose(2, 1))]),
        _scenario("a-stuck-light-latches-until-the-reward-is-named",
                  "The light stays on: after 300 ms the result is NOT_CONFIRMED, and every Dose is "
                  "refused. A close, a closed port, a Hello and an open keep it. ClearAnomaly with "
                  "another number is WRONG_REWARD; with this one it clears.",
                  T0 + 1_200_000, [*ready, Dose(7, 30)], hb_every=HB,
                  at=[(T0 + 400_000, Dose(8, 1)), (T0 + 410_000, CLOSE), (T0 + 420_000, ("closed",)),
                      (T0 + 430_000, Hello()), (T0 + 430_100, OPEN), (T0 + 430_200, Heartbeat()),
                      (T0 + 700_000, Dose(8, 1)), (T0 + 700_100, ClearAnomaly(8)),
                      (T0 + 700_200, ClearAnomaly(7)), (T0 + 700_300, ClearAnomaly(7)),
                      (T0 + 700_400, Dose(8, 1))]),
        _scenario("mcu-reset-during-a-reward",
                  "The line is LOW from the reset, the session closed, the clock restarted. No Dose "
                  "is taken for 600 ms, and none is outstanding: a rise then is no dose.",
                  2 * T0 + 300_000,
                  [*ready, Dose(1, 5), ("wait", 63_000), ("reset",), Hello(), Dose(1, 1), OPEN,
                   Heartbeat(), Dose(1, 1), ("wait", T0 - 700), Dose(1, 1), Dose(1, 1)],
                  hb_every=HB, witness=_dark(T0 + 5_000, 80_000) + _dark(T0 + 107_000, 40_000)),
        _scenario("counts-reset-at-an-open-and-are-reported-first",
                  "Ruling N: the open comes on the very tick a dose is confirmed. The State with "
                  "that dose goes out first, then the Ack, the result, and the reset counts.",
                  T0 + 400_000, [*ready, Dose(1, 1), ("wait", 1_000), CLOSE],
                  at=[(T0 + 105_000 + witness.LIT_US, OPEN)], witness=_dark(T0 + 25_000, 80_000)),

        # --- What counts: one pulse or two, and a light drawn by hand.
        *[_edge_scenario(*e) for e in [
            ("dark-of-59.9-ms-after-a-long-light-is-no-dose", 59_900, 0),
            ("dark-of-60-ms-after-a-long-light-is-a-dose", 60_000, 1),
            ("a-light-back-just-in-time-is-a-dose", 277_200, 1),
            ("a-light-back-too-late-is-a-stall", 277_300, 0)]],
        _scenario("a-middle-dose-needs-30-ms",
                  "Dose 1 is 80 ms dark. After 22.5 ms of light comes a dark of 29.9 ms, no dose, "
                  "then one of 30 ms, which is dose 2.",
                  T0 + 700_000, [*ready, Dose(1, 2)], hb_every=HB,
                  witness=_dark(T0 + 5_000, 80_000) + _dark(T0 + 107_500, 29_900)
                  + _dark(T0 + 159_900, 30_000)),
        _scenario("a-light-under-18-ms-belongs-to-the-dark",
                  "In a dark of 80 ms the light flashes for 17.9 ms: one dose, and odd_lights 1.",
                  T0 + 400_000, [*ready, Dose(1, 1)], hb_every=HB,
                  witness=_dark(T0 + 5_000, 20_000) + _dark(T0 + 42_900, 42_100)),
        *[_scenario(name, why, T0 + 900_000, [*ready, Dose(1, 3)], hb_every=HB,
                    witness=_dark(T0 + 5_000, 60_000) + _dark(T0 + 83_100, 30_000) + _dark(T0 + 135_000, dark))
          for name, dark, why in [
              ("a-late-pulses-dose-needs-55-ms", 54_900,
               "Two doses at their shortest, so that pulse 3 goes out 7 ms after the second return. After 22 ms of "
               "light comes a dark of 54.9 ms. A dose whose pulse came after the last return needs 55: "
               "the third is unconfirmed. This pump never does it; the rule is a guard."),
              ("a-late-pulses-dose-at-55-ms", 55_000, "The same with 55 ms: a dose, and DONE.")]],
        _scenario("a-dose-with-nothing-outstanding-counts-nothing",
                  "The light goes dark as for a dose, with no pulse of ours: nothing is counted.",
                  T0 + 400_000, ready, hb_every=HB, witness=_dark(T0 + 5_000, 80_000)),
        _scenario("the-first-dose-after-the-rest-needs-70-ms",
                  "After 16 doses the pump rests, dark. A dark of 69.9 ms there is no dose: the "
                  "17th is unconfirmed, and the reward ends NOT_CONFIRMED.",
                  T0 + 1_800_000, [*ready, Dose(1, 17)], hb_every=HB, witness=_run_on(16, 69_900)),
        _scenario("the-first-dose-after-the-rest-at-70-ms", "The same with 70 ms: a dose, and DONE.",
                  T0 + 1_800_000, [*ready, Dose(1, 17)], hb_every=HB, witness=_run_on(16, 70_000)),
        _pump_scenario("busy-session", "Rewards, stops, codes and closings for 20 s.", 20_000_000,
                       ready, at=_busy_script()),
    ]


def _run_on(n: int, last: int) -> list[tuple[int, bool]]:
    """n run-on doses of a healthy pump from T0 + 5 ms, then a dark of `last`."""
    out, t = [], T0 + 5_000
    for i in range(n + 1):
        dark = last if i == n else 70_000 if i == 0 else 37_500
        out += _dark(t, dark)
        t += dark + 22_500
    return out


def _edge_scenario(name: str, dark: int, doses: int) -> _Scenario:
    return _scenario(name, f"One pulse, and a dark of {dark} us: {doses} confirmed.", T0 + 800_000,
                     [LIT, OPEN, Heartbeat(), Dose(1, 1)], hb_every=HB,
                     witness=_dark(T0 + 5_000, dark))


def _busy_script() -> list:
    """Host items at random times, by a fixed seed."""
    rng = random.Random(POLICY_SEED)
    at, t, number = [], T0 + 100_000, 0
    while t < 19_000_000:
        number += 1
        at.append((t, Dose(number, rng.choice([1, 2, 5, 16, 17, 30]))))
        roll, wait = rng.random(), rng.randrange(300_000, 2_600_000, TICK_US)
        if roll < 0.3:
            at.append((t + rng.randrange(1_000, wait, TICK_US), Stop()))
        elif roll < 0.4:
            end = t + rng.randrange(1_000, wait, TICK_US)
            at += [(end, rng.choice([CLOSE, ("closed",)])), (end + 1_000, Hello()),
                   (end + 1_100, OPEN), (end + 1_200, Heartbeat())]
        at.append((t + rng.randrange(1_000, wait, TICK_US), Code(rng.randrange(1 << 16))))
        t += wait
    return at


def _pump_scenario(name: str, why: str, end_us: int, script=(), *, at=(), seed=1, stall_at=(),
                   light=lambda now, lit: lit, after_dose=(), **kw) -> _Scenario:
    """A scenario whose light is the fast pump's, driven by the oracle's own dose
    line. The light it produced is written into the scenario as plain input.
    `after_dose` is [(n, us, item)]: the item, so long after dose n's rise.
    No resets (the pump would not follow the bridge's clock)."""
    kw.setdefault("hb_every", HB)

    def run(at):
        sc = _scenario(name, why, end_us, script, at=at, **kw)
        assert not sc.resets
        pump, s, high, level, sc.witness = FastPump(seed, stall_at), BridgeState.reset(), False, False, {}
        for i in range(sc.ticks):
            now = i * TICK_US
            dark = not light(now, pump.step(now, high))
            if dark != level:
                sc.witness[i], level = dark, dark
            rx = decode_frame(sc.frames[i]) if i in sc.frames else None
            s, o = tick(s, Inputs(now, rx, dark, i in sc.barcode, i in sc.drdy, i in sc.closed,
                                  i in sc.refused))
            high = o.dose_mcu
        return sc, pump
    sc, pump = run(at)
    if after_dose:
        sc, _ = run([*at, *((pump.given[n - 1] + us, item) for n, us, item in after_dose)])
    return sc


def _seeded_scenario(k: int) -> _Scenario:
    """Random host frames and a disturbed light, against the fast pump."""
    rng = random.Random(POLICY_SEED + 1000 * k)
    junk = [f for f, _, _ in _invalid_frames()] + [encode(Ack(5, 6), seq=77)]
    end = rng.choice([2_500_000, 3_500_000, 4_500_000])
    at = [(0, OPEN), (100, Heartbeat()), (T0 + 200_000, Dose(1, rng.choice([5, 17, 30])))]
    for n in range(2, rng.randrange(4, 9)):
        at.append((rng.randrange(T0 + 300_000, end, TICK_US), Dose(n, rng.choice([1, 2, 17, 138]))))
    for _ in range(rng.randrange(4, 14)):
        item = rng.choice([Code(rng.randrange(1 << 16)), Hello(), Heartbeat(), Stop(),
                           ClearAnomaly(rng.randrange(4)), rng.choice(junk)])
        at.append((rng.randrange(0, end, TICK_US), item))
    faults, t = [], T0
    while k % 4 and t < end:                # one in four has a clean light
        t += rng.randrange(1_000, 700_000, TICK_US)
        length = rng.choice([100, 5_000, 17_900, 18_000, 40_000, 100_000, 600_000])
        faults.append((t, t + length, rng.random() < 0.5))
        t += length

    def light(now, lit):
        return next((to for a, b, to in faults if a <= now < b), lit)
    return _pump_scenario(
        f"random-{k:02d}", f"Seeded scenario {k}: random frames, and a light with false flashes and "
        f"dark flickers of 0.1 to 600 ms.", end, at=at, seed=k, light=light,
        stall_at=[rng.randrange(3, 60)], hb_every=rng.choice([250_000, 250_000, 600_000]),
        barcode_every=rng.choice([1_000_000, 3_000_000]), drdy_every=rng.choice([None, 100_000]))


def policy_vectors() -> dict:
    scenarios = _fixed_scenarios() + [_seeded_scenario(k) for k in range(20)]
    return {
        "protocol_version": PROTOCOL_VERSION,
        "generated_by": "python -m wl_xarcade.bridge.vectors --policy",
        "note": "docs/wl-xcon-interface-note.md",
        "oracle": "wl_xarcade/bridge/policy.py",
        "format": POLICY_FORMAT,
        "constants": {
            "TICK_US": TICK_US,
            "HEARTBEAT_TIMEOUT_US": policy.HEARTBEAT_TIMEOUT_US,
            "DOSE_HIGH_US": policy.DOSE_HIGH_US,
            "DOSE_LOW_MIN_US": policy.DOSE_LOW_MIN_US,
            **{k: getattr(policy, k) for k in (
                "MOST_DOSES", "MOST_A_MINUTE", "MINUTE_S", "OUTSTANDING_MAX", "READY_LIT_US",
                "AFTER_RESET_US", "STALL_US", "WENT_DARK_US", "RECORDER_TIMEOUT_US")},
            **{k: getattr(witness, k) for k in (
                "LIT_US", "DARK_MIN_US", "DARK_MIN_LATE_US", "DARK_MIN_LONG_LIT_US",
                "LONG_LIT_US", "DARK_MIN_REST_US", "DARK_MAX_US", "FAULT_DARK_US",
                "REST_AFTER", "STILL_MAYBE_US", "STILL_SURE_US")},
            "STATE_PERIOD_US": policy.STATE_PERIOD_US,
            "FW_VERSION": policy.FW_VERSION,
            "BOARD_REV": policy.BOARD_REV,
        },
        "scenarios": [_play(sc) for sc in scenarios],
    }


def _compact(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def render_policy(data: dict) -> str:
    """JSON with one line per input or output record, so the file stays a
    readable size and a diff names the tick that changed."""
    lines = ["{"]
    for key in sorted(data):
        if key != "scenarios":
            lines.append(f" {json.dumps(key)}: {json.dumps(data[key], sort_keys=True)},")
    lines.append(' "scenarios": [')
    for n, sc in enumerate(data["scenarios"]):
        lines.append("  {")
        keys = sorted(sc)
        for j, key in enumerate(keys):
            comma = "," if j < len(keys) - 1 else ""
            if key in ("inputs", "outputs"):
                recs = sc[key]
                lines.append(f'   "{key}": [')
                lines += [f"    {_compact(r)}{',' if m < len(recs) - 1 else ''}"
                          for m, r in enumerate(recs)]
                lines.append(f"   ]{comma}")
            else:
                lines.append(f"   {json.dumps(key)}: {json.dumps(sc[key])}{comma}")
        lines.append("  }" + ("," if n < len(data["scenarios"]) - 1 else ""))
    lines.append(" ]")
    lines.append("}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m wl_xarcade.bridge.vectors")
    parser.add_argument("--protocol", action="store_true",
                        help=f"write {PROTOCOL_PATH.relative_to(ROOT)}")
    parser.add_argument("--policy", action="store_true",
                        help=f"write {POLICY_PATH.relative_to(ROOT)}")
    args = parser.parse_args(argv)
    if not (args.protocol or args.policy):
        parser.error("choose what to write: --protocol, --policy")
    PROTOCOL_PATH.parent.mkdir(parents=True, exist_ok=True)
    if args.protocol:
        PROTOCOL_PATH.write_text(render(protocol_vectors()))
        print(PROTOCOL_PATH.relative_to(ROOT))
    if args.policy:
        POLICY_PATH.write_text(render_policy(policy_vectors()))
        print(POLICY_PATH.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
