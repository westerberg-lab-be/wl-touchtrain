"""wl_xarcade.bench against a fake bridge on a pty (tests/fake_bridge.py).

The fake answers as the policy oracle does, so a passing command here is one
that speaks the interface note's host contract (docs/wl-xcon-interface-note.md):
Hello first, heartbeats while the port is open, re-arm by close then open,
answers matched by seq, and every Nack a fault.
"""

from __future__ import annotations

import dataclasses
import fcntl
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from wl_xarcade import bench
from wl_xarcade.bridge.policy import Inputs as PolicyInputs
from wl_xarcade.bridge.policy import tick as policy_tick
from wl_xarcade.bridge.protocol import (
    T_CODE, T_DOSE, Ack, Code, Dose, Heartbeat, Hello, Nack, NackReason, Scale, Session, encode,
)

from fake_bridge import FakeBridge


def run(fake: FakeBridge, *args: str) -> int:
    return bench.main(["--port", fake.path, *args])


def sessions(fake: FakeBridge) -> list[bool]:
    return [m.open for _, _, m in fake.received if isinstance(m, Session)]


# -- the handshake --------------------------------------------------------

def test_hello_is_the_first_frame_and_prints_the_hello_ack(capsys):
    with FakeBridge() as fake:
        assert run(fake, "hello") == 0
    assert isinstance(fake.received[0][2], Hello)
    out = capsys.readouterr().out
    assert "HelloAck proto=3 fw=0 board_rev=1" in out
    assert "PASS" in out


def test_an_unknown_proto_is_refused_and_nothing_more_is_sent(capsys):
    with FakeBridge(hello_proto=1) as fake:
        assert run(fake, "dose", "--revs", "1", "3") == bench.EXIT_REFUSED
    assert fake.received_names() == ["Hello"]
    assert "proto=1" in capsys.readouterr().out


def test_hello_hold_keeps_heartbeats_at_250_ms(capsys):
    with FakeBridge() as fake:
        assert run(fake, "hello", "--hold", "1.2") == 0
    times = [t for t, _, m in fake.received if isinstance(m, Heartbeat)]
    assert len(times) >= 4
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert max(gaps) < 0.30
    # Heartbeats and a heard recorder: idle is amber (note §5).
    assert "light=AMBER_IDLE" in capsys.readouterr().out


# -- session commands -----------------------------------------------------

def test_open_closes_first_opens_arms_and_closes_on_exit(capsys):
    with FakeBridge() as fake:
        assert run(fake, "open", "--revs", "1", "--hold", "0.6") == 0
    names = fake.received_names()
    assert names[0] == "Hello"
    assert sessions(fake) == [False, True, False]
    # The open is followed by a heartbeat before anything else: that arms it.
    i_open = next(i for i, (_, _, m) in enumerate(fake.received)
                  if isinstance(m, Session) and m.open)
    assert isinstance(fake.received[i_open + 1][2], Heartbeat)
    out = capsys.readouterr().out
    assert "armed=1" in out and "light=GREEN_SLOW" in out
    assert not fake.state.session


def test_open_on_a_port_a_previous_process_left_open_closes_first(capsys):
    """Restart recovery (note §1 and §4, r4; ruling R62). A process that died without
    closing leaves the bridge's session open if the port's closing did not show (since protocol
    3 it ends the session, R112; this fake does not hear it). An open sent straight after
    Hello would be Nack(BAD_ARG), a fault. _open_session closes first, so the open
    is legal: it is the note's reference host for the rule."""
    fake = FakeBridge()
    # What the last process left: an open session with Dose(5) queued, armed by its
    # heartbeat, on the fake's clock, set before the fake's loop starts.
    # The fake starts 0.5 s into its life (fake_bridge.py, preroll), so the line's
    # last fall is long past and the first pulse would start on the Dose's own
    # tick; a fall just now keeps all 5 queued, as before.
    st = dataclasses.replace(fake.state, fall_us=fake._now_us())
    for seq, msg in enumerate([Session(True, 1), Heartbeat(), Dose(5)], start=1):
        st, _ = policy_tick(st, PolicyInputs(fake._now_us(), (seq, msg)))
    fake.state = st
    assert st.session and st.armed and st.queued == 5
    with fake:
        assert run(fake, "open", "--revs", "1", "--hold", "0.3") == 0
    assert sessions(fake) == [False, True, False]
    assert not [m for m in fake.answers if isinstance(m, Nack)]
    assert "PASS open" in capsys.readouterr().out


