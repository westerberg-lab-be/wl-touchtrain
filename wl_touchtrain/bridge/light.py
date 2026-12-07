"""The room-facing status light's rule (interface note §5).

The note's table, first match wins:

    RED_FAST    host heartbeat silent (>= 1 s), even while idle
    RED_FAST    recorder silent: no barcode edge within 2.5 s
    RED_FAST    witness fault (HIGH >= 1.45 s), only while a session is open
    RED_FAST    session open but disarmed: the heartbeat was lost and the
                session has not been re-armed by a close and an open
    GREEN_SLOW  session open and armed, everything above OK
    AMBER_IDLE  otherwise

The rule never yields OFF: a dark light means the MCU is dead.
"""

from __future__ import annotations

from .protocol import LightPattern


def light_for(session: bool, hb_ok: bool, recorder_ok: bool, witness_fault: bool, *,
              armed: bool, hb_lost: bool) -> LightPattern:
    """`armed`: the bridge is accepting Doses (ruling R27; note §4). It is not
    the DOSE_OE line, which stays up to finish a pulse already started.
    `hb_lost`: this session's heartbeat deadline passed, and the session has
    not been closed since. An open session that is neither (waiting for its
    first heartbeat) falls through to the table's "otherwise"."""
    if not hb_ok:
        return LightPattern.RED_FAST
    if not recorder_ok:
        return LightPattern.RED_FAST
    if session and witness_fault:
        return LightPattern.RED_FAST
    if session and hb_lost:
        return LightPattern.RED_FAST
    if session and armed:
        return LightPattern.GREEN_SLOW
    return LightPattern.AMBER_IDLE
