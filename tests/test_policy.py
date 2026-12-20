"""The bridge policy tick against the interface note §3–§5 (binding) and the
plan's Review Focus. `run` feeds one host frame per 100 µs tick and records
every output."""

from __future__ import annotations

import random
from dataclasses import dataclass

from wl_touchtrain.bridge.policy import (
    DOSE_HIGH_US, DOSE_LOW_MIN_US, DOSE_QUEUE, HEARTBEAT_TIMEOUT_US,
    RECORDER_TIMEOUT_US, TICK_US, WITNESS_FAULT_US, BridgeState, Inputs,
    Outputs, tick,
)
from wl_touchtrain.bridge.protocol import (
    T_DOSE, T_SESSION, Ack, Code, DecodeError, Dose, Heartbeat, Hello,
    HelloAck, LightPattern, Nack, NackReason, Scale, Session, State,
)

ANSWERS = (Ack, Nack, HelloAck)


@dataclass
class Trace:
    times: list[int]
    outs: list[Outputs]
    seq_at: dict[int, int]          # tick time -> seq of the host frame sent then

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
        drdy_every_us=None, witness=(), state=None) -> Trace:
    """Script items, one per tick from t=0: a Msg (sent with the next seq), a
    DecodeError (a malformed frame as the decoder reports it),
    ("wait", us), or ("reset",), an MCU reset, which takes a tick: the state
    returns to BridgeState.reset() and the MCU's clock restarts at 0. Periodic heartbeats go at every multiple of the period,
    on the next tick no script item holds. `witness` is [(t, level)].
    The recorder's barcode edge arrives every `barcode_every_us` from t=0."""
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
    times, outs, seq_at = [], [], {}
    seq = 0
    level = False
    witness = dict(witness)
    t_reset = 0
    for now in range(0, end, TICK_US):
        level = witness.get(now, level)
        item = rx_at.get(now)
        rx = None
        if isinstance(item, tuple) and item[0] == "reset":
            s, t_reset, item = BridgeState.reset(), now, None
        if isinstance(item, DecodeError):
            rx = item
        elif item is not None:
            seq += 1
            seq_at[now] = seq
            rx = (seq, item)
        inp = Inputs(now - t_reset, rx, level,
                     barcode_every_us is not None and now % barcode_every_us == 0,
                     drdy_every_us is not None and now % drdy_every_us == 0)
        s, o = tick(s, inp)
        times.append(now)
        outs.append(o)
    return Trace(times, outs, seq_at)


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
    trace = run([Session(True), Heartbeat(), Dose(3)], heartbeats_every_us=250_000,
                until_us=400_000)
    assert pulse_widths_us(trace.dose_mcu) == [DOSE_HIGH_US] * 3
    assert min(low_gaps_us(trace.dose_mcu)) >= DOSE_LOW_MIN_US
    assert all(trace.dose_oe[t] for t in rising_edges(trace.dose_mcu))
    assert trace.answers[:3] == [Ack(1, 0), Ack(2, 100), Ack(3, 200)]


def test_burst_truncated_at_heartbeat_loss():             # Review Focus 1
    trace = run([Session(True), Heartbeat(), Dose(15)], heartbeats_every_us=None,
                until_us=2_000_000)
    # The brief's t_loss = 1 s assumes the heartbeat at t=0; it went at t=100.
    t_loss = 100 + HEARTBEAT_TIMEOUT_US
    mcu, oe = trace.dose_mcu, trace.dose_oe
    assert all(t < t_loss for t in rising_edges(mcu))
    assert not any(oe[t] for t in range(t_loss, 2_000_000, TICK_US))
    assert not any(mcu[t] for t in range(t_loss, 2_000_000, TICK_US))


def test_fresh_open_required_after_loss():
    trace = run([Session(True), Heartbeat(), ("wait", 1_100_000), Heartbeat(), Dose(1)])
    assert trace.last_answer == Nack(4, NackReason.NOT_ARMED)
    assert not any(trace.dose_mcu.values())


def test_queue_full_nacks_without_dropping_queued():
    trace = run([Session(True), Heartbeat(), Dose(15), Dose(1)], heartbeats_every_us=250_000,
                until_us=1_200_000)
    assert trace.tx_nacks == [NackReason.QUEUE_FULL]
    assert len(rising_edges(trace.dose_mcu)) == 15


