"""Which pictures are kept, and that keeping them stops nothing else (camera/src/keep.cpp)."""

import csv
from datetime import datetime, timezone

import pytest

from test_camera_log import MS, S, play

KEEP = {"quality": 90, "training": True, "training_per_s": 2.0, "reward_per_s": 5.0, "unsure_per_s": 0.1, "before_s": 0.5, "after_s": 1.0,
        "min_free_gb": 0.001, "most_waiting": 60}
RATE = {"rate_hz": 50.0, "ring_s": 2.0}


def kept(folder):
    rows = [r for p in sorted(folder.glob("*/kept.csv")) for r in csv.DictReader(p.open())]
    for r in rows:
        r["at"], r["path"] = int(r["mono_ns"]), next(folder.glob("*")) / f"{r['run']}-{int(r['frame']):08d}.jpg"
    return rows


def files(folder):
    return sorted(folder.glob("*/*.jpg"))


def by_timetable(times, gap):
    """The first picture, then the first at or after each next time due; the timetable starts again after a whole gap with none."""
    due, want = times[0], []
    for at in times:
        if at >= due:
            want.append(at)
            due = (due if at - due < gap else at) + gap
    return want


def by_slots(times, gap):
    """The first picture in each slot of the clock."""
    first = {}
    for at in times:
        first.setdefault(at // gap, at)
    return list(first.values())


def test_training_pictures_come_twice_a_second(tmp_path):
    got, [log], _ = play(tmp_path, **RATE, seconds=2.2, keep=KEEP, offer=["training"])
    rows = kept(tmp_path)
    assert len(rows) in (4, 5) and {r["why"] for r in rows} == {"training"} and {r["reward"] for r in rows} == {""}
    assert [r["at"] for r in rows] == by_timetable([g["at"] for g in got], 500 * MS)
    assert [r["path"] for r in rows] == files(tmp_path)
    by_frame = {p.frame: p for p in log.pictures}
    assert all(by_frame[int(r["frame"])].mono_ns == r["at"] for r in rows)


def test_no_training_pictures_with_training_off(tmp_path):
    play(tmp_path, **RATE, keep={**KEEP, "training": False}, offer=["training"])
    assert files(tmp_path) == [] and kept(tmp_path) == []


def test_unsure_pictures_come_once_in_ten_seconds(tmp_path):
    play(tmp_path, **RATE, keep={**KEEP, "training": False}, offer=["unsure"])
    assert [r["why"] for r in kept(tmp_path)] == ["unsure"] and len(files(tmp_path)) == 1


def test_no_unsure_pictures_while_training_keeps_them_anyway(tmp_path):
    play(tmp_path, **RATE, keep=KEEP, offer=["unsure"])
    assert files(tmp_path) == []


def test_a_picture_kept_for_two_reasons_is_one_file_with_two_rows(tmp_path):
    keep = {**KEEP, "training_per_s": 50.0, "reward_per_s": 50.0}
    play(tmp_path, **RATE, keep=keep, offer=["training"], events=[{"t": 0.3, "do": "dose", "n": 1, "at": 0.3}])
    rows = kept(tmp_path)
    both = {r["frame"] for r in rows if r["why"] == "training"} & {r["frame"] for r in rows if r["why"] == "reward"}
    assert len(both) > 10 and len(files(tmp_path)) == len({r["frame"] for r in rows})


def test_a_row_a_power_cut_left_half_written_is_dropped(tmp_path):
    day = tmp_path / f"{datetime.now(timezone.utc):%Y-%m-%d}"
    day.mkdir()
    whole = "run,frame,mono_ns,utc_ns,why,reward\nold,1,2,3,training,\n"
    (day / "kept.csv").write_text(whole + "old,2,3")
    play(tmp_path, **RATE, keep=KEEP, offer=["training"])
    text = (day / "kept.csv").read_text()
    assert text.startswith(whole) and "old,2" not in text and text.count("run,frame") == 1 and text.count("\n") > 3


@pytest.mark.parametrize("told_late_s", [0.0, 0.4])
def test_a_rewards_pictures_begin_before_it_and_end_after_it(tmp_path, told_late_s):
    events = [{"t": 1.0 + told_late_s, "do": "dose", "n": 7, "at": 1.0}, {"t": 1.5, "do": "dose_end", "n": 7, "at": 1.5}]
    _, [log], _ = play(tmp_path, **RATE, seconds=3.2, keep=KEEP, events=events)
    rows = kept(tmp_path)
    assert {(r["why"], r["reward"]) for r in rows} == {("reward", "7")}
    first, last = rows[0]["at"], rows[-1]["at"]
    assert 1.7 * S <= last - first <= 2.0 * S           # 0.5 s before, 0.5 s of reward, 1 s after
    assert [r["at"] for r in rows] == by_slots([p.mono_ns for p in log.pictures if first <= p.mono_ns <= last], 200 * MS)


def test_a_reward_whose_end_never_came_does_not_keep_pictures_for_ever(tmp_path):
    """It counts as ended after 30 s, as in who drank; here, at once, by a dose from long ago."""
    play(tmp_path, **RATE, keep=KEEP, events=[{"t": 0.2, "do": "dose", "n": 1, "at": -31.5}])
    assert files(tmp_path) == []


def test_a_full_disk_stops_the_pictures_and_nothing_else(tmp_path):
    got, [log], said = play(tmp_path, **RATE, keep={**KEEP, "min_free_gb": 1e9}, offer=["training"])
    assert files(tmp_path) == [] and said.count("keeping no pictures") == 1
    assert len(got) > 20 and log.stop["why"] == "asked to stop"


def test_a_slow_disk_loses_pictures_not_memory_or_log_lines(tmp_path):
    keep = {**KEEP, "training_per_s": 50.0, "most_waiting": 5}
    got, [log], said = play(tmp_path, **RATE, keep=keep, offer=["training"], stall_s=1.8, seconds=1.2)
    frames = [p.frame for p in log.pictures]
    assert frames == list(range(len(frames))) and len(got) > 30
    assert 5 <= len(files(tmp_path)) < 35 and said.count("the disk is too slow") == 1


def test_a_kept_picture_is_the_picture(tmp_path):
    image = pytest.importorskip("PIL.Image")
    play(tmp_path, **RATE, keep=KEEP, offer=["training"])
    for r in kept(tmp_path):
        with image.open(r["path"]) as jpeg:
            assert jpeg.size == (32, 24) and jpeg.mode == "L"
            want = 20 * (int(r["frame"]) % 10)
            assert all(abs(v - want) <= 3 for v in jpeg.tobytes())
    assert not list(tmp_path.glob("*/*.part"))


def size(path):
    from PIL import Image
    with Image.open(path) as picture:
        return picture.size


@pytest.mark.parametrize("training, half, want", [(False, True, (16, 12)), (False, False, (32, 24)), (True, True, (32, 24))])
def test_reward_pictures_may_be_kept_at_half_size_but_not_while_staff_name_the_animals(tmp_path, training, half, want):
    """The same picture may be a training picture too, and is one file."""
    keep = {**KEEP, "training": training, "reward_half": half}
    play(tmp_path, **RATE, keep=keep, events=[{"t": 0.3, "do": "dose", "n": 1, "at": 0.3}])
    assert {r["why"] for r in kept(tmp_path)} == {"reward"} and {size(p) for p in files(tmp_path)} == {want}


def test_pictures_of_unsure_faces_are_always_whole(tmp_path):
    play(tmp_path, **RATE, keep={**KEEP, "training": False, "reward_half": True}, offer=["unsure"])
    assert [size(p) for p in files(tmp_path)] == [(32, 24)]


def test_an_unsure_face_during_a_reward_is_whole_too(tmp_path):
    """It is the one people look at closely, whichever reason comes first."""
    keep = {**KEEP, "training": False, "reward_half": True, "reward_per_s": 50.0, "unsure_per_s": 5.0}
    play(tmp_path, **RATE, keep=keep, offer=["unsure"], events=[{"t": 0.3, "do": "dose", "n": 1, "at": 0.3}])
    whole = {r["frame"] for r in kept(tmp_path) if r["why"] == "unsure"}
    both = whole & {r["frame"] for r in kept(tmp_path) if r["why"] == "reward"}
    assert len(both) >= 3 and {size(r["path"]) for r in kept(tmp_path) if r["frame"] in whole} == {(32, 24)}
    assert {size(r["path"]) for r in kept(tmp_path) if r["frame"] not in whole} == {(16, 12)}
