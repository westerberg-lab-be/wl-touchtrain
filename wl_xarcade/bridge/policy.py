"""The bridge MCU's whole decision logic, as one pure function.

    tick(state, inputs) -> (state, outputs)

is called every TICK_US (100 µs). It reads no clock and does no I/O: all
time is `Inputs.now_us`, the MCU's microsecond counter since its last reset.
This is the reference oracle. The C core (bridge_core.c) is held to it by
docs/bridge-vectors/policy-v4.json, and the behaviour is the interface
note's (docs/wl-xcon-interface-note.md) with protocol 4's rewards
(docs/superpowers/specs/2026-12-24-protocol-4-fast-pump-design.md).

Within one tick, in this order:

1. the barcode input is recorded, and the light is read (witness.py). A
   rise that is certain counts as a dose if the dark before it fits and
   began after our oldest outstanding pulse;
2. an ADC_DRDY edge is counted, if the ADC was running before this tick;
3. if the host's port closed since the last tick, the session is closed as
   by a Session(open=False), with no Ack, and a Code's answer still due is
   forgotten (ruling R112). It comes before the tick's frame, which is of the
   port's next opening. Then the heartbeat deadline is checked, from the last
   heartbeat (or from the open, if none has arrived since reset), before the
   tick's frame: a Heartbeat exactly 1 s after the last one is late.
   Each of these stops a running reward: its unsent doses are dropped;
4. the Ack for a Code handed on the previous tick goes out (its strobe has
   fallen by now), or Nack(CODE_REFUSED) if the output stage refused the
   word (ruling R113);
5. the tick's host frame, if any, is answered. An open first sends the State
   as it stands, if a count that it resets has changed since the last one
   (ruling N);
6. a reward that is over ends, and its result goes out;
7. the dose pulse generator steps. A rising edge is an outstanding dose;
8. State goes out if it changed, or 1 s has passed since the last one, or
   this tick's frame was a Hello (ruling R112).
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

from .light import light_for
from .protocol import (
    PROTOCOL_VERSION, T_DOSE, Ack, ClearAnomaly, Code, DecodeError, Dose, Heartbeat,
    Hello, HelloAck, LightPattern, Msg, Nack, NackReason, Reward, RewardEnd, Session,
    State, Stop,
)
from .witness import (
    DARK_MAX_US, FAULT_DARK_US, REST_AFTER, STILL_MAYBE_US, STILL_SURE_US, Edge, Light,
    dark_for, lit_for, minimum_dark, step,
)

TICK_US = 100
HEARTBEAT_TIMEOUT_US = 1_000_000
DOSE_HIGH_US = 10_000
DOSE_LOW_MIN_US = 50_000
MOST_DOSES = 137                    # in one reward: under 10 mL at 0.0725 mL a dose
MOST_A_MINUTE = 275                 # pulses in any 60 s: under 20 mL
MINUTE_S = 60
OUTSTANDING_MAX = 2                 # sent and not confirmed: one runs, one waits
READY_LIT_US = 200_000              # light before a reward is accepted
AFTER_RESET_US = 600_000            # a former run's doses have come by then
STALL_US = 300_000                  # without a confirmation
WENT_DARK_US = 200_000              # dark for so long at a stall: the pump gave up
RECORDER_TIMEOUT_US = 2_500_000
STATE_PERIOD_US = 1_000_000
UNWITNESSED_MAX = 0xFFFF            # State.unwitnessed is u16: it saturates
WITNESSED_MAX = 0xFFFF_FFFF         # State.witnessed is u32: it saturates too
ODD_MAX = 0xFF

FW_VERSION = 0
BOARD_REV = 1


@dataclass(frozen=True)
class BridgeState:
    fw: int                         # HelloAck.fw
    board_rev: int                  # HelloAck.board_rev
    boot: int                       # drawn at random at each start
    session: bool                   # a session is open
    armed: bool                     # accepting Doses (ruling R27); not DOSE_OE,
                                    # which stays up to finish a started pulse
    hb_lost: bool                   # this session's heartbeat deadline passed
    opened_us: int                  # when the open session was opened
    last_hb_us: int | None          # last Heartbeat received
    last_barcode_us: int | None     # last barcode_out edge
    wit: Light                      # the light (witness.py)
    sends: tuple[int, ...]          # when the outstanding pulses were sent
    unsent: int                     # doses of the running reward not sent yet
    reward: int                     # the running reward's number, or 0
    asked: int
    sent: int
    confirmed: int
    odd_darks: int                  # during it, of a length that fits no dose
    odd_lights: int
    first_sent_us: int
    last_confirmed_us: int          # its last, or 0
    stop: RewardEnd                 # why it was stopped, or NONE
    last_number: int                # the highest number accepted since reset
    last_result: Reward
    anomaly_reward: int             # it stalled with the light on; 0: none did
    turned_us: int | None           # the last confirmed rise since reset: the
                                    # motor stands still from then, if nothing waits
    rest: int                       # bit n: n doses may have been given since
                                    # the motor last stood still for 45 ms
    minute: tuple[tuple[int, int], ...]     # (second, pulses sent in it)
    witnessed: int                  # doses confirmed since the open
    unwitnessed: int                # doses sent and never confirmed, since it
    last_witness_us: int            # the last confirmed rise since it, or 0
    pulse_high: bool                # the dose line is HIGH
    rise_us: int                    # when the HIGH pulse rose
    fall_us: int                    # when the line last fell (reset counts)
    sample_index: int               # the next ADC_DRDY edge's index
    code_ack_seq: int | None        # seq of the Code handed last tick
    last_state: State | None        # the State last sent
    last_state_us: int              # when it was sent

    @property
    def owed(self) -> int:
        return len(self.sends)

    @classmethod
    def reset(cls, fw: int = FW_VERSION, board_rev: int = BOARD_REV,
              boot: int = 0) -> BridgeState:
        """Power-up and MCU reset: closed, disarmed, nothing to send, ADC
        stopped, dose line LOW. The reset counts as the line's last fall. The
        light counts as dark until it is certain (witness.py)."""
        return cls(fw=fw, board_rev=board_rev, boot=boot, session=False, armed=False,
                   hb_lost=False, opened_us=0, last_hb_us=None, last_barcode_us=None,
                   wit=Light.reset(0), sends=(), unsent=0, reward=0, asked=0, sent=0,
                   confirmed=0, odd_darks=0, odd_lights=0, first_sent_us=0,
                   last_confirmed_us=0, stop=RewardEnd.NONE, last_number=0,
                   last_result=Reward(boot, 0, 0, 0, 0, RewardEnd.NONE, 0, 0, False, 0, 0),
                   anomaly_reward=0, turned_us=None, rest=1, minute=(), witnessed=0,
                   unwitnessed=0, last_witness_us=0, pulse_high=False, rise_us=0,
                   fall_us=0, sample_index=0, code_ack_seq=None, last_state=None,
                   last_state_us=0)


@dataclass(frozen=True)
class Inputs:
    now_us: int
    # The host frame decoded this tick, with its header seq; a DecodeError;
    # or nothing. At most one frame per tick.
    rx: tuple[int, Msg] | DecodeError | None = None
    witness_high: bool = False      # the pump's light: HIGH is dark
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
    """State.juicer_ready, and the gate on Dose after BUSY."""
    return (lit_for(s.wit, now) > READY_LIT_US and now >= AFTER_RESET_US
            and not s.reward and not s.anomaly_reward)


# The pump rests after 16 doses since its motor last stood still for 45 ms. How
# many it has given is a set of possible counts, as bits: a pulse that comes when
# the motor may or may not have stood still so long leaves more than one.

def rest_counts(rest: int, still_us: int) -> int:
    """The counts after a pulse that starts a motor which stood for still_us."""
    if still_us >= STILL_SURE_US:
        return 1
    return rest | 1 if still_us >= STILL_MAYBE_US else rest


def after_dose(rest: int) -> int:
    """One dose more. The one after the 16th follows the rest: the first again."""
    more = rest << 1
    return more & ((2 << REST_AFTER) - 1) | (more >> REST_AFTER + 1) << 1


def rest_due(rest: int) -> bool:
    """Whether the pump surely rests before its next dose."""
    return rest == 1 << REST_AFTER


def _is_dose(w: SimpleNamespace, ev: Edge) -> bool:
    if not w.sends or ev.dark_from_us < w.sends[0]:
        return False                        # not ours, or dark before our pulse
    last_rise = ev.dark_from_us - ev.lit_before_us
    least = minimum_dark(ev.lit_before_us, sent_after_rise=w.sends[0] > last_rise,
                         after_rest=rest_due(w.rest))
    return least <= ev.dark_us <= DARK_MAX_US


def _count(w: SimpleNamespace, now: int, dark: bool) -> None:
    """Step 1's light."""
    w.wit, ev = step(w.wit, now, dark)
    if ev is None:
        return
    if ev.kind == "rise" and _is_dose(w, ev):
        w.sends = w.sends[1:]
        w.rest = after_dose(w.rest)
        w.confirmed += 1
        w.witnessed = min(WITNESSED_MAX, w.witnessed + 1)
        w.turned_us = w.last_confirmed_us = w.last_witness_us = ev.rise_us
    elif w.reward and ev.kind == "rise":
        w.odd_darks = min(ODD_MAX, w.odd_darks + 1)
    elif w.reward:
        w.odd_lights = min(ODD_MAX, w.odd_lights + 1)


