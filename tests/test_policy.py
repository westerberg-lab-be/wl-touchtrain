"""The bridge policy tick against the interface note §3–§5 (binding) and the
plan's Review Focus. `run` feeds one host frame per 100 µs tick and records
every output."""

from __future__ import annotations

import random
from dataclasses import dataclass, field, replace

from wl_touchtrain.bridge import policy as policy_module
from wl_touchtrain.bridge.policy import (
    DOSE_HIGH_US, DOSE_LOW_MIN_US, DOSE_QUEUE, HEARTBEAT_TIMEOUT_US,
    RECORDER_TIMEOUT_US, TICK_US, WITNESS_FAULT_US, BridgeState, Inputs,
    Outputs, juicer_ready, tick,
)
from wl_touchtrain.bridge.protocol import (
    T_DOSE, T_SESSION, Ack, Code, DecodeError, Dose, Heartbeat, Hello,
    HelloAck, LightPattern, Nack, NackReason, Scale, Session, State, encode,
)
from wl_touchtrain.bridge.vectors import Juicer     # the same box the vectors drive
from wl_touchtrain.bridge.witness import (
    READY_LIT_US, RESYNC_LIT_US, T_FAULT_US, WitnessState, lit_for,
)

ANSWERS = (Ack, Nack, HelloAck)


# Protocol 2 (R78): a bridge accepts a Dose only once its count is known and
# the witness has been lit for more than 60 ms. After a reset the count is
# unknown until a resync: lit for more than 350 ms with nothing sent. `run`'s
# witness is lit from t=0, so T0 is the first tick a fresh bridge can accept a
# Dose, and LIT is the script prefix that waits for it ("first light the
# witness"). OPEN is an open at one revolution per dose.
T0 = RESYNC_LIT_US + TICK_US
LIT = ("wait", T0)
OPEN = Session(True, 1)
CLOSE = Session(False)


def dark(start: int, length: int) -> list[tuple[int, bool]]:
    """A witness script fragment: dark from `start` for `length`, then lit."""
    return [(start, True), (start + length, False)]


@dataclass
class Trace:
    times: list[int]
    outs: list[Outputs]
    seq_at: dict[int, int]          # tick time -> seq of the host frame sent then
    bridge: list[BridgeState] = field(default_factory=list)   # state after each tick
    sent: dict[int, object] = field(default_factory=dict)       # seq -> host message
    mcu: list[int] = field(default_factory=list)                # the MCU's clock per tick

    def at(self, t: int) -> BridgeState:
        """The bridge's state after the tick at `t`."""
        return self.bridge[self.times.index(t)]

    def answer_to(self, seq: int):
        [answer] = [m for m in self.answers
                    if not isinstance(m, HelloAck) and m.seq == seq]
        return answer

    def answer_at(self, t: int):
        return self.answer_to(self.seq_at[t])

    def series(self, name: str) -> dict[int, object]:
        return {t: getattr(o, name) for t, o in zip(self.times, self.outs)}

    @property
    def dose_mcu(self): return self.series("dose_mcu")
    @property
    def dose_oe(self): return self.series("dose_oe")
    @property
    def strobe(self): return self.series("strobe")
    @property
    def adc_run(self): return self.series("adc_run")
    @property
    def last(self) -> Outputs: return self.outs[-1]

    @property
    def tx(self) -> list:
        return [m for o in self.outs for m in o.tx]

    @property
    def answers(self) -> list:
        return [m for m in self.tx if isinstance(m, ANSWERS)]

    @property
    def last_answer(self): return self.answers[-1]

    @property
    def tx_nacks(self) -> list[NackReason]:
        return [m.reason for m in self.tx if isinstance(m, Nack)]

    @property
    def code_words_handed(self) -> list[int]:
        return [o.code_word for o in self.outs if o.code_word is not None]

    @property
    def adc_run_rises(self) -> int:
        return len(rising_edges(self.adc_run))

    @property
    def scale_indices(self) -> list[int]:
        return [o.scale_index for o in self.outs if o.scale_index is not None]

    @property
    def states(self) -> list[tuple[int, State]]:
        return [(t, m) for t, o in zip(self.times, self.outs) for m in o.tx
                if isinstance(m, State)]


def run(script, heartbeats_every_us=None, until_us=None, *, barcode_every_us=1_000_000,
        drdy_every_us=None, witness=(), state=None, juicer: Juicer | None = None) -> Trace:
    """Script items, one per tick from t=0: a Msg (sent with the next seq), a
    DecodeError (a malformed frame as the decoder reports it),
    ("wait", us), or ("reset",), an MCU reset, which takes a tick: the state
    returns to BridgeState.reset() and the MCU's clock restarts at 0. Periodic heartbeats go at every multiple of the period,
    on the next tick no script item holds. `witness` is [(t, level)].
    The recorder's barcode edge arrives every `barcode_every_us` from t=0.
    With a `juicer`, the witness is the juicer's, driven by the dose line."""
    rx_at: dict[int, object] = {}
    t = 0
    for item in script:
        if isinstance(item, tuple) and item[0] == "wait":
            t += item[1]
            continue
        rx_at[t] = item
        t += TICK_US
    end = until_us if until_us is not None else t + 2 * TICK_US
    if heartbeats_every_us:
        for hb in range(heartbeats_every_us, end, heartbeats_every_us):
            while hb in rx_at:
                hb += TICK_US
            rx_at[hb] = Heartbeat()
    s = state or BridgeState.reset()
    times, outs, seq_at, states, sent, mcu = [], [], {}, [], {}, []
    seq = 0
    level = False
    witness = dict(witness)
    t_reset = 0
    mcu_was = False
    for now in range(0, end, TICK_US):
        level = juicer.dark(now) if juicer else witness.get(now, level)
        item = rx_at.get(now)
        rx = None
        if isinstance(item, tuple) and item[0] == "reset":
            s, t_reset, item = BridgeState.reset(), now, None
        if isinstance(item, DecodeError):
            rx = item
        elif item is not None:
            seq += 1
            seq_at[now] = seq
            sent[seq] = item
            rx = (seq, item)
        inp = Inputs(now - t_reset, rx, level,
                     barcode_every_us is not None and now % barcode_every_us == 0,
                     drdy_every_us is not None and now % drdy_every_us == 0)
        s, o = tick(s, inp)
        if juicer and o.dose_mcu and not mcu_was:
            juicer.request()
        mcu_was = o.dose_mcu
        times.append(now)
        outs.append(o)
        states.append(s)
        mcu.append(inp.now_us)
    return Trace(times, outs, seq_at, states, sent, mcu)


def rising_edges(series: dict[int, object]) -> list[int]:
    prev, out = False, []
    for t, v in series.items():
        if v and not prev:
            out.append(t)
        prev = bool(v)
    return out


def falling_edges(series: dict[int, object]) -> list[int]:
    prev, out = False, []
    for t, v in series.items():
        if prev and not v:
            out.append(t)
        prev = bool(v)
    return out


def pulse_widths_us(series):
    return [f - r for r, f in zip(rising_edges(series), falling_edges(series))]


def low_gaps_us(series):
    return [r - f for f, r in zip(falling_edges(series), rising_edges(series)[1:])]


# --- The brief's tests --------------------------------------------------------

def test_reset_state_is_disarmed():                       # Review Focus 4
    s, o = tick(BridgeState.reset(), Inputs(0, None, False, False, False))
    assert o.dose_oe is False and o.dose_mcu is False and o.adc_run is False
    assert s.session is False and s.armed is False and s.queued == 0


def test_dose_refused_when_closed():
    trace = run([Dose(1)])
    assert trace.last_answer == Nack(seq=1, reason=NackReason.NOT_OPEN)
    assert not any(trace.dose_mcu.values())


def test_open_with_heartbeat_arms_and_emits_k_pulses_10ms_high_50ms_low():
    trace = run([LIT, OPEN, Heartbeat(), Dose(3)], heartbeats_every_us=250_000,
                until_us=T0 + 400_000)
    assert pulse_widths_us(trace.dose_mcu) == [DOSE_HIGH_US] * 3
    assert min(low_gaps_us(trace.dose_mcu)) >= DOSE_LOW_MIN_US
    assert all(trace.dose_oe[t] for t in rising_edges(trace.dose_mcu))
    ts = (T0, T0 + 100, T0 + 200)
    assert [trace.answer_at(t) for t in ts] == [Ack(trace.seq_at[t], t) for t in ts]


def test_burst_truncated_at_heartbeat_loss():             # Review Focus 1
    trace = run([LIT, OPEN, Heartbeat(), Dose(15)], heartbeats_every_us=None,
                until_us=T0 + 2_000_000)
    # The brief's t_loss = 1 s assumes the heartbeat at t=0; it went at t=100.
    t_loss = T0 + 100 + HEARTBEAT_TIMEOUT_US
    mcu, oe = trace.dose_mcu, trace.dose_oe
    assert len(rising_edges(mcu)) == 15
    assert all(t < t_loss for t in rising_edges(mcu))
    assert not any(oe[t] for t in range(t_loss, T0 + 2_000_000, TICK_US))
    assert not any(mcu[t] for t in range(t_loss, T0 + 2_000_000, TICK_US))


def test_fresh_open_required_after_loss():
    trace = run([OPEN, Heartbeat(), ("wait", 1_100_000), Heartbeat(), Dose(1)])
    assert trace.last_answer == Nack(4, NackReason.NOT_ARMED)
    assert not any(trace.dose_mcu.values())


def test_queue_full_nacks_without_dropping_queued():
    # R106: a Dose while pulses are queued is JUICER_NOT_READY (it was
    # QUEUE_FULL, the cap, before R106). The refusal still drops nothing.
    trace = run([LIT, OPEN, Heartbeat(), Dose(15), Dose(1)], heartbeats_every_us=250_000,
                until_us=T0 + 1_200_000)
    assert trace.tx_nacks == [NackReason.JUICER_NOT_READY]
    assert len(rising_edges(trace.dose_mcu)) == 15


def test_back_to_back_codes_respect_min_period():         # Review Focus 3
    trace = run([OPEN, Code(1), Code(2)])
    assert trace.code_words_handed == [1, 2]
    # µs (ruling R5): strobe is True on each tick a word is handed, at most
    # one word per 100 µs tick; the PIO owns the finer timing.
    strobes = [t for t, v in trace.strobe.items() if v]
    assert strobes == [100, 200] and strobes[1] - strobes[0] >= 10


def test_adc_starts_on_open_and_stops_on_close():
    trace = run([OPEN, ("wait", 10_000), CLOSE])
    assert trace.adc_run_rises == 1 and trace.last.adc_run is False


def test_adc_restart_refused_while_open():                # Review Focus 5
    trace = run([OPEN, OPEN])
    assert trace.last_answer == Nack(2, NackReason.BAD_ARG) and trace.adc_run_rises == 1


# --- Answers (note §3) --------------------------------------------------------

def test_hello_is_answered_by_helloack_alone():
    trace = run([Hello()])
    assert trace.answers == [HelloAck(2, 0, 1)]
    s = BridgeState.reset(fw=0x00010203, board_rev=7)
    _, o = tick(s, Inputs(0, (5, Hello())))
    assert [m for m in o.tx if isinstance(m, ANSWERS)] == [HelloAck(2, 0x00010203, 7)]


