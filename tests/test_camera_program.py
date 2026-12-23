"""The whole camera program (camera/src/kiosk_camera.cpp): settings, camera, scripted recognition, feed and storage together."""

import csv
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
    time.sleep(1.0)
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
