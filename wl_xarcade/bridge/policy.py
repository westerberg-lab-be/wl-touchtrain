"""The bridge MCU's whole decision logic, as one pure function.

    tick(state, inputs) -> (state, outputs)

is called every TICK_US (100 µs). It reads no clock and does no I/O: all
time is `Inputs.now_us`, the MCU's microsecond counter since its last reset.
This is the reference oracle. The C core (bridge_core.c) is held to it by
docs/bridge-vectors/policy-v3.json, and the behaviour is the interface
note's (docs/wl-xcon-interface-note.md §3-§5, §7) with protocol 2's witness
pacing (docs/superpowers/specs/2026-12-16-protocol-2-witness-pacing-design.md
§4.1-§4.6; wl-juicer's fibre draft §9 rules 1-4) and protocol 3's three
changes (docs/superpowers/specs/2026-12-24-protocol-3-link-gaps-design.md).

Within one tick, in this order:

1. the barcode input is recorded. The witness decoder steps (witness.py);
   its event, if any, is counted:
   - `dose` with something of ours owed: owed falls by 1, witnessed rises, last_witness_us
     is the dose's lit edge, and owed_floor follows owed down;
   - `dose` with nothing of ours owed, or `dark_explains`: owed_floor =
     what was owed when the dark ended;
   - in each, a pulse that rose at or after the event's end (inside the
     35.1 ms proof window) is not counted as owed when the dark ended;
   - `dark_other`: nothing.
   Then rule 4's resync, once each time its condition becomes true: lit for
   more than RESYNC_LIT_US since the later of the last dark's end and the
   last pulse's leading edge. It zeroes an unknown count; leaves 0 alone;
   moves an explained count to unwitnessed; otherwise latches the anomaly.
   owed_floor is then None;
2. an ADC_DRDY edge is counted, if the ADC was running before this tick;
3. if the host's port closed since the last tick, the session is closed as
   by a Session(open=False), with no Ack, and a Code's answer still due is
   forgotten (ruling R112). It comes before the tick's frame, which is of the
   port's next opening: the platform hands over none from before.
   Then the heartbeat deadline is checked, from the last heartbeat (or from the
   open, if no heartbeat has arrived since reset). It is checked before the
   tick's frame, so a Heartbeat exactly 1 s after the last one is late.
   Then rule 3 (ruling K): while the witness is in fault, the pulses not
   started are discarded (a HIGH pulse completes), so none starts. The fault
   is computed with the revs before this tick's frame, so an open's own tick
   reports the previous revs' T_fault (or 1.45 s if there is none);
4. the Ack for a Code handed on the previous tick goes out (its strobe has
   fallen by now), or Nack(CODE_REFUSED) if the output stage refused the
   word (ruling R113);
5. the tick's host frame, if any, is answered. A Dose is accepted only if
   juicer_ready, which since R106 includes owed == 0 and queued == 0 (one
   reward at a time), and only if queued + owed + k <= DOSE_QUEUE, where
   queued is the pulses not yet started: a HIGH pulse is counted once, in
   owed (ruling I). With the gate as it is, the cap cannot fire (see
   _answer). An answer that resets the session's counters (a valid open:
   witnessed, unwitnessed, last_witness_us, the anomaly) first sends the
   State as it stands, if those four differ from the last State sent
   (ruling N), so the closing session's last counts, which step 1 may have
   changed on this very tick, always reach the host. The tick's tx is then:
   the Code Ack (step 4), that State, the frame's answer, and step 7's
   State;
6. the dose pulse generator steps. A rising edge adds 1 to owed and is
   the resync timer's last send (last_send_us);
7. State goes out if it changed, or 1 s has passed since the last one, or
   this tick's frame was a Hello (ruling R112): the host that opens the port
   reads what the last one left.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

from .light import light_for
from .witness import (
    READY_LIT_US, RESYNC_LIT_US, WitnessState, fault, lit_for, step,
)
from .witness import WITNESS_FAULT_US  # noqa: F401  (re-exported: tests import it here)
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
STATE_PERIOD_US = 1_000_000
REVS_MIN, REVS_MAX = 1, 4           # Session(open=True).revs, revolutions per dose
UNWITNESSED_MAX = 0xFFFF            # State.unwitnessed is u16: it saturates
WITNESSED_MAX = 0xFFFF_FFFF         # State.witnessed is u32: it saturates too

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
    wit: WitnessState               # the witness decoder (witness.py)
    revs: int | None                # the open's revs; kept after a close,
                                    # None from reset until the first open
    owed: int                       # pulses sent (leading edge) less doses
                                    # witnessed; 0..DOSE_QUEUE
    owed_unknown: bool              # owed is not known: from reset to a resync
    owed_floor: int | None          # lowest owed since the last explaining
                                    # dark; None if none since the last resync
    last_send_us: int | None        # leading edge of the last pulse, or None
                                    # if none since reset
    resync_done: bool               # rule 4 has run since its condition last
                                    # became true (cleared while it is false)
    witnessed: int                  # doses witnessed (owed > 0) since the open
    unwitnessed: int                # owed written off by resyncs since the open
    last_witness_us: int            # lit edge of the last dose witnessed, or 0
    anomaly: bool                   # witness_anomaly: latched until a new open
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
        pulse after it still waits DOSE_LOW_MIN_US. The count is unknown
        (design §4.5): requests a previous run left in wl-juicer may still be
        there, so Dose is refused until a resync. The decoder starts dark at
        the reset (witness.py)."""
        return cls(fw=fw, board_rev=board_rev, session=False, armed=False,
                   hb_lost=False, opened_us=0, last_hb_us=None, last_barcode_us=None,
                   wit=WitnessState.reset(0), revs=None, owed=0, owed_unknown=True,
                   owed_floor=None, last_send_us=None, resync_done=False, witnessed=0,
                   unwitnessed=0, last_witness_us=0, anomaly=False,
                   queued=0, pulse_high=False, rise_us=0,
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
    port_closed: bool = False       # the host's port closed since the last tick
    code_refused: bool = False      # the output stage refused the last tick's word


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


def juicer_ready(s: BridgeState | SimpleNamespace, now: int) -> bool:
    """Strict acceptance (rulings R78, R106): armed and idle, with nothing of
    ours owed or queued. Lit for more than READY_LIT_US, the count known and
    0, no pulse queued, and no anomaly. State.juicer_ready, and the gate on
    Dose. "Lit for 60 ms" alone also reads ready during a stalled start and
    in the configuration frame's lit terminator, with doses still owed
    (fibre draft §9 rule 2); owed == 0 and queued == 0 make one reward at a
    time true, so a fault can leave at most the last reward's k in the box."""
    return (lit_for(s.wit, now) > READY_LIT_US and not s.owed_unknown
            and s.owed == 0 and s.queued == 0 and not s.anomaly)


def _witness(w: SimpleNamespace, now: int, line_dark: bool) -> None:
    """Tick step 1's witness half: decode, count (fibre draft §9 rule 1), and
    resync (rule 4; design §4.3)."""
    w.wit, ev = step(w.wit, now, line_dark, w.revs)
    if ev is not None:
        # The decoder proves a lit edge 35.1 ms after it (ev.end_us), so a pulse
        # can rise in between: sent after the dark ended, it is already in owed
        # but neither that dark nor that dose can involve it (fibre draft §9
        # rule 4: only requests sent before the dark ended are explained).
        # Pulses are >= 60 ms apart, so at most one is late.
        late = 1 if w.last_send_us is not None and w.last_send_us >= ev.end_us else 0
        ours = w.owed - late                # owed when the dark ended
        if ev.kind == "dose" and ours > 0:
            w.owed -= 1
            w.witnessed = min(WITNESSED_MAX, w.witnessed + 1)
            w.last_witness_us = ev.end_us
            if w.owed_floor is not None:
                w.owed_floor = min(w.owed_floor, ours - 1)
        elif ev.kind != "dark_other":
            # dark_explains, or a dose-shaped dark with nothing of ours owed:
            # a disarm, a fault or a power-up, and it explains what was owed.
            w.owed_floor = ours

    # "Lit for more than 350 ms since the later of the end of the last dark
    # and the last pulse's leading edge." The end of the last dark is the
    # current lit run's start: the decoder ends a dark interval at the lit
    # edge of the run that outlasts GLITCH_LIT_MAX_US, and a lit run that
    # long always follows its event. So it is the lit run, and the time
    # since the last send.
    due = (lit_for(w.wit, now) > RESYNC_LIT_US
           and (w.last_send_us is None or now - w.last_send_us > RESYNC_LIT_US))
    if not due:
        w.resync_done = False
        return
    if w.resync_done:
        return
    w.resync_done = True
    if w.owed_unknown:                      # after a reset (design §4.5)
        w.owed, w.owed_unknown = 0, False
    elif w.owed == 0:
        pass
    elif w.owed_floor is not None and w.owed <= w.owed_floor:
        w.unwitnessed = min(UNWITNESSED_MAX, w.unwitnessed + w.owed)
        w.owed = 0
    else:                                   # lost silently: stop until a new open
        w.anomaly = True
    w.owed_floor = None


def _disarm(w: SimpleNamespace) -> None:
    """Disarm: discard pulses not started. A pulse already HIGH is never cut
    (ruling R24): it runs its full DOSE_HIGH_US, and DOSE_OE stays up until
    it falls. Only an MCU reset cuts it, through the hardware pull-down."""
    w.armed = False
    w.queued = 0


def _close(w: SimpleNamespace) -> None:
    """End the session, by the host's close or its port's. The counts stay."""
    if w.session:
        w.session, w.hb_lost = False, False
        _disarm(w)


def _nack_for(err: DecodeError) -> NackReason | None:
    """Note §3: errors before the CRC passed get no answer."""
    if err.seq is None:
        return None
    if err.kind == "bad_version":
        return NackReason.BAD_VERSION
    if err.kind == "bad_arg" and err.type == T_DOSE:
        return NackReason.K_RANGE
    return NackReason.BAD_ARG


def _status(w: SimpleNamespace, now: int, witness_fault: bool) -> State:
    """The State as it stands: step 7's, and ruling N's before a reset.
    `witness_fault` is step 3's."""
    hb_ok = w.last_hb_us is not None and now - w.last_hb_us < HEARTBEAT_TIMEOUT_US
    recorder_ok = (w.last_barcode_us is not None
                   and now - w.last_barcode_us < RECORDER_TIMEOUT_US)
    light = light_for(w.session, hb_ok, recorder_ok, witness_fault,
                      armed=w.armed, hb_lost=w.hb_lost, witness_anomaly=w.anomaly)
    return State(w.armed, w.session, hb_ok, recorder_ok, witness_fault,
                 juicer_ready(w, now), w.anomaly, light, w.owed, w.witnessed,
                 w.unwitnessed, w.last_witness_us)


def _send_state(w: SimpleNamespace, status: State, now: int, tx: list[Msg]) -> None:
    tx.append(status)
    w.last_state, w.last_state_us = status, now


# What an open resets, as State shows it (ruling E). The rest of State
# survives the open and goes out in step 7's State.
_RESET_AT_OPEN = ("witnessed", "unwitnessed", "last_witness_us", "witness_anomaly")


def _report_before_reset(w: SimpleNamespace, now: int, witness_fault: bool,
                         tx: list[Msg]) -> None:
    """Ruling N: before an answer resets the session's counters, the State
    as it stands goes out if any field the reset destroys differs from the
    last State sent (before any, from its reset value: 0, or no anomaly).
    Without it, a dose witnessed, a write-off or an anomaly latched by step
    1 on the open's own tick would be zeroed unseen. A flag that changed on
    this tick (juicer_ready at a resync, say) survives the open and is in
    step 7's State, so it alone sends nothing extra."""
    status = _status(w, now, witness_fault)
    shown = ((0, 0, 0, False) if w.last_state is None
             else tuple(getattr(w.last_state, f) for f in _RESET_AT_OPEN))
    if tuple(getattr(status, f) for f in _RESET_AT_OPEN) != shown:
        _send_state(w, status, now, tx)


def _answer(w: SimpleNamespace, rx, now: int, tx: list[Msg],
            witness_fault: bool) -> int | None:
    """Answer one host frame. Returns a code word to hand to the PIO, or None.
    `witness_fault` is step 3's, for ruling N's State."""
    if isinstance(rx, DecodeError):
        reason = _nack_for(rx)
        if reason is not None:
            tx.append(Nack(rx.seq, reason))
        return None
    seq, msg = rx
    if isinstance(msg, Hello):
        tx.append(HelloAck(PROTOCOL_VERSION, w.fw, w.board_rev))
    elif isinstance(msg, Session) and msg.open:
        if not REVS_MIN <= msg.revs <= REVS_MAX:
            # An argument check, so it comes first, as K_RANGE does for Dose.
            tx.append(Nack(seq, NackReason.REVS_UNKNOWN))
        elif w.session:                     # never restart the ADC silently
            tx.append(Nack(seq, NackReason.BAD_ARG))
        else:
            # Ruling N: the closing session's counts as they stand go out
            # before the reset below. The open itself changes nothing yet.
            _report_before_reset(w, now, witness_fault, tx)
            w.session, w.armed, w.hb_lost = True, False, False
            w.opened_us = now
            w.sample_index = 0
            w.revs = msg.revs               # the decoder's windows from the next tick
            # Ruling E: this session's counters start over. owed, its floor and
            # whether it is known persist: those requests are in wl-juicer.
            w.witnessed, w.unwitnessed, w.last_witness_us = 0, 0, 0
            w.anomaly = False
            tx.append(Ack(seq, now))
    elif isinstance(msg, Session):          # a close; its revs is ignored
        _close(w)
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
        if not 1 <= msg.k <= DOSE_QUEUE:
            tx.append(Nack(seq, NackReason.K_RANGE))
        elif not w.session:
            tx.append(Nack(seq, NackReason.NOT_OPEN))
        elif not w.armed:
            tx.append(Nack(seq, NackReason.NOT_ARMED))
        elif not juicer_ready(w, now):
            tx.append(Nack(seq, NackReason.JUICER_NOT_READY))
        elif w.queued + w.owed + msg.k > DOSE_QUEUE:
            # Ruling I (design §4.1): queued is the pulses not yet started; a
            # HIGH pulse is already in owed, from its leading edge. Since R106
            # juicer_ready needs queued == owed == 0, and K_RANGE caps k at 15,
            # so this cannot fire. It stays: it is the cap against wl-juicer's
            # depth of 15 in its own terms, it keeps QUEUE_FULL's place in the
            # precedence the note and the C core state, and it holds the cap
            # by itself should the readiness gate ever be loosened again.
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
    _witness(w, now, inp.witness_high)

    scale_index = None
    if w.session and inp.adc_drdy:          # the ADC ran before this tick
        scale_index = w.sample_index
        w.sample_index += 1

    if inp.port_closed:
        _close(w)
        w.code_ack_seq = None               # nobody is left to be told

    if w.session and not w.hb_lost:
        # Runs from the last heartbeat, so the loss latches exactly when
        # hb_ok goes false. Only before any heartbeat since reset does an
        # open get 1 s from itself for the first one (review fix A).
        since = w.opened_us if w.last_hb_us is None else w.last_hb_us
        if now - since >= HEARTBEAT_TIMEOUT_US:
            w.hb_lost = True
            _disarm(w)

    # Ruling K (fibre draft §9 rule 3 binds the sender): while the witness is
    # in fault, send nothing more. The pulses not started are discarded, as a
    # close or a heartbeat loss discards them; a HIGH pulse completes (R24).
    # Not a disarm: the session stays armed, and Dose is refused meanwhile
    # because the line is dark (juicer_ready). The session's T_fault, or
    # WITNESS_FAULT_US before any revs is known.
    witness_fault = fault(w.wit, now, w.revs)
    if witness_fault:
        w.queued = 0

    if w.code_ack_seq is not None:
        tx.append(Nack(w.code_ack_seq, NackReason.CODE_REFUSED) if inp.code_refused
                  else Ack(w.code_ack_seq, now))
        w.code_ack_seq = None

    code_word = (_answer(w, inp.rx, now, tx, witness_fault)
                 if inp.rx is not None else None)

    if w.pulse_high and now - w.rise_us >= DOSE_HIGH_US:
        w.pulse_high = False
        w.fall_us = now
    if (not w.pulse_high and w.armed and w.queued > 0
            and now - w.fall_us >= DOSE_LOW_MIN_US):
        w.pulse_high = True
        w.rise_us = now
        w.queued -= 1
        w.owed += 1                         # sent: wl-juicer times from this edge
        w.last_send_us = now

    status = _status(w, now, witness_fault)
    if (w.last_state is None or status != w.last_state
            or now - w.last_state_us >= STATE_PERIOD_US
            or any(isinstance(m, HelloAck) for m in tx)):
        _send_state(w, status, now, tx)

    out = Outputs(tx=tx, code_word=code_word, strobe=code_word is not None,
                  dose_mcu=w.pulse_high, dose_oe=w.armed or w.pulse_high,
                  adc_run=w.session,
                  light=status.light, scale_index=scale_index)
    return BridgeState(**vars(w)), out
