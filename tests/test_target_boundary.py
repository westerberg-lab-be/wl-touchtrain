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


def test_the_firmware_number_is_the_sources_and_no_build_can_have_its_own():
    """A weighing is kept under this number (test_protocol_4.py), so one number must never stand for two programs. Until 2026-12-26 it was a cache
    variable: an old build folder kept the old number for new code, and -D gave any number to any code."""
    code = _cmake_code()
    m = re.findall(r"set\(\s*BC_FW_VERSION\s+([^)]*)\)", code)
    assert len(m) == 1 and re.fullmatch(r"[1-9][0-9]*", m[0]), f"one plain number, not the host build's 0: {m}"
    defs = re.findall(r"target_compile_definitions\(\s*xarcade_bridge\s+PRIVATE(.*?)\)\s*\n", code, flags=re.S)
    assert "".join(defs).count("BC_FW_VERSION=") == 1 and "BC_FW_VERSION=${TT_FW}u" in "".join(defs)
    assert re.search(r'get_property\(\w+ CACHE BC_FW_VERSION PROPERTY TYPE SET\)\s*if \(\w+\)\s*message\(FATAL_ERROR', code), "-D is not refused"
    for doc in ("firmware/README.md", "hardware/carrier/bringup.md"):
        assert "-DBC_FW_VERSION=" not in (ROOT / doc).read_text(), doc


def test_a_configured_build_has_the_sources_number():
    ninja = TARGET / "build" / "build.ninja"
    if not ninja.exists():
        pytest.skip("firmware/target/build is not configured (firmware/README.md)")
    rule = re.search(r"^build \S*bridge_core\.c\.o: .*?(?=^build )", ninja.read_text(), flags=re.M | re.S)
    assert rule, "no compile rule for bridge_core.c in build.ninja"
    number = re.search(r"set\(BC_FW_VERSION (\d+)\)", _cmake_code())[1]
    assert f"-DBC_FW_VERSION={number}u" in rule.group(0), "an old build folder: build it again"


# --- The versions that hang on purpose, for the bench's watchdog step ---

def test_a_normal_build_has_nothing_of_the_ones_that_hang():
    code = _strip_comments((TARGET / "hang.h").read_text())
    normal = re.search(r"#if !TT_HANG\n(.*?)#else", code, flags=re.S)[1]
    assert re.findall(r"#define (.*)", normal) == ["TT_HANG_IN_TICK() ((void)0)", "TT_HANG_IN_LOOP() ((void)0)", "TT_TICK_AGAIN() true"]
    for name, src in _sources("*.c").items():
        assert "TT_HANG" not in re.sub(r"TT_HANG_IN_(TICK|LOOP)\(\);", "", _strip_comments(src)), name
    cmake = _cmake_code()
    assert re.search(r'set\(TT_HANG "" CACHE STRING', cmake)
    # It says what it is: number 0, which no real build has, and another file name.
    assert re.search(r'if \(TT_HANG STREQUAL ""\)\s*set\(TT_FW \$\{BC_FW_VERSION\}\)\s*else \(\)\s*set\(TT_FW 0\)', cmake)
    assert "OUTPUT_NAME xarcade_bridge_HANGS_${TT_HANG}" in cmake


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


# --- Settings that a review could change without any test naming the fault (2026-12-26) ---

def test_the_watchdog_resets_a_hung_board_within_50_ms():
    assert re.findall(r"#define WATCHDOG_MS (\S+)", _strip_comments((TARGET / "main.c").read_text())) == ["50u"]
    assert re.findall(r"watchdog_enable\((.*?)\)", "".join(map(_strip_comments, _sources("*.c").values()))) == ["WATCHDOG_MS, true"] * 2


def test_the_dose_line_is_held_low_again_after_the_sdks_early_resets():
    """Those resets undo the first hold."""
    _in_order("dose.c", "static void dose_safe_earliest(void)", "dose_hold_low();", "PICO_RUNTIME_INIT_FUNC_HW(dose_safe_earliest, PICO_RUNTIME_INIT_EARLIEST);",
              "static void dose_safe_after_resets(void)", "dose_hold_low();", 'PICO_RUNTIME_INIT_FUNC_HW(dose_safe_after_resets, "00101");')


def test_each_start_has_a_number_of_its_own():
    """By it the host knows that the board forgot its lock, its minute and its last result."""
    _in_order("main.c", "bc_reset(&core, get_rand_32());", "add_repeating_timer_us(")
    assert _strip_comments((TARGET / "main.c").read_text()).count("bc_reset(") == 1


def test_both_dose_pins_get_the_cores_word_and_no_other():
    body = _strip_comments((TARGET / "dose.c").read_text()).split("void dose_apply(", 1)[1]
    assert re.sub(r"\s+", "", body) == ("booldose_mcu,booldose_oe){uint32_tv=((uint32_t)dose_mcu<<PIN_DOSE_MCU)|((uint32_t)dose_oe<<PIN_DOSE_OE);"
                                       "sio_hw->gpio_togl=(sio_hw->gpio_out^v)&DOSE_MASK;}")
    assert "gpio_set" not in "".join(l for l in "".join(_sources("*.c").values()).splitlines() if "DOSE" in l)


def test_the_tick_comes_first_and_every_100_us_from_its_start():
    code = _strip_comments((TARGET / "main.c").read_text())
    tick, gpio = (int(re.search(rf"#define PRIO_{who} (0x\w+)u", code)[1], 16) for who in ("TICK", "GPIO"))
    assert tick < 0x80 < gpio           # USB's is the SDK's default, 0x80; a lower number goes first
    _in_order("main.c", "irq_set_priority(IO_IRQ_BANK0, PRIO_GPIO);", "irq_set_priority(hardware_alarm_get_irq_num(alarm_pool_timer_alarm_num(pool)), PRIO_TICK);",
              "add_repeating_timer_us(-(int64_t)BC_TICK_US, tick, NULL, &timer)")


def test_the_board_revision_is_the_same_everywhere():
    """HelloAck.board_rev picks the host's scale factors (note section 7): the core, the model and the note's table must name one board."""
    from wl_xarcade.bridge import policy
    core = (ROOT / "firmware" / "core" / "bridge_core.h").read_text()
    assert re.search(r"#define BC_BOARD_REV (\d+)u", core)[1] == str(policy.BOARD_REV) == "2"
    note = (ROOT / "docs" / "wl-xcon-interface-note.md").read_text()
    assert re.search(rf"^\| {policy.BOARD_REV} \| ch1: TI \*\*ADS131M02\*\*", note, re.M)


def test_no_load_cell_converter_is_left_and_ch0_is_sent_as_zero():
    """R123: board revision 2 has no ADS1220. A build that still waited for its first conversion would never start ch1."""
    every = "".join(_strip_comments(p.read_text()) for p in sorted(TARGET.glob("*.[ch]")))
    assert not re.search(r"LC_CS|LC_DRDY|ACT_START_CH0|WAIT_CH0", every)
    puts = re.findall(r"plat_sample_ring_put\(&adc_samples, tag, (\w+),", (TARGET / "adc.c").read_text())
    assert puts == ["0"]


def test_the_lick_sensors_flicker_pin_stays_an_input():
    """GPIO23 is for a lick sensor whose light flickers at 38 kHz (R129). Until one is chosen nothing may touch it: an input with the RP2350's
    own pull-down from reset, so the light stays dark."""
    users = [p.name for p in sorted(TARGET.glob("*.[chS]")) if "PIN_LICK_MOD" in _strip_comments(p.read_text())]
    assert users == ["pins.h"]
