"""Judge the fast pump on the bench (docs/bench-day.md, step 13a), from what the recorder saw and what the board said.

    python -m wl_xarcade.pump_check SERIES SEGMENT [SEGMENT ...] --preset NAME --out REPORT
                                    [--pump-given N] [--weighings CSV] [--density G_PER_ML]

SERIES is the file of `bench series`: every reward's result. The SEGMENTs are the recorder's files of the same time, all of one run of it,
with nothing on the pump's line but that series. --pump-given is how much the pump's own total of given doses rose. The CSV has the columns
doses, rewards, grams: so many rewards of so many doses weighed so much.

It takes every dark and light of the pump's from the recorder's edges, with the limit that the board held each one to: the board's own rule
(bridge/policy.py) decides what is a dose. It never says that the whole step has passed: what it did not see is listed as open.

It ends with 0 if nothing was wrong, 1 if something was, and 2 if the files can't be judged.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

from .bridge import policy
from .bridge.witness import DARK_MAX_US, LIT_US, LONG_LIT_US, Edge, minimum_dark

NEED = {1: 20, 2: 20, 3: 20, 15: 20, 17: 20, 40: 20, 137: 5}       # rewards of each size
WEIGHED = (1, 2, 3, 15, 137)
MARGIN_US = 3_000                       # every time has to be so far inside its limit
PULSE_OFF_US = 1_000                    # a pulse's length and the pause after it: the recorder's own lateness is not measured yet
PRESET = "q250"                         # the only one that the board's rule fits (docs/wl-xcon-interface-note.md, section 4)
HEALTHY_DARK_US = 120_000               # wl-xreward: a healthy pump is never dark for longer, and a fault is 3.4 s or more
PAPER_OFF_US = 1_000                    # how far a time may lie outside what was calculated before somebody has to look
CLOCKS_APART, SAME_RUN_US = 200e-6, 1_000       # the board's clock against the recorder's, and the recorder's lateness
REWARD_ML, MINUTE_ML = 10.0, 20.0
DOSE_ML = 0.065                         # what the pump is built for; a third more or less is taken for a mistake in the CSV
OFF_THE_LINE = 0.10                     # a weighing further from the fit than this is looked at again
GENERATOR = ("The times that only a signal generator can cause (step 13a, 1b): a second dose whose command came late, and how long the motor must "
             "stand for its 16 doses to begin again. And the dark after a missing dose.")


class Unusable(Exception):
    """These files can't be judged."""


@dataclass
class Row:
    """One kind of time."""
    what: str
    n: int = 0
    least_us: int = 0
    most_us: int = 0
    room_us: int | None = None          # to the nearest limit, at its smallest. None: it has no limit
    limit: str = ""
    paper: tuple[float, float] = (0, 0)     # what wl-xreward calculated, ms (docs/bench-day.md, step 13a)

    def add(self, us: int, room: int | None = None) -> None:
        self.least_us, self.most_us = (us, us) if not self.n else (min(self.least_us, us), max(self.most_us, us))
        self.n += 1
        if room is not None:
            self.room_us = room if self.room_us is None else min(self.room_us, room)

    @property
    def least(self) -> float:
        return self.least_us / 1000

    @property
    def most(self) -> float:
        return self.most_us / 1000


@dataclass
class Check:
    rewards: list[dict]
    rows: list[Row]
    problems: list[str] = field(default_factory=list)
    open: list[str] = field(default_factory=list)
    weighing: Weighing | None = None


