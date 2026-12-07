"""wl_touchtrain.bench against a fake bridge on a pty (tests/fake_bridge.py).

The fake answers as the policy oracle does, so a passing command here is one
that speaks the interface note's host contract (docs/wl-xcon-interface-note.md):
Hello first, heartbeats while the port is open, re-arm by close then open,
answers matched by seq, and every Nack a fault.
"""

from __future__ import annotations

import fcntl
import os

import pytest

from wl_touchtrain import bench
from wl_touchtrain.bridge.protocol import (
    T_CODE, T_DOSE, Code, Dose, Heartbeat, Hello, NackReason, Session,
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
    assert "HelloAck proto=1 fw=0 board_rev=1" in out
    assert "PASS" in out


def test_an_unknown_proto_is_refused_and_nothing_more_is_sent(capsys):
    with FakeBridge(hello_proto=2) as fake:
        assert run(fake, "dose", "3") == bench.EXIT_REFUSED
    assert fake.received_names() == ["Hello"]
    assert "proto=2" in capsys.readouterr().out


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
        assert run(fake, "open", "--hold", "0.6") == 0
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


def test_code_with_session_floods_inside_an_open_session_and_checks_the_scales(capsys):
    # firmware/README.md's tick-duration row: codes, a session and the scale
    # stream at once, from the one process that may hold the port.
    with FakeBridge(scale_hz=200) as fake:
        assert run(fake, "code", "0xA5A5", "0x5A5A", "--repeat", "50", "--session") == 0
    assert fake.strobed == [0xA5A5, 0x5A5A] * 50
    assert sessions(fake) == [False, True, False]
    out = capsys.readouterr().out
    assert "samples, index 0.." in out and "PASS code" in out


def test_code_with_session_faults_on_a_skipped_scale_index(capsys):
    with FakeBridge(scale_hz=200, skip_scale_index=3) as fake:
        assert run(fake, "code", "1", "--repeat", "200", "--session") == bench.EXIT_FAULT
    assert "UNALIGNABLE" in capsys.readouterr().out


def test_a_code_outside_u16_is_a_usage_error():
    with FakeBridge() as fake:
        with pytest.raises(SystemExit) as e:
            run(fake, "code", "0x10000")
        assert e.value.code == 2
    assert fake.received == []


def test_dose_queues_k_pulses_and_waits_for_them_before_closing(capsys):
    with FakeBridge() as fake:
        assert run(fake, "dose", "3") == 0
    assert fake.dose_rises == 3
    doses = [m for _, _, m in fake.received if isinstance(m, Dose)]
    assert doses == [Dose(3)]
    assert sessions(fake) == [False, True, False]
    assert "Ack" in capsys.readouterr().out


@pytest.mark.parametrize("k", ["0", "16"])
def test_dose_outside_1_to_15_is_a_usage_error(k):
    with FakeBridge() as fake:
        with pytest.raises(SystemExit):
            run(fake, "dose", k)
    assert fake.received == []


def test_heartbeat_off_disarms_within_a_second_and_dose_is_nacked_until_open(capsys):
    with FakeBridge() as fake:
        assert run(fake, "heartbeat-off", "--dose", "3") == 0
    assert fake.dose_rises == 3          # the queued doses had started before the loss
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


def test_scale_dump_counts_a_contiguous_run_and_writes_csv(tmp_path, capsys):
    csv = tmp_path / "scale.csv"
    with FakeBridge(scale_hz=200) as fake:
        assert run(fake, "scale-dump", "--seconds", "0.6", "--out", str(csv)) == 0
    rows = csv.read_text().splitlines()
    assert rows[0] == "t_host_s,index,ch0,ch1,status"
    idx = [int(r.split(",")[1]) for r in rows[1:]]
    assert len(idx) > 50
    assert idx == list(range(len(idx)))
    assert f"{len(idx)} samples" in capsys.readouterr().out


def test_scale_dump_marks_a_skipped_index_unalignable(capsys):
    with FakeBridge(scale_hz=200, skip_scale_index=5) as fake:
        assert run(fake, "scale-dump", "--seconds", "0.4") == bench.EXIT_FAULT
    assert "UNALIGNABLE" in capsys.readouterr().out
    assert not fake.state.session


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
        assert run(fake, "dose", "2") == bench.EXIT_FAULT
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


# -- the lock -------------------------------------------------------------

def test_refuses_to_start_when_another_process_holds_the_lock(capsys):
    with FakeBridge() as fake:
        holder = os.open(fake.path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            fcntl.flock(holder, fcntl.LOCK_EX | fcntl.LOCK_NB)
            assert run(fake, "dose", "3") == bench.EXIT_BUSY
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