def test_every_seq_bearing_frame_gets_exactly_one_answer_with_its_seq():
    # Protocol 2: the opens carry a valid revs, and LIT lets the open
    # session's Dose be accepted, so every answer kind below occurs.
    script = [LIT, Hello(), CLOSE, Heartbeat(), Code(9), Dose(2), OPEN,
              Heartbeat(), Dose(2), OPEN, Code(10), CLOSE, CLOSE]
    trace = run(script)
    acks = [(m.seq if not isinstance(m, HelloAck) else 1) for m in trace.answers]
    assert sorted(acks) == list(range(1, len(script)))
    assert trace.answer_to(5) == Nack(5, NackReason.NOT_OPEN)       # Dose, closed
    assert isinstance(trace.answer_to(6), Ack)                      # the open
    assert isinstance(trace.answer_to(8), Ack)                      # Dose, open and ready
    assert trace.answer_to(9) == Nack(9, NackReason.BAD_ARG)        # open while open
    assert isinstance(trace.answer_to(11), Ack)                     # close while open
    assert isinstance(trace.answer_to(12), Ack)                     # close while closed


def test_code_is_acked_on_the_tick_after_it_is_handed():
    trace = run([Code(0xBEEF)])
    assert trace.outs[0].code_word == 0xBEEF and trace.outs[0].strobe
    assert not [m for m in trace.outs[0].tx if isinstance(m, Ack)]
    assert [m for m in trace.outs[1].tx if isinstance(m, Ack)] == [Ack(1, 100)]
    assert trace.outs[1].code_word is None and not trace.outs[1].strobe


def test_code_is_not_gated_on_session():
    trace = run([Code(0), Code(0xFFFF)])
    assert trace.code_words_handed == [0, 0xFFFF]
    assert trace.tx_nacks == []


def test_strobe_is_exactly_when_a_word_is_handed():
    trace = run([Code(1), Hello(), Code(2), Code(3)])
    for o in trace.outs:
        assert o.strobe == (o.code_word is not None)


def test_close_when_closed_is_acked():
    trace = run([Session(False)])
    assert trace.answers == [Ack(1, 0)]


def test_mcu_to_host_types_received_are_bad_arg():
    trace = run([Ack(1, 2), State(False, False, False, False, False, False, False,
                       LightPattern.OFF, 0, 0, 0, 0),
                 Scale(0, 0, 0, 0), HelloAck(1, 0, 0), Nack(1, NackReason.BAD_ARG)])
    assert trace.tx_nacks == [NackReason.BAD_ARG] * 5
    assert [m.seq for m in trace.answers] == [1, 2, 3, 4, 5]


# --- Malformed frames (note §3, ruling R10; Review Focus 2) -------------------

def test_errors_before_the_crc_are_dropped_without_an_answer():
    trace = run([DecodeError("cobs"), DecodeError("short"), DecodeError("crc")])
    assert trace.answers == []


def test_errors_after_the_crc_are_nacked_with_the_frame_seq():
    trace = run([DecodeError("bad_version", seq=11, type=T_DOSE),
                 DecodeError("bad_arg", seq=12, type=T_DOSE),
                 DecodeError("bad_arg", seq=13, type=T_SESSION),
                 DecodeError("unknown_type", seq=14, type=0x7E),
                 DecodeError("bad_length", seq=15, type=T_DOSE)])
    assert trace.answers == [Nack(11, NackReason.BAD_VERSION), Nack(12, NackReason.K_RANGE),
                             Nack(13, NackReason.BAD_ARG), Nack(14, NackReason.BAD_ARG),
                             Nack(15, NackReason.BAD_ARG)]


def test_malformed_frames_while_armed_cause_no_dose_and_no_code():
    junk = [DecodeError("crc"), DecodeError("bad_arg", seq=40, type=T_DOSE),
            DecodeError("bad_length", seq=41, type=T_DOSE), DecodeError("cobs")]
    trace = run([OPEN, Heartbeat(), *junk], heartbeats_every_us=250_000,
                until_us=300_000)
    assert trace.dose_oe[200]
    assert not any(trace.dose_mcu.values()) and trace.code_words_handed == []


# --- Dose (note §4) -----------------------------------------------------------

def test_dose_before_first_heartbeat_after_open_is_not_armed():
    trace = run([Heartbeat(), OPEN, Dose(1)])
    assert trace.last_answer == Nack(3, NackReason.NOT_ARMED)


def test_enable_rises_on_the_first_heartbeat_after_the_open():
    trace = run([OPEN, ("wait", 5_000), Heartbeat()])
    assert rising_edges(trace.dose_oe) == [5_100]


def test_queue_counts_the_pulse_in_progress():
    # Dose(15) starts a pulse in its own tick: 14 waiting + 1 owed (the HIGH
    # pulse, owed from its leading edge) = 15. Protocol 2: the pulse stays
    # owed after it falls, until a dose is witnessed, so no slot frees.
    # R106: the Doses after it are JUICER_NOT_READY (they were QUEUE_FULL),
    # since the queue is not empty; the count itself is the state's.
    trace = run([LIT, OPEN, Heartbeat(), Dose(15), Dose(1),
                 ("wait", DOSE_HIGH_US), Dose(2), Dose(1)], heartbeats_every_us=250_000,
                until_us=T0 + 1_200_000)
    assert trace.tx_nacks == [NackReason.JUICER_NOT_READY] * 3
    st = trace.at(T0 + 200)
    assert (st.queued, st.owed, st.pulse_high) == (14, 1, True)
    assert len(rising_edges(trace.dose_mcu)) == DOSE_QUEUE


def test_pulse_in_progress_completes_at_heartbeat_loss_and_the_rest_discarded():
    # Ruling R24: a started pulse always runs its full 10 ms. Heartbeats until
    # 250 ms, so the deadline is 1.25 s. Dose(15) at 525 ms puts its 13th rise
    # at 525 + 12 * 60 = 1245 ms: HIGH at loss. A Dose mid-drain is refused.
    trace = run([OPEN, Heartbeat(), ("wait", 249_800), Heartbeat(),
                 ("wait", 274_900), Dose(15), ("wait", 725_900), Dose(1)],
                until_us=2_000_000)
    t_loss = 250_000 + HEARTBEAT_TIMEOUT_US
    mcu, oe = trace.dose_mcu, trace.dose_oe
    rises, falls = rising_edges(mcu), falling_edges(mcu)
    assert len(rises) == 13 and rises[-1] == 1_245_000
    assert falls[-1] == 1_245_000 + DOSE_HIGH_US                 # not cut
    assert falling_edges(oe) == [falls[-1]]                      # enable held to the fall
    assert all(oe[t] for t in range(t_loss, falls[-1], TICK_US))
    assert not any(oe[t] for t in range(falls[-1], 2_000_000, TICK_US))
    assert trace.series("light")[t_loss] == LightPattern.RED_FAST
    assert Nack(5, NackReason.NOT_ARMED) in trace.answers         # at 1.251 s, mid-drain


def test_close_completes_a_pulse_in_progress_and_discards_the_queue():
    trace = run([LIT, OPEN, Heartbeat(), Dose(5),
                 ("wait", 4_700), CLOSE], heartbeats_every_us=250_000,
                until_us=T0 + 450_000)
    mcu, oe = trace.dose_mcu, trace.dose_oe
    assert rising_edges(mcu) == [T0 + 200]
    assert falling_edges(mcu) == [T0 + 200 + DOSE_HIGH_US]
    assert falling_edges(oe) == [T0 + 200 + DOSE_HIGH_US]
    assert not any(oe[t] for t in range(T0 + 10_200, T0 + 450_000, TICK_US))
    assert not trace.adc_run[T0 + 5_000]


def test_next_pulse_after_a_close_still_waits_50ms_low():
    # R106: the second Dose is refused while the first pulse is owed, and the
    # first can be witnessed or written off only long after its 50 ms LOW. So
    # the LOW after a close is shown on the state after the close with that
    # pulse taken as shown (owed 0, injected): a close and an open do not
    # restart the line's last fall.
    trace = run([LIT, OPEN, Heartbeat(), Dose(1), ("wait", 1_000), CLOSE, OPEN,
                 Heartbeat(), Dose(1)], heartbeats_every_us=250_000, until_us=T0 + 150_000)
    assert trace.answer_at(T0 + 1_600) == Nack(trace.seq_at[T0 + 1_600],
                                               NackReason.JUICER_NOT_READY)
    s = replace(trace.at(T0 + 20_000), owed=0)
    assert s.session and s.armed and s.fall_us == T0 + 10_200
    rises, high = [], False
    for now in range(T0 + 20_100, T0 + 150_000, TICK_US):
        s, o = tick(s, Inputs(now, (99, Dose(1)) if now == T0 + 20_100 else None))
        if now == T0 + 20_100:
            assert [m for m in o.tx if isinstance(m, ANSWERS)] == [Ack(99, now)]
        if o.dose_mcu and not high:
            rises.append(now)
        high = o.dose_mcu
    assert rises == [T0 + 10_200 + DOSE_LOW_MIN_US]


def test_every_completed_pulse_is_exactly_10ms_without_a_reset():
    # Ruling R24. Each cycle opens, arms, doses, then interrupts the burst at
    # a random instant, by a close or by heartbeat silence. A juicer delivers
    # the doses, so the witness frees the count.
    rng = random.Random(4)
    script = [LIT]
    for _ in range(30):
        script += [Heartbeat(), CLOSE, OPEN, Heartbeat(),
                   Dose(rng.randrange(1, 16)), ("wait", rng.randrange(0, 300_000, 100))]
        if rng.random() < 0.5:
            script.append(CLOSE)
        else:
            script.append(("wait", 1_000_000))       # heartbeat loss
        script.append(("wait", rng.choice([0, 3_000, 60_000])))
    trace = run(script, juicer=Juicer())
    widths = pulse_widths_us(trace.dose_mcu)
    assert len(widths) > 30 and set(widths) == {DOSE_HIGH_US}
    check_invariants(trace)
    assert min(low_gaps_us(trace.dose_mcu)) >= DOSE_LOW_MIN_US
    for o in trace.outs:
        assert not (o.dose_mcu and not o.dose_oe)


def test_first_pulse_after_reset_waits_for_the_resync():
    # Protocol 1's first pulse waited 50 ms LOW after the reset. Protocol 2
    # refuses every Dose until the resync (lit for more than 350 ms with
    # nothing sent), so no pulse can rise that early; the reset still counts
    # as the line's last fall.
    trace = run([OPEN, Heartbeat(), Dose(1), ("wait", T0 - 300), Dose(1)],
                heartbeats_every_us=250_000, until_us=T0 + 100_000)
    assert trace.answer_at(200).reason == NackReason.JUICER_NOT_READY
    assert rising_edges(trace.dose_mcu) == [T0]
    assert rising_edges(trace.dose_mcu)[0] - 0 >= DOSE_LOW_MIN_US     # the reset's fall
    assert BridgeState.reset().fall_us == 0


