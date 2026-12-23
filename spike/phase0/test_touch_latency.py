"""The host script against a made-up Pico and touch panel on a made-up clock. No hardware."""
import csv
import json
import struct

import pytest

import analyse
import touch_latency as tl

EV = struct.Struct("llHHi")


def ev(t_ns, kind, code, value):
    return EV.pack(t_ns // 10**9, t_ns % 10**9 // 1000, kind, code, value)


MT = 0x39


def test_multitouch_touch_down():
    p = tl.TouchParser(multitouch=True)
    p.feed(ev(2_000_000, 3, 0x35, 640) + ev(2_000_000, 3, 0x36, 512) + ev(2_000_000, 3, 0x30, 9)
           + ev(2_000_000, 3, MT, 4) + ev(2_000_000, 1, 0x14A, 1) + ev(2_000_000, 0, 0, 0))
    p.feed(ev(9_000_000, 3, MT, -1) + ev(9_000_000, 1, 0x14A, 0) + ev(9_000_000, 0, 0, 0))
    assert p.take() == [tl.Touch(2_000_000, 640, 512, 9)]
    assert p.take() == []


def test_single_touch_touch_down():
    p = tl.TouchParser(multitouch=False)
    p.feed(ev(2_000_000, 1, 0x14A, 1) + ev(2_000_000, 3, 0, 5) + ev(2_000_000, 3, 1, 6) + ev(2_000_000, 0, 0, 0))
    assert p.take() == [tl.Touch(2_000_000, 5, 6, None)]


def test_an_event_split_between_reads():
    raw = ev(2_000_000, 1, 0x14A, 1) + ev(2_000_000, 0, 0, 0)
    p = tl.TouchParser(multitouch=False)
    p.feed(raw[:30])
    p.feed(raw[30:])
    assert len(p.take()) == 1


def test_a_kernel_overflow_is_counted():
    p = tl.TouchParser(multitouch=True)
    p.feed(ev(1, 0, 3, 0))
    assert p.dropped == 1


def test_ioctl_numbers():
    # linux/input.h: EVIOCSCLOCKID is _IOW('E', 0xa0, int), EVIOCGNAME(256) is _IOC(_IOC_READ, 'E', 0x06, 256)
    assert tl.EVIOCSCLOCKID == 0x400445A0
    assert tl.eviocgname(256) == 0x81004506
    assert tl.eviocgbit(3, 8) == 0x80084523


class World:
    """A clock both ends share. The Pico's runs 40 ppm fast from its own zero."""

    def __init__(self, latency_ns=23_000_000, touches=True, impact=True, ghost_at=None):
        self.now = 10**12
        self.latency, self.touches, self.impact, self.ghost_at = latency_ns, touches, impact, ghost_at
        self.replies, self.events, self.taps = [], b"", 0

    def pico_us(self, t):
        return int((t - 9 * 10**11) * (1 + 40e-6) / 1000)

    # clock
    def monotonic_ns(self):
        return self.now

    def sleep(self, s):
        self.now += int(s * 1e9)

    # serial port
    def write(self, data):
        line = data.decode().strip()
        self.now += 120_000
        op, args = line[0], line[1:].split()
        if op == "V":
            self.replies.append(f"v {tl.FIRMWARE}")
        elif op == "P":
            self.replies.append(f"p{args[0]} {self.pico_us(self.now)}")
        elif op == "W":
            self.replies.append("w" + str(self.taps) + " 0" * 1000)
        elif op == "T":
            self.taps += 1
            fire = self.now
            hit = fire + 8_000_000
            impact = self.pico_us(hit) if self.impact else -1
            if self.touches:
                t = hit + self.latency
                self.events += ev(t, 3, 0x35, 100) + ev(t, 3, MT, self.taps) + ev(t, 0, 0, 0)
                self.events += ev(t + 30_000_000, 3, MT, -1) + ev(t + 30_000_000, 0, 0, 0)
            self.now += 100_000_000
            self.replies.append(f"t{args[0]} {self.pico_us(fire)} {impact} 2048 900 12")
        self.now += 130_000

    def readline(self):
        return (self.replies.pop(0) + "\n").encode() if self.replies else b""

    # touch panel
    def read_events(self):
        out, self.events = self.events, b""
        return out


def go(tmp_path, world, **kw):
    args = dict(taps=20, kind="bare", threshold=200, blank_us=1000, waves=2, period_s=1.5)
    args.update(kw)
    return tl.record(tmp_path, world, tl.TouchSource(world.read_events, True, "fake panel"), world, **args)


def rows(p):
    return list(csv.DictReader(p.open()))


def test_a_run_from_end_to_end(tmp_path):
    out = go(tmp_path, World())
    assert out.name.endswith("-bare")
    taps = rows(out / "taps.csv")
    assert len(taps) == 20 and taps[0]["touch_kind"] == "mt" and taps[0]["x"] == "100"
    assert len(rows(out / "pings.csv")) == 105  # five before each tap, and five at the end
    assert len(rows(out / "waves.csv")) == 2
    s = analyse.summarise(out)
    assert s["n_taps"] == s["n_touched"] == 20
    assert s["latency_ms_p50"] == pytest.approx(23.0, abs=0.05)
    assert s["valid"], s["problems"]


def test_a_lifted_run_expects_nothing(tmp_path):
    s = analyse.summarise(go(tmp_path, World(touches=False, impact=False), kind="lifted"))
    assert s["n_touched"] == 0 and s["valid"], s["problems"]


def test_a_lifted_run_that_hears_the_solenoid_fails(tmp_path):
    s = analyse.summarise(go(tmp_path, World(touches=False), kind="lifted"))
    assert not s["valid"] and "impact" in " ".join(s["problems"])


def test_a_pane_that_blocks_touch_is_a_result_not_a_fault(tmp_path):
    s = analyse.summarise(go(tmp_path, World(touches=False), kind="pane4mm"))
    assert s["n_touched"] == 0 and s["latency_ms_p50"] is None and s["valid"], s["problems"]


def test_a_dry_run_has_no_panel(tmp_path):
    w = World(touches=False, impact=False)
    out = tl.record(tmp_path, w, None, w, taps=5, kind="dry", threshold=200, blank_us=1000, waves=0, period_s=1.5)
    assert [r["t_touch_host_ns"] for r in rows(out / "taps.csv")] == [""] * 5


def test_a_touch_from_before_the_tap_is_not_its_answer(tmp_path):
    w = World(touches=False)
    w.events = ev(w.now + 1, 3, MT, 1) + ev(w.now + 1, 0, 0, 0)
    out = go(tmp_path, w, taps=3)
    assert rows(out / "taps.csv")[0]["t_touch_host_ns"] == ""
    assert json.loads((out / "run.json").read_text())["stray_touches"] == 1


def test_an_old_touch_that_arrives_late_is_not_the_answer(tmp_path):
    w = World(touches=False)
    old = ev(w.now, 3, MT, 1) + ev(w.now, 0, 0, 0)
    real = w.write

    def write(data):
        real(data)
        if data.startswith(b"T1 "):
            w.events = old

    w.write = write
    out = go(tmp_path, w, taps=3)
    assert rows(out / "taps.csv")[0]["t_touch_host_ns"] == ""
    assert json.loads((out / "run.json").read_text())["stray_touches"] == 1


def test_wrong_firmware_is_refused(tmp_path, monkeypatch):
    w = World()
    monkeypatch.setattr(w, "readline", lambda: b"v something-else\n")
    with pytest.raises(SystemExit, match="firmware"):
        go(tmp_path, w)


def test_a_silent_pico_stops_the_run(tmp_path, monkeypatch):
    w = World()
    monkeypatch.setattr(w, "readline", lambda: b"")
    with pytest.raises(SystemExit, match="did not answer"):
        go(tmp_path, w)


def test_a_stopped_run_keeps_its_taps_and_says_so(tmp_path):
    w = World()
    real = w.write

    def write(data):
        if data.startswith(b"T4 "):
            raise KeyboardInterrupt
        real(data)

    w.write = write
    out = go(tmp_path, w)
    assert len(rows(out / "taps.csv")) == 3
    s = analyse.summarise(out)
    assert not s["valid"] and "stopped early" in " ".join(s["problems"])


def test_a_changed_file_is_refused(tmp_path):
    out = go(tmp_path, World())
    with (out / "taps.csv").open("a") as f:
        f.write("\n")
    with pytest.raises(SystemExit, match="taps.csv"):
        analyse.summarise(out)
