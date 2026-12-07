"""The code-output PIO program (firmware/target/code_out.pio), simulated against
wl-xsync's strobe contract and against this plan's timing values.

The contract is wl-sync's `start_strobed_capture` docstring
(wl_sync/rp1/backend.py:1017-1027 at 2a2df15): the code is stable before the strobe
rises and held >= 2.5 us after it; the strobe is high >= 1 us and low >= 1 us; rises
are >= 6 us apart. This plan's values (plan, Global Constraints) are setup 1 us,
high 3 us, hold 4 us (from the rise) and a minimum period of 10 us. Every timing
assertion below checks the margin against each of the two separately.

The program is assembled from its source with adafruit_pioasm on every run, and run
in tests/piosim_out.py (the output side). wl-sync's own capture program then reads
the simulated pins in tests/piosim.py (vendored from wl-sync, unchanged), so the
words a recorder would log are checked, not only the edges.
"""

from __future__ import annotations

import os
import random
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

import adafruit_pioasm
import pytest

import piosim
import piosim_out
from piosim_out import Unmodelled, decode, run, simulate, us

ROOT = Path(__file__).resolve().parent.parent
PIO_SRC = ROOT / "firmware" / "target" / "code_out.pio"
PIO_HEX = ROOT / "firmware" / "target" / "code_out.pio.hex"

SYS_HZ = 150_000_000          # the RP2350's default clk_sys
CLKDIV = 75                   # 2 MHz PIO clock: one cycle is 0.5 us
CLOCKS = [148_500_000, SYS_HZ, 151_500_000]   # clk_sys at -1 %, nominal and +1 %
FIFO_DEPTH = 8                # TX joined (code_out.c: PIO_FIFO_JOIN_TX)

# wl-xsync's contract (wl_sync/rp1/backend.py:1017-1027). "Stable before the strobe
# rises" is a strict inequality: setup must be more than zero.
XSYNC = {"setup": us(0), "hold": us(2.5), "high": us(1), "low": us(1), "period": us(6)}
# This plan's values (plan, Global Constraints). The plan names no low time.
PLAN = {"setup": us(1), "hold": us(4), "high": us(3), "period": us(10)}


def assemble(text: str) -> adafruit_pioasm.Program:
    return adafruit_pioasm.Program(text)


def code_out() -> adafruit_pioasm.Program:
    return assemble(PIO_SRC.read_text())


def code_out_simulate(pushes, *, sys_hz=SYS_HZ, div=CLKDIV, **kw):
    prog = code_out()
    return simulate(prog.assembled, sys_hz=sys_hz, div=div, pushes=pushes,
                    pio_kwargs=prog.pio_kwargs, fifo_depth=FIFO_DEPTH, **kw)


def check_margins(t, *, bit=None) -> dict[str, Fraction]:
    """Assert every rise meets wl-xsync's contract and the plan, each separately.

    Returns the smallest margin seen against each, by quantity, for the report.
    """
    rises = t.strobe_rises
    assert rises, "no strobe rose"
    measured: dict[str, list[Fraction]] = {"setup": [], "hold": [], "high": [], "low": [],
                                           "period": []}
    for i, rise in enumerate(rises):
        measured["setup"].append(t.setup(rise, bit=bit))
        measured["hold"].append(t.hold(rise, bit=bit))
        measured["high"].append(t.high_for(rise))
        measured["low"].append(t.low_after(rise))
        if i:
            measured["period"].append(rise - rises[i - 1])
    margins = {}
    for name, values in measured.items():
        if not values:
            continue
        worst = min(values)
        if name in XSYNC:
            margin = worst - XSYNC[name]
            ok = margin > 0 if name == "setup" else margin >= 0
            assert ok, (f"{name} {float(worst) * 1e6:.3f} us misses wl-xsync's "
                        f"{float(XSYNC[name]) * 1e6} us")
            margins[f"xsync_{name}"] = margin
        if name in PLAN:
            margin = worst - PLAN[name]
            assert margin >= 0, (f"{name} {float(worst) * 1e6:.3f} us misses the plan's "
                                 f"{float(PLAN[name]) * 1e6} us")
            margins[f"plan_{name}"] = margin
    return margins


