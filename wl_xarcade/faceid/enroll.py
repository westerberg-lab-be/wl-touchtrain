"""From pictures that staff named to the camera program's model folder (docs/superpowers/specs/2026-12-23-camera-program-design.md, §7).

    pip install -e '.[enroll]'
    python -m wl_xarcade.faceid.enroll join --pictures DIR --sessions SESSION... --networks DIR --longest-naming-min 30 --longest-trial-s 60
        --timezone Europe/Brussels --kiosk-faces PROGRAM WORK
    python -m wl_xarcade.faceid.enroll fit --name NAME WORK MODEL

`join` gives each kept picture the name staff had given in wl-xcon at its time, finds its face, and makes a sheet of each animal's faces in
WORK/sheets. Staff look at them and write the wrong ones in WORK/struck.txt. `fit` makes the model folder and its report. It sets no
threshold: the PI reads the report and sets that in wl-xcon.

WORK and MODEL hold pictures and animals' names: keep them out of any public repository.
"""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import html
import io
import json
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np

from .feed import FeedError, check_ids
from .model import NETWORKS, ModelError, load_model, write_model

S = 1_000_000_000
SLACK = 2 * S                   # how far the computer's two clocks may drift apart in a day
# Not measured: to be looked at again with the first real pictures.
FACE_LEAST, POINT_LEAST = 0.5, 0.3
NEAREST, AGREE = 5, 3
HELD_BACK = 3                   # every third day is for testing only
LEAST_IN_STEP = 30              # pictures behind each step from margin to confidence
THRESHOLDS = (0.5, 0.8, 0.9, 0.95, 0.99)
PLANNED = (300, 10)             # pictures and days for each animal
SIDE = 96                       # of a face on the sheet, in pixels


class Refused(Exception):
    """Something the person who runs it has to put right."""


# Who a picture shows ---------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Naming:
    """An animal staff named, from one time to another on the computer's running clock, in ns. `at`: when its row was written, in UTC."""
    animal: str
    begin: int
    end: int | None             # None: not known
    at: int
    since: int                  # the program had run since then, in UTC
    doubted: bool               # the camera saw another animal meanwhile


def namings(log: Path) -> list[Naming]:
    """A session's, from wl-xcon's record. Raises `Refused` for one that cannot be read safely."""
    out: list[Naming] = []
    holding: dict | None = None
    since, last, torn = None, None, False

    def close(end: int | None) -> None:
        nonlocal holding
        if holding is not None:
            out.append(Naming(**holding, end=end))
        holding = None

    lines = log.read_bytes().split(b"\n")
    for line in lines[:-1]:                 # what follows the last newline was cut off as it was written
        try:
            row = json.loads(line)
            kind, at = row["kind"], round(row["at"] * S)
        except (ValueError, KeyError, TypeError):
            torn = True                     # wl-xcon leaves one so where it was killed, and then a `restarted` row follows
            continue
        if kind in ("opened", "restarted"):
            close(None)
            since, last, torn = at, None, False
        if kind != "assertion":
            if torn:
                raise Refused("a row that cannot be read")
            continue
        if torn or since is None:
            raise Refused("a row that cannot be read" if torn else "no row for its opening")
        what, mono = row.get("what"), row.get("mono")
        if mono is not None:
            mono = round(mono * S)
            if last is not None and mono < last:
                raise Refused("its running clock went back with no restart")
            last = mono
        if what == "asserted":
            close(mono)
            if mono is None:
                raise Refused("a naming with no time")
            try:
                check_ids((row["animal"],), "animal")
            except (FeedError, KeyError) as e:
                raise Refused(f"a naming of no animal: {e}") from None
            holding = {"animal": row["animal"], "begin": mono, "at": at, "since": since, "doubted": False}
        elif what in ("assertion_ended", "enrolling_ended"):
            close(mono)
        elif what == "camera_disagrees" and holding is not None:
            holding["doubted"] = True
    if torn:
        raise Refused("a row that cannot be read")
    close(None)
    return out


@dataclass(frozen=True)
class Kept:
    path: Path
    boot: str
    mono: int
    utc: int
    size: tuple[int, int] | None    # of the camera's pictures, in its log


