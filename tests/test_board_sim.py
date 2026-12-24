"""The simulated reward board (firmware/host/board_sim.c): the board's own C core behind a pseudo-terminal, for a rehearsal."""

import io
import os
import signal
import subprocess
import time

import pytest

from wl_xarcade import bench
from wl_xarcade.bridge.protocol import Ack, ClearAnomaly, Code, Dose, Heartbeat, Nack, RewardEnd, Session, Stop, decode_frame
from wl_xarcade.rehearse import ROOT, Board


@pytest.fixture
def board(tmp_path):
    with Board(tmp_path / "port") as b:
        yield b


def link(board):
    return bench.Link.open(str(board.port), io.StringIO(), 2.0)


def session(board):
    l = link(board)
    bench._begin(l)
    bench._open_session(l)
    bench._wait_juicer_ready(l)
    return l


def wait(pred, seconds=5):
    end = time.monotonic() + seconds
    while not pred():
        assert time.monotonic() < end, "waited in vain"
        time.sleep(0.01)


def names(board):
    return [e.what for e in board.events]


def test_a_reward_is_asked_for_pumped_and_witnessed(board):
    with session(board) as l:
        l.request(Code(0x1234))
        l.request(Dose(1, 3))
        assert l.wait_for(lambda: l.state.witnessed == 3, 5)
    rises = [e for e in board.events if e.what == "rise"]
    assert [e.arg for e in rises] == ["1", "2", "3"]
    wait(lambda: [e.arg for e in board.events if e.what == "delivered"] == ["1", "2", "3"])
    assert [e.arg for e in board.events if e.what == "code"] == ["0x1234"]


def test_its_clock_is_the_one_this_computer_reads(board):
    before = time.monotonic_ns()
    board.tell("unplug")
    wait(lambda: "unplug" in names(board))
    assert before <= board.events[-1].at <= time.monotonic_ns()


def test_a_pulled_cable_ends_the_link_and_the_board_goes_on(board):
    with session(board) as l:
        board.tell("unplug")
        with pytest.raises(bench.Fault):
            l.pump(3)
    wait(lambda: not board.port.exists())
    time.sleep(1.1)                                     # past the heartbeat's limit
    board.tell("plug")
    wait(board.port.exists)
    with session(board) as l:
        l.request(Dose(1, 1))
        assert l.wait_for(lambda: l.state.witnessed == 1, 5)


def test_a_reset_board_counts_time_from_zero_and_keeps_no_session(board):
    with session(board) as l:
        while l.request(Heartbeat()).t_mcu_us < 3_000_000:
            l.pump(0.2)
        board.tell("reset")
        with pytest.raises(bench.Fault):
            l.pump(15)
    wait(board.port.exists)
    with link(board) as l:
        bench._begin(l)
        assert l.wait_for(lambda: l.state is not None, 3) and not l.state.session
        since = time.monotonic_ns() - next(e.at for e in board.events if e.what == "reset")
        assert l.request(Heartbeat()).t_mcu_us * 1000 <= since + 1_000_000_000


def test_a_stuck_pump_is_told_as_a_fault_and_gives_nothing_until_it_works(board):
    with session(board) as l:
        board.tell("pump stuck")
        assert l.wait_for(lambda: l.state.witness_fault, 15)
        with pytest.raises(bench.Fault, match="JUICER_NOT_READY"):
            l.request(Dose(1, 1))
        board.tell("pump ok")
        assert l.wait_for(lambda: not l.state.witness_fault and l.state.juicer_ready, 15)
    assert "rise" not in names(board) and "delivered" not in names(board)


def test_a_dose_the_pump_was_cut_off_in_is_not_called_delivered(board):
    with session(board) as l:
        l.request(Dose(1, 1))
        wait(lambda: "pumping" in names(board))
        board.tell("pump stuck")
        l.wait_for(lambda: "cut" in names(board), 5)
        l.pump(0.5)
    assert "cut" in names(board) and "delivered" not in names(board)


def test_the_recorder_barcode_can_be_stopped(board):
    with session(board) as l:
        assert l.wait_for(lambda: l.state.recorder_ok, 3)
        board.tell("barcode off")
        assert l.wait_for(lambda: not l.state.recorder_ok, 15)


