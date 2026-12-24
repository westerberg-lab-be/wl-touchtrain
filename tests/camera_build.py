"""Builds the C++ camera program (camera/) for the tests that drive it."""

from __future__ import annotations

import fcntl
import functools
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
#: Another place for the build, for a machine that shares these files with one of another kind.
BUILD = Path(os.environ.get("KIOSK_CAMERA_BUILD", ROOT / "camera" / "build"))        # and KIOSK_CAMERA_CMAKE holds more options for it


def _tool(name: str) -> str | None:
    beside = Path(sys.executable).parent / name         # pip puts cmake and ninja there
    return shutil.which(name) or (str(beside) if beside.exists() else None)


@functools.cache
def _build() -> str:
    """What went wrong, or nothing: kept, so that a build that fails is not tried again by every test."""
    cmake, ninja = _tool("cmake"), _tool("ninja")
    if cmake is None or ninja is None or not (shutil.which("c++") or shutil.which("clang++")):
        pytest.skip("no cmake, ninja or C++ compiler")
    BUILD.mkdir(parents=True, exist_ok=True)
    with open(BUILD / ".tests-lock", "w") as lock:              # several pytest runs may want it at once
        fcntl.flock(lock, fcntl.LOCK_EX)
        for step in ([cmake, "-S", ROOT / "camera", "-B", BUILD, "-G", "Ninja", f"-DCMAKE_MAKE_PROGRAM={ninja}",
                      *os.environ.get("KIOSK_CAMERA_CMAKE", "").split()],
                     [cmake, "--build", BUILD]):
            done = subprocess.run(step, capture_output=True, text=True)
            if done.returncode != 0:
                return (done.stdout + done.stderr)[-6000:]
    return ""


def binary(name: str) -> Path:
    if wrong := _build():
        pytest.fail(wrong, pytrace=False)
    return BUILD / name


class Check:
    """`feed-check`, or another such tool: one JSON request a line, one reply."""

    def __init__(self, tool: str = "feed-check") -> None:
        self._run = subprocess.Popen([binary(tool)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def many(self, requests: list[dict]) -> list[dict]:
        """In blocks small enough that neither pipe can fill while the other side waits."""
        replies = []
        for r in requests:
            self._run.stdin.write(json.dumps(r).encode() + b"\n")
            self._run.stdin.flush()
            line = self._run.stdout.readline()
            assert line, f"the tool ended at {r!r:.300}"
            replies.append(json.loads(line))
        return replies

    def close(self) -> None:
        self._run.stdin.close()
        assert self._run.wait(10) == 0
        self._run.stdout.close()