def _stop(w: SimpleNamespace, why: RewardEnd) -> None:
    """Drop what is not sent. A pulse already HIGH is never cut (ruling R24)."""
    if w.reward and w.stop == RewardEnd.NONE:
        w.unsent, w.stop = 0, why


def _close(w: SimpleNamespace, why: RewardEnd) -> None:
    """End the session, by the host's close or its port's. The counts stay."""
    if w.session:
        w.session, w.hb_lost, w.armed = False, False, False
        _stop(w, why)


def _finish(w: SimpleNamespace, now: int, tx: list[Msg]) -> None:
    """Step 6: the running reward's end, if this is it."""
    if not w.reward:
        return
    if w.confirmed == w.asked:
        end = RewardEnd.DONE
    elif not w.sends:
        if w.stop == RewardEnd.NONE:
            return
        end = w.stop
    else:
        since = w.sends[0] if w.turned_us is None else max(w.sends[0], w.turned_us)
        if now - since < STALL_US:
            return
        end = RewardEnd.WENT_DARK
        if dark_for(w.wit, now) < WENT_DARK_US:     # unexplained: no more until told
            end, w.anomaly_reward = RewardEnd.NOT_CONFIRMED, w.reward
        if w.stop != RewardEnd.NONE:
            end = w.stop
        w.unwitnessed = min(UNWITNESSED_MAX, w.unwitnessed + len(w.sends))
        w.sends, w.unsent = (), 0
    w.last_result = Reward(w.boot, w.reward, w.asked, w.sent, w.confirmed, end,
                           w.odd_darks, w.odd_lights,
                           not w.wit.dark and not w.anomaly_reward,
                           w.first_sent_us, w.last_confirmed_us)
    w.reward, w.stop = 0, RewardEnd.NONE
    tx.append(w.last_result)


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
                      armed=w.armed, hb_lost=w.hb_lost, witness_anomaly=bool(w.anomaly_reward))
    return State(w.armed, w.session, hb_ok, recorder_ok, witness_fault,
                 juicer_ready(w, now), bool(w.anomaly_reward), light, len(w.sends),
                 w.unsent, w.witnessed, w.unwitnessed, w.last_witness_us)


