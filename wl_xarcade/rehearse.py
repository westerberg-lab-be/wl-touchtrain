"""A rehearsal: the reward board's program and the camera program run together for as long as you like on simulated hardware, cables are
pulled and programs stopped, and in the end what each part recorded is compared with what happened.

    cmake -S camera -B camera/build -G Ninja && cmake --build camera/build      # once
    python -m wl_xarcade.rehearse OUT --minutes 120 --seed 1

Real here: the board's C core and frame splitting (`firmware/host/board_sim.c`), the camera program with its feed, log and pictures, and
both links. Simulated: USB, the pump, the recorder's barcode, the camera's pictures and what is seen in them. **Not wl-xcon:** `Host` stands
in for it, with this repository's own ends of the two links, until wl-xcon speaks protocol 4 and has its end of the camera's feed.

It says nothing of speed on the kiosk, and nothing of the board's own USB, watchdog, code output or scale.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from . import bench
from .bridge import protocol
from .bridge.protocol import Ack, ClearAnomaly, Code, Dose, RewardEnd, Stop
from .faceid import feed

ROOT = Path(__file__).resolve().parents[1]
S = 1_000_000_000
ANIMALS = ("a01", "a02")
ANSWER_LIMIT_S = 15.0               # for the board: far more than its 20 ms, since this computer may be busy
READY_LIMIT_S = 5.0                 # for the pump to take a next reward
MINUTE_S = 65.0                     # in which the host asks for no more than the board gives in 60
STOP_ONE_IN = 12                    # rewards that the host stops on the way
BACK_LIMIT_S = 30.0                 # from the end of a fault to a reward that works again
LATE_PULSE_S = 1.0                  # after its reward ended for the host: the board's limit without a heartbeat
ANSWER_S = 2.0                      # the feed's `answer_ms`; one second more is allowed (docs/identity-feed-note.md)
STALL_S = 0.5                       # this computer held a program up for so long: it may miss a heartbeat
STALL_OVER_S = 5.0                  # such a stall excuses no longer than this after its end
STALL_MAKES = ("no answer", "Nack(NOT_ARMED)", "Nack(NOT_OPEN)", "did not report armed")   # of the link's failures. It loses no message: 10 s unread lost none
MAY_EXCUSE = 0.25                   # of the rewards, by such stalls alone
LOSE_EVERY = 1500                   # pictures, 50 s of them, and the simulated camera is lost
SETTLE_S = 6.0                      # at the end: 3 s after the last reward are judged, and an answer may take a moment


@dataclass(frozen=True, slots=True)
class Event:
    at: int                         # monotonic ns
    what: str
    arg: str
    us: int = 0                     # the board's own clock


class Board:
    """`board_sim`, and all it says has happened."""

    def __init__(self, port: Path) -> None:
        self.port, self.events, self.died = port, [], []

    def __enter__(self) -> Board:
        host = ROOT / "firmware" / "host"
        subprocess.run(["make", "-C", host, "sim"], check=True, stdout=subprocess.DEVNULL)
        self.run = subprocess.Popen([host / "build" / "board_sim", self.port], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self._add(self.run.stdout.readline())       # plugged in
        self._reader = threading.Thread(target=lambda: [self._add(line) for line in self.run.stdout], daemon=True)
        self._reader.start()
        return self

    def __exit__(self, *exc) -> None:
        early = self.run.poll()
        try:
            self.run.stdin.close()
        except OSError:
            pass
        try:
            code = self.run.wait(5) if early is None else early or "without an error"
        except subprocess.TimeoutExpired:
            self.run.kill()
            self.run.wait()
            self.died.append("the simulated board did not end when it was told to")
            return
        if code:
            self.died.append(f"the simulated board ended by itself: {code}")
        self._reader.join(5)
        self.run.stdout.close()

    def _add(self, line: str) -> None:
        at, us, what, *arg = line.split()
        self.events.append(Event(int(at), what, *arg or [""], int(us)))

    def tell(self, command: str) -> None:
        self.run.stdin.write(command + "\n")


class Camera:
    """The camera program, with a simulated camera that is lost now and then, and `a01` always drinking."""

    def __init__(self, program: Path, folder: Path, socket_path: str) -> None:
        self.program, self.folder, self.run, self.stopped, self.died = program, folder, None, [], []
        self.lock, self.over = threading.Lock(), False
        settings = tomllib.loads((ROOT / "camera" / "settings.example.toml").read_text())
        (folder / "script.json").write_text(json.dumps({"animals": list(ANIMALS), "judges_drinking": True, "steps": [
            {"at_ms": 0, "seen": "confirmed", "animal": "a01", "confidence": 0.97, "drinkers": ["a01"]}]}))
        settings["feed"]["socket"] = socket_path
        settings["simulated"] |= {"width": 320, "height": 240, "lose_every": LOSE_EVERY}
        settings["recognition"]["script"] = str(folder / "script.json")
        settings["pictures"] |= {"folder": str(folder / "pictures"), "min_free_gb": 5.0}
        (folder / "camera.toml").write_text("".join(f"[{s}]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in body.items()) for s, body in settings.items()))

    def start(self) -> None:
        with self.lock, (self.folder / "camera.log").open("ab") as said:
            if self.over:
                return
            self.run = subprocess.Popen([self.program, "--settings", self.folder / "camera.toml"], stderr=said)

    def end(self, how: int) -> None:
        """By a signal. What it returned is kept: told to stop, it must end well."""
        if (code := self.run.poll()) is not None:
            self.died.append(f"the camera program ended by itself: {code}")
            return
        self.run.send_signal(how)
        try:
            self.stopped.append((how, self.run.wait(20)))
        except subprocess.TimeoutExpired:
            self.run.kill()
            self.stopped.append((how, self.run.wait()))

    def close(self) -> None:
        with self.lock:
            self.over = True
        self.run.send_signal(signal.SIGCONT)        # it may have been hung
        self.end(signal.SIGTERM)


@dataclass(slots=True)
class Reward:
    """As the host recorded it."""

    n: int
    k: int                          # doses, each a pulse to the pump
    at: int
    life: int                       # of the host: one that restarts asks nothing more of its old rewards
    given: str = "uncertain"
    end_at: int | None = None
    answers: list = field(default_factory=list)
    heard: list[tuple[int, int]] = field(default_factory=list)     # when each came, and since when the feed had been connected
    boot: int | None = None         # the start of the board it was asked of
    result: protocol.Reward | None = None       # the board's, also if it came after the reward had been recorded as uncertain
    stopped_at: int | None = None   # when the board had acknowledged the host's Stop


@dataclass(slots=True)
class Word:
    word: int
    acked: bool = False


class Feed(threading.Thread):
    """The host's end of the camera's feed: always connected or trying to be."""

    def __init__(self, path: str, life: int, rewards: list[Reward]) -> None:
        super().__init__(daemon=True)
        self.path, self.life, self.rewards = path, life, rewards
        self.lock, self.sock, self.ended = threading.Lock(), None, threading.Event()
        self.strange, self.readings, self.connects = [], 0, 0
        self.drops: list[int] = []                      # when the camera program ended the connection
        self.start()

    def tell(self, reward: Reward, msg) -> None:
        with self.lock:
            if self.sock is not None:
                try:
                    self.sock.sendall(feed.encode(msg))
                except OSError:
                    self.sock = None        # the hello after this tells it

    def run(self) -> None:
        while not self.ended.is_set():
            try:
                with socket.socket(socket.AF_UNIX) as sock:
                    sock.settimeout(0.5)
                    sock.connect(self.path)
                    try:
                        self._talk(sock)
                    finally:
                        if not self.ended.is_set():
                            self.drops.append(time.monotonic_ns())
            except (OSError, feed.FeedError) as e:
                if isinstance(e, feed.FeedError):
                    self.strange.append(str(e))
            finally:
                with self.lock:
                    self.sock = None
            self.ended.wait(0.2)

    def _talk(self, sock: socket.socket) -> None:
        with self.lock:
            open_ = tuple(feed.Unanswered(r.n, r.at, r.end_at) for r in self.rewards if r.life == self.life and not r.answers)
            sock.sendall(feed.encode(feed.HostHello(f"life{self.life}", "cage", ANIMALS, open_)))
            self.sock = sock
            self.connects += 1
        since = time.monotonic_ns()
        waiting = b""
        while not self.ended.is_set():
            try:
                got = sock.recv(1 << 16)
            except TimeoutError:
                continue
            if not got:
                return
            *lines, waiting = (waiting + got).split(b"\n")
            for line in lines:
                msg = feed.decode(line + b"\n", "service")
                if isinstance(msg, feed.Reading):
                    self.readings += 1
                elif isinstance(msg, feed.Error):
                    self.strange.append(f"an error: {msg.reason}")
                elif isinstance(msg, feed.Drank):
                    mine = [r for r in self.rewards if (r.n, r.at) == (msg.n, msg.dose_at)]
                    (mine[0].answers if mine else self.strange).append(msg)
                    if mine:
                        mine[0].heard.append((time.monotonic_ns(), since))

    def close(self) -> None:
        self.ended.set()
        self.join(5)


class Died(Exception):
    pass


class Host:
    """Stands in for wl-xcon: opens the board, gives codes and rewards, one at a time, and records what it knows of each."""

    def __init__(self, port: Path, socket_path: str, log, seed: int) -> None:
        self.port, self.path, self.log, self.random = port, socket_path, log, random.Random(seed)
        self.rewards: list[Reward] = []
        self.words: list[Word] = []
        self.faults: list[tuple[int, str]] = []         # what the link raised, and when
        self.links = 0
        self.life, self.die = 1, threading.Event()
        self.feed, self.feeds = None, []

    def run(self, until: float) -> None:
        while time.monotonic() < until:
            self.feed = Feed(self.path, self.life, self.rewards)
            self.feeds.append(self.feed)
            try:
                while time.monotonic() < until:
                    try:
                        self._linked(until)
                    except (bench.Fault, bench.Refused, bench.Busy) as e:
                        self.faults.append((time.monotonic_ns(), str(e)))
                        self._alive()
                        time.sleep(0.2)
                time.sleep(SETTLE_S)
            except Died:
                self.die.clear()
                self.life += 1
            finally:
                self.feed.close()

    def _alive(self) -> bool:
        if self.die.is_set():
            raise Died
        return False

    def _clock(self) -> float:
        """The link looks at it in each of its waits, so that the program can die in any of them, between a question and its answer too."""
        self._alive()
        return time.monotonic()

    def _linked(self, until: float) -> None:
        with bench.Link.open(str(self.port), self.log, ANSWER_LIMIT_S) as link:
            link.clock = self._clock
            bench._begin(link)
            bench._open_session(link)
            self.links += 1
            while time.monotonic() < until:
                link.wait_for(self._alive, self.random.uniform(0.1, 0.8))
                for _ in range(self.random.randint(1, 3)):
                    self._code(link)
                self._ready(link)
                if (k := min(self._size(link), self._room(link.hello_ack.most_a_minute))) > 0:
                    self._reward(link, k)

    def _ready(self, link: bench.Link) -> None:
        """Until the pump can take a reward. The last one is over then, so its result is known, if the board still knows of it."""
        if not link.wait_for(lambda: link.state.juicer_ready or link.state.witness_anomaly, READY_LIMIT_S):
            raise bench.Fault("the pump is not ready")
        last, told = self.rewards[-1] if self.rewards else None, link.result
        if last and not last.result and told and (told.boot, told.reward) == (last.boot, last.n):
            last.result = told
        if link.state.witness_anomaly:
            # wl-xcon compares the pump's own totals first. Here `problems` does, in the end, with what became of every pulse.
            link.request(ClearAnomaly(told.reward))
            if not link.wait_for(lambda: link.state.juicer_ready, READY_LIMIT_S):
                raise bench.Fault("the pump is not ready")

    def _size(self, link: bench.Link) -> int:
        """Mostly a small reward; some that run past the pump's rest, after 16 doses."""
        return self.random.randint(1, 6) if self.random.random() < 0.92 else self.random.choice((16, 17, 40))

    def _room(self, most: int) -> int:
        """The doses it may still ask for in this minute. The board refuses more, and this way it never has to."""
        since = time.monotonic_ns() - round(MINUTE_S * S)
        return most - sum(r.result.sent if r.result else r.k for r in self.rewards if (r.end_at or r.at + 10 * S) > since)

    def _code(self, link: bench.Link) -> None:
        self.words.append(word := Word(len(self.words) % 0xFFFF + 1))
        word.acked = isinstance(link.request(Code(word.word)), Ack)

    def _reward(self, link: bench.Link, k: int) -> None:
        self.rewards.append(r := Reward(len(self.rewards) + 1, k, time.monotonic_ns(), self.life, boot=link.hello_ack.boot))
        self.feed.tell(r, feed.Dose(r.n, r.at))
        try:
            link.request(Dose(r.n, r.k))
            if self.random.randrange(STOP_ONE_IN) == 0:
                link.wait_for(self._alive, self.random.uniform(0, 0.06 * k))
                link.request(Stop())
                r.stopped_at = time.monotonic_ns()
            r.result = bench._result(link, r.n, r.k)
            r.given = "yes" if r.result.end == RewardEnd.DONE else "uncertain" if r.result.sent else "no"
        except bench.Fault as e:
            if "Nack" in str(e) and "for Dose" in str(e):
                r.given = "no"
            raise
        finally:
            if not self.die.is_set():
                r.end_at = time.monotonic_ns()
                self.feed.tell(r, feed.DoseEnd(r.n, r.end_at, r.given))