def test_back_to_back_codes_respect_min_period():         # Review Focus 3
    trace = run([Session(True), Code(1), Code(2)])
    assert trace.code_words_handed == [1, 2]
    # µs (ruling R5): strobe is True on each tick a word is handed, at most
    # one word per 100 µs tick; the PIO owns the finer timing.
    strobes = [t for t, v in trace.strobe.items() if v]
    assert strobes == [100, 200] and strobes[1] - strobes[0] >= 10


def test_adc_starts_on_open_and_stops_on_close():
    trace = run([Session(True), ("wait", 10_000), Session(False)])
    assert trace.adc_run_rises == 1 and trace.last.adc_run is False


def test_adc_restart_refused_while_open():                # Review Focus 5
    trace = run([Session(True), Session(True)])
    assert trace.last_answer == Nack(2, NackReason.BAD_ARG) and trace.adc_run_rises == 1


# --- Answers (note §3) --------------------------------------------------------

def test_hello_is_answered_by_helloack_alone():
    trace = run([Hello()])
    assert trace.answers == [HelloAck(2, 0, 1)]
    s = BridgeState.reset(fw=0x00010203, board_rev=7)
    _, o = tick(s, Inputs(0, (5, Hello())))
    assert [m for m in o.tx if isinstance(m, ANSWERS)] == [HelloAck(2, 0x00010203, 7)]


def test_every_seq_bearing_frame_gets_exactly_one_answer_with_its_seq():
    script = [Hello(), Session(False), Heartbeat(), Code(9), Dose(2), Session(True),
              Heartbeat(), Dose(2), Session(True), Code(10), Session(False), Session(False)]
    trace = run(script)
    acks = [(m.seq if not isinstance(m, HelloAck) else 1) for m in trace.answers]
    assert sorted(acks) == list(range(1, len(script) + 1))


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
    trace = run([Session(True), Heartbeat(), *junk], heartbeats_every_us=250_000,
                until_us=300_000)
    assert trace.dose_oe[200]
    assert not any(trace.dose_mcu.values()) and trace.code_words_handed == []


# --- Dose (note §4) -----------------------------------------------------------

def test_dose_before_first_heartbeat_after_open_is_not_armed():
    trace = run([Heartbeat(), Session(True), Dose(1)])
    assert trace.last_answer == Nack(3, NackReason.NOT_ARMED)


def test_enable_rises_on_the_first_heartbeat_after_the_open():
    trace = run([Session(True), ("wait", 5_000), Heartbeat()])
    assert rising_edges(trace.dose_oe) == [5_100]


def test_queue_counts_the_pulse_in_progress():
    # Dose(15) starts a pulse in its own tick: 14 waiting + 1 HIGH = 15.
    # Once that pulse falls, one slot frees. (The first 50 ms after reset
    # count as LOW, so the script starts there.)
    trace = run([("wait", DOSE_LOW_MIN_US), Session(True), Heartbeat(), Dose(15), Dose(1),
                 ("wait", DOSE_HIGH_US), Dose(2), Dose(1)], heartbeats_every_us=250_000,
                until_us=1_200_000)
    assert trace.tx_nacks == [NackReason.QUEUE_FULL, NackReason.QUEUE_FULL]
    assert len(rising_edges(trace.dose_mcu)) == DOSE_QUEUE + 1


