"""The C bridge core (firmware/core/bridge_core.c), built for the host and
held to the Python oracle: the protocol and policy vector files (protocol
4: protocol-v4.json and policy-v4.json), scripted and random runs against
policy.tick (whole rewards with a pump are in test_c_fast_reward.py), a
seeded run of the light against witness.step, the controller's extra
invariants on every scenario, and a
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
    PROTOCOL_VERSION, Ack, ClearAnomaly, Code, DecodeError, Dose, Heartbeat, Hello, LightPattern, NackReason,
    Reward, RewardEnd, Session, State, Stop, _cobs_encode, crc16_ccitt_false, decode_frame, encode,
)
from wl_xarcade.bridge.vectors import msg_to_json

ROOT = Path(__file__).resolve().parent.parent
HOST = ROOT / "firmware" / "host"
BUILD = HOST / "build"
VECTORS = ROOT / "docs" / "bridge-vectors"
SO = "dylib" if sys.platform == "darwin" else "so"

# The most frames one tick sends: a Code's Ack, two for a Hello or an open, the
# result of a reward that ends, and State.
TX_MAX = 5
TYPES = {"Hello": 0x01, "Session": 0x02, "Heartbeat": 0x03, "Code": 0x04, "Dose": 0x05,
         "Stop": 0x06, "ClearAnomaly": 0x07, "Reward": 0x84,
         "Ack": 0x80, "HelloAck": 0x81, "Scale": 0x82, "State": 0x83, "Nack": 0x8F}
TYPE_NAMES = {v: k for k, v in TYPES.items()}
REASONS = ["", "BAD_VERSION", "NOT_OPEN", "NOT_ARMED", "K_RANGE", "", "BAD_ARG",
           "JUICER_NOT_READY", "", "CODE_REFUSED", "BUSY", "MINUTE_LIMIT", "REPEATED",
           "WRONG_REWARD"]
ENDS = [e.name for e in RewardEnd]
LIGHTS = ["OFF", "GREEN_SLOW", "AMBER_IDLE", "RED_FAST"]
ERRORS = {-1: "cobs", -2: "short", -3: "crc", -4: "bad_version", -5: "unknown_type",
          -6: "bad_length", -7: "bad_arg"}
STATE_FLAGS = ("armed", "session", "hb_ok", "recorder_ok", "witness_fault", "juicer_ready",
               "witness_anomaly")
STATE_COUNTS = ("owed", "unsent", "witnessed", "unwitnessed", "last_witness_us")
EDGE_KINDS = [None, "rise", "short light"]           # bc_edge_t.kind; 0 is none


# --- ctypes mirrors of bridge_core.h --------------------------------------------------

class CSession(Structure):
    _fields_ = [("open", c_bool)]


class CCode(Structure):
    _fields_ = [("word", c_uint16)]


class CDose(Structure):
    _fields_ = [("reward", c_uint32), ("k", c_uint8)]


class CClearAnomaly(Structure):
    _fields_ = [("reward", c_uint32)]


class CReward(Structure):
    _fields_ = [("boot", c_uint32), ("reward", c_uint32), ("asked", c_uint8), ("sent", c_uint8),
                ("confirmed", c_uint8), ("end", c_uint8), ("odd_darks", c_uint8),
                ("odd_lights", c_uint8), ("ready", c_bool), ("first_sent_us", c_uint64),
                ("last_confirmed_us", c_uint64)]


class CHelloAck(Structure):
    _fields_ = [("proto", c_uint8), ("fw", c_uint32), ("board_rev", c_uint8),
                ("most_doses", c_uint8), ("most_a_minute", c_uint16), ("boot", c_uint32)]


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
                ("unsent", c_uint8),
                ("witnessed", c_uint32), ("unwitnessed", c_uint16),
                ("last_witness_us", c_uint64)]


class CPayload(Union):
    _fields_ = [("session", CSession), ("code", CCode), ("dose", CDose),
                ("hello_ack", CHelloAck), ("ack", CAck), ("nack", CNack),
                ("scale", CScale), ("state", CStateMsg),
                ("clear_anomaly", CClearAnomaly), ("reward", CReward)]


class CMsg(Structure):
    _fields_ = [("type", c_uint8), ("u", CPayload)]


class CFrame(Structure):
    _fields_ = [("has_header", c_bool), ("seq", c_uint16), ("type", c_uint8), ("msg", CMsg)]


class CLight(Structure):
    _fields_ = [("dark", c_bool), ("since_us", c_uint64), ("lit_before_us", c_uint64),
                ("has_rise", c_bool), ("rise_us", c_uint64)]


class CEdge(Structure):
    _fields_ = [("kind", c_uint8), ("dark_us", c_uint64), ("lit_before_us", c_uint64),
                ("dark_from_us", c_uint64), ("rise_us", c_uint64)]


class CState(Structure):
    _fields_ = [("fw", c_uint32), ("board_rev", c_uint8), ("boot", c_uint32),
                ("session", c_bool), ("armed", c_bool), ("hb_lost", c_bool),
                ("opened_us", c_uint64), ("has_last_hb", c_bool), ("last_hb_us", c_uint64),
                ("has_last_barcode", c_bool), ("last_barcode_us", c_uint64), ("wit", CLight),
                ("owed", c_uint8), ("sends", c_uint64 * 2), ("unsent", c_uint8),
                ("reward", c_uint32), ("asked", c_uint8), ("sent", c_uint8),
                ("confirmed", c_uint8), ("odd_darks", c_uint8), ("odd_lights", c_uint8),
                ("first_sent_us", c_uint64), ("last_confirmed_us", c_uint64), ("stop", c_uint8),
                ("last_number", c_uint32), ("last_result", CReward),
                ("anomaly_reward", c_uint32), ("has_turned", c_bool), ("turned_us", c_uint64),
                ("rest", c_uint32), ("second", c_uint32), ("second_us", c_uint64),
                ("minute_s", c_uint32 * 61), ("minute_n", c_uint16 * 61),
                ("witnessed", c_uint32), ("unwitnessed", c_uint16),
                ("last_witness_us", c_uint64), ("pulse_high", c_bool), ("rise_us", c_uint64),
                ("fall_us", c_uint64), ("sample_index", c_uint32), ("has_code_ack", c_bool),
                ("code_ack_seq", c_uint16), ("has_last_state", c_bool),
                ("last_state", CStateMsg), ("last_state_us", c_uint64)]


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
           "bc_msg_t": CMsg, "bc_frame_t": CFrame, "bc_light_t": CLight, "bc_edge_t": CEdge,
           "bc_clear_anomaly_t": CClearAnomaly, "bc_reward_t": CReward, "bc_state_t": CState,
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
    so.bc_reset.argtypes = [POINTER(CState), c_uint32]
    so.bc_reset.restype = None
    so.bc_tick.argtypes = [POINTER(CState), POINTER(CInputs), POINTER(COutputs)]
    so.bc_tick.restype = None
    so.bc_host_facts.argtypes = [POINTER(c_size_t)]
    so.bc_host_facts.restype = POINTER(CFact)
    so.bc_light_reset.argtypes = [POINTER(CLight), c_uint64]
    so.bc_light_reset.restype = None
    so.bc_light_step.argtypes = [POINTER(CLight), c_uint64, c_bool, POINTER(CEdge)]
    so.bc_light_step.restype = c_bool
    for f in (so.bc_light_lit_for, so.bc_light_dark_for):
        f.argtypes, f.restype = [POINTER(CLight), c_uint64], c_uint64
    return so


@cache
def facts() -> dict[str, int]:
    n = c_size_t()
    table = lib().bc_host_facts(byref(n))
    return {table[i].name.decode(): table[i].value for i in range(n.value)}


@cache
def vectors(which: str) -> dict:
    return json.loads((VECTORS / f"{which}-v4.json").read_text())


# --- messages between JSON (the vector files' form) and C -----------------------------

def msg_to_c(m: dict) -> CMsg:
    c = CMsg()
    t = m["type"]
    c.type = TYPES[t]
    if t == "Session":
        c.u.session.open = m["open"]
    elif t == "Code":
        c.u.code.word = m["word"]
    elif t == "Dose":
        c.u.dose.reward, c.u.dose.k = m["reward"], m["k"]
    elif t == "ClearAnomaly":
        c.u.clear_anomaly.reward = m["reward"]
    elif t == "Reward":
        for f, _ in CReward._fields_:
            setattr(c.u.reward, f, ENDS.index(m[f]) if f == "end" else m[f])
    elif t == "HelloAck":
        for f, _ in CHelloAck._fields_:
            setattr(c.u.hello_ack, f, m[f])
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
        out.update(open=c.u.session.open)
    elif t == "Code":
        out["word"] = c.u.code.word
    elif t == "Dose":
        out.update(reward=c.u.dose.reward, k=c.u.dose.k)
    elif t == "ClearAnomaly":
        out["reward"] = c.u.clear_anomaly.reward
    elif t == "Reward":
        out.update({f: getattr(c.u.reward, f) for f, _ in CReward._fields_})
        out["end"] = ENDS[out["end"]]
    elif t == "HelloAck":
        out.update({f: getattr(c.u.hello_ack, f) for f, _ in CHelloAck._fields_})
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


def dose_of(frame: bytes | None) -> Dose | None:
    """The Dose that `frame` is, with its seq, else None."""
    got = None if frame is None else decode_frame(frame)
    return None if got is None or isinstance(got, DecodeError) or not isinstance(got[1], Dose) else got


class OneReward:
    """What a host may rely on, on an oracle BridgeState or a CState after each tick: one reward at a time and no number twice;
    never more pulses than its k, nor more than 2 outstanding, 137 in a reward or 275 in 60 s; and exactly one result each."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.number = self.running = self.k = self.pulses = 0
        self.high, self.rises = False, []

    def tick(self, where, now: int, tx: list[dict], frame: bytes | None, state, dose_mcu: bool) -> None:
        dose = dose_of(frame)
        if dose is not None and any(m["type"] == "Ack" and m["seq"] == dose[0] for m in tx):
            assert not self.running and dose[1].reward > self.number and dose[1].k <= 137, where
            self.number = self.running = dose[1].reward
            self.k, self.pulses = dose[1].k, 0
        if dose_mcu and not self.high:
            self.pulses += 1
            self.rises = [t for t in self.rises if t > now - 60_000_000] + [now]
            assert self.running and self.pulses <= self.k and len(self.rises) <= 275, where
        self.high = dose_mcu
        assert state.owed <= 2 and state.unsent + self.pulses <= self.k, where
        replay = any(m["type"] == "HelloAck" for m in tx)          # a Hello repeats the last result
        for m in [m for m in tx if m["type"] == "Reward"][replay:]:
            assert m["reward"] == self.running and m["asked"] == self.k, (where, m)
            assert m["confirmed"] <= m["sent"] == self.pulses, (where, m)
            self.running = 0