def _send_state(w: SimpleNamespace, status: State, now: int, tx: list[Msg]) -> None:
    tx.append(status)
    w.last_state, w.last_state_us = status, now


# What an open resets, as State shows it (ruling E). The rest of State
# survives the open and goes out in step 7's State.
_RESET_AT_OPEN = ("witnessed", "unwitnessed", "last_witness_us")


def _report_before_reset(w: SimpleNamespace, now: int, witness_fault: bool,
                         tx: list[Msg]) -> None:
    """Ruling N: before an open resets the session's counts, the State as it
    stands goes out if one of them differs from the last State sent."""
    status = _status(w, now, witness_fault)
    shown = ((0, 0, 0) if w.last_state is None
             else tuple(getattr(w.last_state, f) for f in _RESET_AT_OPEN))
    if tuple(getattr(status, f) for f in _RESET_AT_OPEN) != shown:
        _send_state(w, status, now, tx)


def _refusal(w: SimpleNamespace, msg: Dose, now: int) -> NackReason | None:
    if not 1 <= msg.k <= MOST_DOSES:
        return NackReason.K_RANGE
    if not w.session:
        return NackReason.NOT_OPEN
    if not w.armed:
        return NackReason.NOT_ARMED
    if msg.reward <= w.last_number:
        return NackReason.REPEATED
    if w.reward:
        return NackReason.BUSY
    if not juicer_ready(w, now):
        return NackReason.JUICER_NOT_READY
    # Whole seconds, the one 60 s ago included: never less than any 60 s.
    recent = sum(n for second, n in w.minute if second >= now // 1_000_000 - MINUTE_S)
    return NackReason.MINUTE_LIMIT if recent + msg.k > MOST_A_MINUTE else None


def _send_pulse(w: SimpleNamespace, now: int) -> None:
    if not w.sends:                         # it starts a motor that stands
        still = STILL_SURE_US if w.turned_us is None else now - w.turned_us
        w.rest = rest_counts(w.rest, still)
    w.pulse_high, w.rise_us = True, now
    w.sends += (now,)
    w.unsent -= 1
    w.sent += 1
    w.first_sent_us = w.first_sent_us or now
    second = now // 1_000_000
    kept = {a: n for a, n in w.minute if a >= second - MINUTE_S}
    kept[second] = kept.get(second, 0) + 1
    w.minute = tuple(kept.items())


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
        tx.append(HelloAck(PROTOCOL_VERSION, w.fw, w.board_rev, MOST_DOSES,
                           MOST_A_MINUTE, w.boot))
        tx.append(w.last_result)
    elif isinstance(msg, Session) and msg.open:
        if w.session:                       # never restart the ADC silently
            tx.append(Nack(seq, NackReason.BAD_ARG))
        else:
            _report_before_reset(w, now, witness_fault, tx)
            w.session, w.armed, w.hb_lost = True, False, False
            w.opened_us = now
            w.sample_index = 0
            w.witnessed, w.unwitnessed, w.last_witness_us = 0, 0, 0
            tx.append(Ack(seq, now))
    elif isinstance(msg, Session):          # a close
        _close(w, RewardEnd.CLOSED)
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
        reason = _refusal(w, msg, now)
        if reason is not None:
            tx.append(Nack(seq, reason))
        else:
            w.reward = w.last_number = msg.reward
            w.asked = w.unsent = msg.k
            w.sent = w.confirmed = w.odd_darks = w.odd_lights = 0
            w.first_sent_us = w.last_confirmed_us = 0
            tx.append(Ack(seq, now))
    elif isinstance(msg, Stop):
        _stop(w, RewardEnd.STOPPED)
        tx.append(Ack(seq, now))
    elif isinstance(msg, ClearAnomaly):
        if w.anomaly_reward and msg.reward == w.anomaly_reward:
            w.anomaly_reward = 0
            tx.append(Ack(seq, now))
        else:
            tx.append(Nack(seq, NackReason.WRONG_REWARD))
    else:                                   # an MCU -> host type
        tx.append(Nack(seq, NackReason.BAD_ARG))
    return None


def tick(state: BridgeState, inp: Inputs) -> tuple[BridgeState, Outputs]:
    now = inp.now_us
    w = SimpleNamespace(**vars(state))
    tx: list[Msg] = []

    if inp.barcode_edge:
        w.last_barcode_us = now
    _count(w, now, inp.witness_high)

    scale_index = None
    if w.session and inp.adc_drdy:          # the ADC ran before this tick
        scale_index = w.sample_index
        w.sample_index += 1

    if inp.port_closed:
        _close(w, RewardEnd.PORT_CLOSED)
        w.code_ack_seq = None               # nobody is left to be told

    if w.session and not w.hb_lost:
        # Runs from the last heartbeat, so the loss latches exactly when
        # hb_ok goes false. Only before any heartbeat since reset does an
        # open get 1 s from itself for the first one (review fix A).
        since = w.opened_us if w.last_hb_us is None else w.last_hb_us
        if now - since >= HEARTBEAT_TIMEOUT_US:
            w.hb_lost, w.armed = True, False
            _stop(w, RewardEnd.NO_HEARTBEAT)

    witness_fault = dark_for(w.wit, now) >= FAULT_DARK_US

    if w.code_ack_seq is not None:
        tx.append(Nack(w.code_ack_seq, NackReason.CODE_REFUSED) if inp.code_refused
                  else Ack(w.code_ack_seq, now))
        w.code_ack_seq = None

    code_word = (_answer(w, inp.rx, now, tx, witness_fault)
                 if inp.rx is not None else None)

    _finish(w, now, tx)

    if w.pulse_high and now - w.rise_us >= DOSE_HIGH_US:
        w.pulse_high = False
        w.fall_us = now
    if (not w.pulse_high and w.unsent and len(w.sends) < OUTSTANDING_MAX
            and now - w.fall_us >= DOSE_LOW_MIN_US):
        _send_pulse(w, now)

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
