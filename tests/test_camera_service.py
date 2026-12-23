"""The C++ service (camera/src/service.cpp) passes the Python service's own tests.

Every test in tests/test_identity_service.py runs here with `Service` replaced by `Cpp`, which drives the C++ one in a process of
its own (`service-check`) from the same source."""

import base64
import json
import os
import queue
import signal
import subprocess
import threading
import types

import pytest

import test_identity_service as python
from camera_build import binary
from test_identity_service import path  # noqa: F401  a fixture

#: Tests of the Python that say nothing of the C++, and why.
NOT_HERE = {
    "test_a_failure_in_the_socket_thread_ends_the_service_too": "reaches inside; its own version is below",
    "test_a_script_that_makes_no_sense_is_refused_at_once": "the stand-in's",
    "test_the_stand_in_exits_with_an_error_if_its_camera_fails": "the stand-in's",
    "test_the_stand_in_runs_from_the_command_line": "the stand-in's",
}

#: Without the running test's name, which pytest puts there: one is 600,000 characters, more than Linux takes.
ENV = {k: v for k, v in os.environ.items() if k != "PYTEST_CURRENT_TEST"}


class Cpp:
    """The Python `Service`'s face on the C++ one."""

    def __init__(self, source, path, clock=None, *, name="identity", on_hello=None):
        self._source, self._path, self._clock, self._on_hello = source, path, clock, on_hello
        self._about = {"name": name, "model": source.model, "animals": sorted(source.animals),
                       "judges_drinking": source.judges_drinking, "now": clock() if clock else None}
        self._run, self._threads, self._stopping = None, [], threading.Event()
        self._writing, self._jpeg = threading.Lock(), None

    def start(self):
        run = subprocess.Popen([binary("service-check"), self._path], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, env=ENV)
        self._tell(self._about, run)
        if run.stdout.readline() != b"listening\n":
            _, why = run.communicate(timeout=10)
            raise OSError(why.decode())
        self._run = run
        work = [self._feed, self._listen] + ([self._keep_time] if self._clock else [])
        self._threads = [threading.Thread(target=w, daemon=True) for w in work]
        for t in self._threads:
            t.start()

    def _tell(self, obj, run=None):
        with self._writing:
            try:
                to = (run or self._run).stdin
                to.write(json.dumps(obj).encode() + b"\n")
                to.flush()
            except (BrokenPipeError, ValueError):       # it has ended
                pass

    def _feed(self):
        try:
            for frame in self._source.frames():
                if self._stopping.is_set() or self._run.poll() is not None:
                    return
                if frame is None:
                    continue
                r, k = frame.reading, frame.look
                same = frame.jpeg is not None and frame.jpeg == self._jpeg
                self._jpeg = frame.jpeg
                self._tell({
                    "reading": {"seen": r.seen, "animal": r.animal, "confidence": r.confidence, "at": r.at, "run": r.run,
                                "frame": r.frame, "animals": r.animals},
                    "look": {"at": k.at, "run": k.run, "frame": k.frame, "spout_seen": k.spout_seen, "drinkers": k.drinkers,
                             "unknown_drinker": k.unknown_drinker, "unsure": k.unsure, "confidence": k.confidence},
                    "jpeg": "same" if same else None if frame.jpeg is None else base64.b64encode(frame.jpeg).decode(),
                    "now": self._clock() if self._clock else None})
            self._tell({"ends": "the camera source ended"})
        except Exception as bad:  # noqa: BLE001  whatever the source raised
            self._tell({"ends": str(bad)})

    def _listen(self):
        for line in self._run.stdout:
            assert line == b"hello\n"
            if self._on_hello is not None:
                self._on_hello()

    def _keep_time(self):
        while not self._stopping.wait(0.005):
            self._tell({"now": self._clock()})

    def wait(self, timeout=None):
        try:
            code = self._run.wait(timeout)
        except subprocess.TimeoutExpired:
            return False
        if code != 0:
            raise RuntimeError(self._run.stderr.read().decode())
        return True

    def stop(self):
        if self._run is None or self._stopping.is_set():
            return
        failed = self._run.poll() is not None
        self._stopping.set()
        if not failed:
            self._run.send_signal(signal.SIGTERM)
            assert self._run.wait(5) == 0, self._run.stderr.read().decode()
        for t in self._threads:
            t.join(5)
        for pipe in (self._run.stdin, self._run.stdout, self._run.stderr):
            try:
                pipe.close()
            except BrokenPipeError:
                pass


@pytest.fixture
def serve(path):  # noqa: F811
    running = []

    def start(source, **kw):
        service = Cpp(source, path, **kw)
        service.start()
        running.append(service)
        return service

    yield start
    for service in running:
        service.stop()


def _here(test):
    """The same test, finding `Cpp` where it looks for `Service`."""
    copy = types.FunctionType(test.__code__, {**vars(python), "Service": Cpp}, test.__name__, test.__defaults__, test.__closure__)
    copy.__dict__.update(test.__dict__)
    copy.__doc__ = test.__doc__
    return copy


THEIRS = {name: test for name, test in vars(python).items() if name.startswith("test_")}
globals().update({name: _here(test) for name, test in THEIRS.items() if name not in NOT_HERE})


def test_nothing_is_left_out_that_no_longer_exists():
    assert set(NOT_HERE) <= set(THEIRS)


def test_a_failure_in_the_socket_thread_ends_the_service_too(path):  # noqa: F811
    source = python.Pushed()
    source.model = "x" * 201                    # a hello that cannot be written
    service = Cpp(source, path)
    service.start()
    host = python.Host(path, hello=None)
    host.send(python.HELLO)
    with pytest.raises(RuntimeError, match="model"):
        service.wait(python.LIMIT)
    assert host.read() is None and not python.os.path.exists(path)
    host.close()
    service.stop()


def test_a_source_that_hangs_does_not_keep_the_program_alive(path):  # noqa: F811
    """The kiosk's supervisor can start it again only once it has ended."""
    source = python.Pushed()
    source.waiting = queue.Queue()
    service = Cpp(source, path)
    service.start()
    service._tell({"hang": True})
    service._run.send_signal(signal.SIGTERM)
    assert service._run.wait(10) != 0 and b"camera" in service._run.stderr.read()
    service.stop()