def cstate_from(s: BridgeState) -> CState:
    """An oracle BridgeState as the C state, for tests that start both from
    an injected state (as test_policy.py's injected-state tests do)."""
    c = CState()
    lib().bc_reset(byref(c), s.boot)
    for name, *_ in CState._fields_:
        if hasattr(s, name) and name not in ("wit", "sends", "stop", "last_result", "last_state"):
            value = getattr(s, name)
            setattr(c, name, value if value is not None else 0)
    for name in ("last_hb", "last_barcode", "turned"):
        setattr(c, "has_" + name, getattr(s, name + "_us") is not None)
    c.has_code_ack = s.code_ack_seq is not None
    c.wit = clight_from(s.wit)
    c.sends[:len(s.sends)] = s.sends
    c.stop = s.stop.value
    c.last_result = msg_to_c(msg_to_json(s.last_result)).u.reward
    for second, n in s.minute:
        c.minute_s[second % 61], c.minute_n[second % 61] = second, n
    c.has_last_state = s.last_state is not None
    if s.last_state is not None:
        c.last_state = msg_to_c(msg_to_json(s.last_state)).u.state
    return c


def clight_from(w: witness.Light) -> CLight:
    return CLight(w.dark, w.since_us, w.lit_before_us, w.rise_us is not None, w.rise_us or 0)


