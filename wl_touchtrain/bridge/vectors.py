"""Conformance vectors for the bridge, written as JSON for implementations
that do not import this package (wl-xcon's DIO Hardware form, the C core).

    python -m wl_touchtrain.bridge.vectors --protocol
    python -m wl_touchtrain.bridge.vectors --policy

write docs/bridge-vectors/protocol-v2.json (the codec) and policy-v2.json
(the policy tick's scenarios). The output is deterministic: fixed inputs,
fixed random seeds, sorted keys. Re-running it on an unchanged codec and
policy reproduces the files byte for byte, and tests hold them to that.

The paths follow PROTOCOL_VERSION. protocol-v1.json and policy-v1.json are
frozen: nothing here writes them, and a test pins their hashes.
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
from .protocol import (
    PROTOCOL_VERSION, Ack, Code, DecodeError, Dose, Heartbeat, Hello,
    HelloAck, LightPattern, Msg, Nack, NackReason, Scale, Session, State,
    _cobs_decode, _cobs_encode, crc16_ccitt_false, decode, decode_frame,
    encode,
)

ROOT = Path(__file__).resolve().parents[2]
PROTOCOL_PATH = ROOT / "docs" / "bridge-vectors" / f"protocol-v{PROTOCOL_VERSION}.json"
POLICY_PATH = ROOT / "docs" / "bridge-vectors" / f"policy-v{PROTOCOL_VERSION}.json"
SEED = 20261206
POLICY_SEED = 20261207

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
        (Session(True, 1), 1),
        (Session(False, 0), 2),
        (Session(True, 4), 22),
        (Session(True, 5), 23),
        (Session(True, 255), 24),
        (Session(False, 3), 25),
        (Heartbeat(), 3),
        (Code(0x0000), 4),
        (Code(0xFFFF), 5),
        (Code(0x8001), 6),
        (Code(0x0100), 7),
        (Dose(1), 8),
        (Dose(15), 9),
        (HelloAck(2, 0, 0), 0),
        (HelloAck(2, 0xFFFFFFFF, 0xFF), 1),
        (HelloAck(2, 0x00010000, 1), 2),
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
                 i, 1000 * i, i, 1_000_000 * i), 17 + i)
          for i, p in enumerate(LightPattern)],
        (State(False, False, False, False, False, False, False, LightPattern.OFF,
               0, 0, 0, 0), 21),
        (State(True, True, True, True, True, True, True, LightPattern.RED_FAST,
               15, U32_MAX, 0xFFFF, U64_MAX), 0xFFFF),
        (State(True, True, True, True, False, True, False, LightPattern.GREEN_SLOW,
               15, 0, 0xFFFF, (1 << 32) + 1), 26),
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
        (_raw(2, 0x05, 1, b"\x01", crc_xor=0x8000), "crc", "Dose(1) with one CRC bit flipped"),
        (_raw(0, 0x03, 1, b""), "bad_version", "version byte 0"),
        (_raw(1, 0x05, 1, b"\x01"), "bad_version", "version byte 1, protocol 1"),
        (_raw(2, 0x00, 1, b""), "unknown_type", "type 0x00 is not assigned"),
        (_raw(2, 0x84, 1, b""), "unknown_type", "type 0x84 is not assigned"),
        (_raw(2, 0x01, 1, b"\x00"), "bad_length", "Hello with a 1-byte payload; Hello has none"),
        (_raw(2, 0x05, 1, b""), "bad_length", "Dose with no payload; Dose has 1 byte"),
        (_raw(2, 0x02, 1, b"\x01"), "bad_length", "Session with the 1-byte protocol 1 payload; Session has 2"),
        (_raw(2, 0x83, 1, bytes([0x01, 0x01])), "bad_length", "State with the 2-byte protocol 1 payload; State has 17"),
        (_raw(2, 0x82, 1, bytes(12)), "bad_length", "Scale with 12 payload bytes; Scale has 13"),
        (_raw(2, 0x05, 1, b"\x00"), "bad_arg", "Dose k = 0; k is 1..15"),
        (_raw(2, 0x05, 1, b"\x10"), "bad_arg", "Dose k = 16; k is 1..15"),
        (_raw(2, 0x02, 1, b"\x02\x01"), "bad_arg", "Session open byte 2; open is 0 or 1"),
        (_raw(2, 0x8F, 1, b"\x01\x00\x00"), "bad_arg", "Nack reason 0 is not assigned"),
        (_raw(2, 0x83, 1, bytes([0x80, 0x01]) + bytes(15)), "bad_arg", "State flag bit 7 set; bit 7 is 0"),
        (_raw(2, 0x83, 1, bytes([0x00, 0x04]) + bytes(15)), "bad_arg", "State light 4 is not assigned"),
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
    "\"barcode_edge\" and \"adc_drdy\" are true on that tick only; \"witness_high\" is a level "
    "that holds until the next record that sets it (it starts false). Unlisted ticks have no "
    "frame and no edges. `outputs` is run-length coded: a record holds every output field "
    "for its tick and for each following tick up to the next record. Records start at "
    "tick 0. \"tx\" holds the frames the tick sends, in order; \"light\" is a LightPattern "
    "name; \"scale_index\" is the index of the sample whose ADC_DRDY edge the tick counted.")

_TICK_FIELDS = ("tx", "code_word", "strobe", "dose_mcu", "dose_oe", "adc_run", "light",
                "scale_index")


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


def _every(period: int | None, start: int, end: int) -> list[int]:
    return [] if not period else list(range(start, end, period))


def _scenario(name: str, why: str, end_us: int, script=(), *, at=(), hb_every=None,
              hb_from=None, hb_until=None, barcode_every=1_000_000, barcode_until=None,
              drdy_every=None, witness=()) -> _Scenario:
    """`script` items go one per tick from t=0: a Msg, raw frame bytes,
    ("wait", us) or ("reset",). `at` is [(t_us, item)] at fixed times, put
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
    for i in sorted(items):
        item = items[i]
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
                     barcode, drdy, resets)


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
        if rec:
            inputs.append({"i": i, **rec})
        s, o = tick(s, Inputs((i - base) * TICK_US, rx, level, edge, drdy))
        out = _outputs_json(o)
        if out != prev:
            outputs.append({"i": i, **out})
            prev = out
    return {"name": sc.name, "why": sc.why, "tick_us": TICK_US, "ticks": sc.ticks,
            "inputs": inputs, "outputs": outputs}


