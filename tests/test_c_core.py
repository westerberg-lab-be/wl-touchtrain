"""The C bridge core (firmware/core/bridge_core.c), built for the host and
held to the Python oracle: the protocol and policy vector files, a scripted
differential run against policy.tick, the controller's extra invariants on
every scenario, and a decode fuzz against decode_frame (also run under
AddressSanitizer and UBSan where the compiler has them).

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
from functools import cache
from pathlib import Path

import pytest

from wl_touchtrain.bridge import policy
from wl_touchtrain.bridge.policy import BridgeState, Inputs, tick
from wl_touchtrain.bridge.protocol import (
    DecodeError, Dose, Heartbeat, Session, _cobs_encode, crc16_ccitt_false,
    decode_frame, encode,
)
from wl_touchtrain.bridge.vectors import msg_to_json

ROOT = Path(__file__).resolve().parent.parent
HOST = ROOT / "firmware" / "host"
BUILD = HOST / "build"
VECTORS = ROOT / "docs" / "bridge-vectors"
SO = "dylib" if sys.platform == "darwin" else "so"

TX_MAX = 3
TYPES = {"Hello": 0x01, "Session": 0x02, "Heartbeat": 0x03, "Code": 0x04, "Dose": 0x05,
         "Ack": 0x80, "HelloAck": 0x81, "Scale": 0x82, "State": 0x83, "Nack": 0x8F}
TYPE_NAMES = {v: k for k, v in TYPES.items()}
REASONS = ["", "BAD_VERSION", "NOT_OPEN", "NOT_ARMED", "K_RANGE", "QUEUE_FULL", "BAD_ARG"]
LIGHTS = ["OFF", "GREEN_SLOW", "AMBER_IDLE", "RED_FAST"]
ERRORS = {-1: "cobs", -2: "short", -3: "crc", -4: "bad_version", -5: "unknown_type",
          -6: "bad_length", -7: "bad_arg"}
STATE_FLAGS = ("armed", "session", "hb_ok", "recorder_ok", "witness_fault")


# --- ctypes mirrors of bridge_core.h --------------------------------------------------

class CSession(Structure):
    _fields_ = [("open", c_bool)]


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
                ("recorder_ok", c_bool), ("witness_fault", c_bool), ("light", c_uint8)]


class CPayload(Union):
    _fields_ = [("session", CSession), ("code", CCode), ("dose", CDose),
                ("hello_ack", CHelloAck), ("ack", CAck), ("nack", CNack),
                ("scale", CScale), ("state", CStateMsg)]


class CMsg(Structure):
    _fields_ = [("type", c_uint8), ("u", CPayload)]


class CFrame(Structure):
    _fields_ = [("has_header", c_bool), ("seq", c_uint16), ("type", c_uint8), ("msg", CMsg)]


class CState(Structure):
    _fields_ = [("fw", c_uint32), ("board_rev", c_uint8), ("session", c_bool),
                ("armed", c_bool), ("hb_lost", c_bool), ("opened_us", c_uint64),
                ("has_last_hb", c_bool), ("last_hb_us", c_uint64),
                ("has_last_barcode", c_bool), ("last_barcode_us", c_uint64),
                ("has_witness_since", c_bool), ("witness_since_us", c_uint64),
                ("queued", c_uint8), ("pulse_high", c_bool), ("rise_us", c_uint64),
                ("fall_us", c_uint64), ("sample_index", c_uint32),
                ("has_code_ack", c_bool), ("code_ack_seq", c_uint16),
                ("has_last_state", c_bool), ("last_state", CStateMsg),
                ("last_state_us", c_uint64)]


class CInputs(Structure):
    _fields_ = [("now_us", c_uint64), ("rx_frame", POINTER(c_uint8)), ("rx_len", c_size_t),
                ("witness_high", c_bool), ("barcode_edge", c_bool), ("adc_drdy", c_bool)]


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
           "bc_msg_t": CMsg, "bc_frame_t": CFrame, "bc_state_t": CState,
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
    return so


@cache
def facts() -> dict[str, int]:
    n = c_size_t()
    table = lib().bc_host_facts(byref(n))
    return {table[i].name.decode(): table[i].value for i in range(n.value)}


@cache
def vectors(which: str) -> dict:
    return json.loads((VECTORS / f"{which}-v1.json").read_text())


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
        for f in STATE_FLAGS:
            setattr(c.u.state, f, m[f])
        c.u.state.light = LIGHTS.index(m["light"])
    return c


def msg_from_c(c: CMsg) -> dict:
    t = TYPE_NAMES[c.type]
    out: dict = {"type": t}
    if t == "Session":
        out["open"] = c.u.session.open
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
                 drdy: bool) -> bytes:
        inp = self.inp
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
             barcode: bool = False, drdy: bool = False) -> dict:
        self.tick_raw(now, frame, witness, barcode, drdy)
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
    prev_raw, prev = None, None
    for i in range(sc["ticks"]):
        r = inputs.get(i)
        frame, edge, drdy = None, False, False
        if r is not None:
            if r.get("reset"):
                br.reset()
                base = i
            level = r.get("witness_high", level)
            if "frame_hex" in r:
                frame = bytes.fromhex(r["frame_hex"])
            edge, drdy = r.get("barcode_edge", False), r.get("adc_drdy", False)
        raw = br.tick_raw((i - base) * tick_us, frame, level, edge, drdy)
        assert in_flight(br.state) <= IN_FLIGHT_MAX, (sc["name"], i)
        if raw != prev_raw:
            cur = outputs_from_c(br.out)
            if cur != prev:
                records.append({"i": i, **cur})
                prev = cur
            prev_raw = raw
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
    for name, value in vectors("policy")["constants"].items():
        assert f[f"BC_{name}"] == value, name
    assert f["BC_PROTOCOL_VERSION"] == 1
    assert f["BC_TX_MAX"] == TX_MAX
    assert f["BC_FRAME_MAX"] == 21      # Scale, the note's largest frame on the wire


def test_encode_refuses_what_the_oracle_refuses():
    assert c_encode({"type": "Dose", "k": 0}, 1) == b""
    assert c_encode({"type": "Dose", "k": 16}, 1) == b""
    c = msg_to_c({"type": "Nack", "seq": 1, "reason": "BAD_ARG"})
    for reason in (0, 7, 255):
        c.u.nack.reason = reason
        assert lib().bc_encode(byref(c), 1, ctypes.create_string_buffer(64), 64) == 0
    c = msg_to_c({"type": "State", "armed": False, "session": False, "hb_ok": False,
                  "recorder_ok": False, "witness_fault": False, "light": "OFF"})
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
    cases = [
        ("bad_arg", frame(bytes([1, TYPES["Dose"], 9, 0, 0]))),              # k = 0
        ("bad_arg", frame(bytes([1, TYPES["State"], 1, 0, 0x01, 4]))),       # light 4
        ("bad_length", frame(bytes([1, TYPES["Dose"], 9, 0]))),
        ("crc", frame(bytes([1, TYPES["Dose"], 9, 0, 1, 0, 0]), crc=False)),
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
             tick_us: int = policy.TICK_US, peak: list[int] | None = None) -> list[dict]:
    """Feed the same inputs to policy.tick and bc_tick; assert they agree on
    every tick and return the outputs. A script entry may hold "frame" (bytes),
    "reset", "witness_high" (a level that holds), "barcode_edge", "adc_drdy".
    On every tick, both states hold at most IN_FLIGHT_MAX pulses; `peak`, if given,
    receives the most either held."""
    s, br = BridgeState.reset(), CBridge()
    base, offset, level, outs = 0, start_us, False, []
    peak = peak if peak is not None else [0]
    for i in range(ticks):
        e = script.get(i, {})
        if e.get("reset"):                  # the clock restarts at 0
            s = BridgeState.reset()
            br.reset()
            base, offset = i, 0
        level = e.get("witness_high", level)
        frame = e.get("frame")
        now = offset + (i - base) * tick_us
        rx = decode_frame(frame) if frame is not None else None
        s, o = tick(s, Inputs(now, rx, level, e.get("barcode_edge", False),
                              e.get("adc_drdy", False)))
        want = outputs_from_oracle(o)
        got = br.tick(now, frame, level, e.get("barcode_edge", False), e.get("adc_drdy", False))
        # The 15-pulse bound, on both states, every tick.
        assert in_flight(s) <= IN_FLIGHT_MAX, ("oracle", i, now, s.queued, s.pulse_high)
        assert in_flight(br.state) <= IN_FLIGHT_MAX, ("C", i, now, br.state.queued)
        assert got == want, (i, now, got, want)
        outs.append(got)
        peak[0] = max(peak[0], in_flight(s), in_flight(br.state))
    assert br.max_tx <= TX_MAX
    return outs


def _queue_full_on_falling_tick(start_us: int):
    """Open, arm, Dose(15). On the tick the first pulse falls, Dose(1) is
    answered (step 5) before the pulse generator drops the pulse (step 6), so
    the pulse still counts: 14 queued + 1 HIGH + 1 > 15 is QUEUE_FULL. A
    Dose(1) on the next tick fits."""
    first = (policy.DOSE_LOW_MIN_US + policy.TICK_US - 1) // policy.TICK_US
    script = {
        first: {"frame": encode(Session(True), seq=1)},
        first + 1: {"frame": encode(Heartbeat(), seq=2)},
        first + 2: {"frame": encode(Dose(15), seq=3)},
    }
    rise = first + 2                                    # armed, queued, LOW >= 50 ms
    fall = rise + policy.DOSE_HIGH_US // policy.TICK_US
    script[fall] = {"frame": encode(Dose(1), seq=4)}
    script[fall + 1] = {"frame": encode(Dose(1), seq=5)}
    for i in range(fall + 100):
        if i % 2000 == 0 and i not in script:
            script[i] = {"barcode_edge": True}
    outs = run_both(script, fall + 100, start_us=start_us)
    assert outs[rise]["dose_mcu"] and not outs[rise - 1]["dose_mcu"]
    assert outs[fall - 1]["dose_mcu"] and not outs[fall]["dose_mcu"]
    assert {"type": "Nack", "seq": 4, "reason": "QUEUE_FULL"} in outs[fall]["tx"]
    assert any(m["type"] == "Ack" and m["seq"] == 5 for m in outs[fall + 1]["tx"])
    return outs


def test_queue_full_on_a_pulse_falling_tick_still_counts_that_pulse():
    _queue_full_on_falling_tick(0)


def test_time_is_64_bit_past_the_u32_wrap():
    # 2**32 us is 71.6 min. Start 30 ms before it so the burst, the queue-full
    # tick and the State period all straddle the wrap.
    _queue_full_on_falling_tick((1 << 32) - 30_000)
    # An armed session whose heartbeats, barcode edges and State period run
    # across the wrap, and a Dose after it: a u32 clock would see the next
    # heartbeat 71.6 min in the past and latch a loss.
    script = {i: {"frame": encode(Heartbeat(), seq=1 + i // 2500)} for i in range(0, 30_000, 2500)}
    script.update({i: {"barcode_edge": True} for i in range(1, 30_000, 10_000)})
    script[10] = {"frame": encode(Session(True), seq=100)}
    script[12_000] = {"frame": encode(Dose(2), seq=101)}
    start = (1 << 32) - 1_000_000                   # the wrap is at tick 10_000
    outs = run_both(script, 30_000, start_us=start)
    assert outs[12_000]["tx"][0] == {"type": "Ack", "seq": 101,
                                     "t_mcu_us": start + 12_000 * policy.TICK_US}
    assert all(o["light"] == "GREEN_SLOW" for o in outs[2_500:])
    assert sum(1 for a, b in zip(outs, outs[1:]) if b["dose_mcu"] and not a["dose_mcu"]) == 2


def test_random_ticks_match_the_oracle():
    """Denser than the vector file's random scenarios: a host frame on about a
    third of the ticks, junk among them, edges and witness toggles."""
    rng = random.Random(20261208)
    valid = [encode(Session(True), seq=1), encode(Session(False), seq=2),
             encode(Heartbeat(), seq=3), *(encode(Dose(k), seq=10 + k) for k in (1, 2, 7, 15))]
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
        if rng.random() < 0.001:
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
    run_both(script, 60_000, peak=peak)
    # The bound is reached, so the per-tick check in run_both is not vacuous here.
    assert peak[0] == IN_FLIGHT_MAX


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
            ver = rng.choice([1, 1, 1, 0, 2, rng.randrange(256)])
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
            body = bytes([1, rng.choice(list(TYPES.values()))]) + rng.randbytes(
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
    """The 41 scenarios through a sanitized bc_tick. The driver prints the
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
        lines.append("I {} {} {} {} {} {}".format(
            r["i"], int(r.get("reset", False)),
            {None: -1, False: 0, True: 1}[r.get("witness_high")],
            int(r.get("barcode_edge", False)), int(r.get("adc_drdy", False)),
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
    long = _cobs_encode(_with_crc(bytes([1, TYPES["Session"], 0x34, 0x12]) + bytes(range(1, 256)) * 2)) + b"\0"
    assert len(long) > 500
    sc = {"name": "long frame", "ticks": 4, "tick_us": 100,
          "inputs": [{"i": 1, "frame_hex": long.hex()}]}
    got = tickrun(sc)
    assert got == c_run(sc)
    assert any(m.get("type") == "Nack" and m.get("seq") == 0x1234
               for rec in got for m in rec.get("tx", [])), got