def test_pulse_in_progress_completes_at_heartbeat_loss_and_the_rest_discarded():
    # Ruling R24: a started pulse always runs its full 10 ms. Heartbeats until
    # 250 ms, so the deadline is 1.25 s. Dose(15) at 525 ms puts its 13th rise
    # at 525 + 12 * 60 = 1245 ms: HIGH at loss. A Dose mid-drain is refused.
    trace = run([Session(True), Heartbeat(), ("wait", 249_800), Heartbeat(),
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
    trace = run([("wait", DOSE_LOW_MIN_US), Session(True), Heartbeat(), Dose(5),
                 ("wait", 4_700), Session(False)], heartbeats_every_us=250_000,
                until_us=500_000)
    mcu, oe = trace.dose_mcu, trace.dose_oe
    assert rising_edges(mcu) == [50_200]
    assert falling_edges(mcu) == [50_200 + DOSE_HIGH_US]
    assert falling_edges(oe) == [50_200 + DOSE_HIGH_US]
    assert not any(oe[t] for t in range(60_200, 500_000, TICK_US))
    assert not trace.adc_run[55_000]


def test_next_pulse_after_a_close_still_waits_50ms_low():
    trace = run([("wait", DOSE_LOW_MIN_US), Session(True), Heartbeat(), Dose(1),
                 ("wait", 1_000), Session(False), Session(True), Heartbeat(), Dose(1)],
                heartbeats_every_us=250_000, until_us=200_000)
    rises, falls = rising_edges(trace.dose_mcu), falling_edges(trace.dose_mcu)
    assert falls[0] == 60_200 and rises[1] == falls[0] + DOSE_LOW_MIN_US


def test_every_completed_pulse_is_exactly_10ms_without_a_reset():
    # Ruling R24. Each cycle opens, arms, doses, then interrupts the burst at
    # a random instant, by a close or by heartbeat silence.
    rng = random.Random(4)
    script = []
    for _ in range(30):
        script += [Heartbeat(), Session(False), Session(True), Heartbeat(),
                   Dose(rng.randrange(1, 16)), ("wait", rng.randrange(0, 300_000, 100))]
        if rng.random() < 0.5:
            script.append(Session(False))
        else:
            script.append(("wait", 1_000_000))       # heartbeat loss
        script.append(("wait", rng.choice([0, 3_000, 60_000])))
    trace = run(script)
    widths = pulse_widths_us(trace.dose_mcu)
    assert len(widths) > 30 and set(widths) == {DOSE_HIGH_US}
    assert min(low_gaps_us(trace.dose_mcu)) >= DOSE_LOW_MIN_US
    for o in trace.outs:
        assert not (o.dose_mcu and not o.dose_oe)


def test_first_pulse_after_reset_waits_50ms_low():
    trace = run([Session(True), Heartbeat(), Dose(1)], heartbeats_every_us=250_000,
                until_us=100_000)
    assert rising_edges(trace.dose_mcu) == [DOSE_LOW_MIN_US]


def test_open_with_no_heartbeat_for_1s_latches_the_loss():
    trace = run([Session(True), ("wait", 1_100_000), Heartbeat(), Dose(1)])
    assert trace.last_answer.reason == NackReason.NOT_ARMED


def test_rearm_by_close_then_open():
    # The host's heartbeats resume before it closes and reopens (note §5:
    # they run whenever the port is open).
    trace = run([Session(True), Heartbeat(), ("wait", 1_100_000), Heartbeat(), Session(False),
                 Session(True), Heartbeat(), Dose(1)], until_us=1_200_000)
    assert trace.last_answer == Ack(7, 1_100_600)
    assert len(rising_edges(trace.dose_mcu)) == 1


def test_reopen_while_heartbeat_silent_latches_the_loss_at_once():
    # Review fix A: the loss check runs from the last heartbeat, so an open
    # made while hb_ok is false is lost on its next tick; a heartbeat after
    # that does not arm it.
    trace = run([Session(True), Heartbeat(), ("wait", 1_100_000), Session(False),
                 Session(True), Heartbeat(), Dose(1)], until_us=1_200_000)
    assert trace.last_answer == Nack(6, NackReason.NOT_ARMED)
    assert rising_edges(trace.dose_mcu) == []


def test_dose_line_never_high_without_the_enable():
    rng = random.Random(3)
    msgs = [Session(True), Session(False), Heartbeat(), Dose(3), Dose(15), Code(5), Hello()]
    script = []
    for _ in range(300):
        script.append(rng.choice(msgs))
        script.append(("wait", rng.choice([0, 1_000, 30_000, 300_000])))
    trace = run(script)
    for o in trace.outs:
        assert not (o.dose_mcu and not o.dose_oe)
    assert pulse_widths_us(trace.dose_mcu) and max(pulse_widths_us(trace.dose_mcu)) <= DOSE_HIGH_US
    assert min(low_gaps_us(trace.dose_mcu)) >= DOSE_LOW_MIN_US


# --- ADC and scale index (note §7) --------------------------------------------

def test_scale_index_counts_drdy_from_zero_at_each_open():
    trace = run([Session(True), ("wait", 5_000), Session(False), ("wait", 5_000),
                 Session(True), ("wait", 3_000)], drdy_every_us=1_000)
    assert trace.scale_indices == [0, 1, 2, 3, 4, 0, 1, 2]


def test_drdy_in_the_open_tick_is_not_sample_zero():
    trace = run([Session(True)], drdy_every_us=TICK_US, until_us=500)
    assert [o.scale_index for o in trace.outs] == [None, 0, 1, 2, 3]


def test_adc_keeps_running_through_heartbeat_loss():
    trace = run([Session(True), Heartbeat()], until_us=1_500_000, drdy_every_us=100_000)
    assert trace.last.adc_run and trace.scale_indices == list(range(14))


def test_refused_second_open_does_not_restart_the_index():
    trace = run([Session(True), ("wait", 2_000), Session(True), ("wait", 2_000)],
                drdy_every_us=1_000)
    assert trace.scale_indices == [0, 1, 2, 3]


# --- MCU reset (Review Focus 4) -----------------------------------------------

def test_mcu_reset_mid_pulse_leaves_line_low_closed_and_index_restarts():
    trace = run([("wait", DOSE_LOW_MIN_US), Session(True), Heartbeat(), Dose(5),
                 ("wait", 3_000), ("reset",), Hello(), Dose(1), Session(True), Heartbeat(),
                 Dose(1), ("wait", 60_000)],
                heartbeats_every_us=250_000, drdy_every_us=1_000)
    t_reset = 53_300
    assert trace.dose_mcu[t_reset - TICK_US] and trace.dose_oe[t_reset - TICK_US]
    assert not trace.dose_mcu[t_reset] and not trace.dose_oe[t_reset]
    assert not trace.adc_run[t_reset]
    answers = [m for t, o in zip(trace.times, trace.outs) if t >= t_reset for m in o.tx
               if isinstance(m, ANSWERS)]
    assert answers[:2] == [HelloAck(2, 0, 1), Nack(5, NackReason.NOT_OPEN)]
    assert answers[2] == Ack(6, 300)                       # the MCU clock restarted
    after = [o.scale_index for t, o in zip(trace.times, trace.outs)
             if t > t_reset + 200 and o.scale_index is not None]
    assert after[0] == 0
    mcu = trace.dose_mcu
    assert [t for t in rising_edges(mcu) if t > t_reset] == [t_reset + DOSE_LOW_MIN_US]


# --- Status and light (note §2 flags, §5) -------------------------------------

def test_state_is_sent_on_the_first_tick_on_change_and_at_1hz():
    trace = run([], until_us=2_500_000, barcode_every_us=None)
    ts = [t for t, _ in trace.states]
    assert ts == [0, 1_000_000, 2_000_000]
    first = trace.states[0][1]
    assert first == State(False, False, False, False, False, False, False,
                     LightPattern.RED_FAST, 0, 0, 0, 0)


def test_state_reports_flags_and_light():
    trace = run([Session(True), Heartbeat()], heartbeats_every_us=250_000, until_us=1_000)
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
    live = run([Session(True), Heartbeat()], heartbeats_every_us=250_000,
               until_us=2_000_000, witness=[(100_000, True)])
    lights = live.series("light")
    assert lights[100_000 + WITNESS_FAULT_US - TICK_US] == LightPattern.GREEN_SLOW
    assert lights[100_000 + WITNESS_FAULT_US] == LightPattern.RED_FAST


def test_light_disarmed_session_stays_red_until_closed():
    trace = run([Session(True), Heartbeat(), ("wait", 1_100_000), Heartbeat(),
                 ("wait", 250_000), Heartbeat(), Session(False)])
    lights = trace.series("light")
    assert lights[1_100_200] == LightPattern.RED_FAST     # heartbeats back, still disarmed
    assert trace.last.light == LightPattern.AMBER_IDLE


def test_light_is_never_off():
    trace = run([Session(True), Heartbeat(), Dose(3), Session(False)], until_us=3_000_000,
                witness=[(0, True), (2_000_000, False)])
    assert LightPattern.OFF not in trace.series("light").values()


def test_tick_is_pure():
    s = BridgeState.reset()
    inp = Inputs(0, (1, Session(True)), False, True, False)
    assert tick(s, inp) == tick(s, inp)
    assert s == BridgeState.reset()


def test_heartbeat_gap_before_the_first_arm_latches_the_loss():
    # Review fix A: the loss check on an open session runs from the last
    # heartbeat, so it latches exactly when hb_ok goes false. A Heartbeat at
    # 0, the open at 0.9 s, silence until 1.5 s: the 1.5 s heartbeat must
    # not arm, and the Dose after it is NOT_ARMED.
    trace = run([Heartbeat(), ("wait", 899_900), Session(True), ("wait", 599_900),
                 Heartbeat(), Dose(1), Session(False), Session(True), Heartbeat()],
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
    # process B takes the port at 52 ms; heartbeats never stop for 1 s (B starts its
    # own at once), so no loss latches. B follows the note: Hello, then an open.
    trace = run([Session(True), Heartbeat(), Dose(5), ("wait", 51_700),
                 Hello(), Session(True)], heartbeats_every_us=250_000, until_us=500_000)
    st = _state_before(trace, 52_000)
    assert st.session and st.armed                      # A's session, armed
    assert trace.dose_mcu[52_000]                       # A's pulse is HIGH as B arrives
    assert _answer_at(trace, 52_000) == HelloAck(2, 0, 1)
    assert _answer_at(trace, 52_100) == Nack(trace.seq_at[52_100], NackReason.BAD_ARG)
    # Left alone, the rest of A's queue runs under B: all five pulses rise.
    assert len(rising_edges(trace.dose_mcu)) == 5


def test_a_restart_that_never_opens_inherits_the_armed_session_and_its_queue():
    # The hazard the rule closes: B heartbeats (as it must from the port's open) and
    # never sends an open, so A's session is B's. A Dose from B is Acked on top of
    # A's queue.
    trace = run([Session(True), Heartbeat(), Dose(5), ("wait", 51_700),
                 Hello(), Heartbeat(), Dose(1)], until_us=500_000)
    assert _answer_at(trace, 52_200) == Ack(trace.seq_at[52_200], 52_200)
    assert len(rising_edges(trace.dose_mcu)) == 6


def test_close_first_on_a_reopened_port_discards_the_old_queue_and_open_arms():
    # B follows the r4 rule: Hello, close (always Acked), open, heartbeat. A's
    # pulse in progress completes (R24); A's four queued pulses never start; B's
    # own Dose(1) is the only pulse after it.
    trace = run([Session(True), Heartbeat(), Dose(5), ("wait", 51_700),
                 Hello(), Session(False), Session(True), Heartbeat(), Dose(1)],
                heartbeats_every_us=250_000, until_us=500_000)
    assert _answer_at(trace, 52_100) == Ack(trace.seq_at[52_100], 52_100)     # close
    assert _answer_at(trace, 52_200) == Ack(trace.seq_at[52_200], 52_200)     # open
    assert _answer_at(trace, 52_400) == Ack(trace.seq_at[52_400], 52_400)     # B's Dose
    assert rising_edges(trace.dose_mcu) == [DOSE_LOW_MIN_US, 60_000 + DOSE_LOW_MIN_US]
    assert pulse_widths_us(trace.dose_mcu) == [DOSE_HIGH_US, DOSE_HIGH_US]
    st = _state_before(trace, 52_500)
    assert st.session and st.armed


def test_a_restart_after_a_heartbeat_loss_finds_the_session_open_and_disarmed():
    # A dies; B takes the port 1.5 s later. A's session is still open, disarmed by
    # the loss (§4). B's open is Nack(BAD_ARG), which the note classes as a fault
    # unless B closed first; the close, the open and a heartbeat arm it.
    trace = run([Session(True), Heartbeat(), ("wait", 1_500_000), Hello(), Heartbeat(),
                 Session(True), Session(False), Session(True), Heartbeat(), Dose(1)],
                until_us=1_700_000)
    st = _state_before(trace, 1_500_400)
    assert st.session and not st.armed and st.light == LightPattern.RED_FAST
    assert _answer_at(trace, 1_500_400) == Nack(trace.seq_at[1_500_400], NackReason.BAD_ARG)
    assert _answer_at(trace, 1_500_500) == Ack(trace.seq_at[1_500_500], 1_500_500)
    assert _answer_at(trace, 1_500_800) == Ack(trace.seq_at[1_500_800], 1_500_800)
    assert len(rising_edges(trace.dose_mcu)) == 1
