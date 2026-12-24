"""A rehearsal: the reward board's program and the camera program run together for as long as you like on simulated hardware, cables are
pulled and programs stopped, and in the end what each part recorded is compared with what happened.

    cmake -S camera -B camera/build -G Ninja && cmake --build camera/build      # once
    python -m wl_xarcade.rehearse OUT --minutes 120 --seed 1

Real here: the board's C core and frame splitting (`firmware/host/board_sim.c`), the camera program with its feed, log and pictures, and
both links. Simulated: USB, the pump, the recorder's barcode, the camera's pictures and what is seen in them. **Not wl-xcon:** `Host` stands
in for it, with this repository's own ends of the two links, until wl-xcon speaks protocol 3 and has its end of the camera's feed.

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
from .bridge.protocol import Ack, Code, Dose
from .faceid import feed

ROOT = Path(__file__).resolve().parents[1]
S = 1_000_000_000
ANIMALS = ("a01", "a02")
ANSWER_LIMIT_S = 15.0               # for the board: far more than its 20 ms, since this computer may be busy
WITNESS_LIMIT_S = 5.0
BACK_LIMIT_S = 30.0                 # from the end of a fault to a reward that works again
SETTLE_S = 6.0                      # at the end: 3 s after the last reward are judged, and an answer may take a moment


@dataclass(frozen=True, slots=True)
class Event:
    at: int                         # monotonic ns
    what: str
    arg: str


class Board:
    """`board_sim`, and all it says has happened."""

    def __init__(self, port: Path) -> None:
        self.port, self.events = port, []

    def __enter__(self) -> Board:
        host = ROOT / "firmware" / "host"
        subprocess.run(["make", "-C", host, "sim"], check=True, stdout=subprocess.DEVNULL)
        self.run = subprocess.Popen([host / "build" / "board_sim", self.port], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self._add(self.run.stdout.readline())       # plugged in
        self._reader = threading.Thread(target=lambda: [self._add(line) for line in self.run.stdout], daemon=True)
        self._reader.start()
        return self

    def __exit__(self, *exc) -> None:
        self.run.stdin.close()
        self.run.wait(5)
        self._reader.join(5)
        self.run.stdout.close()

    def _add(self, line: str) -> None:
        at, _, what, *arg = line.split()
        self.events.append(Event(int(at), what, *arg or [""]))

    def tell(self, command: str) -> None:
        self.run.stdin.write(command + "\n")


class Camera:
    """The camera program, with a simulated camera that is lost now and then, and `a01` always drinking."""

    def __init__(self, program: Path, folder: Path, socket_path: str) -> None:
        self.program, self.folder, self.run, self.stopped = program, folder, None, []
        settings = tomllib.loads((ROOT / "camera" / "settings.example.toml").read_text())
        (folder / "script.json").write_text(json.dumps({"animals": list(ANIMALS), "judges_drinking": True, "steps": [
            {"at_ms": 0, "seen": "confirmed", "animal": "a01", "confidence": 0.97, "drinkers": ["a01"]}]}))
        settings["feed"]["socket"] = socket_path
        settings["simulated"] |= {"width": 320, "height": 240, "lose_every": 9000}
        settings["recognition"]["script"] = str(folder / "script.json")
        settings["pictures"] |= {"folder": str(folder / "pictures"), "min_free_gb": 5.0}
        (folder / "camera.toml").write_text("".join(f"[{s}]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in body.items()) for s, body in settings.items()))

    def start(self) -> None:
        with (self.folder / "camera.log").open("ab") as said:
            self.run = subprocess.Popen([self.program, "--settings", self.folder / "camera.toml"], stderr=said)

    def end(self, how: int) -> None:
        """By a signal. What it returned is kept: told to stop, it must end well."""
        self.run.send_signal(how)
        try:
            self.stopped.append((how, self.run.wait(20)))
        except subprocess.TimeoutExpired:
            self.run.kill()
            self.stopped.append((how, self.run.wait()))


@dataclass(slots=True)
class Reward:
    """As the host recorded it."""

    n: int
    k: int                          # pulses
    at: int
    life: int                       # of the host: one that restarts asks nothing more of its old rewards
    given: str = "uncertain"
    end_at: int | None = None
    answers: list = field(default_factory=list)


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
                    self._talk(sock)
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

    def _linked(self, until: float) -> None:
        with bench.Link.open(str(self.port), self.log, ANSWER_LIMIT_S) as link:
            bench._begin(link)
            bench._open_session(link, self.random.randint(1, 2))
            self.links += 1
            while time.monotonic() < until:
                link.wait_for(self._alive, self.random.uniform(0.1, 0.8))
                for _ in range(self.random.randint(1, 3)):
                    self._code(link)
                if link.state.witness_anomaly:
                    raise bench.Fault("the pump gave less than it was asked for")       # a new session clears it
                if not link.wait_for(lambda: self._alive() or link.state.juicer_ready, WITNESS_LIMIT_S):
                    raise bench.Fault("the pump is not ready")
                self._reward(link)

    def _code(self, link: bench.Link) -> None:
        self.words.append(word := Word(len(self.words) % 0xFFFF + 1))
        word.acked = isinstance(link.request(Code(word.word)), Ack)

    def _reward(self, link: bench.Link) -> None:
        before = link.state.witnessed
        self.rewards.append(r := Reward(len(self.rewards) + 1, self.random.randint(1, 3), time.monotonic_ns(), self.life))
        self.feed.tell(r, feed.Dose(r.n, r.at))
        try:
            link.request(Dose(r.k))
            if link.wait_for(lambda: self._alive() or link.state.witnessed - before >= r.k, WITNESS_LIMIT_S):
                r.given = "yes"
        except bench.Fault as e:
            if "Nack" in str(e):
                r.given = "no"
            raise
        finally:
            if not self.die.is_set():
                r.end_at = time.monotonic_ns()
                self.feed.tell(r, feed.DoseEnd(r.n, r.end_at, r.given))


FAULTS = {
    "the board's cable is pulled for 3 s": lambda b, c, h: (b.tell("unplug"), time.sleep(3), b.tell("plug")),
    "the board's cable is pulled for 0.3 s": lambda b, c, h: (b.tell("unplug"), time.sleep(0.3), b.tell("plug")),
    "the board resets": lambda b, c, h: b.tell("reset"),
    "the pump is stuck for 8 s": lambda b, c, h: (b.tell("pump stuck"), time.sleep(8), b.tell("pump ok")),
    "the recorder's barcode stops for 5 s": lambda b, c, h: (b.tell("barcode off"), time.sleep(5), b.tell("barcode on")),
    "the camera program is killed": lambda b, c, h: (c.end(signal.SIGKILL), time.sleep(1), c.start()),
    "the camera program is told to stop, and started 5 s later": lambda b, c, h: (c.end(signal.SIGTERM), time.sleep(5), c.start()),
    "the camera program hangs for 4 s": lambda b, c, h: (c.run.send_signal(signal.SIGSTOP), time.sleep(4), c.run.send_signal(signal.SIGCONT)),
    "the host's program dies": lambda b, c, h: h.die.set(),
}


@dataclass(slots=True)
class Done:
    """A fault, from when it began until it was over."""

    name: str
    began: int
    over: int


def problems(rewards: list[Reward], words: list[Word], events: list[Event], strange: list, done: list[Done], ended: int) -> list[str]:
    """Where the records and what happened disagree. Water the host did not ask for, or does not know of, is the worst of them."""
    out = [f"the camera's feed said what it should not have: {s}" for s in strange]
    of: dict[str, Event] = {}                       # what became of each pulse
    for e in events:
        if e.what in ("delivered", "cut", "dropped"):
            if e.arg in of:
                out.append(f"pulse {e.arg} was {of[e.arg].what} and {e.what}")
            of[e.arg] = e
    rises = [e for e in events if e.what == "rise"]
    if early := [e for e in rises if not rewards or e.at < rewards[0].at]:
        out.append(f"{len(early)} pulses came before any reward was asked for")
    for r, following in zip(rewards, [*rewards[1:], None]):
        sent = [e for e in rises if r.at <= e.at < (following.at if following else math.inf)]
        name = f"reward {r.n} of {r.k} pulses, recorded as given: {r.given},"
        if len(sent) > r.k:
            out.append(f"{name} had {len(sent)}")
        if r.given == "no" and sent:
            out.append(f"{name} had {len(sent)}")
        if r.given == "yes" and sum(e.arg in of and of[e.arg].what == "delivered" and of[e.arg].at <= r.end_at for e in sent) != r.k:
            out.append(f"{name} was not all delivered")

    strobed = Counter(e.arg for e in events if e.what == "code")
    asked = Counter(f"0x{w.word:04x}" for w in words)
    sure = Counter(f"0x{w.word:04x}" for w in words if w.acked)
    out += [f"code {w} came out {strobed[w]} times, asked for {asked[w]} and acknowledged {sure[w]}" for w in sorted(asked | strobed)
            if not sure[w] <= strobed[w] <= asked[w]]

    last = rewards[-1].life if rewards else 0
    for r in rewards:
        if len(r.answers) > 1 and len(set(r.answers)) > 1:
            out.append(f"reward {r.n} was answered in {len(set(r.answers))} ways")
        if not r.answers and (r.life == last or any(q.life == r.life and q.at > r.at + 30 * S for q in rewards)):
            out.append(f"reward {r.n} never had an answer from the camera")
        for a in set(r.answers):
            if a.result == "animal" and a.animal != "a01" or a.result == "nobody" or a.reason not in (None, "restarted", "camera_stopped", "cut_short"):
                out.append(f"reward {r.n}: the camera says {a.result} {a.animal or a.reason or ''}, and a01 drank")
    good = [r.end_at for r in rewards if r.given == "yes"]
    for d in done:
        back = min((g for g in good if g > d.over), default=None)
        if (back or ended) - d.over > BACK_LIMIT_S * S:
            out.append(f"after \"{d.name}\" no reward worked for {((back or ended) - d.over) / S:.0f} s")
    return out


def picture_problems(folder: Path) -> list[str]:
    """The camera program's own files: every picture listed is whole, and no frame is missing from a log."""
    out = []
    for path in sorted(folder.glob("*/*.csv")):
        rows = [r.split(",") for r in path.read_bytes().rpartition(b"\n")[0].decode().split("\n") if r and not r.startswith("#")]
        if path.name == "judged.csv":
            continue
        if path.name == "kept.csv":
            for run, frame, *_ in rows[1:]:
                picture = path.parent / f"{run}-{int(frame):08d}.jpg"
                data = picture.read_bytes() if picture.exists() else b""
                if not (data.startswith(b"\xff\xd8") and data.endswith(b"\xff\xd9")):
                    out.append(f"{picture.name} is listed and is not a whole picture")
            continue
        frames = [int(r[0]) for r in rows[1:] if len(r) == len(rows[0])]
        if missing := sum(b - a - 1 for a, b in zip(frames, frames[1:])):
            out.append(f"{path.name} misses {missing} frames")
    return out