# What each does, and to which part. A part that nothing was done to has no excuse.
FAULTS = {
    "the board's cable is pulled for 3 s": (lambda b, c, h: (b.tell("unplug"), time.sleep(3), b.tell("plug")), ("board",)),
    "the board's cable is pulled for 0.3 s": (lambda b, c, h: (b.tell("unplug"), time.sleep(0.3), b.tell("plug")), ("board",)),
    "the board resets": (lambda b, c, h: b.tell("reset"), ("board",)),
    "the pump is stuck for 8 s": (lambda b, c, h: (b.tell("pump stuck"), time.sleep(8), b.tell("pump ok")), ("board",)),
    "the pump gets no pulses for 5 s": (lambda b, c, h: (b.tell("line cut"), time.sleep(5), b.tell("line ok")), ("board",)),
    "the recorder's barcode stops for 5 s": (lambda b, c, h: (b.tell("barcode off"), time.sleep(5), b.tell("barcode on")), ()),
    "the camera program is killed": (lambda b, c, h: (c.end(signal.SIGKILL), time.sleep(1), c.start()), ("camera",)),
    "the camera program is told to stop, and started 5 s later": (lambda b, c, h: (c.end(signal.SIGTERM), time.sleep(5), c.start()), ("camera",)),
    "the camera program hangs for 4 s": (lambda b, c, h: (c.run.send_signal(signal.SIGSTOP), time.sleep(4), c.run.send_signal(signal.SIGCONT)), ("camera",)),
    "the host's program dies": (lambda b, c, h: h.die.set(), ("board", "camera", "host")),
}


