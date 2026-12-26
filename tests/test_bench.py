"""wl_xarcade.bench against a fake bridge on a pty (tests/fake_bridge.py).

The fake answers as the policy oracle does, so a passing command here is one
that speaks the interface note's host contract (docs/wl-xcon-interface-note.md):
Hello first, heartbeats while the port is open, re-arm by close then open,
answers matched by seq, and every Nack a fault.
"""

from __future__ import annotations

import dataclasses
import fcntl
import json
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
    assert "HelloAck proto=4 fw=0 board_rev=2 most_doses=137 most_a_minute=275 boot=7" in out
    assert "PASS" in out


def test_an_unknown_proto_is_refused_and_nothing_more_is_sent(capsys):
    with FakeBridge(hello_proto=1) as fake:
        assert run(fake, "dose", "3") == bench.EXIT_REFUSED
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


def test_open_on_a_port_a_previous_process_left_open_closes_first(capsys):
    """Restart recovery (note §1 and §4; ruling R62). A process that died without closing leaves the bridge's session open
    if the port's closing did not show (R112; this fake does not hear it). An open sent straight after Hello would be
    Nack(BAD_ARG), a fault. _open_session closes first, so the open is legal: it is the note's reference host for the rule.
    The old reward ends CLOSED, and its result is told."""
    fake = FakeBridge()
    st = fake.state
    for seq, msg in enumerate([Session(True), Heartbeat(), Dose(4, 5)], start=1):
        st, _ = policy_tick(st, PolicyInputs(fake._last_us, (seq, msg)))
    fake.state = st
    assert st.session and st.armed and st.unsent == 4
    with fake:
        assert run(fake, "open", "--hold", "0.6") == 0
    assert sessions(fake) == [False, True, False]
    assert not [m for m in fake.answers if isinstance(m, Nack)]
    out = capsys.readouterr().out
    assert "PASS open" in out and "Reward 4: CLOSED" in out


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


def test_dose_waits_for_the_rewards_result_before_closing(capsys):
    with FakeBridge() as fake:
        assert run(fake, "dose", "3") == 0
    assert fake.dose_rises == 3
    doses = [m for _, _, m in fake.received if isinstance(m, Dose)]
    assert doses == [Dose(1, 3)]
    assert sessions(fake) == [False, True, False]
    out = capsys.readouterr().out
    assert "Reward 1: DONE, asked 3, sent 3, confirmed 3" in out and "PASS dose: reward 1, DONE, 3 of 3" in out


@pytest.mark.parametrize("k", ["0", "256"])
def test_dose_outside_1_to_255_is_a_usage_error(k):
    with FakeBridge() as fake:
        with pytest.raises(SystemExit):
            run(fake, "dose", k)
    assert fake.received == []


def test_heartbeat_off_disarms_within_a_second_and_dose_is_nacked_until_open(capsys):
    with FakeBridge() as fake:
        assert run(fake, "heartbeat-off", "--dose", "3") == 0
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
    # it is asked for 0.5 s into the silence, and 15 doses need 0.9 s, so the
    # loss at 1 s must drop the rest (note §4).
    with FakeBridge() as fake:
        assert run(fake, "heartbeat-off", "--dose", "15") == 0
    i_dose = next(i for i, (_, _, m) in enumerate(fake.received) if m == Dose(1, 15))
    t_hb = max(t for t, _, m in fake.received[:i_dose] if isinstance(m, Heartbeat))
    t_dose = fake.received[i_dose][0]
    assert t_dose - t_hb >= 0.45
    assert 1 <= fake.dose_rises <= bench._pulses_before(15, 0.5) == 9
    # Every rise is within 1 s of the last heartbeat, plus the fake's tick.
    assert max(fake.dose_rise_times) - t_hb <= 1.0 + 0.01
    out = capsys.readouterr().out
    assert "PASS heartbeat-off" in out and "Reward 1: NO_HEARTBEAT, asked 15" in out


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


# -- protocol 4: rewards, their results, and the pump's light ---------------

def test_the_state_line_prints_every_field_of_state(capsys):
    with FakeBridge() as fake:
        assert run(fake, "open", "--hold", "0.3") == 0
    out = capsys.readouterr().out
    assert "owed=0 unsent=0 witnessed=0 unwitnessed=0 last_witness_us=0 juicer_ready=1 witness_anomaly=0" in out
    assert "armed=1" in out and "witness_fault=0" in out


