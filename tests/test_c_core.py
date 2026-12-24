"""The C bridge core (firmware/core/bridge_core.c), built for the host and
held to the Python oracle: the protocol and policy vector files (protocol
2: protocol-v3.json and policy-v3.json), a scripted differential run against
policy.tick, a seeded differential run of the witness decoder against
witness.step, the controller's extra invariants on every scenario, and a
decode fuzz against decode_frame (also run under AddressSanitizer and UBSan
where the compiler has them).

The library is loaded with ctypes. Its struct layouts are mirrored below and
checked field by field against offsetof() from the C side (bc_host.c)."""

from __future__ import annotations

import ctypes
import json
import os
import random
import re
import shutil
import struct
import subprocess
import sys
from ctypes import (
    POINTER, Structure, Union, byref, c_bool, c_char_p, c_int, c_int32, c_size_t,
    c_uint8, c_uint16, c_uint32, c_uint64, c_void_p,
)
from dataclasses import replace
from functools import cache
from pathlib import Path

import pytest

from wl_xarcade.bridge import policy, witness
from wl_xarcade.bridge.policy import BridgeState, Inputs, tick
from wl_xarcade.bridge.protocol import (
    PROTOCOL_VERSION, Ack, Code, DecodeError, Dose, Heartbeat, Hello, LightPattern, NackReason,
    Session, State, _cobs_encode, crc16_ccitt_false, decode_frame, encode,
)
from wl_xarcade.bridge.vectors import ChaosBox, msg_to_json
from wl_xarcade.bridge.witness import WitnessState

ROOT = Path(__file__).resolve().parent.parent
HOST = ROOT / "firmware" / "host"
BUILD = HOST / "build"
VECTORS = ROOT / "docs" / "bridge-vectors"
SO = "dylib" if sys.platform == "darwin" else "so"

# The most frames one tick sends: a Code's Ack, ruling N's State before an
# open's reset, the frame's answer, and step 7's State.
TX_MAX = 4
TYPES = {"Hello": 0x01, "Session": 0x02, "Heartbeat": 0x03, "Code": 0x04, "Dose": 0x05,
         "Ack": 0x80, "HelloAck": 0x81, "Scale": 0x82, "State": 0x83, "Nack": 0x8F}
TYPE_NAMES = {v: k for k, v in TYPES.items()}
REASONS = ["", "BAD_VERSION", "NOT_OPEN", "NOT_ARMED", "K_RANGE", "QUEUE_FULL", "BAD_ARG",
           "JUICER_NOT_READY", "REVS_UNKNOWN", "CODE_REFUSED"]
LIGHTS = ["OFF", "GREEN_SLOW", "AMBER_IDLE", "RED_FAST"]
ERRORS = {-1: "cobs", -2: "short", -3: "crc", -4: "bad_version", -5: "unknown_type",
          -6: "bad_length", -7: "bad_arg"}
STATE_FLAGS = ("armed", "session", "hb_ok", "recorder_ok", "witness_fault", "juicer_ready",
               "witness_anomaly")
STATE_COUNTS = ("owed", "witnessed", "unwitnessed", "last_witness_us")
# bc_witness_event_t.kind; 0 is no event.
EVENT_KINDS = [None, "dose", "dark_explains", "dark_other"]


# --- ctypes mirrors of bridge_core.h --------------------------------------------------

class CSession(Structure):
    _fields_ = [("open", c_bool), ("revs", c_uint8)]


class CCode(Structure):
    _fields_ = [("word", c_uint16)]


class CDose(Structure):
    _fields_ = [("k", c_uint8)]


class CHelloAck(Structure):
    _fields_ = [("proto", c_uint8), ("fw", c_uint32), ("board_rev", c_uint8)]


class CAck(Structure):
    _fields_ = [("seq", c_uint16), ("t_mcu_us", c_uint64)]


class CNack(Structure):
    _fields_ = [("seq", c_uint16), ("reason", c_uint8)]


class CScale(Structure):
    _fields_ = [("index", c_uint32), ("ch0", c_int32), ("ch1", c_int32), ("status", c_uint8)]


class CStateMsg(Structure):
    _fields_ = [("armed", c_bool), ("session", c_bool), ("hb_ok", c_bool),
                ("recorder_ok", c_bool), ("witness_fault", c_bool), ("juicer_ready", c_bool),
                ("witness_anomaly", c_bool), ("light", c_uint8), ("owed", c_uint8),
                ("witnessed", c_uint32), ("unwitnessed", c_uint16),
                ("last_witness_us", c_uint64)]


class CPayload(Union):
    _fields_ = [("session", CSession), ("code", CCode), ("dose", CDose),
                ("hello_ack", CHelloAck), ("ack", CAck), ("nack", CNack),
                ("scale", CScale), ("state", CStateMsg)]


class CMsg(Structure):
    _fields_ = [("type", c_uint8), ("u", CPayload)]


class CFrame(Structure):
    _fields_ = [("has_header", c_bool), ("seq", c_uint16), ("type", c_uint8), ("msg", CMsg)]


class CWitness(Structure):
    _fields_ = [("dark", c_bool), ("dark_start_us", c_uint64), ("has_lit_start", c_bool),
                ("lit_start_us", c_uint64), ("prev_lit_long", c_bool), ("glitched", c_bool)]


class CWitnessEvent(Structure):
    _fields_ = [("kind", c_uint8), ("start_us", c_uint64), ("end_us", c_uint64)]


class CState(Structure):
    _fields_ = [("fw", c_uint32), ("board_rev", c_uint8), ("session", c_bool),
                ("armed", c_bool), ("hb_lost", c_bool), ("opened_us", c_uint64),
                ("has_last_hb", c_bool), ("last_hb_us", c_uint64),
                ("has_last_barcode", c_bool), ("last_barcode_us", c_uint64),
                ("wit", CWitness), ("revs", c_uint8), ("owed", c_uint8),
                ("owed_unknown", c_bool), ("has_owed_floor", c_bool), ("owed_floor", c_uint8),
                ("has_last_send", c_bool), ("last_send_us", c_uint64),
                ("resync_done", c_bool), ("witnessed", c_uint32), ("unwitnessed", c_uint16),
                ("last_witness_us", c_uint64), ("anomaly", c_bool),
                ("queued", c_uint8), ("pulse_high", c_bool), ("rise_us", c_uint64),
                ("fall_us", c_uint64), ("sample_index", c_uint32),
                ("has_code_ack", c_bool), ("code_ack_seq", c_uint16),
                ("has_last_state", c_bool), ("last_state", CStateMsg),
                ("last_state_us", c_uint64)]


class CInputs(Structure):
    _fields_ = [("now_us", c_uint64), ("rx_frame", POINTER(c_uint8)), ("rx_len", c_size_t),
                ("witness_high", c_bool), ("barcode_edge", c_bool), ("adc_drdy", c_bool),
                ("port_closed", c_bool), ("code_refused", c_bool)]


class COutputs(Structure):
    _fields_ = [("n_tx", c_uint8), ("tx", CMsg * TX_MAX), ("has_code_word", c_bool),
                ("code_word", c_uint16), ("strobe", c_bool), ("dose_mcu", c_bool),
                ("dose_oe", c_bool), ("adc_run", c_bool), ("light", c_uint8),
                ("has_scale_index", c_bool), ("scale_index", c_uint32)]


class CFact(Structure):
    _fields_ = [("name", c_char_p), ("value", c_uint64)]


MIRRORS = {"bc_session_t": CSession, "bc_code_t": CCode, "bc_dose_t": CDose,
           "bc_hello_ack_t": CHelloAck, "bc_ack_t": CAck, "bc_nack_t": CNack,
           "bc_scale_t": CScale, "bc_state_msg_t": CStateMsg, "bc_payload_t": CPayload,
           "bc_msg_t": CMsg, "bc_frame_t": CFrame, "bc_witness_t": CWitness,
           "bc_witness_event_t": CWitnessEvent, "bc_state_t": CState,
           "bc_inputs_t": CInputs, "bc_outputs_t": COutputs}


# --- building and loading -------------------------------------------------------------

def _make(target: str) -> None:
    r = subprocess.run(["make", "-C", str(HOST), target], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"make {target} failed:\n{r.stdout}\n{r.stderr}")


def build_host_lib() -> str:
    _make("lib")
    return str(BUILD / f"libbridge_core.{SO}")


@cache
def lib() -> ctypes.CDLL:
    so = ctypes.CDLL(build_host_lib())
    so.bc_decode.argtypes = [c_char_p, c_size_t, POINTER(CMsg)]
    so.bc_decode.restype = c_int
    so.bc_decode_frame.argtypes = [c_char_p, c_size_t, POINTER(CFrame)]
    so.bc_decode_frame.restype = c_int
    so.bc_encode.argtypes = [POINTER(CMsg), c_uint16, c_char_p, c_size_t]
    so.bc_encode.restype = c_size_t
    so.bc_reset.argtypes = [POINTER(CState)]
    so.bc_reset.restype = None
    so.bc_tick.argtypes = [POINTER(CState), POINTER(CInputs), POINTER(COutputs)]
    so.bc_tick.restype = None
    so.bc_host_facts.argtypes = [POINTER(c_size_t)]
    so.bc_host_facts.restype = POINTER(CFact)
    so.bc_witness_reset.argtypes = [POINTER(CWitness), c_uint64]
    so.bc_witness_reset.restype = None
    so.bc_witness_step.argtypes = [POINTER(CWitness), c_uint64, c_bool, c_uint8,
                                   POINTER(CWitnessEvent)]
    so.bc_witness_step.restype = c_bool
    so.bc_witness_lit_for.argtypes = [POINTER(CWitness), c_uint64]
    so.bc_witness_lit_for.restype = c_uint64
    so.bc_witness_dark_for.argtypes = [POINTER(CWitness), c_uint64]
    so.bc_witness_dark_for.restype = c_uint64
    so.bc_witness_fault.argtypes = [POINTER(CWitness), c_uint64, c_uint8]
    so.bc_witness_fault.restype = c_bool
    return so


