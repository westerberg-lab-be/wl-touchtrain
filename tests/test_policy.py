"""The bridge policy tick against the interface note §3–§5 (binding) and the
plan's Review Focus. `run` feeds one host frame per 100 µs tick and records
every output."""

from __future__ import annotations

import random
from dataclasses import dataclass, field, replace

from wl_xarcade.bridge.fast_pump import FastPump
from wl_xarcade.bridge.policy import (
    AFTER_RESET_US, DOSE_HIGH_US, DOSE_LOW_MIN_US, HEARTBEAT_TIMEOUT_US, RECORDER_TIMEOUT_US, TICK_US,
    BridgeState, Inputs, Outputs, tick,
)
from wl_xarcade.bridge.protocol import (
    T_DOSE, T_SESSION, Ack, ClearAnomaly, Code, DecodeError, Dose, Heartbeat, Hello, HelloAck, LightPattern,
    Nack, NackReason, Reward, RewardEnd, Scale, Session, State, Stop,
)
from wl_xarcade.bridge.witness import FAULT_DARK_US

ANSWERS = (Ack, Nack, HelloAck)


# The light is on from t=0, so T0 is the first tick at which a fresh bridge accepts a Dose.
T0 = AFTER_RESET_US
LIT = ("wait", T0)
OPEN, CLOSE = Session(True), Session(False)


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
        drdy_every_us=None, witness=(), state=None, pump: FastPump | None = None) -> Trace:
    """Script items, one per tick from t=0: a Msg (sent with the next seq), a
    DecodeError (a malformed frame as the decoder reports it),
    ("wait", us), or ("reset",), an MCU reset, which takes a tick: the state
    returns to BridgeState.reset() and the MCU's clock restarts at 0. Periodic heartbeats go at every multiple of the period,
    on the next tick no script item holds. `witness` is [(t, level)].
    The recorder's barcode edge arrives every `barcode_every_us` from t=0.
    With a `pump`, the light is the pump's, driven by the dose line."""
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
        level = not pump.step(now, mcu_was) if pump else witness.get(now, level)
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
    assert s.session is False and s.armed is False and s.unsent == 0


def test_dose_refused_when_closed():
    trace = run([Dose(1, 1)])
    assert trace.last_answer == Nack(seq=1, reason=NackReason.NOT_OPEN)
    assert not any(trace.dose_mcu.values())


def test_fresh_open_required_after_loss():
    trace = run([OPEN, Heartbeat(), ("wait", 1_100_000), Heartbeat(), Dose(1, 1)])
    assert trace.last_answer == Nack(4, NackReason.NOT_ARMED)
    assert not any(trace.dose_mcu.values())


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

def test_hello_has_one_answer():
    trace = run([Hello()])
    assert trace.answers == [HelloAck(4, 0, 1, 137, 275, 0)]
    s = BridgeState.reset(fw=0x00010203, board_rev=7, boot=9)
    _, o = tick(s, Inputs(0, (5, Hello())))
    assert [m for m in o.tx if isinstance(m, ANSWERS)] == [HelloAck(4, 0x00010203, 7, 137, 275, 9)]


def test_every_seq_bearing_frame_gets_exactly_one_answer_with_its_seq():
    # Protocol 2: the opens carry a valid revs, and LIT lets the open
    # session's Dose be accepted, so every answer kind below occurs.
    script = [LIT, Hello(), CLOSE, Heartbeat(), Code(9), Dose(1, 2), OPEN,
              Heartbeat(), Dose(1, 2), OPEN, Code(10), CLOSE, CLOSE]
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
                       LightPattern.OFF, 0, 0, 0, 0, 0),
                 Scale(0, 0, 0, 0), HelloAck(1, 0, 0, 0, 0, 0), Nack(1, NackReason.BAD_ARG)])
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
    trace = run([Heartbeat(), OPEN, Dose(1, 1)])
    assert trace.last_answer == Nack(3, NackReason.NOT_ARMED)


def test_enable_rises_on_the_first_heartbeat_after_the_open():
    trace = run([OPEN, ("wait", 5_000), Heartbeat()])
    assert rising_edges(trace.dose_oe) == [5_100]


def test_close_completes_a_pulse_in_progress_and_discards_the_queue():
    trace = run([LIT, OPEN, Heartbeat(), Dose(1, 5),
                 ("wait", 4_700), CLOSE], heartbeats_every_us=250_000,
                until_us=T0 + 450_000)
    mcu, oe = trace.dose_mcu, trace.dose_oe
    assert rising_edges(mcu) == [T0 + 200]
    assert falling_edges(mcu) == [T0 + 200 + DOSE_HIGH_US]
    assert falling_edges(oe) == [T0 + 200 + DOSE_HIGH_US]
    assert not any(oe[t] for t in range(T0 + 10_200, T0 + 450_000, TICK_US))
    assert not trace.adc_run[T0 + 5_000]