class CBridge:
    """One bridge_core instance driven tick by tick."""

    def __init__(self) -> None:
        self.so = lib()
        self.state, self.inp, self.out = CState(), CInputs(), COutputs()
        self.so.bc_reset(byref(self.state), 0)
        self.max_tx = 0

    def reset(self) -> None:
        self.so.bc_reset(byref(self.state), 0)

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
        if raw != prev_raw:
            cur = outputs_from_c(br.out)
            if cur != prev:
                records.append({"i": i, **cur})
                prev = cur
            prev_raw = raw
        account.tick((sc["name"], i), cur["tx"], cur["dose_mcu"], open_seq_of(frame))
        one.tick((sc["name"], i), (i - base) * tick_us, cur["tx"], frame, br.state,
                 cur["dose_mcu"])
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
    assert vectors("policy")["protocol_version"] == vectors("protocol")["protocol_version"] == 4
    constants = vectors("policy")["constants"]
    for name, value in constants.items():
        assert f[f"BC_{name}"] == value, name
    for name in dir(witness):
        if name.endswith("_US") or name == "REST_AFTER":
            assert constants[name] == getattr(witness, name), name
    assert f["BC_PROTOCOL_VERSION"] == PROTOCOL_VERSION == 4
    assert f["BC_TX_MAX"] == TX_MAX
    assert f["BC_FRAME_MAX"] == 39      # Reward, the note's largest frame on the wire
    assert f["BC_INNER_MAX"] == 37      # 4 header + 31 Reward payload + 2 CRC
    assert f["BC_UNWITNESSED_MAX"] == policy.UNWITNESSED_MAX == 0xFFFF
    assert f["BC_WITNESSED_MAX"] == policy.WITNESSED_MAX == 0xFFFF_FFFF
    for reason in NackReason:
        assert f[f"BC_NACK_{reason.name}"] == reason.value, reason
    for end in RewardEnd:
        assert f[f"BC_END_{end.name}"] == end.value, end
    assert REASONS == [next((r.name for r in NackReason if r == n), "") for n in range(14)]
    assert [f["BC_EDGE_NONE"], f["BC_EDGE_RISE"], f["BC_EDGE_SHORT_LIGHT"]] == [0, 1, 2]