def memory_mb(pid: int) -> float:
    done = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True)
    return int(done.stdout or 0) / 1024


def rehearse(out: Path, *, program: Path, minutes: float, seed: int, every_s: float, names: list[str] | None = None) -> tuple[str, list[str]]:
    """Returns the report and the problems."""
    out.mkdir(parents=True)
    names = names or list(FAULTS)
    chance, done, sizes = random.Random(seed), [], defaultdict(list)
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
                FAULTS[name](board, camera, host)
                done.append(Done(name, began, time.monotonic_ns()))
                sizes["camera program"].append(memory_mb(camera.run.pid))
                sizes["board"].append(memory_mb(board.run.pid))

        harming = threading.Thread(target=harm)
        harming.start()
        try:
            host.run(until)
        finally:
            over.set()
            harming.join()
            camera.end(signal.SIGTERM)
        ended = time.monotonic_ns()
    wrong = problems(host.rewards, host.words, board.events, [s for f in host.feeds for s in f.strange], done, ended) + picture_problems(out / "pictures")
    wrong += [f"the camera program, told to stop, ended with {code}" for how, code in camera.stopped if how == signal.SIGTERM and code != 0]
    if min(len(host.rewards), len(host.words), sum(f.readings for f in host.feeds)) == 0:
        wrong.append("nothing happened: no rewards, no codes or no readings")

    (out / "record.json").write_text(json.dumps({
        "rewards": [[r.n, r.k, r.at, r.life, r.given, r.end_at, [f"{a.result} {a.animal or a.reason or ''}".strip() for a in r.answers]] for r in host.rewards],
        "events": [[e.at, e.what, e.arg] for e in board.events], "faults": [[d.name, d.began, d.over] for d in done], "link": host.faults}, indent=0))
    given = Counter(r.given for r in host.rewards)
    fate = Counter(e.what for e in board.events)
    said = Counter(f"{r.answers[0].result} {r.answers[0].reason or ''}".strip() if r.answers else "none: the host had died" for r in host.rewards)
    good = [r.end_at for r in host.rewards if r.given == "yes"]
    took = defaultdict(list)
    for d in done:
        took[d.name].append(min((g for g in good if g > d.over), default=ended) - d.over)
    late = [int(e.arg) for e in board.events if e.what == "late"]
    lines = [f"# Rehearsal, {minutes:g} minutes, seed {seed}", "", f"**{len(wrong)} problems.**", "", *(f"- {w}" for w in wrong[:100]), "",
             f"- Rewards: {len(host.rewards)}. Given: {given['yes']} yes, {given['no']} no, {given['uncertain']} uncertain.",
             f"- Pulses: {fate['rise']} of {sum(r.k for r in host.rewards)} asked for; {fate['delivered']} delivered, {fate['cut']} cut off in the pump, {fate['dropped']} dropped.",
             f"- Codes: {fate['code']} came out, {len(host.words)} asked for, {sum(w.acked for w in host.words)} acknowledged.",
             f"- The camera's answers: {', '.join(f'{n} {what}' for what, n in said.most_common())}.",
             f"- Sessions with the board: {host.links}; connections to the camera program: {sum(f.connects for f in host.feeds)}.",
             f"- Memory, first and most: {', '.join(f'{what} {s[0]:.0f} and {max(s):.0f} MB' for what, s in sizes.items() if s)}.",
             f"- This computer held the board up {len(late)} times, for {max(late, default=0)} ms at most.", "",
             "| Fault | Times | Next good reward, median | Longest |", "|---|---|---|---|",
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
    report, wrong = rehearse(given.out, program=given.kiosk_camera, minutes=given.minutes, seed=given.seed, every_s=given.fault_every_s)
    print(report)
    sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