def test_a_second_run_takes_the_next_number(capsys):
    with FakeBridge() as fake:
        assert run(fake, "dose", "2") == 0
        assert run(fake, "dose", "1") == 0
        assert run(fake, "heartbeat-off", "--dose", "1") == 0
    assert [m for _, _, m in fake.received if isinstance(m, Dose)][:3] == [Dose(1, 2), Dose(2, 1), Dose(3, 1)]


def test_more_than_the_bridge_gives_is_not_asked_for(capsys):
    with FakeBridge() as fake:
        assert run(fake, "dose", "138") == bench.EXIT_FAULT
    assert "138 doses are more than the 137" in capsys.readouterr().out
    assert not [m for _, _, m in fake.received if isinstance(m, Dose)]


def test_a_stopped_reward_passes_with_what_was_sent_confirmed(capsys):
    with FakeBridge() as fake:
        assert run(fake, "dose", "60", "--stop-after", "0.6") == 0
        assert run(fake, "dose", "1", "--stop-after", "0.6") == 0
    out = capsys.readouterr().out
    r = re.search(r"Reward 1: STOPPED, asked 60, sent (\d+), confirmed (\d+)", out)
    assert r and r[1] == r[2] and 5 <= int(r[1]) <= 20
    assert "PASS dose: reward 1, STOPPED" in out and "PASS dose: reward 2, DONE" in out


def test_a_series_gives_its_rewards_and_writes_what_pump_check_reads(tmp_path, capsys):
    out = tmp_path / "s.jsonl"
    with FakeBridge() as fake:
        assert run(fake, "series", "1x3", "4x2", "--out", str(out)) == 0
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert [(r["reward"], r["asked"], r["confirmed"], r["end"]) for r in rows] == [(1, 1, 1, "DONE"), (2, 1, 1, "DONE"), (3, 1, 1, "DONE"), (4, 4, 4, "DONE"), (5, 4, 4, "DONE")]
    assert {"boot", "fw", "sent", "odd_darks", "odd_lights"} <= set(rows[0]) and fake.dose_rises == 11
    assert sessions(fake) == [False, True, False] and "PASS series: 5 rewards, 11 doses" in capsys.readouterr().out


def test_a_series_stops_at_the_first_reward_that_fails_and_keeps_it(tmp_path, capsys):
    out = tmp_path / "s.jsonl"
    with FakeBridge(pump=False) as fake:
        assert run(fake, "series", "3x5", "--out", str(out)) == bench.EXIT_FAULT
    assert [json.loads(line)["end"] for line in out.read_text().splitlines()] == ["NOT_CONFIRMED"] and fake.dose_rises == 2
    assert sessions(fake)[-1] is False
    assert "ended NOT_CONFIRMED: sent 2, confirmed 0. The series stops here" in capsys.readouterr().out


def test_a_series_with_a_reward_too_big_gives_nothing(tmp_path, capsys):
    with FakeBridge() as fake:
        assert run(fake, "series", "1x1", "138x1", "--out", str(tmp_path / "s")) == bench.EXIT_FAULT
    assert fake.dose_rises == 0


