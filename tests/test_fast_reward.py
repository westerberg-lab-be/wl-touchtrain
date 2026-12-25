"""Protocol 4: a reward on the board, against the fast pump (docs/superpowers/specs/2026-12-24-protocol-4-fast-pump-design.md)."""

import random
from dataclasses import replace

import pytest
from wl_xarcade.bridge.fast_pump import MS
from fast_rig import Rig

from wl_xarcade.bridge import policy
from wl_xarcade.bridge.policy import BridgeState
from wl_xarcade.bridge.protocol import (
    Ack, ClearAnomaly, Dose, Heartbeat, Hello, HelloAck, Nack, NackReason as N, Reward, RewardEnd as E, Session, Stop,
)
from wl_xarcade.bridge.witness import Edge


@pytest.mark.parametrize("k", [1, 2, 3, 15, 16, 17, 33, 137])
@pytest.mark.parametrize("seed", [1, 2])
def test_a_healthy_reward_is_given_and_counted_whole(k, seed):
    r = Rig(seed).open()
    assert isinstance(r.dose(5, k), Ack)
    r.run(k * 75 + 400)
    [got] = r.results()
    assert (got.boot, got.reward, got.asked, got.sent, got.confirmed, got.end) == (77, 5, k, k, k, E.DONE)
    assert (got.odd_darks, got.odd_lights, got.ready) == (0, 0, True)
    assert len(r.pump.given) == k and r.most_owed == min(k, 2)
    assert (got.first_sent_us, got.last_confirmed_us) == (r.pulses[0], r.pump.given[-1])
    assert (r.state().witnessed, r.state().owed, r.state().unsent) == (k, 0, 0)
    assert isinstance(r.dose(6, 1), Ack)


def test_pulses_are_apart_and_follow_a_confirmation_in_time():
    r = Rig(3).open()
    r.dose(1, 40)
    r.run(3500)
    assert r.pulses[1] - r.pulses[0] == 60 * MS
    assert min(b - a for a, b in zip(r.pulses, r.pulses[1:])) >= 60 * MS
    for i, sent in enumerate(r.pulses[2:]):             # the pause between pulses holds some back; that only slows the pump
        assert 18 * MS <= sent - r.pump.given[i] <= 50 * MS
        assert sent == max(r.pump.given[i] + 18 * MS, r.pulses[i + 1] + 60 * MS)


@pytest.mark.parametrize("bad, reason", [
    (Dose(1, 138), N.K_RANGE), (Dose(1, 255), N.K_RANGE), (Dose(0, 1), N.REPEATED)])
def test_what_is_never_accepted(bad, reason):
    r = Rig().open()
    assert r.tick(bad)[0] == Nack(r.seq, reason)
    assert r.run(300).pulses == []


def test_one_reward_at_a_time_and_none_twice():
    r = Rig().open()
    r.dose(9, 20)
    r.run(200)
    assert r.dose(10, 1).reason == N.BUSY and r.dose(9, 1).reason == N.REPEATED
    r.run(2000)
    assert r.dose(9, 20).reason == N.REPEATED and r.dose(3, 1).reason == N.REPEATED
    r.tick(Session(False)), r.tick(port_closed=True), r.tick(Session(True)), r.tick(Heartbeat())
    assert r.dose(9, 20).reason == N.REPEATED
    assert isinstance(r.dose(10, 1), Ack)           # its first try was refused, so its number is still free


def test_nothing_is_accepted_until_the_light_has_been_on_for_200_ms():
    r = Rig().open()
    r.dose(1, 1)
    r.run(110)
    assert r.results()[0].end == E.DONE
    assert r.dose(2, 1).reason == N.JUICER_NOT_READY
    r.run((r.pump.given[0] + 200 * MS - r.now) / MS)
    assert r.dose(2, 1).reason == N.JUICER_NOT_READY
    assert isinstance(r.dose(2, 1), Ack)


def test_nothing_is_accepted_for_600_ms_after_a_reset():
    r = Rig()
    r.tick(Session(True)), r.tick(Heartbeat())
    r.run(599.7)
    assert r.dose(1, 1).reason == N.JUICER_NOT_READY
    assert isinstance(r.dose(1, 1), Ack)