def test_close_sends_hello_then_one_close(capsys):
    with FakeBridge() as fake:
        assert run(fake, "close") == 0
    assert fake.received_names()[:2] == ["Hello", "Session"]
    assert sessions(fake) == [False]


def test_codes_are_strobed_in_order_without_a_session():
    words = ["0x0000", "0xFFFF", "0xA5A5", "0x8001"]
    with FakeBridge() as fake:
        assert run(fake, "code", *words) == 0
    assert fake.strobed == [0x0000, 0xFFFF, 0xA5A5, 0x8001]
    assert sessions(fake) == []


def test_code_repeat_sends_the_list_that_many_times():
    with FakeBridge() as fake:
        assert run(fake, "code", "1", "2", "--repeat", "3") == 0
    assert fake.strobed == [1, 2] * 3


def test_the_smallest_round_trip_is_reported_since_it_bounds_the_send_delay(capsys):
    with FakeBridge() as fake:
        assert run(fake, "code", "1", "--repeat", "20") == 0
    line = re.search(r"round trip min ([\d.]+) ms, median ([\d.]+) ms, max ([\d.]+) ms", capsys.readouterr().out)
    least, middle, most = map(float, line.groups())
    assert 0 < least <= middle <= most


def test_code_with_session_floods_inside_an_open_session_and_checks_the_scales(capsys):
    # firmware/README.md's tick-duration row: codes, a session and the scale
    # stream at once, from the one process that may hold the port.
    with FakeBridge(scale_hz=200) as fake:
        assert run(fake, "code", "0xA5A5", "0x5A5A", "--repeat", "50", "--session", "--revs", "1") == 0
    assert fake.strobed == [0xA5A5, 0x5A5A] * 50
    assert sessions(fake) == [False, True, False]
    out = capsys.readouterr().out
    assert "samples, index 0.." in out and "PASS code" in out


def test_code_with_session_faults_on_a_skipped_scale_index(capsys):
    with FakeBridge(scale_hz=200, skip_scale_index=3) as fake:
        assert run(fake, "code", "1", "--repeat", "200", "--session", "--revs", "1") == bench.EXIT_FAULT
    assert "UNALIGNABLE" in capsys.readouterr().out


def test_a_code_outside_u16_is_a_usage_error():
    with FakeBridge() as fake:
        with pytest.raises(SystemExit) as e:
            run(fake, "code", "0x10000")
        assert e.value.code == 2
    assert fake.received == []


def test_dose_queues_k_pulses_and_waits_for_them_before_closing(capsys):
    with FakeBridge() as fake:
        assert run(fake, "dose", "--revs", "1", "3") == 0
    assert fake.dose_rises == 3
    doses = [m for _, _, m in fake.received if isinstance(m, Dose)]
    assert doses == [Dose(3)]
    assert sessions(fake) == [False, True, False]
    assert "Ack" in capsys.readouterr().out


@pytest.mark.parametrize("k", ["0", "16"])
def test_dose_outside_1_to_15_is_a_usage_error(k):
    with FakeBridge() as fake:
        with pytest.raises(SystemExit):
            run(fake, "dose", "--revs", "1", k)
    assert fake.received == []


def test_heartbeat_off_disarms_within_a_second_and_dose_is_nacked_until_open(capsys):
    with FakeBridge() as fake:
        assert run(fake, "heartbeat-off", "--revs", "1", "--dose", "3") == 0
    assert fake.dose_rises == 3          # sent 0.5 s into the silence: 3 pulses fit before 1 s
    out = capsys.readouterr().out
    assert "disarmed" in out
    # Two probes, each Nacked NOT_ARMED: one while silent, one after heartbeats
    # resumed (a late heartbeat does not re-arm, note §4).
    nacks = [a for a in fake.answers if type(a).__name__ == "Nack"]
    assert [n.reason for n in nacks] == [NackReason.NOT_ARMED] * 2
    # Re-arm is close then open (note §4), and the run ends closed.
    assert sessions(fake)[-3:] == [False, True, False]
    assert "re-armed" in out
    assert "PASS" in out