def test_what_was_said_before_a_port_was_opened_is_not_heard_after(board):
    with session(board) as l:
        l.send(Dose(1, 1))
        time.sleep(0.3)                                 # its answer waits, unread
    time.sleep(0.5)
    fd = os.open(board.port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)       # not bench's opening, which throws away what waits
    try:
        time.sleep(0.5)
        try:
            got = os.read(fd, 4096)
        except BlockingIOError:
            got = b""
    finally:
        os.close(fd)
    said = [decode_frame(f + b"\0") for f in got.split(b"\0")[:-1]]
    assert not any(isinstance(m, tuple) and isinstance(m[1], (Ack, Nack)) for m in said), said


def test_it_ends_with_whoever_started_it(tmp_path):
    b = Board(tmp_path / "port")
    b.__enter__()
    b.run.stdin.close()
    assert b.run.wait(5) == 0 and not b.port.is_symlink()


# Protocol 3 ------------------------------------------------------------------------------------------------------------------------

def test_closing_the_port_stops_the_pulses_not_started_and_ends_the_session(board):
    l = session(board)
    l.request(Dose(1, 15))
    wait(lambda: names(board).count("rise") == 2)
    l.__exit__()                                           # as a program that dies: no Session(open=False)
    wait(lambda: names(board).count("fall") == names(board).count("rise"))
    asked = names(board).count("rise")
    time.sleep(0.5)                                     # far inside the heartbeat's second
    assert asked <= 3 and names(board).count("rise") == asked
    with link(board) as l:
        l.hello()
        assert l.wait_for(lambda: l.state is not None, 1) and not l.state.session


def test_what_was_sent_just_before_a_closing_does_not_reach_the_next_program(board):
    l = session(board)
    l.send(Session(False))
    l.send(Session(True))
    l.send(Heartbeat())
    l.__exit__()
    wait(lambda: "close" in names(board))               # the simulator looks at the port now and then; the real board is told
    with link(board) as l:
        l.hello()
        assert l.wait_for(lambda: l.state is not None, 1) and not l.state.session


def test_a_word_the_output_cannot_take_is_refused(board):
    with session(board) as l:
        board.tell("code refuse")
        wait(lambda: "refusing" in names(board))
        with pytest.raises(bench.Fault, match="CODE_REFUSED"):
            l.request(Code(0x1234))
        l.request(Code(0x1235))                         # only that one
    assert [e.arg for e in board.events if e.what == "code"] == ["0x1235"]


def test_a_lost_message_shows_in_the_number_of_the_next(board):
    with session(board) as l:
        board.tell("lose 3")
        with pytest.raises(bench.Fault, match="3 messages from the bridge were lost"):
            l.pump(3)


def test_a_busy_computer_does_not_keep_a_command_from_it(board):
    """It gets 5 ms in 50. It read a command letter by letter, a pass for each, and fell so far behind that a pass took a second."""
    with link(board) as l:
        bench._begin(l)
        for i in range(60):
            if i == 40:
                board.tell("code refuse")
            os.kill(board.run.pid, signal.SIGSTOP)
            time.sleep(0.045)
            os.kill(board.run.pid, signal.SIGCONT)
            time.sleep(0.005)
    assert "refusing" in names(board)


# Protocol 4 ------------------------------------------------------------------------------------------------------------------------

def test_doses_run_on_with_no_more_than_two_at_the_pump_and_a_rest_after_16(board):
    with session(board) as l:
        l.request(Dose(1, 40))
        r = bench._result(l, 1, 40)
    assert (r.end, r.sent, r.confirmed, r.odd_darks, r.odd_lights) == (RewardEnd.DONE, 40, 40, 0, 0)
    waiting = most = 0
    for e in board.events:
        waiting += (e.what == "rise") - (e.what == "delivered")
        most = max(most, waiting)
    assert most == 2
    given = [e.us for e in board.events if e.what == "delivered"]
    apart = [(b - a) / 1000 for a, b in zip(given, given[1:])]
    assert all(55 <= a <= 125 for a in apart) and sum(a > 90 for a in apart) >= 2          # the rests; the first gap is of a late command
    assert (given[-1] - given[0]) / 39_000 < 75


