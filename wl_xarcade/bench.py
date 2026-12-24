"""Bench client for the carrier's bridge MCU. For the bench only: never while wl-xcon runs.

    python -m wl_xarcade.bench [--port PATH] [--answer-timeout-ms MS] COMMAND ...

    hello [--hold S]              Hello; print HelloAck; heartbeat for S seconds
    open [--hold S]               close, open, arm; hold until Ctrl-C (or S s); close
    close                         Session(open=False)
    code WORD [WORD ...]          strobe each word (0x0000-0xFFFF), in order;
         [--repeat R] [--window W] with --session, inside an open session whose scale
         [--session]              stream is checked as scale-dump does
    dose K [--stop-after S]       open, arm, one reward of K doses, wait for its result,
         [--hold S]               close; with --stop-after, Stop it S seconds in
    series KxN [KxN ...]          for docs/bench-day.md step 13a: N rewards of K doses each, in
           --out FILE             one session, never more than the minute allows; every result
                                  goes to FILE as a line of JSON, for wl_xarcade.pump_check
    clear N                       ClearAnomaly(N): only after the pump's own totals have been
                                  compared with what the bridge counted
    heartbeat-off [--dose K]      open, arm, stop heartbeats: time the disarm, probe that a
                  [--dose-after S] Dose is Nacked, re-arm by close and open, close
    scale-dump [--seconds S]      open, collect Scale frames, check the index run, close
               [--out CSV]

A reward passes only if the bridge confirms every dose by the pump's light. It is
numbered one above the last the bridge knows of. A Dose is Nacked JUICER_NOT_READY
unless the light has been on for more than 200 ms, 600 ms have passed since a reset
of the bridge, and no anomaly is latched.

It is a host of docs/wl-xcon-interface-note.md, and keeps the contract that note
sets for one:

- Hello is the first frame after the port opens (§1). A HelloAck whose proto is
  not 4, a `bad_version` answer, or no HelloAck at all refuses the device, and
  nothing more is sent (§1).
- Heartbeats go every 250 ms from the Hello on, session or not (§5), and stop
  only in `heartbeat-off`, on purpose.
- A session is armed by close, open, then a heartbeat (§4): every command that
  opens one does exactly that, and closes it before it exits.
- Answers are matched by seq, never by order (§3). Several frames may be
  outstanding; an answer to a seq with nothing outstanding is a fault.
- Every Nack is a fault, and so is silence past the answer threshold (§3). The
  one exception is `heartbeat-off`'s probe: it sends Dose(1) to a bridge it has
  just disarmed, declared beforehand to expect Nack(NOT_ARMED), and an Ack to
  it is a fault. Nothing is retried.
- The port is read continuously, so State and Scale frames interleave freely.
- A session this run may have opened is closed before it exits, whatever ends
  the run: a pass, a fault, SIGINT or SIGTERM, or any other exception (which is
  then re-raised). The flag is set before Session(open=True) is written, so an
  open whose Ack never came is closed too: a close is always Acked (note §3).
  The one exception is a refusal (`Refused`) mid-session, e.g. a `bad_version`
  frame: the note says to send nothing more to a refused device (§1), so no
  close is sent, and the bridge disarms itself on the heartbeat timeout, 1 s
  after the last heartbeat (§4).
- Only frames a caller waits for keep their answers, and a seq is never reused
  while an answer to its earlier frame may still be owed or kept, so after the
  seq wraps at 0xFFFF no old answer can match a new frame.

The port: it refuses to start if another process holds the advisory lock on the
device. The lock is flock(LOCK_EX | LOCK_NB) on the opened tty, taken before the
line settings are touched. pyserial's `exclusive=True` takes the same lock
(serialposix.py:381-389, pyserial 3.5; [unverified here]: pyserial is not
installed in this environment), so a wl-xcon that opens the port that way
and bench exclude each other. A process that opens the port without taking the lock
is not detected (hardware/carrier/bringup.md, "The device lock").

Exit status: 0 pass, 1 fault, 2 usage, 3 port not opened or held, 4 device
refused, 130 interrupted.
"""

from __future__ import annotations

import argparse
import dataclasses
import fcntl
import json
import math
import os
import select
import signal
import statistics
import sys
import termios
import threading
import time
import tty
from collections import deque
from dataclasses import dataclass
from typing import Callable, TextIO

from .bridge.policy import DOSE_HIGH_US, DOSE_LOW_MIN_US, HEARTBEAT_TIMEOUT_US, STALL_US
from .bridge.protocol import (
    PROTOCOL_VERSION, Ack, ClearAnomaly, Code, DecodeError, Dose, Heartbeat, Hello, HelloAck,
    LightPattern, Nack, NackReason, Reward, RewardEnd, Scale, Session, State, Stop, decode_frame, encode,
)

DEFAULT_PORT = "/dev/wl-xarcade-bridge"   # the udev rule's symlink (note §1)
HEARTBEAT_PERIOD_S = 0.250                    # note §5
ANSWER_GUARANTEE_S = 0.020                    # note §3: the bridge's, from write()
# The host's threshold is a host setting, larger than 20 ms and unmeasured (note §3).
# 100 ms is this tool's choice, not a measured figure.
DEFAULT_ANSWER_TIMEOUT_MS = 100
# After the open, wait this long and flush again, so bytes the MCU sent before it
# saw DTR rise (firmware/README.md, "USB") are not read as a frame. A choice.
SETTLE_S = 0.1
STATE_WAIT_S = 1.5        # State is sent on change and at 1 Hz (note §5)