@cache
def facts() -> dict[str, int]:
    n = c_size_t()
    table = lib().bc_host_facts(byref(n))
    return {table[i].name.decode(): table[i].value for i in range(n.value)}


def _int_keys(constants: dict) -> dict:
    """JSON keys are strings: the window tables' revs keys become ints again."""
    return {k: ({int(r): v for r, v in val.items()} if isinstance(val, dict) else val)
            for k, val in constants.items()}


@cache
def vectors(which: str) -> dict:
    d = json.loads((VECTORS / f"{which}-v3.json").read_text())
    if "constants" in d:
        d["constants"] = _int_keys(d["constants"])
    return d


# --- messages between JSON (the vector files' form) and C -----------------------------

def msg_to_c(m: dict) -> CMsg:
    c = CMsg()
    t = m["type"]
    c.type = TYPES[t]
    if t == "Session":
        c.u.session.open, c.u.session.revs = m["open"], m["revs"]
    elif t == "Code":
        c.u.code.word = m["word"]
    elif t == "Dose":
        c.u.dose.k = m["k"]
    elif t == "HelloAck":
        c.u.hello_ack.proto, c.u.hello_ack.fw = m["proto"], m["fw"]
        c.u.hello_ack.board_rev = m["board_rev"]
    elif t == "Ack":
        c.u.ack.seq, c.u.ack.t_mcu_us = m["seq"], m["t_mcu_us"]
    elif t == "Nack":
        c.u.nack.seq, c.u.nack.reason = m["seq"], REASONS.index(m["reason"])
    elif t == "Scale":
        s = c.u.scale
        s.index, s.ch0, s.ch1, s.status = m["index"], m["ch0"], m["ch1"], m["status"]
    elif t == "State":
        for f in STATE_FLAGS + STATE_COUNTS:
            setattr(c.u.state, f, m[f])
        c.u.state.light = LIGHTS.index(m["light"])
    return c


def msg_from_c(c: CMsg) -> dict:
    t = TYPE_NAMES[c.type]
    out: dict = {"type": t}
    if t == "Session":
        out.update(open=c.u.session.open, revs=c.u.session.revs)
    elif t == "Code":
        out["word"] = c.u.code.word
    elif t == "Dose":
        out["k"] = c.u.dose.k
    elif t == "HelloAck":
        h = c.u.hello_ack
        out.update(proto=h.proto, fw=h.fw, board_rev=h.board_rev)
    elif t == "Ack":
        out.update(seq=c.u.ack.seq, t_mcu_us=c.u.ack.t_mcu_us)
    elif t == "Nack":
        out.update(seq=c.u.nack.seq, reason=REASONS[c.u.nack.reason])
    elif t == "Scale":
        s = c.u.scale
        out.update(index=s.index, ch0=s.ch0, ch1=s.ch1, status=s.status)
    elif t == "State":
        out.update({f: getattr(c.u.state, f) for f in STATE_FLAGS})
        out["light"] = LIGHTS[c.u.state.light]
        out.update({f: getattr(c.u.state, f) for f in STATE_COUNTS})
    return out


def c_encode(m: dict, seq: int) -> bytes:
    buf = ctypes.create_string_buffer(64)
    n = lib().bc_encode(byref(msg_to_c(m)), seq, buf, len(buf))
    return buf.raw[:n]


def c_decode_frame(frame: bytes) -> tuple[int, CFrame]:
    out = CFrame()
    return lib().bc_decode_frame(frame, len(frame), byref(out)), out


def c_decode_kind(frame: bytes) -> str | None:
    msg = CMsg()
    rc = lib().bc_decode(frame, len(frame), byref(msg))
    return ERRORS[rc] if rc else None


def c_decode_as_oracle(frame: bytes):
    """bc_decode_frame's result in decode_frame's shape: (seq, msg-json) or
    (kind, seq, type) for an error."""
    rc, f = c_decode_frame(frame)
    if rc == 0:
        assert f.has_header and f.type == f.msg.type
        return f.seq, msg_from_c(f.msg)
    if f.has_header:
        return ERRORS[rc], f.seq, f.type
    return ERRORS[rc], None, None


def oracle_decode(frame: bytes):
    got = decode_frame(frame)
    if isinstance(got, DecodeError):
        return got.kind, got.seq, got.type
    return got[0], msg_to_json(got[1])


# --- running the tick -----------------------------------------------------------------

def outputs_from_c(o: COutputs) -> dict:
    assert o.n_tx <= TX_MAX
    return {"tx": [msg_from_c(o.tx[j]) for j in range(o.n_tx)],
            "code_word": o.code_word if o.has_code_word else None,
            "strobe": o.strobe, "dose_mcu": o.dose_mcu, "dose_oe": o.dose_oe,
            "adc_run": o.adc_run, "light": LIGHTS[o.light],
            "scale_index": o.scale_index if o.has_scale_index else None}


def outputs_from_oracle(o) -> dict:
    return {"tx": [msg_to_json(m) for m in o.tx], "code_word": o.code_word,
            "strobe": o.strobe, "dose_mcu": o.dose_mcu, "dose_oe": o.dose_oe,
            "adc_run": o.adc_run, "light": o.light.name, "scale_index": o.scale_index}


# Note §4: "The queue holds 15 pulses, counting the one in progress", wl-juicer's own
# depth. A literal, not policy.DOSE_QUEUE, so a change to the constant cannot move it.
IN_FLIGHT_MAX = 15


def in_flight(state) -> int:
    """Pulses queued plus the one HIGH, from an oracle BridgeState or a CState."""
    return state.queued + (1 if state.pulse_high else 0)


class HostAccount:
    """Ruling N, as the host sees it: no counter change is invisible. From the
    State stream alone, the host's sum is the counts of every session it has
    reopened (witnessed + unwitnessed as last reported before the open's
    Ack), plus the current session's, plus owed. A pulse adds 1 to owed, a
    dose witnessed moves 1 to witnessed, a write-off moves owed to
    unwitnessed, so after every tick that sum less the pulses sent is
    constant from the first State after a reset. A saturated counter breaks
    the sum, so the check stops there."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.base, self.off, self.high = None, False, False
        self.closed = self.wu = self.owed = self.sends = 0

    def tick(self, where, tx: list[dict], dose_mcu: bool, open_seq: int | None) -> None:
        if self.off:
            return
        self.sends += dose_mcu and not self.high
        self.high = dose_mcu
        answers = [m for m in tx if m["type"] in ("Ack", "Nack")]
        opened = (open_seq is not None and answers and answers[-1]["type"] == "Ack"
                  and answers[-1]["seq"] == open_seq)       # the frame's answer is last
        for m in tx:
            if opened and m is answers[-1]:
                self.closed, self.wu = self.closed + self.wu, 0
            elif m["type"] == "State":
                if m["unwitnessed"] == 0xFFFF or m["witnessed"] == 0xFFFF_FFFF:
                    self.off = True
                    return
                self.wu, self.owed = m["witnessed"] + m["unwitnessed"], m["owed"]
                if self.base is None:
                    self.base = self.closed + self.wu + self.owed - self.sends
        if self.base is not None:
            assert self.closed + self.wu + self.owed - self.sends == self.base, \
                (where, self.closed, self.wu, self.owed, self.sends, self.base)


def open_seq_of(frame: bytes | None) -> int | None:
    """The seq of `frame` if it is a Session open, else None."""
    if frame is None:
        return None
    got = decode_frame(frame)
    if isinstance(got, DecodeError) or not (isinstance(got[1], Session) and got[1].open):
        return None
    return got[0]


def dose_of(frame: bytes | None) -> tuple[int, int] | None:
    """(seq, k) if `frame` is a Dose, else None."""
    if frame is None:
        return None
    got = decode_frame(frame)
    if isinstance(got, DecodeError) or not isinstance(got[1], Dose):
        return None
    return got[0], got[1].k


class OneReward:
    """R106, on an oracle BridgeState or a CState after each tick: a Dose(k)
    is Acked only with nothing owed or queued, so the tick that Acks it ends
    with exactly k between queued and owed (step 6 only moves a pulse from
    one to the other); and on every tick queued + owed is at most the last
    Acked k since the reset, R78's "at most the last reward's k"."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.last_k = 0

    def tick(self, where, tx: list[dict], frame: bytes | None, state) -> None:
        dose = dose_of(frame)
        if dose is not None and any(m["type"] == "Ack" and m["seq"] == dose[0] for m in tx):
            self.last_k = dose[1]
            assert committed(state) == self.last_k, (where, state.queued, state.owed, dose)
        assert committed(state) <= self.last_k, (where, state.queued, state.owed, self.last_k)


def committed(state) -> int:
    """Protocol 2's cap quantity (ruling I): pulses queued, not started, plus
    owed. A HIGH pulse is in owed from its leading edge."""
    return state.queued + state.owed


def cwitness_from(w: WitnessState) -> CWitness:
    c = CWitness()
    c.dark, c.prev_lit_long, c.glitched = w.dark, w.prev_lit_long, w.glitched
    c.dark_start_us = w.dark_start_us if w.dark_start_us is not None else 0
    c.has_lit_start = w.lit_start_us is not None
    c.lit_start_us = w.lit_start_us if w.lit_start_us is not None else 0
    return c


def witness_matches(c: CWitness, w: WitnessState) -> bool:
    """The C decoder state equals the oracle's. dark_start_us is meaningful
    only while dark (None in the oracle otherwise), lit_start_us only while
    has_lit_start."""
    return (c.dark == w.dark and c.prev_lit_long == w.prev_lit_long
            and c.glitched == w.glitched
            and (not w.dark or c.dark_start_us == w.dark_start_us)
            and (w.dark or w.dark_start_us is None)
            and c.has_lit_start == (w.lit_start_us is not None)
            and (w.lit_start_us is None or c.lit_start_us == w.lit_start_us))


