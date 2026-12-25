"""The rehearsal (wl_xarcade/rehearse.py): that it sees what is wrong, and a short one with every kind of fault."""

import io
import json
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from collections import Counter

import pytest

from camera_build import binary
from wl_xarcade import rehearse
from wl_xarcade.bridge import protocol
from wl_xarcade.bridge.protocol import RewardEnd
from wl_xarcade.faceid.feed import Drank
from wl_xarcade.rehearse import S, Board, Done, Event, Host, Reward, Word, problems

T = 1000 * S


def drank(r, result="animal", animal="a01", reason=None):
    return Drank(r.n, r.at, result, animal, (animal,) if animal else (), False, 0.97 if animal else None, reason, "r1", (1, 2))


@pytest.fixture
def run():
    """Two good rewards, of two pulses and one, and a code before each."""
    rewards = [Reward(1, 2, T, 1, "yes", T + 2 * S), Reward(2, 1, T + 10 * S, 1, "yes", T + 11 * S)]
    for r in rewards:
        r.answers = [drank(r)]
    events = [Event(T - S, "code", "0x0001"), Event(T + 1, "rise", "1"), Event(T + 2, "rise", "2"), Event(T + 3, "delivered", "1"), Event(T + 4, "delivered", "2"),
              Event(T + 9 * S, "code", "0x0002"), Event(T + 10 * S + 1, "rise", "3"), Event(T + 10 * S + 2, "delivered", "3")]
    return {"rewards": rewards, "words": [Word(1, True), Word(2, True)], "events": events, "strange": [], "done": [Done("a fault", T + 3 * S, T + 4 * S)], "ended": T + 20 * S}


def test_a_good_run_has_no_problem(run):
    assert problems(**run) == []


def result(n, asked, sent, confirmed, end):
    return protocol.Reward(7, n, asked, sent, confirmed, end, 0, 0, 1, 1, 1)


@pytest.mark.parametrize("change, says", [
    (lambda r: setattr(r["rewards"][0], "result", result(1, 2, 2, 2, RewardEnd.DONE)), None),
    (lambda r: (setattr(r["rewards"][0], "result", result(1, 2, 2, 2, RewardEnd.DONE)), r["events"].__setitem__(4, Event(T + 4, "dropped", "2"))),
     "the board confirmed 2 doses of reward 1, and the pump gave 1"),
    (lambda r: setattr(r["rewards"][0], "result", result(1, 2, 1, 1, RewardEnd.DONE)), "the board says it sent 1 pulses for reward 1, and 2 came"),
    (lambda r: setattr(r["rewards"][0], "result", result(1, 2, 3, 2, RewardEnd.STOPPED)), "the board says it sent 3 pulses for reward 1, and 2 came"),
    (lambda r: r["events"].insert(3, Event(T + 3, "rise", "9")), "3 pulses waited at the pump at once"),
    (lambda r: setattr(r["rewards"][0], "stopped_at", T + 1), "a pulse came after reward 1 had been stopped"),
    (lambda r: (setattr(r["rewards"][0], "given", "uncertain"), r["done"].insert(0, Done("x", T, T + 1))),
     "the result of reward 1 never came, and the board had not been reset"),
])
def test_what_the_board_says_is_held_against_the_pump(run, change, says):
    change(run)
    told = problems(**run)
    assert any(says in p for p in told) if says else told == [], told


def test_a_stopped_reward_whose_pulses_were_all_confirmed_is_no_failure(run):
    late = Reward(3, 9, T + 13 * S, 1, "uncertain", T + 14 * S, [], [], 7, result(3, 9, 1, 1, RewardEnd.STOPPED), T + 13 * S + 9)
    late.answers = [drank(late)]
    run["rewards"].append(late)
    run["events"] += [Event(T + 13 * S + 1, "rise", "4"), Event(T + 13 * S + 2, "delivered", "4")]
    assert problems(**run) == []
    late.result = result(3, 9, 1, 0, RewardEnd.STOPPED)
    assert problems(**run) == ["reward 3 of 9 pulses, recorded as given: uncertain, and nothing had been done to the board"]


def test_a_result_that_a_reset_took_is_missed_by_nobody(run):
    run["rewards"][0].given = "uncertain"
    run["done"].insert(0, Done("the board resets", T, T + 1))
    run["events"].insert(5, Event(T + 5, "reset", ""))
    assert problems(**run) == []