@pytest.mark.parametrize("at", [1, 2, 5, 16, 17, 30])
def test_a_missing_dose_ends_the_reward_for_good(at):
    r = Rig(4, stall_at=[at]).open()
    r.dose(1, 30)
    r.run(30 * 75 + 9000)                               # the pump recovers by itself meanwhile
    [got] = r.results()
    assert (got.end, got.confirmed, got.asked) == (E.WENT_DARK, at - 1, 30)
    assert got.sent == len(r.pulses) and 1 <= got.sent - got.confirmed <= 2
    assert len(r.pump.given) == at - 1 and r.pulses[-1] < r.pump.given[-1] + 400 * MS if at > 1 else True
    assert r.state().unwitnessed == got.sent - got.confirmed and not r.state().witness_anomaly
    assert isinstance(r.dose(2, 1), Ack)                # no person needed: whether to go on is the host's
    assert r.run(400).results()[-1].end == E.DONE


STOPS = {E.STOPPED: lambda r: r.tick(Stop()), E.CLOSED: lambda r: r.tick(Session(False)),
         E.PORT_CLOSED: lambda r: r.tick(port_closed=True)}


@pytest.mark.parametrize("end", STOPS)
@pytest.mark.parametrize("after", [5, 65, 130, 700, 1111])
def test_after_a_stop_at_most_two_doses_come_and_they_are_counted(end, after):
    r = Rig(6).open()
    r.dose(1, 100)
    r.run(after)
    given, sent = len(r.pump.given), len(r.pulses)
    STOPS[end](r)
    r.run(1500)
    [got] = r.results()
    assert (got.end, got.sent, got.confirmed) == (end, sent, sent) and len(r.pulses) == sent
    assert len(r.pump.given) == sent <= given + 2
    assert r.s.session == (end == E.STOPPED)


def test_a_lost_heartbeat_stops_a_reward():
    r = Rig(6).open()
    r.dose(1, 100)
    r.beats = False
    r.run(3000)
    [got] = r.results()
    assert got.end == E.NO_HEARTBEAT and got.confirmed == got.sent == len(r.pump.given) < 20


def test_a_stop_with_nothing_running_is_acknowledged():
    r = Rig().open()
    assert isinstance(r.tick(Stop())[0], Ack)
    assert r.run(400).results() == []
    assert isinstance(r.dose(1, 1), Ack)


def test_a_long_reward_leaves_the_link_alive():
    r = Rig().open()
    r.dose(1, 137)
    r.run(5000)
    assert r.results() == [] and isinstance(r.tick(Heartbeat())[0], Ack)
    r.tick(Stop())
    assert r.run(400).results()[0].end == E.STOPPED


def unexplained(**how):
    r = Rig(2, **how).open()
    r.dose(4, 30)
    return r.run(3500)


def test_a_light_that_is_stuck_on_latches_until_that_reward_is_named():
    r = unexplained(light=lambda now, lit: True)
    [got] = r.results()
    assert (got.end, got.sent, got.confirmed, got.ready) == (E.NOT_CONFIRMED, 2, 0, False)
    assert r.state().witness_anomaly and r.dose(5, 1).reason == N.JUICER_NOT_READY
    r.tick(Session(False)), r.tick(port_closed=True), r.tick(Hello()), r.tick(Session(True)), r.tick(Heartbeat())
    r.run(500)
    assert r.state().witness_anomaly and r.dose(5, 1).reason == N.JUICER_NOT_READY
    assert r.tick(ClearAnomaly(5))[0].reason == N.WRONG_REWARD
    assert isinstance(r.tick(ClearAnomaly(4))[0], Ack)
    assert not r.state().witness_anomaly and isinstance(r.dose(5, 1), Ack)
    assert Rig().open().tick(ClearAnomaly(4))[0].reason == N.WRONG_REWARD


def test_a_pulse_that_never_arrives_is_unexplained_too():
    r = unexplained(line=lambda now, high: False)
    assert r.results()[0].end == E.NOT_CONFIRMED and r.pump.given == [] and r.state().witness_anomaly


def test_a_flicker_at_the_moment_of_the_stall_does_not_pass_for_the_pump_going_dark():
    r = Rig(2, light=lambda now, lit: not 995 * MS < now < 1010 * MS).open()     # opened at 700 ms, stalls at about 1000
    r.dose(4, 1)
    r.run(1000)
    assert r.results()[0].end == E.NOT_CONFIRMED and r.state().witness_anomaly


def test_the_last_result_comes_again_after_each_hello():
    r = Rig()
    first = r.tick(Hello())
    assert first[0] == HelloAck(4, policy.FW_VERSION, policy.BOARD_REV, 137, 275, 77)
    assert first[1] == Reward(77, 0, 0, 0, 0, E.NONE, 0, 0, False, 0, 0)
    r.open()
    r.dose(8, 3)
    r.run(100)
    r.tick(port_closed=True)
    r.run(1000)
    [got] = r.results()
    again = r.tick(Hello())
    assert isinstance(again[0], HelloAck) and again[1] == got and got.end == E.PORT_CLOSED