EXIT_OK, EXIT_FAULT, EXIT_USAGE, EXIT_BUSY, EXIT_REFUSED, EXIT_INTERRUPTED = 0, 1, 2, 3, 4, 130


class Fault(Exception):
    """The note's fault: a Nack, silence, or a frame that makes no sense."""


class Refused(Exception):
    """The device is refused (note §1). Nothing more is sent."""


class Busy(Exception):
    """The port could not be opened, or another process holds its lock."""


class Interrupted(Exception):
    """SIGINT or SIGTERM, noticed at a safe point."""


_interrupted = threading.Event()


def _on_signal(signum, frame) -> None:
    _interrupted.set()


def open_port(path: str) -> int:
    """Open the tty, take the advisory lock, then make it raw and flush it.

    The lock comes first: until it is held, the line settings may be another
    process's, so nothing is changed and nothing is read or written."""
    try:
        fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    except OSError as e:
        raise Busy(f"cannot open {path}: {e.strerror}") from None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise Busy(f"{path} is held by another process (its advisory lock is taken). "
                   "Is wl-xcon running? bench and wl-xcon never share the port "
                   "(interface note §1)") from None
    try:
        tty.setraw(fd)
        termios.tcflush(fd, termios.TCIOFLUSH)
        time.sleep(SETTLE_S)
        termios.tcflush(fd, termios.TCIFLUSH)
    except (termios.error, OSError) as e:
        os.close(fd)                # releases the lock
        reason = e.args[1] if len(e.args) > 1 else e
        raise Busy(f"{path} is not a serial port that takes raw mode ({reason})") from None
    return fd


def _state_line(s: State) -> str:
    return (f"State armed={int(s.armed)} session={int(s.session)} hb_ok={int(s.hb_ok)} "
            f"recorder_ok={int(s.recorder_ok)} witness_fault={int(s.witness_fault)} "
            f"light={s.light.name} owed={s.owed} unsent={s.unsent} witnessed={s.witnessed} "
            f"unwitnessed={s.unwitnessed} last_witness_us={s.last_witness_us} "
            f"juicer_ready={int(s.juicer_ready)} witness_anomaly={int(s.witness_anomaly)}")


def _reward_line(r: Reward) -> str:
    return (f"Reward {r.reward}: {r.end.name}, asked {r.asked}, sent {r.sent}, confirmed {r.confirmed}, "
            f"odd darks {r.odd_darks}, odd lights {r.odd_lights}, ready={int(r.ready)}, "
            f"first sent {r.first_sent_us} us, last confirmed {r.last_confirmed_us} us")


@dataclass
class _Pending:
    msg: object
    t_sent: float
    expect: NackReason | None = None
    keep: bool = True           # False: nobody waits for the answer (the timer's heartbeats)