def a_host(board, tmp_path, monkeypatch, k, seconds):
    monkeypatch.setattr(Host, "_size", lambda self, link: k)
    monkeypatch.setattr(rehearse, "STOP_ONE_IN", 10 ** 9)
    host = Host(board.port, str(tmp_path / "none"), io.StringIO(), 1)
    monkeypatch.setattr(rehearse, "SETTLE_S", 0.0)
    thread = threading.Thread(target=host.run, args=(time.monotonic() + seconds,))
    thread.start()
    return host, thread


def until(pred, seconds=20):
    end = time.monotonic() + seconds
    while not pred():
        assert time.monotonic() < end, "waited in vain"
        time.sleep(0.01)


def test_the_host_learns_after_a_cut_what_became_of_its_reward(tmp_path, monkeypatch):
    with Board(tmp_path / "port") as board:
        host, thread = a_host(board, tmp_path, monkeypatch, 30, 6)
        until(lambda: sum(e.what == "delivered" for e in board.events) == 4)
        board.tell("unplug")
        time.sleep(0.2)
        board.tell("plug")
        thread.join()
    first, second = host.rewards[:2]
    assert first.given == "uncertain" and first.result.end == RewardEnd.PORT_CLOSED and 4 <= first.result.confirmed == first.result.sent <= 7
    assert second.n == 2 and second.given == "yes"


def test_the_host_clears_an_anomaly_and_goes_on(tmp_path, monkeypatch):
    with Board(tmp_path / "port") as board:
        board.tell("line cut")
        host, thread = a_host(board, tmp_path, monkeypatch, 3, 6)
        until(lambda: host.rewards and host.rewards[0].result)
        board.tell("line ok")
        thread.join()
    assert host.rewards[0].result.end == RewardEnd.NOT_CONFIRMED and host.rewards[0].given == "uncertain"
    assert host.rewards[-1].given == "yes" and not host.faults


def test_the_host_keeps_to_the_minute_limit_by_itself(tmp_path):
    host = Host(tmp_path / "port", str(tmp_path / "none"), io.StringIO(), 1)
    now = time.monotonic_ns()
    host.rewards = [Reward(1, 137, now - 80 * S, 1, "yes", now - 70 * S), Reward(2, 100, now - 30 * S, 1, "yes", now - 20 * S), Reward(3, 60, now - 5 * S, 2)]
    assert host._room(275) == 275 - 160
    host.rewards[1].result = result(2, 100, 2, 0, RewardEnd.NOT_CONFIRMED)      # the board counts what it sent
    assert host._room(275) == 275 - 62


def test_a_restarted_host_asks_nothing_more_of_its_last_rewards(run):
    run["rewards"][0].answers = []
    run["rewards"][1].life = 2
    assert problems(**run) == []


@pytest.mark.parametrize("change, says", [
    (lambda r: r["events"].insert(3, Event(T + 3, "rise", "9")), "reward 1 of 2 pulses, recorded as given: yes, had 3"),
    (lambda r: r["events"].insert(0, Event(T - 2 * S, "rise", "9")), "before any reward"),
    (lambda r: setattr(r["rewards"][0], "given", "no"), "recorded as given: no, had 2"),
    (lambda r: r["events"].pop(4), "reward 1 of 2 pulses, recorded as given: yes, was not all delivered"),
    (lambda r: r["events"].__setitem__(4, Event(T + 4, "cut", "2")), "was not all delivered"),
    (lambda r: setattr(r["rewards"][0], "end_at", T + 3), "was not all delivered"),
    (lambda r: r["events"].append(Event(T + 11 * S, "delivered", "3")), "pulse 3 was delivered and delivered"),
    (lambda r: r["events"].append(Event(T + 11 * S, "code", "0x0002")), "code 0x0002 came out 2 times"),
    (lambda r: r["events"].pop(0), "code 0x0001 came out 0 times"),
    (lambda r: r["events"].append(Event(T + 11 * S, "code", "0x0077")), "code 0x0077 came out 1 times, asked for 0"),
    (lambda r: r["rewards"][1].answers.clear(), "reward 2 never had an answer"),
    (lambda r: r["rewards"][0].answers.append(drank(r["rewards"][0], "not_judged", None, "restarted")), "reward 1 was answered in 2 ways"),
    (lambda r: r["rewards"][0].answers.__setitem__(0, drank(r["rewards"][0], "nobody", None)), "reward 1: the camera says nobody"),
    (lambda r: r["rewards"][0].answers.__setitem__(0, drank(r["rewards"][0], animal="a02")), "reward 1: the camera says animal a02"),
    (lambda r: r["strange"].append("x"), "should not have: x"),
    (lambda r: r.update(done=[Done("a fault", T, T + 12 * S)], ended=T + 60 * S), 'after "a fault" no reward worked for 48 s')])
