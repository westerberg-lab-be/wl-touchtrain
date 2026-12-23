import random

import pytest

from analyse import fit_clock, latency_ms, percentile


def synth_pings(offset_us, drift_ppm, jitter_us, n, spikes=0):
    rng = random.Random(1)
    out = []
    for i in range(n):
        pico = 1_000_000 + i * 400_000
        host = offset_us + pico * (1 + drift_ppm * 1e-6)
        before, after = 100 + rng.random() * jitter_us, 100 + rng.random() * jitter_us
        if i < spikes:
            after += 20_000
        out.append(dict(t_send_host_ns=round((host - before) * 1000), t_pico_us=pico,
                        t_recv_host_ns=round((host + after) * 1000)))
    return out


def test_fit_recovers_known_offset_and_drift():
    slope, intercept, resid_p99 = fit_clock(synth_pings(offset_us=12_345, drift_ppm=40, jitter_us=150, n=200))
    assert abs(slope - (1 + 40e-6)) < 5e-6
    assert abs(intercept - 12_345) < 100
    assert resid_p99 < 400


def test_slow_pings_do_not_move_the_fit():
    pings = synth_pings(offset_us=0, drift_ppm=0, jitter_us=10, n=200, spikes=90)
    slope, intercept, _ = fit_clock(pings)
    assert abs(intercept + slope * 1_000_000 - 1_000_000) < 20


def test_too_few_pings_is_refused():
    with pytest.raises(ValueError):
        fit_clock(synth_pings(0, 0, 10, 3))


IDENTITY = (1.0, 0.0, 0.0)


def row(impact, touch_us):
    return dict(t_fire_pico_us=0, t_impact_pico_us=impact, t_touch_host_ns=None if touch_us is None else touch_us * 1000)


def test_latency_uses_impact_not_fire():
    assert latency_ms([row(8_000, 20_000)], IDENTITY)[0] == 12.0


def test_taps_without_an_impact_or_a_touch_are_left_out():
    assert latency_ms([row(-1, 20_000), row(8_000, None)], IDENTITY) == []


def test_a_touch_before_the_impact_stays_negative():
    assert latency_ms([row(8_000, 7_000)], IDENTITY) == [-1.0]


def test_percentile_is_a_measured_value():
    assert percentile([4, 1, 3, 2], 50) == 2
    assert percentile([4, 1, 3, 2], 95) == 4
    assert percentile([4, 1, 3, 2], 5) == 1