# --- the brief's test ------------------------------------------------------------------

@pytest.mark.parametrize("sys_hz", CLOCKS)
def test_strobe_contract(sys_hz):
    code_out_words = code_out().assembled
    t = simulate(code_out_words, sys_hz=sys_hz, div=CLKDIV, pushes=[0xA5A5, 0x5A5A],
                 pio_kwargs=code_out().pio_kwargs)
    for edge in t.strobe_rises:
        assert t.data_stable(edge - us(1), edge + us(2.5))   # setup 1 us, hold >= 2.5 us
        assert t.high_for(edge) >= us(1) and t.low_after(edge) >= us(1)
    assert t.strobe_rises[1] - t.strobe_rises[0] >= us(6)
    assert t.words_at_rises == [0xA5A5, 0x5A5A]
    check_margins(t)


# --- the plan's exact values, at the nominal clock -------------------------------------

def test_timings_at_nominal_clock_are_the_designed_cycle_counts():
    """3 cycles setup, 7 high, a 21-cycle period, at 0.5 us a cycle."""
    t = code_out_simulate([0x1234, 0x4321, 0x1234])
    r = t.strobe_rises
    assert [t.setup(x) for x in r] == [us(1.5)] * 3
    assert [t.high_for(x) for x in r] == [us(3.5)] * 3
    assert [b - a for a, b in zip(r, r[1:])] == [us(10.5)] * 2
    assert [t.hold(x) for x in r[:-1]] == [us(9)] * 2
    assert [t.low_after(x) for x in r[:-1]] == [us(7)] * 2


# --- the controller's extra cases -------------------------------------------------------

@pytest.mark.parametrize("sys_hz", CLOCKS)
def test_back_to_back_pushes_with_the_fifo_queued(sys_hz):
    words = [0x0001, 0x8000, 0x7FFE, 0xA5A5, 0x5A5A, 0xFFFF]
    t = code_out_simulate(words, sys_hz=sys_hz)
    assert t.fifo_max >= 4, "the words were not queued in the FIFO together"
    assert t.words_at_rises == words
    check_margins(t)


@pytest.mark.parametrize("sys_hz", CLOCKS)
def test_a_single_push_then_idle_holds_the_word_with_the_strobe_low(sys_hz):
    t = code_out_simulate([0xBEEF], sys_hz=sys_hz, idle=us(500))
    assert t.words_at_rises == [0xBEEF]
    assert len(t.strobe_falls) == 1
    fall = t.strobe_falls[0]
    # Nothing changes on any pin after the strobe falls: the stalled PULL holds them.
    assert all(time <= fall for time, _ in t.changes)
    assert t.level(t.end) == 0xBEEF          # strobe (bit 16) low, the word on 0..15
    assert t.end - fall >= us(400)
    check_margins(t)


@pytest.mark.parametrize("sys_hz", CLOCKS)
def test_every_bit_toggling_meets_setup_and_hold_on_every_bit(sys_hz):
    words = [0x0000, 0xFFFF] * 5
    t = code_out_simulate(words, sys_hz=sys_hz)
    assert t.words_at_rises == words
    for bit in range(16):
        # 0x0000 first: bit changes start at the second word.
        assert len(t.data_changes(bit)) == len(words) - 1
        check_margins(t, bit=bit)