def kept_pictures(folder: Path) -> tuple[list[Kept], dict[str, int], list[str]]:
    """Every picture on the disk, once; when each start of the computer's running clock was 0, in UTC; and what was left out."""
    boot_of: dict[str, str] = {}
    size_of: dict[str, tuple[int, int] | None] = {}
    zero: dict[str, int] = {}
    was_set: dict[str, str] = {}
    for log in sorted(folder.glob("*/*T*Z-*.csv")):
        with log.open() as file:
            line = file.readline()
        try:
            start = json.loads(line.removeprefix("# "))["start"]
        except (ValueError, KeyError):
            continue                        # cut off in its first line: its pictures have no known start
        if start.get("format") not in (1, 2) or not start.get("boot_id"):
            raise Refused(f"{log}: not a log this tool can read")
        boot, at = start["boot_id"], start["utc_ns"] - start["mono_ns"]
        if abs(zero.setdefault(boot, at) - at) > SLACK:
            was_set.setdefault(boot, log.parent.name)       # its times cannot be matched to wl-xcon's
        boot_of[start["run"]] = boot
        size_of[start["run"]] = (start["width"], start["height"]) if "width" in start else None
    out: dict[Path, Kept] = {}
    for listed in sorted(folder.glob("*/kept.csv")):
        for row in csv.DictReader(io.StringIO(listed.read_bytes().rpartition(b"\n")[0].decode())):
            if None in row.values() or None in row or row["run"] not in boot_of or boot_of[row["run"]] in was_set:
                continue
            try:
                frame, mono, utc = int(row["frame"]), int(row["mono_ns"]), int(row["utc_ns"])
            except ValueError as e:
                raise Refused(f"{listed} is damaged: {e}") from None
            path = listed.parent / f"{row['run']}-{frame:08d}.jpg"
            if path.exists():
                out[path] = Kept(path, boot_of[row["run"]], mono, utc, size_of[row["run"]])
    return sorted(out.values(), key=lambda k: (k.utc, k.path)), zero, [f"left out: all pictures of a start of the computer, {day}: its clock was set meanwhile" for day in was_set.values()]


def boot_of_naming(n: Naming, zero: dict[str, int]) -> str | None:
    """A row is written after what it tells, so its boot is the last that had begun by then. Were that boot's pictures none, an earlier
    boot could be taken for it: `join` therefore uses no picture from before the program's own start."""
    begun = [(at, boot) for boot, at in zero.items() if at <= n.at - n.begin + SLACK]
    return max(begun)[1] if begun else None


