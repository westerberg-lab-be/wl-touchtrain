"""The target firmware's pure platform C (firmware/target/plat_*.c), on the host.

firmware/host/plat_test.c holds the checks: the CDC frame splitter and its
64-byte bound (an over-long frame's stand-in gets the core's verdict for the
whole frame, and the tick answers it the same way), the frame and message
rings, the MCU's header seq counter, the scale ADCs' start sequence (ruling
R18), the pairing of samples with the core's indices, and the light patterns.
It runs plain and under AddressSanitizer and UBSan where the compiler has them.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HOST = ROOT / "firmware" / "host"
BUILD = HOST / "build"

pytestmark = pytest.mark.skipif(shutil.which("cc") is None and shutil.which("gcc") is None,
                                reason="no C compiler")


def _make(target: str) -> subprocess.CompletedProcess:
    return subprocess.run(["make", "-C", str(HOST), target], capture_output=True, text=True)


def _sanitizers_work() -> bool:
    probe = BUILD / "probe"
    BUILD.mkdir(exist_ok=True)
    cc = os.environ.get("CC") or "cc"   # the compiler make will use
    r = subprocess.run([cc, "-fsanitize=address,undefined", "-x", "c", "-o", str(probe), "-"],
                       input="int main(void){return 0;}", capture_output=True, text=True)
    return r.returncode == 0 and subprocess.run([str(probe)]).returncode == 0


@pytest.fixture(scope="module")
def built():
    r = _make(str(BUILD.relative_to(HOST) / "plat_test"))
    assert r.returncode == 0, f"make plat_test failed:\n{r.stdout}\n{r.stderr}"


def test_platform_pure_c(built):
    r = subprocess.run([str(BUILD / "plat_test")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert " 0 failures" in r.stdout


def test_platform_pure_c_sanitized():
    if not _sanitizers_work():
        pytest.skip("this compiler cannot build with -fsanitize=address,undefined")
    r = _make(str(BUILD.relative_to(HOST) / "plat_test_san"))
    assert r.returncode == 0, f"make plat_test_san failed:\n{r.stdout}\n{r.stderr}"
    r = subprocess.run([str(BUILD / "plat_test_san")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert " 0 failures" in r.stdout