def read_segments(paths: list[Path]) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """The edges of the board's dose line and of the pump's light, as (time in us, level), each in the order of time."""
    lines: dict[str, list[tuple[int, int]]] = {"rwd_cmd": [], "rwd_dlvr": []}
    runs, numbers = set(), []
    for path in paths:
        with path.open(encoding="utf-8") as f:
            try:
                head = json.loads(f.readline())
                pins, version = head["gpio_map"], head["schema_version"]
            except (ValueError, KeyError, TypeError) as e:
                raise Unusable(f"{path.name} doesn't begin as a recorder's file: {e!r}") from None
            if version != 1:
                raise Unusable(f"{path.name} has format {version}, and this program knows 1")
            runs.add(head.get("process_uuid"))
            if len(runs) > 1:
                raise Unusable("the files are of two runs of the recorder, whose times can't be compared")
            numbers.append(head.get("segment_index", len(numbers)))
            for name in lines:
                if name not in pins:
                    raise Unusable(f"{path.name} has no line {name}")
            of = {pins[name]: edges for name, edges in lines.items()}
            for line in f:
                if not line.endswith("\n"):         # cut off while it was written
                    break
                kind, *rest = line.strip().split(",")
                try:
                    if kind == "E":
                        at, pin, level = map(int, rest)
                        if pin in of:
                            of[pin].append((at, level))
                    lost = kind == "L" and rest[1] == "E" and (not rest[2] or int(rest[2]) in of)
                except (ValueError, IndexError):
                    raise Unusable(f"{path.name}: the line {line.strip()!r} can't be read") from None
                if lost:
                    raise Unusable(f"{path.name}: the recorder lost edges at {rest[0]} us, so a time or a count could be wrong. Record again")
    if missing := set(range(min(numbers), max(numbers))) - set(numbers):
        raise Unusable(f"segment {min(missing)} is not among the files")
    for name, edges in lines.items():
        edges.sort()
        if any(a[1] == b[1] for a, b in zip(edges, edges[1:])):
            raise Unusable(f"{name} has two edges the same way in a row, so one between them is missing")
    return lines["rwd_cmd"], lines["rwd_dlvr"]


def _rises(light: list[tuple[int, int]]) -> tuple[list[Edge], list[int]]:
    """As the board's bridge/witness.py makes them: each certain return of the light with the dark before it, and when a light was too short.
    The recorder's line is high while it is dark."""
    out, short, dark_from, returned = [], [], None, None
    for i, (at, dark) in enumerate(light):
        if dark:
            if dark_from is None:
                dark_from = at
        elif i + 1 < len(light) and light[i + 1][0] - at < LIT_US:
            short.append(at)
        else:
            if dark_from is not None:
                out.append(Edge("rise", at - dark_from, dark_from - returned if returned is not None else 10 ** 9, dark_from, at))
            dark_from, returned = None, at
    return out, short