def test_heartbeat_off_dose_15_is_cut_short_by_the_loss(capsys):
    # The row can fail only if the loss lands while pulses are still queued:
    # Dose(15) goes 0.5 s into the silence, and 15 pulses need 0.95 s, so the
    # loss at 1 s must discard the rest (note §4; policy._disarm).
    with FakeBridge() as fake:
        assert run(fake, "heartbeat-off", "--revs", "1", "--dose", "15") == 0
    i_dose = next(i for i, (_, _, m) in enumerate(fake.received) if m == Dose(15))
    t_hb = max(t for t, _, m in fake.received[:i_dose] if isinstance(m, Heartbeat))
    t_dose = fake.received[i_dose][0]
    assert t_dose - t_hb >= 0.45
    assert 1 <= fake.dose_rises <= bench._pulses_before(15, 0.5) == 9
    # Every rise is within 1 s of the last heartbeat, plus the fake's tick.
    assert max(fake.dose_rise_times) - t_hb <= 1.0 + 0.01
    assert "PASS heartbeat-off" in capsys.readouterr().out


@pytest.mark.parametrize("k, after, n", [
    (15, 0.5, 9),     # the default: rises at 0.50, 0.56, ... 0.98 s
    (15, 0.53, 8),    # 0.53 + 7 x 0.06 = 0.95; the 9th would be 1.01
    (15, 0.52, 8),    # exact multiple: the 9th would rise at 1.00 s, where the loss wins
    (15, 1.0, 0),     # nothing is left before the loss
    (15, 0.0, 15),    # all fit: 15 x 60 ms = 0.9 s
    (3, 0.5, 3),
    (15, 0.99, 1),    # the first pulse rises on the Dose's own tick
])
def test_pulses_before_the_loss(k, after, n):
    # policy.py: after idle, the first pulse starts on the Dose's own tick
    # (fall_us is long past); each next one 60 ms later; none at or past 1 s,
    # because the loss is checked before a pulse starts in the same tick.
    assert bench._pulses_before(k, after) == n


def test_heartbeat_off_dose_15_gives_exactly_the_bound(capsys):
    # 0.53 s leaves margin on both sides of the 1 s line for the fake's
    # coarse ticks, so the count is exact: 8, from _pulses_before.
    with FakeBridge() as fake:
        assert run(fake, "heartbeat-off", "--revs", "1", "--dose", "15", "--dose-after", "0.53") == 0
    assert fake.dose_rises == bench._pulses_before(15, 0.53) == 8
    assert "at most 8 of its pulses" in capsys.readouterr().out


def test_scale_dump_counts_a_contiguous_run_and_writes_csv(tmp_path, capsys):
    csv = tmp_path / "scale.csv"
    with FakeBridge(scale_hz=200) as fake:
        assert run(fake, "scale-dump", "--revs", "1", "--seconds", "0.6", "--out", str(csv)) == 0
    rows = csv.read_text().splitlines()
    assert rows[0] == "t_host_s,index,ch0,ch1,status"
    idx = [int(r.split(",")[1]) for r in rows[1:]]
    assert len(idx) > 50
    assert idx == list(range(len(idx)))
    assert f"{len(idx)} samples" in capsys.readouterr().out


def test_scale_dump_marks_a_skipped_index_unalignable(capsys):
    with FakeBridge(scale_hz=200, skip_scale_index=5) as fake:
        assert run(fake, "scale-dump", "--revs", "1", "--seconds", "0.4") == bench.EXIT_FAULT
    assert "UNALIGNABLE" in capsys.readouterr().out
    assert not fake.state.session


# -- protocol 2: revs, the witness, State v2 ------------------------------

@pytest.mark.parametrize("args", [
    ("open", "--hold", "0.1"), ("dose", "3"), ("heartbeat-off",),
    ("scale-dump", "--seconds", "0.1"), ("code", "1", "--session"),
])
def test_revs_is_required_and_has_no_default(args, capsys):
    with FakeBridge() as fake:
        with pytest.raises(SystemExit) as e:
            run(fake, *args)
        assert e.value.code == 2
    assert fake.received == []
    assert "--revs" in capsys.readouterr().err