@pytest.mark.parametrize("sys_hz", CLOCKS)
def test_the_minimum_period_holds_with_the_fifo_full(sys_hz):
    """20 words put at once: the FIFO fills to its depth and the CPU blocks (code_out_put
    is pio_sm_put_blocking). Every rise is still a full period after the last."""
    words = [(0x0101 * i) ^ 0x5A5A for i in range(20)]
    t = code_out_simulate(words, sys_hz=sys_hz)
    assert t.fifo_max == FIFO_DEPTH
    assert t.cpu_blocked, "the CPU never waited on a full FIFO"
    assert t.words_at_rises == words
    margins = check_margins(t)
    assert margins["plan_period"] >= 0 and margins["xsync_period"] >= 0


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("sys_hz", CLOCKS)
def test_words_put_at_arbitrary_instants(sys_hz, seed):
    """Puts land at random instants, some mid-strobe, some in bursts."""
    rng = random.Random(seed)
    at, pushes = Fraction(0), []
    for _ in range(40):
        at += us(rng.choice([0, 0, 0.3, 2.7, 6.1, 9.9, 10.2, 31]))
        pushes.append((at, rng.randrange(1 << 16)))
    t = code_out_simulate(pushes, sys_hz=sys_hz)
    assert t.words_at_rises == [w for _, w in pushes]
    check_margins(t)


# --- wl-sync's capture program reading the simulated pins ------------------------------

# wl_sync/rp1/program.py STROBE_CAPTURE at wl-sync 2a2df15 (program.py last changed at
# c8222a6), as words; ENTRY = WRAP_TARGET = 11, WRAP = 12; clocked at 2 MHz
# (backend.py:63-65). A literal, so it does not depend on a wl-sync checkout.
CAPTURE = (0x0041, 0x4010, 0x0043, 0x8000, 0x0045, 0xA0C1, 0x0047, 0x8000, 0x0049,
           0x00C8, 0x004B, 0x00C0, 0x004B)
CAPTURE_HZ = 2_000_000
SYNC = ROOT.parent / "wl-sync"


@pytest.mark.parametrize("rev", ["2a2df15", "origin/main"])
def test_capture_literal_is_wl_syncs_program(rev):
    """Drift guard for the literal above: wl-sync's STROBE_CAPTURE, ENTRY and WRAP, at the
    commit it was copied from and on wl-sync's origin/main. Needs a sibling ../wl-sync
    checkout; without one it skips rather than passes. program.py is constants built by
    pure encoders (its only import is __future__), so it is run in an empty namespace."""
    if not (SYNC / ".git").exists():
        pytest.skip("no ../wl-sync checkout")
    src = subprocess.run(["git", "-C", str(SYNC), "show", f"{rev}:wl_sync/rp1/program.py"],
                         capture_output=True, text=True)
    if src.returncode != 0:
        pytest.skip(f"wl-sync has no {rev} here")
    ns: dict = {}
    exec(compile(src.stdout, f"wl-sync {rev}:wl_sync/rp1/program.py", "exec"), ns)
    assert tuple(ns["STROBE_CAPTURE"]) == CAPTURE, rev
    assert (ns["ENTRY"], ns["WRAP_TARGET"], ns["WRAP"]) == (11, 11, 12), rev


def capture(t, *, phase, hz=CAPTURE_HZ, data_lag=Fraction(0), strobe_lag=Fraction(0)):
    """The data words wl-sync's program pushes, reading `t`'s pins on its own clock.

    `phase` places the recorder's cycle 0 on the bridge's time axis; a lag delays a
    path (wiring, synchroniser) as the recorder sees it."""
    cycles = int((t.end - phase) * hz)

    def at(cycle):
        return phase + Fraction(cycle, hz)

    result = piosim.run(
        CAPTURE, entry=11, wrap_target=11, wrap=12, cycles=cycles,
        strobe=lambda c: bool(t.level(at(c) - strobe_lag) >> 16 & 1),
        data=lambda c: t.level(at(c) - data_lag) & 0xFFFF,
    )
    data = [word for _, word in result.pushes[0::2]]
    assert all(word >> 16 == 0 for word in data), "a counter landed in a data slot"
    return data


PHASES = [us(0), us(0.13), us(0.25), us(0.37), us(0.49)]


