"""A fake bridge MCU on a pty, for testing wl_xarcade.bench without a board.

The behaviour is the policy oracle's (wl_xarcade/bridge/policy.py) and the
bytes are the codec's (protocol.py): the fake splits the host's byte stream on
0x00, decodes each frame with decode_frame, and hands it to policy.tick, one
frame per tick, as the firmware's platform layer does (firmware/README.md,
"Host frames"). It calls tick every couple of milliseconds rather than every
100 µs, so pulse widths are coarse; the counts and the answers are exact.

Test hooks, each off by default, that bend the oracle where a test needs it:
  delay_code_ack_s   hold every Code's Ack this long, so a later Heartbeat's
                     Ack overtakes it (note §3: answers may arrive out of order)
  force_nack         {frame type: NackReason}: answer that type with a Nack
  drop_types         frame types swallowed with no answer
  hello_proto        the proto HelloAck reports
  spurious_ack_seq   one extra Ack, for a seq the host never sent, after Hello
  scale_hz           ADC_DRDY edges per second while a session is open
  skip_scale_index   a Scale index that is never sent (a lost sample)
  mute_open_ack      act on Session(open=True) but never send its Ack, as if
                     the answer were lost on the way back
  witness            wl-juicer's witness line as a script: a function of the
                     seconds since the fake started, True while the line is
                     dark (Inputs.witness_high). Lit by default.
  witness_follows_dose  each rise of the dose line queues a request in vectors.py's
                     Juicer, which darkens the line for a dose at the session's revs
                     (midway between MIN_DOSE_US and T_FAULT_US), then lights it
  preroll_s          how long the fake was already up, lit, when it starts

Protocol 2 refuses a Dose until the witness line has been lit for more than
60 ms and the count is known, which after a reset takes more than 350 ms lit
(policy.py, rule 4). So by default the fake starts as a bridge that was reset
0.5 s ago with the line lit: __init__ runs the oracle through that 0.5 s on a
virtual clock and starts the fake's own clock at 0.5 s, so a Dose is accepted
as soon as a session is open and armed, however loaded the machine is. The
witness script's time starts at 0 when the fake does, after the preroll.
preroll_s=0 is a bridge that has just reset: the count is unknown.
"""

from __future__ import annotations

import os
import pty
import select
import threading
import time
import tty
from typing import Callable

from wl_xarcade.bridge.policy import BridgeState, Inputs, tick
from wl_xarcade.bridge.vectors import Juicer
from wl_xarcade.bridge.witness import MIN_DOSE_US, T_FAULT_US
from wl_xarcade.bridge.protocol import (
    T_CODE, T_DOSE, T_HEARTBEAT, T_HELLO, T_SESSION, Ack, Code, HelloAck, Nack,
    Scale, Session, decode_frame, encode,
)

_TYPE_OF = {"Hello": T_HELLO, "Session": T_SESSION, "Heartbeat": T_HEARTBEAT,
            "Code": T_CODE, "Dose": T_DOSE}


# 350 ms of lit line resyncs the count after a reset (RESYNC_LIT_US); the rest is margin.
PREROLL_S = 0.5
_PREROLL_STEP_US = 2_000


