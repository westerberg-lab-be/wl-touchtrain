"""The identity service: a Unix socket that tells one host who is at the screen and who drank
(docs/superpowers/specs/2026-12-23-identity-feed-design.md §3, §4).

Two threads. One takes frames from a `Source` and never waits for the host. The other does all the
socket work through a selector, never blocking on any one connection, and keeps the answers'
deadlines. If the host reads slowly the waiting reading is overwritten by the next; answers queue.
If either thread fails the service ends, and `wait` raises the reason, so a supervisor can restart it.
"""

from __future__ import annotations

import contextlib
import fcntl
import os
import selectors
import socket
import stat
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from typing import Protocol

from .answers import ANSWER_NS, STALE_NS, Answers, Look
from .feed import (
    MAX_JPEG, MAX_LINE, Dose, DoseEnd, Drank, Error, FeedError, HostHello, Msg, Reading,
    ServiceHello, decode, encode,
)

SOCKET = "/run/wl-kiosk/identity.sock"
PICTURE_NS = 2_000_000_000          # a picture at most this often,
NEW_FACE_NS = 1_000_000_000         # or this, for the first of an unknown face
TICK_S = 0.05                       # how often deadlines are looked at
LINGER_S = 1.0                      # how long a closing connection may take to read its error
CAMERA_STOP_S = 2.0                 # how long `stop` waits for the source to yield


@dataclass(frozen=True, slots=True)
class Frame:
    """One camera frame. `reading.jpeg` stays None: the service decides which readings carry one."""

    reading: Reading
    look: Look
    jpeg: bytes | None = None


class Source(Protocol):
    model: str
    animals: frozenset[str]         # those the model knows
    judges_drinking: bool

    def frames(self) -> Iterator[Frame | None]:
        """Frames as they come, and None, at least twice a second, while there is none."""


class _Conn:
    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock
        self.inbox = b""
        self.outbox = b""                       # the line now being sent, perhaps part sent
        self.queue: deque[Msg] = deque()        # every one of these is sent
        self.close_by: float | None = None      # closing: when to stop waiting for it to hang up
        self.shut = False                       # closing: all is sent, and it has been told so