def test_at_most_275_doses_in_a_minute():
    r = Rig(1).open()
    start = r.now
    for number in (1, 2):
        assert isinstance(r.dose(number, 137), Ack)
        r.run(10_500)
    assert r.dose(3, 2).reason == N.MINUTE_LIMIT and isinstance(r.dose(3, 1), Ack)
    r.run((start + 60_000 * MS - r.now) / MS)
    assert r.dose(4, 100).reason == N.MINUTE_LIMIT      # the first are only just 60 s old
    r.run(12_000)
    assert isinstance(r.dose(4, 100), Ack)


def test_a_dark_that_began_before_our_pulse_is_not_its_dose():
    rise = Edge("rise", dark_us=80 * MS, lit_before_us=200 * MS, dark_from_us=750 * MS, rise_us=830 * MS)
    s = BridgeState.reset()
    assert policy._is_dose(replace(s, sends=(750 * MS,)), rise)
    assert not policy._is_dose(replace(s, sends=(750 * MS + 100,)), rise)
    assert not policy._is_dose(s, rise)


def test_a_long_dark_is_shown_and_does_not_latch():
    r = Rig(light=lambda now, lit: not 1000 * MS <= now < 4400 * MS).open()
    r.run(790)
    assert not r.state().witness_fault
    r.run(100)
    assert r.state().witness_fault and r.dose(1, 1).reason == N.JUICER_NOT_READY
    r.run(3100)
    assert not r.state().witness_fault and isinstance(r.dose(1, 1), Ack)


@pytest.mark.parametrize("seed", range(12))
def test_short_flashes_and_flickers_never_add_a_dose(seed):
    """Any flash under 18 ms and any dark flicker, at any moment: never more is confirmed than was given."""
    rnd, faults, t = random.Random(seed), [], 700
    while t < 6000:
        t += rnd.uniform(1, 250)
        kind = rnd.random() < .5
        faults.append((t * MS, (t + rnd.uniform(.1, 17.5 if kind else 60)) * MS, kind))
        t = faults[-1][1] / MS

    def light(now, lit):
        return next((to for a, b, to in faults if a <= now < b), lit)
    r = Rig(seed, light=light, stall_at=[rnd.randint(1, 40)]).open()
    number = 0
    while r.now < 6000 * MS:
        number += 1
        r.dose(number, rnd.randint(1, 30))
        r.run(rnd.uniform(200, 900))
        if r.s.anomaly_reward:
            r.tick(ClearAnomaly(r.s.anomaly_reward))
    r.run(1000)
    assert sum(x.confirmed for x in r.results()) <= len(r.pump.given) and r.most_owed <= 2


def test_a_late_board_does_not_take_a_real_dose_for_a_stall():
    """Pulses that come 35 to 50 ms after a rise: whether the pump's 16 began again is not known."""
    counts = policy.rest_counts
    assert counts(1 << 7, 34_900) == 1 << 7 and counts(1 << 7, 50_000) == 1
    doubt = counts(1 << 7, 40_000)
    assert doubt == 1 << 7 | 1
    for _ in range(9):
        doubt = policy.after_dose(doubt)
    assert doubt == 1 << 16 | 1 << 9 and not policy.rest_due(doubt) and policy.rest_due(1 << 16)
    assert policy.after_dose(doubt) == 1 << 1 | 1 << 10


@pytest.mark.parametrize("low, high", [(35, 50), (50, 80), (18, 120)])
def test_replies_far_too_late_lose_no_dose_in_our_model(monkeypatch, low, high):
    """This board replies within 30 ms of the light's return, or 50 while a dose is outstanding. wl-xreward's simulation lost rewards from 50 ms on (2026-12-24); ours does not."""
    gap, chance = policy.DOSE_LOW_MIN_US, random.Random(low)
    r = Rig(low).open()
    r.dose(1, 40)
    seen, late, lags = None, 0, []
    for _ in range(120_000):
        if r.s.turned_us != seen:
            seen, late = r.s.turned_us, chance.uniform(low, high) * MS
        monkeypatch.setattr(policy, "DOSE_LOW_MIN_US", gap if not r.s.sends and (seen is None or r.now - seen >= late) else 10**12)
        sent = len(r.pulses)
        r.tick()
        if len(r.pulses) > sent and r.pump.given:
            lags.append(r.pulses[-1] - r.pump.given[-1])
        if r.results():
            break
    [got] = r.results()
    assert (got.end, got.confirmed, len(r.pump.given), got.odd_darks) == (E.DONE, 40, 40, 0)
    assert len(lags) == 39 and low * MS <= min(lags) and max(lags) <= (high + 1) * MS


