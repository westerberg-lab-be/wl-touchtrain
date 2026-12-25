"""Protocol 4's rewards in C (firmware/core/bridge_core.c), tick by tick against the model, on whole runs with the fast pump."""

import dataclasses
import json
import random
import subprocess
from enum import Enum
from pathlib import Path

import pytest
from wl_xarcade.bridge.fast_pump import MS, FastPump
from fast_rig import Rig

from wl_xarcade.bridge.protocol import Ack, ClearAnomaly, Code, Dose, Heartbeat, Hello, Nack, NackReason, RewardEnd, Session, Stop, encode

FIRMWARE = Path(__file__).resolve().parents[1] / "firmware"


@pytest.fixture(scope="module")
def runner(tmp_path_factory):
    exe = tmp_path_factory.mktemp("c") / "tickrun"
    subprocess.run(["cc", "-std=c11", "-O1", "-g", "-Wall", "-Wextra", "-Werror", "-Wconversion", "-fsanitize=address,undefined",
                    "-fno-sanitize-recover=all", "-I", FIRMWARE / "core", FIRMWARE / "core/bridge_core.c",
                    FIRMWARE / "host/bc_tickrun.c", "-o", exe], check=True)
    return exe


def plain(x):
    if dataclasses.is_dataclass(x):
        return {"type": type(x).__name__, **{f.name: plain(getattr(x, f.name)) for f in dataclasses.fields(x)}}
    return x.name if isinstance(x, Enum) else x


def same(runner, rig):
    """Both say and do the same on every tick."""
    lines, want, before, level = [f"N {len(rig.log)} 100"], [], None, None
    for i, (inp, out) in enumerate(rig.log):
        if inp.rx or inp.port_closed or inp.code_refused or inp.barcode_edge or inp.adc_drdy or inp.witness_high != level:
            frame = encode(inp.rx[1], inp.rx[0]).hex() if inp.rx else "-"
            level = inp.witness_high
            lines.append(f"I {i} 0 {int(level)} {int(inp.barcode_edge)} {int(inp.adc_drdy)} {int(inp.port_closed)} "
                         f"{int(inp.code_refused)} {frame}")
        now = {f: getattr(out, f) for f in ("code_word", "strobe", "dose_mcu", "dose_oe", "adc_run", "scale_index")}
        now |= {"tx": [plain(m) for m in out.tx], "light": out.light.name}
        if now != before:
            want.append({"i": i, **now})
            before = now
    got = subprocess.run([runner, str(rig.log[0][0].now_us)], input="\n".join(lines) + "\n", capture_output=True, text=True, check=True).stdout
    got = [json.loads(line) for line in got.splitlines()]
    for a, b in zip(got, want):
        assert a == b
    assert len(got) == len(want)


@pytest.mark.parametrize("k", [1, 2, 17, 137])
def test_healthy_rewards(runner, k):
    r = Rig(k, boot=0).open()
    r.dose(1, k)
    r.run(k * 75 + 400)
    r.dose(2, 200), r.dose(2, 1)
    same(runner, r.run(300))


def test_the_minute_limit(runner):
    r = Rig(1, boot=0).open()
    for number in (1, 2):
        r.dose(number, 137)
        r.run(10_500)
    r.dose(3, 2), r.dose(3, 1)
    r.run((60_700 * MS - r.now) / MS)
    r.dose(4, 100)
    r.run(12_000)
    r.dose(4, 100)
    same(runner, r.run(300))


def test_the_edges_of_the_minute(runner):
    """One pulse late in second 1 and 274 after it: one more has to wait for second 62, since in second 61 the first is only 59 s old."""
    r = Rig(1, boot=0).open()

    def ask(at_ms, number, k):
        r.run(at_ms - r.now / MS)
        return r.dose(number, k)
    assert isinstance(ask(1_900, 1, 1), Ack) and r.pulses == [1_900 * MS]
    assert isinstance(ask(2_300, 2, 137), Ack) and isinstance(ask(13_000, 3, 137), Ack)
    refused = ask(61_050, 4, 1)
    assert isinstance(refused, Nack) and refused.reason == NackReason.MINUTE_LIMIT
    assert isinstance(ask(62_050, 4, 1), Ack)
    # Second 62 uses second 1's place again: its count starts anew, so 274 more fit once the others are old.
    assert isinstance(ask(86_000, 5, 137), Ack) and isinstance(ask(97_000, 6, 137), Ack)
    assert ask(109_000, 7, 1).reason == NackReason.MINUTE_LIMIT
    same(runner, r.run(300))


