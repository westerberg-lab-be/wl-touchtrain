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
ELF = TARGET / "build" / "xarcade_bridge.elf"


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


# --- the firmware's version number (ruling R64, minor 1) ----------------------------
#
# HelloAck.fw is BC_FW_VERSION (firmware/core/bridge_core.c, bc_reset), and
# bridge_core.h defaults it to 0 only when nothing defines it. The host build leaves
# it at 0, the oracle's FW_VERSION; the target build must define it, or every board
# reports fw=0 (note §1: the host logs it).

CMAKE = TARGET / "CMakeLists.txt"


def _cmake_code() -> str:
    return re.sub(r"#[^\n]*", "", CMAKE.read_text())


def test_cmake_defines_the_firmware_version_from_a_cache_variable():
    code = _cmake_code()
    m = re.search(r'set\(\s*BC_FW_VERSION\s+(\d+)\s+CACHE\s+STRING\s+"[^"]+"\s*\)', code)
    assert m, "BC_FW_VERSION is not a CACHE STRING with a numeric default"
    assert int(m.group(1)) >= 1, "the default must differ from the host build's 0"
    defs = re.search(r"target_compile_definitions\(\s*xarcade_bridge\s+PRIVATE(.*?)\)\s*\n",
                     code, flags=re.S)
    assert defs and re.search(r"\bBC_FW_VERSION=\$\{BC_FW_VERSION\}u\b", defs.group(1)), \
        "the target's compile definitions do not pass BC_FW_VERSION"
    # A value that is not a decimal u32 is refused at configure time, not truncated by
    # the compiler or read as octal (a leading zero).
    assert 'BC_FW_VERSION MATCHES "^(0|[1-9][0-9]*)$"' in code
    assert "BC_FW_VERSION GREATER 4294967295" in code
    assert "FATAL_ERROR" in code


def test_readme_says_how_to_set_the_firmware_version():
    readme = (ROOT / "firmware" / "README.md").read_text()
    assert "-DBC_FW_VERSION=" in readme


def test_a_configured_build_passes_its_cached_version_to_the_core():
    """Where firmware/target/build has been configured since BC_FW_VERSION became a cache
    variable, the core's compile line carries the cached value."""
    cache = TARGET / "build" / "CMakeCache.txt"
    ninja = TARGET / "build" / "build.ninja"
    if not cache.exists() or not ninja.exists():
        pytest.skip("firmware/target/build is not configured (firmware/README.md)")
    m = re.search(r"^BC_FW_VERSION:STRING=(\d+)$", cache.read_text(), flags=re.M)
    if not m:
        pytest.skip("firmware/target/build was configured before BC_FW_VERSION existed")
    rule = re.search(r"^build \S*bridge_core\.c\.o: .*?(?=^build )", ninja.read_text(),
                     flags=re.M | re.S)
    assert rule, "no compile rule for bridge_core.c in build.ninja"
    assert f"-DBC_FW_VERSION={m.group(1)}u" in rule.group(0)


# --- protocol 3's wiring (rulings R112 to R114): the parts that only the target compiles ---

def _in_order(name: str, *lines: str) -> None:
    """The file has each of these lines, in this order."""
    code = _strip_comments((TARGET / name).read_text())
    at = 0
    for line in lines:
        found = re.search(r"\s*".join(map(re.escape, line.split())), code[at:])
        assert found, f"{name}: {line!r} is missing, or not where it belongs"
        at += found.end()


def test_a_closing_of_the_port_reaches_the_core():
    for callback in ("void tud_cdc_line_state_cb(uint8_t itf, bool dtr, bool rts) {", "void tud_umount_cb(void) {",
                     "void tud_suspend_cb(bool remote_wakeup_en) {"):
        body = _strip_comments((TARGET / "usb.c").read_text()).split(callback.split("(")[0] + "(", 1)
        assert len(body) == 2 and "plat_port_fell(&host_port)" in body[1].split("\n}")[0], callback
    _in_order("usb.c", "void tud_cdc_line_state_cb(uint8_t itf, bool dtr, bool rts) {", "if (!dtr) { plat_port_fell(&host_port); }")
    _in_order("usb.c", "tud_task();", "plat_port_step(&host_port, vbus.on && tud_cdc_connected());",
              "if (port & PLAT_PORT_CLOSED) { plat_rx_ring_close(ring); }", "tud_cdc_write_clear();", "tud_cdc_read_flush();",
              "plat_splitter_init(sp);", "return (port & PLAT_PORT_OPENED) != 0;", "tud_cdc_read(&b, 1)")
    _in_order("main.c", "plat_rx_ring_next(&rx_ring, &closed);", "in.port_closed = closed;", "bc_tick(&core, &in, &out);")


def test_a_refused_code_reaches_the_core_on_the_next_tick():
    _in_order("main.c", "in.code_refused = code_refused;", "bc_tick(&core, &in, &out);", "code_refused = false;",
              "if (out.has_code_word) {", "bool put = code_out_try_put(out.code_word);", "code_refused = !put;")


def test_lost_messages_use_up_their_numbers():
    _in_order("main.c", "if (usb_poll(&splitter, &rx_ring)) {", "while (plat_txq_get(&txq, &m)) {", "plat_seq_skip(&seq, txq.lost + 1u);",
              "while (plat_txq_get(&txq, &m)) {", "plat_seq_skip(&seq, txq.lost);", "send(&seq, &m);")


# --- What a review could break without a test saying what was wrong (2026-12-24) ---

def test_each_frame_reaches_the_core_once():
    """A frame left in the ring would come again at every tick: a heartbeat would then hold a dead host's session open."""
    _in_order("main.c", "bc_tick(&core, &in, &out);", "if (f != NULL) { plat_rx_ring_pop(&rx_ring); }", "dose_apply(")


def test_the_dose_line_gets_what_the_core_said():
    _in_order("main.c", "bc_tick(&core, &in, &out);", "dose_apply(out.dose_mcu, out.dose_oe);")
    assert _strip_comments((TARGET / "main.c").read_text()).count("dose_apply(") == 1


def test_the_light_reaches_the_core_as_the_pin_has_it():
    """High is dark, for the core as on the pin."""
    _in_order("main.c", "in.witness_high = gpio_get(PIN_WITNESS);", "bc_tick(&core, &in, &out);")


def test_the_watchdog_is_fed_only_after_a_new_tick():
    """A tick that stopped with the dose line high must reset the board."""
    _in_order("main.c", "watchdog_enable(WATCHDOG_MS, true);", "for (;;) {", "uint32_t t = tick_count;", "if (t != fed_at) { watchdog_update(); fed_at = t; }")
    assert "".join(_sources("*.c").values()).count("watchdog_update(") == 1


def test_the_dose_line_is_low_before_it_is_driven():
    _in_order("dose.c", "static void dose_hold_low(void) {", "sio_hw->gpio_clr = DOSE_MASK;", "sio_hw->gpio_oe_set = DOSE_MASK;", "dose_pin_low(PIN_DOSE_OE);", "dose_pin_low(PIN_DOSE_MCU);")