@pytest.mark.parametrize("revs", ["0", "5", "-1", "two"])
def test_revs_outside_1_to_4_is_a_usage_error(revs):
    with FakeBridge() as fake:
        with pytest.raises(SystemExit) as e:
            run(fake, "open", "--revs", revs, "--hold", "0.1")
        assert e.value.code == 2
    assert fake.received == []


@pytest.mark.parametrize("revs", [1, 2, 3, 4])
def test_the_open_carries_the_revs_and_the_close_does_not_need_it(revs):
    with FakeBridge() as fake:
        assert run(fake, "open", "--revs", str(revs), "--hold", "0.3") == 0
    opens = [m for _, _, m in fake.received if isinstance(m, Session)]
    assert opens == [Session(False), Session(True, revs), Session(False)]
    assert fake.state.revs == revs


def test_the_state_line_prints_every_field_of_state_v2(capsys):
    with FakeBridge() as fake:
        assert run(fake, "open", "--revs", "1", "--hold", "0.3") == 0
    out = capsys.readouterr().out
    assert ("owed=0 witnessed=0 unwitnessed=0 last_witness_us=0 "
            "juicer_ready=1 witness_anomaly=0") in out
    assert "armed=1" in out and "witness_fault=0" in out


def test_the_fake_is_lit_and_past_its_resync_by_default():
    with FakeBridge() as fake:
        assert not fake.state.owed_unknown
        assert fake.state.revs is None
    assert FakeBridge(preroll_s=0).state.owed_unknown


def test_a_dark_witness_times_out_before_any_dose_is_sent_and_still_closes(capsys):
    with FakeBridge(witness=lambda t: True) as fake:
        assert run(fake, "dose", "--revs", "1", "3") == bench.EXIT_FAULT
    out = capsys.readouterr().out
    assert ("juicer not ready after 1.5 s: witness line dark, count unknown, or the last "
            "reward's pulses still owed or queued (owed=0, witness_anomaly=0)") in out
    assert "juicer_ready=0" in out
    assert not [m for _, _, m in fake.received if isinstance(m, Dose)]
    assert fake.dose_rises == 0
    assert sessions(fake)[-1] is False


def test_a_dose_while_the_last_is_still_owed_names_owed_in_the_timeout(capsys):
    # R106: the usual cause at the bench is the last run's doses not yet witnessed.
    # (Injected: two pulses owed, the line lit, the count known; no dark comes.)
    fake = FakeBridge()
    fake.state = dataclasses.replace(fake.state, owed=2)
    with fake:
        assert run(fake, "dose", "--revs", "1", "1") == bench.EXIT_FAULT
    out = capsys.readouterr().out
    assert ("juicer not ready after 1.5 s: witness line dark, count unknown, or the last "
            "reward's pulses still owed or queued (owed=2, witness_anomaly=0)") in out
    assert not [m for _, _, m in fake.received if isinstance(m, Dose)]


def test_the_opens_ack_is_logged_with_its_mcu_time(capsys):
    # N-1: R108's flag on the open's Ack must not swallow its log line.
    with FakeBridge(witness_follows_dose=True) as fake:
        assert run(fake, "dose", "--revs", "1", "1", "--hold", "0.5") == 0
    out = capsys.readouterr().out
    assert re.search(r"Session\(open=True, revs=1\) seq=\d+: Ack t_mcu_us=\d+", out), out


def test_the_dose_waits_for_a_witness_that_lights_up_inside_the_window(capsys):
    # Dark for the first 0.45 s (a dose-shaped dark at revs 1, with nothing owed),
    # then lit: State says juicer_ready within the 1.5 s, and the Dose goes.
    with FakeBridge(witness=lambda t: t < 0.45) as fake:
        assert run(fake, "dose", "--revs", "1", "3") == 0
    assert [m for _, _, m in fake.received if isinstance(m, Dose)] == [Dose(3)]
    assert fake.dose_rises == 3
    assert "PASS dose 3" in capsys.readouterr().out


def test_heartbeat_off_with_a_dose_also_waits_for_ready(capsys):
    with FakeBridge(witness=lambda t: True) as fake:
        assert run(fake, "heartbeat-off", "--revs", "1", "--dose", "3") == bench.EXIT_FAULT
    assert "juicer not ready after 1.5 s" in capsys.readouterr().out
    assert not [m for _, _, m in fake.received if isinstance(m, Dose)]
    assert sessions(fake)[-1] is False