class Link:
    """The host side of one open port. Single-threaded: every wait reads the
    port and sends the heartbeats that fall due while it waits."""

    def __init__(self, fd: int, out: TextIO,
                 answer_timeout_s: float = DEFAULT_ANSWER_TIMEOUT_MS / 1000,
                 clock: Callable[[], float] = time.monotonic):
        self.fd = fd
        self.out = out
        self.timeout = answer_timeout_s
        self.clock = clock
        self.t0 = clock()
        self._seq = 0
        self._pending: dict[int, _Pending] = {}
        self._hello: _Pending | None = None
        self._abandoned: set[int] = set()
        self._done: dict[int, Ack | Nack] = {}
        self._buf = bytearray()
        # Whole frames read but not yet dispatched. If dispatching one raises,
        # the rest stay here and the next wait dispatches them, so the stream
        # stays in step for the clean-up's close.
        self._frames: deque[tuple[bytes, float]] = deque()
        self.heartbeats = False
        self._next_hb = math.inf
        self.last_hb_sent: float | None = None
        self.hello_ack: HelloAck | None = None
        self.state: State | None = None
        self.state_t: float | None = None
        self.on_scale: Callable[[float, Scale], None] | None = None
        self.rtts: list[float] = []
        self._mcu_seq: int | None = None        # the header seq due next; None until the first frame
        self.session_open = False
        # Set by the clean-up. From then on a log that fails (a broken pipe
        # under `| head`) is dropped, and a second SIGINT or SIGTERM is
        # ignored, so nothing but the answer threshold can stop the close.
        self.cleaning = False
        self.result: Reward | None = None       # the last reward's, from the bridge (number 0: none since its start)

    @classmethod
    def open(cls, path: str, out: TextIO,
             answer_timeout_s: float = DEFAULT_ANSWER_TIMEOUT_MS / 1000) -> Link:
        return cls(open_port(path), out, answer_timeout_s)

    def __enter__(self) -> Link:
        return self

    def __exit__(self, *exc) -> None:
        os.close(self.fd)           # releases the lock

    def log(self, text: str) -> None:
        try:
            print(f"{self.clock() - self.t0:8.3f}  {text}", file=self.out, flush=True)
        except Exception:
            if not self.cleaning:
                raise

    # -- sending ----------------------------------------------------------
    def _write(self, data: bytes) -> None:
        """Write the whole frame, or fault: past the answer threshold, a port
        that will not take a frame is as silent as one that does not answer."""
        view = memoryview(data)
        deadline = self.clock() + self.timeout
        while view:
            if _interrupted.is_set() and not self.cleaning:
                raise Interrupted()
            left = deadline - self.clock()
            if left <= 0:
                raise Fault(f"the port did not take a {len(data)}-byte frame within "
                            f"{self.timeout * 1000:.0f} ms")
            _, ready, _ = select.select([], [self.fd], [], min(left, 0.1))
            if not ready:
                continue
            try:
                n = os.write(self.fd, view)
            except BlockingIOError:
                continue
            except OSError as e:
                raise Fault(f"the port failed on write: {e.strerror}") from None
            view = view[n:]

    def _next_seq(self) -> int:
        """The next free seq. After the wrap at 0xFFFF, a seq whose earlier
        frame is still outstanding or abandoned (its answer may yet come) is
        skipped, and an answer kept for it and never collected is dropped."""
        for _ in range(0x10000):
            seq = self._seq
            self._seq = (seq + 1) & 0xFFFF
            if seq in self._pending or seq in self._abandoned:
                continue
            self._done.pop(seq, None)
            return seq
        raise Fault("every seq is outstanding or abandoned")

    def send(self, msg, expect: NackReason | None = None, keep: bool = True) -> int:
        """Send one frame; return its seq. The send instant is taken just
        before write(), the same side for every frame (note §6). With
        keep=False nobody will wait for the answer, so it is checked (a Nack
        is still a fault) and timed, but not kept."""
        if isinstance(msg, Hello) and self._hello is not None:
            raise Fault("a second Hello while one is outstanding (note §1)")
        seq = self._next_seq()
        frame = encode(msg, seq)
        t = self.clock()
        self._write(frame)
        pending = _Pending(msg, t, expect, keep)
        if isinstance(msg, Hello):
            self._hello = pending
        else:
            self._pending[seq] = pending
        if isinstance(msg, Heartbeat):
            self.last_hb_sent = t
            self._next_hb = t + HEARTBEAT_PERIOD_S
        return seq

    def start_heartbeats(self) -> None:
        self.heartbeats = True
        self._next_hb = self.clock()

    def stop_heartbeats(self) -> None:
        self.heartbeats = False
        self._next_hb = math.inf

    # -- receiving --------------------------------------------------------
    def _step(self, deadline: float) -> None:
        if _interrupted.is_set() and not self.cleaning:
            raise Interrupted()
        if self._frames:
            self._dispatch_frames()
            return
        now = self.clock()
        if self.heartbeats and now >= self._next_hb:
            self.send(Heartbeat(), keep=False)
        self._check_timeouts(self.clock())
        until = min([deadline, self._next_hb if self.heartbeats else math.inf,
                     now + 0.1] + [p.t_sent + self.timeout for p in self._outstanding()])
        ready, _, _ = select.select([self.fd], [], [], max(0.0, until - self.clock()))
        if ready:
            self._read()

    def _outstanding(self) -> list[_Pending]:
        return list(self._pending.values()) + ([self._hello] if self._hello else [])

    def _check_timeouts(self, now: float) -> None:
        for seq, p in list(self._pending.items()):
            if now - p.t_sent > self.timeout:
                raise Fault(f"no answer to {p.msg!r} seq={seq} within "
                            f"{self.timeout * 1000:.0f} ms (note §3: silence is a fault)")
        if self._hello and now - self._hello.t_sent > self.timeout:
            raise Refused(f"no HelloAck within {self.timeout * 1000:.0f} ms (note §1)")

    def _read(self) -> None:
        try:
            data = os.read(self.fd, 4096)
        except BlockingIOError:
            return
        except OSError as e:
            raise Fault(f"the port failed on read ({e.strerror}): the MCU reset or "
                        "USB went (note §3)") from None
        if not data:
            raise Fault("the port closed: the MCU reset or USB went (note §3)")
        t = self.clock()
        for b in data:
            self._buf.append(b)
            if b == 0:
                self._frames.append((bytes(self._buf), t))
                self._buf.clear()
        self._dispatch_frames()

    def _dispatch_frames(self) -> None:
        while self._frames:
            frame, t = self._frames.popleft()
            self._dispatch(decode_frame(frame), t)

    def _dispatch(self, result, t: float) -> None:
        if self.hello_ack is None:
            # Up to one USB packet meant for the program before may come first,
            # and may end in the middle of a frame (note §1).
            old = result.kind != "bad_version" if isinstance(result, DecodeError) else not isinstance(result[1], HelloAck)
            if old:
                return
        if isinstance(result, DecodeError):
            if result.kind == "bad_version":
                raise Refused(f"a frame from the bridge has another version: {result.detail}")
            raise Fault(f"a frame from the bridge did not decode ({result.kind} "
                        f"{result.detail})".rstrip(" )") + ")")
        seq, msg = result
        lost = 0 if self._mcu_seq is None else (seq - self._mcu_seq) & 0xFFFF
        self._mcu_seq = (seq + 1) & 0xFFFF
        self._take(msg, t)
        if lost:                            # the MCU numbers all it makes (note §2)
            note = f"{lost} message{'s' if lost > 1 else ''} from the bridge {'were' if lost > 1 else 'was'} lost before {msg!r}"
            if not self.cleaning:
                raise Fault(note)
            self.log(f"WARN {note}")

    def _take(self, msg, t: float) -> None:
        if isinstance(msg, HelloAck):
            if self._hello is None:
                raise Fault("a HelloAck with no Hello outstanding")
            self.rtts.append(t - self._hello.t_sent)
            self._hello = None
            self.hello_ack = msg
            self.log(f"HelloAck proto={msg.proto} fw={msg.fw} board_rev={msg.board_rev} "
                     f"most_doses={msg.most_doses} most_a_minute={msg.most_a_minute} boot={msg.boot}")
        elif isinstance(msg, (Ack, Nack)):
            self._answer(msg, t)
        elif isinstance(msg, State):
            if msg != self.state:
                self.log(_state_line(msg))
            was = self.state is not None and self.state.witness_anomaly
            self.state, self.state_t = msg, t
            if msg.witness_anomaly and not was:
                self.log("WARN witness_anomaly=1: a dose is missing though the light is on. Compare the pump's totals; "
                         "then `clear` with the reward's number. Until then the bridge refuses every reward")
        elif isinstance(msg, Reward):
            if msg != self.result and msg.reward:
                self.log(_reward_line(msg))
            self.result = msg
        elif isinstance(msg, Scale):
            if self.on_scale is not None:
                self.on_scale(t, msg)
        else:
            raise Fault(f"the bridge sent a host's frame type: {msg!r}")

    def _answer(self, msg: Ack | Nack, t: float) -> None:
        name = type(msg).__name__
        if msg.seq in self._abandoned:
            self._abandoned.discard(msg.seq)
            self.log(f"late {name} for seq={msg.seq}, after its fault")
            return
        p = self._pending.pop(msg.seq, None)
        if p is None:
            raise Fault(f"{name} for seq={msg.seq}, which has no frame outstanding")
        self.rtts.append(t - p.t_sent)
        if isinstance(msg, Nack):
            if p.expect is not None and msg.reason == p.expect:
                self.log(f"{p.msg!r} seq={msg.seq}: Nack({msg.reason.name}), as probed")
            else:
                raise Fault(f"Nack({msg.reason.name}) for {p.msg!r} seq={msg.seq}: "
                            "every Nack is a fault (note §3)")
        elif p.expect is not None:
            raise Fault(f"{p.msg!r} seq={msg.seq} was Acked; the bridge should have "
                        f"refused it with Nack({p.expect.name})")
        else:
            if not isinstance(p.msg, Heartbeat):
                self.log(f"{p.msg!r} seq={msg.seq}: Ack t_mcu_us={msg.t_mcu_us}")
        if p.keep:
            self._done[msg.seq] = msg

    # -- waiting ----------------------------------------------------------
    def wait_for(self, pred: Callable[[], bool], seconds: float) -> bool:
        deadline = self.clock() + seconds
        while not pred():
            if self.clock() >= deadline:
                return False
            self._step(deadline)
        return True

    def pump(self, seconds: float) -> None:
        self.wait_for(lambda: False, seconds)

    def wait_answer(self, seq: int) -> Ack | Nack:
        if not self.wait_for(lambda: seq in self._done, self.timeout * 2 + 0.1):
            raise Fault(f"no answer for seq={seq}")
        return self._done.pop(seq)

    def request(self, msg, expect: NackReason | None = None) -> Ack | Nack:
        return self.wait_answer(self.send(msg, expect))

    def hello(self) -> HelloAck:
        self.send(Hello())
        self.wait_for(lambda: self.hello_ack is not None, self.timeout * 2 + 0.1)
        if self.hello_ack is None:
            raise Refused("no HelloAck (note §1)")
        if self.hello_ack.proto != PROTOCOL_VERSION:
            raise Refused(f"HelloAck proto={self.hello_ack.proto}; this host speaks "
                          f"protocol {PROTOCOL_VERSION} only (note §1)")
        return self.hello_ack

    def abandon_outstanding(self) -> None:
        """After a fault: answers still owed are logged when they come, not faulted."""
        self._abandoned |= set(self._pending)
        self._pending.clear()
        self._done.clear()

    def report(self) -> None:
        if not self.rtts:
            self.log("answers: 0")
            return
        ms = sorted(r * 1000 for r in self.rtts)
        over = sum(1 for r in self.rtts if r > ANSWER_GUARANTEE_S)
        self.log(f"answers: {len(ms)}, round trip min {ms[0]:.2f} ms, median {statistics.median(ms):.2f} ms, "
                 f"max {ms[-1]:.2f} ms, over 20 ms: {over}")


