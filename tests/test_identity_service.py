"""The identity service over real sockets (design §3, §4): what wl-xcon sees when the camera stops,
the connection drops, or it stops reading. The camera is the scripted stand-in, or frames the test
pushes one at a time."""

import json
import os
import queue
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import pytest

from wl_touchtrain.faceid import standin
from wl_touchtrain.faceid.answers import Look
from wl_touchtrain.faceid.feed import (
    MAX_JPEG, Dose, DoseEnd, Drank, Error, HostHello, Reading, ServiceHello,
    Unanswered, decode, encode,
)
from wl_touchtrain.faceid.service import Frame, Service

LIMIT = 5.0             # seconds to wait for a line before failing
S = 1_000_000_000
HELLO = HostHello("s1", "cage4", ("m07", "m08"))


@pytest.fixture
def path():
    folder = tempfile.mkdtemp(dir="/tmp")       # a socket's path is at most 104 bytes on macOS
    yield os.path.join(folder, "id.sock")
    shutil.rmtree(folder)


@pytest.fixture
def serve(path):
    running = []

    def start(source, **kw):
        service = Service(source, path, **kw)
        service.start()
        running.append(service)
        return service

    yield start
    for service in running:
        service.stop()


def again(*unanswered, session="s1", animals=("m07", "m08")):
    return HostHello(session, "cage4", animals, unanswered)


def settle(source):
    """Wait until the service has taken every frame pushed."""
    while not source.waiting.empty():
        time.sleep(0.01)
    time.sleep(0.1)


class Host:
    """wl-xcon's end."""

    def __init__(self, path, hello=HELLO):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(LIMIT)
        self.sock.connect(path)
        self.lines = self.sock.makefile("rb")
        if hello is not None:
            self.send(hello)
            self.hello = self.read()
            assert isinstance(self.hello, ServiceHello), self.hello

    def send(self, *msgs):
        self.sock.sendall(b"".join(m if isinstance(m, bytes) else encode(m) for m in msgs))

    def read(self):
        """The next message, or None at end of file."""
        line = self.lines.readline()
        return decode(line, "service") if line else None

    def next(self, cls):
        give_up = time.monotonic() + LIMIT + 5
        while time.monotonic() < give_up:
            msg = self.read()
            assert msg is not None, f"closed while waiting for {cls.__name__}"
            if isinstance(msg, cls):
                return msg
        raise AssertionError(f"no {cls.__name__}")

    def quiet(self, seconds):
        """No line of any kind for this long, and the connection still open."""
        self.sock.settimeout(seconds)
        try:
            line = self.sock.recv(1)
        except TimeoutError:
            return True
        finally:
            self.sock.settimeout(LIMIT)
        raise AssertionError(f"got {line!r}")

    def close(self):
        self.lines.close()
        self.sock.close()


class Pushed:
    """A source whose frames the test pushes."""

    model, judges_drinking = "pushed", True

    def __init__(self, animals=("m07", "m08"), judges_drinking=True):
        self.animals = frozenset(animals)
        self.judges_drinking = judges_drinking
        self.waiting = queue.Queue()
        self.count = 0

    def push(self, at, seen="nobody", animal=None, *, jpeg=b"\xff\xd8picture", frame=None,
             animals=(), run="r1", drinkers=()):
        self.count = self.count + 1 if frame is None else frame
        confidence = 0.9 if seen == "confirmed" else None
        self.waiting.put(Frame(
            Reading(seen, animal, confidence, at, run, self.count, animals),
            Look(at, run, self.count, True, drinkers, confidence=0.9 if drinkers else None), jpeg))

    def frames(self):
        while True:
            try:
                yield self.waiting.get(timeout=0.05)
            except queue.Empty:
                yield None


def scripted(*steps, frame_ms=20, **more):
    return standin.Scripted({"animals": ["m07", "m08"], "judges_drinking": True,
                             "frame_ms": frame_ms, "steps": list(steps), **more})