def test_the_reset_counts_as_the_dose_lines_last_fall():
    # The 50 ms LOW after a reset, pinned behaviourally. A freshly reset bridge
    # cannot accept a Dose that early, so this one is reset and then made lit
    # and resynced: its decoder sees the line lit since 100 ms before the
    # reset and its count is known. It opens and arms, and the Dose at 200 µs
    # is accepted at once; its pulse still waits for 50 ms after the reset.
    s = replace(BridgeState.reset(), owed_unknown=False,
                wit=WitnessState(False, None, -100_000, False))
    trace = run([OPEN, Heartbeat(), Dose(1)], until_us=100_000, state=s)
    assert trace.answer_at(200) == Ack(trace.seq_at[200], 200)
    assert rising_edges(trace.dose_mcu) == [0 + DOSE_LOW_MIN_US]


def test_open_with_no_heartbeat_for_1s_latches_the_loss():
    trace = run([OPEN, ("wait", 1_100_000), Heartbeat(), Dose(1)])
    assert trace.last_answer.reason == NackReason.NOT_ARMED


def test_rearm_by_close_then_open():
    # The host's heartbeats resume before it closes and reopens (note §5:
    # they run whenever the port is open).
    trace = run([OPEN, Heartbeat(), ("wait", 1_100_000), Heartbeat(), CLOSE,
                 OPEN, Heartbeat(), Dose(1)], until_us=1_200_000)
    assert trace.last_answer == Ack(7, 1_100_600)
    assert len(rising_edges(trace.dose_mcu)) == 1


def test_reopen_while_heartbeat_silent_latches_the_loss_at_once():
    # Review fix A: the loss check runs from the last heartbeat, so an open
    # made while hb_ok is false is lost on its next tick; a heartbeat after
    # that does not arm it.
    trace = run([OPEN, Heartbeat(), ("wait", 1_100_000), CLOSE,
                 OPEN, Heartbeat(), Dose(1)], until_us=1_200_000)
    assert trace.last_answer == Nack(6, NackReason.NOT_ARMED)
    assert rising_edges(trace.dose_mcu) == []


def test_dose_line_never_high_without_the_enable():
    rng = random.Random(3)
    msgs = [OPEN, CLOSE, Heartbeat(), Dose(3), Dose(15), Code(5), Hello()]
    script = []
    for _ in range(300):
        script.append(rng.choice(msgs))
        script.append(("wait", rng.choice([0, 1_000, 30_000, 300_000])))
    trace = run(script)
    for o in trace.outs:
        assert not (o.dose_mcu and not o.dose_oe)
    assert pulse_widths_us(trace.dose_mcu) and max(pulse_widths_us(trace.dose_mcu)) <= DOSE_HIGH_US
    check_invariants(trace)
    assert min(low_gaps_us(trace.dose_mcu)) >= DOSE_LOW_MIN_US


# --- ADC and scale index (note §7) --------------------------------------------

def test_scale_index_counts_drdy_from_zero_at_each_open():
    trace = run([OPEN, ("wait", 5_000), CLOSE, ("wait", 5_000),
                 OPEN, ("wait", 3_000)], drdy_every_us=1_000)
    assert trace.scale_indices == [0, 1, 2, 3, 4, 0, 1, 2]


def test_drdy_in_the_open_tick_is_not_sample_zero():
    trace = run([OPEN], drdy_every_us=TICK_US, until_us=500)
    assert [o.scale_index for o in trace.outs] == [None, 0, 1, 2, 3]


def test_adc_keeps_running_through_heartbeat_loss():
    trace = run([OPEN, Heartbeat()], until_us=1_500_000, drdy_every_us=100_000)
    assert trace.last.adc_run and trace.scale_indices == list(range(14))


def test_refused_second_open_does_not_restart_the_index():
    trace = run([OPEN, ("wait", 2_000), OPEN, ("wait", 2_000)],
                drdy_every_us=1_000)
    assert trace.scale_indices == [0, 1, 2, 3]


# --- MCU reset (Review Focus 4) -----------------------------------------------

def test_mcu_reset_mid_pulse_leaves_line_low_closed_and_index_restarts():
    # After the reset the count is unknown: the first Dose is refused, and
    # one sent once the line has been lit 350.1 ms since the reset rises at once.
    trace = run([LIT, OPEN, Heartbeat(), Dose(5),
                 ("wait", 3_000), ("reset",), Hello(), Dose(1), OPEN, Heartbeat(),
                 Dose(1), ("wait", T0 - 600), Dose(1), ("wait", 60_000)],
                heartbeats_every_us=250_000, drdy_every_us=1_000)
    t_reset = T0 + 3_300
    assert trace.dose_mcu[t_reset - TICK_US] and trace.dose_oe[t_reset - TICK_US]
    assert not trace.dose_mcu[t_reset] and not trace.dose_oe[t_reset]
    assert not trace.adc_run[t_reset]
    answers = [m for t, o in zip(trace.times, trace.outs) if t >= t_reset for m in o.tx
               if isinstance(m, ANSWERS)]
    seq = trace.seq_at
    assert answers[:2] == [HelloAck(2, 0, 1),
                           Nack(seq[t_reset + 200], NackReason.NOT_OPEN)]
    assert answers[2] == Ack(seq[t_reset + 300], 300)      # the MCU clock restarted
    assert trace.answer_at(t_reset + 500) == Nack(seq[t_reset + 500],
                                                  NackReason.JUICER_NOT_READY)
    assert trace.answer_at(t_reset + T0) == Ack(seq[t_reset + T0], T0)
    after = [o.scale_index for t, o in zip(trace.times, trace.outs)
             if t > t_reset + 200 and o.scale_index is not None]
    assert after[0] == 0
    mcu = trace.dose_mcu
    assert [t for t in rising_edges(mcu) if t > t_reset] == [t_reset + T0]


# --- Status and light (note §2 flags, §5) -------------------------------------

def test_state_is_sent_on_the_first_tick_on_change_and_at_1hz():
    # Protocol 2: juicer_ready rises at the reset's resync (T0), a change.
    trace = run([], until_us=2_500_000, barcode_every_us=None)
    ts = [t for t, _ in trace.states]
    assert ts == [0, T0, T0 + 1_000_000, T0 + 2_000_000]
    first = trace.states[0][1]
    assert first == State(False, False, False, False, False, False, False,
                     LightPattern.RED_FAST, 0, 0, 0, 0)
    assert trace.states[1][1] == replace(first, juicer_ready=True)


def test_state_reports_flags_and_light():
    trace = run([OPEN, Heartbeat()], heartbeats_every_us=250_000, until_us=1_000)
    assert trace.states[-1][1] == State(True, True, True, True, False, False, False,
                                      LightPattern.GREEN_SLOW, 0, 0, 0, 0)


def test_light_host_silent_is_red_even_idle_then_amber_with_heartbeats():
    trace = run([("wait", 500_000), Heartbeat()], until_us=1_600_000)
    lights = trace.series("light")
    assert lights[0] == LightPattern.RED_FAST
    assert lights[500_000] == LightPattern.AMBER_IDLE
    assert lights[500_000 + HEARTBEAT_TIMEOUT_US] == LightPattern.RED_FAST


def test_light_recorder_silent():
    trace = run([Heartbeat()], heartbeats_every_us=250_000, until_us=2_700_000,
                barcode_every_us=10_000_000)
    lights = trace.series("light")
    assert lights[RECORDER_TIMEOUT_US - TICK_US] == LightPattern.AMBER_IDLE
    assert lights[RECORDER_TIMEOUT_US] == LightPattern.RED_FAST


def test_light_witness_fault_only_in_session():
    idle = run([Heartbeat()], heartbeats_every_us=250_000, until_us=2_000_000,
               witness=[(0, True)])
    assert idle.last.light == LightPattern.AMBER_IDLE
    assert idle.states[-1][1].witness_fault is True       # the flag is reported raw
    # Protocol 2: in a session the fault is at that session's T_fault.
    live = run([OPEN, Heartbeat()], heartbeats_every_us=250_000,
               until_us=2_000_000, witness=[(100_000, True)])
    lights = live.series("light")
    assert lights[100_000 + T_FAULT_US[1] - TICK_US] == LightPattern.GREEN_SLOW
    assert lights[100_000 + T_FAULT_US[1]] == LightPattern.RED_FAST


def test_light_disarmed_session_stays_red_until_closed():
    trace = run([OPEN, Heartbeat(), ("wait", 1_100_000), Heartbeat(),
                 ("wait", 250_000), Heartbeat(), CLOSE])
    lights = trace.series("light")
    assert lights[1_100_200] == LightPattern.RED_FAST     # heartbeats back, still disarmed
    assert trace.last.light == LightPattern.AMBER_IDLE


def test_light_is_never_off():
    trace = run([OPEN, Heartbeat(), Dose(3), CLOSE], until_us=3_000_000,
                witness=[(0, True), (2_000_000, False)])
    assert LightPattern.OFF not in trace.series("light").values()


def test_tick_is_pure():
    s = BridgeState.reset()
    inp = Inputs(0, (1, OPEN), False, True, False)
    assert tick(s, inp) == tick(s, inp)
    assert s == BridgeState.reset()


def test_heartbeat_gap_before_the_first_arm_latches_the_loss():
    # Review fix A: the loss check on an open session runs from the last
    # heartbeat, so it latches exactly when hb_ok goes false. A Heartbeat at
    # 0, the open at 0.9 s, silence until 1.5 s: the 1.5 s heartbeat must
    # not arm, and the Dose after it is NOT_ARMED.
    trace = run([Heartbeat(), ("wait", 899_900), OPEN, ("wait", 599_900),
                 Heartbeat(), Dose(1), CLOSE, OPEN, Heartbeat()],
                until_us=1_600_000)
    assert trace.seq_at[1_500_100] == 4
    assert Nack(4, NackReason.NOT_ARMED) in trace.answers
    assert rising_edges(trace.dose_mcu) == []
    assert not any(trace.dose_oe[t] for t in range(0, 1_500_400, TICK_US))
    lights = trace.series("light")
    assert all(lights[t] == LightPattern.RED_FAST for t in range(1_000_000, 1_500_200, TICK_US))
    assert lights[1_500_200] == LightPattern.AMBER_IDLE          # closed
    assert lights[1_500_400] == LightPattern.GREEN_SLOW          # reopened and armed
    for t, st in trace.states:
        assert not (st.armed and not st.hb_ok)


# --- Restart recovery (note §1, §4; ruling R62) ---------------------------------
#
# Closing and reopening the port does not reach the policy: the firmware's DTR-up
# handling only clears the CDC buffers and the frame splitter (firmware/target/usb.c,
# usb_poll), and the policy has no input for it. So a host process that restarts
# without an MCU reset finds whatever session the last one left. The note's host rule:
# after HelloAck, and before the first Session(open=True) on a newly opened port,
# send Session(open=False), which is always Acked. wl_touchtrain/bench.py's
# _open_session is the reference host and does exactly that.

def _answer_at(trace: Trace, t: int):
    [answer] = [m for m in trace.outs[trace.times.index(t)].tx if isinstance(m, ANSWERS)]
    return answer


def _state_before(trace: Trace, t: int) -> State:
    return [st for ts, st in trace.states if ts < t][-1]