def check(series: Path, segments: list[Path], *, need: dict[int, int] = NEED, pump_given: int | None = None) -> Check:
    try:
        results = [json.loads(line) for line in series.read_text().splitlines() if line]
    except ValueError:
        raise Unusable(f"{series.name} is cut off, or is no file of `bench series`") from None
    if not results:
        raise Unusable(f"{series.name} has no result")
    line, light = read_segments(segments)
    row = {what: Row(what, limit=limit, paper=paper) for what, limit, paper in (
        ("Dark, a single dose", "60 to 300", (79, 84)), ("Dark, the first of a run", "60 to 300", (69, 72)), ("Dark, a middle dose", "30 to 300", (36, 51)),
        ("Dark, the last of a run, or the last before a rest", "30 to 300", (46, 51)), ("Dark, the first after the rest", "70 to 300", (94, 117)),
        ("Light between two doses of a run", "18, and 30 unless the dark after it is long enough for that", (22.4, 22.6)),
        ("From the pulse to the dark, motor at rest", "", (3, 5)))}
    c = Check(results, list(row.values()))
    say = c.problems.append

    asked = Counter(r["asked"] for r in results)
    c.problems += [f"{asked[k]} rewards of {k}, and {n} are asked for" for k, n in need.items() if asked[k] < n]
    for r in results:
        if r["end"] != "DONE":
            say(f"reward {r['reward']} ended {r['end']}: asked {r['asked']}, sent {r['sent']}, confirmed {r['confirmed']}")
        for odd in ("odd_darks", "odd_lights"):
            if r[odd]:
                say(f"reward {r['reward']}: {r[odd]} {odd.replace('_', ' ')}")
    if len({(r["boot"], r["fw"]) for r in results}) > 1:
        say("the board restarted, or got another firmware, during the series")

    confirmed = sum(r["confirmed"] for r in results)
    if pump_given is None:
        c.open.append("The pump's own total of given doses: read it on its status line before and after a series (step 13a, 2).")
    elif pump_given != confirmed:
        say(f"the pump says it gave {pump_given} doses, and the board confirmed {confirmed}")

    pulses = [at for at, level in line if level]
    for (at, level), (end, _) in zip(line, line[1:]):
        if level and abs(end - at - policy.DOSE_HIGH_US) > PULSE_OFF_US:
            say(f"a pulse of {(end - at) / 1000:.1f} ms at {at} us, and the board makes them 10 ms")
        if not level and end - at < policy.DOSE_LOW_MIN_US - PULSE_OFF_US:
            say(f"only {(end - at) / 1000:.1f} ms between two pulses at {at} us, and the board leaves 50 ms")
    if len(pulses) != sum(r["sent"] for r in results):
        say(f"the recorder saw {len(pulses)} pulses, and the board says it sent {sum(r['sent'] for r in results)}. The times were not judged")
        return c

    # Two runs of the same plan have the same counts. Their rewards don't begin equally far apart.
    began, n = [], 0
    for r in results:
        if r["sent"]:
            began.append((r["reward"], r["first_sent_us"], pulses[n]))
        n += r["sent"]
    for (_, was, saw), (reward, board, recorder) in zip(began, began[1:]):
        if abs((board - was) - (recorder - saw)) > SAME_RUN_US + CLOCKS_APART * abs(recorder - saw):
            raise Unusable(f"{series.name} and the recording are not of the same run: reward {reward} began {(board - was) / 1000:.1f} ms after the one before "
                           f"it by the board, and {(recorder - saw) / 1000:.1f} ms by the recorder")

    # The board's rule, on the recorder's edges.
    whose = [i for i, r in enumerate(results) for _ in range(r["sent"])]
    rises, short = _rises(light)
    order = sorted([(at, 0, n) for n, at in enumerate(pulses)] + [(e.rise_us + LIT_US, 1, n) for n, e in enumerate(rises)])
    b = SimpleNamespace(sends=(), rest=1)
    turned, reward, doses, strange = None, None, Counter(), Counter()
    for at, is_rise, n in order:
        if not is_rise:
            if whose[n] != reward:
                reward, b.sends = whose[n], ()
            if not b.sends:
                b.rest = policy.rest_counts(b.rest, policy.STILL_SURE_US if turned is None else at - turned)
            b.sends += (at,)
            continue
        e = rises[n]
        if not policy._is_dose(b, e):
            strange[reward] += reward is not None           # before the first pulse it may do as it likes
            continue
        k, i = results[reward]["asked"], doses[reward] + 1
        after_rest = policy.rest_due(b.rest)
        room = min(e.dark_us - minimum_dark(e.lit_before_us, sent_after_rise=b.sends[0] > e.dark_from_us - e.lit_before_us, after_rest=after_rest),
                   DARK_MAX_US - e.dark_us)
        if i == 1:
            row["From the pulse to the dark, motor at rest"].add(e.dark_from_us - b.sends[0])
        else:
            room_lit = e.lit_before_us - LIT_US
            if e.dark_us < minimum_dark(e.lit_before_us + MARGIN_US, sent_after_rise=False, after_rest=after_rest):     # a little more light, and no dose
                room_lit = min(room_lit, LONG_LIT_US - e.lit_before_us)
            row["Light between two doses of a run"].add(e.lit_before_us, room_lit)
        b.sends, b.rest, turned, doses[reward] = b.sends[1:], policy.after_dose(b.rest), e.rise_us, i
        kind = ("the first after the rest" if after_rest else "a single dose" if k == 1 else "the first of a run" if i == 1
                else "the last of a run, or the last before a rest" if i == k or policy.rest_due(b.rest) else "a middle dose")
        row["Dark, " + kind].add(e.dark_us, room)

    for i, r in enumerate(results):
        if doses[i] != r["confirmed"]:
            say(f"reward {r['reward']}: the board confirmed {r['confirmed']} doses, and its own rule on the recording gives {doses[i]}")
        if strange[i]:
            say(f"during or after reward {r['reward']}: {strange[i]} darks on the recording are no doses")
    if light and light[-1][1]:
        say(f"the pump's light is still dark at the end of the recording, since {light[-1][0]} us")
    if short:
        say(f"the light came on for less than 18 ms {len(short)} times, first at {short[0]} us")
    for w in c.rows:
        if not w.n:
            say(f"{w.what}: none was seen")
        elif w.room_us is not None and w.room_us < MARGIN_US:
            say(f"{w.what}: {w.least:.1f} to {w.most:.1f} ms, less than 3 ms from its limit ({w.limit} ms)")
        if w.n and w.what.startswith("Dark") and w.most_us > HEALTHY_DARK_US:
            say(f"{w.what}: up to {w.most:.1f} ms, and a healthy pump is never dark for more than 120 ms. Look at the fibre or the receiver, and ask wl-xreward")
        elif w.n and not w.paper[0] - PAPER_OFF_US / 1000 <= w.least <= w.most <= w.paper[1] + PAPER_OFF_US / 1000:
            c.open.append(f"{w.what}: {w.least:.1f} to {w.most:.1f} ms, and {w.paper[0]:g} to {w.paper[1]:g} was calculated on paper. wl-xreward has to explain it.")
    return c


