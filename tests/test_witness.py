"""The witness decoder (fibre draft 3.1 and 9, rules 1-3)."""
from __future__ import annotations

from wl_touchtrain.bridge.witness import (
    GLITCH_LIT_MAX_US, MIN_DOSE_US, T_FAULT_US, WITNESS_FAULT_US, Event,
    WitnessState, dark_for, fault, lit_for, step,
)

TICK = 100
LIT, DARK = False, True
# reset() opens a dark interval at 0; a line lit from the first tick closes it
# as one zero-length dark_other (see the reset-while-lit test).
Z = Event("dark_other", 0, 0)


def run(levels, revs):
    """Drive step() at 100 us. levels: (dark?, duration_us). Returns all events."""
    w = WitnessState.reset(0)
    now = 0
    events = []
    for dark, dur in levels:
        for _ in range(dur // TICK):
            w, ev = step(w, now, dark, revs)
            if ev is not None:
                events.append(ev)
            now += TICK
    return events


def _feed(w, now, levels, revs):
    for dark, dur in levels:
        for _ in range(dur // TICK):
            w, _ = step(w, now, dark, revs)
            now += TICK
    return w, now


def _dose_run(dark_us, revs=1):
    return run([(LIT, 100_000), (DARK, dark_us), (LIT, 100_000)], revs)


def test_a_dose_at_one_rev_is_a_dose():
    assert _dose_run(200_000) == [Z, Event("dose", 100_000, 300_000)]


def test_dark_just_under_min_dose_is_other_and_at_min_dose_is_a_dose():
    assert _dose_run(152_500) == [Z, Event("dark_other", 100_000, 252_500)]
    assert _dose_run(152_600) == [Z, Event("dose", 100_000, 252_600)]


def test_dark_at_t_fault_explains_and_just_under_is_a_dose():
    assert _dose_run(499_900) == [Z, Event("dose", 100_000, 599_900)]
    assert _dose_run(500_000) == [Z, Event("dark_explains", 100_000, 600_000)]


def test_revs_4_boundaries():
    lo, hi = MIN_DOSE_US[4], T_FAULT_US[4]
    assert _dose_run(lo - 100, 4) == [Z, Event("dark_other", 100_000, 100_000 + lo - 100)]
    assert _dose_run(lo, 4) == [Z, Event("dose", 100_000, 100_000 + lo)]
    assert _dose_run(hi - 100, 4) == [Z, Event("dose", 100_000, 100_000 + hi - 100)]
    assert _dose_run(hi, 4) == [Z, Event("dark_explains", 100_000, 100_000 + hi)]


def test_a_35_ms_lit_pulse_does_not_end_the_dark_and_35_1_does():
    one = run([(LIT, 100_000), (DARK, 100_000), (LIT, 35_000), (DARK, 100_000),
               (LIT, 100_000)], 1)
    assert one == [Z, Event("dark_explains", 100_000, 335_000)]
    two = run([(LIT, 100_000), (DARK, 100_000), (LIT, 35_100), (DARK, 100_000),
               (LIT, 100_000)], 1)
    assert two == [Z, Event("dark_other", 100_000, 200_000),
                   Event("dark_other", 235_100, 335_100)]


def test_announcement_frame_inside_dark_is_one_dark_interval():
    pulses = []
    for _ in range(3):
        pulses += [(DARK, 200_000), (LIT, 20_000)]
    levels = [(LIT, 100_000)] + pulses + [(DARK, 240_000), (LIT, 100_000)]
    assert run(levels, 1) == [Z, Event("dark_explains", 100_000, 1_000_000)]


def test_a_dose_shaped_dark_with_a_short_lit_pulse_inside_is_not_a_dose():
    evs = run([(LIT, 100_000), (DARK, 100_000), (LIT, 20_000), (DARK, 100_000),
               (LIT, 100_000)], 1)
    assert evs == [Z, Event("dark_explains", 100_000, 320_000)]
    # contrast: a 35.1 ms pulse ends the dark, so two short darks
    evs = run([(LIT, 100_000), (DARK, 100_000), (LIT, 35_100), (DARK, 100_000),
               (LIT, 100_000)], 1)
    assert evs == [Z, Event("dark_other", 100_000, 200_000),
                   Event("dark_other", 235_100, 335_100)]


def test_a_glitched_dark_below_min_dose_is_other_and_flag_resets():
    w, now = _feed(WitnessState.reset(0), 0,
                   [(LIT, 100_000), (DARK, 30_000), (LIT, 20_000), (DARK, 30_000)], 1)
    assert w.glitched and w.dark_start_us == 100_000
    evs = []
    for _ in range(1000):
        w, ev = step(w, now, LIT, 1)
        now += TICK
        if ev:
            evs.append(ev)
    assert evs == [Event("dark_other", 100_000, 180_000)]
    w, now = _feed(w, now, [(DARK, 1000)], 1)
    assert w.dark and not w.glitched and w.dark_start_us == now - 1000


def test_a_dark_not_preceded_by_long_lit_is_not_a_dose():
    # first dark after reset: reset-time dark, never a dose
    assert run([(DARK, 200_000), (LIT, 100_000)], 1) == [
        Event("dark_explains", 0, 200_000)]


def test_a_lit_run_of_35_ms_before_the_dark_is_not_long():
    # lit 35.0 ms between two darks merges them into one glitched interval
    evs = run([(DARK, 100_000), (LIT, 35_000), (DARK, 200_000), (LIT, 100_000)], 1)
    assert evs == [Event("dark_explains", 0, 335_000)]
    # lit 35.1 ms ends the first dark; the lit run is long, so the next
    # 200 ms dark is a dose
    evs = run([(DARK, 100_000), (LIT, 35_100), (DARK, 200_000), (LIT, 100_000)], 1)
    assert evs == [Event("dark_other", 0, 100_000), Event("dose", 135_100, 335_100)]


def test_with_revs_none_nothing_is_a_dose():
    assert _dose_run(200_000, None) == [Z, Event("dark_explains", 100_000, 300_000)]
    assert _dose_run(152_500, None) == [Z, Event("dark_other", 100_000, 252_500)]
    assert _dose_run(152_600, None) == [Z, Event("dark_explains", 100_000, 252_600)]


def test_reset_while_lit_emits_one_zero_length_dark_other_at_the_proving_tick():
    w = WitnessState.reset(0)
    out = []
    for t in range(0, 40_000, TICK):
        w, ev = step(w, t, LIT, 1)
        if ev:
            out.append((t, ev))
    assert out == [(35_100, Event("dark_other", 0, 0))]


def test_fault_reads_across_glitches_at_the_session_preset():
    w, now = _feed(WitnessState.reset(0), 0, [(LIT, 100_000)], 1)
    w, now = _feed(w, now, [(DARK, 300_000), (LIT, 20_000)], 1)
    # mid-glitch the interval has not ended: dark_for is not reset
    assert dark_for(w, now) == 320_000
    assert not fault(w, now, 1)
    w, now = _feed(w, now, [(DARK, 179_900)], 1)
    assert dark_for(w, now) == 499_900 and not fault(w, now, 1)
    assert fault(w, now + TICK, 1)


def test_fault_is_not_shown_during_the_proving_window_of_a_dose_ending_just_under_t_fault():
    for dark_us, faulty in ((499_900, False), (500_000, True)):
        w, now = _feed(WitnessState.reset(0), 0, [(LIT, 100_000), (DARK, dark_us)], 1)
        seen = []
        for _ in range(360):                       # lit 36 ms: proves the run
            w, ev = step(w, now, LIT, 1)
            seen.append(fault(w, now, 1))
            now += TICK
            if ev:
                break
        assert ev is not None
        assert ev.kind == ("dark_explains" if faulty else "dose")
        # the last sample is the proving tick: the interval has ended, no fault
        assert seen[-1] is False
        assert all(seen[:-1]) if faulty else not any(seen[:-1])


def test_fault_holds_through_a_pending_lit_run_once_dark_reached_t_fault():
    w, now = _feed(WitnessState.reset(0), 0, [(DARK, 500_000)], 1)
    assert fault(w, now, 1)
    w, now = _feed(w, now, [(LIT, 10_000)], 1)
    assert w.lit_start_us is not None and fault(w, now, 1)


def test_fault_uses_1_45_s_without_revs():
    w = WitnessState.reset(0)
    assert not fault(w, WITNESS_FAULT_US - 1, None)
    assert fault(w, WITNESS_FAULT_US, None)
    assert fault(w, T_FAULT_US[1], 1)
    assert not fault(w, T_FAULT_US[1] - 1, 1)


def test_lit_for_and_dark_for_report_run_lengths():
    w = WitnessState.reset(0)
    now = 0
    for _ in range(10):
        w, _ = step(w, now, DARK, 1)
        now += TICK
    assert dark_for(w, now) == 1000 and lit_for(w, now) == 0
    # a lit glitch: lit_for is the raw run, dark_for keeps counting
    t0 = now
    for _ in range(200):
        w, _ = step(w, now, LIT, 1)
        now += TICK
    assert lit_for(w, now) == 20_000
    assert dark_for(w, now) == now
    # dark_for is 0 only once the interval has ended
    for _ in range(200):
        w, _ = step(w, now, LIT, 1)
        now += TICK
    assert dark_for(w, now) == 0
    assert lit_for(w, now) == now - t0


def test_event_is_emitted_on_the_tick_that_proves_the_run_long():
    w = WitnessState.reset(0)
    w, _ = step(w, 0, DARK, 1)
    out = []
    for t in range(1000, 1000 + 400 * TICK, TICK):
        w, ev = step(w, t, LIT, 1)
        if ev:
            out.append((t, ev))
    assert out == [(1000 + GLITCH_LIT_MAX_US + TICK, Event("dark_other", 0, 1000))]


def _irregular_times(total):
    t, out, i = 0, [], 0
    while t < total:
        out.append(t)
        t += 50 if i % 2 == 0 else 333
        i += 1
    return out


def _run_irregular(pulse_us):
    # lit [0,100k), dark [100k,200k), lit pulse, dark 100 ms, lit tail
    edges = (100_000, 200_000, 200_000 + pulse_us, 300_000 + pulse_us)
    times = _irregular_times(edges[3] + 100_000)

    def dark_at(t):
        return edges[0] <= t < edges[1] or edges[2] <= t < edges[3]

    w, evs = WitnessState.reset(0), []
    for t in times:
        w, ev = step(w, t, dark_at(t), 1)
        if ev:
            evs.append(ev)
    first = lambda pred: next(t for t in times if pred(t))  # noqa: E731
    return evs, first, edges


def test_irregular_ticks_around_the_35_ms_boundary():
    # sampled run = first dark sample after the pulse - first lit sample in it
    evs, first, e = _run_irregular(34_000)
    lit0 = first(lambda t: t >= e[1])
    dark1 = first(lambda t: t >= e[2])
    assert dark1 - lit0 <= GLITCH_LIT_MAX_US
    assert evs[1:] == [Event("dark_explains", first(lambda t: t >= e[0]),
                             first(lambda t: t >= e[3]))]
    evs, first, e = _run_irregular(36_000)
    lit0 = first(lambda t: t >= e[1])
    dark1 = first(lambda t: t >= e[2])
    assert dark1 - lit0 > GLITCH_LIT_MAX_US
    assert evs[1:] == [Event("dark_other", first(lambda t: t >= e[0]), lit0),
                       Event("dark_other", dark1, first(lambda t: t >= e[3]))]
