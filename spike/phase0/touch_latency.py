#!/usr/bin/env python3
"""Tap the touchscreen with the rig and record when the computer heard of each touch.

    python3 touch_latency.py --kind bare        500 taps on the bare screen
    python3 touch_latency.py --kind pane4mm     500 taps through the glass pane
    python3 touch_latency.py --kind lifted      100 taps that must not reach the screen
    python3 touch_latency.py --kind dry         5 taps, no screen: does the rig talk?

Each run makes results/touch/<UTC>-<kind>/. analyse.py turns it into numbers. Linux only, for the
screen; needs python3-pyserial, and membership of the groups dialout and input.
"""
import argparse
import csv
import fcntl
import glob
import hashlib
import json
import os
import pathlib
import platform
import struct
import sys
import time
from typing import NamedTuple

FIRMWARE = "phase0-rig 1"
TAPS = {"bare": 500, "pane4mm": 500, "lifted": 100, "dry": 5}
PINGS = 5

# linux/input.h and input-event-codes.h
EVENT = struct.Struct("llHHi")
EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
SYN_DROPPED = 3
BTN_TOUCH = 0x14A
ABS_X, ABS_Y = 0, 1
MT_MAJOR, MT_X, MT_Y, MT_ID = 0x30, 0x35, 0x36, 0x39
EVIOCSCLOCKID = 0x400445A0


def eviocgname(size):
    return 2 << 30 | size << 16 | ord("E") << 8 | 0x06


def eviocgbit(kind, size):
    return 2 << 30 | size << 16 | ord("E") << 8 | 0x20 + kind


class Touch(NamedTuple):
    t_ns: int
    x: int | None
    y: int | None
    major: int | None  # contact size, where the screen reports it


class TouchParser:
    """Finds the touch-downs in the kernel's raw input events, by the event's own time."""

    def __init__(self, multitouch):
        self.mt = multitouch
        self.buffer = b""
        self.last = {}  # the kernel repeats no value that has not changed
        self.down_ns = None
        self.touches = []
        self.dropped = 0

    def feed(self, data):
        self.buffer += data
        whole = len(self.buffer) // EVENT.size * EVENT.size
        for sec, usec, kind, code, value in EVENT.iter_unpack(self.buffer[:whole]):
            if kind == EV_ABS:
                self.last[code] = value
            if (self.mt and kind == EV_ABS and code == MT_ID and value >= 0
                    or not self.mt and kind == EV_KEY and code == BTN_TOUCH and value == 1):
                self.down_ns = sec * 10**9 + usec * 1000
            elif kind == EV_SYN and code == SYN_DROPPED:
                self.dropped += 1
                self.down_ns = None
            elif kind == EV_SYN and self.down_ns is not None:
                x, y = (MT_X, MT_Y) if self.mt else (ABS_X, ABS_Y)
                self.touches.append(Touch(self.down_ns, self.last.get(x), self.last.get(y), self.last.get(MT_MAJOR)))
                self.down_ns = None
        self.buffer = self.buffer[whole:]

    def take(self):
        out, self.touches = self.touches, []
        return out


class TouchSource:
    def __init__(self, read, multitouch, name):
        self.read, self.name = read, name
        self.kind = "mt" if multitouch else "st"
        self.parser = TouchParser(multitouch)

    def take(self):
        self.parser.feed(self.read())
        return self.parser.take()