def join(pictures: Path, sessions: Iterable[Path], networks: Path, work: Path, *, longest_min: float,
         longest_trial_s: float, timezone: str, faces: Callable[[Path, list[Path]], Iterable[dict]]) -> str:
    """Makes `work`, and returns what to tell the person who runs it. `faces(model folder, pictures)` is kiosk-faces."""
    if work.exists():
        raise Refused(f"{work} exists: name a new folder")
    try:
        there = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise Refused(f"{timezone} is not a time zone, such as Europe/Brussels") from None
    described = json.loads((networks / "networks.json").read_text())
    for w in NETWORKS:
        if hashlib.sha256((networks / described[w]["file"]).read_bytes()).hexdigest() != described[w]["sha256"]:
            raise Refused(f"{networks / described[w]['file']} is not the file that networks.json describes")
    kept, zero, told = kept_pictures(pictures)
    # wl-xcon takes a command between trials and gives it that time, so an animal may have left up to a trial before its naming ends.
    late, name_of, too_late = round(longest_trial_s * S), {}, set()
    for session in sessions:
        try:
            found = namings(session / "kiosk" / "session.jsonl")
        except (Refused, OSError) as e:
            told.append(f"left out: session {session.name}, {e}")
            continue
        for n in found:
            minutes = None if n.end is None else (n.end - n.begin) / S / 60
            boot = boot_of_naming(n, zero)
            if n.end is None:
                why = "it has no end"
            elif n.doubted:
                why = "the camera saw another animal meanwhile"
            elif minutes > longest_min:
                why = f"{minutes:.0f} min, longer than {longest_min:g} min"
            else:
                for k in kept:
                    if k.boot == boot and n.begin <= k.mono < n.end and k.utc >= n.since:
                        if k.mono >= n.end - late:
                            too_late.add(k.path)
                        elif name_of.setdefault(k.path, n.animal) != n.animal:
                            raise Refused(f"{k.path.name} was named twice, as {name_of[k.path]} and {n.animal}: is a session given twice, or from another kiosk?")
                continue
            told.append(f"left out: session {session.name}, a naming of {n.animal}: {why}")
    if not name_of:
        raise Refused("no picture was kept while an animal was named" + "".join(f"\n  {t}" for t in told))

    work.mkdir(parents=True)
    model = write_model(work / "networks", name="networks alone", networks={w: (networks / described[w]["file"], described[w]["size"]) for w in NETWORKS},
                        animals=[], known=[], face_least=FACE_LEAST, point_least=POINT_LEAST, unknown_beyond=0.0, nearest=NEAREST, sure=[], agree=AGREE)
    paths = [k.path for k in kept if k.path in name_of]
    day_of = {k.path: f"{datetime.fromtimestamp(k.utc / S, there):%Y-%m-%d}" for k in kept}
    out, without = [], Counter()
    size_of = {k.path: k.size for k in kept}
    for path, seen in zip(paths, faces(model.folder, paths), strict=True):
        if seen["path"] != str(path):
            raise Refused(f"kiosk-faces answered for {seen['path']}, not for {path}")
        if "error" not in seen and size_of[path] not in (None, (seen["width"], seen["height"])):
            without["kept at half size, with pictures.reward_half"] += 1
            continue
        if "error" in seen or len(seen["faces"]) != 1:
            without["unreadable" if "error" in seen else "with several faces" if seen["faces"] else "with no face"] += 1
            continue
        [face] = seen["faces"]
        if not abs(np.linalg.norm(np.array(face["vector"], dtype=float)) - 1) < 1e-4:
            without["with no proper vector"] += 1
            continue
        out.append({"number": len(out) + 1, "animal": name_of[path], "day": day_of[path], "path": str(path), "box": face["box"], "vector": face["vector"]})
    if not out:
        raise Refused(f"no picture has one face: {dict(without)}")
    (work / "faces.jsonl").write_text("".join(json.dumps(f) + "\n" for f in out))
    (work / "struck.txt").write_text("")
    write_sheets(out, work / "sheets")
    if too_late:
        told.append(f"left out: {len(too_late)} from the last {longest_trial_s:g} s of a naming, which is written late")
    told += [f"left out: {count} {what}" for what, count in sorted(without.items())]
    told += [f"{a}: {n} pictures, {len({f['day'] for f in out if f['animal'] == a})} days" for a, n in sorted(Counter(f["animal"] for f in out).items())]
    return "\n".join(told)


# Deciding, as the camera program does ----------------------------------------------------------------------------------------------

def nearest_means(vectors: np.ndarray, known: np.ndarray, which: np.ndarray, animals: int, nearest: int, allowed: np.ndarray | None = None) -> np.ndarray:
    """Each vector's distance to each animal: the mean of its nearest pictures. `allowed`: which known pictures each may be compared with."""
    far = 1 - vectors @ known.T
    if allowed is not None:
        far = np.where(allowed, far, np.inf)
    out = np.full((len(vectors), animals), np.inf)
    for a in range(animals):
        d = np.sort(far[:, which == a], axis=1)[:, :nearest]
        seen = np.isfinite(d)
        some = seen.any(1)
        out[some, a] = np.where(seen, d, 0)[some].sum(1) / seen[some].sum(1)
    return out


