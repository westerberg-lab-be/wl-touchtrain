"""A cycle-accurate interpreter for the OUTPUT side of a PIO state machine, for tests only.

tests/piosim.py (vendored from wl-sync, unchanged) models the capture side and refuses
delay and side-set fields; it has no PULL or OUT. This module models exactly what
firmware/target/code_out.pio uses, and raises `Unmodelled` for everything else, in the
same discipline:

  PULL block      (IfE = 0, Blk = 1); stalls on an empty TX FIFO
  OUT PINS, n     OSR shifting right, autopull off
  NOP             MOV Y, Y with op none
  side-set        non-optional, SIDE_PINDIR off (levels), any count from 1 to 5
  delay           the low 5 - SIDESET_COUNT bits of the delay/side-set field

Encodings and semantics are from the RP2350 datasheet (copy at
.superpowers/sdd/2026-12-06-carrier-and-bridge/datasheets/rp2350-datasheet.pdf):
  - 11.4.1, Table 1014: the instruction encoding; the delay/side-set field is bits
    12:8, with SIDESET_COUNT MSBs of side-set and the remaining LSBs of delay.
  - 11.4.5 (Table 1021) OUT: destination 000 is PINS; bit count 0 encodes 32; with
    SHIFTCTRL_OUT_SHIFTDIR right the value is the OSR's least significant bits.
  - 11.4.7 (Table 1025) PULL: bit 7 = 1, IfE = bit 6, Blk = bit 5.
  - 11.4.10 (Table 1031) MOV: destination 7:5, op 4:3, source 2:0; Y is 010.
  - 11.3.7: `nop` assembles to `mov y, y`.
  - 11.2.5 Stalling: a blocking PULL on an empty FIFO stalls, the PC does not advance,
    and delay cycles do not begin until the stall clears. Side-set is not affected
    by stalls and takes place on the instruction's first cycle.
  - 11.5.1 Side-set: where side-set and OUT write the same pin, side-set wins.
  - 11.5.2 Program wrapping: after the instruction at `wrap`, the PC goes to
    `wrap_target`, at no cycle cost.
  - 11.5.3 FIFO joining: 4 entries a direction, or 8 for TX when joined.
  - 11.5.5 Clock dividers: an integer divisor n runs the state machine one cycle in
    every n system clocks. Fractional divisors are not modelled.

TIMING CONVENTION. An instruction executed in PIO cycle c drives its pins (OUT and
side-set) from cycle c on; with delay d the next instruction runs in cycle c + d + 1.
Cycle c is at time c * div / sys_hz. Data and strobe are driven by the same state
machine through the same output path, so a common offset between "executes" and
"reaches the pad" cancels out of every interval measured here. The CPU's puts are
applied at the start of a cycle, before the state machine runs in it; a put into a
full FIFO waits (pio_sm_put_blocking) and enters at the first cycle with room.

Whether silicon agrees is bench work, not this module's.
"""

from __future__ import annotations

import bisect
import math
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from fractions import Fraction

M32 = 0xFFFF_FFFF


class Unmodelled(ValueError):
    """An instruction word or configuration this interpreter does not model."""


class LeftProgram(AssertionError):
    """The PC was outside the program."""


def us(x) -> Fraction:
    """`x` microseconds, exactly, as seconds."""
    return Fraction(str(x)) / 1_000_000


def decode(word: int, *, sideset_count: int) -> tuple[str, int | None, int, int | None]:
    """(instruction, side-set value or None, delay, OUT bit count or None).

    Non-optional side-set only: every instruction carries `sideset_count` side-set bits.
    """
    if not 0 <= sideset_count <= 5:
        raise Unmodelled(f"SIDESET_COUNT {sideset_count}")
    ds = (word >> 8) & 0x1F
    delay_bits = 5 - sideset_count
    side = ds >> delay_bits if sideset_count else None
    delay = ds & ((1 << delay_bits) - 1)
    opcode = word >> 13
    low = word & 0xFF
    if opcode == 0b100 and low == 0b1010_0000:
        return ("pull_block", side, delay, None)
    if opcode == 0b011 and (low >> 5) == 0b000:
        return ("out_pins", side, delay, (low & 0x1F) or 32)
    if opcode == 0b101 and low == 0b010_00_010:
        return ("nop", side, delay, None)
    raise Unmodelled(f"{word:#06x}")