def test_each_thing_that_can_be_wrong_is_told(run, change, says):
    change(run)
    assert any(says in p for p in problems(**run)), problems(**run)


def test_what_nobody_caused_is_a_problem_and_near_a_fault_it_is_not(run):
    """The board's fault lasts from T + 3 s until the next good reward ends, at T + 11 s."""
    run["links"] = [(T + 5 * S, "no answer")]
    assert problems(**run) == []
    run["links"] = [(T + 12 * S, "no answer")]
    assert problems(**run) == ["the link failed, and nothing had been done to it: no answer"]
    run["links"] = []
    for given in ("uncertain", "no"):
        late = Reward(3, 1, T + 13 * S, 1, given, T + 14 * S)
        late.answers = [drank(late)]
        assert problems(**{**run, "rewards": [*run["rewards"], late]}) == [f"reward 3 of 1 pulses, recorded as given: {given}, and nothing had been done to the board"]
        during = Reward(2, 1, T + 5 * S, 1, given, T + 6 * S)
        during.answers = [drank(during)]
        assert problems(**{**run, "rewards": [run["rewards"][0], during, run["rewards"][1]]}) == []
    run["done"] = [Done("a fault", T + 3 * S, T + 4 * S, ("camera",))]
    run["links"] = [(T + 5 * S, "no answer")]
    assert len(problems(**run)) == 1


@pytest.mark.parametrize("reason", ["restarted", "camera_stopped", "cut_short"])
def test_a_camera_that_does_not_answer_needs_a_cause(run, reason):
    run["rewards"][1].answers = [drank(run["rewards"][1], "not_judged", None, reason)]
    assert problems(**run) == [f"reward 2: the camera says not_judged {reason}, and nothing had been done to it"]
    run["done"].append(Done("the camera's fault", T + 9 * S, T + 9 * S + 1, ("camera",)))
    assert problems(**run) == []
    run["ended"] = T + 60 * S
    assert problems(**run) == ["no reward worked for 49 s, and nothing had been done to the board",
                               'after "the camera\'s fault" the camera program judged no reward for 51 s']


def test_a_camera_that_was_lost_is_a_cause(run):
    run["rewards"][1].answers = [drank(run["rewards"][1], "not_judged", None, "camera_stopped")]
    run["losses"] = [T + 10 * S]
    assert problems(**run) == []


def test_a_computer_too_busy_is_a_cause_unless_it_excuses_much(run):
    third = Reward(3, 1, T + 13 * S, 1, "uncertain", T + 14 * S)
    third.answers = [drank(third)]
    run["rewards"].append(third)
    run["stalls"] = [(T + 13 * S, T + 14 * S)]
    assert problems(**run) == ["this computer was too busy: that alone excuses 1 of 3 rewards and 0 failures of the links, so the run shows little"]
    for n in range(4, 12):
        r = Reward(n, 0, T + (2 * n + 7) * S, 1, "yes", T + (2 * n + 8) * S)
        r.answers = [drank(r)]
        run["rewards"].append(r)
    run["ended"] = T + 40 * S
    assert problems(**run) == []


def many(run, n, at):
    """`n` more good rewards, 2 s apart."""
    for i in range(n):
        r = Reward(len(run["rewards"]) + 1, 0, at + 2 * i * S, 1, "yes", at + (2 * i + 1) * S)
        r.answers = [drank(r)]
        run["rewards"].append(r)
    run["ended"] = at + 2 * n * S


