"""The status-light rule (interface note §5): first match wins, never OFF."""

import itertools

from wl_touchtrain.bridge.light import light_for
from wl_touchtrain.bridge.protocol import LightPattern

RED, GREEN, AMBER = LightPattern.RED_FAST, LightPattern.GREEN_SLOW, LightPattern.AMBER_IDLE


def test_light_table():
    assert light_for(False, True, True, False, armed=False, hb_lost=False) == AMBER
    assert light_for(True, True, True, False, armed=True, hb_lost=False) == GREEN
    assert light_for(True, False, True, False, armed=False, hb_lost=True) == RED
    # host silent is a fault even idle
    assert light_for(False, False, True, False, armed=False, hb_lost=False) == RED
    # recorder silent
    assert light_for(False, True, False, False, armed=False, hb_lost=False) == RED
    assert light_for(True, True, True, True, armed=True, hb_lost=False) == RED
    # pump off while idle is not a fault
    assert light_for(False, True, True, True, armed=False, hb_lost=False) == AMBER


def test_open_session_that_lost_its_heartbeat_is_red_even_after_heartbeats_resume():
    assert light_for(True, True, True, False, armed=False, hb_lost=True) == RED


def test_open_session_waiting_for_its_first_heartbeat_is_amber():
    # Neither the disarmed row (the heartbeat was lost) nor the green row
    # (armed) matches, so the table's "otherwise" applies.
    assert light_for(True, True, True, False, armed=False, hb_lost=False) == AMBER


def test_red_rows_override_green():
    assert light_for(True, False, True, False, armed=True, hb_lost=False) == RED
    assert light_for(True, True, False, False, armed=True, hb_lost=False) == RED
    assert light_for(True, True, True, True, armed=True, hb_lost=False) == RED


def test_never_off_over_every_input():
    for session, hb, rec, wit, armed, lost in itertools.product((False, True), repeat=6):
        assert light_for(session, hb, rec, wit, armed=armed, hb_lost=lost) != LightPattern.OFF