def _fixed_scenarios() -> list[_Scenario]:
    hb = 250_000
    # The protocol file's pre-CRC failures, then post-CRC failures, each with
    # its own seq so the Nack visibly carries the frame's.
    malformed = [f for f, kind, _ in _invalid_frames() if kind in ("cobs", "short", "crc")] + [
        _raw(0, 0x03, 101, b""), _raw(1, 0x05, 102, b"\x01"),
        _raw(2, 0x00, 103, b""), _raw(2, 0x84, 104, b""),
        _raw(2, 0x01, 105, b"\x00"), _raw(2, 0x05, 106, b""),
        _raw(2, 0x05, 107, b"\x00"), _raw(2, 0x05, 108, b"\x10"),
        _raw(2, 0x02, 109, b"\x02\x01"), _raw(2, 0x83, 110, bytes([0x80, 0x01]) + bytes(15)),
        encode(Ack(1, 2), seq=111),
        encode(State(True, True, True, True, False, False, False, LightPattern.GREEN_SLOW,
                     0, 0, 0, 0), seq=112),
        encode(Scale(0, 0, 0, 0), seq=113), encode(HelloAck(2, 0, 1), seq=114),
        encode(Nack(1, NackReason.BAD_ARG), seq=115)]
    return [
        _scenario("reset-state-is-disarmed",
                  "Review Focus 4: power-up is closed and disarmed, the dose line LOW, the ADC "
                  "stopped; State goes out on the first tick and at 1 Hz; the light is red "
                  "until the host's heartbeat arrives.",
                  2_100_000, barcode_every=None),
        _scenario("dose-refused-when-closed", "A Dose with no session is Nack(NOT_OPEN).",
                  1_000, [Dose(1), Dose(15)]),
        _scenario("open-heartbeat-dose-3-pulses",
                  "Open, first heartbeat arms, Dose(3) Acked and emitted as three 10 ms "
                  "HIGH pulses with 50 ms LOW between them.",
                  400_000, [Session(True), Heartbeat(), Dose(3)], hb_every=hb),
        _scenario("burst-truncated-at-heartbeat-loss",
                  "Review Focus 1, as the brief scripts it: no heartbeat after t=100 us, so "
                  "the enable drops at 1.0001 s; every rise is before it.",
                  2_000_000, [Session(True), Heartbeat(), Dose(15)]),
        _scenario("host-crash-mid-burst",
                  "Review Focus 1: heartbeats stop after 250 ms with a 15-pulse burst under "
                  "way. At 1.25 s the rest are discarded and the pulse that is HIGH runs its "
                  "full 10 ms with the enable held to its fall (ruling R24); a "
                  "Dose, even mid-drain, is Nack(NOT_ARMED), and heartbeats that resume do "
                  "not re-arm: the "
                  "light stays red.",
                  2_200_000, [Session(True), Heartbeat()],
                  at=[(525_000, Dose(15)), (1_251_000, Dose(1)), (1_400_000, Dose(1)),
                      (1_600_000, Heartbeat()),
                      (1_850_000, Heartbeat()), (2_000_000, Dose(1)),
                      (2_100_000, Heartbeat())],
                  hb_every=hb, hb_until=250_001),
        _scenario("fresh-open-required-after-loss",
                  "After heartbeat loss a heartbeat does not re-arm; a close and an open do, "
                  "and the scale index restarts at 0.",
                  1_400_000,
                  [Session(True), Heartbeat(), ("wait", 1_100_000), Heartbeat(), Dose(1),
                   Session(True), Session(False), Session(True), Heartbeat(), Dose(1)],
                  drdy_every=100_000),
        _scenario("queue-full-nacks-without-dropping-queued",
                  "The queue counts the pulse in progress: Dose(15) then Dose(1) is "
                  "QUEUE_FULL and all 15 pulses go out; once the first pulse falls one slot "
                  "frees. (The first 50 ms after reset count as LOW, so the script starts "
                  "there.)",
                  1_200_000, [("wait", 50_000), Session(True), Heartbeat(), Dose(15), Dose(1),
                              ("wait", 10_000), Dose(2), Dose(1)], hb_every=hb),
        _scenario("back-to-back-codes",
                  "Review Focus 3: codes on consecutive ticks are handed one per tick, in "
                  "order, never merged, each Acked on the tick after it is handed; a Code is "
                  "not gated on the session.",
                  2_000, [Code(1), Code(2), Code(3), Session(True), Code(0), Code(0xFFFF),
                          Hello(), Code(0x8001)]),
        _scenario("adc-starts-on-open-stops-on-close",
                  "The ADC runs from the open to the close; an ADC_DRDY edge on the open's "
                  "own tick is not sample 0; edges while stopped are not counted.",
                  30_000, [("wait", 2_000), Session(True), ("wait", 10_000), Session(False)],
                  drdy_every=1_000),
        _scenario("adc-restart-refused-while-open",
                  "Review Focus 5: a second Session(open=True) is Nack(BAD_ARG) and the "
                  "sample index carries on.",
                  12_000, [Session(True), ("wait", 4_000), Session(True)], drdy_every=1_000),
        _scenario("adc-index-restarts-at-each-open",
                  "Each open starts a new run of sample indices at 0.",
                  20_000, [Session(True), ("wait", 5_000), Session(False), ("wait", 5_000),
                           Session(True)], drdy_every=1_000),
        _scenario("hello-answered-by-helloack",
                  "Hello is answered by HelloAck alone, open or closed; Session(open=False) "
                  "while closed is Acked.",
                  1_000, [Hello(), Session(False), Session(True), Hello(), Session(False),
                          Session(False)]),
        _scenario("malformed-frames",
                  "Review Focus 2, while armed: cobs, short and crc failures get no answer; "
                  "bad_version is Nack(BAD_VERSION); Dose k out of range is Nack(K_RANGE); "
                  "every other post-CRC error, and an MCU-to-host type, is Nack(BAD_ARG). "
                  "None moves the dose line or hands a code.",
                  20_000, [Session(True), Heartbeat(), *malformed], hb_every=hb),
        _scenario("mcu-reset-mid-burst",
                  "Review Focus 4: the MCU resets with a pulse HIGH. The line is LOW from the "
                  "reset tick, the session closed, the clock restarted; the host's Hello and "
                  "a new open recover, the index restarts at 0, and the next pulse waits "
                  "50 ms from the reset.",
                  200_000, [("wait", 50_000), Session(True), Heartbeat(), Dose(5),
                            ("wait", 63_000), ("reset",), Hello(), Dose(1), Session(True),
                            Heartbeat(), Dose(1)],
                  hb_every=hb, drdy_every=10_000),
        _scenario("close-completes-pulse-and-discards-queue",
                  "Session(open=False) discards the queue and stops the ADC; a HIGH pulse "
                  "runs its full 10 ms and the enable drops at its fall (ruling R24); "
                  "after a reopen the next pulse still waits 50 ms LOW from that fall.",
                  130_000, [("wait", 50_000), Session(True), Heartbeat(), Dose(5),
                            ("wait", 4_700), Session(False), Session(True), Session(False),
                            Session(True), Heartbeat(), Dose(1)], drdy_every=2_000),
        _scenario("open-without-heartbeat-latches-loss",
                  "An open whose first heartbeat does not come within 1 s is disarmed for "
                  "good: a late heartbeat does not arm it.",
                  1_300_000, [Heartbeat(), Session(True), ("wait", 1_050_000), Heartbeat(),
                              Dose(1)], hb_every=hb, hb_from=1_100_000),
        _scenario("hb-lost-before-first-arm",
                  "Review fix A: a Heartbeat, an open 0.9 s later, then silence. At 1 s "
                  "hb_ok goes false and the loss latches with it, so the Heartbeat at 1.5 s "
                  "does not arm, the Dose after it is Nack(NOT_ARMED), and the light stays "
                  "red until a close and an open.",
                  1_600_000, [Heartbeat(), ("wait", 899_900), Session(True),
                              ("wait", 599_900), Heartbeat(), Dose(1), Session(False),
                              Session(True), Heartbeat()]),
        _scenario("light-host-silent-red-even-idle",
                  "Host heartbeat silence is red while idle; heartbeats make it amber; "
                  "silence again is red; a session that lost its heartbeat is red, and "
                  "green only after a close and an open.",
                  4_000_000, [("wait", 500_000), Heartbeat(), ("wait", 1_200_000), Heartbeat(),
                              Session(True), Heartbeat()],
                  at=[(3_000_000, Heartbeat()), (3_200_000, Session(False)),
                      (3_200_100, Session(True)), (3_200_200, Heartbeat())]),
        _scenario("light-recorder-silent",
                  "No barcode edge within 2.5 s is red, idle or in an armed session.",
                  6_000_000, [Heartbeat()], hb_every=hb, barcode_every=1_000_000,
                  barcode_until=1_000_001, at=[(5_000_000, Session(True))]),
        _scenario("light-witness-fault-only-in-session",
                  "The witness HIGH for 1.45 s is reported in State.witness_fault always, "
                  "and is red only while a session is open.",
                  4_500_000, [Heartbeat()], hb_every=hb,
                  at=[(2_100_000, Session(True)), (2_000_000, Heartbeat())],
                  witness=[(0, True), (1_800_000, False), (2_200_000, True),
                           (4_000_000, False)]),
        _scenario("state-on-change-and-1hz",
                  "State goes out on every change and at 1 Hz otherwise.",
                  3_500_000, [Heartbeat(), Session(True), Heartbeat()], hb_every=hb,
                  at=[(1_500_000, Session(False)), (1_500_100, Code(7))]),
    ]