@pytest.mark.parametrize("why", ["a frame from the bridge did not decode (crc)", "2 messages from the bridge were lost before State", "Nack(CODE_REFUSED) for Code"])
def test_a_busy_computer_excuses_a_missed_heartbeat_and_nothing_else(run, why):
    many(run, 10, T + 16 * S)
    run["stalls"], excused = [(T + 13 * S, T + 14 * S)], Counter()
    run["links"] = [(T + 15 * S, "Nack(NOT_ARMED) for Dose"), (T + 15 * S, "no answer to Dose")]
    assert problems(**run, excused=excused) == [] and excused == {"links": 2, "rewards": 0}
    run["links"] = [(T + 15 * S, why)]
    assert problems(**run) == [f"the link failed, and nothing had been done to it: {why}"]


def test_a_busy_computer_excuses_only_the_seconds_after_it(run):
    """One stall, and then nothing works for minutes: a failure must not make its own excuse longer."""
    run["stalls"] = [(T + 13 * S, T + 14 * S)]
    run["links"] = [(T + (14 + i) * S, "Nack(NOT_ARMED) for Dose") for i in range(100)]
    run["ended"] = T + 120 * S
    told = problems(**run)
    assert "the link failed, and nothing had been done to it: Nack(NOT_ARMED) for Dose (94 times)" in told
    assert "no reward worked for 109 s, and nothing had been done to the board" in told
    assert "the camera program judged no reward for 110 s, and nothing had been done to it" in told
    assert "this computer was too busy: that alone excuses 0 of 2 rewards and 6 failures of the links, so the run shows little" in told


def test_the_camera_program_may_not_close_its_connection_without_a_cause(run):
    run["drops"] = [T + 5 * S, T + 6 * S]
    assert problems(**run) == ["the camera program's connection ended, and nothing had been done to it (2 times)"]
    run["done"].append(Done("the camera's fault", T + 4 * S, T + 5 * S, ("camera",)))
    assert problems(**run) == []


def test_an_answer_that_comes_late_is_told(run):
    """The first reward is judged until T + 5 s, 3 s after its end. An answer may take 2 s, and one more is allowed."""
    first = run["rewards"][0]
    first.heard = [(T + 8 * S, T - S)]
    assert problems(**run) == []
    first.heard = [(T + 9 * S, T - S)]
    assert problems(**run) == ["the camera's answer to reward 1 came 2.0 s later than it may"]
    run["stalls"] = [(T + 6 * S, T + 8 * S)]
    assert problems(**run) == []
    run["stalls"] = [(T + 16 * S, T + 18 * S)]
    assert len(problems(**run)) == 1
    first.heard = [(T + 9 * S, T + 7 * S)]                  # it had not been connected until then
    assert problems(**run) == []


def test_what_happens_after_an_answer_was_due_does_not_excuse_it(run):
    run["rewards"][0].heard = [(T + 15 * S, T - S)]         # it was due by T + 8 s
    run["losses"] = [T + 13 * S]
    many(run, 3, T + 14 * S)
    assert problems(**run) == ["the camera's answer to reward 1 came 8.0 s later than it may"]
    run["losses"] = [T + 7 * S]
    assert problems(**run) == []


def test_a_stall_that_two_saw_counts_once(run):
    run["rewards"][0].given, run["rewards"][0].k, run["done"] = "uncertain", 3, [Done("a fault", T, T + 1)]
    run["rewards"][0].result = result(1, 3, 3, 3, RewardEnd.NO_HEARTBEAT)
    run["events"][5:5] = [Event(T + 8 * S, "rise", "7"), Event(T + 8 * S + 1, "delivered", "7")]
    run["stalls"] = [(T + 3 * S, T + 6 * S), (T + 4 * S, T + 7 * S)]
    assert problems(**run) == ["pulse 7 came 6.0 s after reward 1 had ended"]