def test_hello_then_readings_then_an_answer(serve, path):
    source = scripted({"at_ms": 0, "seen": "confirmed", "animal": "m07", "confidence": 0.97},
                      {"at_ms": 300, "seen": "confirmed", "animal": "m07", "confidence": 0.97,
                       "drinkers": ["m07"]},
                      {"at_ms": 600})
    serve(source, on_hello=source.begin)
    host = Host(path)
    assert host.hello == ServiceHello("identity", "scripted", True, (), 2000, 2000)
    first = host.next(Reading)
    assert (first.seen, first.animal, first.confidence) == ("confirmed", "m07", 0.97)
    start = time.monotonic_ns()
    host.send(Dose(41, start))
    host.send(DoseEnd(41, start + S // 5, "yes"))
    answer = host.next(Drank)
    assert (answer.n, answer.dose_at, answer.result, answer.animal) == (41, start, "animal", "m07")
    assert answer.run == first.run and answer.frames[0] >= first.frame
    assert 3.2 * S <= time.monotonic_ns() - start < 5.2 * S
    host.close()


def test_an_empty_cage_keeps_sending_nobody(serve, path):
    source = scripted({"at_ms": 0})
    serve(source, on_hello=source.begin)
    host = Host(path)
    readings = [host.next(Reading) for _ in range(5)]
    assert {r.seen for r in readings} == {"nobody"}
    assert all(a.frame < b.frame and a.at < b.at for a, b in zip(readings, readings[1:]))
    host.close()


@pytest.mark.parametrize("how", ["stalled", "frozen"])
def test_a_stalled_or_frozen_camera_sends_no_readings(serve, path, how):
    source = scripted({"at_ms": 0}, {"at_ms": 200, how: True}, {"at_ms": 1200})
    serve(source, on_hello=source.begin)
    host = Host(path)
    readings = [host.next(Reading) for _ in range(20)]
    gaps = [b.at - a.at for a, b in zip(readings, readings[1:])]
    assert max(gaps) > 0.8 * S and sum(g > 0.5 * S for g in gaps) == 1
    host.close()


def test_a_new_animal_is_accepted_and_listed(serve, path):
    source = Pushed(animals=("m07", "m99", "zz9"))
    serve(source)
    host = Host(path, HostHello("s1", "cage4", ("m07", "new1")))
    assert host.hello.unknown_animals == ("new1",)
    seen = []
    for what in [("confirmed", "zz9"),          # known to the model, not in this session
                 ("confirmed", "m07"), ("several", None)]:
        source.push(len(seen) + 1, *what, animals=("m07", "zz9") if what[0] == "several" else ())
        seen.append(host.next(Reading))         # one at a time: only the newest waits
    assert [(r.seen, r.animal, r.confidence, r.animals) for r in seen] == [
        ("unknown", None, None, ()), ("confirmed", "m07", 0.9, ()), ("several", None, None, ("m07",))]
    host.close()


def test_drinking_seen_before_the_first_hello_still_counts(serve, path):
    source = Pushed()
    clock = [100 * S]
    serve(source, clock=lambda: clock[0])
    for k in range(6):
        source.push(100 * S + k * S, drinkers=("m07",) if k == 1 else ())
    while not source.waiting.empty():
        time.sleep(0.01)
    clock[0] = 106 * S
    host = Host(path, again(Unanswered(1, 100 * S, 101 * S)))
    assert host.next(Drank).animal == "m07"
    host.close()


@pytest.mark.parametrize("line,reason", [
    (b'{"type":"hello","proto":2}\n', "proto"),
    (b'{"type":"dose","n":1,"at":1}\n', "no_hello"),
    (b"{nope\n", "not_json"),
    (b"{nope\n" + b"more\n" * 50_000, "not_json"),
    (b"x" * 600_000, "too_long"),
])
def test_another_proto_is_refused(serve, path, line, reason):
    serve(Pushed())
    host = Host(path, hello=None)
    host.send(line)                             # taken to the end, so that no reset hides the error
    assert host.read() == Error(reason)
    assert host.read() is None
    host.close()


def test_a_broken_line_after_hello_closes_and_a_reconnect_works(serve, path):
    source = Pushed()
    serve(source)
    host = Host(path)
    host.send(b'{"type":"dose_late","n":1}\n')
    assert host.next(Error) == Error("unknown_type")
    assert host.read() is None
    host.close()
    again = Host(path)
    source.push(1)
    assert again.next(Reading).at == 1
    again.close()


def test_the_newest_connection_wins(serve, path):
    source = Pushed()
    serve(source)
    first = Host(path)
    second = Host(path)
    assert first.next(Error) == Error("replaced")
    assert first.read() is None
    source.push(7)
    assert second.next(Reading).at == 7
    first.close()
    second.close()


def test_a_connection_that_says_nothing_displaces_nobody(serve, path):
    source = Pushed()
    serve(source)
    host = Host(path)
    silent = [Host(path, hello=None) for _ in range(3)]
    source.push(7)
    assert host.next(Reading).at == 7
    host.close()
    for s in silent:
        s.close()


def test_an_answer_due_while_disconnected_arrives_with_the_next_hello(serve, path):
    source = Pushed()
    clock = [100 * S]
    serve(source, clock=lambda: clock[0])
    host = Host(path)
    host.send(Dose(5, 100 * S), DoseEnd(5, 100 * S, "yes"))
    for k in range(4):
        source.push(100 * S + k * S, drinkers=("m08",) if k == 2 else ())
        host.next(Reading)
    host.close()
    time.sleep(0.2)
    clock[0] = 106 * S
    source.push(104 * S)
    settle(source)
    back = Host(path, again(Unanswered(5, 100 * S, 100 * S)))
    answer = back.next(Drank)
    assert (answer.n, answer.animal) == (5, "m08")
    assert back.quiet(0.3)                      # and only once
    back.close()
    third = Host(path, again(Unanswered(5, 100 * S, 100 * S)))
    assert third.next(Drank) == answer          # had it been lost on the way
    third.close()


@pytest.mark.parametrize("missed", ["both", "second"])
def test_one_drink_is_not_credited_twice_after_a_reconnect(serve, path, missed):
    """The final review's C1: reward 2's drink falls in reward 1's time if reward 2 is unknown."""
    source = Pushed()
    clock = [99 * S]
    serve(source, clock=lambda: clock[0])
    first = (Dose(1, 100 * S), DoseEnd(1, 100 * S + S // 2, "yes"))
    host = Host(path)
    if missed == "second":
        host.send(*first, HELLO)                # the hello's reply shows the rest was read
        host.next(ServiceHello)
    host.close()
    time.sleep(0.2)
    for k in range(17):
        source.push(100 * S + k * S // 2, drinkers=("m08",) if k == 5 else ())
    settle(source)
    clock[0] = 108 * S
    time.sleep(0.2)
    back = Host(path, again(Unanswered(1, 100 * S, 100 * S + S // 2),
                            Unanswered(2, 101 * S + S // 2, 102 * S)))
    got = [back.next(Drank) for _ in range(2)]
    assert [(d.n, d.reason, d.animal) for d in got] == [(1, "cut_short", None), (2, None, "m08")]
    back.close()


def test_a_new_session_gets_no_old_answer_or_old_reading(serve, path):
    source = Pushed(judges_drinking=False)
    clock = [100 * S]
    serve(source, clock=lambda: clock[0])
    host = Host(path)
    host.send(Dose(5, 100 * S))
    source.push(100 * S, "confirmed", "m07")
    host.next(Reading)
    host.close()
    source.push(101 * S, "confirmed", "m07")    # labelled for a session that is over
    settle(source)
    clock[0] = 140 * S
    new = Host(path, again(session="s2", animals=("m08",)))
    assert new.quiet(0.3)
    source.push(141 * S, "confirmed", "m07")
    assert new.next(Reading).seen == "unknown"
    new.close()


def test_a_drinker_outside_the_session_is_not_named(serve, path):
    source = Pushed(animals=("m07", "zz9"))
    clock = [100 * S]
    serve(source, clock=lambda: clock[0])
    host = Host(path)
    host.send(Dose(1, 100 * S), DoseEnd(1, 100 * S, "yes"))
    for k in range(5):
        clock[0] = 100 * S + k * S
        source.push(clock[0], drinkers=("zz9",) if k == 1 else ())
        settle(source)
    answer = host.next(Drank)
    assert (answer.reason, answer.animals, answer.unknown_drinker) == ("not_enrolled", (), True)
    host.close()


def test_an_answer_is_out_within_answer_ms_with_no_camera(serve, path):
    serve(Pushed())
    host = Host(path)
    start = time.monotonic_ns()
    host.send(Dose(1, start), DoseEnd(1, start, "yes"))
    assert host.next(Drank).reason == "camera_stopped"
    assert time.monotonic_ns() - start < (3000 + host.hello.answer_ms) * 1_000_000
    host.close()


class Broken(Pushed):
    """A camera that fails, or ends, once told to."""

    def __init__(self, how):
        super().__init__()
        self.how, self.now = how, threading.Event()

    def frames(self):
        while not self.now.wait(0.02):
            yield None
        if self.how == "raises":
            raise RuntimeError("the camera was unplugged")
        if self.how == "bad look":
            yield Frame(Reading("nobody", None, None, 1, "r1", 1),
                        Look(1, "r1", 1, True, ("m07",), confidence=95))


@pytest.mark.parametrize("how", ["raises", "ends", "bad look"])
def test_a_failed_camera_ends_the_service_so_that_it_can_be_restarted(path, how):
    source = Broken(how)
    service = Service(source, path)
    service.start()
    host = Host(path)
    source.now.set()
    with pytest.raises((RuntimeError, ValueError)):
        service.wait(LIMIT)
    assert host.read() is None and not os.path.exists(path)
    host.close()
    service.stop()                              # nothing left to do, and no error
    again_ = Service(Pushed(), path)
    again_.start()
    Host(path).close()
    again_.stop()


def test_a_failure_in_the_socket_thread_ends_the_service_too(path, monkeypatch):
    service = Service(Pushed(), path)
    monkeypatch.setattr(service, "_take_reading", lambda: 1 / 0)
    service.start()
    host = Host(path)
    with pytest.raises(ZeroDivisionError):
        service.wait(LIMIT)
    assert host.read() is None and not os.path.exists(path)
    host.close()
    service.stop()


def test_a_host_that_stops_reading_loses_readings_not_answers(serve, path):
    class Fast(Pushed):
        sent = 0

        def frames(self):
            while True:
                self.sent += 1
                time.sleep(0.0005)
                yield Frame(Reading("nobody", None, None, self.sent, "r1", self.sent),
                            Look(self.sent, "r1", self.sent, True), b"\xff\xd8" + bytes(200_000))

    source = Fast(judges_drinking=False)
    serve(source)
    host = Host(path)
    time.sleep(1.0)                             # long enough to fill any socket buffer
    for n in range(1, 201):
        host.send(Dose(n, n), DoseEnd(n, n, "yes"))
    before = source.sent
    time.sleep(0.5)
    assert source.sent - before > 100           # the camera side never waited for the host
    answers, frames = [], []
    while len(answers) < 200:
        msg = host.read()
        (answers if isinstance(msg, Drank) else frames).append(msg)
    assert [a.n for a in answers] == list(range(1, 201))
    assert {a.reason for a in answers} == {"judge_off"}
    numbers = [f.frame for f in [*frames, host.next(Reading)]]
    assert numbers == sorted(numbers) and numbers[-1] - numbers[0] > 100 + len(numbers)  # dropped
    host.close()


def test_picture_pacing(serve, path):
    source = Pushed()
    clock = [10 * S]
    serve(source, clock=lambda: clock[0])
    host = Host(path)

    def picture(t, seen="nobody", animal=None, **kw):
        clock[0] = round(t * S)
        source.push(clock[0], seen, animal, **kw)
        return host.next(Reading).jpeg is not None

    assert picture(10.0)                        # any reading carries one
    assert not picture(11.9)
    assert picture(12.0)                        # 2 s later
    assert not picture(12.5, "unknown")         # a new unknown face, but 0.5 s after the last
    assert picture(13.0, "unknown")             # owed, and given once 1 s has passed
    assert not picture(14.5, "unknown")         # the same face: back to every 2 s
    assert picture(15.0, "unknown")
    assert not picture(16.5, "confirmed", "m07")
    assert picture(16.6, "unknown")             # new again
    assert not picture(17.0, "unknown", jpeg=None)
    assert not picture(18.7, jpeg=bytes(MAX_JPEG + 1))      # too big to send: the reading still goes
    assert picture(18.8)
    host.close()


def test_a_leftover_socket_file(serve, path):
    dead = socket.socket(socket.AF_UNIX)
    dead.bind(path)
    dead.close()
    source = Pushed()
    serve(source)
    assert os.stat(path).st_mode & 0o777 == 0o660
    host = Host(path)
    with pytest.raises(OSError):
        Service(Pushed(), path).start()
    source.push(3)
    assert host.next(Reading).at == 3           # the live one keeps its host and its file
    host.close()
    Host(path).close()


def test_a_file_that_is_not_a_socket_is_left_alone(path):
    Path(path).write_text("notes")
    with pytest.raises(OSError):
        Service(Pushed(), path).start()
    assert Path(path).read_text() == "notes"


def test_stop_ends_every_thread_and_removes_the_file(path):
    before = threading.active_count()
    service = Service(Pushed(), path)
    service.start()
    host = Host(path)
    service.stop()
    assert threading.active_count() == before and not os.path.exists(path)
    assert host.read() is None
    host.close()


@pytest.mark.parametrize("script", [
    {"steps": []},
    {"steps": [{"at_ms": 5}]},
    {"steps": [{"at_ms": 0}, {"at_ms": 0}]},
    {"steps": [{"at_ms": 0, "sean": "nobody"}]},
    {"steps": [{"at_ms": 0, "seen": "confirmed"}]},
    {"steps": [{"at_ms": 0, "drinkers": ["M07"]}]},
    {"steps": [{"at_ms": 0, "confidence": 95}]},
    {"steps": [{"at_ms": "0"}]},
    {"steps": [{"at_ms": 0}], "frame_ms": 0},
    {"steps": [{"at_ms": 0}], "speed": 2},
])
def test_a_script_that_makes_no_sense_is_refused_at_once(script):
    with pytest.raises(ValueError):
        standin.Scripted({"animals": ["m07"], **script})


def test_the_stand_in_exits_with_an_error_if_its_camera_fails(path, tmp_path, monkeypatch):
    script = tmp_path / "script.json"
    script.write_text('{"steps": [{"at_ms": 0}]}')
    monkeypatch.setattr(standin.Scripted, "frames", lambda self: iter([None]))
    monkeypatch.setattr(signal, "signal", lambda *_: None)
    with pytest.raises(RuntimeError):
        standin.main([str(script), "--socket", path])


def test_the_stand_in_runs_from_the_command_line(path, tmp_path):
    script = tmp_path / "script.json"
    script.write_text(json.dumps({"animals": ["m07"], "steps": [
        {"at_ms": 0, "seen": "confirmed", "animal": "m07"}]}))
    proc = subprocess.Popen([sys.executable, "-m", "wl_touchtrain.faceid.standin", str(script),
                             "--socket", path], stdout=subprocess.PIPE, text=True)
    try:
        assert path in proc.stdout.readline()   # printed once it is listening
        host = Host(path)
        assert host.hello.judges_drinking is False
        reading = host.next(Reading)
        assert reading.animal == "m07" and reading.jpeg.startswith(b"\xff\xd8")
        host.close()
    finally:
        proc.terminate()
        assert proc.wait(LIMIT) == 0
        proc.stdout.close()
    assert not os.path.exists(path)