def test_a_witness_anomaly_is_a_warn_line_by_default(capsys):
    # An always-lit line never shows the doses it was asked for: after 350 ms the
    # bridge latches witness_anomaly.
    with FakeBridge() as fake:
        assert run(fake, "dose", "--revs", "1", "3", "--hold", "0.8") == 0
    out = capsys.readouterr().out
    assert "WARN witness_anomaly=1" in out and "witness_anomaly=1" in out
    assert "FAULT" not in out


def test_strict_witness_makes_an_anomaly_a_fault_and_still_closes(capsys):
    with FakeBridge() as fake:
        assert run(fake, "--strict-witness", "dose", "--revs", "1", "3",
                   "--hold", "0.8") == bench.EXIT_FAULT
    assert "FAULT witness_anomaly=1" in capsys.readouterr().out
    assert sessions(fake)[-1] is False
    assert not fake.state.session


def test_strict_witness_ignores_an_anomaly_carried_in_from_before_its_open(capsys):
    # M-5. A close keeps the anomaly (R93), so a run after one that latched it
    # reads witness_anomaly=1 in its first State, before its own open, which
    # clears it. That is a WARN naming where it came from, not this run's fault.
    # (Injected: an anomaly latched earlier, owed since brought to 0 by a dose.)
    fake = FakeBridge(witness_follows_dose=True)
    fake.state = dataclasses.replace(fake.state, anomaly=True)
    with fake:
        assert run(fake, "--strict-witness", "dose", "--revs", "1", "1",
                   "--hold", "0.5") == 0
    out = capsys.readouterr().out
    assert "WARN witness_anomaly=1" in out and "before this run's open" in out
    assert "FAULT" not in out and "PASS dose 1" in out
    assert fake.state.witnessed == 1 and not fake.state.anomaly


def test_a_witness_fault_during_a_dose_run_is_a_fail(capsys):
    # M-6. A witness fault discards the bridge's queue without disarming (R99),
    # so "still armed" alone would print PASS for doses never sent. The line
    # goes dark 5 ms after the first pulse rises and stays dark: at revs 1 the
    # fault comes 500 ms in, with pulses of Dose(15) still queued.
    holder: dict = {}

    def dark(_t: float) -> bool:
        f = holder.get("fake")
        return bool(f and f.dose_rise_times) and time.monotonic() - f.dose_rise_times[0] > 0.005

    with FakeBridge(witness=dark) as fake:
        holder["fake"] = fake
        assert run(fake, "dose", "--revs", "1", "15") == bench.EXIT_FAULT
    out = capsys.readouterr().out
    assert "FAULT" in out and "witness_fault" in out
    assert "PASS" not in out
    assert 1 <= fake.dose_rises < 15
    assert sessions(fake)[-1] is False


def test_a_witnessed_dose_end_to_end_leaves_no_anomaly(capsys):
    # The fake's line follows each pulse with a dose-shaped dark at revs 1 (vectors.py's
    # Juicer), so the 3 doses are all witnessed.
    with FakeBridge(witness_follows_dose=True) as fake:
        assert run(fake, "--strict-witness", "dose", "--revs", "1", "3",
                   "--hold", "1.6") == 0
    out = capsys.readouterr().out
    assert fake.state.witnessed == 3 and fake.state.owed == 0
    assert not fake.state.anomaly
    last = [l for l in out.splitlines() if "State armed=" in l][-1]
    assert "witness_anomaly=0" in last and "owed=0" in last and "witnessed=3" in last
    assert "WARN" not in out


def test_a_dose_is_accepted_once_the_witness_has_been_lit_long_enough():
    # Dark for the first 0.6 s of the run, then lit: the Dose is Nacked while
    # dark and accepted after the line has been lit for more than 60 ms.
    with FakeBridge(preroll_s=0, witness=lambda t: t < 0.6) as fake:
        with bench.Link.open(fake.path, out=open(os.devnull, "w")) as link:
            link.hello()
            link.start_heartbeats()
            link.request(Session(True, 1))
            link.session_open = True
            link.request(Heartbeat())
            early = link.send(Dose(1), expect=NackReason.JUICER_NOT_READY)
            assert link.wait_answer(early).reason == NackReason.JUICER_NOT_READY
            link.pump(1.2)              # lit for 0.6 s, past the 350 ms resync
            late = link.request(Dose(1))
            assert type(late).__name__ == "Ack"
            link.request(Session(False))