def open_touch(path):
    """The touchscreen, with its events stamped on CLOCK_MONOTONIC, which is Python's too."""
    found = []
    for p in [path] if path else sorted(glob.glob("/dev/input/event*")):
        try:
            fd = os.open(p, os.O_RDONLY | os.O_NONBLOCK)
        except PermissionError:
            sys.exit(f"cannot read {p}: add yourself to the group 'input' and log in again")
        name = fcntl.ioctl(fd, eviocgname(256), bytes(256)).split(b"\0")[0].decode(errors="replace")
        keys = fcntl.ioctl(fd, eviocgbit(EV_KEY, 96), bytes(96))
        axes = fcntl.ioctl(fd, eviocgbit(EV_ABS, 8), bytes(8))
        if path or keys[BTN_TOUCH // 8] >> BTN_TOUCH % 8 & 1:
            found.append((fd, p, name, bool(axes[MT_ID // 8] >> MT_ID % 8 & 1)))
        else:
            os.close(fd)
    if len(found) != 1:
        listed = "".join(f"\n  {p}  {name}" for _, p, name, _ in found)
        sys.exit(f"found {len(found)} touchscreens, need one: choose it with --touch{listed}")
    fd, p, name, multitouch = found[0]
    fcntl.ioctl(fd, EVIOCSCLOCKID, struct.pack("i", time.CLOCK_MONOTONIC))

    def read():
        data = b""
        while True:
            try:
                data += os.read(fd, EVENT.size * 256)
            except BlockingIOError:
                return data

    read()
    return TouchSource(read, multitouch, f"{name} ({p})")


def open_pico(path):
    import serial

    ports = [path] if path else glob.glob("/dev/serial/by-id/usb-Raspberry_Pi_Pico*")
    if len(ports) != 1:
        sys.exit(f"found {len(ports)} Picos, need one: choose it with --port")
    port = serial.Serial(ports[0], 115200, timeout=2)
    time.sleep(0.2)
    port.reset_input_buffer()
    return port


def ask(port, line, expect):
    port.write(line.encode() + b"\n")
    reply = port.readline().decode(errors="replace").strip()
    if not reply:
        sys.exit(f"the Pico did not answer {line!r}")
    if not reply.startswith(expect + " "):
        sys.exit(f"the Pico answered {line!r} with {reply!r}")
    return reply[len(expect) + 1:]


def record(root, port, touch, clock, *, taps, kind, threshold, blank_us, waves, period_s, note=""):
    """Run the taps and write the run's folder, which it returns. `touch` is None for a dry run."""
    firmware = ask(port, "V", "v")
    if firmware != FIRMWARE:
        sys.exit(f"the Pico's firmware is {firmware!r}, not {FIRMWARE!r}: load it again")
    out = pathlib.Path(root) / f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{kind}"
    out.mkdir(parents=True)
    info = dict(kind=kind, taps_asked=taps, threshold=threshold, blank_us=blank_us, period_s=period_s, note=note,
                firmware=firmware, touch_device=touch and touch.name, touch_kind=touch and touch.kind,
                kernel=platform.release(), python=platform.python_version())
    stray = done = pings = 0
    complete = False
    with (out / "pings.csv").open("w", newline="") as pf, (out / "taps.csv").open("w", newline="") as tf, \
            (out / "waves.csv").open("w", newline="") as wf:
        ping_out, tap_out, wave_out = csv.writer(pf), csv.writer(tf), csv.writer(wf)
        ping_out.writerow(["n", "t_send_host_ns", "t_pico_us", "t_recv_host_ns"])
        tap_out.writerow(["n", "t_fire_pico_us", "t_impact_pico_us", "t_touch_host_ns", "touch_kind", "x", "y",
                          "major", "touch_downs", "baseline", "peak", "max_gap_us"])
        wave_out.writerow(["n"] + [f"{i / 10:g}ms" for i in range(1000)])

        def ping():
            nonlocal pings
            for _ in range(PINGS):
                pings += 1
                sent = clock.monotonic_ns()
                pico = ask(port, f"P{pings}", f"p{pings}")
                ping_out.writerow([pings, sent, pico, clock.monotonic_ns()])

        try:
            for n in range(1, taps + 1):
                start = clock.monotonic_ns()
                ping()
                if touch:
                    stray += len(touch.take())
                sent = clock.monotonic_ns()
                fire, impact, baseline, peak, gap = ask(port, f"T{n} {threshold} {blank_us}", f"t{n}").split()
                clock.sleep(0.4)  # far longer than any touch takes to arrive
                downs = touch.take() if touch else []
                stray += sum(d.t_ns < sent for d in downs)
                downs = [d for d in downs if d.t_ns >= sent]
                first = downs[0] if downs else Touch("", "", "", "")
                tap_out.writerow([n, fire, impact, first.t_ns, info["touch_kind"] or "", first.x, first.y,
                                  first.major, len(downs), baseline, peak, gap])
                if n <= waves:
                    wave_out.writerow([n] + ask(port, "W", f"w{n}").split())
                for f in (pf, tf, wf):
                    f.flush()
                done = n
                if n % 25 == 0 or n == taps:
                    print(f"{n} of {taps} taps", flush=True)
                clock.sleep(max(0, period_s - (clock.monotonic_ns() - start) / 1e9))
            ping()
            complete = True
        except KeyboardInterrupt:
            print(f"stopped after {done} taps", file=sys.stderr)
        finally:
            info.update(taps_done=done, complete=complete, stray_touches=stray,
                        events_dropped=touch.parser.dropped if touch else 0)
            (out / "run.json").write_text(json.dumps(info, indent=2) + "\n")
    with (out / "SHA256SUMS").open("w") as f:
        for name in ("pings.csv", "run.json", "taps.csv", "waves.csv"):
            f.write(f"{hashlib.sha256((out / name).read_bytes()).hexdigest()}  {name}\n")
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--kind", required=True, choices=TAPS)
    p.add_argument("--taps", type=int, help="default: 500, 100 lifted, 5 dry")
    p.add_argument("--threshold", type=int, default=200, help="piezo swing that counts as the impact, 1 to 2048")
    p.add_argument("--blank-us", type=int, default=1000, help="ignore the coil's click for this long")
    p.add_argument("--waves", type=int, default=20, help="keep the piezo's waveform for the first N taps")
    p.add_argument("--port", help="the Pico's serial port")
    p.add_argument("--touch", help="the touchscreen's /dev/input/event*")
    p.add_argument("--out", default=pathlib.Path(__file__).parent / "results/touch")
    p.add_argument("--note", default="", help="kept with the run")
    a = p.parse_args()
    touch = None if a.kind == "dry" else open_touch(a.touch)
    if touch:
        print(f"touchscreen: {touch.name}, {'multi' if touch.kind == 'mt' else 'single'}-touch")
    out = record(a.out, open_pico(a.port), touch, time, taps=a.taps or TAPS[a.kind], kind=a.kind,
                 threshold=a.threshold, blank_us=a.blank_us, waves=a.waves, period_s=1.5, note=a.note)
    print(f"now run: python3 {pathlib.Path(__file__).with_name('analyse.py')} {out}")


if __name__ == "__main__":
    main()