@pytest.mark.parametrize("seed", range(4))
def test_a_pulse_that_the_pump_takes_for_two(runner, seed):
    """It gives a dose too many. The light can't tell whose it is, but the board never confirms more than it sent, or than came."""
    rnd, rise = random.Random(seed), {"at": None, "split": False}

    def line(now, high):
        if not high:
            rise["at"] = None
        elif rise["at"] is None:
            rise.update(at=now, split=rnd.random() < .1)
        return high and not (rise["split"] and 4 * MS <= now - rise["at"] < 6 * MS)
    r = Rig(seed, boot=0, line=line).open()
    for number in range(1, 6):
        r.dose(number, 20)
        r.run(2_500)
        r.tick(ClearAnomaly(number))
        r.run(300)
    results = r.results()
    assert [x.reward for x in results] == [1, 2, 3, 4, 5] and len(r.pump.given) > len(r.pulses)
    assert all(x.confirmed <= x.sent <= 20 for x in results) and sum(x.confirmed for x in results) <= len(r.pump.given)
    same(runner, r)


@pytest.mark.parametrize("seed", range(20))
def test_anything_at_any_time(runner, seed):
    rnd = random.Random(seed)
    faults, t = [], 0
    while t < 5_000:
        t += rnd.expovariate(1 / 300)
        length = rnd.choice([rnd.uniform(.1, 40), rnd.uniform(.1, 40), rnd.uniform(40, 1500)])
        faults.append((t * MS, (t + length) * MS, rnd.random() < .5))
        t += length

    def light(now, lit):
        while faults and faults[0][1] <= now:
            faults.pop(0)
        return faults[0][2] if faults and faults[0][0] <= now else lit
    r = Rig(seed, light=light if seed % 4 else lambda now, lit: lit, stall_at=rnd.sample(range(1, 80), 3), boot=0)
    r.open()
    number = 0
    while r.now < 5_000 * MS:
        what = rnd.random()
        if what < .45:
            number += rnd.random() < .9
            r.dose(number, rnd.choice([1, 2, 5, 17, 40, 138]))
        elif what < .6:
            r.tick(Stop())
        elif what < .75:
            r.tick(ClearAnomaly(rnd.choice([number, r.s.anomaly_reward])))
        elif what < .8:
            r.tick(Session(rnd.random() < .5))
        elif what < .85:
            r.tick(rnd.choice([None, Hello()]), port_closed=True)
        elif what < .9:
            r.beats = rnd.random() < .7
        else:
            r.tick(Code(rnd.randrange(65536)))
            r.tick(code_refused=rnd.random() < .5, barcode_edge=True, adc_drdy=True)
        if not r.s.session:
            r.tick(Session(True)), r.tick(Heartbeat())
        r.run(rnd.uniform(1, 700))
    same(runner, r)


def test_a_board_that_has_been_on_for_72_minutes(runner):
    """Its time in us passes 2^32 in the middle of a reward."""
    r = Rig(1, boot=0)
    r.now = 2 ** 32 - 1_500 * MS - 2 ** 32 % 100
    r.pump = FastPump(1, stall_at={45}, now=r.now)
    r.open().dose(1, 40)
    r.run(3_500)
    r.dose(2, 1)
    r.run(500)
    r.dose(3, 10)                                   # its fourth never ends: the board counts 300 ms from the third's light
    r.run(1_500)
    first, second, third = r.results()
    assert (third.end, third.confirmed) == (RewardEnd.WENT_DARK, 3)
    assert (first.end, first.confirmed, second.confirmed) == (RewardEnd.DONE, 40, 1)
    assert first.first_sent_us < 2 ** 32 < first.last_confirmed_us and second.first_sent_us > 2 ** 32
    same(runner, r)


def test_numbers_over_two_thousand_million_still_only_rise(runner):
    """Read with a sign, 2^31 would be below 5, and 5 could be given twice."""
    r = Rig(1, boot=0).open()
    for number, taken in ((5, True), (2 ** 31 - 1, True), (2 ** 31, True), (5, False), (2 ** 31 - 1, False), (2 ** 32 - 1, True), (2 ** 31, False), (2 ** 32 - 1, False)):
        answer = r.dose(number, 1)
        assert isinstance(answer, Ack) if taken else answer.reason == NackReason.REPEATED, number
        r.run(500)
    assert len(r.pump.given) == 4
    same(runner, r)