@dataclass
class Weighing:
    """volume = a + b x doses, in mL."""
    a: float
    b: float
    rows: list[tuple[int, int, float]]
    problems: list[str]
    doubt: tuple[float, float, float]           # the fit's variances: of a, of b, and what they share
    largest: float = 0.0                        # one reward of the most doses, by its own weighings alone, at most

    def reward(self, k: int) -> float:
        return self.a + self.b * k

    def most(self, k: int) -> float:
        """With three standard errors of the fit added."""
        va, vb, both = self.doubt
        return self.reward(k) + 3 * max(va + 2 * k * both + k * k * vb, 0) ** 0.5

    @property
    def most_b(self) -> float:
        return self.b + 3 * self.doubt[1] ** 0.5

    @property
    def most_reward(self) -> float:
        return max(self.most(policy.MOST_DOSES), self.largest)

    @property
    def most_minute(self) -> float:
        """In large rewards."""
        return policy.MOST_A_MINUTE * max(self.most_b, self.most_reward / policy.MOST_DOSES)


def weigh(path: Path, density: float = 1.0) -> Weighing:
    with path.open(newline="") as f:
        try:
            rows = [(int(r["doses"]), int(r["rewards"]), float(r["grams"])) for r in csv.DictReader(f)]
        except (KeyError, TypeError, ValueError) as e:
            raise Unusable(f"{path.name} needs the columns doses, rewards and grams, with numbers: {e!r}") from None
    if len({k for k, _, _ in rows}) < 2 or len(rows) < 3 or any(k < 1 or n < 1 or not 0 < g < math.inf for k, n, g in rows):
        raise Unusable(f"{path.name} needs three weighings or more, of at least two sizes, all above 0")
    ml = [(k, n, g / density / n) for k, n, g in rows]          # one reward; it weighs in the fit by how many were taken
    sw = sum(n for _, n, _ in ml)
    mk, my = sum(n * k for k, n, _ in ml) / sw, sum(n * y for _, n, y in ml) / sw
    spread = sum(n * (k - mk) ** 2 for k, n, _ in ml)
    b = sum(n * (k - mk) * (y - my) for k, n, y in ml) / spread
    a = my - b * mk
    var = sum(n * (y - a - b * k) ** 2 for k, n, y in ml) / (len(ml) - 2)
    w = Weighing(a, b, rows, [], (var * (1 / sw + mk * mk / spread), var / spread, -mk * var / spread))
    times = Counter(k for k, _, _ in rows)
    w.problems += [f"no weighing of {k} doses" if not times[k] else f"{k} doses were weighed {times[k]} times, and three are asked for"
                   for k in WEIGHED if times[k] < 3]
    if any(k == policy.MOST_DOSES and n > 1 for k, n, _ in rows):
        w.problems.append(f"rewards of {policy.MOST_DOSES} doses were weighed together: they are weighed one at a time, since a mean hides how much they differ")
    w.problems += [f"{n} rewards of {k} doses gave {y * n:.3f} mL, and the line gives {w.reward(k) * n:.3f}" for k, n, y in ml
                   if abs(y - w.reward(k)) > OFF_THE_LINE * abs(w.reward(k))]
    w.problems += [f"one weighing of {k} doses gave {y:.2f} mL a reward, and a reward has to stay under {REWARD_ML:g}" for k, n, y in ml if y >= REWARD_ML]
    if not DOSE_ML * 2 / 3 < b < DOSE_ML * 4 / 3:
        w.problems.append(f"a dose is {b:.4f} mL, and the pump is built for {DOSE_ML}: is grams the total of all the rewards on that line?")
    # The largest reward by itself too: its own mean and three times its own scatter, whatever the small ones say.
    largest = [(n, y) for k, n, y in ml if k == policy.MOST_DOSES]
    if len(largest) > 1:
        mean = sum(n * y for n, y in largest) / sum(n for n, _ in largest)
        w.largest = mean + 3 * (sum(n * (y - mean) ** 2 for n, y in largest) / (len(largest) - 1)) ** 0.5
    most, minute = w.most_reward, w.most_minute
    if most >= REWARD_ML:
        w.problems.append(f"{policy.MOST_DOSES} doses can be {most:.2f} mL, and a reward has to stay under {REWARD_ML:g}")
    if minute >= MINUTE_ML:
        w.problems.append(f"{policy.MOST_A_MINUTE} doses can be {minute:.2f} mL, and a minute has to stay under {MINUTE_ML:g}")
    return w