def test_a_restart_inside_1s_finds_the_session_armed_and_its_pulses_running():
    # Process A opens, arms and queues Dose(5). It dies while pulse 1 is HIGH and
    # process B takes the port 2 ms later; heartbeats never stop for 1 s (B starts
    # its own at once), so no loss latches. B follows the note: Hello, then an open.
    trace = run([LIT, OPEN, Heartbeat(), Dose(5), ("wait", 1_700),
                 Hello(), OPEN], heartbeats_every_us=250_000, until_us=T0 + 450_000)
    b = T0 + 2_000
    st = _state_before(trace, b)
    assert st.session and st.armed                      # A's session, armed
    assert trace.dose_mcu[b]                            # A's pulse is HIGH as B arrives
    assert _answer_at(trace, b) == HelloAck(2, 0, 1)
    assert _answer_at(trace, b + 100) == Nack(trace.seq_at[b + 100], NackReason.BAD_ARG)
    # Left alone, the rest of A's queue runs under B: all five pulses rise.
    assert len(rising_edges(trace.dose_mcu)) == 5


def test_a_restart_that_never_opens_inherits_the_armed_session_and_its_queue():
    # The hazard the rule closes: B heartbeats (as it must from the port's open) and
    # never sends an open, so A's session is B's, with A's queue running. Before
    # R106 a Dose from B was Acked on top of A's queue; now it is refused while
    # A's pulses are queued or owed, and A's queue still runs to the end.
    trace = run([LIT, OPEN, Heartbeat(), Dose(5), ("wait", 51_700),
                 Hello(), Heartbeat(), Dose(1)], until_us=T0 + 500_000)
    b = T0 + 52_200
    assert _answer_at(trace, b) == Nack(trace.seq_at[b], NackReason.JUICER_NOT_READY)
    st = trace.at(b)
    assert st.session and st.armed and (st.queued, st.owed) == (4, 1)
    assert len(rising_edges(trace.dose_mcu)) == 5


def test_close_first_on_a_reopened_port_discards_the_old_queue_and_open_arms():
    # B follows the r4 rule: Hello, close (always Acked), open, heartbeat. A's
    # pulse in progress completes (R24); A's four queued pulses never start; B's
    # own Dose(1) is the only pulse after it. R106: B's Dose is refused while
    # A's pulse is owed (it was Acked at b+400 before R106); the box doses A's
    # pulse (dark T0+300 for 200 ms), and B's Dose 60.1 ms after the lit edge
    # is accepted.
    lit_edge = T0 + 200_300
    trace = run([LIT, OPEN, Heartbeat(), Dose(5), ("wait", 1_700),
                 Hello(), CLOSE, OPEN, Heartbeat(), Dose(1),
                 ("wait", lit_edge + READY_LIT_US + TICK_US - (T0 + 2_500)), Dose(1)],
                heartbeats_every_us=250_000, until_us=T0 + 450_000,
                witness=dark(T0 + 300, 200_000))
    b = T0 + 2_000
    late = lit_edge + READY_LIT_US + TICK_US
    assert trace.dose_mcu[b + 100]                                         # HIGH at the close
    assert _answer_at(trace, b + 100) == Ack(trace.seq_at[b + 100], b + 100)   # close
    assert _answer_at(trace, b + 200) == Ack(trace.seq_at[b + 200], b + 200)   # open
    assert _answer_at(trace, b + 400) == Nack(trace.seq_at[b + 400],
                                              NackReason.JUICER_NOT_READY)  # A's pulse owed
    assert _answer_at(trace, late) == Ack(trace.seq_at[late], late)          # B's Dose
    assert rising_edges(trace.dose_mcu) == [T0 + 200, late]
    assert pulse_widths_us(trace.dose_mcu) == [DOSE_HIGH_US, DOSE_HIGH_US]
    st = _state_before(trace, b + 500)
    assert st.session and st.armed


def test_a_restart_after_a_heartbeat_loss_finds_the_session_open_and_disarmed():
    # A dies; B takes the port 1.5 s later. A's session is still open, disarmed by
    # the loss (§4). B's open is Nack(BAD_ARG), which the note classes as a fault
    # unless B closed first; the close, the open and a heartbeat arm it.
    trace = run([OPEN, Heartbeat(), ("wait", 1_500_000), Hello(), Heartbeat(),
                 OPEN, CLOSE, OPEN, Heartbeat(), Dose(1)],
                until_us=1_700_000)
    st = _state_before(trace, 1_500_400)
    assert st.session and not st.armed and st.light == LightPattern.RED_FAST
    assert _answer_at(trace, 1_500_400) == Nack(trace.seq_at[1_500_400], NackReason.BAD_ARG)
    assert _answer_at(trace, 1_500_500) == Ack(trace.seq_at[1_500_500], 1_500_500)
    assert _answer_at(trace, 1_500_800) == Ack(trace.seq_at[1_500_800], 1_500_800)
    assert len(rising_edges(trace.dose_mcu)) == 1


# --- Protocol 2: the witness count, readiness, resync (design §4.1-§4.6) -------
#
# Unless a test says otherwise: the witness is lit from t=0; LIT waits for the
# reset's resync (T0); OPEN is at one revolution (min_dose 152.6 ms, T_fault
# 500 ms); a dose-shaped dark is 200 ms after more than 35 ms lit. The decoder
# proves a lit edge L at L + 35.1 ms, so that is the tick its event counts.

HB = 250_000                        # heartbeat period for scripts that need one
PROOF = 35_000 + TICK_US            # lit edge -> the tick its event is counted


def owed_series(trace: Trace) -> dict[int, int]:
    return {t: s.owed for t, s in zip(trace.times, trace.bridge)}


def test_owed_rises_at_each_pulses_leading_edge_and_falls_at_each_witnessed_dose():
    # Dose(2) at T0+200: rises at T0+200 and T0+60_200. The box doses them
    # 200 ms each, lit 50 ms between: lit edges at T0+200_300 and T0+450_300.
    wit = dark(T0 + 300, 200_000) + dark(T0 + 250_300, 200_000)
    trace = run([LIT, OPEN, Heartbeat(), Dose(2)], HB, T0 + 600_000, witness=wit)
    assert rising_edges(trace.dose_mcu) == [T0 + 200, T0 + 60_200]
    owed = owed_series(trace)
    assert owed[T0 + 100] == 0 and owed[T0 + 200] == 1
    assert owed[T0 + 60_100] == 1 and owed[T0 + 60_200] == 2
    assert owed[T0 + 200_300 + PROOF - TICK_US] == 2
    assert owed[T0 + 200_300 + PROOF] == 1
    assert owed[T0 + 450_300 + PROOF - TICK_US] == 1
    assert owed[T0 + 450_300 + PROOF] == 0
    end = trace.bridge[-1]
    assert (end.witnessed, end.unwitnessed, end.anomaly) == (2, 0, False)
    assert end.last_witness_us == T0 + 450_300
    assert end.last_send_us == T0 + 60_200


def _pre_r106_gate(s, now: int) -> bool:
    """juicer_ready as R78 alone had it, before R106 added owed == 0 and
    queued == 0. Since R106 the cap (QUEUE_FULL) cannot fire; the cap tests
    run with this gate, so the cap's code, kept on purpose, stays held."""
    return lit_for(s.wit, now) > READY_LIT_US and not s.owed_unknown and not s.anomaly


def test_cap_counts_queued_plus_owed(monkeypatch):
    # Dose(10) at T0+200: its 10th pulse rises at T0+540_200 and falls 10 ms
    # later; the next could rise only 50 ms after that. In between: 10 owed,
    # none HIGH. R106: Dose(4), Dose(2) and Dose(1) are all refused, 10 owed.
    script = [LIT, OPEN, Heartbeat(), Dose(10), ("wait", 550_000), Dose(4), Dose(2), Dose(1)]
    trace = run(script, HB, T0 + 560_000)
    assert trace.tx_nacks == [NackReason.JUICER_NOT_READY] * 3
    assert trace.at(T0 + 550_500).owed == 10 and trace.at(T0 + 550_500).queued == 0
    # The cap itself, with the gate as it was before R106: Dose(4) is accepted
    # (14), then Dose(2) would make 16, Dose(1) 15.
    monkeypatch.setattr(policy_module, "juicer_ready", _pre_r106_gate)
    trace = run(script, HB, T0 + 560_000)
    assert trace.at(T0 + 550_300).owed == 10 and not trace.dose_mcu[T0 + 550_300]
    assert trace.at(T0 + 550_300).queued == 4
    assert trace.answer_at(T0 + 550_400) == Nack(trace.seq_at[T0 + 550_400],
                                                  NackReason.QUEUE_FULL)
    assert trace.answer_at(T0 + 550_500) == Ack(trace.seq_at[T0 + 550_500], T0 + 550_500)
    assert trace.at(T0 + 550_500).queued + trace.at(T0 + 550_500).owed == DOSE_QUEUE


def test_a_high_pulse_is_counted_once_by_the_cap(monkeypatch):
    # Ruling I (design §4.1): queued is the pulses not yet started. A HIGH
    # pulse is owed from its leading edge, and counted only there.
    # Dose(14) at T0+200: 13 queued + 1 owed (HIGH) = 14. R106 refuses both
    # Doses after it; the cap is shown with the gate as it was before R106.
    script = [LIT, OPEN, Heartbeat(), Dose(14), Dose(2), Dose(1)]
    assert run(script, HB, T0 + 20_000).tx_nacks == [NackReason.JUICER_NOT_READY] * 2
    monkeypatch.setattr(policy_module, "juicer_ready", _pre_r106_gate)
    trace = run(script, HB, T0 + 20_000)
    for t in (T0 + 300, T0 + 400):
        assert trace.dose_mcu[t]
    st = trace.at(T0 + 200)
    assert (st.queued, st.owed, st.pulse_high) == (13, 1, True)
    assert trace.answer_at(T0 + 300) == Nack(trace.seq_at[T0 + 300], NackReason.QUEUE_FULL)
    assert trace.answer_at(T0 + 400) == Ack(trace.seq_at[T0 + 400], T0 + 400)
    st = trace.at(T0 + 400)
    assert st.queued + st.owed == DOSE_QUEUE


def test_not_ready_while_dark():
    trace = run([LIT, OPEN, Heartbeat(), Dose(1)], HB, T0 + 1_000,
                witness=[(T0 + 100, True)])
    assert trace.answer_at(T0 + 200) == Nack(trace.seq_at[T0 + 200],
                                             NackReason.JUICER_NOT_READY)
    st = trace.at(T0 + 200)
    assert st.owed == 0 and not st.anomaly and not st.owed_unknown
    assert trace.states[-1][1].juicer_ready is False
    assert rising_edges(trace.dose_mcu) == []