@dataclass
class OutRun:
    cycles: int
    initial: int
    changes: list[tuple[int, int]] = field(default_factory=list)   # (cycle, pins)
    pulls: list[tuple[int, int]] = field(default_factory=list)     # (cycle, word)
    puts: list[tuple[int, int]] = field(default_factory=list)      # (cycle, word) into FIFO
    fifo_max: int = 0
    cpu_blocked: bool = False
    stalled_at_end: bool = False
    pending_at_end: int = 0


def run(
    words: Sequence[int],
    *,
    wrap_target: int,
    wrap: int,
    sideset_count: int,
    sideset_opt: bool = False,
    cycles: int,
    pushes: Sequence[tuple[int, int]] = (),
    fifo_depth: int = 4,
    entry: int = 0,
    out_count: int = 16,
    sideset_base: int = 16,
    shift_right: bool = True,
    initial_pins: int = 0,
) -> OutRun:
    """Run `cycles` PIO cycles from `entry`. `pushes` are (cycle, word) CPU puts, in order.

    Pins are numbered from the OUT base: OUT PINS drives bits 0..out_count-1, side-set
    drives bits sideset_base.. upward.
    """
    if sideset_opt:
        raise Unmodelled("optional side-set (SIDE_EN)")
    if not shift_right:
        raise Unmodelled("OUT shifting left")
    if fifo_depth not in (4, 8):
        raise Unmodelled(f"a TX FIFO {fifo_depth} deep")
    decoded = [decode(w, sideset_count=sideset_count) for w in words]
    out_mask = (1 << out_count) - 1
    side_mask = ((1 << sideset_count) - 1) << sideset_base
    result = OutRun(cycles=cycles, initial=initial_pins)
    pending = deque(sorted(pushes, key=lambda p: p[0]))
    fifo: deque[int] = deque()
    pins = initial_pins
    osr = 0
    pc = entry
    delay_left = 0
    for cycle in range(cycles):
        while pending and pending[0][0] <= cycle:
            if len(fifo) == fifo_depth:
                result.cpu_blocked = True
                break
            word = pending.popleft()[1] & M32
            fifo.append(word)
            result.puts.append((cycle, word))
        result.fifo_max = max(result.fifo_max, len(fifo))
        if delay_left:
            delay_left -= 1
            continue
        if pc not in range(len(words)):
            raise LeftProgram(f"PC {pc} is outside the program at cycle {cycle}")
        name, side, delay, count = decoded[pc]
        new = pins
        completes = True
        if name == "pull_block":
            if fifo:
                osr = fifo.popleft()
                result.pulls.append((cycle, osr))
            else:
                completes = False
        elif name == "out_pins":
            value = osr & ((1 << count) - 1)
            osr = 0 if count == 32 else osr >> count
            new = (new & ~out_mask) | (value & out_mask)
        if side is not None:
            new = (new & ~side_mask) | ((side << sideset_base) & side_mask)
        if new != pins:
            result.changes.append((cycle, new))
            pins = new
        if completes:
            delay_left = delay
            pc = wrap_target if pc == wrap else pc + 1
        result.stalled_at_end = not completes
    result.pending_at_end = len(pending)
    return result


