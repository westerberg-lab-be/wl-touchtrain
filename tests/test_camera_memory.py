"""Memory does not grow with time. In two halves, because who drank keeps what the spout showed for up to 20 minutes on purpose: the
service runs a day and a half in seconds, by a clock of the test's, and the camera, its ring and the disk run alone and fast."""

import json
import os
import subprocess
import time

import pytest

from test_camera_log import start
from test_camera_service import Cpp
from test_identity_service import Host, Pushed, path  # noqa: F401
from wl_xarcade.faceid.feed import Dose, DoseEnd, Drank

S = 1_000_000_000
pytestmark = pytest.mark.skipif("SANITIZE" in os.environ.get("KIOSK_CAMERA_CMAKE", ""),
                                reason="a sanitizer keeps freed memory on purpose, and finds leaks by itself")


def rss_kb(pid):
    if os.path.exists("/proc/self/statm"):      # Linux; the test's container has no ps
        with open(f"/proc/{pid}/statm") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") // 1024
    return int(subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True).stdout)


def test_a_day_and_a_half_of_the_service(path):  # noqa: F811
    source, clock = Pushed(), [S]
    source.frames = lambda: iter(())            # the frames are told directly, below
    service = Cpp(source, path, clock=lambda: clock[0])
    service._feed = lambda: None
    service.start()
    host = Host(path)
    sizes = {}
    for k in range(1, 220_011):                 # one frame a second
        clock[0] = k * S
        service._tell({"reading": {"seen": "nobody", "animal": None, "confidence": None, "at": k * S, "run": "r1", "frame": k, "animals": []},
                       "look": {"at": k * S, "run": "r1", "frame": k, "spout_seen": True, "drinkers": ["m07"], "unknown_drinker": False,
                                "unsure": False, "confidence": 0.9},
                       "jpeg": None, "now": k * S})
        if k % 1000 == 0:                       # and a reward now and then, whose answer shows it has kept up
            host.send(Dose(k, k * S), DoseEnd(k, k * S, "yes"))
            time.sleep(0.01)
        if k % 1000 == 5:
            if k > 1000:
                assert host.next(Drank).n == k - 5
            if k in (120_005, 220_005):
                sizes[k] = rss_kb(service._run.pid)
    host.close()
    service.stop()
    # Measured 2026-12-24 over 560,000 frames: it settles over the first 60,000, on a busy computer sometimes later (so it is measured from 120,000). Then it grows by 0.4 KB a
    # reward, whose answer it keeps for the session, and by 0.1 bytes a frame at most. This limit is 2 bytes a frame.
    assert sizes[220_005] < sizes[120_005] + 200, sizes


def test_the_camera_its_ring_and_the_disk(tmp_path):
    keep = {"quality": 90, "training": True, "training_per_s": 100.0, "reward_per_s": 5.0, "unsure_per_s": 0.1, "before_s": 0.5, "after_s": 1.0,
            "min_free_gb": 0.001, "most_waiting": 5}
    run = start(tmp_path, rate_hz=2000.0, exposure_ms=0.2, ring_s=1.0, seconds=14, keep=keep, offer=["training"])
    sizes = {}
    for line in run.stdout:
        frame = json.loads(line)["frame"]
        for mark in (4_000, 20_000):
            if frame >= mark and mark not in sizes:
                sizes[mark] = rss_kb(run.pid)
    run.communicate()
    # What waits while the disk flushes takes room, by the disk's speed: with a flush that takes no time it is flat over 100,000
    # (measured 2026-12-23). A log line or a kept picture that stayed would be 2 MB or more here.
    assert sizes[20_000] < sizes[4_000] + 1500, sizes