# -- sessions -------------------------------------------------------------

def _begin(link: Link) -> None:
    link.hello()
    link.start_heartbeats()


# After the close that precedes every open, wait this long before the open, so a
# previous run's last Scale frames (sent after its close, firmware/README.md
# "Scale ADCs") cannot be taken for the new run's. A choice.
STRAGGLER_DRAIN_S = 0.05


def _open_session(link: Link, before_open: Callable[[], None] | None = None) -> None:
    """Close, open, heartbeat: the note's re-arm order (§4), used for every open.
    The close is always Acked, and makes the open legal even if a session was
    left open (an open while open is Nack(BAD_ARG), §3). `before_open` runs after
    the close's stragglers have drained and before the open is sent, so that
    whatever it installs sees the new run from its index 0."""
    link.request(Session(False))
    link.session_open = False
    link.pump(STRAGGLER_DRAIN_S)
    if before_open is not None:
        before_open()
    # Set before the frame is written: if its Ack is lost, the bridge may
    # still have opened, and the clean-up's close must be sent (a close is
    # always Acked, note §3).
    link.session_open = True
    link.request(Session(True))
    link.request(Heartbeat())       # the first heartbeat after the open arms (§4)
    if not link.wait_for(lambda: bool(link.state and link.state.session
                                      and link.state.armed), STATE_WAIT_S):
        raise Fault("the session did not report armed after the open and a heartbeat")