def test_not_ready_until_lit_more_than_60_ms():
    lit_edge = T0 + 100_100                       # after 100 ms dark
    trace = run([LIT, OPEN, Heartbeat(), ("wait", 159_900), Dose(1), Dose(1)], HB,
                lit_edge + 70_000, witness=dark(T0 + 100, 100_000))
    at60, at60_1 = lit_edge + READY_LIT_US, lit_edge + READY_LIT_US + TICK_US
    assert trace.answer_at(at60) == Nack(trace.seq_at[at60], NackReason.JUICER_NOT_READY)
    assert trace.answer_at(at60_1) == Ack(trace.seq_at[at60_1], at60_1)
    # R106: the State on the Ack's tick already counts its pulse as owed, so
    # it says not ready. The flag itself rises at 60.1 ms in the same run
    # with no Dose (before R106 this trace's State at at60_1 said ready).
    ready = {t: st.juicer_ready for t, st in trace.states}
    assert ready[at60_1] is False and trace.at(at60_1).owed == 1
    quiet = run([LIT, OPEN, Heartbeat()], HB, lit_edge + 70_000,
                witness=dark(T0 + 100, 100_000))
    ready = {t: st.juicer_ready for t, st in quiet.states}
    assert ready[max(t for t in ready if t <= at60)] is False
    assert ready[at60_1] is True


def test_not_ready_while_owed_unknown_after_reset():
    # Lit since the reset, armed, but the count is unknown until a resync:
    # lit for more than 350 ms with nothing sent since the reset.
    trace = run([OPEN, Heartbeat(), ("wait", 200_000), Dose(1), ("wait", RESYNC_LIT_US
                 - 200_300), Dose(1), Dose(1)], HB, T0 + 1_000)
    assert trace.seq_at[RESYNC_LIT_US] and trace.seq_at[T0]
    assert trace.at(200_200).owed_unknown and trace.at(200_200).owed == 0
    assert trace.at(200_200).armed and _state_before(trace, T0).juicer_ready is False
    assert trace.tx_nacks == [NackReason.JUICER_NOT_READY] * 2
    assert trace.answer_at(T0) == Ack(trace.seq_at[T0], T0)
    st = trace.at(T0)
    assert not st.owed_unknown and st.unwitnessed == 0 and not st.anomaly


def test_a_dose_is_refused_while_the_last_is_owed_in_a_stalled_start():
    # R106, the final review's first probe. A stalled start (fibre draft §6,
    # §9 rule 2) keeps the line lit for up to ~144 ms after a request with the
    # dose commanded. Dose(1) is Acked at T0+200; 20 ms later, the line still
    # lit for far more than 60 ms, Dose(3) is refused: one is owed.
    trace = run([LIT, OPEN, Heartbeat(), Dose(1), ("wait", 19_900), Dose(3)], HB,
                T0 + 30_000)
    assert trace.answer_at(T0 + 200) == Ack(trace.seq_at[T0 + 200], T0 + 200)
    late = T0 + 20_200
    assert trace.answer_at(late) == Nack(trace.seq_at[late], NackReason.JUICER_NOT_READY)
    st = trace.at(late)
    assert (st.owed, st.queued, st.anomaly, st.owed_unknown) == (1, 0, False, False)
    assert rising_edges(trace.dose_mcu) == [T0 + 200]
    # State.juicer_ready falls on the Ack's own tick, and stays down.
    ready = {t: m.juicer_ready for t, m in trace.states}
    assert ready[max(t for t in ready if t < T0 + 200)] is True
    assert ready[T0 + 200] is False
    assert not any(v for t, v in ready.items() if t >= T0 + 200)


def test_a_dose_is_refused_in_the_frames_lit_terminator_while_doses_are_owed():
    # R106, the final review's second probe (fibre draft §9 rule 2). Revs 1.
    # Dose(2) at T0+200: both pulses go out (T0+200, T0+60_200); the box's
    # first dose stalls, dark from T0+3_000 through the fault, the PRIME and
    # the configuration frame, 5 s. The frame's lit terminator reads "ready"
    # after 60 ms while the box is still disarmed and holding a request: a
    # Dose(4) then is refused, with 2 owed. The terminator becomes a lit run
    # that outlasts the resync: the 5 s dark explains both, they are written
    # off, and only then is a Dose accepted again.
    lit_edge = T0 + 5_003_000
    in_terminator = lit_edge + 61_000
    resync = lit_edge + RESYNC_LIT_US + TICK_US
    trace = run([LIT, OPEN, Heartbeat(), Dose(2), ("wait", in_terminator - (T0 + 300)),
                 Dose(4), ("wait", resync - (in_terminator + TICK_US)), Dose(4),
                 ("wait", READY_LIT_US - TICK_US), Dose(4)], HB, resync + 100_000,
                witness=dark(T0 + 3_000, 5_000_000))
    assert rising_edges(trace.dose_mcu) == [T0 + 200, T0 + 60_200, resync, resync + 60_000]
    assert trace.answer_at(in_terminator) == Nack(trace.seq_at[in_terminator],
                                                  NackReason.JUICER_NOT_READY)
    st = trace.at(in_terminator)
    assert (st.owed, st.queued, st.owed_floor, st.anomaly) == (2, 0, 2, False)
    # The resync (step 1) writes the two off before the tick's Dose is answered
    # (step 5), so a Dose on the resync tick itself is the first accepted.
    assert trace.at(resync - TICK_US).owed == 2
    assert trace.answer_at(resync) == Ack(trace.seq_at[resync], resync)
    st = trace.at(resync)
    assert (st.owed, st.queued, st.unwitnessed, st.anomaly) == (1, 3, 2, False)
    # And the next is refused again, the reward before it still owed.
    nxt = resync + READY_LIT_US
    assert trace.answer_at(nxt) == Nack(trace.seq_at[nxt], NackReason.JUICER_NOT_READY)


def test_a_dose_is_refused_while_pulses_are_queued():
    # R106: nothing queued, as well as nothing owed. Injected: lit for 1 s,
    # armed, the count known and 0, but a pulse still queued (held by the
    # 50 ms LOW). From reset() a queued pulse with nothing owed lasts no
    # longer than the tick its Dose is Acked on, so this is a unit test of
    # the gate.
    s = replace(BridgeState.reset(), wit=WitnessState(False, None, 0, False), revs=1,
                owed=0, owed_unknown=False, session=True, armed=True, last_hb_us=1_000_000,
                queued=1, fall_us=990_000)
    now = 1_000_000
    assert not juicer_ready(s, now)
    assert juicer_ready(replace(s, queued=0), now)
    _, o = tick(s, Inputs(now, (7, Dose(1))))
    assert [m for m in o.tx if isinstance(m, ANSWERS)] == [Nack(7, NackReason.JUICER_NOT_READY)]
    _, o = tick(replace(s, queued=0), Inputs(now, (7, Dose(1))))
    assert [m for m in o.tx if isinstance(m, ANSWERS)] == [Ack(7, now)]


def test_nack_precedence_is_the_designs(monkeypatch):
    # K_RANGE, NOT_OPEN, NOT_ARMED, JUICER_NOT_READY, QUEUE_FULL: each case
    # below also fails every later test. R106: a full queue is never idle, so
    # the Dose after Dose(15) is JUICER_NOT_READY (it was QUEUE_FULL); with the
    # gate as it was before R106, QUEUE_FULL still comes after JUICER_NOT_READY.
    script = [Dose(16),                          # closed, unarmed, unready
              Dose(1),                           # closed, unarmed, unready
              OPEN, Dose(1),                     # unarmed, unready (count unknown)
              Heartbeat(), Dose(15),             # unready: count unknown
              ("wait", T0 - 600), Dose(15),      # T0: ready, accepted
              Dose(1),                           # lit, full: R106 unready
              Dose(1),                           # dark at T0+200: unready and full
              Dose(16)]                          # armed, full, unready
    trace = run(script, HB, T0 + 1_000, witness=[(T0 + 200, True)])
    assert trace.tx_nacks == [
        NackReason.K_RANGE, NackReason.NOT_OPEN, NackReason.NOT_ARMED,
        NackReason.JUICER_NOT_READY, NackReason.JUICER_NOT_READY,
        NackReason.JUICER_NOT_READY, NackReason.K_RANGE]
    assert trace.answer_at(T0) == Ack(trace.seq_at[T0], T0)
    monkeypatch.setattr(policy_module, "juicer_ready", _pre_r106_gate)
    trace = run(script, HB, T0 + 1_000, witness=[(T0 + 200, True)])
    assert trace.tx_nacks == [
        NackReason.K_RANGE, NackReason.NOT_OPEN, NackReason.NOT_ARMED,
        NackReason.JUICER_NOT_READY, NackReason.QUEUE_FULL,
        NackReason.JUICER_NOT_READY, NackReason.K_RANGE]


def test_open_with_revs_0_or_5_is_revs_unknown_and_opens_nothing():
    trace = run([Session(True, 0), Session(True, 5), Heartbeat(), Dose(1)],
                drdy_every_us=TICK_US)
    assert trace.answers[:2] == [Nack(1, NackReason.REVS_UNKNOWN),
                                 Nack(2, NackReason.REVS_UNKNOWN)]
    assert trace.answers[3] == Nack(4, NackReason.NOT_OPEN)
    assert trace.adc_run_rises == 0 and trace.scale_indices == []
    assert all(st.revs is None and not st.session for st in trace.bridge)
    # Nothing resets: counters, the anomaly and revs stay as they were.
    s = replace(BridgeState.reset(), revs=2, owed=3, owed_unknown=False, witnessed=5,
                unwitnessed=4, last_witness_us=77, anomaly=True)
    for revs in (0, 5, 255):
        quiet, _ = tick(s, Inputs(100, None))
        refused, o = tick(s, Inputs(100, (9, Session(True, revs))))
        assert [m for m in o.tx if isinstance(m, ANSWERS)] == [
            Nack(9, NackReason.REVS_UNKNOWN)]
        assert replace(refused, last_state=None) == replace(quiet, last_state=None)
    # Open: a bad revs is refused as REVS_UNKNOWN, and the session stays as it was.
    open_ = run([Session(True, 4), Session(True, 0), Session(True, 1)])
    assert open_.answers[1:] == [Nack(2, NackReason.REVS_UNKNOWN), Nack(3, NackReason.BAD_ARG)]
    assert open_.bridge[-1].session and open_.bridge[-1].revs == 4


def test_valid_revs_are_1_to_4_and_a_close_ignores_its_revs():
    for revs in (1, 2, 3, 4):
        trace = run([Session(True, revs), Session(False, 9)])
        assert [type(m) for m in trace.answers] == [Ack, Ack]
        assert trace.at(0).revs == revs and trace.bridge[-1].revs == revs  # kept after close
        assert not trace.bridge[-1].session


def test_resync_after_a_fault_moves_owed_to_unwitnessed():
    # Three pulses (T0+200, +60_200, +120_200). The first is witnessed: dark
    # T0+300 for 200 ms. Lit 50 ms, then dark for T_fault, a fault: the dark
    # that explains the rest. Lit edge F = T0+750_300; resync at F + 350.1 ms.
    f = T0 + 750_300
    wit = dark(T0 + 300, 200_000) + dark(T0 + 250_300, T_FAULT_US[1])
    trace = run([LIT, OPEN, Heartbeat(), Dose(3)], HB, f + 400_000, witness=wit)
    assert trace.at(f + PROOF).owed == 2 and trace.at(f + PROOF).owed_floor == 2
    assert trace.at(f + PROOF).witnessed == 1
    before, after = trace.at(f + RESYNC_LIT_US), trace.at(f + RESYNC_LIT_US + TICK_US)
    assert before.owed == 2 and before.unwitnessed == 0
    assert (after.owed, after.unwitnessed, after.witnessed) == (0, 2, 1)
    assert after.owed_floor is None
    assert not any(st.anomaly for st in trace.bridge)
    assert trace.states[-1][1].unwitnessed == 2


