"""Protocol 4's counting of the fast pump's light (wl_xarcade/bridge/witness.py), by its design's table."""

import pytest

from wl_xarcade.bridge.witness import Light, minimum_dark, step

MS = 1000


def edges(*lengths, start=0, lit=True):
    """The rises that are certain, of a line that is lit, dark, lit ... for these times in ms."""
    w, out, t = Light.reset(start), [], start
    for i, ms in enumerate(lengths):
        for _ in range(round(ms * 10)):
            w, ev = step(w, t, dark=lit is (i % 2 == 1))
            if ev is not None:
                out.append(ev)
            t += 100
    return w, out


def test_a_rise_is_certain_after_18_ms_and_carries_the_dark_and_the_light_before():
    w, got = edges(100, 37.5, 22.5, 40, 17.9, 5)
    assert [(e.dark_us, e.lit_before_us, e.rise_us) for e in got if e.kind == "rise"][1:] == [(37_500, 100_000, 137_500)]
    assert [e.kind for e in got] == ["rise", "rise", "short light"]


def test_a_short_light_belongs_to_the_dark():
    _, got = edges(100, 20, 10, 20, 30)
    assert [(e.kind, e.dark_us) for e in got][1:] == [("short light", 0), ("rise", 50_000)]


def test_at_the_reset_the_line_counts_as_dark():
    _, got = edges(30)
    assert [(e.kind, e.dark_us, e.rise_us) for e in got] == [("rise", 0, 0)]


@pytest.mark.parametrize("lit_before, after_rise, rest, least", [
    (22_500, False, False, 30), (30_000, False, False, 30), (30_100, False, False, 60), (25_000, True, False, 55),
    (40_000, True, False, 60), (22_500, False, True, 70), (200_000, True, True, 70)])
def test_the_highest_minimum_holds(lit_before, after_rise, rest, least):
    assert minimum_dark(lit_before, sent_after_rise=after_rise, after_rest=rest) == least * MS