JUICER_READY_WAIT_S = 1.5


def _wait_juicer_ready(link: Link) -> None:
    """Pump (so heartbeats go on) until State says juicer_ready, before a Dose.
    A Dose sent too early is Nack(JUICER_NOT_READY), a fault that is never
    retried; this wait is what keeps a bench run just after a reset from
    meeting it (ruling M). State comes on change and at 1 Hz."""
    if link.wait_for(lambda: bool(link.state and link.state.juicer_ready),
                     JUICER_READY_WAIT_S):
        return
    s = link.state
    raise Fault(f"juicer not ready after {JUICER_READY_WAIT_S} s: the pump's light is off, the last "
                "reward is not over, or its anomaly has not been cleared "
                f"(owed={s.owed if s else '?'}, "
                f"witness_anomaly={int(s.witness_anomaly) if s else '?'})")


def _close_session(link: Link) -> None:
    link.request(Session(False))
    link.session_open = False


def _hold(link: Link, seconds: float | None) -> None:
    """Pump for `seconds`, or until interrupted if None."""
    if seconds is None:
        try:
            link.pump(math.inf)
        except Interrupted:
            _interrupted.clear()
            link.log("interrupted: ending the hold")
    else:
        link.pump(seconds)


# -- commands -------------------------------------------------------------

def cmd_hello(link: Link, a) -> None:
    ack = link.hello()
    link.start_heartbeats()
    link.pump(a.hold)
    link.log(f"PASS hello: proto={ack.proto} fw={ack.fw} board_rev={ack.board_rev}")


def cmd_open(link: Link, a) -> None:
    _begin(link)
    _open_session(link)
    link.log("session open and armed; holding "
             + (f"{a.hold} s" if a.hold is not None else "until Ctrl-C"))
    _hold(link, a.hold)
    _close_session(link)
    link.log("PASS open: opened, armed, held and closed")


def cmd_close(link: Link, a) -> None:
    _begin(link)
    _close_session(link)
    link.log("PASS close: Acked")


def cmd_code(link: Link, a) -> None:
    _begin(link)
    words = a.words * a.repeat

    def send_all() -> None:
        outstanding: list[int] = []
        for w in words:
            if len(outstanding) >= a.window:
                link.wait_answer(outstanding.pop(0))
            outstanding.append(link.send(Code(w)))
        for seq in outstanding:
            link.wait_answer(seq)

    if a.session:
        run = _ScaleRun(link)
        n = run.check(_session_with_scales(link, run, send_all))
        link.log(f"PASS code: {len(words)} code(s) strobed and Acked inside a session; "
                 f"{n} samples, index 0..{n - 1} with no gap")
    else:
        send_all()
        link.log(f"PASS code: {len(words)} code(s) strobed and Acked")


def _give(link: Link, k: int) -> int:
    """Ask for one reward of k doses. Returns its number: one above the last the bridge knows of."""
    if k > link.hello_ack.most_doses:
        raise Fault(f"{k} doses are more than the {link.hello_ack.most_doses} this bridge gives in one reward")
    _wait_juicer_ready(link)
    number = (link.result.reward if link.result else 0) + 1
    link.request(Dose(number, k))
    return number


def _result(link: Link, number: int, k: int) -> Reward:
    """A dose takes 60 ms, or 100 ms at the slower preset; then one stall, the answer's time, and margin."""
    if not link.wait_for(lambda: link.result is not None and link.result.reward == number,
                         k * 0.1 + STALL_US / 1e6 + link.timeout + 1.0):
        raise Fault(f"no result for reward {number}")
    return link.result


