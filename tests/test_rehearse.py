"""The rehearsal (wl_xarcade/rehearse.py): that it sees what is wrong, and a short one with every kind of fault."""

import json

import pytest

from camera_build import binary
from wl_xarcade import rehearse
from wl_xarcade.faceid.feed import Drank
from wl_xarcade.rehearse import S, Done, Event, Reward, Word, problems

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
    ["the pump is stuck for 8 s", "the camera program hangs for 4 s", "the board's cable is pulled for 3 s"]], ids=["one", "two", "three"])
def test_a_short_rehearsal_with_faults_ends_well(tmp_path, names, monkeypatch):
    monkeypatch.setattr(rehearse, "BACK_LIMIT_S", 15.0)
    report, wrong = rehearse.rehearse(tmp_path / "out", program=binary("kiosk-camera"), minutes=0.75, seed=5, every_s=4.0, names=names)
    assert wrong == [], report
    record = json.loads((tmp_path / "out" / "record.json").read_text())
    assert {f[0] for f in record["faults"]} == set(names) and len(record["rewards"]) >= 5
