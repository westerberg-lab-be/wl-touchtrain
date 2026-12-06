"""The policy boundary: no `if` in firmware/target/ decides whether a dose or a
code may happen; that lives in firmware/core/bridge_core.c (firmware/README.md).

A static check of the target's sources, so it is a tripwire, not a proof:
  - the brief's words (plan Task 6, Step 4), and the controller's (Task 6
    ruling 2): the core's policy state and constants have no business here;
  - `now_us` is only ever read from the timer and handed to the core: no
    arithmetic on it, so no deadline is kept outside the core;
  - no condition (if, while, ?:) mentions the dose outputs: the tick drives
    the pins with what the core returned, unconditionally;
  - the code word is handed to the PIO only under the core's own flag, and
    nothing else is done with it;
  - nothing can put the core into power-down or dormant, where the pads'
    isolation latches would hold a dose pin HIGH (RP2350 datasheet §9.3/§9.7).
"""

from __future__ import annotations

import re
import shutil
import subprocess
from glob import glob
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "firmware" / "target"
ELF = TARGET / "build" / "touchtrain_bridge.elf"


def _sources(*patterns: str) -> dict[str, str]:
    out = {}
    for pattern in patterns:
        for p in sorted(glob(str(TARGET / pattern))):
            out[Path(p).name] = Path(p).read_text()
    assert out, f"no sources match {patterns}"
    return out


def _strip_comments(src: str) -> str:
    src = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), src, flags=re.S)
    return re.sub(r"//[^\n]*", "", src)


def test_target_has_no_policy():
    # The brief's check, as written: firmware/target/*.c.
    src = "\n".join(Path(p).read_text() for p in glob(str(TARGET / "*.c")))
    for word in ["NackReason", "HEARTBEAT_TIMEOUT", "QUEUE", "k_range"]:
        assert word not in src


def test_target_has_no_policy_state():
    # Ruling 2's words, over every source in target/, comments included.
    for name, src in _sources("*.c", "*.h", "*.pio").items():
        for word in ["armed", "hb_lost", "queued", "DOSE_HIGH", "DOSE_LOW",
                     "NackReason", "HEARTBEAT_TIMEOUT", "QUEUE", "k_range"]:
            assert word not in src, f"{name} mentions {word!r}"


def test_now_us_is_only_read_from_the_timer():
    seen = 0
    for name, src in _sources("*.c", "*.h").items():
        for line in _strip_comments(src).splitlines():
            if "now_us" in line:
                seen += 1
                assert re.fullmatch(r"\s*\w+\.now_us = time_us_64\(\);\s*", line), \
                    f"{name}: now_us used other than as the timer's reading: {line.strip()!r}"
    assert seen == 1, f"expected exactly one assignment of now_us, saw {seen}"


def _conditions(code: str) -> list[str]:
    """The text of every if/while condition and every ?: line."""
    out = []
    for m in re.finditer(r"\b(if|while)\s*\(", code):
        depth, i = 1, m.end()
        while depth and i < len(code):
            depth += {"(": 1, ")": -1}.get(code[i], 0)
            i += 1
        out.append(code[m.end():i - 1])
    out += [line for line in code.splitlines() if "?" in line]
    return out


def test_no_condition_mentions_the_dose():
    for name, src in _sources("*.c").items():
        for cond in _conditions(_strip_comments(src)):
            assert "dose" not in cond.lower(), f"{name}: a condition mentions the dose: {cond!r}"


def test_the_code_word_is_only_handed_on():
    uses = []
    for name, src in _sources("*.c").items():
        code = _strip_comments(src)
        for cond in _conditions(code):
            if "code_word" in cond:
                assert cond.strip() == "out.has_code_word", \
                    f"{name}: a condition on the code word other than the core's flag: {cond!r}"
                uses.append(name)
        for line in code.splitlines():
            if "code_word" in line and "has_code_word" not in line:
                assert re.fullmatch(r"\s*bool put = code_out_try_put\(out\.code_word\);\s*", line), \
                    f"{name}: the code word used other than handed to the PIO: {line.strip()!r}"
    assert uses == ["main.c"], uses


def test_no_blocking_code_put():
    for name, src in _sources("*.c", "*.h").items():
        code = _strip_comments(src)
        assert "pio_sm_put_blocking" not in code, name
        assert "code_out_put(" not in code, name


def test_no_power_down_or_dormant():
    for name, src in _sources("*.c", "*.h").items():
        code = _strip_comments(src).lower()
        for word in ["powman", "dormant", "sleepdeep", "pico/sleep.h", "sleep_ms", "sleep_us",
                     "sleep_until", "__wfi", "__wfe"]:
            assert word not in code, f"{name} uses {word!r}"


def test_the_built_firmware_links_no_power_down():
    if not ELF.exists():
        pytest.skip("the target firmware is not built (firmware/README.md)")
    nm = shutil.which("arm-none-eabi-nm")
    if nm is None:
        pytest.skip("arm-none-eabi-nm is not installed")
    out = subprocess.run([nm, str(ELF)], capture_output=True, text=True, check=True).stdout
    for word in ["powman", "dormant", "sleep_goto"]:
        assert word not in out.lower(), f"the firmware links {word}"
