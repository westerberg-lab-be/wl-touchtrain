"""The camera thread and its log (camera/src/pictures.cpp, docs/picture-log-note.md), on xcore's simulated camera."""

import json
import os
import signal
import subprocess
import time
from datetime import datetime, timezone

import pytest

from camera_build import binary
from camera_log import read_log

MS = 1_000_000
S = 1_000_000_000
USUAL = {"rate_hz": 100.0, "exposure_ms": 2.0, "pause_s": 1.0, "silent_s": 5.0, "ring_s": 1.0, "seconds": 1.0, "reader_ms": 0}


def start(folder, **config):
    run = subprocess.Popen([binary("camera-check"), str(folder)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    run.stdin.write(json.dumps({**USUAL, **config}).encode() + b"\n")
    run.stdin.flush()
    return run


def play(folder, **config):
    """Run it; what its reader got, the logs in order of their start, and what it said."""
    run = start(folder, **config)
    out, said = run.communicate(timeout=60)
    assert run.returncode == 0, said.decode()
    logs = sorted((read_log(p) for p in folder.glob("*/2*.csv")), key=lambda k: k.start["mono_ns"])
    return [json.loads(line) for line in out.splitlines()], logs, said.decode()


def test_the_log_tells_which_exposure_each_picture_was(tmp_path):
    _, [log], _ = play(tmp_path, drop_every=7)
    frames = [p.frame for p in log.pictures]
    assert len(frames) > 50 and frames == [k for k in range(frames[-1] + 1) if k % 7 != 6]
    assert all(p.camera_ns == p.frame * 10 * MS for p in log.pictures)      # 100 a second
    assert all(a.mono_ns < b.mono_ns for a, b in zip(log.pictures, log.pictures[1:]))
    assert {p.exposure_ns for p in log.pictures} == {2 * MS}
    assert log.stop["why"] == "asked to stop" and log.stop["pictures"] == len(frames)


def test_the_log_says_when_and_on_which_boot(tmp_path):
    before, mono = time.time_ns(), time.monotonic_ns()
    _, [log], _ = play(tmp_path)
    s = log.start
    assert s["format"] == 2 and len(s["boot_id"]) == 36
    assert (s["rate_hz"], s["exposure_ms"], s["width"], s["height"]) == (100.0, 2.0, 32, 24)
    assert s["camera"]["model"] == "simulated"
    assert before <= s["utc_ns"] <= log.stop["utc_ns"] <= time.time_ns()
    assert mono <= s["mono_ns"] <= log.pictures[0].mono_ns <= log.stop["mono_ns"] <= time.monotonic_ns()
    offsets = [p.utc_ns - p.mono_ns for p in log.pictures]
    assert max(offsets) - min(offsets) < 20 * MS
    day = datetime.fromtimestamp(s["utc_ns"] / 1e9, timezone.utc)
    assert log.path.parent.name == f"{day:%Y-%m-%d}" and s["run"].startswith(f"{day:%Y%m%dT}") and log.path.stem == s["run"]


def test_a_lost_camera_ends_the_run_pauses_and_starts_another(tmp_path):
    got, logs, said = play(tmp_path, die_at=20, seconds=2.8)
    assert len(logs) == 3 and len({k.start["run"] for k in logs}) == 3
    for log in logs[:2]:
        assert [p.frame for p in log.pictures] == list(range(20)) and log.stop["why"] == "lost: died, as asked"
    for a, b in zip(logs, logs[1:]):
        assert b.start["mono_ns"] - a.stop["mono_ns"] >= S          # no exposures: the recorder shows where a run begins
    assert {(g["run"], g["frame"]) for g in got} <= {(k.start["run"], p.frame) for k in logs for p in k.pictures}
    assert said.count("died, as asked") >= 1


def test_a_silent_camera_is_started_again(tmp_path):
    got, logs, _ = play(tmp_path, freeze_at=10, silent_s=0.5, seconds=2.6)
    assert len(logs) >= 2 and logs[1].pictures[0].frame == 0
    assert [p.frame for p in logs[0].pictures] == list(range(10)) and logs[0].stop["why"] == "no picture for 0.5 s"
    given = [(g["run"], g["frame"]) for g in got]
    assert given == sorted(set(given), key=given.index), "a picture was given twice"
    first = [f for run, f in given if run == logs[0].start["run"]]
    assert first == sorted(first)


def test_a_slow_reader_gets_the_newest_and_costs_the_log_nothing(tmp_path):
    got, [log], _ = play(tmp_path, reader_ms=100)
    assert [p.frame for p in log.pictures] == list(range(len(log.pictures))) and len(log.pictures) > 60
    steps = [b["frame"] - a["frame"] for a, b in zip(got, got[1:])]
    assert 4 <= len(got) <= 12 and min(steps) >= 5
    by_frame = {p.frame: p for p in log.pictures}
    for g in got:
        assert g["pixel"] == 20 * (g["frame"] % 10)            # the simulated picture says its number
        assert g["at"] == by_frame[g["frame"]].mono_ns


def test_an_incomplete_picture_is_logged_and_not_looked_at(tmp_path):
    got, [log], _ = play(tmp_path, short_every=5)
    assert [p.complete for p in log.pictures[:10]] == [True, True, True, True, False] * 2
    assert [p.frame for p in log.pictures[:10]] == [0, 1, 2, 3, None, 5, 6, 7, 8, None]      # a number only where it is whole
    assert len(got) > 20 and all(g["frame"] % 5 != 4 for g in got)


@pytest.mark.parametrize("told", [3, 100_000])
def test_a_broken_picture_has_its_row_and_no_number(tmp_path, told):
    """Its own number is not to be relied on: the whole pictures on either side say it."""
    got, [log], _ = play(tmp_path, broken_every=5, broken_frame=told)
    assert len(log.pictures) > 50 and log.stop["pictures"] == len(log.pictures)
    for k, p in enumerate(log.pictures):
        if k % 5 == 4:
            assert (p.frame, p.exposure_ns, p.complete) == (None, None, False)
            assert p.camera_ns == k * 10 * MS                   # it was sure of this
        else:
            assert (p.frame, p.exposure_ns, p.complete) == (k, 2 * MS, True)
    assert all(a.mono_ns < b.mono_ns for a, b in zip(log.pictures, log.pictures[1:]))
    assert len(got) > 20 and all(g["frame"] % 5 != 4 for g in got)


def test_a_camera_without_a_time_leaves_it_empty(tmp_path):
    got, [log], _ = play(tmp_path, no_time=True, broken_every=5)
    assert len(got) > 20 and len(log.pictures) > 50 and {p.camera_ns for p in log.pictures} == {None}
    assert [p.frame for p in log.pictures[:6]] == [0, 1, 2, 3, None, 5]
    assert all(log.start["mono_ns"] <= p.mono_ns <= log.stop["mono_ns"] for p in log.pictures)


def test_a_camera_time_before_0_is_written_as_it_is(tmp_path):
    _, [log], _ = play(tmp_path, clock_step_ns=-S)
    assert len(log.pictures) > 50 and all(p.camera_ns == p.frame * 10 * MS - S for p in log.pictures)


def test_a_camera_that_sends_only_broken_pictures_is_started_again(tmp_path):
    got, logs, said = play(tmp_path, broken_every=1, silent_s=0.5, seconds=3.2)
    assert len(logs) >= 2 and got == [] and logs[0].stop["why"] == "no whole picture for 0.5 s" and said.count("no whole picture") == 1
    assert len(logs[0].pictures) > 20 and {p.complete for p in logs[0].pictures} == {False}


def test_a_camera_that_does_not_open_is_tried_again(tmp_path):
    got, [log], said = play(tmp_path, fail_opens=2, seconds=2.5)
    assert got and log.pictures[0].frame == 0 and said.count("not plugged in") == 1     # said once, not each time


def test_a_count_that_goes_back_ends_the_run(tmp_path):
    """A camera that counts in 16 bits would start again after 36 minutes: within a run a number always means one picture."""
    _, logs, _ = play(tmp_path, wrap_at=30, seconds=1.6)
    assert [p.frame for p in logs[0].pictures] == list(range(30)) and logs[0].stop["why"] == "the count went from 29 to 0"
    assert logs[1].pictures[0].frame == 0
    # The camera was stopped all the same, so the new run's first edge is told by the pause, as always.
    assert logs[1].pictures[0].mono_ns - logs[0].stop["mono_ns"] >= S


def test_a_disk_that_hangs_costs_rows_and_no_memory(tmp_path):
    _, [log], said = play(tmp_path, stall_s=0.5 + 1.0, most_jobs=20)      # 1 s of it before the first picture
    frames = [p.frame for p in log.pictures]
    assert frames[:20] == list(range(20)) and frames[20] > 25 and said.count("does not keep up") == 1
    assert log.stop["pictures"] == frames[-1] + 1 > len(frames)


def test_a_half_written_last_line_is_dropped(tmp_path):
    _, [log], _ = play(tmp_path)
    whole = log.path.read_bytes()
    end = whole.rindex(b"\n#") + 1                       # where the stop line begins
    for cut in (end + 20, end - 1, end - 30):            # in the stop line, just short of a newline, in a row
        log.path.write_bytes(whole[:cut])
        torn = read_log(log.path)
        rows = whole[:cut].count(b"\n") - 2
        assert torn.stop is None and torn.pictures == log.pictures[:rows] and torn.start == log.start


def test_a_line_with_the_wrong_fields_is_skipped_wherever_it_is(tmp_path):
    _, [log], _ = play(tmp_path)
    lines = log.path.read_bytes().split(b"\n")
    lines[10] = lines[10][:20] + lines[11]
    log.path.write_bytes(b"\n".join(lines[:11] + lines[12:]))
    assert read_log(log.path).pictures == log.pictures[:8] + log.pictures[10:]


def test_a_setting_the_camera_refuses_ends_the_program(tmp_path):
    run = start(tmp_path, exposure_ms=-1.0)
    _, said = run.communicate(timeout=20)
    assert run.returncode != 0 and b"exposure_ms" in said


def test_a_killed_run_keeps_its_lines_and_shows_it_was_cut(tmp_path):
    run = start(tmp_path, seconds=30)
    time.sleep(2.0)
    run.send_signal(signal.SIGKILL)
    run.communicate()
    [path] = tmp_path.glob("*/*.csv")
    log = read_log(path)
    assert log.stop is None and len(log.pictures) > 30


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_a_folder_it_cannot_write_stops_the_log_only(tmp_path):
    tmp_path.chmod(0o500)
    try:
        got, logs, said = play(tmp_path)
    finally:
        tmp_path.chmod(0o700)
    assert len(got) > 20 and logs == [] and said.count("no log") == 1


def test_the_ring_holds_its_time_and_no_more(tmp_path):
    got, _, _ = play(tmp_path, ring_s=0.3, seconds=1.0)
    assert 25 <= got[-1]["held"] <= 32