@dataclass(slots=True)
class Done:
    """A fault, from when it began until it was over."""

    name: str
    began: int
    over: int
    parts: tuple[str, ...] = ("board",)


class Excused:
    """The times in which a part may fail: from the beginning of each cause until the part has been seen to work again, or `at_most_s` after it."""

    def __init__(self, causes: list[tuple[int, int]], good: list[int], at_most_s: float = BACK_LIMIT_S) -> None:
        self.times = [(began, min([over + round(at_most_s * S), *(g for g in good if g > over)])) for began, over in causes]

    def __call__(self, begin: int, end: int) -> bool:
        return any(a <= end and begin <= b for a, b in self.times)


def problems(rewards: list[Reward], words: list[Word], events: list[Event], strange: list, done: list[Done], ended: int, links: list[tuple[int, str]] = (),
             losses: list[int] = (), stalls: list[tuple[int, int]] = (), died: list[str] = (),
             drops: list[int] = (), excused: Counter | None = None) -> list[str]:
    """Where the records and what happened disagree, and what failed though nothing had been done to it. Water the host did not ask for, or does
    not know of, is the worst of them. `excused` counts what only a stall of this computer excuses."""
    out = [*died, *(f"the camera's feed said what it should not have: {s}" for s in strange)]
    done = [*done, *(Done("the camera was lost", t - 3 * S, t, ("camera",)) for t in losses)]
    worked = [r.end_at for r in rewards if r.given == "yes"]
    judged = [r.at for r in rewards if r.answers and r.answers[0].result == "animal"]
    board = Excused([(d.began, d.over) for d in done if "board" in d.parts], worked)
    camera = Excused([(d.began, d.over) for d in done if "camera" in d.parts], judged)
    busy_board, busy_camera = Excused(stalls, worked, STALL_OVER_S), Excused(stalls, judged, STALL_OVER_S)
    excused, by_stalls = Counter() if excused is None else excused, set()

    def stalled(begin: int, end: int) -> int:
        """How much of that time this computer stood still."""
        total = 0
        for a, b in sorted(stalls):                 # the board and this program may both have seen the same one
            total += max(0, min(b, end) - max(a, begin))
            begin = max(begin, b)
        return total

    of: dict[str, Event] = {}                       # what became of each pulse
    for e in events:
        if e.what in ("delivered", "cut", "dropped"):
            if e.arg in of:
                out.append(f"pulse {e.arg} was {of[e.arg].what} and {e.what}")
            of[e.arg] = e
    rises = [e for e in events if e.what == "rise"]
    out += [f"what became of pulse {e.arg} is not known" for e in rises if e.arg not in of]
    waiting, most = 0, 0
    for e in events:
        waiting += (e.what == "rise") - (e.what in ("delivered", "cut", "dropped"))
        most = max(most, waiting)
    if most > 2:
        out.append(f"{most} pulses waited at the pump at once")
    high = None
    for e in events:
        if e.what == "rise":
            high = e
        elif e.what == "reset":                     # it cuts a pulse, as on the real board
            high = None
        elif e.what == "fall" and high:
            if e.us - high.us != 10_000 and e.us:
                out.append(f"pulse {high.arg} lasted {(e.us - high.us) / 1000:.1f} ms, not 10")
            high = None
    if early := [e for e in rises if not rewards or e.at < rewards[0].at]:
        out.append(f"{len(early)} pulses came before any reward was asked for")
    for r, following in zip(rewards, [*rewards[1:], None]):
        sent = [e for e in rises if r.at <= e.at < (following.at if following else math.inf)]
        name = f"reward {r.n} of {r.k} pulses, recorded as given: {r.given},"
        if len(sent) > r.k:
            out.append(f"{name} had {len(sent)}")
        if r.given == "no" and sent:
            out.append(f"{name} had {len(sent)}")
        gave = sum(e.arg in of and of[e.arg].what == "delivered" for e in sent)
        if r.result:
            if r.result.confirmed > gave:
                out.append(f"the board confirmed {r.result.confirmed} doses of reward {r.n}, and the pump gave {gave}")
            if r.result.sent != len(sent):
                out.append(f"the board says it sent {r.result.sent} pulses for reward {r.n}, and {len(sent)} came")
        elif r.given == "uncertain" and sent and following and not any(e.what == "reset" and r.at <= e.at < following.at for e in events):
            out.append(f"the result of reward {r.n} never came, and the board had not been reset")
        if r.stopped_at and any(e.at > r.stopped_at for e in sent):
            out.append(f"a pulse came after reward {r.n} had been stopped")
        if r.given == "yes" and sum(e.arg in of and of[e.arg].what == "delivered" and of[e.arg].at <= r.end_at for e in sent) != r.k:
            out.append(f"{name} was not all delivered")
        # One whose host died has no end of its own: that is when the host did.
        end = r.end_at or min((d.over for d in done if "host" in d.parts and d.over > r.at), default=r.at)
        out += [f"pulse {e.arg} came {(e.at - end) / S:.1f} s after reward {r.n} had ended" for e in sent if e.at > end + round(LATE_PULSE_S * S) + stalled(end, e.at)]
        stopped = r.stopped_at and r.result and r.result.end == RewardEnd.STOPPED and r.result.confirmed == r.result.sent
        if r.given != "yes" and not stopped and not board(r.at, end):
            if busy_board(r.at, end):
                by_stalls.add(r.n)
            else:
                out.append(f"{name} and nothing had been done to the board")
    failed = Counter()
    for at, why in links:
        if not board(at, at):
            if busy_board(at, at) and any(m in why for m in STALL_MAKES):
                excused["links"] += 1
            else:
                failed[f"the link failed, and nothing had been done to it: {why}"] += 1
    for at in drops:
        if not camera(at, at):
            if busy_camera(at, at):
                excused["links"] += 1
            else:
                failed["the camera program's connection ended, and nothing had been done to it"] += 1
    out += [f"{what}{f' ({n} times)' if n > 1 else ''}" for what, n in failed.items()]

    strobed = Counter(e.arg for e in events if e.what == "code")
    asked = Counter(f"0x{w.word:04x}" for w in words)
    sure = Counter(f"0x{w.word:04x}" for w in words if w.acked)
    out += [f"code {w} came out {strobed[w]} times, asked for {asked[w]} and acknowledged {sure[w]}" for w in sorted(asked | strobed)
            if not sure[w] <= strobed[w] <= asked[w]]
    order = [int(e.arg, 16) for e in events if e.what == "code"]
    if any(b < a and a - b < 0x8000 for a, b in zip(order, order[1:])):         # they count up, and begin again after 0xffff
        out.append("the codes did not come out in the order they were asked for")

    last = rewards[-1].life if rewards else 0
    for r, following in zip(rewards, [*rewards[1:], None]):
        if len(r.answers) > 1 and len(set(r.answers)) > 1:
            out.append(f"reward {r.n} was answered in {len(set(r.answers))} ways")
        if not r.answers and (r.life == last or any(q.life == r.life and q.at > r.at + 30 * S for q in rewards)):
            out.append(f"reward {r.n} never had an answer from the camera")
        judged_until = min(r.end_at + 3 * S if r.end_at else r.at + 30 * S, following.at if following else math.inf)
        for came, since in r.heard:
            due = max(judged_until, since)
            if came > due + round((ANSWER_S + 1) * S) + stalled(due, came) and not camera(r.at, due + round((ANSWER_S + 1) * S)):
                out.append(f"the camera's answer to reward {r.n} came {(came - due) / S - ANSWER_S:.1f} s later than it may")
        for a in set(r.answers):
            what = f"reward {r.n}: the camera says {a.result} {a.animal or a.reason or ''}".strip()
            if a.result == "animal" and a.animal != "a01" or a.result == "nobody" or a.reason not in (None, "restarted", "camera_stopped", "cut_short"):
                out.append(f"{what}, and a01 drank")
            elif a.reason and not (a.reason == "cut_short" and following and following.at - r.at < S):
                end = (r.end_at or r.at) + 3 * S
                if busy_camera(r.at, end) and not camera(r.at, end):
                    by_stalls.add(r.n)
                elif not camera(r.at, end):
                    out.append(f"{what}, and nothing had been done to it")
    for part, good, says, it in (("board", worked, "no reward worked", "the board"), ("camera", judged, "the camera program judged no reward", "it")):
        marks = [rewards[0].at, *good, ended] if rewards else []
        out += [f"{says} for {(b - a) / S:.0f} s, and nothing had been done to {it}" for a, b in zip(marks, marks[1:])
                if b - a > BACK_LIMIT_S * S and not any(part in d.parts and a < d.over < b for d in done)]
        for d in done:
            back = min((g for g in good if g > d.over), default=None)
            if part in d.parts and (back or ended) - d.over > BACK_LIMIT_S * S:
                out.append(f"after \"{d.name}\" {says} for {((back or ended) - d.over) / S:.0f} s")
    excused["rewards"] += len(by_stalls)
    if max(len(by_stalls), excused["links"]) > MAY_EXCUSE * len(rewards):
        out.append(f"this computer was too busy: that alone excuses {len(by_stalls)} of {len(rewards)} rewards and {excused['links']} failures of the links, so the run shows little")
    return out