def test_the_floor_follows_owed_down_so_a_loss_after_the_dark_is_an_anomaly(monkeypatch):
    # Three pulses; the box disarms at once (1 s dark: explains, floor 3),
    # re-arms and delivers two of them (owed 1, floor 1), and loses the third.
    wit = (dark(T0 + 300, 1_000_000) + dark(T0 + 1_100_300, 200_000)
           + dark(T0 + 1_350_300, 200_000))
    send = T0 + 1_650_000
    script = [LIT, OPEN, Heartbeat(), Dose(3), ("wait", send - (T0 + 300)), Dose(1)]
    trace = run(script, HB, send + 450_000, witness=wit)
    assert trace.at(T0 + 1_000_300 + PROOF).owed_floor == 3
    st = trace.at(T0 + 1_550_300 + PROOF)
    assert (st.owed, st.owed_floor, st.witnessed) == (1, 1, 2)
    # R106: the new Dose is refused while the third is owed (it was Acked
    # before R106), so the loss is the dark's to explain: owed 1 is no higher
    # than the floor, and the resync writes it off, with no anomaly.
    assert trace.answer_at(send) == Nack(trace.seq_at[send], NackReason.JUICER_NOT_READY)
    resync = T0 + 1_550_300 + RESYNC_LIT_US + TICK_US
    assert trace.at(resync - TICK_US).owed == 1
    end = trace.at(resync)
    assert not end.anomaly and (end.owed, end.unwitnessed) == (0, 1)
    # The floor's rule itself, with the gate as it was before R106: a new pulse
    # is sent and never witnessed; owed 2 is above the lowest since the dark
    # (1), so the dark does not explain it (rule 4's third case).
    monkeypatch.setattr(policy_module, "juicer_ready", _pre_r106_gate)
    trace = run(script, HB, send + 450_000, witness=wit)
    assert trace.answer_at(send) == Ack(trace.seq_at[send], send)
    assert not trace.at(send + RESYNC_LIT_US).anomaly
    end = trace.at(send + RESYNC_LIT_US + TICK_US)
    assert end.anomaly and (end.owed, end.unwitnessed) == (2, 0)


def test_a_pulse_sent_while_the_dark_end_is_being_proven_is_not_explained():
    # The reviewer's floor_bridged.py. Dose(15) at T0+200; the box goes dark
    # at T0+300 for 449.9 ms with one 20 ms lit glitch (a bridged run: not a
    # dose, but >= min_dose, so it explains). Its lit edge E is proven at
    # E + 35.1 ms; pulse 9 rises at E + 30 ms, inside that window, after the
    # dark ended. Only the 8 sent before E are explained; the close stops the
    # rest. Nothing is witnessed, so the resync finds 9 > 8: the anomaly.
    e = T0 + 450_200
    wit = [(T0 + 300, True), (T0 + 200_000, False), (T0 + 220_000, True), (e, False)]
    close_at = T0 + 480_300
    trace = run([LIT, OPEN, Heartbeat(), Dose(15), ("wait", close_at - (T0 + 300)), CLOSE],
                HB, T0 + 1_000_000, witness=wit)
    rises = rising_edges(trace.dose_mcu)
    assert len(rises) == 9 and rises[-1] == e + 30_000
    assert trace.at(e).owed == 8
    st = trace.at(e + PROOF)
    assert (st.owed, st.owed_floor) == (9, 8)
    end = trace.bridge[-1]
    assert end.anomaly and (end.owed, end.unwitnessed) == (9, 0)


def test_a_pulse_rising_on_the_lit_edge_tick_is_not_explained():
    # The boundary of the rule above: `late` is last_send_us >= ev.end_us. The
    # same burst and bridged dark, but the dark ends exactly when pulse 9
    # rises: the lit edge E is the tick of its leading edge (step 1 sees the
    # line lit, step 6 sends). A pulse sent at E was not sent before the dark
    # ended, so only the 8 before E are explained: floor 8, owed 9, and the
    # resync latches the anomaly. With `>`, the floor would be 9 and the
    # resync would write all 9 off.
    e = T0 + 480_200                    # pulse 9's leading edge: T0+200 + 8 * 60 ms
    wit = [(T0 + 300, True), (T0 + 200_000, False), (T0 + 220_000, True), (e, False)]
    close_at = e + TICK_US
    trace = run([LIT, OPEN, Heartbeat(), Dose(15), ("wait", close_at - (T0 + 300)), CLOSE],
                HB, T0 + 1_000_000, witness=wit)
    rises = rising_edges(trace.dose_mcu)
    assert len(rises) == 9 and rises[-1] == e
    assert trace.at(e - TICK_US).owed == 8 and trace.at(e).owed == 9
    assert trace.at(e).last_send_us == e == trace.at(e).wit.lit_start_us
    st = trace.at(e + PROOF)
    assert (st.owed, st.owed_floor, st.witnessed) == (9, 8, 0)
    end = trace.bridge[-1]
    assert end.anomaly and (end.owed, end.unwitnessed) == (9, 0)