@pytest.mark.parametrize("seed", range(4))
def test_no_pulse_comes_in_the_first_18_ms_of_light(seed):
    """One within 5 ms of a rise would make a dark of 50 ms, which is refused (wl-xreward, 2026-12-24)."""
    r = Rig(seed).open()
    r.dose(1, 137)
    r.run(137 * 75 + 400)
    since = [p - max(g for g in r.pump.given if g <= p) for p in r.pulses if p >= r.pump.given[0]]
    assert len(since) >= 135 and 18 * MS <= min(since) and max(since) <= 50 * MS


@pytest.mark.parametrize("dark", [94, 107, 117])
def test_the_longest_dark_after_the_rest_is_a_dose(dark):
    """The 17th of 17: first after the rest and last of the reward. wl-xreward: about 107 ms, 117 if its safety net acts."""
    class After(random.Random):
        def randint(self, a, b):
            return dark * 10 if (a, b) == (940, 990) else super().randint(a, b)
    r = Rig(1)
    r.pump.r = After(1)
    r.open().dose(1, 17)
    r.run(1800)
    [got] = r.results()
    assert (got.end, got.confirmed, len(r.pump.given), got.odd_darks) == (E.DONE, 17, 17, 0)
    assert dark * MS <= r.pump.given[16] - r.pump.given[15] - 22_500 <= (dark + 60) * MS


@pytest.mark.parametrize("cut_ms", [1, 70, 1000])
def test_while_the_light_stays_dark_the_line_is_quiet_however_often_the_host_asks(cut_ms):
    """After a power cut the pump may stay dark for 65 s, until the line has been quiet for 1 s (wl-xreward, 2026-12-24)."""
    cut = [None]
    r = Rig(2, light=lambda now, lit: lit and (cut[0] is None or not cut[0] <= now < cut[0] + 3_600_000 * MS),
            line=lambda now, high: high and cut[0] is None)         # without power it hears nothing
    r.open().dose(1, 40)
    r.run(cut_ms)
    cut[0], before = r.now, len(r.pulses)
    refused = []
    for n in range(2, 42):                                          # 6 s
        r.run(150)
        refused.append(r.dose(n, 40))
    late = r.pulses[before:]
    assert len(late) <= 2 and all(p <= cut[0] + 120 * MS for p in late)
    assert r.results()[0].end == E.WENT_DARK and len(r.results()) == 1
    assert {a.reason for a in refused} <= {N.JUICER_NOT_READY, N.BUSY} and not r.high
    cut[0] = -10**12                                                # light again, and the pump hears nothing more: only the answer counts
    r.run(300)
    assert isinstance(r.dose(200, 1), Ack)


@pytest.mark.parametrize("beat_first", [False, True])
def test_after_a_silence_only_a_heartbeat_before_the_open_lets_it_arm(beat_first):
    """Note, sections 1 and 3: a host that comes back after 1 s or more to a board that did not restart."""
    r = Rig(1).open()
    r.beats = False
    r.run(1500)
    r.tick(Hello())
    if beat_first:
        r.tick(Heartbeat())
    r.tick(Session(False))
    r.tick(Session(True))
    r.beats = True
    r.tick(Heartbeat())
    r.run(900)
    assert r.state().armed == beat_first
    answer = r.dose(5, 1)
    assert isinstance(answer, Ack) if beat_first else answer.reason == N.NOT_ARMED


def test_a_stopped_reward_can_have_missing_doses_and_latch():
    """Note, section 3: `end` alone doesn't show them. Here the light is stuck on."""
    r = Rig(1, light=lambda now, lit: True).open()
    r.dose(1, 10)
    r.run(80)
    r.tick(Stop())
    r.run(900)
    [got] = r.results()
    assert (got.end, got.sent, got.confirmed) == (E.STOPPED, 2, 0) and r.state().witness_anomaly


def test_a_dose_asked_for_again_is_refused_and_still_given_once():
    """Note, section 4: the first `Ack` was lost. `REPEATED` does not mean that nothing was given."""
    r = Rig(1).open()
    assert isinstance(r.dose(5, 3), Ack)
    r.run(20)
    assert r.dose(5, 3).reason == N.REPEATED
    r.run(900)
    [got] = r.results()
    assert (got.reward, got.confirmed, len(r.pump.given)) == (5, 3, 3)