def cstate_from(s: BridgeState) -> CState:
    """An oracle BridgeState as the C state, for tests that start both from
    an injected state (as test_policy.py's injected-state tests do)."""
    c = CState()
    lib().bc_reset(byref(c))
    for name in ("fw", "board_rev", "session", "armed", "hb_lost", "opened_us", "owed",
                 "owed_unknown", "resync_done", "witnessed", "unwitnessed", "last_witness_us",
                 "anomaly", "queued", "pulse_high", "rise_us", "fall_us", "sample_index",
                 "last_state_us"):
        setattr(c, name, getattr(s, name))
    for name in ("last_hb_us", "last_barcode_us", "last_send_us", "code_ack_seq"):
        value = getattr(s, name)
        has = "has_code_ack" if name == "code_ack_seq" else "has_" + name[:-3]
        setattr(c, has, value is not None)
        setattr(c, name, value if value is not None else 0)
    c.has_owed_floor = s.owed_floor is not None
    c.owed_floor = s.owed_floor if s.owed_floor is not None else 0
    c.revs = s.revs if s.revs is not None else 0
    c.wit = cwitness_from(s.wit)
    c.has_last_state = s.last_state is not None
    if s.last_state is not None:
        c.last_state = msg_to_c(msg_to_json(s.last_state)).u.state
    return c


class CBridge:
    """One bridge_core instance driven tick by tick."""

    def __init__(self) -> None:
        self.so = lib()
        self.state, self.inp, self.out = CState(), CInputs(), COutputs()
        self.so.bc_reset(byref(self.state))
        self.max_tx = 0

    def reset(self) -> None:
        self.so.bc_reset(byref(self.state))

    def tick_raw(self, now: int, frame: bytes | None, witness: bool, barcode: bool,
                 drdy: bool, closed: bool = False, refused: bool = False) -> bytes:
        inp = self.inp
        inp.port_closed, inp.code_refused = closed, refused
        inp.now_us, inp.witness_high, inp.barcode_edge, inp.adc_drdy = now, witness, barcode, drdy
        if frame is None:
            inp.rx_frame, inp.rx_len = None, 0
            self.so.bc_tick(byref(self.state), byref(inp), byref(self.out))
        else:
            buf = ctypes.create_string_buffer(frame, len(frame))
            inp.rx_frame, inp.rx_len = ctypes.cast(buf, POINTER(c_uint8)), len(frame)
            self.so.bc_tick(byref(self.state), byref(inp), byref(self.out))
        self.max_tx = max(self.max_tx, self.out.n_tx)
        return ctypes.string_at(ctypes.addressof(self.out), ctypes.sizeof(self.out))

    def tick(self, now: int, frame: bytes | None = None, witness: bool = False,
             barcode: bool = False, drdy: bool = False, closed: bool = False,
             refused: bool = False) -> dict:
        self.tick_raw(now, frame, witness, barcode, drdy, closed, refused)
        return outputs_from_c(self.out)


def c_run(sc: dict) -> list[dict]:
    """A policy scenario through the C core, returned run-length coded the way
    the vector file codes it: a full record whenever the outputs change. The
    C output struct is zeroed by bc_tick, so a tick whose bytes equal the last
    tick's has the same outputs and is not decoded."""
    inputs = {r["i"]: r for r in sc["inputs"]}
    tick_us = sc["tick_us"]
    br = CBridge()
    base, level = 0, False
    records: list[dict] = []
    prev_raw, prev, cur = None, None, None
    account, one = HostAccount(), OneReward()
    for i in range(sc["ticks"]):
        r = inputs.get(i)
        frame, edge, drdy, closed, refused = None, False, False, False, False
        if r is not None:
            if r.get("reset"):
                br.reset()
                account.reset()
                one.reset()
                base = i
            level = r.get("witness_high", level)
            if "frame_hex" in r:
                frame = bytes.fromhex(r["frame_hex"])
            edge, drdy = r.get("barcode_edge", False), r.get("adc_drdy", False)
            closed, refused = r.get("port_closed", False), r.get("code_refused", False)
        raw = br.tick_raw((i - base) * tick_us, frame, level, edge, drdy, closed, refused)
        assert in_flight(br.state) <= IN_FLIGHT_MAX, (sc["name"], i)
        assert committed(br.state) <= policy.DOSE_QUEUE, (sc["name"], i)
        if raw != prev_raw:
            cur = outputs_from_c(br.out)
            if cur != prev:
                records.append({"i": i, **cur})
                prev = cur
            prev_raw = raw
        account.tick((sc["name"], i), cur["tx"], cur["dose_mcu"], open_seq_of(frame))
        one.tick((sc["name"], i), cur["tx"], frame, br.state)
    assert br.max_tx <= TX_MAX
    return records


@cache
def c_runs() -> dict[str, list[dict]]:
    return {sc["name"]: c_run(sc) for sc in vectors("policy")["scenarios"]}


def expand(records: list[dict], ticks: int) -> list[dict]:
    at = {r["i"]: r for r in records}
    out, cur = [], None
    for i in range(ticks):
        cur = at.get(i, cur)
        out.append(cur)
    return out


# --- the brief's two tests ------------------------------------------------------------

def test_c_matches_protocol_vectors():
    for v in vectors("protocol")["valid"]:
        assert c_encode(v["msg"], v["seq"]).hex() == v["frame_hex"], v
        assert c_decode_as_oracle(bytes.fromhex(v["frame_hex"])) == (v["seq"], v["msg"]), v
    for v in vectors("protocol")["invalid"]:
        assert c_decode_kind(bytes.fromhex(v["frame_hex"])) == v["kind"], v["why"]
        assert c_decode_as_oracle(bytes.fromhex(v["frame_hex"])) == \
            oracle_decode(bytes.fromhex(v["frame_hex"])), v["why"]


def test_c_matches_policy_vectors():
    for sc in vectors("policy")["scenarios"]:
        assert c_runs()[sc["name"]] == sc["outputs"], sc["name"]  # every tick, every field


# --- the C side agrees with this file and with the oracle's constants ----------------

def test_struct_layouts_match_the_ctypes_mirrors():
    f = facts()
    for cname, mirror in MIRRORS.items():
        assert f[f"sizeof {cname}"] == ctypes.sizeof(mirror), cname
        for field, *_ in mirror._fields_:
            assert f[f"{cname}.{field}"] == getattr(mirror, field).offset, (cname, field)


def test_constants_match_the_oracle():
    f = facts()
    assert vectors("policy")["protocol_version"] == vectors("protocol")["protocol_version"] == 3
    constants = vectors("policy")["constants"]
    for name in ("GLITCH_LIT_MAX_US", "READY_LIT_US", "RESYNC_LIT_US", "MIN_DOSE_US",
                 "T_FAULT_US", "WITNESS_FAULT_US"):
        assert constants[name] == getattr(witness, name), name   # the header is the oracle's
    for name, value in constants.items():
        if isinstance(value, dict):         # a window table, by revs 1..4
            assert set(value) == {1, 2, 3, 4}, name
            for revs, v in value.items():
                assert f[f"BC_{name}[{revs}]"] == v, (name, revs)
        else:
            assert f[f"BC_{name}"] == value, name
    assert f["BC_PROTOCOL_VERSION"] == PROTOCOL_VERSION == 3
    assert f["BC_TX_MAX"] == TX_MAX
    assert f["BC_FRAME_MAX"] == 25      # State v2, the note's largest frame on the wire
    assert f["BC_INNER_MAX"] == 23      # 4 header + 17 State payload + 2 CRC
    assert f["BC_REVS_MIN"] == policy.REVS_MIN == 1
    assert f["BC_REVS_MAX"] == policy.REVS_MAX == 4
    assert f["BC_UNWITNESSED_MAX"] == policy.UNWITNESSED_MAX == 0xFFFF
    assert f["BC_WITNESSED_MAX"] == policy.WITNESSED_MAX == 0xFFFF_FFFF
    for reason in NackReason:
        assert f[f"BC_NACK_{reason.name}"] == reason.value, reason
    assert f["BC_NACK_JUICER_NOT_READY"] == 7 and f["BC_NACK_REVS_UNKNOWN"] == 8
    assert REASONS == ["", *(r.name for r in NackReason)]
    for kind in EVENT_KINDS[1:]:
        assert f[f"BC_WIT_{kind.upper()}"] == EVENT_KINDS.index(kind), kind
    assert f["BC_WIT_NONE"] == 0


def test_encode_refuses_what_the_oracle_refuses():
    assert c_encode({"type": "Dose", "k": 0}, 1) == b""
    assert c_encode({"type": "Dose", "k": 16}, 1) == b""
    c = msg_to_c({"type": "Nack", "seq": 1, "reason": "BAD_ARG"})
    for reason in (0, 10, 255):
        c.u.nack.reason = reason
        assert lib().bc_encode(byref(c), 1, ctypes.create_string_buffer(64), 64) == 0
    for reason in (7, 8, 9):                # protocol 2's two new reasons and 3's go out
        c.u.nack.reason = reason
        assert lib().bc_encode(byref(c), 1, ctypes.create_string_buffer(64), 64) == 11
    c = msg_to_c(msg_to_json(State(False, False, False, False, False, False, False,
                                   LightPattern.OFF, 0, 0, 0, 0)))
    c.u.state.light = 4
    assert lib().bc_encode(byref(c), 1, ctypes.create_string_buffer(64), 64) == 0
    c = CMsg()
    c.type = 0x84
    assert lib().bc_encode(byref(c), 1, ctypes.create_string_buffer(64), 64) == 0