# -- answers: seq matching, Nacks, silence --------------------------------

def test_answers_are_matched_by_seq_when_they_arrive_out_of_order(capsys):
    # Each Code's Ack is held 60 ms, so the heartbeats sent meanwhile are
    # answered first. --window 4 keeps four Codes outstanding at once.
    with FakeBridge(delay_code_ack_s=0.06) as fake:
        assert run(fake, "code", "7", "8", "9", "10", "--repeat", "5",
                   "--window", "4") == 0
    assert fake.strobed == [7, 8, 9, 10] * 5
    acks = [a.seq for a in fake.answers if type(a).__name__ == "Ack"]
    assert acks != sorted(acks)          # some answer really did overtake another


def test_the_link_matches_an_overtaken_ack_to_its_own_frame():
    with FakeBridge(delay_code_ack_s=0.05) as fake:
        with bench.Link.open(fake.path, out=open(os.devnull, "w")) as link:
            link.hello()
            code_seq = link.send(Code(0x1234))
            hb_seq = link.send(Heartbeat())
            hb = link.wait_answer(hb_seq)
            code = link.wait_answer(code_seq)
    assert hb.seq == hb_seq and code.seq == code_seq
    # The heartbeat's Ack really did arrive first.
    acks = [a.seq for a in fake.answers if type(a).__name__ == "Ack"]
    assert acks.index(hb_seq) < acks.index(code_seq)


def test_a_nack_that_overtakes_an_ack_is_credited_to_its_own_frame():
    # A Code's Ack is held 50 ms; a Dose sent after it, with no session open,
    # is Nacked NOT_OPEN at once. Matched by order, the Nack would land on the
    # Code (a fault) and the Ack on the Dose probe (a fault too).
    with FakeBridge(delay_code_ack_s=0.05) as fake:
        with bench.Link.open(fake.path, out=open(os.devnull, "w")) as link:
            link.hello()
            code_seq = link.send(Code(0x0042))
            dose_seq = link.send(Dose(1), expect=NackReason.NOT_OPEN)
            nack = link.wait_answer(dose_seq)
            ack = link.wait_answer(code_seq)
    assert type(nack).__name__ == "Nack" and nack.seq == dose_seq
    assert nack.reason == NackReason.NOT_OPEN
    assert type(ack).__name__ == "Ack" and ack.seq == code_seq
    assert fake.dose_rises == 0


def test_every_nack_is_a_fault_and_the_session_is_still_closed(capsys):
    with FakeBridge(force_nack={T_DOSE: NackReason.QUEUE_FULL}) as fake:
        assert run(fake, "dose", "--revs", "1", "2") == bench.EXIT_FAULT
    out = capsys.readouterr().out
    assert "FAULT" in out and "QUEUE_FULL" in out
    assert sessions(fake)[-1] is False
    assert fake.dose_rises == 0


def test_a_nack_for_a_code_is_a_fault_and_is_not_retried(capsys):
    with FakeBridge(force_nack={T_CODE: NackReason.BAD_ARG}) as fake:
        assert run(fake, "code", "1", "2") == bench.EXIT_FAULT
    codes = [m for _, _, m in fake.received if isinstance(m, Code)]
    assert codes == [Code(1)]
    assert "BAD_ARG" in capsys.readouterr().out


def test_no_answer_within_the_threshold_is_a_fault(capsys):
    with FakeBridge(drop_types={T_CODE}) as fake:
        assert run(fake, "--answer-timeout-ms", "80", "code", "5") == bench.EXIT_FAULT
    out = capsys.readouterr().out
    assert "FAULT" in out and "no answer" in out


def test_an_answer_to_a_seq_never_sent_is_a_fault(capsys):
    with FakeBridge(spurious_ack_seq=999) as fake:
        assert run(fake, "hello", "--hold", "0.3") == bench.EXIT_FAULT
    assert "999" in capsys.readouterr().out


