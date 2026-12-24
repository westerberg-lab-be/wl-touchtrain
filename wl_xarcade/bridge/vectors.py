"""Conformance vectors for the bridge, written as JSON for implementations
that do not import this package (wl-xcon's DIO Hardware form, the C core).

    python -m wl_xarcade.bridge.vectors --protocol
    python -m wl_xarcade.bridge.vectors --policy

write docs/bridge-vectors/protocol-v3.json (the codec) and policy-v3.json
(the policy tick's scenarios). The output is deterministic: fixed inputs,
fixed random seeds, sorted keys. Re-running it on an unchanged codec and
policy reproduces the files byte for byte, and tests hold them to that.

The paths follow PROTOCOL_VERSION. The files of versions 1 and 2 are frozen:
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
from .witness import (
    GLITCH_LIT_MAX_US, MIN_DOSE_US, READY_LIT_US, RESYNC_LIT_US, T_FAULT_US,
    WITNESS_FAULT_US,
)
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
        (HelloAck(3, 0, 0), 0),
        (HelloAck(3, 0xFFFFFFFF, 0xFF), 1),
        (HelloAck(3, 0x00010000, 1), 2),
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
        (_raw(3, 0x05, 1, b"\x01", crc_xor=0x8000), "crc", "Dose(1) with one CRC bit flipped"),
        (_raw(0, 0x03, 1, b""), "bad_version", "version byte 0"),
        (_raw(1, 0x05, 1, b"\x01"), "bad_version", "version byte 1, protocol 1"),
        (_raw(2, 0x05, 1, b"\x01"), "bad_version", "version byte 2, protocol 2"),
        (_raw(3, 0x00, 1, b""), "unknown_type", "type 0x00 is not assigned"),
        (_raw(3, 0x84, 1, b""), "unknown_type", "type 0x84 is not assigned"),
        (_raw(3, 0x01, 1, b"\x00"), "bad_length", "Hello with a 1-byte payload; Hello has none"),
        (_raw(3, 0x05, 1, b""), "bad_length", "Dose with no payload; Dose has 1 byte"),
        (_raw(3, 0x02, 1, b"\x01"), "bad_length", "Session with the 1-byte protocol 1 payload; Session has 2"),
        (_raw(3, 0x83, 1, bytes([0x01, 0x01])), "bad_length", "State with the 2-byte protocol 1 payload; State has 17"),
        (_raw(3, 0x82, 1, bytes(12)), "bad_length", "Scale with 12 payload bytes; Scale has 13"),
        (_raw(3, 0x05, 1, b"\x00"), "bad_arg", "Dose k = 0; k is 1..15"),
        (_raw(3, 0x05, 1, b"\x10"), "bad_arg", "Dose k = 16; k is 1..15"),
        (_raw(3, 0x02, 1, b"\x02\x01"), "bad_arg", "Session open byte 2; open is 0 or 1"),
        (_raw(3, 0x8F, 1, b"\x01\x00\x00"), "bad_arg", "Nack reason 0 is not assigned"),
        (_raw(3, 0x83, 1, bytes([0x80, 0x01]) + bytes(15)), "bad_arg", "State flag bit 7 set; bit 7 is 0"),
        (_raw(3, 0x83, 1, bytes([0x00, 0x04]) + bytes(15)), "bad_arg", "State light 4 is not assigned"),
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


# Protocol 2 scripts. The witness is lit from t=0 (a vector's witness_high
# starts false), a fresh bridge's count is unknown until it has been lit for
# more than RESYNC_LIT_US with nothing sent, so T0 is the first tick it can
# accept a Dose and LIT is the script prefix that waits for it. OPEN is an open
# at one revolution per dose (min_dose 152.6 ms, T_fault 500 ms).
T0 = RESYNC_LIT_US + TICK_US
LIT = ("wait", T0)
OPEN = Session(True, 1)
CLOSE = Session(False)
HB = 250_000                        # the heartbeat period of scripts that need one
PROOF = GLITCH_LIT_MAX_US + TICK_US  # a lit edge -> the tick its event is counted


def _dark(start: int, length: int) -> list[tuple[int, bool]]:
    """A witness script fragment: dark from `start` for `length`, then lit."""
    return [(start, True), (start + length, False)]


@dataclasses.dataclass
class Juicer:
    """wl-juicer as its witness shows it, for scripts that need doses
    delivered: lit while armed and idle. Each rising edge of the dose line
    queues a request (past 15 waiting, dropped, as wl-juicer does). An idle
    box starts its next dose once lit for `gap_us`, and is dark for
    `dose_us`, a completed dose at one revolution."""
    dose_us: int = 200_000
    gap_us: int = 50_000
    queue: int = 0
    dark_until: int | None = None
    lit_since: int = 0

    def dark(self, now: int, revs: int | None = None) -> bool:
        if self.dark_until is not None:
            if now < self.dark_until:
                return True
            self.dark_until, self.lit_since = None, now
        if self.queue and now - self.lit_since >= self.gap_us:
            self.queue -= 1
            self.dark_until = now + self.dose_us
            return True
        return False

    def request(self) -> None:
        self.queue = min(15, self.queue + 1)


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
    hb = 250_000
    # The protocol file's pre-CRC failures, then post-CRC failures, each with
    # its own seq so the Nack visibly carries the frame's.
    malformed = [f for f, kind, _ in _invalid_frames() if kind in ("cobs", "short", "crc")] + [
        _raw(0, 0x03, 101, b""), _raw(1, 0x05, 102, b"\x01"),
        _raw(3, 0x00, 103, b""), _raw(3, 0x84, 104, b""),
        _raw(3, 0x01, 105, b"\x00"), _raw(3, 0x05, 106, b""),
        _raw(3, 0x05, 107, b"\x00"), _raw(3, 0x05, 108, b"\x10"),
        _raw(3, 0x02, 109, b"\x02\x01"), _raw(3, 0x83, 110, bytes([0x80, 0x01]) + bytes(15)),
        encode(Ack(1, 2), seq=111),
        encode(State(True, True, True, True, False, False, False, LightPattern.GREEN_SLOW,
                     0, 0, 0, 0), seq=112),
        encode(Scale(0, 0, 0, 0), seq=113), encode(HelloAck(3, 0, 1), seq=114),
        encode(Nack(1, NackReason.BAD_ARG), seq=115)]
    return [
        # --- Protocol 1's scenarios, for protocol 2: an open names its revs, and
        # a Dose needs a bridge that has resynced (T0) with the witness lit.
        _scenario("reset-state-is-disarmed",
                  "Review Focus 4: power-up is closed and disarmed, the dose line LOW, the ADC "
                  "stopped; State goes out on the first tick and at 1 Hz; the light is red "
                  "until the host's heartbeat arrives.",
                  2_100_000, barcode_every=None),
        _scenario("dose-refused-when-closed", "A Dose with no session is Nack(NOT_OPEN).",
                  1_000, [Dose(1), Dose(15)]),
        _scenario("open-heartbeat-dose-3-pulses",
                  "Open, first heartbeat arms, Dose(3) Acked and emitted as three 10 ms "
                  "HIGH pulses with 50 ms LOW between them (the witness is lit and the "
                  "bridge has resynced: T0 after the reset).",
                  T0 + 400_000, [LIT, OPEN, Heartbeat(), Dose(3)], hb_every=hb),
        _scenario("burst-truncated-at-heartbeat-loss",
                  "Review Focus 1, as the brief scripts it: no heartbeat after the first, so "
                  "the enable drops 1.0001 s after the open; every rise is before it. (The "
                  "witness stays lit, so the resync latches the anomaly 350.1 ms after the "
                  "last pulse; the heartbeat loss makes the light red anyway.)",
                  T0 + 2_000_000, [LIT, OPEN, Heartbeat(), Dose(15)]),
        _scenario("host-crash-mid-burst",
                  "Review Focus 1: heartbeats stop 250 ms after the open with a 15-pulse burst "
                  "under way. At 1.25 s the rest are discarded and the pulse that is HIGH runs its "
                  "full 10 ms with the enable held to its fall (ruling R24); a "
                  "Dose, even mid-drain, is Nack(NOT_ARMED), and heartbeats that resume do "
                  "not re-arm: the "
                  "light stays red. (The lit witness also makes the resync latch the "
                  "anomaly after the last pulse; nothing here pins it.)",
                  T0 + 2_200_000, [LIT, OPEN, Heartbeat()],
                  at=[(T0 + 525_000, Dose(15)), (T0 + 1_251_000, Dose(1)),
                      (T0 + 1_400_000, Dose(1)), (T0 + 1_600_000, Heartbeat()),
                      (T0 + 1_850_000, Heartbeat()), (T0 + 2_000_000, Dose(1)),
                      (T0 + 2_100_000, Heartbeat())],
                  hb_every=hb, hb_from=T0 + 250_000, hb_until=T0 + 250_001),
        _scenario("fresh-open-required-after-loss",
                  "After heartbeat loss a heartbeat does not re-arm; a close and an open do, "
                  "and the scale index restarts at 0.",
                  T0 + 1_400_000,
                  [LIT, OPEN, Heartbeat(), ("wait", 1_100_000), Heartbeat(), Dose(1),
                   OPEN, CLOSE, OPEN, Heartbeat(), Dose(1)],
                  drdy_every=100_000),
        _scenario("queue-full-nacks-without-dropping-queued",
                  "Named for protocol 1's cap. R106: a Dose is accepted only with nothing "
                  "owed or queued, so Dose(15) then Dose(1) is JUICER_NOT_READY (it was "
                  "QUEUE_FULL) and all 15 pulses still go out: a refusal drops nothing (the "
                  "witness stays lit, so 350.1 ms after the last the resync latches the "
                  "anomaly; nothing here pins that). Dose(2) and Dose(1) after the first "
                  "pulse falls are JUICER_NOT_READY too: the bridge is idle again only when "
                  "the witness has shown, or a resync has written off, every pulse.",
                  T0 + 1_200_000, [LIT, OPEN, Heartbeat(), Dose(15), Dose(1),
                                   ("wait", 10_000), Dose(2), Dose(1)], hb_every=hb),
        _scenario("back-to-back-codes",
                  "Review Focus 3: codes on consecutive ticks are handed one per tick, in "
                  "order, never merged, each Acked on the tick after it is handed; a Code is "
                  "not gated on the session.",
                  2_000, [Code(1), Code(2), Code(3), OPEN, Code(0), Code(0xFFFF),
                          Hello(), Code(0x8001)]),
        _scenario("adc-starts-on-open-stops-on-close",
                  "The ADC runs from the open to the close; an ADC_DRDY edge on the open's "
                  "own tick is not sample 0; edges while stopped are not counted.",
                  30_000, [("wait", 2_000), OPEN, ("wait", 10_000), CLOSE],
                  drdy_every=1_000),
        _scenario("adc-restart-refused-while-open",
                  "Review Focus 5: a second Session(open=True) is Nack(BAD_ARG) and the "
                  "sample index carries on.",
                  12_000, [OPEN, ("wait", 4_000), OPEN], drdy_every=1_000),
        _scenario("adc-index-restarts-at-each-open",
                  "Each open starts a new run of sample indices at 0.",
                  20_000, [OPEN, ("wait", 5_000), CLOSE, ("wait", 5_000), OPEN],
                  drdy_every=1_000),
        _scenario("hello-answered-by-helloack",
                  "Hello is answered by HelloAck alone, open or closed; Session(open=False) "
                  "while closed is Acked.",
                  1_000, [Hello(), CLOSE, OPEN, Hello(), CLOSE, CLOSE]),
        _scenario("malformed-frames",
                  "Review Focus 2, while armed: cobs, short and crc failures get no answer; "
                  "bad_version is Nack(BAD_VERSION); Dose k out of range is Nack(K_RANGE); "
                  "every other post-CRC error, and an MCU-to-host type, is Nack(BAD_ARG). "
                  "None moves the dose line or hands a code.",
                  20_000, [OPEN, Heartbeat(), *malformed], hb_every=hb),
        _scenario("mcu-reset-mid-burst",
                  "Review Focus 4: the MCU resets with a pulse HIGH. The line is LOW from the "
                  "reset tick, the session closed, the clock restarted; the host's Hello and "
                  "a new open recover and the index restarts at 0. A Dose is NOT_OPEN, then "
                  "JUICER_NOT_READY (the count is unknown after a reset) until the witness "
                  "has been lit for more than 350 ms; then the next pulse goes out.",
                  2 * T0 + 200_000,
                  [LIT, OPEN, Heartbeat(), Dose(5), ("wait", 63_000), ("reset",), Hello(),
                   Dose(1), OPEN, Heartbeat(), Dose(1), LIT, Dose(1)],
                  hb_every=hb, drdy_every=10_000),
        _scenario("close-completes-pulse-and-discards-queue",
                  "Session(open=False) discards the queue and stops the ADC; a HIGH pulse "
                  "runs its full 10 ms and the enable drops at its fall (ruling R24). "
                  "R106: after a reopen the Dose is JUICER_NOT_READY, the completed pulse "
                  "still owed (before R106 it was accepted, and its pulse waited 50 ms LOW "
                  "from that fall; test_policy holds that rule on an injected state).",
                  T0 + 130_000, [LIT, OPEN, Heartbeat(), Dose(5), ("wait", 4_700), CLOSE,
                                 OPEN, CLOSE, OPEN, Heartbeat(), Dose(1)], drdy_every=2_000),
        _scenario("open-without-heartbeat-latches-loss",
                  "An open whose first heartbeat does not come within 1 s is disarmed for "
                  "good: a late heartbeat does not arm it.",
                  1_300_000, [Heartbeat(), OPEN, ("wait", 1_050_000), Heartbeat(),
                              Dose(1)], hb_every=hb, hb_from=1_100_000),
        _scenario("hb-lost-before-first-arm",
                  "Review fix A: a Heartbeat, an open 0.9 s later, then silence. At 1 s "
                  "hb_ok goes false and the loss latches with it, so the Heartbeat at 1.5 s "
                  "does not arm, the Dose after it is Nack(NOT_ARMED), and the light stays "
                  "red until a close and an open.",
                  1_600_000, [Heartbeat(), ("wait", 899_900), OPEN,
                              ("wait", 599_900), Heartbeat(), Dose(1), CLOSE,
                              OPEN, Heartbeat()]),
        _scenario("light-host-silent-red-even-idle",
                  "Host heartbeat silence is red while idle; heartbeats make it amber; "
                  "silence again is red; a session that lost its heartbeat is red, and "
                  "green only after a close and an open.",
                  4_000_000, [("wait", 500_000), Heartbeat(), ("wait", 1_200_000), Heartbeat(),
                              OPEN, Heartbeat()],
                  at=[(3_000_000, Heartbeat()), (3_200_000, CLOSE),
                      (3_200_100, OPEN), (3_200_200, Heartbeat())]),
        _scenario("light-recorder-silent",
                  "No barcode edge within 2.5 s is red, idle or in an armed session.",
                  6_000_000, [Heartbeat()], hb_every=hb, barcode_every=1_000_000,
                  barcode_until=1_000_001, at=[(5_000_000, OPEN)]),
        _scenario("light-witness-fault-only-in-session",
                  "The witness dark for 1.45 s with no revs known is reported in "
                  "State.witness_fault always, and is red only while a session is open. In "
                  "the session (revs 1) the fault is its T_fault, 500 ms: the second dark "
                  "turns the light red at 2.7 s.",
                  4_500_000, [Heartbeat()], hb_every=hb,
                  at=[(2_100_000, OPEN), (2_000_000, Heartbeat())],
                  witness=[(0, True), (1_800_000, False), (2_200_000, True),
                           (4_000_000, False)]),
        _scenario("state-on-change-and-1hz",
                  "State goes out on every change and at 1 Hz otherwise.",
                  3_500_000, [Heartbeat(), OPEN, Heartbeat()], hb_every=hb,
                  at=[(1_500_000, CLOSE), (1_500_100, Code(7))]),

        # --- Protocol 2: the witness count, readiness, the resync (design
        # §4.1-§4.6), one scenario for each test in tests/test_policy.py.
        _scenario("owed-rises-at-pulse-and-falls-at-witnessed-dose",
                  "Dose(2) rises at T0+200 and T0+60_200; the box doses them 200 ms each, lit "
                  "50 ms between. owed rises at each leading edge and falls when the witness "
                  "proves each dose, 35.1 ms after its lit edge; State goes out on each "
                  "witnessed dose, with witnessed and last_witness_us.",
                  T0 + 600_000, [LIT, OPEN, Heartbeat(), Dose(2)], hb_every=HB,
                  witness=_dark(T0 + 300, 200_000) + _dark(T0 + 250_300, 200_000)),
        _scenario("cap-counts-queued-plus-owed",
                  "Dose(10) leaves 10 owed and none HIGH at T0+550_300. R106: Dose(4), "
                  "Dose(2) and Dose(1) are all JUICER_NOT_READY, with 10 owed. (Before R106 "
                  "Dose(4) was accepted, 14, Dose(2) QUEUE_FULL, 16, and Dose(1) accepted, "
                  "15.) The cap, queued + owed + k > 15, cannot fire since R106; the oracle "
                  "and the C core keep it.",
                  T0 + 560_000, [LIT, OPEN, Heartbeat(), Dose(10), ("wait", 550_000), Dose(4),
                                 Dose(2), Dose(1)], hb_every=HB),
        _scenario("high-pulse-is-counted-once-by-the-cap",
                  "Ruling I: queued is the pulses not yet started; a HIGH pulse is owed from "
                  "its leading edge and counted only there. Dose(14) is 13 queued + 1 owed "
                  "(HIGH). R106: Dose(2) and Dose(1) are JUICER_NOT_READY (they were "
                  "QUEUE_FULL and accepted).",
                  T0 + 20_000, [LIT, OPEN, Heartbeat(), Dose(14), Dose(2), Dose(1)],
                  hb_every=HB),
        _scenario("not-ready-while-dark",
                  "A Dose while the witness is dark is Nack(JUICER_NOT_READY), with no "
                  "anomaly and no pulse.",
                  T0 + 1_000, [LIT, OPEN, Heartbeat(), Dose(1)], hb_every=HB,
                  witness=[(T0 + 100, True)]),
        _scenario("not-ready-until-lit-more-than-60ms",
                  "After a 100 ms dark the box is ready only once lit for MORE than 60 ms: the "
                  "Dose at exactly 60 ms is JUICER_NOT_READY, the next tick's is accepted. "
                  "R106: the State on that tick already counts the accepted pulse as owed, "
                  "so it says juicer_ready 0.",
                  T0 + 100_100 + 70_000,
                  [LIT, OPEN, Heartbeat(), ("wait", 159_900), Dose(1), Dose(1)], hb_every=HB,
                  witness=_dark(T0 + 100, 100_000)),
        _scenario("not-ready-while-owed-unknown-after-reset",
                  "Lit since the reset and armed, but the count is unknown until a resync: "
                  "lit for more than 350 ms with nothing sent. Doses before are "
                  "JUICER_NOT_READY; the first at T0 is accepted.",
                  T0 + 1_000, [OPEN, Heartbeat(), ("wait", 200_000), Dose(1),
                               ("wait", RESYNC_LIT_US - 200_300), Dose(1), Dose(1)],
                  hb_every=HB),
        _scenario("stalled-start-refuses-a-dose-while-one-is-owed",
                  "R106, the final review's first probe. A stalled start keeps the line lit "
                  "up to ~144 ms after a request with the dose commanded (fibre draft §9 "
                  "rule 2). Dose(1) is accepted; 20 ms later, the line lit throughout, "
                  "Dose(3) is JUICER_NOT_READY: one is owed. State.juicer_ready falls on the "
                  "Ack's tick.",
                  T0 + 30_000, [LIT, OPEN, Heartbeat(), Dose(1), ("wait", 19_900), Dose(3)],
                  hb_every=HB),
        _scenario("frame-terminator-refuses-a-dose-while-two-are-owed",
                  "R106, the final review's second probe (fibre draft §9 rule 2). Revs 1. "
                  "Dose(2): both pulses go out; the box stalls on the first and holds the "
                  "second, dark 5 s (fault, PRIME, configuration frame). 61 ms into the "
                  "frame's lit terminator the line has been lit more than 60 ms, but 2 are "
                  "owed: Dose(4) is "
                  "JUICER_NOT_READY. The resync, 350.1 ms into the lit run, writes the two "
                  "off (the 5 s dark explains them) before the tick's Dose(4) is answered, "
                  "so that one is accepted; the next, 60 ms later, is refused again.",
                  T0 + 5_003_000 + RESYNC_LIT_US + 100_100,
                  [LIT, OPEN, Heartbeat(), Dose(2), ("wait", T0 + 5_064_000 - (T0 + 300)),
                   Dose(4), ("wait", RESYNC_LIT_US + TICK_US - 61_100), Dose(4),
                   ("wait", READY_LIT_US - TICK_US), Dose(4)], hb_every=HB,
                  witness=_dark(T0 + 3_000, 5_000_000)),
        _scenario("nack-precedence",
                  "K_RANGE (a Dose k=16 frame), NOT_OPEN, NOT_ARMED, JUICER_NOT_READY: each "
                  "Dose also fails every later test. R106: the Dose after the accepted "
                  "Dose(15) is JUICER_NOT_READY, not QUEUE_FULL, since the queue is not "
                  "empty; QUEUE_FULL comes last in the precedence and cannot fire.",
                  T0 + 1_000,
                  [_raw(3, 0x05, 201, b"\x10"), Dose(1), OPEN, Dose(1), Heartbeat(),
                   Dose(15), ("wait", T0 - 600), Dose(15), Dose(1), Dose(1),
                   _raw(3, 0x05, 202, b"\x10")],
                  hb_every=HB, witness=[(T0 + 200, True)]),
        _scenario("open-with-revs-0-or-5-is-revs-unknown",
                  "An open with revs outside 1-4 is Nack(REVS_UNKNOWN), before the BAD_ARG of "
                  "a second open, and opens nothing: the ADC stays stopped and a Dose is "
                  "NOT_OPEN. Revs 4 then opens; a bad revs at an open session is "
                  "REVS_UNKNOWN and leaves it as it was; Session(True, 1) is BAD_ARG.",
                  5_000, [Session(True, 0), Session(True, 5), Heartbeat(), Dose(1),
                          Session(True, 255), Session(True, 4), Session(True, 0),
                          Session(True, 1)], drdy_every=1_000),
        _scenario("valid-revs-1-to-4-and-close-ignores-revs",
                  "Every revs from 1 to 4 opens; a close carries a revs (9) and ignores it.",
                  2_000, [Session(True, 1), Session(False, 9), Session(True, 2),
                          Session(False, 9), Session(True, 3), Session(False, 9),
                          Session(True, 4), Session(False, 9)]),
        _scenario("resync-after-a-fault-moves-owed-to-unwitnessed",
                  "Three pulses; the first is witnessed (dark 200 ms), then lit 50 ms, then "
                  "dark for T_fault: the fault explains the other two. 350.1 ms after its "
                  "lit edge the resync writes them off: owed 0, unwitnessed 2, witnessed 1, "
                  "no anomaly.",
                  T0 + 750_300 + 400_000, [LIT, OPEN, Heartbeat(), Dose(3)], hb_every=HB,
                  witness=_dark(T0 + 300, 200_000) + _dark(T0 + 250_300, T_FAULT_US[1])),
        _scenario("floor-follows-owed-down-a-loss-after-the-dark-is-an-anomaly",
                  "Named before R106. Three pulses; the box disarms at once (1 s dark: "
                  "explains, floor 3), re-arms and delivers two (owed 1, floor 1), and loses "
                  "the third. R106: the new Dose is JUICER_NOT_READY while the third is owed "
                  "(it was accepted, its pulse never witnessed, and owed 2 above the floor "
                  "latched the anomaly). So owed 1 is no higher than the floor, the dark "
                  "explains it, and the resync writes it off: unwitnessed 1, no anomaly.",
                  T0 + 1_650_000 + 450_000,
                  [LIT, OPEN, Heartbeat(), Dose(3), ("wait", (T0 + 1_650_000) - (T0 + 300)),
                   Dose(1)], hb_every=HB,
                  witness=(_dark(T0 + 300, 1_000_000) + _dark(T0 + 1_100_300, 200_000)
                           + _dark(T0 + 1_350_300, 200_000))),
        _scenario("pulse-sent-while-the-dark-end-is-proven-is-not-explained",
                  "Dose(15); the box goes dark at T0+300 for 449.9 ms with one 20 ms lit "
                  "glitch (a bridged run: not a dose, but >= min_dose, so it explains). Its "
                  "lit edge E is proven at E + 35.1 ms; pulse 9 rises at E + 30 ms, inside "
                  "that window, after the dark ended, so only the 8 sent before E are "
                  "explained. The close stops the rest; nothing is witnessed, and the "
                  "resync finds 9 > 8: the anomaly.",
                  T0 + 1_000_000,
                  [LIT, OPEN, Heartbeat(), Dose(15), ("wait", (T0 + 480_300) - (T0 + 300)),
                   CLOSE], hb_every=HB,
                  witness=[(T0 + 300, True), (T0 + 200_000, False), (T0 + 220_000, True),
                           (T0 + 450_200, False)]),
        _scenario("pulse-rising-on-the-lit-edge-tick-is-not-explained",
                  "The boundary of the one above: late is last_send_us >= ev.end_us. The "
                  "same Dose(15) and bridged dark, but the lit edge E is T0+480_200, the "
                  "tick pulse 9 rises (step 1 sees the line lit, step 6 sends). A pulse "
                  "sent at E was not sent before the dark ended: only the 8 before E are "
                  "explained (floor 8). The close stops the rest; the resync finds 9 > 8: "
                  "the anomaly. Counting the pulse at E would write all 9 off instead.",
                  T0 + 1_000_000,
                  [LIT, OPEN, Heartbeat(), Dose(15), ("wait", (T0 + 480_300) - (T0 + 300)),
                   CLOSE], hb_every=HB,
                  witness=[(T0 + 300, True), (T0 + 200_000, False), (T0 + 220_000, True),
                           (T0 + 480_200, False)]),
        _scenario("open-on-the-proof-tick-reports-the-old-session-first",
                  "Ruling N. One pulse is owed when the session closes; the box doses it "
                  "while closed (dark 200 ms from T0+100_000, lit edge L = T0+300_000). The "
                  "next open arrives on the very tick the dose is proven, L + 35.1 ms: step "
                  "1 counts it (owed 0, witnessed 1), then the open resets the counters. "
                  "The State as it stood goes out first, so the tick sends State(closed, "
                  "owed 0, witnessed 1), the open's Ack, then State(open, 0, 0, 0).",
                  T0 + 300_000 + PROOF + 100_000,
                  [LIT, OPEN, Heartbeat(), Dose(1), CLOSE,
                   ("wait", (T0 + 300_000 + PROOF) - (T0 + 400)), OPEN],
                  witness=_dark(T0 + 100_000, 200_000)),
        _scenario("open-on-the-resync-tick-reports-the-write-off-first",
                  "Ruling N, a write-off. One pulse is owed when the session closes; the box "
                  "goes dark for 600 ms from T0+100_000 (>= T_fault: it explains the pulse), "
                  "lit edge L = T0+700_000. The next open arrives on the resync's tick, "
                  "L + 350.1 ms: step 1 writes the pulse off (owed 0, unwitnessed 1), then "
                  "the open resets the counters. The tick sends State(closed, owed 0, "
                  "unwitnessed 1), the open's Ack, then State(open, 0, 0, 0).",
                  T0 + 700_000 + RESYNC_LIT_US + TICK_US + 100_000,
                  [LIT, OPEN, Heartbeat(), Dose(1), CLOSE,
                   ("wait", (T0 + 700_000 + RESYNC_LIT_US + TICK_US) - (T0 + 400)), OPEN],
                  witness=_dark(T0 + 100_000, 600_000)),
        _scenario("open-on-the-resync-tick-reports-the-anomaly-first",
                  "Ruling N, an anomaly. One pulse is owed when the session closes and the "
                  "line stays lit, so nothing explains it. The next open arrives on the "
                  "resync's tick, 350.1 ms after the pulse: step 1 latches the anomaly, then "
                  "the open clears it. The tick sends State(closed, owed 1, anomaly), the "
                  "open's Ack, then State(open, owed 1, no anomaly).",
                  T0 + 200 + RESYNC_LIT_US + TICK_US + 100_000,
                  [LIT, OPEN, Heartbeat(), Dose(1), CLOSE,
                   ("wait", (T0 + 200 + RESYNC_LIT_US + TICK_US) - (T0 + 400)), OPEN]),
        _scenario("fault-dark-stops-sends-so-it-explains-only-prior-pulses",
                  "Ruling K. Dose(15); the box goes dark at T0+300 for 579.9 ms (>= T_fault: "
                  "a fault). From the fault the queue is discarded, so no pulse lands in "
                  "the lit edge's proof window: the 9 sent before it are explained and "
                  "written off as unwitnessed, with no anomaly.",
                  T0 + 1_100_000,
                  [LIT, OPEN, Heartbeat(), Dose(15), ("wait", 600_000), CLOSE], hb_every=HB,
                  witness=_dark(T0 + 300, (T0 + 580_200) - (T0 + 300))),
        _scenario("witness-fault-discards-queue-and-sends-nothing-more",
                  "Ruling K (fibre draft §9 rule 3 binds the sender). Revs 1. Dose(15) is "
                  "accepted while lit; the line goes dark at T0+45_000 and stays dark. The "
                  "fault turns true at T0+545_000, while pulse 10 is HIGH: that pulse "
                  "completes (R24), the 5 not started are discarded, and nothing more rises.",
                  T0 + 1_500_000, [LIT, OPEN, Heartbeat(), Dose(15)], hb_every=HB,
                  witness=[(T0 + 45_000, True)]),
        _scenario("stuck-lit-resync-latches-the-anomaly",
                  "A stuck-lit line: two pulses and no dark at all. 350.1 ms after the "
                  "last, the resync finds nothing to explain them and latches the anomaly: "
                  "the light turns red, State carries witness_anomaly, a Dose is "
                  "JUICER_NOT_READY.",
                  T0 + 60_200 + 400_000,
                  [LIT, OPEN, Heartbeat(), Dose(2), ("wait", 420_000), Dose(1)], hb_every=HB),
        _scenario("not-ready-while-anomaly",
                  "Lit throughout and armed, but latched: every Dose is refused.",
                  T0 + 1_000_000,
                  [LIT, OPEN, Heartbeat(), Dose(1), ("wait", 400_000), Dose(1),
                   ("wait", 500_000), Dose(1)], hb_every=HB),
        _scenario("anomaly-clears-only-at-a-new-open",
                  "A close keeps the anomaly (a Dose is NOT_OPEN, the light amber); a new "
                  "open clears it and keeps owed 1, so a Dose is JUICER_NOT_READY (R106). "
                  "Rule 4 ran once for this quiet stretch, so the reopen is not undone; a "
                  "50 ms dark (explaining nothing) starts a new lit run, and 350.1 ms into "
                  "it the anomaly latches again.",
                  T0 + 950_000 + RESYNC_LIT_US + 1_100,
                  [LIT, OPEN, Heartbeat(), Dose(1), ("wait", 400_000), CLOSE, Dose(1),
                   ("wait", 100_000), OPEN, Heartbeat(), Dose(1)], hb_every=HB,
                  witness=_dark(T0 + 900_000, 50_000)),
        _scenario("resync-timer-restarts-at-every-pulse",
                  "Stuck lit; one Dose(2), pulses at T0+200 and T0+60_200. 350 ms after the "
                  "first, nothing; 350.1 ms after the second, the anomaly. (Before R106 the "
                  "second pulse was a second Dose(1) 300 ms later; R106 refuses it.)",
                  T0 + 500_000, [LIT, OPEN, Heartbeat(), Dose(2)], hb_every=HB),
        _scenario("reset-with-doses-held-refuses-until-350ms-lit",
                  "Review Focus 2. The bridge resets (t=0) while the box holds doses from "
                  "the last run: dark 450 ms from the reset, lit 50 ms, dark 200 ms (dose-"
                  "shaped), lit from 700 ms. The host opens and doses all along. Refused "
                  "until lit for more than 350 ms with nothing sent; then the count is "
                  "zeroed with no anomaly and nothing added to unwitnessed, and a Dose is "
                  "accepted.",
                  700_000 + RESYNC_LIT_US + TICK_US + 1_000,
                  [OPEN, Heartbeat(), *_held_doses_script()], hb_every=HB,
                  witness=[(0, True)] + _dark(250_000, 200_000) + _dark(500_000, 200_000)),
        _scenario("open-while-dark-doses-start-60ms-after-rearm",
                  "Review Focus 3. Resynced at T0, then the box disarms (dark from T0+100) "
                  "and re-arms at 2 s. The open is Acked; a Dose is JUICER_NOT_READY with "
                  "no anomaly; the first Dose accepted is 60.1 ms after the lit edge.",
                  2_100_000,
                  [LIT, ("wait", 200), OPEN, Heartbeat(), Dose(1),
                   ("wait", 2_000_000 + 60_000 - (T0 + 500)), Dose(1), Dose(1)], hb_every=HB,
                  witness=[(T0 + 100, True), (2_000_000, False)]),
        _scenario("new-revs-at-open-with-owed-is-a-fault-resolved-by-rule-4",
                  "Review Focus 4. A session at 2 revolutions sends one pulse, then closes "
                  "and reopens at 1 before the box answers. The box goes dark 600 ms: a "
                  "dose at 2 (448.9 <= 600 < 800), a fault at 1 (>= 500). With the new "
                  "windows the held dose is a fault, so it explains itself: rule 4's second "
                  "case, unwitnessed 1, and no anomaly.",
                  T0 + 1_000 + 600_000 + 400_000,
                  [LIT, Session(True, 2), Heartbeat(), Dose(1), CLOSE, Session(True, 1),
                   Heartbeat()], hb_every=HB, witness=_dark(T0 + 1_000, 600_000)),
        _scenario("same-dark-at-the-old-revs-is-a-witnessed-dose",
                  "The control of the scenario before: the same 600 ms dark with no reopen "
                  "stays at 2 revolutions, where it is one witnessed dose.",
                  T0 + 1_000 + 600_000 + 400_000,
                  [LIT, Session(True, 2), Heartbeat(), Dose(1)], hb_every=HB,
                  witness=_dark(T0 + 1_000, 600_000)),
        _scenario("close-keeps-owed-and-clears-queued",
                  "A close keeps owed (those requests are in wl-juicer) and clears the "
                  "queue; the reopen finds owed 1 and arms.",
                  T0 + 1_000, [LIT, OPEN, Heartbeat(), Dose(3), CLOSE, OPEN, Heartbeat()],
                  hb_every=HB),
        _scenario("counters-reset-at-open",
                  "Ruling E: one pulse is witnessed and two are written off by a fault's "
                  "resync (witnessed 1, unwitnessed 2); a close keeps the counters, and the "
                  "next open zeroes witnessed, unwitnessed and last_witness_us. No anomaly is "
                  "latched here (the anomaly's own clearing is anomaly-clears-only-at-a-new-open).",
                  T0 + 750_300 + 500_000,
                  [LIT, OPEN, Heartbeat(), Dose(3)], hb_every=HB,
                  at=[(T0 + 750_300 + 420_000, CLOSE),
                      (T0 + 750_300 + 430_000, OPEN),
                      (T0 + 750_300 + 430_100, Heartbeat())],
                  witness=_dark(T0 + 300, 200_000) + _dark(T0 + 250_300, T_FAULT_US[1])),
        _scenario("dose-shaped-dark-with-owed-0-counts-nothing-and-explains",
                  "Nothing owed: a 200 ms dark after more than 35 ms lit is not ours, so it "
                  "is not a dose. It explains (the floor is 0), and the resync after it "
                  "clears the floor.",
                  T0 + 200_100 + 400_000, [LIT, OPEN, Heartbeat()], hb_every=HB,
                  witness=_dark(T0 + 100, 200_000)),
        _scenario("witness-fault-before-any-revs-is-1450ms",
                  "No open, so no revs: the witness dark from 100 ms is a fault at 1.45 s "
                  "(WITNESS_FAULT_US), reported in State.witness_fault.",
                  1_600_000, [], witness=[(100_000, True)]),
        _scenario("witness-fault-with-revs-1-is-500ms",
                  "Revs 1: the same dark is a fault at its T_fault, 500 ms.",
                  1_600_000, [Session(True, 1)], witness=[(100_000, True)]),
        _scenario("witness-fault-with-revs-4-is-1400ms",
                  "Revs 4: the same dark is a fault at its T_fault, 1.4 s.",
                  1_600_000, [Session(True, 4)], witness=[(100_000, True)]),
        _scenario("witness-fault-flag-lags-the-open-by-one-tick",
                  "The fault flag is computed before the open sets revs. Dark for 700 ms "
                  "with no revs (the fault is 1.45 s), then an open at revs 1 (T_fault "
                  "500 ms): the open's own tick reports witness_fault False and the light "
                  "amber; the next tick reports True and red.",
                  1_000_000, [Heartbeat(), ("wait", 699_900), Session(True, 1)],
                  witness=[(0, True)]),
        _scenario("bridged-dose-shaped-dark-explains-not-a-dose",
                  "Ruling C: a pulse is owed; the box goes dark 200 ms (a dose's length) "
                  "with a 20 ms lit pulse inside. The pulse is <= 35 ms, so the dark is "
                  "one interval, glitched: it explains but is not a dose. Nothing is "
                  "witnessed; the resync writes the pulse off (unwitnessed 1), no anomaly.",
                  T0 + 200_300 + 400_000, [LIT, OPEN, Heartbeat(), Dose(1)], hb_every=HB,
                  witness=[(T0 + 300, True), (T0 + 100_000, False), (T0 + 120_000, True),
                           (T0 + 200_300, False)]),
        _scenario("lit-pulse-of-35.0ms-does-not-end-a-dark",
                  "Review Focus 1. One pulse is owed. The box goes dark for 300 ms with one "
                  "lit pulse of exactly 35.0 ms in it: that does not end the dark. It is "
                  "one glitched interval, which explains but is not a dose: witnessed 0.",
                  T0 + 300_300 + 400_000, [LIT, OPEN, Heartbeat(), Dose(1)], hb_every=HB,
                  witness=[(T0 + 300, True), (T0 + 100_300, False),
                           (T0 + 100_300 + 35_000, True), (T0 + 300_300, False)]),
        _scenario("lit-pulse-of-35.1ms-ends-a-dark",
                  "Review Focus 1. The same, with a lit pulse of 35.1 ms: it ends the dark "
                  "at its lit edge, and the 164.9 ms dark after it is a dose: witnessed 1.",
                  T0 + 300_300 + 400_000, [LIT, OPEN, Heartbeat(), Dose(1)], hb_every=HB,
                  witness=[(T0 + 300, True), (T0 + 100_300, False),
                           (T0 + 100_300 + 35_100, True), (T0 + 300_300, False)]),
        *[_dose_window_scenario(r) for r in (1, 2, 3, 4)],
        _juicer_scenario(
            "busy-session-with-a-juicer",
            "Review Focus 5, as far as a run of ticks can reach it: a long, busy session "
            "against a simulated box (a 200 ms dose after 50 ms lit, one revolution). "
            "Seeded random opens, closes, Doses, Codes and Hellos; the witness is the "
            "box's, driven by the dose line, so doses are witnessed and the counters "
            "move. The invariants hold on every tick.",
            *_busy_script()),
        _juicer_scenario(
            "busy-session-with-a-juicer-that-starts-late",
            "R106: the busy session again, against a box that waits 150 ms lit before "
            "each dose, as a stalled start does (up to ~195 ms, fibre draft §9 rule 2). "
            "The line is lit for more than 60 ms with doses owed, and each Dose then is "
            "JUICER_NOT_READY: one reward at a time.",
            *_busy_script(), box=Juicer(gap_us=150_000)),
        # --- Protocol 3's (docs/superpowers/specs/2026-12-24-protocol-3-link-gaps-design.md)
        _scenario("port-closes-with-pulses-queued",
                  "R112: the host's port closes after the first of five pulses. The session ends "
                  "as by a close, with no Ack; the four pulses not started never go out, the ADC "
                  "stops, and the one sent stays owed.",
                  T0 + 500_000, [LIT, OPEN, Heartbeat(), Dose(5), ("wait", 20_000), ("closed",)],
                  drdy_every=100_000),
        _scenario("port-closes-during-a-pulse",
                  "R112 and R24: the port closes 5 ms into a pulse. The pulse runs its full 10 ms, "
                  "with the enable held to its fall, and the second never goes out.",
                  T0 + 200_000, [LIT, OPEN, Heartbeat(), Dose(2), ("wait", 5_000), ("closed",)]),
        _scenario("port-closes-and-opens-within-a-second",
                  "R112: the port closes with pulses queued and is opened again 2 ms later. The "
                  "new process inherits no session: a Heartbeat arms nothing and a Dose is "
                  "Nack(NOT_OPEN). Its own close is Acked and changes nothing, and its open is "
                  "taken. The pulse sent before is still owed.",
                  T0 + 300_000, [LIT, OPEN, Heartbeat(), Dose(5), ("wait", 20_000), ("closed",),
                                 ("wait", 2_000), Hello(), Heartbeat(), Dose(1), CLOSE, OPEN,
                                 Heartbeat(), Dose(1)]),
        _scenario("port-closes-on-the-tick-of-the-next-openings-frame",
                  "R112: the closing comes before the tick's frame, which is the next opening's: "
                  "an open on that tick is Acked, and is not the old session, so nothing is armed.",
                  T0 + 100_000, [LIT, OPEN, Heartbeat(), Dose(5), ("wait", 20_000),
                                 ("closed", OPEN)]),
        _scenario("port-closes-before-a-codes-answer",
                  "R112: a Code is handed over and the port closes on the next tick. Its answer is "
                  "forgotten, so the next opening never reads it.",
                  2_000, [OPEN, Code(7), ("closed",), Hello()]),
        _scenario("port-closes-after-a-lost-heartbeat",
                  "R112: the port closes after the heartbeat was lost. The loss ends with its "
                  "session, and after a new open a Heartbeat arms again.",
                  1_400_000, [OPEN, Heartbeat(), ("wait", 1_200_000), ("closed",), Hello(), CLOSE,
                              OPEN, Heartbeat()]),
        _juicer_scenario("port-closes-and-the-counts-are-kept",
                         "R112: the port closes while the first of three doses is pumped, and "
                         "nobody is there when it is witnessed. The State behind the next "
                         "HelloAck shows it, though nothing changed on that tick; the host's own "
                         "close does not clear it, and the open does.",
                         T0 + 1_500_000, [LIT, OPEN, Heartbeat(), Dose(3), ("wait", 100_000),
                                          ("closed",), ("wait", 1_000_050), Hello(), CLOSE,
                                          ("wait", 1_000), OPEN], hb_until=1),
        _scenario("a-refused-code-is-nacked-and-the-next-goes-out",
                  "R113: the output stage refuses the first of three words. Its answer is "
                  "Nack(CODE_REFUSED), on the tick its Ack was due, and the two behind it go out "
                  "and are Acked.",
                  2_000, [OPEN, Code(7), ("refused", Code(8)), Code(9)]),
        _scenario("hello-is-followed-by-a-state",
                  "R112: a State goes out behind every HelloAck, also when nothing has changed "
                  "since the last one.",
                  5_000, [("wait", 2_000), Hello(), ("wait", 1_000), Hello()]),
    ]


def _held_doses_script() -> list:
    """The host's doses while a reset bridge waits for its resync (Review Focus 2)."""
    resync = 700_000 + RESYNC_LIT_US + TICK_US
    script, t = [], 200
    for at in (100_000, 240_000, 460_000, 760_000, 1_000_000, resync - TICK_US, resync):
        script += [("wait", at - t), Dose(1)]
        t = at + TICK_US
    return script