def _random_scenarios(n: int) -> list[_Scenario]:
    rng = random.Random(POLICY_SEED)
    junk = [f for f, _, _ in _invalid_frames()] + [encode(Ack(5, 6), seq=77)]
    out = []
    for k in range(n):
        end = rng.choice([1_500_000, 2_000_000, 3_000_000])
        n_events = rng.randrange(8, 30)
        at = []
        if rng.random() < 0.8:
            at.append((rng.randrange(0, 200_000, TICK_US), Session(True)))
        for _ in range(n_events):
            t = rng.randrange(0, end, TICK_US)
            roll = rng.random()
            if roll < 0.10:
                item = Session(True)
            elif roll < 0.17:
                item = Session(False)
            elif roll < 0.45:
                item = Dose(rng.randrange(1, 16))
            elif roll < 0.65:
                item = Code(rng.randrange(1 << 16))
            elif roll < 0.72:
                item = Hello()
            elif roll < 0.78:
                item = Heartbeat()
            elif roll < 0.97:
                item = rng.choice(junk)
            else:
                item = ("reset",)
            at.append((t, item))
            if isinstance(item, Dose) and rng.random() < 0.5:   # bursts of doses
                at.append((t + rng.choice([100, 200, 10_000, 60_000]),
                           Dose(rng.randrange(1, 16))))
        hb_until = rng.choice([None, None, rng.randrange(0, end, TICK_US)])
        witness, level = [], False
        for t in sorted(rng.sample(range(0, end, 100_000), rng.randrange(0, 4))):
            level = not level
            witness.append((t, level))
        out.append(_scenario(
            f"random-{k:02d}",
            f"Seeded random scenario {k} (seed {POLICY_SEED}).", end, at=at,
            hb_every=rng.choice([250_000, 250_000, 250_000, 600_000, 1_200_000]),
            hb_until=hb_until,
            barcode_every=rng.choice([1_000_000, 1_000_000, 3_000_000]),
            drdy_every=rng.choice([None, 25_000, 100_000]), witness=witness))
    return out


def policy_vectors() -> dict:
    scenarios = _fixed_scenarios() + _random_scenarios(20)
    return {
        "protocol_version": PROTOCOL_VERSION,
        "generated_by": "python -m wl_touchtrain.bridge.vectors --policy",
        "note": "docs/wl-xcon-interface-note.md",
        "oracle": "wl_touchtrain/bridge/policy.py",
        "format": POLICY_FORMAT,
        "constants": {
            "TICK_US": TICK_US,
            "HEARTBEAT_TIMEOUT_US": policy.HEARTBEAT_TIMEOUT_US,
            "DOSE_HIGH_US": policy.DOSE_HIGH_US,
            "DOSE_LOW_MIN_US": policy.DOSE_LOW_MIN_US,
            "DOSE_QUEUE": policy.DOSE_QUEUE,
            "RECORDER_TIMEOUT_US": policy.RECORDER_TIMEOUT_US,
            "WITNESS_FAULT_US": policy.WITNESS_FAULT_US,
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
    parser = argparse.ArgumentParser(prog="python -m wl_touchtrain.bridge.vectors")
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