class FakeBridge:
    def __init__(self, *, delay_code_ack_s: float = 0.0, force_nack=None,
                 drop_types=(), hello_proto: int | None = None,
                 spurious_ack_seq: int | None = None, scale_hz: float = 0.0,
                 skip_scale_index: int | None = None, mute_open_ack: bool = False,
                 witness: Callable[[float], bool] | None = None,
                 preroll_s: float = PREROLL_S, witness_follows_dose: bool = False):
        self.master, self._slave = pty.openpty()
        tty.setraw(self._slave)
        self.path = os.ttyname(self._slave)
        self.delay_code_ack_s = delay_code_ack_s
        self.force_nack = dict(force_nack or {})
        self.drop_types = set(drop_types)
        self.hello_proto = hello_proto
        self.lose = 0
        self.spurious_ack_seq = spurious_ack_seq
        self.scale_hz = scale_hz
        self.skip_scale_index = skip_scale_index
        self.mute_open_ack = mute_open_ack

        self.received: list[tuple[float, int, object]] = []   # (t, seq, msg)
        self.answers: list[object] = []                      # every frame sent, in order
        self.strobed: list[int] = []                         # code words handed to the PIO
        self.dose_rises = 0
        self.dose_rise_times: list[float] = []               # monotonic, per rise
        self.witness = witness
        self.juicer = Juicer() if witness_follows_dose else None
        self.state = BridgeState.reset()
        # The oracle's clock reads preroll_s at the fake's start (see the module
        # docstring). The line is lit throughout the preroll, whatever the script.
        for now_us in range(_PREROLL_STEP_US, round(preroll_s * 1e6) + 1, _PREROLL_STEP_US):
            self.state, _ = tick(self.state, Inputs(now_us=now_us))
        self._preroll_us = round(preroll_s * 1e6)
        self._t0 = time.monotonic()
        self._buf = bytearray()
        self._out_seq = 0
        self._held: list[tuple[float, object]] = []          # (release time, msg)
        self._dose_high = False
        self._next_drdy = 0.0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    # -- lifecycle --------------------------------------------------------
    def __enter__(self) -> FakeBridge:
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        self._thread.join(2)
        os.close(self.master)
        os.close(self._slave)

    def received_names(self) -> list[str]:
        return [type(m).__name__ for _, _, m in self.received]

    # -- the loop ---------------------------------------------------------
    def _now_us(self) -> int:
        return self._preroll_us + int((time.monotonic() - self._t0) * 1e6)

    def _witness_dark(self) -> bool:
        dark = bool(self.witness and self.witness(time.monotonic() - self._t0))
        if self.juicer is not None:
            revs = self.state.revs or 1
            self.juicer.dose_us = (MIN_DOSE_US[revs] + T_FAULT_US[revs]) // 2
            dark = self.juicer.dark(self._now_us()) or dark
        return dark

    def _send(self, msg) -> None:
        self.answers.append(msg)
        self._out_seq = (self._out_seq + self.lose) & 0xFFFF        # as if that many had been made and lost
        self.lose = 0
        os.write(self.master, encode(msg, self._out_seq))
        self._out_seq = (self._out_seq + 1) & 0xFFFF

    def _run(self) -> None:
        frames: list[bytes] = []
        while not self._stop.is_set():
            ready, _, _ = select.select([self.master], [], [], 0.002)
            if ready:
                try:
                    data = os.read(self.master, 4096)
                except OSError:
                    data = b""
                for b in data:
                    self._buf.append(b)
                    if b == 0:
                        frames.append(bytes(self._buf))
                        self._buf.clear()
            # One frame per tick, as the platform layer hands them.
            if frames:
                self._tick(frames.pop(0))
            else:
                self._tick(None)
            now = time.monotonic()
            for item in [h for h in self._held if h[0] <= now]:
                self._held.remove(item)
                self._send(item[1])

    def _tick(self, frame: bytes | None) -> None:
        rx = None
        if frame is not None:
            rx = decode_frame(frame)
            if not hasattr(rx, "kind"):
                seq, msg = rx
                self.received.append((time.monotonic(), seq, msg))
                typ = _TYPE_OF.get(type(msg).__name__)
                if typ in self.drop_types:
                    return
                if typ in self.force_nack:
                    self._send(Nack(seq, self.force_nack[typ]))
                    return
        drdy = False
        if self.scale_hz and self.state.session:
            now = time.monotonic()
            if now >= self._next_drdy:
                drdy = True
                self._next_drdy = now + 1.0 / self.scale_hz
        self.state, out = tick(self.state, Inputs(now_us=self._now_us(), rx=rx,
                                                  barcode_edge=True, adc_drdy=drdy,
                                                  witness_high=self._witness_dark()))
        if out.code_word is not None:
            self.strobed.append(out.code_word)
        if out.dose_mcu and not self._dose_high:
            if self.juicer is not None:
                self.juicer.request()
            self.dose_rises += 1
            self.dose_rise_times.append(time.monotonic())
        self._dose_high = out.dose_mcu
        muted = None
        if (self.mute_open_ack and rx is not None and not hasattr(rx, "kind")
                and isinstance(rx[1], Session) and rx[1].open):
            muted = rx[0]
        for msg in out.tx:
            if isinstance(msg, Ack) and msg.seq == muted:
                continue
            if isinstance(msg, HelloAck) and self.hello_proto is not None:
                msg = HelloAck(self.hello_proto, msg.fw, msg.board_rev)
            if (isinstance(msg, Ack) and self.delay_code_ack_s
                    and self._is_code_seq(msg.seq)):
                self._held.append((time.monotonic() + self.delay_code_ack_s, msg))
                continue
            self._send(msg)
            if isinstance(msg, HelloAck) and self.spurious_ack_seq is not None:
                self._send(Ack(self.spurious_ack_seq, self._now_us()))
        if out.scale_index is not None and out.scale_index != self.skip_scale_index:
            self._send(Scale(out.scale_index, 1000 + out.scale_index, -out.scale_index, 0))

    def _is_code_seq(self, seq: int) -> bool:
        """Whether the latest frame received with this seq is a Code: after
        the host's seq wraps, an earlier frame may have had the same one."""
        for _, s, m in reversed(self.received):
            if s == seq:
                return isinstance(m, Code)
        return False