def test_round_trips_are_reported_against_the_20_ms_guarantee(capsys):
    with FakeBridge() as fake:
        assert run(fake, "hello", "--hold", "0.6") == 0
    out = capsys.readouterr().out
    assert "answers:" in out and "over 20 ms:" in out


# -- the seq wraps -------------------------------------------------------

def test_after_the_seq_wraps_no_answer_is_matched_early():
    # Heartbeats take seqs 1.., and are Acked with nobody waiting. Then the seq
    # is set to 0xFFFE, as 65 534 frames later: the Codes wrap through 0 onto
    # the heartbeats' old seqs. Each Code's Ack is held 50 ms, so an answer
    # that comes sooner is a stale one, matched before the Code was strobed.
    with FakeBridge(delay_code_ack_s=0.05) as fake:
        with bench.Link.open(fake.path, out=open(os.devnull, "w")) as link:
            link.hello()
            link.start_heartbeats()
            link.pump(0.8)
            old = {s for _, s, m in fake.received if isinstance(m, Heartbeat)}
            assert len(old) >= 3
            link._seq = 0xFFFE
            sent = []
            for w in range(8):
                t = time.monotonic()
                seq = link.send(Code(w))
                sent.append(seq)
                ack = link.wait_answer(seq)
                assert time.monotonic() - t >= 0.04, f"seq {seq} answered early"
                assert ack.seq == seq
                assert fake.strobed[-1] == w
    assert set(sent) & old               # the Codes really did reuse old seqs
    assert 0 in sent or 1 in sent        # and really did wrap


# -- the session is never left armed ------------------------------------

def test_a_crash_after_the_open_still_closes_the_session(monkeypatch, capsys):
    def crash(link, seconds):
        raise RuntimeError("injected")
    monkeypatch.setattr(bench, "_hold", crash)
    with FakeBridge() as fake:
        with pytest.raises(RuntimeError, match="injected"):
            run(fake, "open", "--revs", "1", "--hold", "5")
        time.sleep(0.05)
        assert sessions(fake) == [False, True, False]
        assert not fake.state.session and not fake.state.armed
    assert "closed" in capsys.readouterr().out


def test_a_csv_write_error_still_closes_the_session(monkeypatch):
    def broken(self, t, s):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(bench._ScaleRun, "__call__", broken)
    with FakeBridge(scale_hz=200) as fake:
        with pytest.raises(OSError):
            run(fake, "scale-dump", "--revs", "1", "--seconds", "1")
        time.sleep(0.05)
        assert sessions(fake)[-1] is False
        assert not fake.state.session


def test_an_open_whose_ack_is_lost_is_still_closed(capsys):
    # The bridge opened (and the heartbeat after would arm it), but its Ack
    # never came. The fault's clean-up must close it anyway.
    with FakeBridge(mute_open_ack=True) as fake:
        assert run(fake, "--answer-timeout-ms", "80", "open", "--revs", "1", "--hold", "5") == bench.EXIT_FAULT
        time.sleep(0.05)
        assert sessions(fake) == [False, True, False]
        assert not fake.state.session
    assert "no answer" in capsys.readouterr().out


class _PipeThatBreaks:
    """stdout that breaks, as `bench ... | head` does, once the session is armed."""

    def __init__(self):
        self.broken = False
        self.text = []

    def write(self, text):
        if self.broken or "armed=1" in text:
            self.broken = True
            raise BrokenPipeError(32, "Broken pipe")
        self.text.append(text)
        return len(text)

    def flush(self):
        if self.broken:
            raise BrokenPipeError(32, "Broken pipe")


def test_a_broken_stdout_after_the_open_still_closes_the_session(monkeypatch):
    out = _PipeThatBreaks()
    monkeypatch.setattr(sys, "stdout", out)
    with FakeBridge() as fake:
        with pytest.raises(BrokenPipeError):
            run(fake, "open", "--revs", "1", "--hold", "5")
        time.sleep(0.05)
        assert out.broken
        assert sessions(fake) == [False, True, False]
        assert not fake.state.session and not fake.state.armed