def test_encode_refuses_what_the_oracle_refuses():
    assert c_encode({"type": "Dose", "reward": 1, "k": 0}, 1) == b""
    c = msg_to_c({"type": "Nack", "seq": 1, "reason": "BAD_ARG"})
    for reason in (0, 5, 8, 14, 255):
        c.u.nack.reason = reason
        assert lib().bc_encode(byref(c), 1, ctypes.create_string_buffer(64), 64) == 0
    for reason in (7, 9, 10, 13):
        c.u.nack.reason = reason
        assert lib().bc_encode(byref(c), 1, ctypes.create_string_buffer(64), 64) == 11
    c = msg_to_c(msg_to_json(State(False, False, False, False, False, False, False,
                                   LightPattern.OFF, 0, 0, 0, 0, 0)))
    c.u.state.light = 4
    assert lib().bc_encode(byref(c), 1, ctypes.create_string_buffer(64), 64) == 0
    c = msg_to_c(msg_to_json(Reward(1, 2, 3, 3, 3, RewardEnd.DONE, 0, 0, True, 4, 5)))
    c.u.reward.end = 8
    assert lib().bc_encode(byref(c), 1, ctypes.create_string_buffer(64), 64) == 0
    c = CMsg()
    c.type = 0x85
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
        ("bad_arg", frame(bytes([v, TYPES["Dose"], 9, 0]) + bytes(5))),      # k = 0
        ("bad_arg", frame(bytes([v, TYPES["State"], 1, 0, 0x01, 4]) + bytes(16))),  # light 4
        ("bad_arg", frame(bytes([v, TYPES["State"], 1, 0, 0x80, 1]) + bytes(16))),  # flag 7
        ("bad_arg", frame(bytes([v, TYPES["Session"], 1, 0, 2]))),           # open byte 2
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
    good = encode(Dose(9, 3), seq=9)
    msg = CMsg()
    assert lib().bc_decode(good, len(good), byref(msg)) == 0
    assert msg.type == TYPES["Dose"] and (msg.u.dose.reward, msg.u.dose.k) == (9, 3)


# --- the core is plain C: no allocator, no floats, no recursion ----------------------

ALLOWED_EXTERNS = {"memset", "memcpy"}