def _logs(folder: Path) -> list[tuple[Path, list[list[str]], list[dict]]]:
    """Each picture log: its rows, the names of the columns first, and what it says of itself."""
    out = []
    for path in sorted(folder.glob("*/*.csv")):
        if path.name not in ("judged.csv", "kept.csv"):
            lines = path.read_bytes().rpartition(b"\n")[0].decode().split("\n")
            out.append((path, [r.split(",") for r in lines if r and not r.startswith("#")], [json.loads(r[1:]) for r in lines if r.startswith("#")]))
    return out


def camera_losses(folder: Path) -> list[int]:
    return [n["stop"]["mono_ns"] for _, _, notes in _logs(folder) for n in notes if n.get("stop", {}).get("why", "").startswith("lost")]


def picture_problems(folder: Path) -> list[str]:
    """The camera program's own files: every picture listed is whole, and no frame is missing from a log."""
    out, seen, kept = [], 0, 0
    for path, rows, _ in _logs(folder):
        whole = [r for r in rows[1:] if len(r) == len(rows[0])]
        at = [k for k, r in enumerate(whole) if r[0]]               # a broken picture has no number, and takes one up
        frames = [int(whole[k][0]) for k in at]
        seen += len(frames)
        if missing := sum(max(0, (b - a) - (n - m)) for a, b, m, n in zip(frames, frames[1:], at, at[1:])):
            out.append(f"{path.name} misses {missing} frames")
        if broken := len(whole) - len(at):
            out.append(f"{path.name} has {broken} broken pictures")
        out += [f"{path.name} has frame {b} after {a}" for a, b in zip(frames, frames[1:]) if b <= a]
    for path in sorted(folder.glob("*/kept.csv")):
        for run, frame, *_ in [r.split(",") for r in path.read_bytes().rpartition(b"\n")[0].decode().split("\n") if r][1:]:
            picture = path.parent / f"{run}-{int(frame):08d}.jpg"
            data = picture.read_bytes() if picture.exists() else b""
            kept += 1
            if not (data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9")):
                out.append(f"{picture.name} is listed and is not a whole picture")
    return out + ["no frame is in any log"] * (seen == 0) + ["no picture was kept"] * (kept == 0)


def memory_mb(pid: int) -> float:
    done = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True)
    return int(done.stdout or 0) / 1024


