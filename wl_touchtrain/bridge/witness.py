"""The witness decoder: wl-juicer's witness line to dark intervals.

Lit means armed and idle; dark means a dose, a fault, disarmed, or off. This
module turns one sample per tick into dark intervals and classifies each one
(fibre draft 3.1 and 9, rules 1-3). Pure: plain ints, no floats, no I/O, so
the C core mirrors it directly.

State machine, per tick (`dark` is the filtered level):
  dark, line dark, lit run open  -> lit run ended back into dark. If it was
        > GLITCH_LIT_MAX_US the interval ended at its lit edge (event, and a
        new interval starts now); otherwise it is a glitch (`glitched`).
  dark, line lit, no run open    -> the lit run starts (`lit_start_us`).
  dark, line lit, run open       -> once now - lit_start > GLITCH_LIT_MAX_US
        the interval ended at `lit_start_us`: emit its event, go lit.
  lit,  line dark                -> a new dark interval starts now;
        `prev_lit_long` records whether the lit run just ended was > 35 ms.

reset() starts a dark interval at the reset time. If the line is lit at reset,
the first lit run closes it as one zero-length Event("dark_other", t, t), on
the tick that proves the run longer than 35 ms. Task 3 relies on this.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

GLITCH_LIT_MAX_US = 35_000
READY_LIT_US = 60_000
RESYNC_LIT_US = 350_000
MIN_DOSE_US = {1: 152_600, 2: 448_900, 3: 745_200, 4: 1_041_500}
T_FAULT_US = {1: 500_000, 2: 800_000, 3: 1_100_000, 4: 1_400_000}
# wl-juicer's own bound on its largest legal T_fault plus 50 ms (wl-juicer
# spec 2.2.1): 4 revolutions at its 300 ms fallback (ruling R13). The fault
# threshold while no revs is known.
WITNESS_FAULT_US = 1_450_000

_MIN_ANY_DOSE_US = min(MIN_DOSE_US.values())


@dataclass(frozen=True)
class WitnessState:
    dark: bool                       # the filtered level
    dark_start_us: int | None        # start of the current dark interval
    lit_start_us: int | None         # start of the current raw lit run
    prev_lit_long: bool              # the lit run before this dark was > 35 ms
    glitched: bool = False           # a lit run <= 35 ms ended back into dark
                                     # inside the current dark interval

    @staticmethod
    def reset(now_us: int) -> "WitnessState":
        return WitnessState(True, now_us, None, False, False)


@dataclass(frozen=True)
class Event:
    kind: Literal["dose", "dark_explains", "dark_other"]
    start_us: int
    end_us: int


def _classify(w: WitnessState, end_us: int, revs: int | None) -> Event:
    start = w.dark_start_us
    length = end_us - start
    if revs is None:
        kind = "dark_explains" if length >= _MIN_ANY_DOSE_US else "dark_other"
    elif (w.prev_lit_long and not w.glitched
          and MIN_DOSE_US[revs] <= length < T_FAULT_US[revs]):
        kind = "dose"
    elif length >= MIN_DOSE_US[revs]:
        kind = "dark_explains"
    else:
        kind = "dark_other"
    return Event(kind, start, end_us)


def step(w: WitnessState, now_us: int, line_dark: bool,
         revs: int | None) -> tuple[WitnessState, Event | None]:
    if w.dark:
        if line_dark:
            if w.lit_start_us is None:
                return w, None
            if now_us - w.lit_start_us > GLITCH_LIT_MAX_US:
                # a long lit run ended and the line is dark again before the
                # sampler saw it exceed the limit: the interval ended at its lit edge
                ev = _classify(w, w.lit_start_us, revs)
                return WitnessState(True, now_us, None, True, False), ev
            return replace(w, lit_start_us=None, glitched=True), None
        if w.lit_start_us is None:
            return replace(w, lit_start_us=now_us), None
        if now_us - w.lit_start_us > GLITCH_LIT_MAX_US:
            ev = _classify(w, w.lit_start_us, revs)
            return WitnessState(False, None, w.lit_start_us, False, False), ev
        return w, None
    if line_dark:
        long = now_us - w.lit_start_us > GLITCH_LIT_MAX_US
        return WitnessState(True, now_us, None, long, False), None
    return w, None


def lit_for(w: WitnessState, now_us: int) -> int:
    """The current raw lit run, 0 while there is none (a lit glitch inside a
    dark interval reads as lit while it lasts)."""
    return 0 if w.lit_start_us is None else now_us - w.lit_start_us


def dark_for(w: WitnessState, now_us: int) -> int:
    """The current dark interval's length, across glitches. 0 only once the
    interval has ended, so a lit glitch does not reset fault timing."""
    return now_us - w.dark_start_us if w.dark else 0


def fault(w: WitnessState, now_us: int, revs: int | None) -> bool:
    """True when the dark has lasted the fault time, measured up to the open
    lit edge while a lit run is pending (so a dark that turns out to be a dose
    just under T_fault never reads as a fault in the proving window). Counts
    across glitches; a dark that reached T_fault stays a fault through a
    pending lit run."""
    limit = WITNESS_FAULT_US if revs is None else T_FAULT_US[revs]
    if not w.dark:
        return False
    end = now_us if w.lit_start_us is None else w.lit_start_us
    return end - w.dark_start_us >= limit
