"""The whole camera program (camera/src/kiosk_camera.cpp): settings, camera, scripted recognition, feed and storage together."""

import csv
import hashlib
import json
import os
import subprocess
import time
import tomllib

import pytest

from camera_build import ROOT, binary
from test_camera_log import S
from test_camera_service import ENV
from test_identity_service import Host, path  # noqa: F401
from camera_log import read_log
from wl_xarcade.faceid.feed import MAX_JPEG, Dose, DoseEnd, Drank, HostHello, Reading

EXAMPLE = ROOT / "camera" / "settings.example.toml"
SCRIPT = {"animals": ["m07", "m08"], "judges_drinking": True, "steps": [
    {"at_ms": 0, "seen": "confirmed", "animal": "m07", "confidence": 0.97, "drinkers": ["m07"]}]}


def settings(folder, socket, script=SCRIPT, **changed):
    """The example's settings, with small pictures, this test's paths, and `section__name` changes."""
    all_ = tomllib.loads(EXAMPLE.read_text())
    (folder / "script.json").write_text(json.dumps(script))
    usual = {"feed__socket": socket, "recognition__script": str(folder / "script.json"), "pictures__folder": str(folder / "pictures"),
             "simulated__width": 64, "simulated__height": 48, "pictures__min_free_gb": 0.001}
    for name, value in {**usual, **changed}.items():
        section, key = name.split("__")
        all_[section][key] = value
    return all_


