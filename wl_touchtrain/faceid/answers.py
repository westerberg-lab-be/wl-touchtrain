"""Who drank each reward: one answer apiece, by a deadline (design §4.3).

`Answers` is told of each reward and of what each camera frame showed at the spout, and returns the
answers that have fallen due. It reads no clock and does no I/O: `now` is an argument, on the same
clock as every `at` (the host's CLOCK_MONOTONIC, in nanoseconds).

A reward is (n, dose.at). It is judged on the looks from its dose to WINDOW_NS after its dose_end, or
to the next dose if that is sooner. `nobody` is said only when the spout was in view for all of that.

An answer never changes, so none is given until everything that bears on it is in: not while the host
is disconnected, since doses may have come that it could not send, nor in the first SETTLE_NS after
the window, when a dose that cuts it may still be on its way. On connecting, the host gives every
reward it has no answer for at once, so that none is judged before the next one is known.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from .feed import (
    Dose, DoseEnd, Drank, Unanswered, check_bool, check_confidence, check_ids, check_int, check_text,
)

# Placeholders until a camera and the animals are measured (design §7).
WINDOW_NS = 3_000_000_000           # judged after dose_end
NO_END_NS = 30_000_000_000          # a dose_end later than this, or missing, counts as this
ANSWER_NS = 2_000_000_000           # an answer is sent at most this long after its window,
DECIDE_NS = 1_700_000_000           # so it is decided by here, whatever the camera does,
SETTLE_NS = 500_000_000             # and not before here
STALE_NS = 2_000_000_000            # a longer gap between looks is a stopped camera
KEEP_LOOKS_NS = 600_000_000_000     # how far back a reward heard of late can still be judged


@dataclass(frozen=True, slots=True)
class Look:
    """What one frame showed at the spout. `drinkers` are recognized animals, `confidence` the
    lowest of theirs; `unsure` is a drinker, or perhaps one, that could not be told."""

    at: int
    run: str
    frame: int
    spout_seen: bool
    drinkers: tuple[str, ...] = ()
    unknown_drinker: bool = False
    unsure: bool = False
    confidence: float | None = None

    def __post_init__(self) -> None:
        """Refuse here what `feed.encode` would refuse in the answer made from it."""
        check_int(self.at, "at")
        check_text(self.run, "run")
        check_int(self.frame, "frame")
        check_ids(self.drinkers, "drinkers")
        for name in ("spout_seen", "unknown_drinker", "unsure"):
            check_bool(getattr(self, name), name)
        if self.drinkers or self.confidence is not None:
            check_confidence(self.confidence)


class _Reward:
    __slots__ = ("dose", "end_at", "next_at", "answer")

    def __init__(self, dose: Dose) -> None:
        self.dose = dose
        self.end_at: int | None = None      # its dose_end's
        self.next_at: int | None = None     # the next dose's
        self.answer: Drank | None = None

    def window(self) -> tuple[int, bool]:
        """When judging ends, and whether the next dose cut it short."""
        latest = self.dose.at + NO_END_NS
        end = (latest if self.end_at is None else min(self.end_at, latest)) + WINDOW_NS
        if self.next_at is not None and self.next_at < end:
            return self.next_at, True
        return end, False


class Answers:
    def __init__(self, started_at: int, judges_drinking: bool) -> None:
        self._since = started_at            # there is a record of looks from here on
        self._judges = judges_drinking
        self._session: str | None = None
        self._animals: frozenset[str] | None = None     # the session's; None is any
        self._rewards: dict[tuple[int, int], _Reward] = {}
        self._open: list[_Reward] = []      # unanswered, in order of dose.at
        self._looks: list[Look] = []
        self._connected = False

    def connect(self, now: int, session: str, animals: Collection[str] | None = None,
                unanswered: Collection[Unanswered] = ()) -> list[Drank]:
        """The host said hello. A new session forgets every reward; the same one, after a reconnect,
        forgets none. `unanswered` is every reward the host has no answer for: those already judged
        get the same answer again. A drinker not among `animals` is judged as an unknown one."""
        self._animals = None if animals is None else frozenset(animals)
        if session != self._session:
            self._session = session
            self._rewards.clear()
            self._open.clear()
        self._connected = True
        again = []
        for u in sorted(unanswered, key=lambda u: u.at):
            reward = self._rewards.get((u.n, u.at)) or self._add(Dose(u.n, u.at))
            if reward.end_at is None:
                reward.end_at = u.end_at
            if reward.answer is not None:
                again.append(reward.answer)
        return again + self.tick(now)

    def disconnect(self) -> None:
        """Nothing is judged until the host is back to say what it could not send."""
        self._connected = False

    def dose(self, d: Dose, now: int) -> list[Drank]:
        known = self._rewards.get((d.n, d.at))
        if known is not None and known.answer is not None:
            return [known.answer]
        if known is None:
            self._add(d)
        return self.tick(now)

    def _add(self, d: Dose) -> _Reward:
        reward = _Reward(d)
        later = [r.dose.at for r in self._rewards.values() if r.dose.at > d.at]
        reward.next_at = min(later, default=None)
        for other in self._open:
            if other.dose.at < d.at and (other.next_at is None or d.at < other.next_at):
                other.next_at = d.at
        self._rewards[(d.n, d.at)] = reward
        self._open.append(reward)
        self._open.sort(key=lambda r: r.dose.at)
        return reward

    def dose_end(self, e: DoseEnd, now: int) -> list[Drank]:
        """Ends the newest dose numbered `e.n`. The first end stands; one that fits no dose, or
        comes before its dose, changes nothing."""
        reward = max((r for r in self._rewards.values() if r.dose.n == e.n),
                     key=lambda r: r.dose.at, default=None)
        if reward is not None and reward.end_at is None and e.at >= reward.dose.at:
            reward.end_at = e.at
        return self.tick(now)

    def look(self, look: Look, now: int) -> list[Drank]:
        if self._looks and look.at <= self._looks[-1].at:
            return self.tick(now)           # not newer than the last: it shows nothing more
        self._looks.append(look)
        if self._looks[0].at < look.at - 2 * KEEP_LOOKS_NS:     # trimmed in blocks, not each time
            self._since = max(self._since, look.at - KEEP_LOOKS_NS)
            self._looks = [k for k in self._looks if k.at >= self._since]
        return self.tick(now)

    def tick(self, now: int) -> list[Drank]:
        """The answers due by `now`, oldest reward first."""
        if not self._connected:
            return []
        due = []
        for reward in list(self._open):
            answer = self._judge(reward, now)
            if answer is not None:
                reward.answer = answer
                self._open.remove(reward)
                due.append(answer)
        return due

    def _judge(self, r: _Reward, now: int) -> Drank | None:
        """The reward's answer, or None while it is too early to give one."""
        if not self._judges:
            ended = r.end_at is not None or now >= r.dose.at + NO_END_NS
            return self._cannot(r, "judge_off") if ended else None
        if r.dose.at < self._since:
            return self._cannot(r, "restarted")
        end, cut_short = r.window()
        looked_past = bool(self._looks) and self._looks[-1].at > end
        if now < end + (SETTLE_NS if looked_past else DECIDE_NS):
            return None

        looks = [k for k in self._looks if r.dose.at <= k.at <= end]
        drinkers = {a for k in looks for a in k.drinkers}
        ours = drinkers if self._animals is None else drinkers & self._animals
        named = tuple(sorted(ours))
        stranger = drinkers != ours or any(k.unknown_drinker for k in looks)
        unsure = any(k.unsure for k in looks)
        if len(named) + stranger >= 2:
            return self._cannot(r, "several", looks, named, stranger or unsure)
        if unsure:
            return self._cannot(r, "unsure", looks, named, True)
        if named:
            confidence = max(k.confidence for k in looks if k.drinkers)
            return Drank(r.dose.n, r.dose.at, "animal", named[0], named, False, confidence, None,
                         *_frames(looks))
        if stranger:
            return self._cannot(r, "not_enrolled", looks, (), True)
        times = [r.dose.at, *(k.at for k in looks), end]
        if any(b - a > STALE_NS for a, b in zip(times, times[1:])):
            return self._cannot(r, "camera_stopped", looks)
        if not all(k.spout_seen for k in looks):
            return self._cannot(r, "view_blocked", looks)
        if cut_short:
            return self._cannot(r, "cut_short", looks)
        return Drank(r.dose.n, r.dose.at, "nobody", None, (), False, None, None, *_frames(looks))

    @staticmethod
    def _cannot(r: _Reward, reason: str, looks: Sequence[Look] = (), animals: tuple[str, ...] = (),
                unknown_drinker: bool = False) -> Drank:
        return Drank(r.dose.n, r.dose.at, "not_judged", None, animals, unknown_drinker, None,
                     reason, *_frames(looks))


def _frames(looks: Sequence[Look]) -> tuple[str | None, tuple[int, int] | None]:
    """The last run among the looks, and its first and last frame."""
    if not looks:
        return None, None
    run = looks[-1].run
    frames = [k.frame for k in looks if k.run == run]
    return run, (frames[0], frames[-1])
