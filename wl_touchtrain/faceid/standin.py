"""A stand-in for the camera service: the real socket and messages, with a script for a camera.

    python -m wl_touchtrain.faceid.standin SCRIPT.json --socket /tmp/identity.sock

The script says what the camera sees, each step holding until the next. Times count from the first
`hello`; no frame comes before it.

    {"animals": ["m07"], "judges_drinking": true, "frame_ms": 100, "steps": [
        {"at_ms": 0},
        {"at_ms": 2000, "seen": "confirmed", "animal": "m07", "drinkers": ["m07"]},
        {"at_ms": 9000, "stalled": true}]}

A step may give `seen` (default nobody), `animal`, `confidence` (default 0.95), `animals`,
`drinkers`, `unknown_drinker`, `unsure`, `spout_seen` (default true), and one of `stalled` (no frames)
or `frozen` (frames whose count does not advance). `animals` at the top are those the model knows.
"""

from __future__ import annotations

import argparse
import base64
import json
import secrets
import signal
import threading
import time
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

from .answers import Look
from .feed import HostHello, Reading, check_confidence, encode
from .service import SOCKET, Frame, Service

_SCRIPT = {"animals", "judges_drinking", "frame_ms", "steps"}
_STEP = {"at_ms", "seen", "animal", "confidence", "animals", "drinkers", "unknown_drinker", "unsure",
         "spout_seen", "stalled", "frozen"}

# 64 x 48 pixels, a pale oval on gray: enough to see that a picture arrived.
PICTURE = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDABsSFBcUERsXFhceHBsgKEIrKCUlKFE6PTBCYFVlZF9VXVtqeJmBanGQ"
    "c1tdhbWGkJ6jq62rZ4C8ybqmx5moq6T/wAALCAAwAEABAREA/8QAGQABAAMBAQAAAAAAAAAAAAAAAAQFAQID/8QA"
    "JhAAAwACAAMIAwAAAAAAAAAAAQACAxExQQUEIUJRYZHwEhOBsf/aAAgBAQAAPwCMkkkknYg5LETxJ02uHs+PDI0A"
    "aHiI73rLhx5QRcgnWt8w1WbEcOQwe/XA+bwkmX02AclWfCND9tgmH1KB9IvmDpgJJmdNoC7nmQD892emJ1KgMUTz"
    "J3892vST1iyHFkmxyLb4sk5YFwdj+O3UxJqjoDiWp7Tm/NlN8BwA9HzSSU0ZO5JB8w7VVZ3VGj6nbiT/AP/Z")


def _known(obj: dict, allowed: set[str], what: str) -> None:
    if not isinstance(obj, dict) or obj.keys() - allowed:
        raise ValueError(f"{what} is an object with only {sorted(allowed)}: {obj!r:.200}")


class Scripted:
    """A `service.Source` that follows a script. Raises ValueError if the script makes no sense."""

    model = "scripted"

    def __init__(self, script: dict, clock=time.monotonic_ns) -> None:
        _known(script, _SCRIPT, "a script")
        self.animals = frozenset(script.get("animals", ()))
        encode(HostHello("s", "g", tuple(self.animals)))        # the IDs are animals' IDs
        self.judges_drinking = bool(script.get("judges_drinking", False))
        self._frame_s = script.get("frame_ms", 100) / 1000
        if not 0 < self._frame_s <= 0.5:
            raise ValueError("frame_ms is above 0 and at most 500")
        self._steps = script.get("steps", [])
        for step in self._steps:
            _known(step, _STEP, "a step")
            encode(self._frame(step, 0, 0).reading)
            check_confidence(step.get("confidence", 0.95))
        times = [step.get("at_ms") for step in self._steps]
        if any(type(t) not in (int, float) for t in times):
            raise ValueError("every step has an at_ms, a number")
        if times[:1] != [0] or any(b <= a for a, b in zip(times, times[1:])):
            raise ValueError("steps begin at_ms 0 and go forward")
        self._clock = clock
        self._run = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{secrets.token_hex(2)}"
        self._begun = threading.Event()
        self._start = 0

    def begin(self) -> None:
        """The first hello. Later ones, after a reconnect, change nothing."""
        if not self._begun.is_set():
            self._start = self._clock()
            self._begun.set()

    def _frame(self, step: dict, at: int, count: int) -> Frame:
        seen, confidence = step.get("seen", "nobody"), step.get("confidence", 0.95)
        drinkers = tuple(step.get("drinkers", ()))
        run = getattr(self, "_run", "check")
        return Frame(
            Reading(seen, step.get("animal"), confidence if seen == "confirmed" else None, at, run,
                    count, tuple(step.get("animals", ()))),
            Look(at, run, count, step.get("spout_seen", True), drinkers,
                 step.get("unknown_drinker", False), step.get("unsure", False),
                 confidence if drinkers else None),
            PICTURE)

    def frames(self) -> Iterator[Frame | None]:
        while not self._begun.wait(0.1):
            yield None
        count = 0
        while True:
            now = self._clock()
            passed_ms = (now - self._start) / 1e6
            step = [s for s in self._steps if s["at_ms"] <= passed_ms][-1]
            if step.get("stalled"):
                yield None
            else:
                count += not step.get("frozen")
                yield self._frame(step, now, count)
            time.sleep(self._frame_s)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="A stand-in camera service that follows a script.")
    parser.add_argument("script", type=Path)
    parser.add_argument("--socket", default=SOCKET)
    args = parser.parse_args(argv)
    source = Scripted(json.loads(args.script.read_text()))
    service = Service(source, args.socket, on_hello=source.begin)
    service.start()
    done = threading.Event()
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: done.set())
    print(f"scripted camera listening on {args.socket}", flush=True)
    try:
        while not done.is_set() and not service.wait(0.2):      # raises if the service fails
            pass
    finally:
        service.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