def test_open_with_no_heartbeat_for_1s_latches_the_loss():
    trace = run([OPEN, ("wait", 1_100_000), Heartbeat(), Dose(1, 1)])
    assert trace.last_answer.reason == NackReason.NOT_ARMED


def test_rearm_by_close_then_open():
    # The host's heartbeats resume before it closes and reopens (note §5:
    # they run whenever the port is open).
    trace = run([OPEN, Heartbeat(), ("wait", 1_100_000), Heartbeat(), CLOSE,
                 OPEN, Heartbeat(), Dose(1, 1)], until_us=1_200_000)
    assert trace.last_answer == Ack(7, 1_100_600)
    assert len(rising_edges(trace.dose_mcu)) == 1


def test_reopen_while_heartbeat_silent_latches_the_loss_at_once():
    # Review fix A: the loss check runs from the last heartbeat, so an open
    # made while hb_ok is false is lost on its next tick; a heartbeat after
    # that does not arm it.
    trace = run([OPEN, Heartbeat(), ("wait", 1_100_000), CLOSE,
                 OPEN, Heartbeat(), Dose(1, 1)], until_us=1_200_000)
    assert trace.last_answer == Nack(6, NackReason.NOT_ARMED)
    assert rising_edges(trace.dose_mcu) == []


def test_the_dose_line_whatever_the_host_does():
    """R24: never HIGH without the enable, every pulse 10 ms whole, 50 ms LOW between them, also across closes."""
    rng = random.Random(3)
    script = [LIT]
    for n in range(1, 240):
        script += [rng.choice([OPEN, OPEN, CLOSE, Stop(), Code(5), Hello(), ClearAnomaly(n)]), Heartbeat(),
                   Dose(n, rng.choice([1, 2, 5, 40])), ("wait", rng.choice([0, 1_000, 5_000, 30_000, 300_000, 1_100_000]))]
    trace = run(script, pump=FastPump(3))
    assert all(o.dose_oe or not o.dose_mcu for o in trace.outs)
    widths = pulse_widths_us(trace.dose_mcu)
    assert len(widths) > 60 and set(widths) == {DOSE_HIGH_US}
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

# --- Status and light (note §2 flags, §5) -------------------------------------

def test_state_reports_flags_and_light():
    trace = run([OPEN, Heartbeat()], heartbeats_every_us=250_000, until_us=1_000)
    assert trace.states[-1][1] == State(True, True, True, True, False, False, False,
                                      LightPattern.GREEN_SLOW, 0, 0, 0, 0, 0)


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


def test_light_disarmed_session_stays_red_until_closed():
    trace = run([OPEN, Heartbeat(), ("wait", 1_100_000), Heartbeat(),
                 ("wait", 250_000), Heartbeat(), CLOSE])
    lights = trace.series("light")
    assert lights[1_100_200] == LightPattern.RED_FAST     # heartbeats back, still disarmed
    assert trace.last.light == LightPattern.AMBER_IDLE


def test_light_is_never_off():
    trace = run([OPEN, Heartbeat(), Dose(1, 3), CLOSE], until_us=3_000_000,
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
                 Heartbeat(), Dose(1, 1), CLOSE, OPEN, Heartbeat()],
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
# Since protocol 3 a closing of the port ends the session (Inputs.port_closed, ruling
# R112; tests/test_protocol_3.py). These tests are of a restart whose closing did not
# show, such as a driver that keeps DTR up: the new process finds whatever session the
# last one left. The note's host rule:
# after HelloAck, and before the first Session(open=True) on a newly opened port,
# send Session(open=False), which is always Acked. wl_xarcade/bench.py's
# _open_session is the reference host and does exactly that.

def _answer_at(trace: Trace, t: int):
    [answer] = [m for m in trace.outs[trace.times.index(t)].tx if isinstance(m, ANSWERS)]
    return answer


def _state_before(trace: Trace, t: int) -> State:
    return [st for ts, st in trace.states if ts < t][-1]


def test_a_restart_after_a_heartbeat_loss_finds_the_session_open_and_disarmed():
    # A dies; B takes the port 1.5 s later. A's session is still open, disarmed by
    # the loss (§4). B's open is Nack(BAD_ARG), which the note classes as a fault
    # unless B closed first; the close, the open and a heartbeat arm it.
    trace = run([OPEN, Heartbeat(), ("wait", 1_500_000), Hello(), Heartbeat(),
                 OPEN, CLOSE, OPEN, Heartbeat(), Dose(1, 1)],
                until_us=1_700_000)
    st = _state_before(trace, 1_500_400)
    assert st.session and not st.armed and st.light == LightPattern.RED_FAST
    assert _answer_at(trace, 1_500_400) == Nack(trace.seq_at[1_500_400], NackReason.BAD_ARG)
    assert _answer_at(trace, 1_500_500) == Ack(trace.seq_at[1_500_500], 1_500_500)
    assert _answer_at(trace, 1_500_800) == Ack(trace.seq_at[1_500_800], 1_500_800)
    assert len(rising_edges(trace.dose_mcu)) == 1