@pytest.mark.parametrize("phase", PHASES)
@pytest.mark.parametrize("sys_hz", CLOCKS)
def test_wl_sync_capture_reads_every_word_pushed(sys_hz, phase):
    words = [0xA5A5, 0x5A5A, 0x0000, 0xFFFF, 0x0000, 0xFFFF] + [
        (0x1111 * i) & 0xFFFF for i in range(14)]
    t = code_out_simulate(words, sys_hz=sys_hz)
    assert t.fifo_max == FIFO_DEPTH
    assert capture(t, phase=phase) == words


@pytest.mark.parametrize("capture_hz", [1_980_000, 2_020_000])
@pytest.mark.parametrize("phase", PHASES)
def test_wl_sync_capture_on_a_clock_one_percent_off(capture_hz, phase):
    words = [0x0000, 0xFFFF] * 6 + [0x8001, 0x7FFE]
    t = code_out_simulate(words)
    assert capture(t, phase=phase, hz=capture_hz) == words


@pytest.mark.parametrize("lag", [("data", us(0.5)), ("strobe", us(0.5))])
@pytest.mark.parametrize("phase", PHASES)
def test_wl_sync_capture_with_half_a_microsecond_of_skew(lag, phase):
    """The contract's 0.5 us skew allowance, on either path."""
    words = [0x0000, 0xFFFF] * 6
    t = code_out_simulate(words)
    kw = {"data_lag": lag[1]} if lag[0] == "data" else {"strobe_lag": lag[1]}
    assert capture(t, phase=phase, **kw) == words


# --- the assembler and the interpreter against the datasheet ---------------------------

def field(opcode, delay_side, bits_7_5, bits_4_0):
    """An instruction word from RP2350 datasheet section 11.4.1, Table 1014:
    bits 15:13 opcode, 12:8 delay/side-set, 7:5 and 4:0 by instruction."""
    return opcode << 13 | delay_side << 8 | bits_7_5 << 5 | bits_4_0


# Hand-derived from Table 1014 and the per-instruction tables:
#   PULL (11.4.7, Table 1025): 100, bit 7 = 1, IfE (bit 6) = 0, Blk (bit 5) = 1.
#   OUT (11.4.5, Table 1021): 011, destination PINS = 000, bit count 16.
#   NOP is MOV Y, Y (11.3.7); MOV (11.4.10, Table 1031): 101, destination Y = 010,
#   op none = 00, source Y = 010.
#   With `.side_set 1` (non-optional) the side-set bit is bit 12, the MSB of the
#   delay/side-set field (11.4.1), and bits 11:8 are the delay.
PULL_BLOCK = field(0b100, 0, 0b101, 0)
OUT_PINS_16 = field(0b011, 0, 0b000, 16)
NOP = field(0b101, 0, 0b010, 0b00 << 3 | 0b010)
NOP_SIDE_1_DELAY_3 = field(0b101, 0b1_0011, 0b010, 0b00 << 3 | 0b010)


def test_hand_derived_words_are_the_expected_hex():
    assert (PULL_BLOCK, OUT_PINS_16, NOP, NOP_SIDE_1_DELAY_3) == (
        0x80A0, 0x6010, 0xA042, 0xB342)


@pytest.mark.parametrize("source, word", [
    ("pull block", PULL_BLOCK),
    ("out pins, 16", OUT_PINS_16),
    ("nop", NOP),
    (".side_set 1\nnop side 1 [3]", NOP_SIDE_1_DELAY_3),
])
def test_adafruit_pioasm_agrees_with_the_datasheet(source, word):
    assert list(assemble(source).assembled) == [word]