class Service:
    def __init__(self, source: Source, path: str = SOCKET,
                 clock: Callable[[], int] = time.monotonic_ns, *, name: str = "identity",
                 on_hello: Callable[[], None] | None = None) -> None:
        self._source, self._path, self._clock, self._name = source, path, clock, name
        self._on_hello = on_hello
        self._stopping = threading.Event()
        self._ended = threading.Event()
        self._error: BaseException | None = None
        self._camera: threading.Thread | None = None
        self._selector = selectors.DefaultSelector()

        # Shared by the two threads, under the lock.
        self._lock = threading.Lock()
        self._answers: Answers | None = None
        self._due: list[Drank] = []             # answers the camera thread found due
        self._waiting: Frame | None = None      # the newest reading not yet sent
        self._recognized: frozenset[str] = frozenset()   # in the session and known to the model
        self._new_face = False                  # an unknown face has had no picture yet
        self._last_seen = "nobody"

        # The socket thread's own.
        self._conns: set[_Conn] = set()
        self._host: _Conn | None = None         # said hello, and gets the readings
        self._newcomer: _Conn | None = None     # has not said hello
        self._pictured_at: int | None = None

    # --- Starting and stopping ---

    def start(self) -> None:
        """Listen and begin. Raises OSError if a live service has the path, or a file that is not a
        socket does. A service starts once."""
        self._lock_file = open(self._path + ".lock", "w")       # left in place: only the lock counts
        try:
            fcntl.flock(self._lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._listener = self._listen()
        except OSError:
            self._lock_file.close()
            raise
        self._wake_r, self._wake_w = socket.socketpair()
        self._wake_r.setblocking(False)
        self._wake_w.setblocking(False)
        self._selector.register(self._listener, selectors.EVENT_READ)
        self._selector.register(self._wake_r, selectors.EVENT_READ)
        self._answers = Answers(self._clock(), self._source.judges_drinking)
        self._camera = threading.Thread(target=self._run, args=(self._watch,), daemon=True,
                                        name="identity-camera")
        self._camera.start()
        threading.Thread(target=self._run, args=(self._serve, self._shut), daemon=True,
                         name="identity-socket").start()

    def _listen(self) -> socket.socket:
        """Holding the lock, so a socket already at the path is one that a crash left."""
        if os.path.lexists(self._path):
            if not stat.S_ISSOCK(os.lstat(self._path).st_mode):
                raise FileExistsError(f"{self._path} exists and is not a socket")
            os.unlink(self._path)
        listener = socket.socket(socket.AF_UNIX)
        try:
            listener.bind(self._path)
            os.chmod(self._path, 0o660)         # before listen, so nobody connects sooner
            listener.listen()
            listener.setblocking(False)
        except OSError:
            listener.close()
            raise
        return listener

    def _run(self, work: Callable[[], None], after: Callable[[], None] | None = None) -> None:
        """Either thread. If one fails, or ends unasked, the whole service ends: half of one would
        keep the path and tell the host nothing."""
        try:
            work()
            if not self._stopping.is_set():
                raise RuntimeError("the camera source ended")
        except BaseException as error:
            if self._error is None:
                self._error = error
        finally:
            self._stopping.set()
            self._wake()
            if after is not None:
                after()

    def _shut(self) -> None:
        """The socket thread's last act."""
        for conn in list(self._conns):
            self._drop(conn)
        self._selector.close()
        self._listener.close()
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self._path)
        self._lock_file.close()                 # after the unlink: the next service's file is its own
        self._ended.set()

    def wait(self, timeout: float | None = None) -> bool:
        """Wait for the service to end. Raises what ended it, unless that was `stop`."""
        ended = self._ended.wait(timeout)
        if ended and self._error is not None:
            raise self._error
        return ended

    def stop(self) -> None:
        """End it, and wait. A source that blocks for longer than it promised is left behind."""
        if self._camera is None:
            return                              # it never started
        self._stopping.set()
        self._wake()
        self._ended.wait()
        self._camera.join(CAMERA_STOP_S)
        self._wake_r.close()
        self._wake_w.close()

    def _wake(self) -> None:
        with contextlib.suppress(OSError):      # a wake is already waiting, or all is closed
            self._wake_w.send(b"x")

    # --- The camera thread ---

    def _watch(self) -> None:
        last: tuple[str, int] | None = None
        for frame in self._source.frames():
            if self._stopping.is_set():
                return
            if frame is None:
                continue
            run, count = frame.reading.run, frame.reading.frame
            if last is not None and run == last[0] and count <= last[1]:
                continue                        # the count did not advance: a frozen camera
            last = (run, count)
            encode(frame.reading)               # a source's bad reading stops here, not in a send
            with self._lock:
                self._due += self._answers.look(frame.look, self._clock())
                reading = self._relabel(frame.reading)
                if reading.seen != "unknown":
                    self._new_face = False
                elif self._last_seen != "unknown":
                    self._new_face = True
                self._last_seen = reading.seen
                self._waiting = replace(frame, reading=reading)
            self._wake()

    def _relabel(self, r: Reading) -> Reading:
        """A reading names only animals in the session that the model knows."""
        if r.seen == "confirmed" and r.animal not in self._recognized:
            return replace(r, seen="unknown", animal=None, confidence=None)
        if r.animals:
            return replace(r, animals=tuple(a for a in r.animals if a in self._recognized))
        return r

    # --- The socket thread ---

    def _serve(self) -> None:
        while not self._stopping.is_set():
            for key, events in self._selector.select(TICK_S):
                if key.fileobj is self._listener:
                    self._accept()
                elif key.fileobj is self._wake_r:
                    try:
                        self._wake_r.recv(4096)
                    except BlockingIOError:
                        pass
                elif key.data in self._conns:   # not dropped earlier in this same round
                    if events & selectors.EVENT_READ:
                        self._read(key.data)
            with self._lock:
                due = self._due + self._answers.tick(self._clock())
                self._due = []
            if self._host is not None:          # with no host there are none: see Answers
                self._host.queue.extend(due)
            for conn in list(self._conns):
                self._write(conn)

    def _accept(self) -> None:
        try:
            sock, _ = self._listener.accept()
        except OSError:
            return                              # it left before it was let in
        sock.setblocking(False)
        if self._newcomer is not None:
            self._drop(self._newcomer)          # one may wait to say hello: the newest
        self._newcomer = _Conn(sock)
        self._conns.add(self._newcomer)
        self._selector.register(sock, selectors.EVENT_READ, self._newcomer)

    def _drop(self, conn: _Conn) -> None:
        self._conns.discard(conn)
        self._forget(conn)
        self._selector.unregister(conn.sock)
        conn.sock.close()

    def _forget(self, conn: _Conn) -> None:
        if conn is self._host:
            self._host = None
            with self._lock:
                self._answers.disconnect()
                self._due = []                  # it will ask for these again
        if conn is self._newcomer:
            self._newcomer = None

    def _close(self, conn: _Conn, reason: str) -> None:
        """Say why, then close once it has hung up. Closing with its input unread would, on Linux,
        reset the connection and could cost it the reason."""
        self._forget(conn)
        conn.queue.append(Error(reason))
        conn.close_by = time.monotonic() + LINGER_S

    def _read(self, conn: _Conn) -> None:
        try:
            data = conn.sock.recv(65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self._drop(conn)
            return
        if conn.close_by is not None:
            return                              # closing: what it still sends is not read
        *lines, conn.inbox = (conn.inbox + data).split(b"\n")
        try:
            for line in lines:
                self._handle(conn, decode(line + b"\n", "host"))
                if conn.close_by is not None:
                    return
            if len(conn.inbox) >= MAX_LINE:
                raise FeedError("too_long", "no newline in a whole line's length")
        except FeedError as bad:
            self._close(conn, bad.kind)

    def _handle(self, conn: _Conn, msg: Msg) -> None:
        if isinstance(msg, HostHello):
            self._welcome(conn, msg)
            return
        if conn is not self._host:
            self._close(conn, "no_hello")
            return
        now = self._clock()
        with self._lock:
            if isinstance(msg, Dose):
                due = self._answers.dose(msg, now)
            else:
                assert isinstance(msg, DoseEnd)
                due = self._answers.dose_end(msg, now)
        conn.queue.extend(due)

    def _welcome(self, conn: _Conn, hello: HostHello) -> None:
        if self._host is not None and self._host is not conn:
            self._close(self._host, "replaced")
        self._forget(conn)
        self._host = conn
        with self._lock:
            due = self._answers.connect(self._clock(), hello.session, hello.animals,
                                        hello.unanswered)
            self._due = []                      # those are among `due`, or not for this session
            self._recognized = self._source.animals & frozenset(hello.animals)
            self._waiting = None                # labelled for the session before this one
        conn.queue.append(ServiceHello(
            self._name, self._source.model, self._source.judges_drinking,
            tuple(a for a in hello.animals if a not in self._source.animals),
            STALE_NS // 1_000_000, ANSWER_NS // 1_000_000))
        conn.queue.extend(due)
        if self._on_hello is not None:
            self._on_hello()

    def _write(self, conn: _Conn) -> None:
        """Send what the socket will take now: queued messages first, then the newest reading."""
        try:
            while not conn.shut and (conn.outbox or self._fill(conn)):
                conn.outbox = conn.outbox[conn.sock.send(conn.outbox):]
        except BlockingIOError:
            pass
        except OSError:
            self._drop(conn)
            return
        if conn.close_by is not None:
            if time.monotonic() > conn.close_by:
                self._drop(conn)
                return
            if not conn.outbox and not conn.shut:
                conn.shut = True
                with contextlib.suppress(OSError):
                    conn.sock.shutdown(socket.SHUT_WR)
        events = selectors.EVENT_READ | (selectors.EVENT_WRITE if conn.outbox else 0)
        self._selector.modify(conn.sock, events, conn)

    def _fill(self, conn: _Conn) -> bool:
        """Put the next line in an empty outbox. False if there is none."""
        if conn.queue:
            conn.outbox = encode(conn.queue.popleft())
        elif conn is self._host:
            reading = self._take_reading()
            if reading is not None:
                conn.outbox = encode(reading)
        return bool(conn.outbox)

    def _take_reading(self) -> Reading | None:
        """The newest reading, with its picture if one is due. Pacing counts only pictures taken
        here, so one lost with an overwritten reading is offered again by the next."""
        now = self._clock()
        with self._lock:
            frame, self._waiting = self._waiting, None
            if frame is None:
                return None
            if not frame.jpeg or len(frame.jpeg) > MAX_JPEG:
                return frame.reading
            gap = NEW_FACE_NS if self._new_face else PICTURE_NS
            if self._pictured_at is not None and now - self._pictured_at < gap:
                return frame.reading
            self._pictured_at = now
            self._new_face = False
            return replace(frame.reading, jpeg=frame.jpeg)