def cmd_dose(link: Link, a) -> None:
    _begin(link)
    _open_session(link)
    number = _give(link, a.k)
    ends = (RewardEnd.DONE,)
    if a.stop_after is not None:
        link.pump(a.stop_after)
        link.request(Stop())
        ends = (RewardEnd.DONE, RewardEnd.STOPPED)
    r = _result(link, number, a.k)
    if r.end not in ends or r.confirmed != r.sent or (r.end == RewardEnd.DONE) != (r.confirmed == a.k):
        raise Fault(f"reward {number} of {a.k} doses ended {r.end.name}: sent {r.sent}, confirmed {r.confirmed}. "
                    "The missing ones may or may not have come: read the pump's totals")
    link.pump(a.hold)
    _close_session(link)
    link.log(f"PASS dose: reward {number}, {r.end.name}, {r.confirmed} of {a.k} doses confirmed by the pump's light")


MINUTE_HOST_S = 62.0        # the board counts whole seconds, both ends included (note §4)


def _wait_for_room(given: list[tuple[float, int]], now: float, k: int, most: int) -> float:
    """How long until k doses more fit in the minute, after rewards of (when each ended, its doses)."""
    room = most - k
    for ended, doses in reversed(given):
        room -= doses
        if room < 0:
            return max(0.0, ended + MINUTE_HOST_S - now)
    return 0.0


def cmd_series(link: Link, a) -> None:
    _begin(link)
    ack = link.hello_ack
    if too_many := [k for k, _ in a.plan if k > ack.most_doses]:
        raise Fault(f"{too_many[0]} doses are more than the {ack.most_doses} this bridge gives in one reward")
    try:
        file = open(a.out, "x")
    except OSError as e:
        raise Fault(f"{a.out}: {e.strerror}. A series needs a new file") from None
    with file as out:
        _open_session(link)
        # Always: a board that has restarted knows of no reward, and has forgotten its minute (note §4).
        link.log(f"waiting {MINUTE_HOST_S:.0f} s for a free minute, since rewards may have been given just now")
        link.pump(MINUTE_HOST_S)
        given: list[tuple[float, int]] = []
        for k, times in a.plan:
            for _ in range(times):
                if wait := _wait_for_room(given, link.clock(), k, ack.most_a_minute):
                    link.log(f"waiting {wait:.0f} s for room in the minute")
                    link.pump(wait)
                number = _give(link, k)
                r = _result(link, number, k)
                given.append((link.clock(), r.sent))
                out.write(json.dumps({**dataclasses.asdict(r), "end": r.end.name, "fw": ack.fw}) + "\n")
                out.flush()
                if r.end != RewardEnd.DONE:
                    raise Fault(f"reward {number} of {k} doses ended {r.end.name}: sent {r.sent}, confirmed {r.confirmed}. The series stops here")
        _close_session(link)
    link.log(f"PASS series: {len(given)} rewards, {sum(n for _, n in given)} doses, all confirmed. The times are pump_check's to judge")


def cmd_clear(link: Link, a) -> None:
    _begin(link)
    link.request(ClearAnomaly(a.number))
    link.log(f"PASS clear: the anomaly of reward {a.number} is cleared")