def test_the_reset_counts_as_the_dose_lines_last_fall():
    s = replace(BridgeState.reset(), session=True, armed=True, last_hb_us=0, reward=1, asked=1, unsent=1)
    rises, high = [], False
    for now in range(0, 60_000, TICK_US):
        s, o = tick(s, Inputs(now))
        rises += [now] if o.dose_mcu and not high else []
        high = o.dose_mcu
    assert rises == [DOSE_LOW_MIN_US]


def test_a_reset_during_a_pulse_leaves_the_line_low_and_everything_closed():
    trace = run([LIT, OPEN, Heartbeat(), Dose(1, 5), ("wait", 3_000), ("reset",), Hello(), Dose(1, 1), OPEN, Heartbeat(),
                 Dose(1, 1), ("wait", T0 - 700), Dose(1, 1), Dose(1, 1), ("wait", 5_000)], drdy_every_us=1_000,
                heartbeats_every_us=250_000)
    t = T0 + 3_300
    assert trace.dose_mcu[t - TICK_US] and not (trace.dose_mcu[t] or trace.dose_oe[t] or trace.adc_run[t])
    got = [trace.answer_at(t + us) for us in (200, 300, 500, T0 - 100, T0)]
    assert [getattr(m, "reason", None) for m in got] == [
        NackReason.NOT_OPEN, None, NackReason.JUICER_NOT_READY, NackReason.JUICER_NOT_READY, None]
    assert got[1].t_mcu_us == 300                       # the board's clock began again
    assert next(i for u, i in ((u, o.scale_index) for u, o in zip(trace.times, trace.outs)) if u > t and i is not None) == 0


def test_state_goes_out_first_on_change_and_at_1_hz():
    trace = run([], until_us=2_700_000, barcode_every_us=None)
    assert [t for t, _ in trace.states] == [0, T0, T0 + 1_000_000, T0 + 2_000_000]
    first = trace.states[0][1]
    assert first == State(False, False, False, False, False, False, False, LightPattern.RED_FAST, 0, 0, 0, 0, 0)
    assert trace.states[1][1] == replace(first, juicer_ready=True)


def test_a_long_dark_is_red_only_in_a_session():
    idle = run([Heartbeat()], heartbeats_every_us=250_000, until_us=900_000, witness=[(0, True)])
    assert idle.last.light == LightPattern.AMBER_IDLE and idle.states[-1][1].witness_fault
    live = run([OPEN, Heartbeat()], heartbeats_every_us=250_000, until_us=900_000, witness=[(100_000, True)])
    lights = live.series("light")
    assert lights[100_000 + FAULT_DARK_US - TICK_US] == LightPattern.GREEN_SLOW
    assert lights[100_000 + FAULT_DARK_US] == LightPattern.RED_FAST


def test_a_restart_that_the_port_did_not_show_still_ends_the_old_reward():
    """The new process sends Hello, close, open. The old reward's first pulse stays whole, its others are never sent."""
    trace = run([LIT, OPEN, Heartbeat(), Dose(1, 5), ("wait", 1_700), Hello(), CLOSE, OPEN, Heartbeat(), Dose(2, 1),
                 ("wait", 400_000), Dose(2, 1)], heartbeats_every_us=250_000, until_us=T0 + 700_000, pump=FastPump(1))
    b = T0 + 2_000
    assert trace.dose_mcu[b + 100] and trace.answer_at(b + 400).reason == NackReason.BUSY
    results = [m for m in trace.tx if isinstance(m, Reward) and m.reward]
    assert [(m.reward, m.end, m.sent, m.confirmed) for m in results] == [
        (1, RewardEnd.CLOSED, 1, 1), (2, RewardEnd.DONE, 1, 1)]


def test_the_counts_go_out_before_an_open_resets_them_and_stop_at_their_ends():
    s = replace(BridgeState.reset(), witnessed=0xFFFF_FFFF, unwitnessed=0xFFFF, last_witness_us=1 << 40)
    s, out = tick(s, Inputs(0, (1, OPEN)))
    before, ack, after = out.tx
    assert (before.witnessed, before.unwitnessed, before.last_witness_us) == (0xFFFF_FFFF, 0xFFFF, 1 << 40)
    assert isinstance(ack, Ack) and (after.witnessed, after.unwitnessed, after.last_witness_us) == (0, 0, 0)
    s = replace(s, witnessed=0xFFFF_FFFF, unwitnessed=0xFFFE, reward=1, asked=5, sent=2, sends=(0, 100), armed=True)
    assert tick(s, Inputs(300_100))[0].unwitnessed == 0xFFFF