def test_a_series_waits_for_room_before_it_asks(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(bench, "_wait_for_room", lambda given, now, k, most: 0.4 if len(given) == 1 else 0.0)
    with FakeBridge() as fake:
        assert run(fake, "series", "1x2", "--out", str(tmp_path / "s")) == 0
    first, second = [t for t, _, m in fake.received if isinstance(m, Dose)]
    assert second - first >= 0.4


@pytest.fixture(autouse=True)
def short_minute(monkeypatch):
    monkeypatch.setattr(bench, "MINUTE_HOST_S", 0.5)


def test_a_series_always_waits_for_a_free_minute_first(tmp_path, capsys):
    """A board that has restarted knows of no reward and has forgotten its minute, so what it says proves nothing."""
    with FakeBridge() as fake:
        assert run(fake, "series", "1x1", "--out", str(tmp_path / "s.jsonl")) == 0
        opened = [t for t, _, m in fake.received if isinstance(m, Session) and m.open][0]
        assert [t for t, _, m in fake.received if isinstance(m, Dose)][0] - opened >= 0.5
    assert "for a free minute" in capsys.readouterr().out


def test_a_series_that_can_not_begin_leaves_no_file(tmp_path, capsys):
    with FakeBridge(hello_proto=3) as fake:
        assert run(fake, "series", "1x1", "--out", str(tmp_path / "s")) != 0
    assert not (tmp_path / "s").exists()


@pytest.mark.parametrize("given, k, wait", [
    ([], 137, 0), ([(10, 137)], 137, 0), ([(10, 137), (30, 137)], 1, 0), ([(10, 137), (30, 137)], 2, 32), ([(10, 137), (30, 137)], 138, 32),
    ([(10, 100), (20, 100), (30, 75)], 75, 32), ([(10, 100), (20, 100), (30, 75)], 101, 42), ([(-30, 275)], 1, 0)])
def test_how_long_a_series_waits_for_room(given, k, wait, monkeypatch):
    monkeypatch.setattr(bench, "MINUTE_HOST_S", 62.0)
    assert bench._wait_for_room(given, 40, k, 275) == wait


@pytest.mark.parametrize("plan", ["15", "0x3", "3x0", "300x1", "x"])
def test_a_plan_that_is_none_is_a_usage_error(plan, tmp_path):
    with pytest.raises(SystemExit) as e:
        bench.main(["series", plan, "--out", str(tmp_path / "s")])
    assert e.value.code == 2 and not (tmp_path / "s").exists()


def test_a_series_never_writes_over_a_file(tmp_path, capsys):
    (tmp_path / "s").write_text("kept")
    with FakeBridge() as fake:
        assert run(fake, "series", "1x1", "--out", str(tmp_path / "s")) != 0
    assert (tmp_path / "s").read_text() == "kept" and fake.dose_rises == 0


@pytest.mark.parametrize("args, change, says", [
    (("dose", "60", "--stop-after", "0.4"), lambda r: {"confirmed": r.confirmed - 1}, "ended STOPPED: sent"),
    (("heartbeat-off", "--dose", "15"), lambda r: {"confirmed": r.confirmed - 1}, "ended NO_HEARTBEAT: sent"),
    (("heartbeat-off", "--dose", "15"), lambda r: {"sent": 10, "confirmed": 10}, "ended NO_HEARTBEAT: sent 10 (at most "),
], ids=["a stopped reward with a dose missing", "a loss with a dose missing", "a pulse after the loss"])
def test_a_result_that_is_not_right_fails_the_run(monkeypatch, capsys, args, change, says):
    real = bench._result
    monkeypatch.setattr(bench, "_result", lambda *a: dataclasses.replace(r := real(*a), **change(r)))
    with FakeBridge() as fake:
        assert run(fake, *args) == bench.EXIT_FAULT
    assert says in capsys.readouterr().out


@pytest.mark.parametrize("late", [0.0, 0.05])
def test_a_pulse_after_the_loss_is_found_also_when_the_request_went_out_late(late, monkeypatch, capsys):
    """How many fit depends on when the request really went: 9 at 0.5 s, 8 from 0.52 s on. A busy computer sends it late."""
    real = bench._result
    monkeypatch.setattr(bench, "_result", lambda *a: dataclasses.replace(real(*a), sent=10, confirmed=10))
    with FakeBridge() as fake:
        assert run(fake, "heartbeat-off", "--dose", "15", "--dose-after", str(0.5 + late)) == bench.EXIT_FAULT
    out = capsys.readouterr().out
    after = int(re.search(r"asked for (\d+) ms after", out).group(1)) / 1000
    said = int(re.search(r"sent 10 \(at most (\d+)\)", out).group(1))
    assert after >= 0.5 + late and said in (bench._pulses_before(15, after - 0.0006), bench._pulses_before(15, after + 0.0006)) and said < 10


def test_a_dark_light_times_out_before_any_dose_is_sent_and_still_closes(capsys):
    with FakeBridge(witness=lambda t: True) as fake:
        assert run(fake, "dose", "3") == bench.EXIT_FAULT
    out = capsys.readouterr().out
    assert ("juicer not ready after 1.5 s: the pump's light is off, the last reward is not over, or its anomaly has not been "
            "cleared (owed=0, witness_anomaly=0)") in out
    assert not [m for _, _, m in fake.received if isinstance(m, Dose)] and fake.dose_rises == 0
    assert sessions(fake)[-1] is False


def test_the_opens_ack_is_logged_with_its_mcu_time(capsys):
    with FakeBridge() as fake:
        assert run(fake, "open", "--hold", "0.1") == 0
    assert re.search(r"Session\(open=True\) seq=\d+: Ack t_mcu_us=\d+", capsys.readouterr().out)


def test_the_dose_waits_for_a_light_that_comes_on_inside_the_window():
    with FakeBridge(witness=lambda t: t < 0.45) as fake:
        assert run(fake, "dose", "3") == 0
    assert fake.dose_rises == 3


def test_heartbeat_off_with_a_dose_also_waits_for_ready(capsys):
    with FakeBridge(witness=lambda t: True) as fake:
        assert run(fake, "heartbeat-off", "--dose", "3") == bench.EXIT_FAULT
    assert "juicer not ready after 1.5 s" in capsys.readouterr().out
    assert not [m for _, _, m in fake.received if isinstance(m, Dose)]
    assert sessions(fake)[-1] is False


def test_a_light_that_stays_on_is_a_fault_and_refuses_until_cleared(capsys):
    with FakeBridge(pump=False) as fake:
        assert run(fake, "dose", "3") == bench.EXIT_FAULT
        out = capsys.readouterr().out
        assert "WARN witness_anomaly=1" in out and "ended NOT_CONFIRMED: sent 2, confirmed 0" in out
        assert sessions(fake)[-1] is False
        assert run(fake, "dose", "1") == bench.EXIT_FAULT
        assert "witness_anomaly=1)" in capsys.readouterr().out
        assert run(fake, "clear", "2") == bench.EXIT_FAULT
        assert "WRONG_REWARD" in capsys.readouterr().out
        assert run(fake, "clear", "1") == 0
        assert not fake.state.anomaly_reward
    assert fake.dose_rises == 2


def test_a_pump_that_goes_dark_during_a_reward_is_a_fault(capsys):
    holder: dict = {}

    def dark(_t: float) -> bool:
        f = holder.get("fake")
        return bool(f and f.dose_rises >= 4)

    with FakeBridge(witness=dark) as fake:
        holder["fake"] = fake
        assert run(fake, "dose", "15") == bench.EXIT_FAULT
    out = capsys.readouterr().out
    assert "ended WENT_DARK" in out and "read the pump's totals" in out and "PASS" not in out
    assert fake.dose_rises == 4 and sessions(fake)[-1] is False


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
            dose_seq = link.send(Dose(1, 1), expect=NackReason.NOT_OPEN)
            nack = link.wait_answer(dose_seq)
            ack = link.wait_answer(code_seq)
    assert type(nack).__name__ == "Nack" and nack.seq == dose_seq
    assert nack.reason == NackReason.NOT_OPEN
    assert type(ack).__name__ == "Ack" and ack.seq == code_seq
    assert fake.dose_rises == 0


def test_every_nack_is_a_fault_and_the_session_is_still_closed(capsys):
    with FakeBridge(force_nack={T_DOSE: NackReason.MINUTE_LIMIT}) as fake:
        assert run(fake, "dose", "2") == bench.EXIT_FAULT
    out = capsys.readouterr().out
    assert "FAULT" in out and "MINUTE_LIMIT" in out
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
            run(fake, "open", "--hold", "5")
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
            run(fake, "scale-dump", "--seconds", "1")
        time.sleep(0.05)
        assert sessions(fake)[-1] is False
        assert not fake.state.session


def test_an_open_whose_ack_is_lost_is_still_closed(capsys):
    # The bridge opened (and the heartbeat after would arm it), but its Ack
    # never came. The fault's clean-up must close it anyway.
    with FakeBridge(mute_open_ack=True) as fake:
        assert run(fake, "--answer-timeout-ms", "80", "open", "--hold", "5") == bench.EXIT_FAULT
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
            run(fake, "open", "--hold", "5")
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
        assert run(fake, "open", "--hold", "5") == bench.EXIT_INTERRUPTED
        time.sleep(0.05)
        assert sessions(fake) == [False, True, False]
        assert not fake.state.session


@pytest.mark.parametrize("sig", [signal.SIGINT, signal.SIGTERM])
def test_a_signal_closes_the_session_before_exit(sig):
    root = Path(__file__).resolve().parents[1]
    with FakeBridge() as fake:
        proc = subprocess.Popen(
            [sys.executable, "-m", "wl_xarcade.bench", "--port", fake.path,
             "open", "--hold", "30"],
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
            bench._open_session(link)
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