def _busy_script() -> tuple[int, list]:
    """(end_us, script): 120 random host items spaced by random waits."""
    rng = random.Random(7)
    msgs = [OPEN, CLOSE, Heartbeat(), Dose(1), Dose(3), Dose(15), Code(5), Hello()]
    script, t = [LIT], T0
    for _ in range(120):
        script.append(rng.choice(msgs))
        wait = rng.choice([0, 1_000, 30_000, 70_000, 300_000])
        script.append(("wait", wait))
        t += TICK_US + wait
    return t + 500_000, script


GAPS_US = (36_000, 50_000, 61_000, 400_000)
GLITCHES_US = (20_000, 35_000, 35_100, 36_000)


class ChaosBox:
    """A randomised, revs-aware wl-juicer for the seeded scenarios. Each request
    the dose line makes (it drops one now and then: an anomaly) is served after
    an idle gap drawn from GAPS_US, by a dark whose length is drawn from the
    revs' dose window: min_dose - 100 us (not a dose), min_dose, the middle,
    T_fault - 100 us (a dose), T_fault (a fault, which explains). With small
    probabilities the dark holds a lit glitch from GLITCHES_US (a bridged run,
    or a split dark), or runs on past T_fault (a fault: ruling K, a write-off)."""

    def __init__(self, rng: random.Random, first_fault: bool = False):
        self.rng = rng
        self.first_fault = first_fault      # the first dark is a fault, for ruling K
        self.queue = 0
        self.lit_since = 0
        self.gap = rng.choice(GAPS_US)
        self.dark_until: int | None = None
        self.glitch: tuple[int, int] | None = None

    def _length(self, now: int, revs: int) -> int:
        lo, hi = MIN_DOSE_US[revs], T_FAULT_US[revs]
        if self.first_fault:
            self.first_fault, length = False, hi + 100_000
        elif self.rng.random() < 0.15:
            length = hi + self.rng.choice((100_000, 200_000, 300_000))
        else:
            length = self.rng.choice((lo - 100, lo, (lo + hi) // 200 * 100, hi - 100, hi))
        self.glitch = None
        if self.rng.random() < 0.12:
            g = self.rng.choice(GLITCHES_US)
            room = length - g - 100_000
            if room > 0:
                at = now + 50_000 + self.rng.randrange(0, room, TICK_US)
                self.glitch = (at, at + g)
        return length

    def dark(self, now: int, revs: int | None = None) -> bool:
        if self.dark_until is not None:
            if now < self.dark_until:
                return not (self.glitch and self.glitch[0] <= now < self.glitch[1])
            self.dark_until = self.glitch = None
            self.lit_since, self.gap = now, self.rng.choice(GAPS_US)
        if self.queue and now - self.lit_since >= self.gap:
            self.queue -= 1
            self.dark_until = now + self._length(now, revs or 1)
            return True
        return False

    def request(self) -> None:
        if self.rng.random() >= 0.06:
            self.queue = min(15, self.queue + 1)


def _dose_window_scenario(revs: int) -> _Scenario:
    """The four edges of the dose window at `revs`, on three pulses. The first
    is owed across two darks: min_dose - 100 us (not a dose: it stays owed)
    and, 100 ms later, T_fault (a fault: it explains the pulse, and the resync
    writes it off). The second and third each get one: min_dose and
    T_fault - 100 us, both doses. Each Dose waits until the last pulse is
    resolved (R106). Ends witnessed 2, written off 1. (Before R106 there were
    four pulses, one per dark, and it ended witnessed 2, written off 2.)"""
    lo, hi = MIN_DOSE_US[revs], T_FAULT_US[revs]
    at = [(T0, Session(True, revs)), (T0 + 100, Heartbeat()), (T0 + 200, Dose(1))]
    wit = _dark(T0 + 300, lo - 100) + _dark(T0 + 300 + lo - 100 + 100_000, hi)
    c = T0 + 300 + lo - 100 + 100_000 + hi + RESYNC_LIT_US + 100_000
    for length in (lo, hi - 100):       # lit, nothing owed: the next pulse, 50 ms more lit
        at.append((c, Dose(1)))
        wit += _dark(c + 50_000, length)
        c += 50_000 + length + 100_000
    return _scenario(
        f"dose-window-at-revs-{revs}",
        f"The dose window at revs {revs}. One pulse is owed across a dark of "
        f"{lo - 100} us (not a dose: it stays owed) and a dark of {hi} us (T_fault: a "
        f"fault, which explains it; the resync writes it off). Then one pulse for each "
        f"of {lo} us (min_dose) and {hi - 100} us (T_fault - 100), both doses; each Dose "
        f"waits until nothing is owed (R106). Witnessed 2, written off 1, no anomaly.",
        c + RESYNC_LIT_US, at=at, hb_every=HB, witness=wit)


def _juicer_scenario(name: str, why: str, end_us: int, script=(), *, at=(), box=None,
                     **kw) -> _Scenario:
    """A scenario whose witness is a box's, driven by the oracle's own dose
    line: the host script is fixed, so the run is too. The witness it produced
    is written into the scenario, so the file holds it as plain input. No
    resets (the box would not follow the bridge's clock)."""
    kw.setdefault("hb_every", HB)
    sc = _scenario(name, why, end_us, script, at=at, **kw)
    assert not sc.resets
    box = box or Juicer()
    s, was, level, witness = BridgeState.reset(), False, False, {}
    for i in range(sc.ticks):
        now = i * TICK_US
        dark = box.dark(now, s.revs)
        if dark != level:
            witness[i], level = dark, dark
        rx = decode_frame(sc.frames[i]) if i in sc.frames else None
        s, o = tick(s, Inputs(now, rx, dark, i in sc.barcode, i in sc.drdy, i in sc.closed,
                              i in sc.refused))
        if o.dose_mcu and not was:
            box.request()
        was = o.dose_mcu
    sc.witness = witness
    return sc


def _seeded_scenario(k: int, seed: int) -> _Scenario:
    """Seeded scenario k, drawn from `seed`: random host frames against a
    ChaosBox, which the oracle's own dose line drives. It opens at revs
    k % 4 + 1, and one in three reopens later at random revs. Scenarios 0 and 4
    (revs 1) lead with Dose(15) into a first dark that is a fault: the queue is
    still full when it begins, and ruling K discards it."""
    rng = random.Random(seed)
    junk = [f for f, _, _ in _invalid_frames()] + [encode(Ack(5, 6), seq=77)]
    revs = k % 4 + 1
    end = rng.choice([2_500_000, 3_500_000, 4_500_000]) + 500_000 * (revs - 1)
    t_open = rng.randrange(0, 200_000, TICK_US)
    at = [(t_open, Session(True, revs)), (t_open + 100, Heartbeat())]
    lead = k in (0, 4)
    if lead:
        at.append((T0 + rng.randrange(0, 200_000, TICK_US), Dose(15)))
    for _ in range(rng.randrange(3, 9)):
        at.append((rng.randrange(T0 + 1_000_000 * lead, end - 1_000_000, TICK_US),
                   Dose(rng.choice([1, 2, 3, 15, 15]))))
    for _ in range(rng.randrange(4, 14)):
        t = rng.randrange(0, end, TICK_US)
        roll = rng.random()
        item = (Code(rng.randrange(1 << 16)) if roll < 0.3 else Hello() if roll < 0.45
                else Heartbeat() if roll < 0.55 else rng.choice(junk))
        at.append((t, item))
    if rng.random() < 1 / 3:
        t = rng.randrange(T0, end - 1_000_000, TICK_US)
        at += [(t, Session(False, rng.randrange(0, 5))),
               (t + 1_000, Session(True, rng.randrange(1, 5))),
               (t + 1_100, Heartbeat())]
    return _juicer_scenario(
        f"random-{k:02d}",
        f"Seeded scenario {k} (seed {seed}): opens at revs {revs}; random Doses and "
        f"other frames; the witness is a randomised box's (idle gaps 36/50/61/400 ms; "
        f"darks across the revs' dose window; now and then a dropped request, a "
        f"20/35.0/35.1/36 ms lit glitch, or a fault dark).",
        end, at=at, box=ChaosBox(random.Random(rng.randrange(1 << 30)), first_fault=lead),
        hb_every=rng.choice([250_000, 250_000, 600_000]),
        barcode_every=rng.choice([1_000_000, 1_000_000, 3_000_000]),
        drdy_every=rng.choice([None, 25_000, 100_000]))


# One seed per scenario. Chosen by trying POLICY_SEED + 1000 k + 0, 1, 2, ... for each
# scenario in turn and keeping the first that raises a pulse and witnesses a
# dose; the set as a whole then covers a write-off, an anomaly, a late pulse, a
# ruling K discard, a bridged run and a dose at each revs (tests hold all of it).
# Searched again for R106, which refuses a Dose while one is owed: scenario 8's
# offset 0 then raised a pulse and witnessed no dose (now 2), and scenario 9's
# offset 0 now qualifies (was 1). The other eighteen are unchanged.
SEED_OFFSETS = (1, 0, 0, 1, 2, 0, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0)


def _random_scenarios(n: int) -> list[_Scenario]:
    return [_seeded_scenario(k, POLICY_SEED + 1000 * k + SEED_OFFSETS[k]) for k in range(n)]


def policy_vectors() -> dict:
    scenarios = _fixed_scenarios() + _random_scenarios(20)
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
            "DOSE_QUEUE": policy.DOSE_QUEUE,
            "RECORDER_TIMEOUT_US": policy.RECORDER_TIMEOUT_US,
            "WITNESS_FAULT_US": WITNESS_FAULT_US,
            "GLITCH_LIT_MAX_US": GLITCH_LIT_MAX_US,
            "READY_LIT_US": READY_LIT_US,
            "RESYNC_LIT_US": RESYNC_LIT_US,
            "MIN_DOSE_US": {str(r): v for r, v in MIN_DOSE_US.items()},   # by revs
            "T_FAULT_US": {str(r): v for r, v in T_FAULT_US.items()},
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