def write(folder, all_):
    text = "".join(f"[{s}]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in body.items()) for s, body in all_.items())
    (folder / "camera.toml").write_text(text)
    return folder / "camera.toml"


@pytest.fixture
def program(tmp_path, path):  # noqa: F811
    running = []

    def start(**changed):
        run = subprocess.Popen([binary("kiosk-camera"), "--settings", str(write(tmp_path, settings(tmp_path, path, **changed)))],
                               stderr=subprocess.PIPE, env=ENV)
        running.append(run)
        for _ in range(200):
            if os.path.exists(path) or run.poll() is not None:
                break
            time.sleep(0.02)
        assert run.poll() is None, run.stderr.read().decode()
        return run

    yield start
    for run in running:
        if run.poll() is None:
            run.kill()
        run.communicate()


def end(run):
    run.terminate()
    _, said = run.communicate(timeout=10)
    assert run.returncode == 0, said.decode()
    return said.decode()


def test_a_morning_with_a_lost_camera_in_the_middle(program, path, tmp_path):  # noqa: F811
    run = program(simulated__lose_every=75, pictures__training=True, pictures__before_s=0.5, pictures__after_s=1.0)
    host = Host(path, HostHello("s1", "cage4", ("m07", "new1")))
    assert host.hello.model == "scripted" and host.hello.unknown_animals == ("new1",)
    first = host.next(Reading)
    assert (first.seen, first.animal, first.confidence) == ("confirmed", "m07", 0.97)
    pictured = first if first.jpeg else host.next(Reading)
    while pictured.jpeg is None:
        pictured = host.next(Reading)
    assert pictured.jpeg.startswith(b"\xff\xd8") and len(pictured.jpeg) < MAX_JPEG
    at = time.monotonic_ns()
    host.send(Dose(1, at), DoseEnd(1, at + S // 5, "yes"))
    readings, answer = [], None
    while answer is None or len({r.run for r in readings}) < 2:
        msg = host.read()
        if isinstance(msg, Drank):
            answer = msg
        else:
            readings.append(msg)
    assert (answer.n, answer.result, answer.animal) == (1, "animal", "m07")
    gaps = [b.at - a.at for a, b in zip(readings, readings[1:]) if a.run != b.run]
    assert min(gaps) >= S, "a reading was sent while the camera was away"
    host.close()
    said = end(run)
    assert "simulated" in said and "lost" in said
    logs = [read_log(p) for p in (tmp_path / "pictures").glob("*/2*.csv")]
    logged = {(k.start["run"], p.frame) for k in logs for p in k.pictures}
    assert {(r.run, r.frame) for r in readings} <= logged and all(k.stop for k in logs)
    rows = [r for p in (tmp_path / "pictures").glob("*/kept.csv") for r in csv.DictReader(p.open())]
    assert {r["why"] for r in rows} == {"training", "reward"}
    around = [int(r["mono_ns"]) for r in rows if r["why"] == "reward"]
    assert at - S // 2 <= min(around) and max(around) <= at + S // 5 + S


def test_a_reward_told_in_the_hello_keeps_its_pictures_too(program, path, tmp_path):  # noqa: F811
    from wl_xarcade.faceid.feed import Unanswered
    run = program()
    time.sleep(2.0)
    at = time.monotonic_ns() - S // 2
    Host(path, HostHello("s1", "cage4", ("m07",), (Unanswered(3, at, at + 1),))).close()
    time.sleep(0.3)
    end(run)
    rows = [r for p in (tmp_path / "pictures").glob("*/kept.csv") for r in csv.DictReader(p.open())]
    assert rows and {r["reward"] for r in rows} == {"3"} and int(rows[0]["mono_ns"]) < at


def refused(folder, all_):
    done = subprocess.run([binary("kiosk-camera"), "--settings", str(write(folder, all_))], capture_output=True, text=True, timeout=20)
    assert done.returncode != 0
    return done.stderr


def test_the_example_holds_every_setting_and_no_other(tmp_path, path):  # noqa: F811
    good = settings(tmp_path, path)
    for section, body in good.items():
        for key in body:
            missing = {s: {k: v for k, v in b.items() if (s, k) != (section, key)} for s, b in good.items()}
            assert f"{section}.{key}" in refused(tmp_path, missing), f"{section}.{key} may be left out"
        assert f"{section}.not_ours" in refused(tmp_path, {**good, section: {**body, "not_ours": 1}})
    assert "not_ours" in refused(tmp_path, {**good, "not_ours": {}})


@pytest.mark.parametrize("name, value", [
    ("camera__kind", "real"), ("camera__rate_hz", 0), ("camera__rate_hz", "30"), ("camera__pause_s", 0.5), ("camera__ring_s", 0.5),
    ("simulated__width", 0), ("simulated__lose_every", -1), ("recognition__kind", "faces"), ("recognition__script", "/nowhere.json"),
    ("pictures__training", 1), ("pictures__jpeg_quality", 101), ("pictures__unsure_per_s", 0), ("pictures__most_waiting", 0)])
def test_a_setting_that_makes_no_sense_is_refused_by_name(tmp_path, path, name, value):  # noqa: F811
    assert name.replace("__", ".") in refused(tmp_path, settings(tmp_path, path, **{name: value}))


@pytest.mark.parametrize("script", [
    {"steps": []}, {"steps": [{"at_ms": 5}]}, {"steps": [{"at_ms": 0}, {"at_ms": 0}]}, {"steps": [{"at_ms": 0, "sean": "nobody"}]},
    {"steps": [{"at_ms": 0, "seen": "confirmed"}]}, {"steps": [{"at_ms": 0, "drinkers": ["M07"]}]},
    {"steps": [{"at_ms": 0, "confidence": 95}]}, {"steps": [{"at_ms": 0, "stalled": True}]}, {"steps": [{"at_ms": 0}], "speed": 2}])
def test_a_script_that_makes_no_sense_is_refused(tmp_path, path, script):  # noqa: F811
    assert "recognition.script" in refused(tmp_path, settings(tmp_path, path, script=script))


def rows_and_logs(tmp_path):
    rows = [r for p in (tmp_path / "pictures").glob("*/kept.csv") for r in csv.DictReader(p.open())]
    return rows, sorted((read_log(p) for p in (tmp_path / "pictures").glob("*/2*.csv")), key=lambda k: k.start["mono_ns"])


def of_reward(logs, at, end_at):
    """Five a second from 1 s before to 3 s after its end: the first picture in each fifth of a second."""
    first = {}
    for p in (p for k in logs for p in k.pictures if at - S <= p.mono_ns <= end_at + 3 * S):
        first.setdefault(p.mono_ns // (S // 5), p.mono_ns)
    return list(first.values())


def check_rewards(tmp_path, rewards):
    rows, logs = rows_and_logs(tmp_path)
    for n, (at, end_at) in rewards.items():
        got = [int(r["mono_ns"]) for r in rows if r["reward"] == str(n)]
        assert min(got) < at and got == of_reward(logs, at, end_at), n


def test_two_rewards_close_together_each_have_all_their_pictures(program, path, tmp_path):  # noqa: F811
    from wl_xarcade.faceid.feed import Unanswered
    run = program()
    time.sleep(2.5)
    rewards = {}
    host = Host(path, HostHello("s1", "cage4", ("m07",)))
    for n in (1, 2):
        at = time.monotonic_ns()
        rewards[n] = (at, at + S // 10)
        host.send(Dose(n, at))
        time.sleep(0.1)
        host.send(DoseEnd(n, at + S // 10, "yes"))
        time.sleep(1.4)
    host.close()
    # wl-xcon was away, and tells both again: nothing is written twice.
    Host(path, HostHello("s1", "cage4", ("m07",), tuple(Unanswered(n, *t) for n, t in rewards.items()))).close()
    time.sleep(0.4)
    end(run)
    check_rewards(tmp_path, rewards)


def test_two_rewards_told_together_in_the_hello_each_have_all_their_pictures(program, path, tmp_path):  # noqa: F811
    from wl_xarcade.faceid.feed import Unanswered
    run = program()
    time.sleep(6.0)
    now = time.monotonic_ns()
    rewards = {1: (now - 35 * S // 10, now - 34 * S // 10), 2: (now - 4 * S // 10, now - 3 * S // 10)}
    Host(path, HostHello("s1", "cage4", ("m07",), tuple(Unanswered(n, *t) for n, t in rewards.items()))).close()
    time.sleep(0.5)
    end(run)
    check_rewards(tmp_path, rewards)


def test_the_pause_holds_when_the_program_is_started_again(program, path, tmp_path):  # noqa: F811
    for _ in range(2):
        run = program()
        time.sleep(1.6)
        end(run)
    _, (first, second) = rows_and_logs(tmp_path)
    assert second.start["mono_ns"] - first.stop["mono_ns"] >= S


def test_a_disk_that_hangs_does_not_keep_the_program_alive(program, path, tmp_path):  # noqa: F811
    """Or the system would never start it again. The disk hangs on a pipe that nobody reads."""
    for day in (time.time(), time.time() + 3600):
        folder = tmp_path / "pictures" / time.strftime("%Y-%m-%d", time.gmtime(day))
        if not folder.exists():
            folder.mkdir(parents=True)
            os.mkfifo(folder / "kept.csv")
    run = program(pictures__training=True)
    time.sleep(2.0)
    run.terminate()
    _, said = run.communicate(timeout=14)               # systemd gives it 15 s
    assert run.returncode != 0 and b"did not end" in said


@pytest.mark.skipif("KIOSK_SMALL_DISK" not in os.environ, reason="needs a small disk of its own (camera/linux/test.sh)")
def test_a_disk_that_was_full_costs_rows_and_not_the_log(program, path, tmp_path):  # noqa: F811
    import pathlib
    import shutil
    import tempfile
    small = tempfile.mkdtemp(dir=os.environ["KIOSK_SMALL_DISK"])
    try:
        run = program(pictures__folder=small, camera__rate_hz=500.0, camera__exposure_ms=1.0)
        host = Host(path, HostHello("s1", "cage4", ("m07",)))
        time.sleep(1.5)
        with open(small + "/filler", "wb", buffering=0) as filler:
            for size in (65536, 1):
                try:
                    while True:
                        filler.write(bytes(size))
                except OSError:
                    pass
        time.sleep(1.0)
        full = host.next(Reading).frame
        [part] = pathlib.Path(small).glob("*/2*.csv")
        cut = part.read_bytes()
        # The disk gives whole pages, so it took part of a row and then refused: a page's end would be the file's, had we not cut back.
        assert cut.endswith(b"\n") and len(cut) % 4096 != 0
        os.unlink(small + "/filler")
        time.sleep(1.0)
        said = end(run)
        host.close()
        [log] = [read_log(p) for p in pathlib.Path(small).glob("*/2*.csv")]
        frames = [p.frame for p in log.pictures]
        assert max(b - a for a, b in zip(frames, frames[1:])) > 100 and frames[0] == 0 and frames[-1] > full
        assert log.stop["pictures"] > len(frames) and said.count("No space left") == 1
    finally:
        shutil.rmtree(small)


def test_the_example_script_runs(program, path, tmp_path):  # noqa: F811
    program(recognition__script=str(ROOT / "camera" / "scripted.example.json"))
    host = Host(path, HostHello("s1", "cage4", ("m07",)))
    assert host.next(Reading).seen == "nobody"
    host.close()


def test_an_old_run_gives_way_to_a_new_one_once_nobody_is_there(program, path, tmp_path):  # noqa: F811
    """wl-xcon copies each run into every session it overlaps, so none may last for months. Never while an animal is there."""
    script = {"animals": ["m07"], "steps": [{"at_ms": 0, "seen": "confirmed", "animal": "m07"}, {"at_ms": 3000}]}
    run = program(script=script, camera__run_h=1.0 / 3600, camera__quiet_s=0.5)
    time.sleep(6.5)
    end(run)
    _, logs = rows_and_logs(tmp_path)
    assert len(logs) >= 2 and logs[0].stop["why"] == "a run long enough, and nobody there"
    lasted = [(k.pictures[-1].mono_ns - k.pictures[0].mono_ns) / S for k in logs[:2]]
    assert 3.4 < lasted[0] < 4.2
    assert logs[1].pictures[0].mono_ns - logs[0].stop["mono_ns"] >= S


# The networks ----------------------------------------------------------------------------------------------------------------------

def with_networks(folder, socket, **changed):
    """Settings for the tiny networks and no known animals. The installation's picture has a pattern where the spout is."""
    import numpy as np
    from PIL import Image

    from test_camera_networks import model
    if not (folder / "model").exists():
        model(folder)
        there = np.full((48, 64), 90, "u1")
        there[20:28:2, 28:36] = 200
        Image.fromarray(there).save(folder / "spout.jpg", quality=95)
    all_ = settings(folder, socket)
    all_["recognition"] = {"kind": "networks", "folder": str(folder / "model"), "threads": 1}
    all_["spout"] = {"x": 32.0, "y": 24.0, "reach": 5.0, "picture": str(folder / "spout.jpg"), "dark_below": 20.0, "unlike_above": 0.5}
    for name, value in changed.items():
        section, key = name.split("__")
        all_[section][key] = value
    return all_


def test_the_networks_run_in_the_program(tmp_path, path):  # noqa: F811
    run = subprocess.Popen([binary("kiosk-camera"), "--settings", str(write(tmp_path, with_networks(tmp_path, path)))], stderr=subprocess.PIPE, env=ENV)
    try:
        for _ in range(400):
            if os.path.exists(path) or run.poll() is not None:
                break
            time.sleep(0.02)
        host = Host(path, HostHello("s1", "cage4", ("a01",)))
        assert host.hello.model == "made up" and host.hello.unknown_animals == ("a01",) and not host.hello.judges_drinking
        readings = [host.next(Reading) for _ in range(5)]
        assert {(r.seen, r.animals) for r in readings} == {("several", ())}     # a middle gray, whose halves the tiny network takes for faces
        host.close()
        end(run)
    finally:
        run.kill()
        run.communicate()


@pytest.mark.parametrize("name, value", [
    ("recognition__threads", 0), ("recognition__folder", "/nowhere"), ("spout__x", -1.0), ("spout__x", 64.0), ("spout__y", 47.0), ("spout__reach", 0),
    ("spout__picture", "/nowhere.jpg"), ("spout__dark_below", 300), ("spout__unlike_above", 3)])
def test_a_network_setting_that_makes_no_sense_is_refused_by_name(tmp_path, path, name, value):  # noqa: F811
    assert name.replace("__", ".") in refused(tmp_path, with_networks(tmp_path, path, **{name: value}))


def test_the_networks_settings_are_all_needed_and_the_scripts_not_taken(tmp_path, path):  # noqa: F811
    good = with_networks(tmp_path, path)
    for section in ("recognition", "spout"):
        for key in good[section]:
            missing = {s: {k: v for k, v in b.items() if (s, k) != (section, key)} for s, b in good.items()}
            assert f"{section}.{key}" in refused(tmp_path, missing)
        assert f"{section}.not_ours" in refused(tmp_path, {**good, section: {**good[section], "not_ours": 1}})
    assert "spout" in refused(tmp_path, {s: b for s, b in good.items() if s != "spout"})
    assert "spout" in refused(tmp_path, {**settings(tmp_path, path), "spout": good["spout"]})


def test_a_changed_model_folder_is_refused_and_what_changed_is_named(tmp_path, path):  # noqa: F811
    good = with_networks(tmp_path, path)
    with (tmp_path / "model" / "vectors.onnx").open("ab") as file:
        file.write(b"x")
    assert "networks.vectors.sha256" in refused(tmp_path, good)


def test_an_installation_picture_of_another_size_or_with_nothing_at_the_spout_is_refused(tmp_path, path):  # noqa: F811
    from PIL import Image
    good = with_networks(tmp_path, path)
    Image.new("L", (64, 48), 90).save(tmp_path / "spout.jpg")
    assert "spout.picture" in refused(tmp_path, good)
    Image.effect_noise((32, 24), 60).save(tmp_path / "spout.jpg")
    assert "spout.picture" in refused(tmp_path, good)


def test_an_animal_and_what_it_drinks_go_from_the_networks_to_the_feed(tmp_path, path):  # noqa: F811
    """The simulated picture is one gray. A tiny network finds a face in it, whose vector is then known beforehand, and its mouth is the
    first point of the crop's lower half."""
    import numpy as np

    import tiny_networks as tiny
    from test_camera_model import NUMBERS
    from test_camera_networks import MEAN, SPREAD
    from wl_xarcade.faceid.model import write_model
    all_ = with_networks(tmp_path, path)
    gray = np.repeat(((128 / 255 - MEAN) / SPREAD).ravel(), 128)
    a01 = gray / np.linalg.norm(gray)
    a02 = np.eye(384)[0]
    write_model(tmp_path / "known", name="two", networks=tiny.write(tmp_path, faces=tiny.faces(boxes=((0.5, 0.5, 0.5, 0.8),))), animals=["a01", "a02"],
                known=[(0, list(a01)), (1, list(a02))], **NUMBERS)
    all_["recognition"]["folder"] = str(tmp_path / "known")

    def answer(x, y, **spout):
        all_["spout"] = {**all_["spout"], "x": x, "y": y, "reach": 4.0, **spout}
        run = subprocess.Popen([binary("kiosk-camera"), "--settings", str(write(tmp_path, all_))], stderr=subprocess.PIPE, env=ENV)
        try:
            for _ in range(400):
                if os.path.exists(path) or run.poll() is not None:
                    break
                time.sleep(0.02)
            host = Host(path, HostHello("s" + str(x), "cage4", ("a01", "a02")))
            assert host.hello.unknown_animals == ()
            seen = [host.next(Reading) for _ in range(12)]
            assert {(r.seen, r.animal) for r in seen} == {("confirmed", "a01")} and seen[-1].confidence == 0.99
            at = time.monotonic_ns()
            host.send(Dose(1, at), DoseEnd(1, at + 1, "yes"))
            assert host.next(Drank).reason == "judge_off"
            for _ in range(80):
                rows = [r for r in judged(tmp_path) if r["session"] == "s" + str(x)]
                if rows:
                    break
                time.sleep(0.1)
            host.close()
            end(run)
            return rows[0]
        finally:
            run.kill()
            run.communicate()

    # The face is 32 x 38.4 about (32, 24): its crop is 48 a side, so the mouth is at its left edge and middle height.
    drank = answer(9.0, 25.0, dark_below=1.0, picture=patterned(tmp_path))
    assert (drank["result"], drank["animal"], drank["animals"]) == ("animal", "a01", "a01") and float(drank["confidence"]) == 0.99
    assert drank["model"] == "two@" + hashlib.sha256((tmp_path / "known" / "model.json").read_bytes()).hexdigest()[:8]
    away = answer(56.0, 8.0)                                            # nothing there but plain gray, so the spout is not seen
    assert (away["result"], away["reason"], away["animal"]) == ("not_judged", "view_blocked", "")


def patterned(folder):
    import numpy as np
    from PIL import Image
    Image.fromarray(np.random.default_rng(1).integers(0, 255, (48, 64), "u1")).save(folder / "pattern.jpg", quality=95)
    return str(folder / "pattern.jpg")


def test_recognition_slower_than_the_camera_gives_fewer_readings_never_old_ones(program, path, tmp_path):  # noqa: F811
    script = tmp_path / "slow.json"
    script.write_text(json.dumps({**SCRIPT, "takes_ms": 700}))
    run = program(recognition__script=str(script))
    host = Host(path, HostHello("s1", "cage4", ("m07",)))
    seen = [(host.next(Reading), time.monotonic_ns()) for _ in range(5)]
    frames = [r.frame for r, _ in seen]
    assert all(b - a >= 15 for a, b in zip(frames[1:], frames[2:]))     # the newest each time: 21 pictures come meanwhile
    assert all(now - r.at < 1.4 * S for r, now in seen)
    host.close()
    assert end(run).count("recognition is too slow") == 1


def test_the_largest_camera_we_consider(program, path, tmp_path):  # noqa: F811
    """2448 x 2048, 5 MB a picture: none is missed, and a reward's are kept at half size."""
    from PIL import Image
    run = program(simulated__width=2448, simulated__height=2048, pictures__reward_half=True, pictures__after_s=1.1)
    host = Host(path, HostHello("s1", "cage4", ("m07",)))
    first = host.next(Reading)
    host.send(Dose(1, first.at), DoseEnd(1, first.at + 1, "yes"))
    while host.next(Reading).at < first.at + 2 * S:
        pass
    host.close()
    end(run)
    [log] = [read_log(p) for p in tmp_path.glob("pictures/*/*.csv") if p.name not in ("kept.csv", "judged.csv")]
    frames = [p.frame for p in log.pictures]
    assert frames == list(range(len(frames))) and len(frames) >= 60
    kept = sorted(tmp_path.glob("pictures/*/*.jpg"))
    assert 5 <= len(kept) <= 11 and {Image.open(p).size for p in kept} == {(1224, 1024)}


# Judging that nobody hears ---------------------------------------------------------------------------------------------------------

def judged(folder):
    return [r for p in sorted((folder / "pictures").glob("*/judged.csv")) for r in csv.DictReader(p.open())]


def test_who_drank_is_judged_unheard_until_it_is_trusted(program, path, tmp_path):  # noqa: F811
    run = program(recognition__script=str(tmp_path / "unheard.json")) if (tmp_path / "unheard.json").write_text(json.dumps(
        {**SCRIPT, "judges_drinking": False})) else None
    host = Host(path, HostHello("s1", "cage4", ("m07",)))
    first = host.next(Reading)
    at = time.monotonic_ns()
    host.send(Dose(1, at), DoseEnd(1, at + S // 5, "yes"))
    answer = host.next(Drank)
    assert (answer.result, answer.reason, answer.animal) == ("not_judged", "judge_off", None)
    for _ in range(80):
        if judged(tmp_path):
            break
        time.sleep(0.1)
    host.close()
    host = Host(path, HostHello("s1", "cage4", ("m07",)))           # the same session again: no second row
    host.next(Reading)
    host.close()
    end(run)
    [row] = judged(tmp_path)
    assert (row["heard"], row["session"], row["n"], row["dose_at"], row["result"], row["animal"], row["run"]) == ("no", "s1", "1", str(at), "animal", "m07", first.run)
    assert int(row["first_frame"]) <= int(row["last_frame"])
    assert (row["judged_until"], row["model"]) == (str(at + S // 5 + 3 * S), "scripted")


def test_judged_until_is_what_was_judged_whatever_the_order_of_the_messages(program, path, tmp_path):  # noqa: F811
    """Two rewards with one number, the older told again after the newer, and an end from before the dose, which counts for nothing."""
    run = program(recognition__script=str(tmp_path / "unheard.json")) if (tmp_path / "unheard.json").write_text(json.dumps(
        {**SCRIPT, "judges_drinking": False})) else None
    host = Host(path, HostHello("s1", "cage4", ("m07",)))
    host.next(Reading)
    time.sleep(1)
    at = time.monotonic_ns()
    old = at - 6 * S // 10
    host.send(Dose(1, old), Dose(1, at), Dose(1, old), DoseEnd(1, at - S // 20, "yes"), DoseEnd(1, at + S // 5, "yes"))
    for _ in range(80):
        if len(judged(tmp_path)) == 2:
            break
        time.sleep(0.1)
    host.close()
    end(run)
    assert {int(r["dose_at"]): int(r["judged_until"]) for r in judged(tmp_path)} == {old: at - 1, at: at + S // 5 + 3 * S}


def test_with_judging_trusted_there_is_no_unheard_judging(program, path, tmp_path):  # noqa: F811
    run = program()
    host = Host(path, HostHello("s1", "cage4", ("m07",)))
    at = time.monotonic_ns()
    host.send(Dose(1, at), DoseEnd(1, at + S // 5, "yes"))
    assert host.next(Drank).result == "animal"
    host.close()
    end(run)
    assert judged(tmp_path) == []