def test_encode_respects_its_buffer():
    m = msg_to_c({"type": "Scale", "index": 1, "ch0": -1, "ch1": 1, "status": 0})
    want = c_encode({"type": "Scale", "index": 1, "ch0": -1, "ch1": 1, "status": 0}, 7)
    assert len(want) == 21
    for cap in range(len(want)):
        guard = ctypes.create_string_buffer(b"\xaa" * 64, 64)
        assert lib().bc_encode(byref(m), 7, guard, cap) == 0, cap
        assert guard.raw[cap:] == b"\xaa" * (64 - cap), cap   # nothing past cap
    buf = ctypes.create_string_buffer(len(want))
    assert lib().bc_encode(byref(m), 7, buf, len(want)) == len(want)
    assert buf.raw == want


def test_decode_zeroes_its_output_on_every_error():
    """A message that fails is all zero, not a half-built one: a frame whose
    header passed but whose payload is out of range (BAD_ARG) used to leave
    the type and the fields read so far in *out."""
    def frame(inner: bytes, crc: bool = True) -> bytes:
        return _cobs_encode(_with_crc(inner) if crc else inner) + b"\0"
    v = PROTOCOL_VERSION
    cases = [
        ("bad_arg", frame(bytes([v, TYPES["Dose"], 9, 0, 0]))),              # k = 0
        ("bad_arg", frame(bytes([v, TYPES["State"], 1, 0, 0x01, 4]) + bytes(15))),  # light 4
        ("bad_arg", frame(bytes([v, TYPES["State"], 1, 0, 0x80, 1]) + bytes(15))),  # flag 7
        ("bad_arg", frame(bytes([v, TYPES["Session"], 1, 0, 2, 1]))),        # open byte 2
        ("bad_length", frame(bytes([v, TYPES["Dose"], 9, 0]))),
        ("bad_length", frame(bytes([v, TYPES["State"], 1, 0, 0x01, 1]))),    # protocol 1 State
        ("bad_version", frame(bytes([1, TYPES["Dose"], 9, 0, 1]))),          # protocol 1
        ("crc", frame(bytes([v, TYPES["Dose"], 9, 0, 1, 0, 0]), crc=False)),
    ]
    for kind, f in cases:
        msg = CMsg()
        ctypes.memset(byref(msg), 0xA5, ctypes.sizeof(msg))
        assert ERRORS[lib().bc_decode(f, len(f), byref(msg))] == kind
        assert bytes(msg) == bytes(ctypes.sizeof(msg)), kind
        _, fr = c_decode_frame(f)
        assert bytes(fr.msg) == bytes(ctypes.sizeof(fr.msg)), kind
    good = encode(Dose(3), seq=9)
    msg = CMsg()
    assert lib().bc_decode(good, len(good), byref(msg)) == 0
    assert msg.type == TYPES["Dose"] and msg.u.dose.k == 3


# --- the core is plain C: no allocator, no floats, no recursion ----------------------

ALLOWED_EXTERNS = {"memset", "memcpy"}


def _undefined(nm: str, obj: Path) -> set[str]:
    out = subprocess.run([nm, "-u", str(obj)], capture_output=True, text=True, check=True)
    names = {line.split()[-1] for line in out.stdout.splitlines() if line.strip()}
    return {n[1:] if sys.platform == "darwin" and n.startswith("_") else n for n in names}


def test_host_core_object_calls_nothing_but_mem_functions():
    build_host_lib()
    extra = _undefined("nm", BUILD / "bridge_core.o") - ALLOWED_EXTERNS
    assert {n for n in extra if not n.startswith("__stack_chk")} == set()


def test_target_build_has_no_floats_allocator_or_recursion():
    """arm-none-eabi-gcc for the RP2350's Cortex-M33 with soft float: a float
    or 64-bit division would appear as an __aeabi_* call, malloc as itself.
    gcc's call graph shows every frame static and no cycle."""
    if shutil.which("arm-none-eabi-gcc") is None:
        pytest.skip("arm-none-eabi-gcc is not installed")
    _make("cross")
    assert _undefined("arm-none-eabi-nm", BUILD / "bridge_core.m33.o") <= ALLOWED_EXTERNS
    ci = (BUILD / "bridge_core.m33.ci").read_text()
    nodes = {}
    for title, label in re.findall(r'node: \{ title: "([^"]+)" label: "([^"]+)"', ci):
        nodes[title.rsplit(":", 1)[-1]] = label
    edges: dict[str, set[str]] = {}
    for a, b in re.findall(r'edge: \{ sourcename: "([^"]+)" targetname: "([^"]+)"', ci):
        edges.setdefault(a.rsplit(":", 1)[-1], set()).add(b.rsplit(":", 1)[-1])
    for name, label in nodes.items():
        if name not in ALLOWED_EXTERNS:
            assert "(static)" in label, (name, label)    # bounded frame, no alloca/VLA
    def stack(fn: str, path: tuple[str, ...]) -> int:
        assert fn not in path, f"recursion: {path + (fn,)}"
        m = re.search(r"(\d+) bytes", nodes.get(fn, ""))
        own = int(m.group(1)) if m else 0
        return own + max((stack(g, path + (fn,)) for g in edges.get(fn, ())), default=0)
    worst = max(stack(fn, ()) for fn in ("bc_tick", "bc_encode", "bc_decode", "bc_reset"))
    assert worst < 512, worst


# --- the controller's invariants, on the C outputs of every scenario ------------------

def test_c_invariants_hold_on_every_scenario():
    for sc in vectors("policy")["scenarios"]:
        name, tick_us = sc["name"], sc["tick_us"]
        ticks = expand(c_runs()[name], sc["ticks"])
        resets = {r["i"] for r in sc["inputs"] if r.get("reset")}
        doses = {r["i"]: (r["rx"]["seq"], r["rx"]["msg"]["k"]) for r in sc["inputs"]
                 if "rx" in r and r["rx"].get("msg", {}).get("type") == "Dose"}
        rise, low_from, high_prev = None, 0, False
        rises = acked_k = 0
        for i, r in enumerate(ticks):
            if i in resets:
                low_from = i                # the reset counts as a fall
                if rise is not None:        # a reset cuts a HIGH run: no width check
                    rise = None
            # dose_mcu implies dose_oe; strobe iff a code word is present
            assert not (r["dose_mcu"] and not r["dose_oe"]), (name, i)
            assert r["strobe"] == (r["code_word"] is not None), (name, i)
            if i in doses:                  # a Dose is answered on its own tick
                seq, k = doses[i]
                if any(m["type"] == "Ack" and m["seq"] == seq for m in r["tx"]):
                    acked_k += k
            if r["dose_mcu"] and not high_prev:
                rises += 1
                # LOW lasts >= 50 ms between pulses and after a reset
                assert (i - low_from) * tick_us >= policy.DOSE_LOW_MIN_US, (name, i)
                rise = i
            elif not r["dose_mcu"] and high_prev:
                if rise is not None:
                    # HIGH runs exactly 10 ms, unless a reset is inside the run
                    assert (i - rise) * tick_us == policy.DOSE_HIGH_US, (name, rise)
                rise, low_from = None, i
            # the count of rises never exceeds the k Acked for Doses
            assert rises <= acked_k, (name, i)
            high_prev = r["dose_mcu"]


# --- scripted runs, C against the oracle directly --------------------------------------

def run_both(script: dict[int, dict], ticks: int, start_us: int = 0,
             tick_us: int = policy.TICK_US, peak: list[int] | None = None,
             state: BridgeState | None = None, final: list | None = None) -> list[dict]:
    """Feed the same inputs to policy.tick and bc_tick; assert they agree on
    every tick and return the outputs. A script entry may hold "frame" (bytes),
    "reset", "witness_high" (a level that holds), "barcode_edge", "adc_drdy".
    On every tick, both states hold at most IN_FLIGHT_MAX pulses, and queued +
    owed is at most DOSE_QUEUE; `peak`, if given, receives the most either
    held. `state`, if given, is the state both start from instead of reset();
    `final`, if given, receives the two final states (oracle, C). The host's
    accounting (HostAccount, ruling N) holds on every tick, and so does R106
    (OneReward) on both states."""
    s, br = BridgeState.reset(), CBridge()
    if state is not None:
        s, br.state = state, cstate_from(state)
    account = HostAccount()
    one = {"oracle": OneReward(), "C": OneReward()}
    if state is not None:           # what an injected state holds stands for its last reward
        for r in one.values():
            r.last_k = committed(state)
    base, offset, level, outs = 0, start_us, False, []
    peak = peak if peak is not None else [0]
    for i in range(ticks):
        e = script.get(i, {})
        if e.get("reset"):                  # the clock restarts at 0
            s = BridgeState.reset()
            br.reset()
            account.reset()
            for r in one.values():
                r.reset()
            base, offset = i, 0
        level = e.get("witness_high", level)
        frame = e.get("frame")
        now = offset + (i - base) * tick_us
        rx = decode_frame(frame) if frame is not None else None
        s, o = tick(s, Inputs(now, rx, level, e.get("barcode_edge", False),
                              e.get("adc_drdy", False), e.get("port_closed", False),
                              e.get("code_refused", False)))
        want = outputs_from_oracle(o)
        got = br.tick(now, frame, level, e.get("barcode_edge", False), e.get("adc_drdy", False),
                      e.get("port_closed", False), e.get("code_refused", False))
        # The 15-pulse bound, on both states, every tick.
        assert in_flight(s) <= IN_FLIGHT_MAX, ("oracle", i, now, s.queued, s.pulse_high)
        assert in_flight(br.state) <= IN_FLIGHT_MAX, ("C", i, now, br.state.queued)
        assert committed(s) <= policy.DOSE_QUEUE, ("oracle", i, now, s.queued, s.owed)
        assert committed(br.state) <= policy.DOSE_QUEUE, ("C", i, now, br.state.queued)
        assert got == want, (i, now, got, want)
        account.tick(i, got["tx"], got["dose_mcu"], open_seq_of(frame))
        one["oracle"].tick(("oracle", i, now), got["tx"], frame, s)
        one["C"].tick(("C", i, now), got["tx"], frame, br.state)
        outs.append(got)
        peak[0] = max(peak[0], in_flight(s), in_flight(br.state))
    assert br.max_tx <= TX_MAX
    if final is not None:
        final[:] = [s, br.state]
    return outs


