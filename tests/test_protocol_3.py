"""Protocol 3's three changes, on the oracle: the port's closing ends the session, a refused code is a Nack, and a State follows every
HelloAck. (docs/superpowers/specs/2026-12-24-protocol-3-link-gaps-design.md)"""

import pytest

from wl_xarcade.bridge.policy import DOSE_HIGH_US, RESYNC_LIT_US, TICK_US, BridgeState, Inputs, tick
from wl_xarcade.bridge.protocol import PROTOCOL_VERSION, Ack, Code, Dose, Heartbeat, Hello, HelloAck, Nack, NackReason, Session, State


class Run:
    """The bridge with a lit witness, a tick at a time."""

    def __init__(self):
        self.s, self.now, self.seq, self.rises, self.high = BridgeState.reset(), 0, 0, 0, False

    def tick(self, msg=None, **inputs):
        if msg is not None:
            self.seq += 1
        self.s, out = tick(self.s, Inputs(self.now, None if msg is None else (self.seq, msg), **inputs))
        self.now += TICK_US
        self.rises += out.dose_mcu and not self.high
        self.high = out.dose_mcu
        return out

    def wait(self, us):
        for _ in range(us // TICK_US):
            out = self.tick()
        return out

    def armed(self):
        self.wait(RESYNC_LIT_US + 2 * TICK_US)
        self.tick(Session(True, 1))
        self.tick(Heartbeat())
        assert self.s.armed
        return self


def states(out):
    return [m for m in out.tx if isinstance(m, State)]


def test_the_version_is_3():
    assert PROTOCOL_VERSION == 3
    assert Run().tick(Hello()).tx[0].proto == 3


def test_a_closed_port_ends_the_session_and_drops_what_has_not_started():
    r = Run().armed()
    r.tick(Dose(5))
    r.wait(2 * DOSE_HIGH_US)
    assert r.rises == 1 and r.s.queued == 4
    out = r.tick(port_closed=True)
    assert not (r.s.session or r.s.armed or r.s.queued or out.adc_run or out.dose_oe)
    r.wait(500_000)
    assert r.rises == 1


def test_a_pulse_under_way_is_finished_when_the_port_closes():
    r = Run().armed()
    r.tick(Dose(2))
    r.wait(DOSE_HIGH_US // 2)
    out = r.tick(port_closed=True)
    assert out.dose_mcu and out.dose_oe
    r.wait(DOSE_HIGH_US // 2 - 3 * TICK_US)
    assert r.high
    out = r.wait(4 * TICK_US)
    assert not (out.dose_mcu or out.dose_oe) and r.rises == 1


def test_a_closed_port_keeps_the_counts_and_the_hosts_own_close_too():
    r = Run().armed()
    r.tick(Dose(2))
    r.wait(80_000)
    kept = (r.s.owed, r.s.witnessed, r.s.unwitnessed, r.s.last_witness_us, r.s.owed_floor, r.s.owed_unknown)
    assert r.s.owed == 2
    r.tick(port_closed=True)
    r.tick(Session(False))
    assert (r.s.owed, r.s.witnessed, r.s.unwitnessed, r.s.last_witness_us, r.s.owed_floor, r.s.owed_unknown) == kept


def test_a_port_opened_again_within_a_second_does_not_inherit_the_session():
    r = Run().armed()
    r.tick(Dose(5))
    r.wait(DOSE_HIGH_US)
    r.tick(port_closed=True)
    r.tick(Hello())
    r.tick(Heartbeat())
    assert not r.s.armed
    assert r.tick(Dose(1)).tx[0] == Nack(r.seq, NackReason.NOT_OPEN)
    assert isinstance(r.tick(Session(True, 1)).tx[-2], Ack)


def test_the_first_frame_of_the_next_opening_may_come_on_the_closings_own_tick():
    r = Run().armed()
    out = r.tick(Session(True, 1), port_closed=True)
    assert Ack(r.seq, r.now - TICK_US) in out.tx and r.s.session and not r.s.armed


def test_a_closed_port_after_a_lost_heartbeat_allows_a_new_open():
    r = Run().armed()
    r.wait(1_100_000)
    assert r.s.hb_lost
    r.tick(port_closed=True)
    assert not r.s.hb_lost and not r.s.session


def test_the_ack_of_a_code_does_not_go_to_the_next_opening():
    r = Run().armed()
    r.tick(Code(7))
    assert not [m for m in r.tick(port_closed=True).tx if isinstance(m, (Ack, Nack))]


def test_a_code_that_was_refused_gets_a_nack_and_the_next_one_goes_out():
    r = Run().armed()
    first = r.seq + 1
    assert r.tick(Code(7)).code_word == 7
    out = r.tick(Code(8), code_refused=True)
    assert out.tx == [Nack(first, NackReason.CODE_REFUSED)] and out.code_word == 8
    assert r.tick().tx == [Ack(first + 1, r.now - TICK_US)]


def test_a_refusal_without_a_code_says_nothing():
    r = Run().armed()
    assert r.tick(code_refused=True).tx == []


@pytest.mark.parametrize("open_", [False, True])
def test_a_state_follows_every_hello_ack_though_nothing_changed(open_):
    r = Run()
    r.wait(RESYNC_LIT_US + 2 * TICK_US)
    if open_:
        r.tick(Session(True, 1))
    r.tick()
    assert r.tick().tx == []
    out = r.tick(Hello())
    assert [type(m) for m in out.tx] == [HelloAck, State]
    assert out.tx[1] == r.s.last_state and out.tx[1].session == open_