def test_a_second_interrupt_during_the_close_does_not_abandon_it(monkeypatch):
    def first(link, seconds):
        bench._interrupted.set()
        raise bench.Interrupted()
    real_close = bench._close_session

    def second(link):
        bench._interrupted.set()            # Ctrl-C again, as the close starts
        real_close(link)
    monkeypatch.setattr(bench, "_hold", first)
    monkeypatch.setattr(bench, "_close_session", second)
    with FakeBridge() as fake:
        assert run(fake, "open", "--revs", "1", "--hold", "5") == bench.EXIT_INTERRUPTED
        time.sleep(0.05)
        assert sessions(fake) == [False, True, False]
        assert not fake.state.session


@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
def test_a_signal_closes_the_session_before_exit(sig):
    root = Path(__file__).resolve().parents[1]
    with FakeBridge() as fake:
        proc = subprocess.Popen(
            [sys.executable, "-m", "wl_xarcade.bench", "--port", fake.path,
             "open", "--revs", "1", "--hold", "30"],
            cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            deadline = time.monotonic() + 10
            while not fake.state.armed:
                assert time.monotonic() < deadline, "never armed"
                time.sleep(0.02)
            proc.send_signal(sig)
            out, _ = proc.communicate(timeout=10)
        finally:
            if proc.poll() is None:
                proc.kill()
        time.sleep(0.05)
        assert proc.returncode == bench.EXIT_INTERRUPTED, out
        assert sessions(fake)[-1] is False
        assert not fake.state.session and not fake.state.armed
    assert "session closed" in out


# -- the lock -------------------------------------------------------------

def test_refuses_to_start_when_another_process_holds_the_lock(capsys):
    with FakeBridge() as fake:
        holder = os.open(fake.path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            fcntl.flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)
            assert run(fake, "dose", "--revs", "1", "3") == bench.EXIT_BUSY
        finally:
            os.close(holder)
    assert fake.received == []
    out = capsys.readouterr().out
    assert "held" in out


def test_the_lock_is_held_while_bench_runs():
    with FakeBridge() as fake:
        with bench.Link.open(fake.path, out=open(os.devnull, "w")):
            other = os.open(fake.path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
            try:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                os.close(other)


def test_a_missing_port_is_reported_not_raised(capsys, tmp_path):
    assert bench.main(["--port", str(tmp_path / "nope"), "hello"]) == bench.EXIT_BUSY
    assert "cannot open" in capsys.readouterr().out


def test_a_port_that_is_not_a_tty_is_refused_and_closed(capsys, tmp_path):
    plain = tmp_path / "not-a-tty"
    plain.write_bytes(b"")
    assert bench.main(["--port", str(plain), "hello"]) == bench.EXIT_BUSY
    assert "not a serial port" in capsys.readouterr().out
    # The fd was closed, so its lock is free again.
    fd = os.open(plain, os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        os.close(fd)


# -- protocol 3: the numbers of the bridge's messages (R114) ----------------

def _linked(fake):
    import io
    link = bench.Link.open(fake.path, io.StringIO(), 2.0)
    return link


@pytest.mark.parametrize("start, lost", [(0, 1), (65534, 5), (65535, 1)])
def test_a_jump_in_the_bridges_numbers_is_a_fault(start, lost):
    with FakeBridge() as fake:
        fake._out_seq = start               # wherever it begins, that is no loss
        with _linked(fake) as link:
            bench._begin(link)
            link.pump(0.3)
            fake.lose = lost
            with pytest.raises(bench.Fault, match=f"{lost} messages? from the bridge w"):
                link.pump(1.5)


def test_a_loss_during_the_clean_up_does_not_stop_the_close(capsys):
    with FakeBridge() as fake:
        with _linked(fake) as link:
            bench._begin(link)
            bench._open_session(link, 1)
            link.cleaning = True
            fake.lose = 2
            link.request(Session(False))
            assert "WARN 2 messages from the bridge were lost" in link.out.getvalue()


@pytest.mark.parametrize("stale", [
    lambda: encode(Scale(7, 1, 1, 0), 900),                     # a whole frame for the program before
    lambda: encode(Ack(1, 5), 901),
    lambda: encode(Scale(7, 1, 1, 0), 900)[:9] + b"\0",        # one cut short
])
def test_what_comes_before_the_hello_ack_was_for_another_program(stale):
    with FakeBridge() as fake:
        with _linked(fake) as link:
            os.write(fake.master, stale())
            bench._begin(link)
            link.pump(0.5)
            assert link.state is not None