def first_two(distances: np.ndarray, unknown_beyond: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The nearest animal, its distance, and its margin over the second, or over the line where strangers begin."""
    who = distances.argmin(1)
    rows = np.arange(len(who))
    first = distances[rows, who]
    others = distances.copy()
    others[rows, who] = np.inf
    return who, first, np.minimum(others.min(1), unknown_beyond) - first


def decide(distances: np.ndarray, unknown_beyond: float, sure: Iterable[tuple[float, float]]) -> tuple[np.ndarray, np.ndarray]:
    """Who each picture shows, -1 for a stranger, and how sure that is. camera/src/judge.cpp does the same."""
    who, first, margin = first_two(distances, unknown_beyond)
    confidence = np.zeros(len(who))
    for least, value in sure:
        confidence[margin >= least] = value
    stranger = ~(first <= unknown_beyond)
    return np.where(stranger, -1, who), np.where(stranger, 0, confidence)


class Judged:
    """A model's own answers for vectors, one picture at a time (without the pictures in a row that the camera program waits for)."""

    def __init__(self, known: np.ndarray, which: np.ndarray, animals: int, nearest: int, unknown_beyond: float, sure) -> None:
        self._given = known, which, animals, nearest
        self._line, self._sure = unknown_beyond, tuple(sure)

    def __call__(self, vectors: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return decide(nearest_means(vectors, *self._given), self._line, self._sure)


# Fitting ---------------------------------------------------------------------------------------------------------------------------

def at_least(right: int, n: int) -> float:
    """The share that is right, at the low end of what so few pictures can show (Wilson's bound, 95%, one-sided)."""
    z = 1.645
    p = right / n
    return (p + z * z / (2 * n) - z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


def fit_line(own: np.ndarray, strangers: np.ndarray) -> float:
    """Where strangers begin: the distance at which the share of strangers taken for known, and of known animals taken for strangers, add
    up to least. In the middle, if a range does as well."""
    at = np.unique(np.concatenate([own, strangers]))
    lines = (at[:-1] + at[1:]) / 2 if len(at) > 1 else at
    wrong = [(own > x).mean() + (strangers <= x).mean() for x in lines]
    good = lines[np.isclose(wrong, min(wrong))]
    return float(min(good[0] / 2 + good[-1] / 2, 2.0))


def fit_sure(margin: np.ndarray, right: np.ndarray) -> list[tuple[float, float]]:
    """Steps from margin to confidence: groups of pictures by margin, each with the share that is right, joined until they rise."""
    order = np.argsort(margin, kind="stable")
    margin, right = margin[order], right[order]
    groups = []             # first margin, right, all
    for part in np.array_split(np.arange(len(margin)), max(1, len(margin) // LEAST_IN_STEP)):
        if len(part) == 0:
            continue
        groups.append([float(margin[part[0]]), int(right[part].sum()), len(part)])
        while len(groups) > 1 and (at_least(*groups[-2][1:]) >= at_least(*groups[-1][1:]) or groups[-2][0] == groups[-1][0]):
            last = groups.pop()
            groups[-1][1] += last[1]
            groups[-1][2] += last[2]
    steps = [(max(least, 0.0), round(float(at_least(r, n)), 4)) for least, r, n in groups]
    return [(least, c) for k, (least, c) in enumerate(steps) if c > 0 and (k + 1 == len(steps) or steps[k + 1][0] > least)]


def calibrate(x: np.ndarray, y: np.ndarray, day: np.ndarray, animals: int) -> tuple[float, list[tuple[float, float]]]:
    """Where strangers begin, and the steps from margin to confidence. Each picture is compared with those of the other days, never its
    own day's; then again as if its own animal were in no picture, as a stranger."""
    distances = nearest_means(x, x, y, animals, NEAREST, allowed=day[:, None] != day[None])
    rows = np.arange(len(y))
    strangers = distances.copy()
    strangers[rows, y] = np.inf
    line = fit_line(distances[rows, y], strangers.min(1))
    margins, right = [], []
    for given, known in ((distances, True), (strangers, False)):
        who, first, margin = first_two(given, line)
        named = first <= line
        margins.append(margin[named])
        right.append((who == y)[named] & known)
    return line, fit_sure(np.concatenate(margins), np.concatenate(right))


def struck(work: Path, faces: list[dict]) -> set[int]:
    path, out = work / "struck.txt", set()
    animal_of = {f["number"]: f["animal"] for f in faces}
    for line in path.read_text().splitlines() if path.exists() else []:
        if not line.strip():
            continue
        animal, colon, numbers = line.partition(":")
        try:
            given = {int(n) for n in numbers.replace(",", " ").split()}
        except ValueError:
            colon = ""
        if not colon:
            raise Refused(f"struck.txt: {line!r} is not an animal, a colon and numbers")
        if wrong := sorted(n for n in given if animal_of.get(n) != animal.strip()):
            raise Refused(f"struck.txt: {animal.strip()} has no picture {wrong[0]}")
        out |= given
    return out


def fit(work: Path, folder: Path, *, name: str) -> str:
    """Makes the model folder, and returns its report."""
    if folder.exists():
        raise Refused(f"{folder} exists: name a new folder")
    faces = [json.loads(line) for line in (work / "faces.jsonl").read_text().splitlines()]
    out = struck(work, faces)
    faces = [f for f in faces if f["number"] not in out]
    animals = sorted({f["animal"] for f in faces})
    days = sorted({f["day"] for f in faces})
    if len(animals) < 2:
        raise Refused("it takes at least two animals to tell one from another")
    held = days[HELD_BACK - 1::HELD_BACK]
    fitting = [d for d in days if d not in held]
    on = defaultdict(set)
    for f in faces:
        on[f["animal"]].add(f["day"])
    if len(days) < 3 or (short := [a for a in animals if len(on[a] & set(fitting)) < 2]):
        raise Refused("it takes at least 3 days, two of them to fit on, with pictures of every animal" + (f": too few of {', '.join(short)}" if len(days) >= 3 else ""))

    x = np.array([f["vector"] for f in faces], dtype=float)
    y = np.array([animals.index(f["animal"]) for f in faces])
    day = np.array([days.index(f["day"]) for f in faces])
    test = np.array([f["day"] in held for f in faces])
    n = len(animals)

    fx, fy, fd = x[~test], y[~test], day[~test]
    line, sure = calibrate(fx, fy, fd, n)
    tx, ty, td = x[test], y[test], day[test]
    said = decide(nearest_means(tx, fx, fy, n, NEAREST), line, sure)
    # Each animal as a stranger, to a model fitted without it: its line and its confidences too.
    as_strangers = np.full(len(ty), -1), np.zeros(len(ty))
    for k in range(n) if n >= 3 else ():
        others, mine = fy != k, ty == k
        if mine.any():
            ox, oy = fx[others], fy[others] - (fy[others] > k)
            as_strangers[0][mine], as_strangers[1][mine] = Judged(ox, oy, n - 1, NEAREST, *calibrate(ox, oy, fd[others], n - 1))(tx[mine])
    report = write_report(name=name, animals=animals, days=days, held=held, fitting=fitting, struck_out=len(out), y=y, day=day, ty=ty, td=td, line=line, sure=sure,
                          said=said, as_strangers=as_strangers)
    parts = load_model(work / "networks")
    write_model(folder, name=name, networks={w: (parts.folder / f"{w}.onnx", parts.sizes[w]) for w in NETWORKS}, animals=animals,
                known=[(int(which), list(vector)) for which, vector in zip(y, x)], face_least=FACE_LEAST, point_least=POINT_LEAST, unknown_beyond=line, nearest=NEAREST,
                sure=[list(s) for s in sure], agree=AGREE)
    (folder / "report.md").write_text(report)
    return report


# What people read ------------------------------------------------------------------------------------------------------------------

def _table(head: list[str], rows: Iterable[Iterable]) -> str:
    return "\n".join("| " + " | ".join(str(c) for c in r) + " |" for r in (head, ["---"] * len(head), *rows))


def write_report(*, name, animals, days, held, fitting, struck_out, y, day, ty, td, line, sure, said, as_strangers) -> str:
    who, confidence = said

    def counts(mine: np.ndarray, threshold: float) -> list[int]:
        named = mine & (who >= 0) & (confidence >= threshold) & (confidence > 0)
        right = int((named & (who == ty)).sum())
        return [right, int(named.sum()) - right, int(mine.sum()) - int(named.sum())]

    few = [a for k, a in enumerate(animals) if (y == k).sum() < PLANNED[0] or len(set(day[y == k])) < PLANNED[1]]
    per_day = []
    for d in held:
        mine = td == days.index(d)
        right, wrong, nobody = counts(mine, 0)
        per_day.append([d, int(mine.sum()), right, wrong, nobody])
    share = [r[2] / r[1] for r in per_day if r[1]]
    usual = float(np.median(share)) if len(share) > 2 else max(share, default=0)
    for r in per_day:
        r.append("yes" if r[1] and r[2] / r[1] < usual / 2 else "no")
    stranger, stranger_sure = as_strangers
    lines = [
        f"# The model {name}", "",
        f"{len(y)} pictures of {len(animals)} animals on {len(days)} days; {struck_out} struck out by hand.", "",
        f"Fitted on: {', '.join(fitting)}", "", f"Held back: {', '.join(held)}", "",
        "What it names is counted on the days held back, by a model that knows the pictures of the other days alone. The model written here then knows those of all "
        "days: it recognizes a little more, and takes a stranger for one of them a little more often. "
        "Each picture is judged by itself; the camera program also waits until "
        f"{AGREE} in a row agree. Pictures of one day are alike, so these numbers are less certain than so many pictures suggest.", ""]
    if few:
        lines += [f"**Animals with fewer than {PLANNED[0]} pictures or {PLANNED[1]} days: {', '.join(few)}.** Do not trust their numbers.", ""]
    lines += [
        "## At each threshold", "", "The threshold is set in wl-xcon, by the PI. This tool sets none.", "",
        _table(["Threshold", "Animal", "Right", "Wrong", "Not named"], [[t, a, *counts(ty == k, t)] for t in THRESHOLDS for k, a in enumerate(animals)]), "",
        "## Each animal, on the days held back", "", "Named at any confidence above 0.", "",
        _table(["Animal", "Pictures", "Right", "Wrong", "Not named"], [[a, int((ty == k).sum()), *counts(ty == k, 0)] for k, a in enumerate(animals)]), "",
        "## Each animal as a stranger", "", f"How often it is given another animal's name by a model made without it. That is only {len(animals)} strangers, all from this group: an animal that looks like one "
        "of these can do worse, so take these numbers as the least to expect." if len(animals) >= 3 else "Not known: it takes three animals.", "",
        *([_table(["Animal", "Pictures", "Named as another", *(f"at {t}" for t in THRESHOLDS)],
               [[a, int((ty == k).sum()), *(int(((ty == k) & (stranger >= 0) & (stranger_sure > 0) & (stranger_sure >= t)).sum()) for t in (0, *THRESHOLDS))]
                for k, a in enumerate(animals)]), ""] if len(animals) >= 3 else []),
        "## Each day held back", "", "A day on which fewer than half as many as usual are named rightly is unlike the others: look at its pictures.", "",
        _table(["Day", "Pictures", "Right", "Wrong", "Not named", "Unlike the others"], per_day), "",
        "## What was fitted", "", "On the days fitted on.", "",
        f"A face farther than {line:.4f} from every animal is a stranger. Confidence by the margin over the second animal: "
        + ("; ".join(f"from {m:.4f}, {c:.2f}" for m, c in sure) or "none, so nothing is ever named with confidence") + ".", ""]
    return "\n".join(lines)


def write_sheets(faces: list[dict], folder: Path) -> None:
    """A page for each animal, the most doubtful faces first: those nearer to another animal, on other days, than to their own."""
    from PIL import Image
    folder.mkdir()
    animals = sorted({f["animal"] for f in faces})
    x = np.array([f["vector"] for f in faces])
    y = np.array([animals.index(f["animal"]) for f in faces])
    day = np.array([f["day"] for f in faces])
    rows = np.arange(len(y))
    distances = nearest_means(x, x, y, len(animals), NEAREST, allowed=day[:, None] != day[None])
    own = distances[rows, y]
    others = distances.copy()
    others[rows, y] = np.inf
    far, other = np.where(np.isfinite(own), own, 2.0), np.where(np.isfinite(others.min(1)), others.min(1), 2.0)
    doubt = far - other
    for k, animal in enumerate(animals):
        cells = []
        for i in sorted(np.flatnonzero(y == k), key=lambda i: -doubt[i]):
            f = faces[i]
            with Image.open(f["path"]) as picture:
                face = picture.convert("L").crop(tuple(round(v) for v in f["box"])).resize((SIDE, SIDE))
            data = io.BytesIO()
            face.save(data, "JPEG", quality=80)
            cells.append(f'<button data-number="{f["number"]}"><img alt="" src="data:image/jpeg;base64,{base64.b64encode(data.getvalue()).decode()}">'
                         f'{f["number"]}<br>{f["day"]}</button>')
        (folder / f"{animal}.html").write_text(_PAGE.replace("ANIMAL", html.escape(animal)).replace("CELLS", "\n".join(cells)))


_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>ANIMAL</title><style>
body { background: #FAF8F3; color: #16202E; font: 14px sans-serif; margin: 16px 16px 90px }
button { background: none; border: 3px solid transparent; color: #55606F; font: 11px sans-serif; padding: 2px; cursor: pointer }
button img { display: block; width: 96px; height: 96px }
button.struck { border-color: #C9187B } button.struck img { opacity: .35 }
footer { position: fixed; bottom: 0; left: 0; right: 0; background: #FAF8F3; border-top: 1px solid #8894A6; padding: 10px 16px }
output { user-select: all; font-family: monospace }
</style></head><body>
<h1>Is each of these ANIMAL?</h1>
<p>Click every face that is another animal, or that nobody could tell. The most doubtful are first.</p>
CELLS
<footer>Put this line in struck.txt: <output>ANIMAL:</output></footer>
<script>
document.querySelectorAll("button").forEach(b => b.onclick = () => {
  b.classList.toggle("struck");
  document.querySelector("output").textContent = "ANIMAL: " + [...document.querySelectorAll(".struck")].map(s => s.dataset.number).join(" ");
});
</script></body></html>
"""


def by_program(program: str) -> Callable[[Path, list[Path]], Iterable[dict]]:
    def faces(folder: Path, paths: list[Path]) -> Iterable[dict]:
        with tempfile.TemporaryFile("w+") as names:
            names.write("".join(f"{p}\n" for p in paths))
            names.seek(0)
            with subprocess.Popen([program, str(folder)], stdin=names, stdout=subprocess.PIPE, text=True) as run:
                for line in run.stdout:
                    yield json.loads(line)
            if run.returncode != 0:
                raise Refused(f"{program} ended with {run.returncode}")
    return faces


def main() -> None:
    parse = argparse.ArgumentParser(prog="enroll", description=__doc__.splitlines()[0])
    do = parse.add_subparsers(dest="do", required=True)
    one = do.add_parser("join", help="name the pictures, and make the sheets to check")
    one.add_argument("--pictures", type=Path, required=True, help="the camera program's folder of pictures")
    one.add_argument("--sessions", type=Path, nargs="+", required=True, help="wl-xcon's session folders, of the same kiosk")
    one.add_argument("--networks", type=Path, required=True, help="the folder that camera/networks/convert.py made")
    one.add_argument("--longest-naming-min", type=float, required=True, help="a naming longer than this was probably left on: it is left out, and listed")
    one.add_argument("--longest-trial-s", type=float, required=True, help="wl-xcon may write a naming's end this late: its last pictures are left out")
    one.add_argument("--timezone", required=True, help="the kiosk's, such as Europe/Brussels: a day begins at its midnight")
    one.add_argument("--kiosk-faces", default="kiosk-faces", help="that program")
    one.add_argument("work", type=Path)
    two = do.add_parser("fit", help="make the model folder and its report")
    two.add_argument("--name", required=True, help="the model's name, which wl-xcon records")
    two.add_argument("work", type=Path)
    two.add_argument("model", type=Path)
    given = parse.parse_args()
    try:
        if given.do == "join":
            print(join(given.pictures, given.sessions, given.networks, given.work, longest_min=given.longest_naming_min,
                       longest_trial_s=given.longest_trial_s, timezone=given.timezone, faces=by_program(given.kiosk_faces)))
            print(f"\nNow look at {given.work / 'sheets'}, write the wrong ones in {given.work / 'struck.txt'}, and run `fit`.")
        else:
            print(fit(given.work, given.model, name=given.name))
    except (Refused, ModelError) as e:
        sys.exit(f"enroll: {e}")


if __name__ == "__main__":
    main()