# The line is lit from the first tick, so the count is known (rule 4's resync)
# once it has been lit for more than RESYNC_LIT_US: the first tick a Dose is
# accepted.
READY_TICK = policy.RESYNC_LIT_US // policy.TICK_US + 1


def _dose_on_falling_tick(start_us: int):
    """Open (revs 1), arm, and once the juicer is ready, Dose(15). On the tick
    the first pulse falls, Dose(1) is answered (step 5) before the pulse
    generator drops the pulse (step 6), so the pulse still counts: 14 queued
    and 1 owed. R106: the bridge is not idle, so the Dose is JUICER_NOT_READY
    (before R106 the cap answered it, 14 + 1 + 1 > 15, QUEUE_FULL). The
    fallen pulse stays owed until it is witnessed (ruling I), so a Dose(1) on
    the next tick is refused too."""
    first = (policy.DOSE_LOW_MIN_US + policy.TICK_US - 1) // policy.TICK_US
    script = {
        first: {"frame": encode(Session(True, 1), seq=1)},
        first + 1: {"frame": encode(Heartbeat(), seq=2)},
        READY_TICK - 1: {"frame": encode(Dose(15), seq=6)},   # one tick early: not ready
        READY_TICK: {"frame": encode(Dose(15), seq=3)},
    }
    rise = READY_TICK                                   # armed, queued, LOW >= 50 ms
    fall = rise + policy.DOSE_HIGH_US // policy.TICK_US
    script[fall] = {"frame": encode(Dose(1), seq=4)}
    script[fall + 1] = {"frame": encode(Dose(1), seq=5)}
    for i in range(fall + 100):
        if i % 2000 == 0 and i not in script:
            script[i] = {"barcode_edge": True}
    at_fall: list = []
    run_both(script, fall + 1, start_us=start_us, final=at_fall)
    for st in at_fall:                                  # the oracle's, then C's
        assert (st.queued, st.owed, st.pulse_high) == (14, 1, False)
    outs = run_both(script, fall + 100, start_us=start_us)
    assert {"type": "Nack", "seq": 6, "reason": "JUICER_NOT_READY"} in outs[READY_TICK - 1]["tx"]
    assert any(m["type"] == "Ack" and m["seq"] == 3 for m in outs[rise]["tx"])
    assert outs[rise]["dose_mcu"] and not outs[rise - 1]["dose_mcu"]
    assert outs[fall - 1]["dose_mcu"] and not outs[fall]["dose_mcu"]
    assert {"type": "Nack", "seq": 4, "reason": "JUICER_NOT_READY"} in outs[fall]["tx"]
    assert {"type": "Nack", "seq": 5, "reason": "JUICER_NOT_READY"} in outs[fall + 1]["tx"]
    return outs


def test_a_dose_on_a_pulse_falling_tick_is_refused_and_the_pulse_still_counts():
    _dose_on_falling_tick(0)