@pytest.mark.parametrize("word, sideset, expected", [
    (PULL_BLOCK, 0, ("pull_block", None, 0, None)),
    (OUT_PINS_16, 0, ("out_pins", None, 0, 16)),
    (NOP, 0, ("nop", None, 0, None)),
    (NOP_SIDE_1_DELAY_3, 1, ("nop", 1, 3, None)),
    (0x6210, 1, ("out_pins", 0, 2, 16)),
    (0x6000, 0, ("out_pins", None, 0, 32)),
])
def test_the_interpreter_decodes_the_datasheet_words(word, sideset, expected):
    assert decode(word, sideset_count=sideset) == expected


@pytest.mark.parametrize("word", [
    0x0000,   # jmp
    0x2000,   # wait
    0x4010,   # in pins, 16
    0x6030,   # out x, 16
    0x6070,   # out null, 16
    0x8000,   # push noblock
    0x8080,   # pull noblock
    0x80E0,   # pull ifempty block
    0xA022,   # mov x, y
    0xA04A,   # mov y, !y
    0xC000,   # irq
    0xE001,   # set pins, 1
])
def test_an_instruction_the_interpreter_does_not_model_is_refused(word):
    with pytest.raises(Unmodelled):
        run([word], wrap_target=0, wrap=0, sideset_count=0, cycles=1, pushes=[(0, 1)])


def test_optional_side_set_is_refused():
    with pytest.raises(Unmodelled):
        run([NOP], wrap_target=0, wrap=0, sideset_count=1, sideset_opt=True, cycles=1)


def test_a_stalled_pull_holds_the_pins_and_asserts_its_side_set_at_once():
    """11.2.5: a blocking PULL on an empty FIFO stalls, its delay waits for the stall
    to clear, and its side-set takes effect on the first cycle regardless."""
    words = [0x80A0 | 0x1300, 0x6010]          # pull block side 1 [3]; out pins, 16 side 0
    r = run(words, wrap_target=0, wrap=1, sideset_count=1, cycles=40,
            pushes=[(10, 0xCAFE)])
    assert r.initial == 0
    # Out at 14 drops the strobe; the wrapped PULL at 15 stalls and raises it at once.
    assert r.changes == [(0, 1 << 16), (14, 0xCAFE), (15, 1 << 16 | 0xCAFE)]
    assert r.pulls == [(10, 0xCAFE)]


def test_the_cpu_blocks_on_a_full_fifo_and_loses_nothing():
    r = run([0x80A0, 0x6010], wrap_target=0, wrap=1, sideset_count=0, cycles=20,
            pushes=[(0, w) for w in range(1, 11)], fifo_depth=4)
    assert [w for _, w in r.pulls] == list(range(1, 11))
    assert r.fifo_max == 4 and r.cpu_blocked


# --- the committed hex, for Task 6 to compare pico-sdk's pioasm against ----------------

def hex_text(words) -> str:
    """pioasm's `-o hex` format: one `%04x` word per line (tools/pioasm/hex_output.cpp)."""
    return "".join(f"{w:04x}\n" for w in words)


def test_the_committed_hex_is_the_assembled_source():
    assert PIO_HEX.read_text() == hex_text(code_out().assembled), (
        "firmware/target/code_out.pio.hex is stale; regenerate it from code_out.pio")


def test_the_program_fits_and_wraps_without_a_jump():
    prog = code_out()
    assert len(prog.assembled) <= 32
    assert prog.pio_kwargs["sideset_pin_count"] == 1
    assert prog.pio_kwargs["sideset_enable"] is False
    assert prog.pio_kwargs.get("wrap_target", 0) == 0
    assert prog.pio_kwargs.get("wrap", len(prog.assembled) - 1) == len(prog.assembled) - 1


PIOASM = os.environ.get("PIOASM") or shutil.which("pioasm")


@pytest.mark.skipif(not PIOASM, reason="pico-sdk's pioasm is not installed (set PIOASM)")
def test_pico_sdk_pioasm_assembles_the_same_words(tmp_path):
    out = tmp_path / "code_out.hex"
    subprocess.run([PIOASM, "-o", "hex", str(PIO_SRC), str(out)], check=True)
    assert out.read_text() == PIO_HEX.read_text()
