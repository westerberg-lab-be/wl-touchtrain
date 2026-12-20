"""The witness decoder (fibre draft 3.1 and 9, rules 1-3)."""
from __future__ import annotations

from wl_touchtrain.bridge.witness import (
    GLITCH_LIT_MAX_US, MIN_DOSE_US, T_FAULT_US, WITNESS_FAULT_US, Event,
    WitnessState, dark_for, fault, lit_for, step,
)

TICK = 100


def run(levels, revs, start_dark=True):
    """Drive step() at 100 us. levels: (dark?, duration_us). Returns events.

    The empty interval a reset leaves when the first level is lit is dropped.
    """
    w = WitnessState.reset(0)
    now = 0
    events = []
    for dark, dur in levels:
        for _ in range(dur // TICK):
            w, ev = step(w, now, dark, revs)
            if ev is not None and ev.end_us != ev.start_us:
                events.append(ev)
            now += TICK
    return events


LIT, DARK = False, True


def test_a_dose_at_one_rev_is_a_dose():
    evs = run([(LIT, 100_000), (DARK, 200_000), (LIT, 100_000)], 1)
    assert [e.kind for e in evs] == ["dose"]
    assert evs[0].end_us - evs[0].start_us == 200_000


def test_dark_just_under_min_dose_is_other_and_at_min_dose_is_a_dose():
    lo = run([(LIT, 100_000), (DARK, 152_500), (LIT, 100_000)], 1)
    hi = run([(LIT, 100_000), (DARK, 152_600), (LIT, 100_000)], 1)
    assert [e.kind for e in lo] == ["dark_other"]
    assert [e.kind for e in hi] == ["dose"]


def test_dark_at_t_fault_explains_and_just_under_is_a_dose():
    under = run([(LIT, 100_000), (DARK, 499_900), (LIT, 100_000)], 1)
    at = run([(LIT, 100_000), (DARK, 500_000), (LIT, 100_000)], 1)
    assert [e.kind for e in under] == ["dose"]
    assert [e.kind for e in at] == ["dark_explains"]


def test_a_35_ms_lit_pulse_does_not_end_the_dark_and_35_1_does():
    one = run([(LIT, 100_000), (DARK, 100_000), (LIT, 35_000), (DARK, 100_000),
               (LIT, 100_000)], 1)
    assert len(one) == 1
    assert one[0].end_us - one[0].start_us == 235_000
    two = run([(LIT, 100_000), (DARK, 100_000), (LIT, 35_100), (DARK, 100_000),
               (LIT, 100_000)], 1)
    assert [e.kind for e in two] == ["dark_other", "dark_other"]
    assert two[0].end_us - two[0].start_us == 100_000


def test_announcement_frame_inside_dark_is_one_dark_interval():
    pulses = []
    for _ in range(3):
        pulses += [(DARK, 200_000), (LIT, 20_000)]
    levels = [(LIT, 100_000)] + pulses + [(DARK, 240_000), (LIT, 100_000)]
    evs = run(levels, 1)
    assert [e.kind for e in evs] == ["dark_explains"]
    assert evs[0].end_us - evs[0].start_us == 900_000


def test_a_dose_shaped_dark_with_a_short_lit_pulse_inside_is_not_a_dose():
    evs = run([(LIT, 100_000), (DARK, 100_000), (LIT, 20_000), (DARK, 100_000),
               (LIT, 100_000)], 1)
    assert [e.kind for e in evs] == ["dark_explains"]
    assert evs[0].end_us - evs[0].start_us == 220_000
    # contrast: a 35.1 ms pulse ends the dark, so two short darks
    evs = run([(LIT, 100_000), (DARK, 100_000), (LIT, 35_100), (DARK, 100_000),
               (LIT, 100_000)], 1)
    assert [e.kind for e in evs] == ["dark_other", "dark_other"]


def test_a_glitched_dark_below_min_dose_is_other_and_flag_resets():
    w = WitnessState.reset(0)
    now = 0
    seq = [(LIT, 100_000), (DARK, 30_000), (LIT, 20_000), (DARK, 30_000)]
    for dark, dur in seq:
        for _ in range(dur // TICK):
            w, _ = step(w, now, dark, 1)
            now += TICK
    assert w.glitched
    for _ in range(1000):
        w, ev = step(w, now, LIT, 1)
        now += TICK
        if ev:
            assert ev.kind == "dark_other"
    for _ in range(10):
        w, _ = step(w, now, DARK, 1)
        now += TICK
    assert w.dark and not w.glitched


def test_a_dark_not_preceded_by_long_lit_is_not_a_dose():
    evs = run([(DARK, 200_000), (LIT, 100_000)], 1)
    assert [e.kind for e in evs] == ["dark_explains"]


def test_a_lit_run_of_35_ms_before_the_dark_is_not_long():
    # lit exactly 35 ms between two darks merges them; a lit run just over
    # 35 ms before a dark makes prev_lit_long true
    evs = run([(DARK, 100_000), (LIT, 35_100), (DARK, 200_000), (LIT, 100_000)], 1)
    assert [e.kind for e in evs] == ["dark_other", "dose"]


def test_with_revs_none_nothing_is_a_dose():
    evs = run([(LIT, 100_000), (DARK, 200_000), (LIT, 100_000)], None)
    assert [e.kind for e in evs] == ["dark_explains"]
    short = run([(LIT, 100_000), (DARK, 152_500), (LIT, 100_000)], None)
    assert [e.kind for e in short] == ["dark_other"]
    edge = run([(LIT, 100_000), (DARK, 152_600), (LIT, 100_000)], None)
    assert [e.kind for e in edge] == ["dark_explains"]


def _feed(w, now, levels, revs):
    for dark, dur in levels:
        for _ in range(dur // TICK):
            w, _ = step(w, now, dark, revs)
            now += TICK
    return w, now


def test_fault_reads_across_glitches_at_the_session_preset():
    w, now = _feed(WitnessState.reset(0), 0, [(LIT, 100_000)], 1)
    w, now = _feed(w, now, [(DARK, 300_000), (LIT, 20_000)], 1)
    # mid-glitch the interval has not ended: dark_for is not reset
    assert dark_for(w, now) == 320_000
    assert not fault(w, now, 1)
    w, now = _feed(w, now, [(DARK, 179_900)], 1)
    assert dark_for(w, now) == 499_900 and not fault(w, now, 1)
    assert fault(w, now + TICK, 1)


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
    (t, ev), = out
    assert t == 1000 + GLITCH_LIT_MAX_US + TICK
    assert ev == Event("dark_other", 0, 1000)
    assert MIN_DOSE_US[1] > 0