def _undefined(nm: str, obj: Path) -> set[str]:
    out = subprocess.run([nm, "-u", str(obj)], capture_output=True, text=True, check=True)
    names = {line.split()[-1] for line in out.stdout.splitlines() if line.strip()}
    if sys.platform == "darwin":            # a leading underscore, and memset(p, 0, n) is called bzero
        names = {n.removeprefix("_") for n in names}
        names = {"memset" if n == "bzero" else n for n in names}
    return names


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
             tick_us: int = policy.TICK_US,
             state: BridgeState | None = None, final: list | None = None) -> list[dict]:
    """Feed the same inputs to policy.tick and bc_tick; assert they agree on
    every tick and return the outputs. A script entry may hold "frame" (bytes),
    "reset", "witness_high" (a level that holds), "barcode_edge", "adc_drdy".
    `state`, if given, is the state both start from instead of reset();
    `final`, if given, receives the two final states (oracle, C). The host's
    accounting (HostAccount, ruling N) and OneReward hold on every tick."""
    s, br = BridgeState.reset(), CBridge()
    if state is not None:
        s, br.state = state, cstate_from(state)
    account = HostAccount()
    one = {"oracle": OneReward(), "C": OneReward()}
    br.state.second, br.state.second_us = start_us // 1_000_000, start_us // 1_000_000 * 1_000_000
    if state is not None:
        for r in one.values():
            r.number, r.running, r.k, r.pulses = s.last_number, s.reward, s.asked, s.sent
    base, offset, level, outs = 0, start_us, False, []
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
        assert got == want, (i, now, got, want)
        account.tick(i, got["tx"], got["dose_mcu"], open_seq_of(frame))
        one["oracle"].tick(("oracle", i), now, got["tx"], frame, s, got["dose_mcu"])
        one["C"].tick(("C", i), now, got["tx"], frame, br.state, got["dose_mcu"])
        outs.append(got)
    assert br.max_tx <= TX_MAX
    if final is not None:
        final[:] = [s, br.state]
    return outs


READY_TICK = policy.AFTER_RESET_US // policy.TICK_US


