"""wl-xreward's fast pump as its page describes it (step10b/peer-xarcade.md, 2026-12-24): when its light goes dark and returns. For tests of
what the board makes of that light. Simulated from a table on paper; no such pump has been measured."""

import random

MS = 1000


class FastPump:
    """Step it once per tick with the board's dose line; it returns whether the light is on."""

    def __init__(self, seed=0, stall_at=(), now=0):
        self.r = random.Random(seed)
        self.stall_at = set(stall_at)           # of the doses, by their count: these never finish
        self.line = False
        self.queue = []                         # when each waiting command came
        self.given = []                         # when each dose was confirmed
        self.started = 0
        self.still_since = now - 1000 * MS      # the motor stands still
        self.since_still = 0                    # doses since it last did for 45 ms
        self.lit_until = None                   # the light a confirmed dose keeps
        self.dark_from = None
        self.decide = self.rise = None
        self.stalled_until = None
        self.lost = 0                           # commands refused or cancelled

    def _start(self, came, now):
        """A dose from standstill, or from a motor that is slowing down."""
        self.queue.pop(0)
        self.started += 1
        begin = came + self.r.randint(30, 50) * MS // 10
        if begin - self.still_since >= 45 * MS:
            self.since_still = 0
        ready = self.given[-1] + 22_500 if self.given else 0
        self.dark_from = max(begin, ready)
        full = self.dark_from + self.r.randint(690, 720) * MS // 10
        late = self.dark_from + self.r.randint(790, 840) * MS // 10
        if self.dark_from > begin:              # it still moved: less to speed up
            full = late = max(came + 77 * MS, self.dark_from + self.r.randint(460, 510) * MS // 10)
        self.decide, self.rise = full - 10 * MS, (full, late)
        self.still_since = None

    def _run_on(self, now):
        """The next dose follows without a stop."""
        self.queue.pop(0)
        self.started += 1
        self.dark_from = now + 22_500
        full = now + 60 * MS + self.r.randint(-10, 10) * MS // 10
        late = self.dark_from + self.r.randint(460, 510) * MS // 10
        self.decide, self.rise = full - 10 * MS, (full, late)

    def step(self, now, line):
        if line and not self.line:
            if self.stalled_until is not None:
                self.lost += 1
            else:
                self.queue.append(now)
        self.line = line
        if self.stalled_until is not None:
            if now < self.stalled_until:
                return False
            self.stalled_until, self.still_since = None, now
            self.dark_from = None
        if self.rise is not None:
            if self.started in self.stall_at and now >= self.dark_from:
                self.lost += len(self.queue)
                self.queue.clear()
                self.rise = self.decide = None
                self.stalled_until = now + 5000 * MS
                return False
            if self.decide is not None and now >= self.decide:
                rest = self.since_still + 1 == 16
                self.on = bool(self.queue) and not rest
                self.at, self.rest = self.rise[0 if self.on else 1], rest
                self.decide = None
            if self.decide is None and now >= self.at:
                self.given.append(now)
                self.since_still += 1
                self.rise = self.dark_from = None
                if self.on:
                    self._run_on(now)
                else:
                    self.still_since = now
                    if self.rest:
                        self.rest_until = now + 50 * MS
        elif self.queue:
            if self.since_still == 16 and now < self.rest_until:            # it rests, dark, and then starts
                if self.dark_from is None:
                    self.dark_from = max(now, self.given[-1] + 22_500)
            elif self.since_still == 16 and self.dark_from is not None:
                self.queue.pop(0)
                self.started += 1
                self.since_still = 0
                at = self.dark_from + self.r.randint(940, 990) * MS // 10
                self.decide, self.rise, self.still_since = at - 20 * MS, (at, at), None
            else:
                self._start(self.queue[0], now)
        return not (self.dark_from is not None and now >= self.dark_from)
