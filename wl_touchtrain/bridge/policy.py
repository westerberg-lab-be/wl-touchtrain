"""The bridge MCU's whole decision logic, as one pure function.

    tick(state, inputs) -> (state, outputs)

is called every TICK_US (100 µs). It reads no clock and does no I/O: all
time is `Inputs.now_us`, the MCU's microsecond counter since its last reset.
This is the reference oracle. The C core (bridge_core.c) is held to it by
docs/bridge-vectors/policy-v1.json, and the behaviour is the interface
note's (docs/wl-xcon-interface-note.md §3-§5, §7).

Within one tick, in this order:

1. the barcode and witness inputs are recorded;
2. an ADC_DRDY edge is counted, if the ADC was running before this tick;
3. the heartbeat deadline is checked, from the last heartbeat (or from the
   open, if no heartbeat has arrived since reset). It is checked before the
   tick's frame, so a Heartbeat exactly 1 s after the last one is late;
4. the Ack for a Code handed on the previous tick goes out (its strobe has
   fallen by now);
5. the tick's host frame, if any, is answered;
6. the dose pulse generator steps;
7. State goes out if it changed or 1 s has passed since the last one.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

from .light import light_for
from .protocol import (
    PROTOCOL_VERSION, T_DOSE, Ack, Code, DecodeError, Dose, Heartbeat, Hello,
    HelloAck, LightPattern, Msg, Nack, NackReason, Session, State,
)

TICK_US = 100
HEARTBEAT_TIMEOUT_US = 1_000_000
DOSE_HIGH_US = 10_000
DOSE_LOW_MIN_US = 50_000
DOSE_QUEUE = 15
RECORDER_TIMEOUT_US = 2_500_000
# wl-juicer's own bound on its largest legal T_fault plus 50 ms (wl-juicer
# spec §2.2.1): 4 revolutions at its 300 ms fallback (ruling R13).
WITNESS_FAULT_US = 1_450_000
STATE_PERIOD_US = 1_000_000

FW_VERSION = 0
BOARD_REV = 1


@dataclass(frozen=True)
class BridgeState:
    fw: int                         # HelloAck.fw
    board_rev: int                  # HelloAck.board_rev
    session: bool                   # a session is open
    armed: bool                     # accepting Doses (ruling R27); not DOSE_OE,
                                    # which stays up to finish a started pulse
    hb_lost: bool                   # this session's heartbeat deadline passed
    opened_us: int                  # when the open session was opened
    last_hb_us: int | None          # last Heartbeat received
    last_barcode_us: int | None     # last barcode_out edge
    witness_since_us: int | None    # witness HIGH since, or None while LOW
    queued: int                     # pulses queued, not yet started
    pulse_high: bool                # the dose line is HIGH
    rise_us: int                    # when the HIGH pulse rose
    fall_us: int                    # when the line last fell (reset counts)
    sample_index: int               # the next ADC_DRDY edge's index
    code_ack_seq: int | None        # seq of the Code handed last tick
    last_state: State | None        # the State last sent
    last_state_us: int              # when it was sent

    @classmethod
    def reset(cls, fw: int = FW_VERSION, board_rev: int = BOARD_REV) -> BridgeState:
        """Power-up and MCU reset: closed, disarmed, queue empty, ADC stopped,
        dose line LOW. The reset counts as the line's last fall, so the first
        pulse after it still waits DOSE_LOW_MIN_US."""
        return cls(fw=fw, board_rev=board_rev, session=False, armed=False,
                   hb_lost=False, opened_us=0, last_hb_us=None, last_barcode_us=None,
                   witness_since_us=None, queued=0, pulse_high=False, rise_us=0,
                   fall_us=0, sample_index=0, code_ack_seq=None, last_state=None,
                   last_state_us=0)


@dataclass(frozen=True)
class Inputs:
    now_us: int
    # The host frame decoded this tick, with its header seq; a DecodeError;
    # or nothing. At most one frame per tick.
    rx: tuple[int, Msg] | DecodeError | None = None
    witness_high: bool = False      # wl-juicer's witness line, level
    barcode_edge: bool = False      # a barcode_out edge since the last tick
    adc_drdy: bool = False          # an ADC_DRDY edge since the last tick


@dataclass(frozen=True)
class Outputs:
    tx: list[Msg]                   # frames to the host, in order
    code_word: int | None           # a word to hand to the code PIO
    strobe: bool                    # True exactly when code_word is not None
    dose_mcu: bool                  # the dose line, before the buffer
    dose_oe: bool                   # the dose buffer's enable: armed, or a
                                    # started pulse still finishing (R24)
    adc_run: bool                   # the scale ADC runs
    light: LightPattern
    # The index of the sample whose ADC_DRDY edge this tick counted. The
    # platform reads the conversion and sends Scale(scale_index, ...).
    scale_index: int | None = None


def _disarm(w: SimpleNamespace) -> None:
    """Disarm: discard pulses not started. A pulse already HIGH is never cut
    (ruling R24): it runs its full DOSE_HIGH_US, and DOSE_OE stays up until
    it falls. Only an MCU reset cuts it, through the hardware pull-down."""
    w.armed = False
    w.queued = 0


def _nack_for(err: DecodeError) -> NackReason | None:
    """Note §3: errors before the CRC passed get no answer."""
    if err.seq is None:
        return None
    if err.kind == "bad_version":
        return NackReason.BAD_VERSION
    if err.kind == "bad_arg" and err.type == T_DOSE:
        return NackReason.K_RANGE
    return NackReason.BAD_ARG


def _answer(w: SimpleNamespace, rx, now: int, tx: list[Msg]) -> int | None:
    """Answer one host frame. Returns a code word to hand to the PIO, or None."""
    if isinstance(rx, DecodeError):
        reason = _nack_for(rx)
        if reason is not None:
            tx.append(Nack(rx.seq, reason))
        return None
    seq, msg = rx
    if isinstance(msg, Hello):
        tx.append(HelloAck(PROTOCOL_VERSION, w.fw, w.board_rev))
    elif isinstance(msg, Session) and msg.open:
        if w.session:                       # never restart the ADC silently
            tx.append(Nack(seq, NackReason.BAD_ARG))
        else:
            w.session, w.armed, w.hb_lost = True, False, False
            w.opened_us = now
            w.sample_index = 0
            tx.append(Ack(seq, now))
    elif isinstance(msg, Session):
        if w.session:
            w.session, w.hb_lost = False, False
            _disarm(w)
        tx.append(Ack(seq, now))
    elif isinstance(msg, Heartbeat):
        w.last_hb_us = now
        if w.session and not w.hb_lost:
            w.armed = True
        tx.append(Ack(seq, now))
    elif isinstance(msg, Code):
        w.code_ack_seq = seq                # Acked next tick, after the strobe
        return msg.word
    elif isinstance(msg, Dose):
        in_queue = w.queued + (1 if w.pulse_high else 0)
        if not 1 <= msg.k <= DOSE_QUEUE:
            tx.append(Nack(seq, NackReason.K_RANGE))
        elif not w.session:
            tx.append(Nack(seq, NackReason.NOT_OPEN))
        elif not w.armed:
            tx.append(Nack(seq, NackReason.NOT_ARMED))
        elif in_queue + msg.k > DOSE_QUEUE:
            tx.append(Nack(seq, NackReason.QUEUE_FULL))
        else:
            w.queued += msg.k
            tx.append(Ack(seq, now))
    else:                                   # an MCU -> host type
        tx.append(Nack(seq, NackReason.BAD_ARG))
    return None


def tick(state: BridgeState, inp: Inputs) -> tuple[BridgeState, Outputs]:
    now = inp.now_us
    w = SimpleNamespace(**vars(state))
    tx: list[Msg] = []

    if inp.barcode_edge:
        w.last_barcode_us = now
    if not inp.witness_high:
        w.witness_since_us = None
    elif w.witness_since_us is None:
        w.witness_since_us = now

    scale_index = None
    if w.session and inp.adc_drdy:          # the ADC ran before this tick
        scale_index = w.sample_index
        w.sample_index += 1

    if w.session and not w.hb_lost:
        # Runs from the last heartbeat, so the loss latches exactly when
        # hb_ok goes false. Only before any heartbeat since reset does an
        # open get 1 s from itself for the first one (review fix A).
        since = w.opened_us if w.last_hb_us is None else w.last_hb_us
        if now - since >= HEARTBEAT_TIMEOUT_US:
            w.hb_lost = True
            _disarm(w)

    if w.code_ack_seq is not None:
        tx.append(Ack(w.code_ack_seq, now))
        w.code_ack_seq = None

    code_word = _answer(w, inp.rx, now, tx) if inp.rx is not None else None

    if w.pulse_high and now - w.rise_us >= DOSE_HIGH_US:
        w.pulse_high = False
        w.fall_us = now
    if (not w.pulse_high and w.armed and w.queued > 0
            and now - w.fall_us >= DOSE_LOW_MIN_US):
        w.pulse_high = True
        w.rise_us = now
        w.queued -= 1

    hb_ok = w.last_hb_us is not None and now - w.last_hb_us < HEARTBEAT_TIMEOUT_US
    recorder_ok = (w.last_barcode_us is not None
                   and now - w.last_barcode_us < RECORDER_TIMEOUT_US)
    witness_fault = (w.witness_since_us is not None
                     and now - w.witness_since_us >= WITNESS_FAULT_US)
    light = light_for(w.session, hb_ok, recorder_ok, witness_fault,
                      armed=w.armed, hb_lost=w.hb_lost)
    status = State(w.armed, w.session, hb_ok, recorder_ok, witness_fault,
                   False,  # juicer_ready  # Task 3
                   False,  # witness_anomaly  # Task 3
                   light,
                   0,  # owed  # Task 3
                   0,  # witnessed  # Task 3
                   0,  # unwitnessed  # Task 3
                   0)  # last_witness_us  # Task 3
    if (w.last_state is None or status != w.last_state
            or now - w.last_state_us >= STATE_PERIOD_US):
        tx.append(status)
        w.last_state, w.last_state_us = status, now

    out = Outputs(tx=tx, code_word=code_word, strobe=code_word is not None,
                  dose_mcu=w.pulse_high, dose_oe=w.armed or w.pulse_high,
                  adc_run=w.session,
                  light=light, scale_index=scale_index)
    return BridgeState(**vars(w)), out
