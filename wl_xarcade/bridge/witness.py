"""The fast pump's light, as rises that are certain (protocol 4; docs/superpowers/specs/2026-12-24-protocol-4-fast-pump-design.md).

The light goes dark while a dose is given and comes back when the shaft has made its quarter turn. This module turns one sample per tick
into rises, each with the dark before it and the light before that. Whether a rise is a dose of ours is policy.py's. Pure: plain ints, no
floats, no I/O, so the C core mirrors it directly.

A rise is certain once the light has lasted LIT_US. A shorter light belongs to the dark it is in, and is told as `short light`.

Every time here is wl-xreward's, from paper. They are to be measured on the first real board before any animal uses it.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

LIT_US = 18_000                     # a rise is certain after so much light; the next pulse follows then
DARK_MIN_US = 30_000
DARK_MIN_LATE_US = 55_000           # our pulse was sent after the last rise
DARK_MIN_LONG_LIT_US = 60_000       # the light before lasted more than LONG_LIT_US
LONG_LIT_US = 30_000
DARK_MIN_REST_US = 70_000           # the first dose after the pump's rest
DARK_MAX_US = 300_000
FAULT_DARK_US = 500_000             # never a dose
REST_AFTER = 16                     # doses since the motor last stood still for 45 ms
STILL_MAYBE_US, STILL_SURE_US = 35_000, 50_000      # from a rise to our next pulse: it may have stood still, it has


@dataclass(frozen=True)
class Light:
    dark: bool                      # no light is certain
    since_us: int                   # since when it is dark, or lit
    lit_before_us: int              # how long the light before this dark lasted
    rise_us: int | None             # dark: the light that is not certain yet began here

    @classmethod
    def reset(cls, now_us: int) -> Light:
        """A reset knows nothing of the time before it: dark from now, after no light."""
        return cls(True, now_us, 0, None)


@dataclass(frozen=True)
class Edge:
    kind: Literal["rise", "short light"]
    dark_us: int = 0
    lit_before_us: int = 0
    dark_from_us: int = 0
    rise_us: int = 0


def step(w: Light, now_us: int, dark: bool) -> tuple[Light, Edge | None]:
    if not w.dark:
        return (Light(True, now_us, now_us - w.since_us, None), None) if dark else (w, None)
    if dark:
        return (w, None) if w.rise_us is None else (replace(w, rise_us=None), Edge("short light"))
    if w.rise_us is None:
        w = replace(w, rise_us=now_us)
    if now_us - w.rise_us < LIT_US:
        return w, None
    return Light(False, w.rise_us, 0, None), Edge("rise", w.rise_us - w.since_us, w.lit_before_us, w.since_us, w.rise_us)


def lit_for(w: Light, now_us: int) -> int:
    """How long the light has been on, 0 while it is not certain."""
    return 0 if w.dark else now_us - w.since_us


def dark_for(w: Light, now_us: int) -> int:
    """How long it has been dark, to where a light that is not certain began."""
    return (now_us if w.rise_us is None else w.rise_us) - w.since_us if w.dark else 0


def minimum_dark(lit_before_us: int, *, sent_after_rise: bool, after_rest: bool) -> int:
    """The shortest dark that can be a dose, for what the board knows of it."""
    least = DARK_MIN_US
    if sent_after_rise:
        least = DARK_MIN_LATE_US
    if lit_before_us > LONG_LIT_US:
        least = max(least, DARK_MIN_LONG_LIT_US)
    if after_rest:
        least = max(least, DARK_MIN_REST_US)
    return least