def test_a_pulse_sent_while_a_doses_end_is_being_proven_is_not_under_the_floor():
    # The dose branch of the same rule, on an injected state: an explaining
    # dark left floor 2 with 2 owed; one more pulse is queued, held by the
    # 50 ms LOW until 10 ms after the next dose's lit edge (300 ms). The dose
    # is one of the 2 (owed 2 -> 1 of ours, plus the late pulse), so the floor
    # is 1, not 2: with nothing more witnessed, the resync finds 2 > 1.
    s = replace(BridgeState.reset(), wit=WitnessState(False, None, 0, False), revs=1,
                owed=2, owed_unknown=False, owed_floor=2, session=True, armed=True,
                last_hb_us=0, queued=1, fall_us=260_000)
    s, _ = _drive(s, 100, 300_000 + PROOF, darks=[(100_000, 300_000)])
    assert s.last_send_us == 310_000 and s.owed == 3
    s, _ = _drive(s, 300_000 + PROOF, 300_000 + PROOF + TICK_US, darks=[])
    assert (s.owed, s.witnessed, s.owed_floor) == (2, 1, 1)
    hb = {t: (t // 100, Heartbeat()) for t in (400_000, 600_000)}
    for now in range(300_000 + PROOF + TICK_US, 310_000 + RESYNC_LIT_US + 2 * TICK_US, TICK_US):
        s, _ = tick(s, Inputs(now, hb.get(now)))
    assert s.anomaly and (s.owed, s.unwitnessed) == (2, 0)


def test_a_fault_dark_stops_sends_so_it_explains_only_the_pulses_sent_before_it():
    # The reviewer's floor_window.py, under ruling K. Dose(15) at T0+200; the
    # box goes dark at T0+300 for 579.9 ms (>= T_fault: a fault). From the
    # fault (T0+500_300) the queue is discarded, so no pulse can land in the
    # lit edge's proof window. The 9 sent before it are explained and written
    # off as unwitnessed, with no anomaly.
    lit_edge = T0 + 580_200
    onset = T0 + 300 + T_FAULT_US[1]
    trace = run([LIT, OPEN, Heartbeat(), Dose(15), ("wait", (T0 + 600_300) - (T0 + 300)),
                 CLOSE], HB, T0 + 1_100_000, witness=dark(T0 + 300, lit_edge - (T0 + 300)))
    rises = rising_edges(trace.dose_mcu)
    assert len(rises) == 9 and rises[-1] < onset
    st = trace.at(lit_edge + PROOF)
    assert (st.owed, st.owed_floor) == (9, 9)
    end = trace.bridge[-1]
    assert not end.anomaly and (end.owed, end.unwitnessed) == (0, 9)


def test_a_witness_fault_discards_the_queue_and_sends_nothing_more():
    # Ruling K (fibre draft §9 rule 3 binds the sender). Revs 1. Dose(15) is
    # accepted while lit; the line goes dark at T0+45_000 and stays dark. The
    # fault() turns true at T0+545_000, while pulse 10 (risen at T0+540_200)
    # is HIGH: that pulse completes (R24), the 5 not started are discarded,
    # and nothing more rises.
    onset = T0 + 45_000 + T_FAULT_US[1]
    trace = run([LIT, OPEN, Heartbeat(), Dose(15)], HB, T0 + 1_500_000,
                witness=[(T0 + 45_000, True)])
    assert trace.at(onset - TICK_US).queued == 5 and trace.at(onset).queued == 0
    rises = rising_edges(trace.dose_mcu)
    assert len(rises) == 10 and rises[-1] == T0 + 540_200
    assert all(t < onset for t in rises)
    assert falling_edges(trace.dose_mcu)[-1] == T0 + 540_200 + DOSE_HIGH_US
    assert trace.dose_mcu[onset]                                   # HIGH at the onset
    assert all(trace.at(t).queued == 0 for t in range(onset, T0 + 1_500_000, TICK_US))
    sent = {t: m for t, o in zip(trace.times, trace.outs) for m in o.tx
            if isinstance(m, State)}
    assert sent[onset].witness_fault
    assert not sent[max(t for t in sent if t < onset)].witness_fault


def test_resync_with_no_explaining_dark_latches_the_anomaly():
    # A stuck-lit line: two pulses (T0+200, T0+60_200) and no dark at all.
    last = T0 + 60_200
    trace = run([LIT, OPEN, Heartbeat(), Dose(2), ("wait", 420_000), Dose(1)], HB,
                last + 400_000)
    assert not trace.at(last + RESYNC_LIT_US).anomaly
    latched = last + RESYNC_LIT_US + TICK_US
    st = trace.at(latched)
    assert st.anomaly and st.owed == 2 and st.unwitnessed == 0
    assert trace.series("light")[latched] == LightPattern.RED_FAST
    assert trace.series("light")[latched - TICK_US] == LightPattern.GREEN_SLOW
    sent = {t: m for t, o in zip(trace.times, trace.outs) for m in o.tx if isinstance(m, State)}
    assert sent[latched].witness_anomaly and not sent[latched].juicer_ready
    assert trace.answer_at(T0 + 420_300) == Nack(trace.seq_at[T0 + 420_300],
                                                 NackReason.JUICER_NOT_READY)
    assert len(rising_edges(trace.dose_mcu)) == 2


def test_not_ready_while_anomaly():
    # Lit throughout and armed, but latched: every Dose is refused.
    trace = run([LIT, OPEN, Heartbeat(), Dose(1), ("wait", 400_000), Dose(1),
                 ("wait", 500_000), Dose(1)], HB, T0 + 1_000_000)
    assert trace.at(T0 + 400_300).anomaly
    assert trace.tx_nacks == [NackReason.JUICER_NOT_READY] * 2


def test_anomaly_clears_only_at_a_new_open():
    t = T0 + 200 + RESYNC_LIT_US + TICK_US           # latched (one pulse, stuck lit)
    script = [LIT, OPEN, Heartbeat(), Dose(1), ("wait", 400_000),
              CLOSE, Dose(1), ("wait", 100_000), OPEN, Heartbeat(), Dose(1)]
    trace = run(script, HB, T0 + 900_000)
    close_t = T0 + 400_300
    assert trace.at(t).anomaly and trace.at(close_t).anomaly       # a close keeps it
    assert trace.answer_at(close_t + TICK_US).reason == NackReason.NOT_OPEN
    assert trace.at(close_t + 100_100).anomaly                     # still, closed
    assert trace.series("light")[close_t + 100_100] == LightPattern.AMBER_IDLE
    open_t = close_t + 100_200
    assert not trace.at(open_t).anomaly and trace.at(open_t).owed == 1
    # R106: the reopened session's Dose is refused while the lost pulse is
    # still owed (it was Acked before R106, and its pulse restarted the timer).
    assert trace.answer_at(open_t + 200) == Nack(trace.seq_at[open_t + 200],
                                                 NackReason.JUICER_NOT_READY)
    assert rising_edges(trace.dose_mcu) == [T0 + 200]
    # Rule 4 ran once for this quiet stretch, so the reopen is not undone
    # while the line stays lit. A new lit run restarts the timer (here after a
    # 50 ms dark, too short to explain anything), and with still no explaining
    # dark, 350.1 ms into it the anomaly latches again.
    assert not any(trace.at(t).anomaly for t in range(open_t, T0 + 900_000, TICK_US))
    lit_edge = T0 + 950_000
    relatch = lit_edge + RESYNC_LIT_US + TICK_US
    again = run(script, HB, relatch + 1_000, witness=dark(T0 + 900_000, 50_000))
    assert not any(again.at(t).anomaly for t in range(open_t, relatch, TICK_US))
    assert again.at(relatch).anomaly and again.at(relatch).owed == 1


def test_resync_timer_restarts_at_every_pulse():
    # Stuck lit. Pulses at T0+200 and T0+60_200, one Dose(2): 350 ms after
    # the first, nothing; 350 ms after the second, the anomaly. (Before R106
    # the second pulse was a second Dose(1) 300 ms later, Acked with one owed;
    # R106 refuses it, so the pulses are one reward's.)
    trace = run([LIT, OPEN, Heartbeat(), Dose(2)], HB, T0 + 500_000)
    assert rising_edges(trace.dose_mcu) == [T0 + 200, T0 + 60_200]
    assert not any(trace.at(t).anomaly for t in range(T0 + 200, T0 + 410_300, TICK_US))
    assert trace.at(T0 + 410_300).anomaly


def test_reset_with_doses_held_refuses_until_350_ms_lit_then_zeroes_quietly():
    # Review Focus 2. The bridge resets (t=0, its clock's 0) while the box
    # holds doses from the last run: the line is dark for 450 ms from the
    # reset, lit 50 ms, then dark for one 200 ms dose-shaped interval, and lit
    # from 700 ms. The host opens and doses all along. Refused until lit for more
    # than 350 ms with nothing sent; then the count is zeroed with no anomaly
    # and nothing added to unwitnessed, and doses are accepted.
    wit = [(0, True)] + dark(250_000, 200_000) + dark(500_000, 200_000)
    resync = 700_000 + RESYNC_LIT_US + TICK_US
    script = [OPEN, Heartbeat()]
    t = 200
    for at in (100_000, 240_000, 460_000, 760_000, 1_000_000, resync - TICK_US, resync):
        script += [("wait", at - t), Dose(1)]
        t = at + TICK_US
    trace = run(script, HB, resync + 1_000, witness=wit)
    assert trace.tx_nacks == [NackReason.JUICER_NOT_READY] * 6
    assert trace.answer_at(resync) == Ack(trace.seq_at[resync], resync)
    assert trace.at(resync - TICK_US).owed_unknown
    end = trace.at(resync)
    assert not end.owed_unknown and end.owed == 1       # the Dose just accepted
    assert (end.witnessed, end.unwitnessed, end.anomaly) == (0, 0, False)
    assert not any(st.anomaly or st.witnessed or st.unwitnessed for st in trace.bridge)


def test_open_while_dark_is_accepted_and_doses_start_60_ms_after_rearm():
    # Review Focus 3. Resynced at T0, then the box disarms (dark from T0+100)
    # and re-arms at 2 s. The open is Acked; Dose is JUICER_NOT_READY, with no
    # anomaly; the first Dose accepted is 60.1 ms after the lit edge.
    rearm = 2_000_000
    trace = run([LIT, ("wait", 200), OPEN, Heartbeat(), Dose(1), ("wait", rearm + 60_000
                 - (T0 + 500)), Dose(1), Dose(1)], HB, rearm + 100_000,
                witness=[(T0 + 100, True), (rearm, False)])
    assert trace.answer_at(T0 + 200) == Ack(trace.seq_at[T0 + 200], T0 + 200)
    assert trace.at(T0 + 200).session
    assert trace.tx_nacks == [NackReason.JUICER_NOT_READY] * 2
    assert trace.answer_at(rearm + 60_100) == Ack(trace.seq_at[rearm + 60_100], rearm + 60_100)
    assert not any(st.anomaly for st in trace.bridge)
    assert trace.at(rearm + 60_100).owed == 1


def test_new_revs_at_open_with_owed_switches_windows_and_resolves_by_rule_4():
    # Review Focus 4. A session at 2 revolutions sends one pulse (T0+200),
    # then closes and reopens at 1 before the box answers. The box goes dark
    # 600 ms: a dose at 2 (448.9 <= 600 < 800), a fault at 1 (>= 500). With
    # the new windows the held dose is a fault, so it explains itself: rule 4's
    # second case, unwitnessed 1, and no anomaly.
    edge = T0 + 1_000 + 600_000
    script = [LIT, Session(True, 2), Heartbeat(), Dose(1), CLOSE, Session(True, 1),
              Heartbeat()]
    wit = dark(T0 + 1_000, 600_000)
    trace = run(script, HB, edge + 400_000, witness=wit)
    assert trace.at(T0 + 500).revs == 1 and trace.at(T0 + 500).owed == 1
    assert trace.series("light")[T0 + 1_000 + T_FAULT_US[1]] == LightPattern.RED_FAST
    assert trace.at(edge + PROOF).witnessed == 0 and trace.at(edge + PROOF).owed_floor == 1
    end = trace.bridge[-1]
    assert (end.owed, end.witnessed, end.unwitnessed, end.anomaly) == (0, 0, 1, False)
    # The same dark at the old windows is a witnessed dose.
    same = run(script[:4], HB, edge + 400_000, witness=wit)
    end = same.bridge[-1]
    assert (end.owed, end.witnessed, end.unwitnessed, end.anomaly) == (0, 1, 0, False)


def test_close_keeps_owed_and_clears_queued():
    trace = run([LIT, OPEN, Heartbeat(), Dose(3), CLOSE, OPEN, Heartbeat()], HB, T0 + 1_000)
    assert trace.at(T0 + 200).owed == 1 and trace.at(T0 + 200).queued == 2
    closed = trace.at(T0 + 300)
    assert not closed.session and closed.queued == 0 and closed.owed == 1
    assert closed.revs == 1 and closed.last_send_us == T0 + 200
    assert trace.at(T0 + 500).owed == 1 and trace.at(T0 + 500).armed
    assert rising_edges(trace.dose_mcu) == [T0 + 200]


def _drive(s: BridgeState, t0: int, t1: int, darks=()) -> tuple[BridgeState, list[State]]:
    """Tick `s` from t0 to t1 (exclusive); the line is dark in each [a, b).
    Returns the state and every State sent."""
    sent = []
    for now in range(t0, t1, TICK_US):
        line_dark = any(a <= now < b for a, b in darks)
        s, o = tick(s, Inputs(now, None, line_dark))
        sent += [m for m in o.tx if isinstance(m, State)]
    return s, sent


def test_counters_reset_at_open():
    # Ruling E: an open zeroes witnessed, unwitnessed, last_witness_us and the
    # anomaly. The count, its floor, whether it is known, the decoder, revs
    # (until the open sets it) and the last send persist.
    lit = WitnessState(False, None, 0, False)
    base = replace(BridgeState.reset(), revs=2, wit=lit, owed=2, owed_unknown=False,
                   owed_floor=1, last_send_us=40, witnessed=7, unwitnessed=3,
                   last_witness_us=90, anomaly=True)
    for s in (base, replace(base, owed=0, owed_unknown=True, owed_floor=None)):
        quiet, _ = tick(s, Inputs(1_000, None))
        opened, _ = tick(s, Inputs(1_000, (1, Session(True, 3))))
        assert (opened.witnessed, opened.unwitnessed, opened.last_witness_us,
                opened.anomaly) == (0, 0, 0, False)
        assert opened.session and opened.revs == 3
        for name in ("owed", "owed_unknown", "owed_floor", "wit", "last_send_us"):
            assert getattr(opened, name) == getattr(quiet, name), name
        closed, _ = tick(replace(s, session=True), Inputs(1_000, (1, CLOSE)))
        for name in ("witnessed", "unwitnessed", "last_witness_us", "anomaly", "owed",
                     "owed_unknown", "owed_floor", "revs", "last_send_us"):
            assert getattr(closed, name) == getattr(quiet, name), name


def _open_on_a_counting_tick(witness, open_at: int, *, dose_at: int = T0 + 200) -> Trace:
    """Open (revs 1), arm, Dose(1) at `dose_at`, close one tick later with the
    pulse owed; the session reopens at `open_at`, the tick on which the
    witness changes the closed session's counters."""
    script = [LIT, OPEN, Heartbeat(), ("wait", dose_at - (T0 + 200)), Dose(1), CLOSE,
              ("wait", open_at - (dose_at + 2 * TICK_US)), OPEN]
    trace = run(script, until_us=open_at + 2 * TICK_US, witness=witness)
    assert trace.seq_at[open_at] and isinstance(trace.sent[trace.seq_at[open_at]], Session)
    return trace


def _counts(m: State) -> tuple:
    return (m.session, m.owed, m.witnessed, m.unwitnessed, m.witness_anomaly)


def test_an_open_on_the_proof_tick_reports_the_old_session_first():
    # Ruling N. Step 1 changes the closed session's counters on the tick an
    # open arrives; the open (step 5) then zeroes witnessed, unwitnessed,
    # last_witness_us and the anomaly. The State as it stood before the reset
    # goes out first, so the host sees the old session's last counts: the
    # tick's tx is [State(old), Ack(open), State(new)].
    # A dose: dark 200 ms from T0+100_000, lit edge L, proven at L + 35.1 ms.
    lit_edge = T0 + 300_000
    proof = lit_edge + PROOF
    trace = _open_on_a_counting_tick(dark(T0 + 100_000, 200_000), proof)
    tx = trace.outs[trace.times.index(proof)].tx
    assert [type(m) for m in tx] == [State, Ack, State]
    assert _counts(tx[0]) == (False, 0, 1, 0, False) and tx[0].last_witness_us == lit_edge
    assert _counts(tx[2]) == (True, 0, 0, 0, False) and tx[2].last_witness_us == 0
    check_host_accounting(trace)     # no count invisible to the host
    # A write-off: a 600 ms dark (>= T_fault: it explains the pulse), then the
    # resync 350.1 ms into the lit run moves owed 1 to unwitnessed.
    lit_edge = T0 + 700_000
    resync = lit_edge + RESYNC_LIT_US + TICK_US
    trace = _open_on_a_counting_tick(dark(T0 + 100_000, 600_000), resync)
    tx = trace.outs[trace.times.index(resync)].tx
    assert [type(m) for m in tx] == [State, Ack, State]
    assert _counts(tx[0]) == (False, 0, 0, 1, False)
    assert _counts(tx[2]) == (True, 0, 0, 0, False)
    check_host_accounting(trace)     # no count invisible to the host
    # An anomaly: lit throughout, so nothing explains the pulse; the resync
    # 350.1 ms after it latches the anomaly on the open's tick.
    resync = T0 + 200 + RESYNC_LIT_US + TICK_US
    trace = _open_on_a_counting_tick((), resync)
    tx = trace.outs[trace.times.index(resync)].tx
    assert [type(m) for m in tx] == [State, Ack, State]
    assert _counts(tx[0]) == (False, 1, 0, 0, True) and tx[0].light == LightPattern.AMBER_IDLE
    assert _counts(tx[2]) == (True, 1, 0, 0, False)
    # Control: an open on a quiet tick sends no extra State.
    trace = _open_on_a_counting_tick((), T0 + 100_000)
    tx = trace.outs[trace.times.index(T0 + 100_000)].tx
    assert [type(m) for m in tx] == [Ack, State]
    # Control: only what the open resets triggers it. The open at T0 is the
    # resync's tick, when juicer_ready turns true: that flag survives the
    # open and is in its State, so no extra State goes out.
    trace = run([LIT, OPEN])
    tx = trace.outs[trace.times.index(T0)].tx
    assert [type(m) for m in tx] == [Ack, State] and tx[1].juicer_ready


def test_unwitnessed_saturates_at_65535():
    # Review Focus 5. Lit since 0, three owed and explained (floor 3): the
    # resync at 350.1 ms adds 3 to 65534 and stops at 65535.
    s = replace(BridgeState.reset(), wit=WitnessState(False, None, 0, False), revs=1,
                owed=3, owed_unknown=False, owed_floor=3, unwitnessed=65534)
    s, sent = _drive(s, 0, T0 + TICK_US)
    assert s.owed == 0 and s.unwitnessed == 65535 and not s.anomaly
    assert sent[-1].unwitnessed == 65535 and sent[-1].owed == 0 and encode(sent[-1], 0)


def test_witnessed_counts_past_2_16_and_last_witness_us_past_the_u32_wrap():
    # Review Focus 5. 72 minutes after the reset, so the bridge's clock is
    # past 2^32 µs. One dose: dark B..B+200 ms.
    b = 2**32 + 1_000_000
    s = replace(BridgeState.reset(), wit=WitnessState(False, None, b - 500_000, False),
                revs=1, session=True, owed=2, owed_unknown=False, witnessed=0xFFFF)
    s, sent = _drive(s, b, b + 200_000 + PROOF + TICK_US, darks=[(b, b + 200_000)])
    assert s.witnessed == 0x10000 and s.owed == 1
    assert s.last_witness_us == b + 200_000 > 2**32
    st = sent[-1]
    assert st.witnessed == 0x10000 and st.last_witness_us == b + 200_000 and encode(st, 0)


def test_witnessed_saturates_at_2_32_minus_1():
    # u32 on the wire. Saturating is the safe choice: a wrap would read as a
    # session's doses starting over. Unreachable in practice (a dose every
    # 200 ms for 27 years), but the C core must not wrap either.
    s = replace(BridgeState.reset(), wit=WitnessState(False, None, 0, False), revs=1,
                owed=2, owed_unknown=False, witnessed=0xFFFF_FFFF)
    s, _ = _drive(s, 100_000, 300_000 + PROOF + TICK_US, darks=[(100_000, 300_000)])
    assert s.witnessed == 0xFFFF_FFFF and s.owed == 1 and s.last_witness_us == 300_000


def test_state_goes_out_on_each_witnessed_dose():
    wit = dark(T0 + 300, 200_000) + dark(T0 + 250_300, 200_000)
    trace = run([LIT, OPEN, Heartbeat(), Dose(2)], HB, T0 + 600_000, witness=wit)
    for edge, n in ((T0 + 200_300, 1), (T0 + 450_300, 2)):
        o = trace.outs[trace.times.index(edge + PROOF)]
        [st] = [m for m in o.tx if isinstance(m, State)]
        assert st.witnessed == n and st.last_witness_us == edge


def test_a_dose_shaped_dark_with_owed_0_counts_nothing_and_explains():
    # Nothing owed: a 200 ms dark after more than 35 ms lit is not ours, so it
    # is not a dose. It explains (the floor is 0), and the resync after it
    # clears the floor.
    edge = T0 + 200_100
    trace = run([LIT, OPEN, Heartbeat()], HB, edge + 400_000,
                witness=dark(T0 + 100, 200_000))
    st = trace.at(edge + PROOF)
    assert (st.owed, st.witnessed, st.owed_floor, st.last_witness_us) == (0, 0, 0, 0)
    assert trace.at(edge + PROOF - TICK_US).owed_floor is None
    end = trace.bridge[-1]
    assert end.owed_floor is None and (end.unwitnessed, end.anomaly) == (0, False)


def test_witness_fault_uses_the_sessions_t_fault_and_1_45_s_before_any_revs():
    for revs, limit in ((None, WITNESS_FAULT_US), (1, T_FAULT_US[1]), (4, T_FAULT_US[4])):
        script = [] if revs is None else [Session(True, revs)]
        trace = run(script, until_us=1_600_000, witness=[(100_000, True)])
        flags = {t: st.witness_fault for t, st in trace.states}
        last_before = max(t for t in flags if t < 100_000 + limit)
        assert flags[last_before] is False and flags[100_000 + limit] is True


def test_invariants_hold_on_every_tick_with_a_juicer():
    # The invariants Task 4 asserts on every vector tick: owed in 0..15,
    # queued + owed <= 15, witnessed never falls inside a session, and every
    # Ack to a Dose goes out through the readiness gate. R106 adds: nothing
    # owed or queued just before each Ack, and never more than the last
    # reward's k between them.
    trace = run(_fuzz_script(7), HB, juicer=Juicer())
    check_invariants(trace)
    dose_acks = [m for m in trace.answers
                 if isinstance(m, Ack) and isinstance(trace.sent.get(m.seq), Dose)]
    assert len(dose_acks) > 20
    assert max(st.witnessed for st in trace.bridge) > 0


def test_r106_invariants_hold_against_a_box_that_starts_late():
    # The Juicer above goes dark 50 ms after a request, before the line has
    # been lit 60 ms, so it never offers the bridge a "ready" with a dose
    # owed. This one waits 150 ms before each dose, as a stalled start does
    # (lit up to ~195 ms with a dose commanded, fibre draft §9 rule 2): ready
    # with doses owed is common, and each such Dose must be refused.
    trace = run(_fuzz_script(8), HB, juicer=Juicer(gap_us=150_000))
    check_invariants(trace)
    dose_acks = [m for m in trace.answers
                 if isinstance(m, Ack) and isinstance(trace.sent.get(m.seq), Dose)]
    assert len(dose_acks) > 10
    refused_owed = [t for t, s, o in zip(trace.times, trace.bridge, trace.outs)
                    for m in o.tx if isinstance(m, Nack)
                    and m.reason == NackReason.JUICER_NOT_READY
                    and lit_for(s.wit, t) > READY_LIT_US and (s.owed or s.queued)
                    and not s.anomaly]
    assert len(refused_owed) > 5        # the R106 refusal itself is exercised
    assert max(st.witnessed for st in trace.bridge) > 0


def _fuzz_script(seed: int) -> list:
    rng = random.Random(seed)
    # The boxes dose at one revolution, so every open says 1.
    msgs = [OPEN, CLOSE, Heartbeat(), Dose(1), Dose(3), Dose(15), Code(5), Hello()]
    script = [LIT]
    for _ in range(400):
        script.append(rng.choice(msgs))
        script.append(("wait", rng.choice([0, 1_000, 30_000, 70_000, 300_000])))
    return script


def check_host_accounting(trace: Trace) -> None:
    """Ruling N: no counter change is invisible to the host. The host's view,
    from the State stream alone: the counts of each session it has closed
    (witnessed + unwitnessed, as last reported before the open's Ack), plus
    the open session's, plus owed. Each pulse sent adds 1 to owed; a dose
    witnessed moves 1 from owed to witnessed; a write-off moves owed to
    unwitnessed. So after every tick, that sum less the pulses sent is
    constant, from the first State after a reset. Saturated counters break
    the sum, so the check stops at one."""
    opens = {seq for seq, m in trace.sent.items() if isinstance(m, Session) and m.open}
    base, mcu_was, high_was = None, None, False
    closed = wu = owed = sends = 0
    for t, mcu, o in zip(trace.times, trace.mcu, trace.outs):
        if mcu_was is not None and mcu < mcu_was:      # an MCU reset: start over
            base, closed, wu, owed, sends = None, 0, 0, 0, 0
        mcu_was = mcu
        sends += o.dose_mcu and not high_was
        high_was = o.dose_mcu
        for m in o.tx:
            if isinstance(m, Ack) and m.seq in opens and trace.seq_at.get(t) == m.seq:
                closed, wu = closed + wu, 0
            elif isinstance(m, State):
                if m.unwitnessed == 0xFFFF or m.witnessed == 0xFFFF_FFFF:
                    return
                wu, owed = m.witnessed + m.unwitnessed, m.owed
                if base is None:
                    base = closed + wu + owed - sends
        if base is not None:
            assert closed + wu + owed - sends == base, (t, closed, wu, owed, sends, base)


def check_invariants(trace: Trace) -> None:
    check_host_accounting(trace)
    dose_seqs = {seq for seq, m in trace.sent.items() if isinstance(m, Dose)}
    prev, mcu_was, last_k = None, None, 0
    for t, mcu, s, o in zip(trace.times, trace.mcu, trace.bridge, trace.outs):
        if mcu_was is not None and mcu < mcu_was:       # an MCU reset
            last_k = 0
        mcu_was = mcu
        assert 0 <= s.owed <= DOSE_QUEUE, t
        assert s.queued + s.owed <= DOSE_QUEUE, t
        if prev is not None and prev.session and s.session:
            assert s.witnessed >= prev.witnessed, t
        for m in o.tx:
            if isinstance(m, Ack) and m.seq in dose_seqs:
                # The gate, as it stood when step 5 answered: the witness and
                # the count are final after step 1, so the tick's end shows them.
                assert (lit_for(s.wit, mcu) > READY_LIT_US and not s.owed_unknown
                        and not s.anomaly), t
                # R106: nothing owed and nothing queued just before the Ack.
                # Step 6 only moves a pulse from queued to owed, so the tick
                # ends with exactly this Dose's k between them.
                last_k = trace.sent[m.seq].k
                assert s.queued + s.owed == last_k, (t, s.queued, s.owed, last_k)
        # R78's bound, made true by R106: what can be in the box, or on its
        # way, is at most the last reward's k.
        assert s.queued + s.owed <= last_k, (t, s.queued, s.owed, last_k)
        prev = s