def test_time_is_64_bit_past_the_u32_wrap():
    # 2**32 us is 71.6 min. Start 5 ms before the first pulse rises (at the
    # juicer-ready tick) so the burst, the queue-full tick and the State
    # period all straddle the wrap.
    _dose_on_falling_tick((1 << 32) - (READY_TICK * policy.TICK_US + 5_000))
    # An armed session whose heartbeats, barcode edges and State period run
    # across the wrap, and a Dose after it: a u32 clock would see the next
    # heartbeat 71.6 min in the past and latch a loss. Protocol 2: the line
    # goes dark for each of the two doses (200 ms, revs 1), so both are
    # witnessed after the wrap and the resync that follows finds nothing owed.
    script = {i: {"frame": encode(Heartbeat(), seq=1 + i // 2500)} for i in range(0, 30_000, 2500)}
    script.update({i: {"barcode_edge": True} for i in range(1, 30_000, 10_000)})
    script[10] = {"frame": encode(Session(True, 1), seq=100)}
    script[12_000] = {"frame": encode(Dose(2), seq=101)}
    for i, dark in ((12_050, True), (14_050, False), (14_550, True), (16_550, False)):
        script.setdefault(i, {})["witness_high"] = dark
    start = (1 << 32) - 1_000_000                   # the wrap is at tick 10_000
    final: list = []
    outs = run_both(script, 30_000, start_us=start, final=final)
    assert outs[12_000]["tx"][0] == {"type": "Ack", "seq": 101,
                                     "t_mcu_us": start + 12_000 * policy.TICK_US}
    assert all(o["light"] == "GREEN_SLOW" for o in outs[2_500:])
    assert sum(1 for a, b in zip(outs, outs[1:]) if b["dose_mcu"] and not a["dose_mcu"]) == 2
    states = [m for o in outs for m in o["tx"] if m["type"] == "State"]
    last_edge = start + 16_550 * policy.TICK_US     # the second dose's lit edge
    assert last_edge > 1 << 32
    assert (states[-1]["witnessed"], states[-1]["owed"], states[-1]["last_witness_us"]) == \
        (2, 0, last_edge)
    oracle, c = final
    assert (c.witnessed, c.owed, c.last_witness_us, c.anomaly) == (2, 0, last_edge, False)
    assert c.last_send_us > 1 << 32 and c.last_send_us == oracle.last_send_us


def test_random_ticks_match_the_oracle():
    """Denser than the vector file's random scenarios: a host frame on about a
    third of the ticks, junk among them, edges and witness toggles. Protocol
    2: opens carry revs 1..4 (and, rarely, 0 or 5: REVS_UNKNOWN), and the
    witness toggles about every 300 ms, so the line has lit runs long enough
    to resync and dark intervals of every class."""
    rng = random.Random(20261209)       # 20261208 no longer held 15 pulses, with protocol 3's frames
    valid = [*(encode(Session(True, r), seq=1) for r in (1, 2, 3, 4)),
             encode(Session(False), seq=2), encode(Heartbeat(), seq=3),
             *(encode(Dose(k), seq=10 + k) for k in (1, 2, 7, 15))]
    rare = [encode(Session(True, 0), seq=4), encode(Session(True, 5), seq=5)]
    junk = [bytes.fromhex(v["frame_hex"]) for v in vectors("protocol")["invalid"]]
    others = [bytes.fromhex(v["frame_hex"]) for v in vectors("protocol")["valid"]]
    script: dict[int, dict] = {}
    level = False
    for i in range(60_000):
        e: dict = {}
        roll = rng.random()
        if roll < 0.20:
            e["frame"] = rng.choice(valid)
        elif roll < 0.25:
            e["frame"] = rng.choice(junk)
        elif roll < 0.30:
            e["frame"] = rng.choice(others)
        elif roll < 0.301:
            e["frame"] = rng.choice(rare)
        if rng.random() < 0.0003:
            level = not level
            e["witness_high"] = level
        if rng.random() < 0.0005:
            e["barcode_edge"] = True
        if rng.random() < 0.01:
            e["adc_drdy"] = True
        if rng.random() < 0.00005:
            e["reset"] = True
        if e:
            script[i] = e
    peak = [0]
    outs = run_both(script, 60_000, peak=peak)
    # The bound is reached, so the per-tick check in run_both is not vacuous here.
    assert peak[0] == IN_FLIGHT_MAX
    # Protocol 2's gates are reached too: each new Nack reason and a witnessed
    # dose. R106: the cap (QUEUE_FULL) cannot fire, so it is no longer in the
    # set; a Dose while one is owed or queued is JUICER_NOT_READY. (The
    # counting itself is policy-v3.json's seeded scenarios.)
    reasons = {m["reason"] for o in outs for m in o["tx"] if m["type"] == "Nack"}
    assert {"JUICER_NOT_READY", "REVS_UNKNOWN"} <= reasons
    assert "QUEUE_FULL" not in reasons
    assert max(m["witnessed"] for o in outs for m in o["tx"] if m["type"] == "State") > 0


@pytest.mark.parametrize("seed", [20261224, 20261225])
def test_random_closings_and_refusals_match_the_oracle(seed):
    """Protocol 3: the port closes at random, on ticks with and without a frame, and words are refused at random, C against the oracle on
    every tick. A host that doses all the time makes the closings meet pulses queued and under way."""
    rng = random.Random(seed)
    noise = [encode(m, seq=i) for i, m in enumerate([Session(True, 2), Session(False), Heartbeat(), Dose(1), Code(3), Code(4), Hello()], 1)]
    cycle, cycles = 6_000, 16                   # a reset, the 350 ms until a Dose is taken, a reward, and the port closing during it
    script: dict[int, dict] = {}
    for c in range(cycles):
        at = c * cycle
        script[at] = {"reset": True, "witness_high": False}
        for k, m in enumerate([Session(True, 1), Heartbeat(), Dose(rng.choice([5, 15]))]):
            script[at + 3_600 + k] = {"frame": encode(m, seq=100 + k)}
        closing = at + 3_603 + rng.choice([rng.randrange(100), rng.randrange(1_800)])       # half of them in the first pulse
        script[closing] = {"port_closed": True, **({"frame": rng.choice(noise)} if rng.random() < 0.5 else {})}
    for i in range(cycle * cycles):
        if i % cycle not in range(3_590, 5_410) and rng.random() < 0.02:
            script.setdefault(i, {}).setdefault("frame", rng.choice(noise))
        if rng.random() < 0.0004:
            script.setdefault(i, {})["port_closed"] = True
        if rng.random() < 0.3:
            script.setdefault(i, {})["code_refused"] = True
    outs = run_both(script, cycle * cycles)
    closed = [i for i in range(1, cycle * cycles) if script.get(i, {}).get("port_closed") and outs[i - 1]["adc_run"]]
    assert sum(outs[i - 1]["dose_mcu"] for i in closed) >= 3 and sum("frame" in script[i] for i in closed) >= 3
    assert {m["reason"] for o in outs for m in o["tx"] if m["type"] == "Nack"} >= {"CODE_REFUSED", "NOT_OPEN"}


def _hb_loss_script(seed: int, ticks: int) -> tuple[dict[int, dict], dict]:
    """M-8 (closes R100's last gap). A host whose heartbeats stop now and then
    for up to 1.5 s, against a box whose witness the oracle's own dose line
    drives, with rare MCU resets. The host opens at random revs, doses at
    random k, and re-arms by close and open some time after a loss; Codes and
    Hellos go between. The witness is a ChaosBox's (idle gaps up to 400 ms,
    darks across the dose window, a dropped request now and then, faults and
    bridged runs). The box keeps its own clock, so a bridge reset does not
    empty it, as wl-juicer's queue survives one. Returns the script, with the
    box's witness written in as plain levels, and what the oracle saw."""
    rng = random.Random(seed)
    box = ChaosBox(random.Random(rng.randrange(1 << 30)))
    s, base, was, level = BridgeState.reset(), 0, False, False
    script: dict[int, dict] = {}
    pending: list = []                               # frames the host has queued to send
    planned: dict[int, Dose] = {}                    # a Dose sent into a silence
    seq = 0
    next_hb = rng.randrange(1, 2_500)
    facts = {"hb_loss_discard": 0, "hb_loss": 0, "resets": 0, "dose": 0, "write_off": 0,
             "anomaly": 0, "acked": 0}
    for i in range(ticks):
        e: dict = {}
        msg = None
        # The host reads State: mostly it doses only when the bridge says
        # juicer_ready, as wl-xcon and the bench do (R101).
        ready = policy.juicer_ready(s, (i - base) * policy.TICK_US)
        if i >= next_hb:
            msg = Heartbeat()
            # Mostly every 250 ms; one gap in eight is drawn from 1.0 to 1.5 s,
            # and into each the host sends a Dose(15) from 50 ms after the last
            # heartbeat, once the bridge is ready, as bench-day's heartbeat-off
            # row does: the loss then finds pulses queued, and discards them.
            if rng.random() < 0.125:
                next_hb = i + rng.randrange(10_000, 15_001)
                planned[i + rng.randrange(500, 5_000)] = Dose(15)
            else:
                next_hb = i + 2_500
        elif i in planned:
            if ready:
                msg = planned.pop(i)
            elif i + 100 < next_hb:                  # try again 10 ms on
                planned[i + 100] = planned.pop(i)
            else:
                del planned[i]
        elif pending:
            msg = pending.pop(0)
        else:
            roll = rng.random()
            if roll < 0.0006 and (ready or rng.random() < 0.2):
                msg = Dose(rng.choice([1, 2, 3, 5, 15]))
            elif roll < 0.0008:
                msg = rng.choice([Code(rng.randrange(1 << 16)), Hello()])
            elif roll < 0.0010 and (s.hb_lost or not s.session or s.anomaly):
                pending = [Session(False), Session(True, rng.randrange(1, 5))]
        if msg is not None:
            seq = seq % 0xFFFF + 1
            e["frame"] = encode(msg, seq=seq)
        if rng.random() < 0.00001:
            e["reset"] = True
            facts["resets"] += 1
            s, base = BridgeState.reset(), i
        if i % 5_000 == 0:
            e["barcode_edge"] = True
        dark = box.dark(i * policy.TICK_US, s.revs)
        if dark != level:
            e["witness_high"] = level = dark
        rx = decode_frame(e["frame"]) if "frame" in e else None
        before = s
        s, o = tick(s, Inputs((i - base) * policy.TICK_US, rx, dark,
                              e.get("barcode_edge", False)))
        if o.dose_mcu and not was:
            box.request()
        was = o.dose_mcu
        if not e.get("reset"):
            lost = s.hb_lost and not before.hb_lost
            facts["hb_loss"] += lost
            facts["hb_loss_discard"] += lost and before.queued > 0
            facts["dose"] += s.witnessed > before.witnessed
            facts["write_off"] += s.unwitnessed > before.unwitnessed
            facts["anomaly"] += s.anomaly and not before.anomaly
        if isinstance(msg, Dose):
            facts["acked"] += any(isinstance(m, Ack) and m.seq == seq for m in o.tx)
        if e:
            script[i] = e
    return script, facts


def test_random_heartbeat_loss_with_a_live_witness_matches_the_oracle():
    """M-8. The 60k-tick run above almost never loses a heartbeat (they are
    ~2 % of its ticks), and the seeded vector scenarios lost theirs (R100).
    This one does, while a box doses: the heartbeat-loss discard, the count
    and the resync meet on random timing, C against the oracle on every tick,
    with the cap, the host's accounting and R106 checked on both states. It
    lives here, not in policy-v3.json, so that file's bytes do not move."""
    ticks = 400_000                                  # 40 s
    script, facts = _hb_loss_script(20261221, ticks)
    run_both(script, ticks)
    # Not vacuous: losses that discard a queue, resets, doses witnessed, and a
    # write-off or an anomaly, all in the one run.
    assert facts["hb_loss"] >= 5 and facts["hb_loss_discard"] >= 2, facts
    assert facts["resets"] >= 1 and facts["dose"] >= 5 and facts["acked"] >= 5, facts
    assert facts["write_off"] + facts["anomaly"] >= 1, facts


# --- the witness decoder, C against witness.py -------------------------------------------

WITNESS_SCRIPTS = 2000


def _witness_script(rng: random.Random) -> tuple[int, list[tuple[int, bool, int]]]:
    """One seeded level script: (reset time, [(now_us, line_dark, revs)]).
    Segments of one level, with lengths drawn around every threshold the
    decoder has (the 35 ms glitch limit, each revs' min_dose and T_fault, the
    1.45 s fault before any revs), sampled at each edge, at those thresholds
    (each sometimes skipped, so a long lit run can end unseen) and at random
    points. 30% of the scripts sample at irregular times; one in ten
    changes revs part-way, as an open does; some reset past the u32 wrap."""
    revs = rng.randrange(0, 5)
    regular = rng.random() < 0.7
    q = 100 if regular else 1
    base = rng.choice([0, 0, 0, (1 << 32) - rng.randrange(1, 3_000_000)])
    if regular:
        base -= base % q

    def pick(*choices: int) -> int:
        return max(q, rng.choice(choices) // q * q)

    level = rng.random() < 0.5              # the line at reset
    t, samples = base, []
    for _ in range(rng.randrange(4, 16)):
        r = revs or 1
        lo, hi = witness.MIN_DOSE_US[r], witness.T_FAULT_US[r]
        if level:
            dur = pick(rng.randrange(q, 35_001), lo - 100, lo, lo + 100, hi - 100, hi, hi + 100,
                       witness.WITNESS_FAULT_US - 100, witness.WITNESS_FAULT_US,
                       rng.randrange(q, 2_000_000), lo - 1, hi - 1)
        else:
            dur = pick(rng.randrange(q, 35_001), 35_000, 35_100, 35_001, 34_900,
                       rng.randrange(35_000, 120_000), rng.randrange(100_000, 700_000))
        marks = {t}
        for off in (q, 35_000, 35_001, 35_100, 60_000, 60_100, 350_000, 350_100, lo, lo + q,
                    hi - q, hi, witness.WITNESS_FAULT_US - 100, witness.WITNESS_FAULT_US):
            if off < dur and rng.random() < 0.7:
                marks.add(t + off)
        marks.update(t + rng.randrange(0, dur, q) for _ in range(rng.randrange(0, 6)))
        samples += [(m, level, revs) for m in sorted(marks)]
        t += dur
        level = not level
    if rng.random() < 0.1:                  # revs changes part-way, as at an open
        k, new = rng.randrange(len(samples)), rng.randrange(0, 5)
        samples = samples[:k] + [(now, dark, new) for now, dark, _ in samples[k:]]
    return base, samples


def test_witness_step_matches_the_oracle_on_random_scripts():
    """bc_witness_step against witness.step on 2000 seeded level scripts:
    the event (or none), the decoder's state, lit_for, dark_for and fault,
    equal on every sample. revs 0 is the C spelling of None."""
    so = lib()
    rng = random.Random(20261220)
    seen: set[tuple[int, int, str]] = set()
    kinds: set[str] = set()
    fault_edge: set[tuple[int, bool]] = set()   # revs 0, no lit run pending: dark_for, fault
    ev = CWitnessEvent()
    for n in range(WITNESS_SCRIPTS):
        base, script = _witness_script(rng)
        w, c = WitnessState.reset(base), CWitness()
        so.bc_witness_reset(byref(c), base)
        assert witness_matches(c, w), n
        for now, dark, revs in script:
            w, want = witness.step(w, now, dark, revs or None)
            got = so.bc_witness_step(byref(c), now, dark, revs, byref(ev))
            where = (n, now, dark, revs)
            assert got == (want is not None), where
            if want is None:
                assert ev.kind == 0, where
            else:
                assert (EVENT_KINDS[ev.kind], ev.start_us, ev.end_us) == \
                    (want.kind, want.start_us, want.end_us), where
                seen.add((revs, want.end_us - want.start_us, want.kind))
                kinds.add(want.kind)
            assert witness_matches(c, w), where
            assert so.bc_witness_lit_for(byref(c), now) == witness.lit_for(w, now), where
            assert so.bc_witness_dark_for(byref(c), now) == witness.dark_for(w, now), where
            assert so.bc_witness_fault(byref(c), now, revs) == \
                witness.fault(w, now, revs or None), where
            if revs == 0 and w.dark and w.lit_start_us is None:
                d = witness.dark_for(w, now)
                if d in (witness.WITNESS_FAULT_US - 100, witness.WITNESS_FAULT_US):
                    fault_edge.add((d, witness.fault(w, now, None)))
    assert kinds == {"dose", "dark_explains", "dark_other"}
    # The window tables, at both edges, for every revs: the scripts reached them.
    for r in (1, 2, 3, 4):
        lo, hi = witness.MIN_DOSE_US[r], witness.T_FAULT_US[r]
        for edge in ((r, lo - 100, "dark_other"), (r, lo, "dose"), (r, hi - 100, "dose"),
                     (r, hi, "dark_explains")):
            assert edge in seen, edge
    lo = witness.MIN_DOSE_US[1]
    assert (0, lo - 100, "dark_other") in seen and (0, lo, "dark_explains") in seen
    # The 1.45 s fault before any revs, measured to now: 1_449_900 us dark is not
    # yet a fault, 1_450_000 is.
    assert fault_edge == {(witness.WITNESS_FAULT_US - 100, False),
                          (witness.WITNESS_FAULT_US, True)}


# --- the floor's late pulse, at its boundary -----------------------------------------------

def _dark_since_0(**fields) -> BridgeState:
    """Revs 1, open and armed, the line dark since 0 after a long lit run, the
    count known, one pulse queued behind the 50 ms LOW."""
    return replace(BridgeState.reset(), wit=WitnessState(True, 0, None, True), revs=1,
                   session=True, armed=True, last_hb_us=0, owed_unknown=False, queued=1,
                   **fields)


def test_a_dose_is_refused_while_a_pulse_is_queued_and_nothing_is_owed():
    """R106's `queued == 0` term, in C as in the oracle
    (`test_a_dose_is_refused_while_pulses_are_queued`). Injected: lit since 0
    (1 s), open and armed, the count known and `owed` 0, no anomaly, but one
    pulse queued behind the 50 ms LOW (the last fell 10 ms ago). A Dose on
    that tick is JUICER_NOT_READY in both; with nothing queued it is Acked.
    From reset() this state lasts at most the tick its Dose is Acked on, so
    no vector holds it."""
    now = 1_000_000
    state = replace(BridgeState.reset(), wit=WitnessState(False, None, 0, False), revs=1,
                    session=True, armed=True, last_hb_us=now, owed_unknown=False, owed=0,
                    queued=1, fall_us=now - 10_000)
    script = {0: {"frame": encode(Dose(1), seq=7)}}
    for queued, answer in ((1, {"type": "Nack", "seq": 7, "reason": "JUICER_NOT_READY"}),
                           (0, {"type": "Ack", "seq": 7, "t_mcu_us": now})):
        outs = run_both(script, 2, start_us=now, state=replace(state, queued=queued))
        assert answer in outs[0]["tx"], (queued, outs[0]["tx"])


def test_a_pulse_rising_on_the_lit_edge_tick_is_late():
    """`late` is `last_send_us >= ev.end_us`, with equality. The line comes
    back lit at 200 ms, the lit edge E, and on that same tick the queued
    pulse rises (step 1 sees the edge, step 6 sends). The 200 ms dark is a
    dose, counted at E + 35.1 ms: of owed 2, the pulse at E is late, so ours
    is 1, the dose is one of them, and the floor falls from 5 to 0. Nothing
    more is witnessed, so the resync at E + 350.1 ms finds 1 > 0: the anomaly.
    With `>`, the pulse at E would count as ours, the floor would be 1, and
    the resync would write it off instead."""
    e = 2_000                                          # tick of the lit edge, 200 ms
    script = {0: {"witness_high": True}, e: {"witness_high": False},
              500: {"frame": encode(Heartbeat(), seq=1)},
              5_500: {"frame": encode(Heartbeat(), seq=2)}}
    state = _dark_since_0(owed=1, owed_floor=5, fall_us=200_000 - policy.DOSE_LOW_MIN_US)
    final: list = []
    outs = run_both(script, 5_600, state=state, final=final)
    oracle, c = final
    assert outs[e]["dose_mcu"] and not outs[e - 1]["dose_mcu"]     # the send is at E
    assert c.last_send_us == oracle.last_send_us == 200_000
    resync = e + policy.RESYNC_LIT_US // policy.TICK_US + 1
    anomalies = [i for i, o in enumerate(outs) for m in o["tx"]
                 if m["type"] == "State" and m["witness_anomaly"]]
    assert anomalies and anomalies[0] == resync
    assert (c.anomaly, c.owed, c.witnessed, c.unwitnessed) == (True, 1, 1, 0)
    assert (oracle.anomaly, oracle.owed, oracle.witnessed, oracle.unwitnessed) == (True, 1, 1, 0)


def test_a_dose_with_only_a_late_pulse_owed_counts_nothing():
    """The dose branch keys on `ours > 0`, not `owed > 0`. Nothing of ours is
    owed when the 200 ms dark ends; a pulse rises 1 ms after its lit edge,
    inside the proof window. The dose is proven with owed 1, all of it late:
    it is not ours, so nothing is witnessed, owed stays 1, and the dark
    explains what was owed when it ended: floor 0."""
    e = 2_000
    script = {0: {"witness_high": True}, e: {"witness_high": False},
              500: {"frame": encode(Heartbeat(), seq=1)}}
    state = _dark_since_0(owed=0, owed_floor=5, fall_us=201_000 - policy.DOSE_LOW_MIN_US)
    final: list = []
    run_both(script, e + 400, state=state, final=final)
    oracle, c = final
    assert c.last_send_us == oracle.last_send_us == 201_000
    assert (c.witnessed, c.owed, c.has_owed_floor, c.owed_floor) == (0, 1, True, 0)
    assert (oracle.witnessed, oracle.owed, oracle.owed_floor) == (0, 1, 0)


# --- ruling N: an open reports the closing session's last counts first ----------------------

def test_a_tick_sends_four_messages_when_an_open_lands_on_a_proof_tick_after_a_code():
    """BC_TX_MAX is 4, and it is reached. A Code on the tick before, and an
    open on the tick a dose of the closed session is proven: the Code's Ack
    (step 4), the State as it stood (ruling N), the open's Ack, and the open
    session's State. C and the oracle agree, and the host's accounting
    holds (run_both)."""
    t0 = policy.RESYNC_LIT_US // policy.TICK_US + 1           # lit long enough: ready
    lit_edge = t0 + 3_000
    proof = lit_edge + witness.GLITCH_LIT_MAX_US // policy.TICK_US + 1   # 35.1 ms later
    script = {t0: {"frame": encode(Session(True, 1), seq=1)},
              t0 + 1: {"frame": encode(Heartbeat(), seq=2)},
              t0 + 2: {"frame": encode(Dose(1), seq=3)},
              t0 + 3: {"frame": encode(Session(False), seq=4)},
              t0 + 1_000: {"witness_high": True},                # 200 ms dose while closed
              lit_edge: {"witness_high": False},
              proof - 1: {"frame": encode(Code(0x1234), seq=5)},
              proof: {"frame": encode(Session(True, 1), seq=6)}}
    outs = run_both(script, proof + 5)
    tx = outs[proof]["tx"]
    assert len(tx) == TX_MAX == 4
    assert [m["type"] for m in tx] == ["Ack", "State", "Ack", "State"]
    assert tx[0]["seq"] == 5 and tx[2]["seq"] == 6
    assert (tx[1]["session"], tx[1]["owed"], tx[1]["witnessed"]) == (False, 0, 1)
    assert (tx[3]["session"], tx[3]["owed"], tx[3]["witnessed"]) == (True, 0, 0)


def test_an_open_on_the_resync_tick_reports_the_write_off_and_the_anomaly_first():
    """Ruling N's other two fields, in C against the oracle. One pulse is
    owed when the session closes; the reopen lands on the resync's tick.
    A write-off (a 600 ms dark explains the pulse): State(closed, owed 0,
    unwitnessed 1) goes out before the open's Ack. An anomaly (lit
    throughout, nothing explains it): State(closed, owed 1, anomaly) goes
    out before the Ack, and the open clears it."""
    t0 = policy.RESYNC_LIT_US // policy.TICK_US + 1            # lit long enough: ready
    resync = policy.RESYNC_LIT_US // policy.TICK_US + 1        # ticks into a quiet lit run

    def script(open_at: int, darks: dict[int, dict]) -> dict[int, dict]:
        sc = {t0: {"frame": encode(Session(True, 1), seq=1)},
              t0 + 1: {"frame": encode(Heartbeat(), seq=2)},
              t0 + 2: {"frame": encode(Dose(1), seq=3)},           # the pulse rises
              t0 + 3: {"frame": encode(Session(False), seq=4)},
              open_at: {"frame": encode(Session(True, 1), seq=5)}}
        for i, e in darks.items():
            sc.setdefault(i, {}).update(e)
        return sc

    def counts(m: dict) -> tuple:
        return (m["session"], m["owed"], m["witnessed"], m["unwitnessed"], m["witness_anomaly"])

    lit_edge = t0 + 7_000                                       # 600 ms dark from t0 + 1000
    write_off = lit_edge + resync
    anomaly = t0 + 2 + resync
    for open_at, darks, before, after in (
            (write_off, {t0 + 1_000: {"witness_high": True}, lit_edge: {"witness_high": False}},
             (False, 0, 0, 1, False), (True, 0, 0, 0, False)),
            (anomaly, {}, (False, 1, 0, 0, True), (True, 1, 0, 0, False))):
        outs = run_both(script(open_at, darks), open_at + 5)
        tx = outs[open_at]["tx"]
        assert [m["type"] for m in tx] == ["State", "Ack", "State"], open_at
        assert tx[1]["seq"] == 5
        assert (counts(tx[0]), counts(tx[2])) == (before, after), open_at


# --- Review Focus 5: the counters' widths, in C -------------------------------------------

def _counts_from(outs: list[dict]) -> dict:
    states = [m for o in outs for m in o["tx"] if m["type"] == "State"]
    return {k: states[-1][k] for k in STATE_COUNTS}


def test_u16_unwitnessed_saturates_in_c():
    """Lit since 0 with the count explained (owed == owed_floor): the resync at
    350.1 ms writes the count off into unwitnessed, which is a u16 on the
    wire and in bc_state_t and stops at 65535 instead of wrapping. 65531 + 3
    is the control: no saturation."""
    ready = policy.RESYNC_LIT_US // policy.TICK_US + 1
    base = replace(BridgeState.reset(), wit=WitnessState(False, None, 0, False), revs=1,
                   owed_unknown=False)
    for owed, before, after in ((3, 65534, 65535), (3, 65535, 65535), (15, 65530, 65535),
                                (15, 0xFFF0 + 1, 65535), (3, 65531, 65534)):
        final: list = []
        state = replace(base, owed=owed, owed_floor=owed, unwitnessed=before)
        outs = run_both({}, ready + 2, state=state, final=final)
        oracle, c = final
        assert (oracle.unwitnessed, c.unwitnessed) == (after, after), (owed, before)
        assert c.owed == 0 and not c.anomaly and not c.has_owed_floor, (owed, before)
        assert _counts_from(outs)["unwitnessed"] == after
        assert outs[ready - 1]["tx"] == [] and outs[ready]["tx"], (owed, before)   # at 350.1 ms


def test_witnessed_counts_past_2_16_saturates_at_2_32_and_last_witness_us_is_u64_in_c():
    """The rest of Review Focus 5, in C: witnessed counts past 2^16 and stops
    at 2^32 - 1, and last_witness_us holds a lit edge past the u32 wrap."""
    proof = (witness.GLITCH_LIT_MAX_US + policy.TICK_US) // policy.TICK_US + 1
    dark = {0: {"witness_high": True}, 2_000: {"witness_high": False}}   # 200 ms, revs 1
    b = (1 << 32) + 1_000_000
    for start, lit_since, before, after in ((b, b - 500_000, 0xFFFF, 0x10000),
                                            (100_000, 0, 0xFFFF_FFFF, 0xFFFF_FFFF),
                                            (100_000, 0, 0xFFFF_FFFE, 0xFFFF_FFFF)):
        state = replace(BridgeState.reset(), wit=WitnessState(False, None, lit_since, False),
                        revs=1, session=True, owed=2, owed_unknown=False, witnessed=before)
        final: list = []
        outs = run_both(dark, 2_000 + proof + 2, start_us=start, state=state, final=final)
        oracle, c = final
        edge = start + 200_000
        assert (c.witnessed, c.owed, c.last_witness_us) == (after, 1, edge) == \
            (oracle.witnessed, oracle.owed, oracle.last_witness_us)
        assert _counts_from(outs) == {"owed": 1, "witnessed": after, "unwitnessed": 0,
                                      "last_witness_us": edge}


# --- decode fuzz ------------------------------------------------------------------------

FUZZ_N = 200_000


def _with_crc(body: bytes) -> bytes:
    return body + struct.pack("<H", crc16_ccitt_false(body))


@cache
def fuzz_frames() -> list[bytes]:
    """Random byte strings, weighted so every decode stage is reached: raw
    bytes, raw bytes with a terminator, COBS of random inner frames, COBS of
    inner frames with a good CRC and a random header, and mutated valid
    frames."""
    rng = random.Random(20261209)
    valid = [bytes.fromhex(v["frame_hex"]) for v in vectors("protocol")["valid"]]
    out = []
    for _ in range(FUZZ_N):
        # Long frames (COBS 0xFF blocks) are 1 in 50: the oracle's CRC is slow.
        kind = 5 if rng.random() < 0.02 else rng.randrange(5)
        if kind == 0:
            f = rng.randbytes(rng.randrange(0, 40))
        elif kind == 1:
            f = bytes(b or 1 for b in rng.randbytes(rng.randrange(0, 30))) + b"\x00"
        elif kind == 2:
            f = _cobs_encode(rng.randbytes(rng.randrange(0, 30))) + b"\x00"
        elif kind == 3:
            # Mostly this version, so the stages past bad_version are reached.
            ver = rng.choice([PROTOCOL_VERSION] * 3 + [0, 1, rng.randrange(256)])
            typ = rng.choice([*TYPES.values(), rng.randrange(256)])
            body = bytes([ver, typ]) + rng.randbytes(2) + rng.randbytes(rng.randrange(0, 16))
            f = _cobs_encode(_with_crc(body)) + b"\x00"
        elif kind == 4:
            f = bytearray(rng.choice(valid))
            for _ in range(rng.randrange(1, 4)):
                op = rng.randrange(3)
                if op == 0 and f:
                    f[rng.randrange(len(f))] = rng.randrange(256)
                elif op == 1:
                    f.insert(rng.randrange(len(f) + 1), rng.randrange(256))
                elif f:
                    del f[rng.randrange(len(f))]
            f = bytes(f)
        else:                                       # long: COBS's 0xFF blocks, big inners
            body = bytes([PROTOCOL_VERSION, rng.choice(list(TYPES.values()))]) + rng.randbytes(
                rng.randrange(250, 520))
            f = _cobs_encode(_with_crc(body) if rng.random() < 0.5 else body) + b"\x00"
        out.append(f)
    return out


@cache
def fuzz_oracle() -> list:
    return [oracle_decode(f) for f in fuzz_frames()]


def test_fuzzed_decode_matches_the_oracle():
    kinds = set()
    for f, want in zip(fuzz_frames(), fuzz_oracle()):
        assert c_decode_as_oracle(f) == want, f.hex()
        kinds.add(want[0] if isinstance(want[0], str) else "ok")
    assert kinds == {"ok", *ERRORS.values()}       # every stage was reached


def _sanitizers_available() -> bool:
    cc = shutil.which(os.environ.get("CC") or "cc")   # the compiler make will use
    if cc is None:
        return False
    probe = BUILD / "probe"
    BUILD.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([cc, "-fsanitize=address,undefined", "-x", "c", "-o", str(probe), "-"],
                       input="int main(void){return 0;}\n", capture_output=True, text=True)
    return r.returncode == 0 and subprocess.run([str(probe)]).returncode == 0


def _driver_line(result) -> str:
    """The sanitizer driver's line format for one decode result."""
    if isinstance(result[0], str):
        kind, seq, typ = result
        return f"E {kind} {'-' if seq is None else seq} {'-' if typ is None else typ}"
    seq, m = result
    fields = " ".join(str(int(v) if isinstance(v, bool) else v) for k, v in m.items()
                      if k != "type")
    return f"M {seq} {m['type']} {fields}".rstrip()


def test_fuzzed_decode_under_sanitizers():
    if not _sanitizers_available():
        pytest.skip("this compiler cannot build with -fsanitize=address,undefined")
    _make("sanitize")
    stdin = b"".join(struct.pack("<I", len(f)) + f for f in fuzz_frames())
    r = subprocess.run([str(BUILD / "bc_fuzz_san")], input=stdin, capture_output=True)
    assert r.returncode == 0, r.stderr.decode()
    assert r.stderr == b"", r.stderr.decode()
    lines = r.stdout.decode().splitlines()
    assert len(lines) == len(fuzz_frames())
    for f, want, line in zip(fuzz_frames(), fuzz_oracle(), lines):
        assert line == _driver_line(want), f.hex()


def test_policy_vectors_under_sanitizers():
    """The policy-v3.json scenarios through a sanitized bc_tick. The driver prints the
    run-length records in the same JSON form as the vector file."""
    if not _sanitizers_available():
        pytest.skip("this compiler cannot build with -fsanitize=address,undefined")
    _make("sanitize")
    for sc in vectors("policy")["scenarios"]:
        assert tickrun(sc) == sc["outputs"], sc["name"]


def tickrun(sc: dict) -> list[dict]:
    """A policy scenario through bc_tickrun, the sanitized driver."""
    lines = [f"N {sc['ticks']} {sc['tick_us']}"]
    for r in sc["inputs"]:
        lines.append("I {} {} {} {} {} {} {} {}".format(
            r["i"], int(r.get("reset", False)),
            {None: -1, False: 0, True: 1}[r.get("witness_high")],
            int(r.get("barcode_edge", False)), int(r.get("adc_drdy", False)),
            int(r.get("port_closed", False)), int(r.get("code_refused", False)),
            r.get("frame_hex", "-")))
    r = subprocess.run([str(BUILD / "bc_tick_san")], input="\n".join(lines) + "\n",
                       capture_output=True, text=True)
    assert r.returncode == 0 and r.stderr == "", (sc["name"], r.returncode, r.stderr)
    return [json.loads(x) for x in r.stdout.splitlines()]


def test_tickrun_takes_a_frame_longer_than_127_bytes():
    """bc_tickrun read a frame's hex with %255s, so a frame over 127 bytes was
    cut, and its tail misread as the next record. A Session header with a
    good CRC and a 300-byte payload is BAD_LENGTH, so it is Nacked with its
    seq; cut, it would fail its CRC and be silent."""
    if not _sanitizers_available():
        pytest.skip("this compiler cannot build with -fsanitize=address,undefined")
    _make("sanitize")
    long = _cobs_encode(_with_crc(bytes([PROTOCOL_VERSION, TYPES["Session"], 0x34, 0x12])
                                  + bytes(range(1, 256)) * 2)) + b"\0"
    assert len(long) > 500
    sc = {"name": "long frame", "ticks": 4, "tick_us": 100,
          "inputs": [{"i": 1, "frame_hex": long.hex()}]}
    got = tickrun(sc)
    assert got == c_run(sc)
    assert any(m.get("type") == "Nack" and m.get("seq") == 0x1234 and m["reason"] == "BAD_ARG"
               for rec in got for m in rec.get("tx", [])), got