def rehearse(out: Path, *, program: Path, minutes: float, seed: int, every_s: float, names: list[str] | None = None) -> tuple[str, list[str]]:
    """Returns the report and the problems."""
    out.mkdir(parents=True)
    names = names or list(FAULTS)
    chance, done, sizes, stalls, broke = random.Random(seed), [], defaultdict(list), [], []
    until = time.monotonic() + minutes * 60
    with tempfile.TemporaryDirectory(dir="/tmp") as short, (out / "link.log").open("w") as log, Board(Path(short) / "board") as board:
        camera = Camera(program, out, short + "/feed")       # a socket's path has to be short
        camera.start()
        host = Host(board.port, short + "/feed", log, seed)
        over = threading.Event()

        def harm() -> None:
            order: list[str] = []
            while not over.wait(every_s * chance.uniform(0.7, 1.3)) and time.monotonic() < until - BACK_LIMIT_S:
                order = order or chance.sample(names, len(names))
                name, began = order.pop(), time.monotonic_ns()
                act, parts = FAULTS[name]
                try:
                    act(board, camera, host)
                except (OSError, ValueError) as e:
                    broke.append(f"\"{name}\" could not be done: {e}")
                    return
                done.append(Done(name, began, time.monotonic_ns(), parts))
                try:
                    sizes["camera program"].append(memory_mb(camera.run.pid))
                    sizes["board"].append(memory_mb(board.run.pid))
                except (OSError, ValueError) as e:
                    broke.append(f"the programs' memory could not be read, and no fault was caused after \"{name}\": {e}")
                    return

        def watch() -> None:
            last = time.monotonic_ns()
            while not over.wait(0.05):
                now = time.monotonic_ns()
                if now - last > STALL_S * S:
                    stalls.append((last, now))
                last = now

        threads = [threading.Thread(target=t, daemon=True) for t in (harm, watch)]
        for t in threads:
            t.start()
        try:
            host.run(until)
        finally:
            over.set()
            try:
                for t in threads:
                    t.join()
            finally:
                camera.close()
        ended = time.monotonic_ns()
    late = [(int(e.arg), e.at) for e in board.events if e.what == "late"]
    stalls += [(at - ms * 1_000_000, at) for ms, at in late if ms >= STALL_S * 1000]
    losses, excused = camera_losses(out / "pictures"), Counter()
    drops = [at for f in host.feeds for at in f.drops]
    wrong = problems(host.rewards, host.words, board.events, [s for f in host.feeds for s in f.strange], done, ended, host.faults, losses, stalls,
                     [*board.died, *camera.died, *broke], drops, excused) + picture_problems(out / "pictures")
    if minutes >= 10 and not losses:
        wrong.append("the simulated camera was never lost, which this rehearsal is meant to show")
    wrong += [f"the camera program, told to stop, ended with {code}" for how, code in camera.stopped if how == signal.SIGTERM and code != 0]
    if min(len(host.rewards), len(host.words), sum(f.readings for f in host.feeds)) == 0:
        wrong.append("nothing happened: no rewards, no codes or no readings")

    (out / "record.json").write_text(json.dumps({
        "rewards": [[r.n, r.k, r.at, r.life, r.given, r.end_at, r.result and [r.result.end.name, r.result.sent, r.result.confirmed], r.stopped_at, [f"{a.result} {a.animal or a.reason or ''}".strip() for a in r.answers]] for r in host.rewards],
        "events": [[e.at, e.what, e.arg] for e in board.events], "faults": [[d.name, d.began, d.over] for d in done], "link": host.faults, "camera lost": losses, "stalls": stalls,
        "feed ended": drops}, indent=0))
    given = Counter(r.given for r in host.rewards)
    fate = Counter(e.what for e in board.events)
    results = [r.result for r in host.rewards if r.result]
    ends = Counter(r.end.name for r in results)
    said = Counter(f"{r.answers[0].result} {r.answers[0].reason or ''}".strip() if r.answers else "none: the host had died" for r in host.rewards)
    good = [r.end_at for r in host.rewards if r.given == "yes"]
    took = defaultdict(list)
    for d in done:
        took[d.name].append(min((g for g in good if g > d.over), default=ended) - d.over)
    lines = [f"# Rehearsal, {minutes:g} minutes, seed {seed}", "", f"**{len(wrong)} problems.**", "", *(f"- {w}" for w in wrong[:100]), "",
             f"- Rewards: {len(host.rewards)}. Given: {given['yes']} yes, {given['no']} no, {given['uncertain']} uncertain.",
             f"- Pulses: {fate['rise']} of {sum(r.k for r in host.rewards)} asked for; {fate['delivered']} delivered, {fate['cut']} cut off in the pump, {fate['dropped']} dropped.",
             f"- The board's results: {', '.join(f'{n} {what}' for what, n in ends.most_common())}; {len(host.rewards) - len(results)} rewards have none. "
             f"It confirmed {sum(r.confirmed for r in results)} doses of the {sum(r.sent for r in results)} it sent for them.",
             f"- Codes: {fate['code']} came out, {len(host.words)} asked for, {sum(w.acked for w in host.words)} acknowledged.",
             f"- The camera's answers: {', '.join(f'{n} {what}' for what, n in said.most_common())}.",
             f"- Sessions with the board: {host.links}; connections to the camera program: {sum(f.connects for f in host.feeds)}.",
             f"- The link failed {len(host.faults)} times, the camera program's connection ended {len(drops)} times, the simulated camera was lost {len(losses)} times.",
             f"- This computer stood still for over {STALL_S:g} s {len(stalls)} times. Only that excuses {excused['rewards']} rewards and {excused['links']} failures of the links.",
             f"- Pictures: {sum(max(len(rows) - 1, 0) for _, rows, _ in _logs(out / 'pictures'))} in the logs, {len(list((out / 'pictures').glob('*/*.jpg')))} kept"
             + ("; the disk was too slow for some, which are left out." if "disk is too slow" in (out / "camera.log").read_text() else "."),
             f"- Memory, first and most: {', '.join(f'{what} {s[0]:.0f} and {max(s):.0f} MB' for what, s in sizes.items() if s)}.",
             f"- This computer held the board up {len(late)} times, for {max((ms for ms, _ in late), default=0)} ms at most. The real board's watchdog would have reset it after 50 ms.", "",
             "| Fault | Times | Next good reward, median | Longest |", "|---|---|---|---|",
             *(f"| {name} | 0 | | |" for name in names if name not in took),
             *(f"| {name} | {len(t)} | {sorted(t)[len(t) // 2] / S:.1f} s | {max(t) / S:.1f} s |" for name, t in sorted(took.items())), ""]
    (out / "report.md").write_text("\n".join(lines))
    return "\n".join(lines), wrong


def main() -> None:
    parse = argparse.ArgumentParser(prog="rehearse", description=__doc__.split("\n\n")[0])
    parse.add_argument("out", type=Path, help="a new folder for the report, the records and the pictures")
    parse.add_argument("--minutes", type=float, required=True)
    parse.add_argument("--seed", type=int, required=True, help="the same one gives the same faults in the same order")
    parse.add_argument("--fault-every-s", type=float, default=20.0)
    parse.add_argument("--kiosk-camera", type=Path, default=ROOT / "camera" / "build" / "kiosk-camera", help="that program")
    given = parse.parse_args()
    if given.out.exists():
        sys.exit(f"rehearse: {given.out} is there already")
    if not os.access(given.kiosk_camera, os.X_OK):
        sys.exit(f"rehearse: no program at {given.kiosk_camera}: build it first (camera/README.md)")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("rehearse: told to stop"))     # so that it stops what it started
    report, wrong = rehearse(given.out, program=given.kiosk_camera, minutes=given.minutes, seed=given.seed, every_s=given.fault_every_s)
    print(report)
    sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