@dataclass
class Trace:
    """A run's pins on a time axis, in exact seconds. Bit 16 is the strobe."""

    run: OutRun
    sys_hz: int
    div: int
    strobe_bit: int = 16

    def time(self, cycle: int) -> Fraction:
        return Fraction(cycle * self.div, self.sys_hz)

    def __post_init__(self) -> None:
        self.changes = [(self.time(c), p) for c, p in self.run.changes]
        self._times = [t for t, _ in self.changes]
        self.end = self.time(self.run.cycles - 1)
        self.fifo_max = self.run.fifo_max
        self.cpu_blocked = self.run.cpu_blocked
        prev = self.run.initial
        rises, falls = [], []
        for t, p in self.changes:
            was, now = prev >> self.strobe_bit & 1, p >> self.strobe_bit & 1
            if now and not was:
                rises.append(t)
            elif was and not now:
                falls.append(t)
            prev = p
        self.strobe_rises, self.strobe_falls = rises, falls

    def level(self, t: Fraction) -> int:
        """The pins at time `t`, counting a change at exactly `t`."""
        i = bisect.bisect_right(self._times, t)
        return self.changes[i - 1][1] if i else self.run.initial

    def data_changes(self, bit: int | None = None) -> list[Fraction]:
        mask = 0xFFFF if bit is None else 1 << bit
        out, prev = [], self.run.initial
        for t, p in self.changes:
            if (p ^ prev) & mask:
                out.append(t)
            prev = p
        return out

    def data_stable(self, t0: Fraction, t1: Fraction, bit: int | None = None) -> bool:
        """No data line changes strictly between t0 and t1."""
        return not any(t0 < t < t1 for t in self.data_changes(bit))

    @property
    def words_at_rises(self) -> list[int]:
        return [self.level(r) & 0xFFFF for r in self.strobe_rises]

    def setup(self, rise: Fraction, bit: int | None = None) -> Fraction:
        """Time from the last data change at or before `rise` to `rise` (from 0 if none)."""
        before = [t for t in self.data_changes(bit) if t <= rise]
        return rise - (before[-1] if before else Fraction(0))

    def hold(self, rise: Fraction, bit: int | None = None) -> Fraction:
        """Time from `rise` to the next data change (to the end of the run if none)."""
        after = [t for t in self.data_changes(bit) if t > rise]
        return (after[0] if after else self.end) - rise

    def high_for(self, rise: Fraction) -> Fraction:
        falls = [f for f in self.strobe_falls if f > rise]
        return (falls[0] if falls else self.end) - rise

    def low_after(self, rise: Fraction) -> Fraction:
        """How long the strobe stays low after the fall that ends this rise's pulse."""
        fall = rise + self.high_for(rise)
        later = [r for r in self.strobe_rises if r > fall]
        return (later[0] if later else self.end) - fall


def simulate(
    words: Sequence[int],
    *,
    sys_hz: int,
    div: int,
    pushes: Sequence[int | tuple[Fraction, int]],
    pio_kwargs: dict | None = None,
    fifo_depth: int = 4,
    idle: Fraction = us(20),
    cycles_per_word: int = 64,
) -> Trace:
    """Run `words` with the CPU putting `pushes` (a bare word is put at time 0).

    `pio_kwargs` is adafruit_pioasm's (wrap, wrap_target, sideset_pin_count,
    sideset_enable). The run lasts until every word could have been sent at
    `cycles_per_word`, plus `idle`; it must end with the FIFO drained and the
    machine stalled on its PULL, or the run was too short to judge.
    """
    if div != int(div) or div < 1:
        raise Unmodelled(f"clock divisor {div}: only integer divisors are modelled")
    div = int(div)
    kw = pio_kwargs or {}
    timed = [(Fraction(0), p) if isinstance(p, int) else p for p in pushes]
    as_cycles = [(math.ceil(Fraction(t) * sys_hz / div), w) for t, w in timed]
    last = max((c for c, _ in as_cycles), default=0)
    cycles = last + cycles_per_word * (len(as_cycles) + 1) + math.ceil(idle * sys_hz / div)
    result = run(
        words,
        wrap_target=kw.get("wrap_target", 0),
        wrap=kw.get("wrap", len(words) - 1),
        sideset_count=kw.get("sideset_pin_count", 0),
        sideset_opt=kw.get("sideset_enable", False),
        cycles=cycles,
        pushes=as_cycles,
        fifo_depth=fifo_depth,
    )
    if result.pending_at_end or not result.stalled_at_end:
        raise AssertionError("the run ended before the program drained its words")
    return Trace(result, sys_hz, div)