LATE_PULSE = r"""
#define main simulated_board
#include "board_sim.c"
#undef main

/* A dose ends at 1 s, and the next one's pulse came so long before that. Prints how many doses the pump then says it gave since it stood still. */
int main(int argc, char **argv)
{
    pump.turned = true;
    pump.since_still = 7;
    pump.last = pump.still = 1000000;
    pump_pulse(1000000 + atoi(argv[argc - 1]), 8);
    pump_start();
    fprintf(stderr, "%u", pump.since_still);
}
"""


@pytest.mark.parametrize("came, since_still", [(-8_000, 7), (-100, 7), (20_000, 7), (39_000, 7), (43_000, 0)])
def test_a_pulse_late_in_a_dose_does_not_make_the_pump_forget_its_count(tmp_path, came, since_still):
    """An unsigned number below 0 did: the pump left out its rest after 16, and the board refused a dose that had been given (found by a
    rehearsal on 2026-12-24, in 1 of some 100 long rewards)."""
    host = ROOT / "firmware" / "host"
    (tmp_path / "t.c").write_text(LATE_PULSE)
    core, target = ROOT / "firmware" / "core", ROOT / "firmware" / "target"
    subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-O2", f"-I{core}", f"-I{target}", f"-I{host}", "-o", tmp_path / "t",
                    target / "plat_rx.c", target / "plat_tx.c", core / "bridge_core.c", tmp_path / "t.c"], check=True)
    assert subprocess.run([tmp_path / "t", str(came)], capture_output=True, text=True).stderr == str(since_still)


def test_a_jam_ends_the_reward_in_the_dark_and_the_missing_doses_never_come(board):
    with session(board) as l:
        l.request(Dose(1, 20))
        wait(lambda: names(board).count("delivered") == 4)
        board.tell("pump stuck")
        r = bench._result(l, 1, 20)
        # A dose is confirmed after 18 ms of light: one that the jam cut shorter is not.
        assert r.end == RewardEnd.WENT_DARK and 3 <= r.confirmed <= 5 and not l.state.witness_anomaly
        rises = names(board).count("rise")
        board.tell("pump ok")
        assert l.wait_for(lambda: l.state.juicer_ready, 15)
        l.pump(1.0)
        assert names(board).count("rise") == rises == r.sent
        l.request(Dose(2, 2))
        assert bench._result(l, 2, 2).end == RewardEnd.DONE


def test_pulses_that_never_arrive_refuse_every_reward_until_cleared_also_after_reconnecting(board):
    with session(board) as l:
        board.tell("line cut")
        l.pump(0.2)
        l.request(Dose(1, 5))
        r = bench._result(l, 1, 5)
        assert (r.end, r.sent, r.confirmed) == (RewardEnd.NOT_CONFIRMED, 2, 0)
        board.tell("line ok")
    with link(board) as l:
        bench._begin(l)
        bench._open_session(l)
        assert l.result == r and l.state.witness_anomaly
        with pytest.raises(bench.Fault, match="JUICER_NOT_READY"):
            l.request(Dose(2, 1))
        l.request(ClearAnomaly(1))
        bench._wait_juicer_ready(l)
        l.request(Dose(2, 1))
        assert bench._result(l, 2, 1).end == RewardEnd.DONE


def test_a_stop_ends_the_reward_and_not_the_session(board):
    with session(board) as l:
        l.request(Dose(1, 60))
        wait(lambda: names(board).count("delivered") == 5)
        l.request(Stop())
        rises = names(board).count("rise")
        r = bench._result(l, 1, 60)
        assert r.end == RewardEnd.STOPPED and r.sent == r.confirmed == rises
        l.request(Code(0x1234))
        bench._wait_juicer_ready(l)
        with pytest.raises(bench.Fault, match="REPEATED"):
            l.request(Dose(1, 1))


def test_each_start_of_the_board_has_its_own_number(board):
    with session(board) as l:
        first = l.hello_ack.boot
        l.request(Dose(1, 1))
        bench._result(l, 1, 1)
        board.tell("reset")
        with pytest.raises(bench.Fault):
            l.pump(15)
    wait(board.port.exists)
    with session(board) as l:
        assert l.hello_ack.boot != first and l.result.reward == 0