def report(c: Check, preset: str = "", segments: list[Path] = ()) -> str:
    problems = c.problems + (c.weighing.problems if c.weighing else [])
    still = c.open + [GENERATOR] + ([] if c.weighing else ["The weighing (step 13a, 6)."]) + [
        "A missing dose, lost pulses, stops, and resets with the pump armed (step 13a, 3 to 5 and 7)."]
    if c.weighing and (abs(c.weighing.reward(1) / DOSE_ML - 1) > 1 / 3 or c.weighing.most(1) * policy.MOST_A_MINUTE >= MINUTE_ML):
        still.append(f"By the weighing a single dose gives {c.weighing.reward(1):.3f} mL, and {policy.MOST_A_MINUTE} of them up to {c.weighing.most(1) * policy.MOST_A_MINUTE:.1f} mL "
                     f"(built for {DOSE_ML} mL a dose, and under {MINUTE_ML:g} mL a minute): for the lab owner to decide.")
    out = ["# The fast pump on the bench", "",
           f"Preset {preset or 'not given'}, firmware {c.rewards[0]['fw']}, {len(c.rewards)} rewards, {sum(r['confirmed'] for r in c.rewards)} doses confirmed."
           + (f" Recorder's files: {', '.join(p.name for p in segments)}." if segments else ""), "",
           f"**{len(problems)} problem{'s' * (len(problems) != 1)}.**" if problems else "**No problem in what was measured.**", *(f"- {p}" for p in problems), "",
           "**Still open. The step has not passed until these are done too:**", *(f"- {o}" for o in still), "",
           "| Time | Seen | Shortest, ms | Longest, ms | On paper, ms | Limit, ms | Least room, ms |", "|---|---|---|---|---|---|---|",
           *(f"| {w.what} | {w.n} | " + (f"{w.least:.1f} | {w.most:.1f}" if w.n else " | ") + f" | {w.paper[0]:g} to {w.paper[1]:g} | {w.limit} | {'' if w.room_us is None else f'{w.room_us / 1000:.1f}'} |"
             for w in c.rows), ""]
    if w := c.weighing:
        most, singles = policy.MOST_DOSES, w.most(1) * policy.MOST_A_MINUTE
        out += ["## The weighing", "", f"One reward of N doses gives {w.a:.4f} + {w.b:.5f} x N mL, from {len(w.rows)} weighings.", "",
                f"- {most} doses: {w.reward(most):.2f} mL, at most {w.most_reward:.2f} with the doubt of the line and the scatter of its own weighings.",
                f"- {policy.MOST_A_MINUTE} doses in a minute, in large rewards: at most {w.most_minute:.2f} mL.",
                f"- The same as single doses, if so many could be asked for: at most {singles:.2f} mL."
                + (" **Over 20 mL: for the lab owner to look at.**" if singles >= MINUTE_ML else ""),
                "- Raising the limits of 137 and 275 is the lab owner's decision.", ""]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parse = argparse.ArgumentParser(prog="pump_check", description=__doc__.split("\n\n")[0])
    parse.add_argument("series", type=Path)
    parse.add_argument("segments", type=Path, nargs="+")
    parse.add_argument("--preset", required=True, help="the pump's preset, from its status line")
    parse.add_argument("--out", type=Path, required=True, help="a new file for the report")
    parse.add_argument("--pump-given", type=int, help="how much the pump's own total of given doses rose")
    parse.add_argument("--weighings", type=Path, help="CSV: doses, rewards, grams")
    parse.add_argument("--density", type=float, default=1.0, help="of the liquid, in g/mL (default %(default)s, water)")
    a = parse.parse_args(argv)
    try:
        if a.out.exists():
            raise Unusable(f"{a.out} is there already")
        if a.preset != PRESET:
            raise Unusable(f"the board's rule fits the pump's preset {PRESET} only, not {a.preset}. Set the pump, and record again")
        if not 0.95 <= a.density <= 1.1:
            raise Unusable(f"a density of {a.density} g/mL is no drink's: water has 1.00 and juice about 1.05")
        c = check(a.series, a.segments, pump_given=a.pump_given)
        c.weighing = weigh(a.weighings, a.density) if a.weighings else None
    except (Unusable, OSError) as e:
        print(f"pump_check: {e}", file=sys.stderr)
        return 2
    text = report(c, a.preset, a.segments)
    a.out.write_text(text)
    print(text)
    return 1 if c.problems or c.weighing and c.weighing.problems else 0


if __name__ == "__main__":
    sys.exit(main())
