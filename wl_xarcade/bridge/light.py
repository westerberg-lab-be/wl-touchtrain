"""The room-facing status light's rule (interface note §5).

The note's table, first match wins:

    RED_FAST    host heartbeat silent (>= 1 s), even while idle
    RED_FAST    recorder silent: no barcode edge within 2.5 s
    RED_FAST    witness fault (dark for the session's T_fault, or 1.45 s
                before any revs is known), only while a session is open
    RED_FAST    witness anomaly (design §4.3: the witness lost doses
                silently), only while a session is open
    RED_FAST    session open but disarmed: the heartbeat was lost and the
                session has not been re-armed by a close and an open
    GREEN_SLOW  session open and armed, everything above OK
    AMBER_IDLE  otherwise

The rule never yields OFF: a dark light means the MCU is dead.
"""

from __future__ import annotations

from .protocol import LightPattern


def light_for(session: bool, hb_ok: bool, recorder_ok: bool, witness_fault: bool, *,
              armed: bool, hb_lost: bool, witness_anomaly: bool = False) -> LightPattern:
    """`armed`: the bridge is accepting Doses (ruling R27; note §4). It is not
    the DOSE_OE line, which stays up to finish a pulse already started.
    `hb_lost`: this session's heartbeat deadline passed, and the session has
    not been closed since. An open session that is neither (waiting for its
    first heartbeat) falls through to the table's "otherwise".
    `witness_anomaly`: latched by a resync the count could not explain, until
    a new open (protocol 2)."""
    if not hb_ok:
        return LightPattern.RED_FAST
    if not recorder_ok:
        return LightPattern.RED_FAST
    if session and witness_fault:
        return LightPattern.RED_FAST
    if session and witness_anomaly:
        return LightPattern.RED_FAST
    if session and hb_lost:
        return LightPattern.RED_FAST
    if session and armed:
        return LightPattern.GREEN_SLOW
    return LightPattern.AMBER_IDLE