def test_time_is_64_bit_past_the_u32_wrap():
    """2**32 us is 71.6 min. A session whose heartbeats, reward and State period run across it: with a u32 clock the next
    heartbeat would lie 71.6 min in the past, and the light, the pulses and the whole seconds would break too."""
    start = (1 << 32) - 1_000_000                   # the wrap is at tick 10_000
    script = {i: {"frame": encode(Heartbeat(), seq=1 + i // 2500)} for i in range(0, 30_000, 2500)}
    script.update({i: {"barcode_edge": True} for i in range(1, 30_000, 10_000)})
    script[10] = {"frame": encode(Session(True), seq=100)}
    script[9_900] = {"frame": encode(Dose(1, 2), seq=101)}          # pulses at 9900 and 10500
    for i, dark in ((9_910, True), (10_780, False), (11_100, True), (11_800, False)):
        script.setdefault(i, {})["witness_high"] = dark
    final: list = []
    outs = run_both(script, 30_000, start_us=start, final=final)
    assert sum(b["dose_mcu"] and not a["dose_mcu"] for a, b in zip(outs, outs[1:])) == 2
    assert all(o["light"] == "GREEN_SLOW" for o in outs[2_500:])
    [result] = [m for o in outs for m in o["tx"] if m["type"] == "Reward"]
    last = start + 11_800 * policy.TICK_US
    assert last > 1 << 32
    assert (result["end"], result["confirmed"], result["last_confirmed_us"]) == ("DONE", 2, last)
    assert final[1].last_witness_us == last and final[1].second == (start + 29_999 * 100) // 1_000_000


def test_random_ticks_match_the_oracle():
    said = [m for seed in (20261209, 20261224, 20261225) for m in _random_ticks(seed)]
    assert {"JUICER_NOT_READY", "BUSY", "REPEATED", "K_RANGE", "NOT_OPEN", "NOT_ARMED", "WRONG_REWARD", "CODE_REFUSED"} <= \
        {m["reason"] for m in said if m["type"] == "Nack"}
    results = [m for m in said if m["type"] == "Reward" and m["reward"]]
    assert len({m["end"] for m in results}) >= 4 and sum(m["confirmed"] for m in results) > 10


def _random_ticks(seed) -> list[dict]:
    """Denser than the vector file's random scenarios: a host frame on about a
    third of the ticks, junk among them, edges, closings, refusals and resets,
    and a light that toggles, sometimes like a pump and sometimes not."""
    rng = random.Random(seed)
    junk = [bytes.fromhex(v["frame_hex"]) for v in vectors("protocol")["invalid"]]
    others = [bytes.fromhex(v["frame_hex"]) for v in vectors("protocol")["valid"]
              if v["msg"]["type"] != "Dose"]                       # their numbers would use up the range
    script: dict[int, dict] = {}
    level, toggle, number = False, 0, 0
    for i in range(60_000):
        e: dict = {}
        roll = rng.random()
        if roll < 0.004:
            number += rng.random() < 0.8
            e["frame"] = encode(Dose(number, rng.choice([1, 2, 7, 40, 137, 138])), seq=5)
        elif roll < 0.0045:
            e["frame"] = encode(rng.choice([Stop(), Session(False)]), seq=6)
        elif roll < 0.006:
            e["frame"] = encode(ClearAnomaly(rng.randrange(max(1, number - 3), number + 2)), seq=7)
        elif roll < 0.10:
            e["frame"] = encode(rng.choice([Session(True), Heartbeat(), Hello(), Code(i & 0xFFFF)]), seq=8)
        elif roll < 0.15:
            e["frame"] = rng.choice(junk)
        elif roll < 0.16:
            f = rng.choice(others)
            got = decode_frame(f)[1]
            if not isinstance(got, Session) or got.open:
                e["frame"] = f
        if i == toggle:
            level = not level
            e["witness_high"] = level
            toggle += rng.choice([870, 700, 320, 150, 60, 2_500] if level else [320, 200, 150, 60, 2_500, 8_000])
        for key, p in (("barcode_edge", .0005), ("adc_drdy", .01), ("port_closed", .0002), ("code_refused", .3)):
            if rng.random() < p:
                e[key] = True
        if rng.random() < 0.00005:
            e["reset"], number = True, 0
        if e:
            script[i] = e
    outs = run_both(script, 60_000)
    return [m for o in outs for m in o["tx"]]


def test_random_light_matches_witness_step():
    """Lengths about each limit, C against witness.step on every tick, events and ages too."""
    rng, so, c, w = random.Random(7), lib(), CLight(), witness.Light.reset(0)
    so.bc_light_reset(byref(c), 0)
    now, dark, kinds = 0, True, {}
    for _ in range(3_000):
        for _ in range(rng.choice([1, 2, 60, 179, 180, 181, 300, 301, rng.randrange(1, 900)])):
            now += 100
            ev = CEdge()
            w, want = witness.step(w, now, dark)
            got = so.bc_light_step(byref(c), now, dark, byref(ev))
            assert got == (want is not None) and EDGE_KINDS[ev.kind] == (want and want.kind), now
            if want is not None:
                kinds[want.kind] = kinds.get(want.kind, 0) + 1
                assert all(getattr(ev, f) == getattr(want, f) for f in ("dark_us", "lit_before_us", "dark_from_us", "rise_us"))
            assert bytes(c) == bytes(clight_from(w)) or all(getattr(c, f) == getattr(clight_from(w), f) for f, _ in CLight._fields_)
            assert (so.bc_light_lit_for(byref(c), now), so.bc_light_dark_for(byref(c), now)) == \
                (witness.lit_for(w, now), witness.dark_for(w, now))
        dark = not dark
    assert min(kinds.values()) > 100 and set(kinds) == {"rise", "short light"}


def test_the_counts_stop_at_their_ends_in_c():
    """A dose confirmed at witnessed 2**32 - 1, one written off at unwitnessed 65535, and one below each."""
    for witnessed, unwitnessed in ((0xFFFF_FFFF, 0xFFFF), (0xFFFF_FFFE, 0xFFFE), (0xFFFF, 0xFFFD)):
        lit = witness.Light(False, 0, 0, None)
        state = replace(BridgeState.reset(), wit=lit, session=True, armed=True, last_hb_us=1_000_000, witnessed=witnessed,
                        unwitnessed=unwitnessed, reward=1, last_number=1, asked=3, sent=2, sends=(1_000_000, 1_000_100),
                        first_sent_us=1_000_000)
        final: list = []
        # The light goes dark, comes back 87 ms later, and nothing follows.
        run_both({0: {"frame": encode(Heartbeat(), seq=1)}, 20: {"witness_high": True}, 890: {"witness_high": False}}, 6_000,
                 start_us=1_000_200, state=state, final=final)
        for s in final:
            assert s.witnessed == min(0xFFFF_FFFF, witnessed + 1)
            assert s.unwitnessed == min(0xFFFF, unwitnessed + 1)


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
            body = bytes([ver, typ]) + rng.randbytes(2) + rng.randbytes(rng.randrange(0, 34))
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
    """The policy-v4.json scenarios through a sanitized bc_tick. The driver prints the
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