def test_a_pulse_long_after_its_reward_had_ended_is_told(run):
    run["rewards"][0].given, run["done"] = "uncertain", [Done("a fault", T, T + 1)]
    run["rewards"][0].k, run["rewards"][0].result = 3, result(1, 3, 3, 3, RewardEnd.NO_HEARTBEAT)
    run["events"][5:5] = [Event(T + 2 * S + S // 2, "rise", "7"), Event(T + 2 * S + S // 2, "delivered", "7")]
    assert problems(**run) == []
    run["events"][5:7] = [Event(T + 8 * S, "rise", "7"), Event(T + 8 * S + 1, "delivered", "7")]
    assert problems(**run) == ["pulse 7 came 6.0 s after reward 1 had ended"]
    run["stalls"] = [(T + 15 * S, T + 23 * S)]              # a long one, and at another time
    assert problems(**run) == ["pulse 7 came 6.0 s after reward 1 had ended"]
    run["stalls"] = [(T + 2 * S, T + 8 * S)]
    assert problems(**run) == []


def test_a_pulse_that_nothing_became_of_is_told(run):
    run["rewards"][0].given, run["done"] = "uncertain", [Done("a fault", T, T + 1)]
    run["rewards"][0].result = result(1, 2, 2, 1, RewardEnd.WENT_DARK)
    del run["events"][4]
    assert problems(**run) == ["what became of pulse 2 is not known"]


def test_a_dose_line_that_is_high_too_long_or_short_is_told(run):
    run["events"] += [Event(T + 12 * S, "rise", "8", 5_000), Event(T + 12 * S, "fall", "", 15_000), Event(T + 12 * S, "delivered", "8")]
    run["rewards"][1].k, run["rewards"][1].end_at = 2, T + 12 * S
    assert problems(**run) == []
    run["events"][-2] = Event(T + 12 * S, "fall", "", 14_000)
    assert problems(**run) == ["pulse 8 lasted 9.0 ms, not 10"]
    run["events"][-2:-2] = [Event(T + 12 * S, "reset", "")]
    assert problems(**run) == []


def test_codes_out_of_order_are_told(run):
    run["events"][0], run["events"][5] = Event(T - S, "code", "0x0002"), Event(T + 9 * S, "code", "0x0001")
    assert problems(**run) == ["the codes did not come out in the order they were asked for"]


def test_a_part_that_ended_by_itself_is_told(run):
    run["died"] = ["the camera program ended by itself: -11"]
    assert problems(**run) == run["died"]


def day_of(tmp_path, frames, kept=True):
    day = tmp_path / "2027-01-15"
    day.mkdir()
    if kept:
        (day / "kept.csv").write_text("run,frame,mono_ns,utc_ns,why,reward\nr1,1,1,1,reward,1\n")
        (day / "r1-00000001.jpg").write_bytes(b"\xff\xd8 whole \xff\xd9")
    (day / "20270115T000000Z-r1.csv").write_text("frame,mono_ns\n" + "".join(f"{f},1\n" for f in frames))
    return rehearse.picture_problems(tmp_path)


def test_no_pictures_and_frames_told_twice_are_problems(tmp_path):
    assert rehearse.picture_problems(tmp_path / "none") == ["no frame is in any log", "no picture was kept"]
    for name in "abcd":
        (tmp_path / name).mkdir()
    assert day_of(tmp_path / "a", [0, 1, 2]) == []
    assert day_of(tmp_path / "b", [0, 1, 1, 3]) == ["20270115T000000Z-r1.csv misses 1 frames", "20270115T000000Z-r1.csv has frame 1 after 1"]
    assert day_of(tmp_path / "c", []) == ["no frame is in any log"]
    assert day_of(tmp_path / "d", [0, 1], kept=False) == ["no picture was kept"]


def test_a_broken_picture_has_no_number_and_is_no_missing_frame(tmp_path):
    for name in "abc":
        (tmp_path / name).mkdir()
    assert day_of(tmp_path / "a", [0, 1, "", 3]) == ["20270115T000000Z-r1.csv has 1 broken pictures"]       # the simulated camera sends none
    assert day_of(tmp_path / "b", [0, "", 3, 4]) == ["20270115T000000Z-r1.csv misses 1 frames", "20270115T000000Z-r1.csv has 1 broken pictures"]
    assert day_of(tmp_path / "c", ["", 1, 2, "", 4, 6]) == ["20270115T000000Z-r1.csv misses 1 frames", "20270115T000000Z-r1.csv has 2 broken pictures"]


def test_a_picture_that_is_not_whole_and_a_missing_frame_are_told(tmp_path):
    day = tmp_path / "2027-01-15"
    day.mkdir()
    (day / "kept.csv").write_text("run,frame,mono_ns,utc_ns,why,reward\nr1,1,1,1,reward,1\nr1,2,1,1,reward,1\nr1,3,1,1,reward,1\n")
    (day / "r1-00000001.jpg").write_bytes(b"\xff\xd8 whole \xff\xd9")
    (day / "r1-00000002.jpg").write_bytes(b"\xff\xd8 cut")
    (day / "20270115T000000Z-r1.csv").write_text('# {"start": {}}\nframe,mono_ns\n0,1\n1,2\n4,3\n# {"stop": {}}\n')
    assert rehearse.picture_problems(tmp_path) == ["20270115T000000Z-r1.csv misses 2 frames", "r1-00000002.jpg is listed and is not a whole picture",
                                                   "r1-00000003.jpg is listed and is not a whole picture"]


@pytest.mark.parametrize("names", [
    ["the board's cable is pulled for 0.3 s", "the camera program is killed", "the host's program dies"],
    ["the board resets", "the camera program is told to stop, and started 5 s later", "the recorder's barcode stops for 5 s"],
    ["the pump is stuck for 8 s", "the camera program hangs for 4 s", "the board's cable is pulled for 3 s"],
    ["the pump gets no pulses for 5 s"]], ids=["one", "two", "three", "four"])
def test_a_short_rehearsal_with_faults_ends_well(tmp_path, names, monkeypatch):
    monkeypatch.setattr(rehearse, "BACK_LIMIT_S", 15.0)
    report, wrong = rehearse.rehearse(tmp_path / "out", program=binary("kiosk-camera"), minutes=0.75, seed=5, every_s=4.0, names=names)
    assert wrong == [], report
    record = json.loads((tmp_path / "out" / "record.json").read_text())
    assert {f[0] for f in record["faults"]} == set(names) and len(record["rewards"]) >= 5


@pytest.mark.parametrize("break_it, says", [
    (lambda b, c, h: b.tell("lose 2"), "the link failed, and nothing had been done to it: 2 messages"),
    (lambda b, c, h: b.tell("garble"), "the link failed, and nothing had been done to it: a frame from the bridge did not decode"),
    (lambda b, c, h: b.run.kill(), "the simulated board ended by itself: -9"),
    (lambda b, c, h: c.run.kill(), "the camera program ended by itself: -9"),
    (lambda b, c, h: h.feed.sock.shutdown(socket.SHUT_RD), "the camera program's connection ended, and nothing had been done to it"),
], ids=["lost messages", "a garbled message", "a dead board", "a dead camera program", "a closed connection"])
def test_a_rehearsal_in_which_something_breaks_by_itself_says_so(tmp_path, monkeypatch, break_it, says):
    done = []

    def once(board, camera, host):
        if not done:
            done.append(1)
            break_it(board, camera, host)
    monkeypatch.setattr(rehearse, "BACK_LIMIT_S", 12.0)
    monkeypatch.setitem(rehearse.FAULTS, "nothing that is known", (once, ()))
    report, wrong = rehearse.rehearse(tmp_path / "out", program=binary("kiosk-camera"), minutes=0.35, seed=5, every_s=5.0, names=["nothing that is known"])
    assert any(says in w for w in wrong), report
    assert "**0 problems" not in report


def test_a_rehearsal_that_can_cause_no_more_faults_says_so(tmp_path, monkeypatch):
    """A computer without `ps`: the thread that causes the faults ended there, and the report had no problem."""
    def no_ps(pid):
        raise FileNotFoundError(2, "No such file or directory", "ps")
    monkeypatch.setattr(rehearse, "BACK_LIMIT_S", 6.0)
    monkeypatch.setattr(rehearse, "memory_mb", no_ps)
    _, wrong = rehearse.rehearse(tmp_path / "out", program=binary("kiosk-camera"), minutes=0.2, seed=3, every_s=1.0, names=["the board resets"])
    assert [w for w in wrong if "'ps'" in w], wrong


def test_told_to_stop_it_leaves_nothing_running(tmp_path):
    run = subprocess.Popen([sys.executable, "-m", "wl_xarcade.rehearse", tmp_path / "out", "--minutes", "5", "--seed", "1", "--kiosk-camera", binary("kiosk-camera")],
                           cwd=rehearse.ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def mine():
        # pgrep, not a list of all by ps: on a busy Mac that one hung for minutes (2026-12-24), and the rehearsal ended by itself meanwhile
        return subprocess.run(["pgrep", "-f", f"kiosk-camera --settings {re.escape(str(tmp_path))}"], capture_output=True, text=True, timeout=30).stdout.split()
    end = time.monotonic() + 60
    while not mine():
        assert run.poll() is None and time.monotonic() < end
        time.sleep(0.2)
    run.send_signal(signal.SIGTERM)
    assert run.wait(60) != 0 and not mine()