def _pulses_before(k: int, after_s: float) -> int:
    """The most pulses of a Dose(k) that can rise before the 1 s heartbeat
    timeout, when it reaches an idle bridge after_s into the silence. The first
    rises on the Dose's own tick; each next one HIGH + LOW = 60 ms later, or
    later still, since from the third on each waits for a confirmation. None
    rises at or past 1 s: the loss is checked first in the same tick and disarms.
    So the rises are at after_s + n x 60 ms < 1 s."""
    left_us = HEARTBEAT_TIMEOUT_US - round(after_s * 1e6)
    if left_us <= 0:
        return 0
    period_us = DOSE_HIGH_US + DOSE_LOW_MIN_US
    return min(k, -(-left_us // period_us))


def cmd_heartbeat_off(link: Link, a) -> None:
    """With --dose K, a reward of K is asked for --dose-after seconds into the
    silence, while the bridge is still armed. With K = 15 it needs at least
    0.9 s, so the loss at 1 s finds some doses not sent and must drop them:
    at most 9 pulses (_pulses_before), every one confirmed, and the result
    NO_HEARTBEAT is the row's pass. The recorder's rwd_cmd count shows the
    same number (docs/bench-day.md, step 14)."""
    _begin(link)
    _open_session(link)
    if a.dose:
        _wait_juicer_ready(link)
    number = None
    link.stop_heartbeats()
    t_last = link.last_hb_sent
    link.log("heartbeats stopped")
    timeout_s = HEARTBEAT_TIMEOUT_US / 1e6
    if a.dose:
        link.pump(max(0.0, t_last + a.dose_after - link.clock()))
        after = link.clock() - t_last
        number = _give(link, a.dose)
        link.log(f"a reward of {a.dose} asked for {after * 1000:.0f} ms after the last heartbeat; at "
                 f"most {_pulses_before(a.dose, after)} of its pulses fit before the 1 s "
                 "timeout")
    if not link.wait_for(lambda: bool(link.state and not link.state.armed),
                         timeout_s + link.timeout + 0.5):
        raise Fault("still armed well past 1 s after the last heartbeat")
    dt = link.state_t - t_last
    link.log(f"disarmed: State armed=0 arrived {dt * 1000:.0f} ms after the last "
             "heartbeat's write (MCU timeout 1 s)")
    if link.state.light != LightPattern.RED_FAST:
        raise Fault(f"disarmed but the light is {link.state.light.name}, not RED_FAST (note §5)")
    if dt > timeout_s + link.timeout:
        raise Fault(f"disarm took {dt * 1000:.0f} ms, past 1 s plus the answer threshold")
    if number is not None:
        r = _result(link, number, a.dose)
        most = _pulses_before(a.dose, after)
        if r.end not in (RewardEnd.NO_HEARTBEAT, RewardEnd.DONE) or r.sent > most or r.confirmed != r.sent:
            raise Fault(f"reward {number} ended {r.end.name}: sent {r.sent} (at most {most}), confirmed {r.confirmed}")
    probe = (link.result.reward if link.result else 0) + 1
    link.request(Dose(probe, 1), expect=NackReason.NOT_ARMED)
    link.start_heartbeats()
    link.request(Heartbeat())
    link.request(Dose(probe, 1), expect=NackReason.NOT_ARMED)
    link.log("heartbeats resumed; a late heartbeat did not re-arm")
    _open_session(link)
    link.log("re-armed by close, open and a heartbeat")
    _close_session(link)
    link.log("PASS heartbeat-off: disarmed on silence, Dose refused until close and open")


class _ScaleRun:
    """One session's Scale frames, with the index run checked as note §7 asks:
    from 0 at the open, no index skipped, no overrun flag."""

    def __init__(self, link: Link, csv_path: str | None = None):
        self.link = link
        self.seen: list[int] = []
        self.overruns = 0
        self.rows = open(csv_path, "w") if csv_path else None
        if self.rows:
            self.rows.write("t_host_s,index,ch0,ch1,status\n")

    def __call__(self, t: float, s: Scale) -> None:
        self.seen.append(s.index)
        self.overruns += s.status & 1
        if self.rows:
            self.rows.write(f"{t - self.link.t0:.6f},{s.index},{s.ch0},{s.ch1},{s.status}\n")

    def close(self) -> None:
        if self.rows:
            self.rows.close()

    def check(self, elapsed: float) -> int:
        seen, n = self.seen, len(self.seen)
        gaps = [(x, y) for x, y in zip(seen, seen[1:]) if y != x + 1]
        rate = n / elapsed if elapsed > 0 else 0.0
        first, last = (seen[0], seen[-1]) if seen else ("-", "-")
        self.link.log(f"{n} samples, index {first}..{last}, {rate:.1f} SPS, "
                      f"overrun flags {self.overruns}")
        if not seen:
            raise Fault("no Scale frames arrived (docs/bench-day.md, the scales step: check "
                        "the GPIO interrupt on ADC_DRDY first)")
        if seen[0] != 0 or gaps or self.overruns:
            where = (f"first index {seen[0]}" if seen[0] != 0
                     else f"index skipped at {gaps[0]}" if gaps else "overrun flagged")
            raise Fault(f"UNALIGNABLE: {where} (note §7: an index gap marks the run unalignable)")
        return n


def _session_with_scales(link: Link, run: _ScaleRun, body: Callable[[], None]) -> float:
    """Open and arm a session with `run` collecting its Scales from index 0, run
    `body`, close, and return the seconds the session was open."""
    try:
        _open_session(link, before_open=lambda: setattr(link, "on_scale", run))
        t_open = link.clock()
        body()
        elapsed = link.clock() - t_open
        _close_session(link)
        link.pump(0.05)             # a run's last Scales may follow the close's Ack
        link.on_scale = None
        return elapsed
    finally:
        run.close()


def cmd_scale_dump(link: Link, a) -> None:
    _begin(link)
    run = _ScaleRun(link, a.out)
    elapsed = _session_with_scales(link, run, lambda: _hold(link, a.seconds))
    n = run.check(elapsed)
    link.log(f"PASS scale-dump: {n} samples, index 0..{n - 1} with no gap")


COMMANDS = {
    "hello": cmd_hello, "open": cmd_open, "close": cmd_close, "code": cmd_code,
    "dose": cmd_dose, "series": cmd_series, "clear": cmd_clear, "heartbeat-off": cmd_heartbeat_off, "scale-dump": cmd_scale_dump,
}


# -- arguments ------------------------------------------------------------

def _word(text: str) -> int:
    try:
        value = int(text, 0)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an integer: {text!r}") from None
    if not 0 <= value <= 0xFFFF:
        raise argparse.ArgumentTypeError(f"{text} is outside 0x0000-0xFFFF")
    return value


def _k(text: str) -> int:
    value = _word(text)
    if not 1 <= value <= 255:
        raise argparse.ArgumentTypeError(f"k={text} is outside 1-255 (note §4)")
    return value


def _group(text: str) -> tuple[int, int]:
    k, x, times = text.partition("x")
    if not x:
        raise argparse.ArgumentTypeError(f"{text!r} is not DOSESxREWARDS, such as 15x20")
    return _k(k), _positive(times)


def _seconds(text: str) -> float:
    value = float(text)
    if not value >= 0:
        raise argparse.ArgumentTypeError(f"{text} is not a duration")
    return value


def _under_1_s(text: str) -> float:
    value = _seconds(text)
    if not value < HEARTBEAT_TIMEOUT_US / 1e6:
        raise argparse.ArgumentTypeError(f"{text} s is not before the 1 s heartbeat timeout")
    return value


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError(f"{text} is not at least 1")
    return value


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m wl_xarcade.bench",
        description="Bench client for the bridge MCU. Never while wl-xcon runs.")
    p.add_argument("--port", default=DEFAULT_PORT,
                   help=f"the bridge's tty (default {DEFAULT_PORT}, the udev rule's link)")
    p.add_argument("--answer-timeout-ms", type=float, default=DEFAULT_ANSWER_TIMEOUT_MS,
                   help="silence past this is a fault (default %(default)s; the bridge "
                        "guarantees 20 ms, and the host threshold is unmeasured)")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("hello", help="Hello, print HelloAck, then heartbeat for --hold s")
    s.add_argument("--hold", type=_seconds, default=0.0)
    s = sub.add_parser("open", help="open and arm, hold, then close")
    s.add_argument("--hold", type=_seconds, default=None,
                   help="seconds to hold (default: until Ctrl-C)")
    sub.add_parser("close", help="close the session")
    s = sub.add_parser("code", help="strobe code words")
    s.add_argument("words", type=_word, nargs="+", metavar="WORD")
    s.add_argument("--repeat", type=_positive, default=1, help="send the list this many times")
    s.add_argument("--window", type=_positive, default=1,
                   help="codes outstanding at once (default 1: each waits for its Ack)")
    s.add_argument("--session", action="store_true",
                   help="send them inside an open, armed session, and check its scale stream")
    s = sub.add_parser("dose", help="open, arm, one reward of K doses, wait for its result, close")
    s.add_argument("k", type=_k, metavar="K")
    s.add_argument("--hold", type=_seconds, default=0.0,
                   help="seconds to stay open after the result")
    s.add_argument("--stop-after", type=_seconds, default=None, metavar="S",
                   help="send Stop S seconds after the reward was accepted")
    s = sub.add_parser("series", help="many rewards inside the minute limit, for the check of the pump (bench-day 13a)")
    s.add_argument("plan", type=_group, nargs="+", metavar="KxN", help="N rewards of K doses")
    s.add_argument("--out", required=True, help="a new file for the results, one line of JSON each")
    s = sub.add_parser("clear", help="lift the refusal after an anomaly, once the pump's totals have been compared")
    s.add_argument("number", type=_positive, metavar="N", help="the reward's number")
    s = sub.add_parser("heartbeat-off", help="stop heartbeats and check the disarm")
    s.add_argument("--dose", type=_k, default=None, metavar="K",
                   help="ask for a reward of K doses --dose-after s into the silence, while still armed")
    s.add_argument("--dose-after", type=_under_1_s, default=0.5, metavar="S",
                   help="seconds after the last heartbeat (default %(default)s; under 1)")
    s = sub.add_parser("scale-dump", help="collect Scale frames and check the index run")
    s.add_argument("--seconds", type=_seconds, default=None,
                   help="how long (default: until Ctrl-C)")
    s.add_argument("--out", default=None, help="write the samples here as CSV")
    return p


def main(argv: list[str] | None = None) -> int:
    p = parser()
    args = p.parse_args(argv)
    out = sys.stdout
    previous = {}
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGINT, signal.SIGTERM):
            previous[sig] = signal.signal(sig, _on_signal)
    _interrupted.clear()
    try:
        try:
            link = Link.open(args.port, out, args.answer_timeout_ms / 1000)
        except Busy as e:
            print(f"REFUSED to start: {e}", file=out, flush=True)
            return EXIT_BUSY
        with link:
            rc = EXIT_OK
            try:
                COMMANDS[args.command](link, args)
            except Refused as e:
                link.log(f"REFUSED the device, and sent nothing more: {e}")
                rc = EXIT_REFUSED
            except (Fault, Interrupted) as e:
                link.cleaning = True        # from here no log can stop the close
                if isinstance(e, Interrupted):
                    link.log("interrupted")
                    rc = EXIT_INTERRUPTED
                else:
                    link.log(f"FAULT {e}")
                    rc = EXIT_FAULT
                _clean_up(link)
            except BaseException as e:
                # Anything else (a bug, a full disk under --out, KeyboardInterrupt
                # off the main thread): close the session, then re-raise. bench
                # never leaves a session armed on exit. Logs cannot stop the
                # close from here on, and a failing one does not replace `e`.
                link.cleaning = True
                link.log(f"CRASH {type(e).__name__}: {e}")
                _clean_up(link)
                link.report()
                raise
            link.report()
            return rc
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
        _interrupted.clear()


def _clean_up(link: Link) -> None:
    """After a fault, an interrupt or a crash: close the session if this run
    may have opened one. A close is never Nacked, and it disarms (note §3).
    Not after a refusal: a refused device is sent nothing more (note §1)."""
    link.cleaning = True
    link.abandon_outstanding()
    link.on_scale = None            # it may be what raised
    _interrupted.clear()
    if not link.session_open:
        return
    try:
        _close_session(link)
        link.log("session closed after the fault")
    except Exception as e:
        link.log(f"the close after the fault failed too: {type(e).__name__}: {e}")


if __name__ == "__main__":
    sys.exit(main())
