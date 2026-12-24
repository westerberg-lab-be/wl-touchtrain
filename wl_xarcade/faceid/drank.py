"""Was the camera program right about who drank? People look at rewards without being told what it judged, and a report compares.

    python -m wl_xarcade.faceid.drank sample --pictures PICTURES --animals a01 a02 --rewards 300 --seed 1 WORK
    # open WORK/page.html, one person or more, and save the answers
    python -m wl_xarcade.faceid.drank report WORK answers-kk.csv answers-ab.csv

It reads `judged.csv`, `kept.csv` and the pictures that the program left (camera/README.md), and changes none of them. What it makes
names animals and shows them, and never goes into this repository.
"""

from __future__ import annotations

import argparse
import csv
import html
import io
import json
import random
import secrets
import sys
from collections import Counter, defaultdict
from math import sqrt
from pathlib import Path

from .feed import FeedError, check_ids

S = 1_000_000_000
JUDGED = ("utc_ns", "session", "n", "dose_at", "result", "animal", "animals", "unknown_drinker", "confidence", "reason", "run", "first_frame", "last_frame", "heard")
LATEST = 900 * S                    # a picture or an answer this long after a reward is not that reward's
THRESHOLDS = (0, 0.5, 0.8, 0.9, 0.95, 0.99)
NOBODY, UNCLEAR, SOMEONE = "nobody", "unclear", "?"


class Refused(Exception):
    """Something the person who runs it has to put right."""


def _rows(path: Path) -> list[dict]:
    """The file's whole rows: a last line without its end was cut off, and one of another length is damaged."""
    rows = csv.DictReader(io.StringIO(path.read_bytes().rpartition(b"\n")[0].decode()))
    return [r for r in rows if None not in r and None not in r.values()]


def sample(pictures: Path, work: Path, *, animals: list[str], rewards: int, seed: int) -> str:
    """Rewards taken by chance, for `page.html`, and in `rewards.json` what the program judged of each. Returns what was left out."""
    if work.exists():
        raise Refused(f"{work} is there already")
    try:
        check_ids(tuple(animals), "animals")
    except FeedError as e:
        raise Refused(str(e)) from None
    listed = sorted(pictures.glob("*/judged.csv"))
    if not listed:
        raise Refused(f"no day in {pictures} has a judged.csv")
    kept = defaultdict(dict)
    for path in sorted(pictures.glob("*/kept.csv")):
        for r in _rows(path):
            picture = path.parent / f"{r['run']}-{int(r['frame']):08d}.jpg"
            if r["why"] == "reward" and picture.exists():
                kept[int(r["reward"])][picture] = (int(r["mono_ns"]), int(r["utc_ns"]))

    # A reward's number begins again with each session, and the running clock with each start of the computer: a picture is the nearest
    # reward's of those with its number, and of the same start.
    judged = [(path, r) for path in listed for r in _rows(path)]
    pictures_of = defaultdict(list)
    for n, theirs in kept.items():
        doses = [(int(r["dose_at"]), int(r["utc_ns"]), k) for k, (_, r) in enumerate(judged) if int(r["n"]) == n]
        for picture, (mono, utc) in theirs.items():
            near = [(abs(mono - dose), k) for dose, written, k in doses if abs(mono - dose) < LATEST and -2 * S <= written - (utc - mono + dose) < LATEST]
            if near:
                pictures_of[min(near)[1]].append((mono, picture))

    found, without = [], 0
    for k, (path, r) in enumerate(judged):
        if r["heard"] == "no":
            of, mine = r["animals"].split() or r["animal"].split(), sorted(pictures_of[k])
            if new := set(of) - set(animals):
                raise Refused(f"{path} names {min(new)}, which is not one of --animals")
            if not mine:
                without += 1
                continue
            found.append({"n": int(r["n"]), "session": r["session"], "day": path.parent.name, "dose_at": int(r["dose_at"]), "result": r["result"],
                          "animal": r["animal"], "animals": of, "unknown_drinker": r["unknown_drinker"] == "yes",
                          "confidence": float(r["confidence"]) if r["confidence"] else None, "reason": r["reason"],
                          "pictures": [{"src": p.resolve().as_uri(), "ms": round((mono - mine[0][0]) / 1e6)} for mono, p in mine]})
    if not found:
        raise Refused("no reward has pictures to look at")
    taken = random.Random(seed).sample(found, min(rewards, len(found)))
    for number, r in enumerate(taken, 1):
        r["number"] = number
    name = secrets.token_hex(4)
    show = json.dumps([{"number": r["number"], "pictures": r["pictures"]} for r in taken]).replace("<", "\\u003c")
    page = _PAGE.replace("ANIMALS", "".join(f"<button data-seen='{html.escape(a)}'>{html.escape(a)}</button>" for a in animals)).replace("WORK", name).replace("REWARDS", show)
    work.mkdir(parents=True)
    (work / "rewards.json").write_text(json.dumps({"work": name, "animals": list(animals), "seed": seed, "of": len(found), "without": without, "rewards": taken}, indent=1))
    (work / "page.html").write_text(page)
    return f"{len(taken)} of {len(found)} rewards that have pictures, taken by chance.\nLeft out: {without} with no pictures."


def right(result: str, animals: tuple[str, ...] | list[str], unknown: bool, seen: frozenset[str]) -> bool:
    """Whether the program's answer is the whole truth: every drinker it names, no other, and another one unnamed only if it said so."""
    if result == NOBODY:
        return seen == {NOBODY}
    said = set(animals)
    return said < seen if unknown else said == seen


def _answers(work: str, animals: list[str], numbers: set[int], paths: list[Path]) -> dict[int, list[frozenset[str]]]:
    out, had = defaultdict(list), set()
    for path in paths:
        try:
            rows = csv.DictReader(io.StringIO(path.read_text("utf-8-sig")))
        except (OSError, ValueError) as e:
            raise Refused(f"{path} cannot be read: {e}") from None
        if rows.fieldnames != ["work", "by", "number", "seen"]:
            raise Refused(f"{path} is not a file of answers from the page")
        for r in rows:
            try:
                number, seen = int(r["number"]), frozenset(r["seen"].split())
                key = (r["by"], number)
                theirs = r["work"]
            except (AttributeError, TypeError, ValueError):
                raise Refused(f"{path}: not a row of answers: {r}") from None
            if theirs != work:
                raise Refused(f"{path} answers another sample")
            if number not in numbers:
                raise Refused(f"{path}: there is no reward {number}")
            if not seen:
                raise Refused(f"{path}: a row says nothing: {r}")
            if wrong := seen - {*animals, NOBODY, UNCLEAR, SOMEONE}:
                raise Refused(f"{path}: {min(wrong)} is not one of the animals")
            if len(seen) > 1 and seen & {NOBODY, UNCLEAR}:
                raise Refused(f"{path}: reward {number} is said to be {' and '.join(sorted(seen))}")
            if key in had:
                raise Refused(f"{path}: {key[0]} answered reward {number} twice")
            had.add(key)
            out[number].append(seen)
    return out


def _at_most(wrong: int, of: int) -> str:
    """The upper end of Wilson's 95% interval."""
    if not of:
        return ""
    z, p = 1.959964, wrong / of
    return f"{100 * (p + z * z / (2 * of) + z * sqrt(p * (1 - p) / of + z * z / (4 * of * of))) / (1 + z * z / of):.1f}%"


def _table(rows: list[dict]) -> list[str]:
    heads = list(rows[0])
    return ["| " + " | ".join(heads) + " |", "|" + "---|" * len(heads), *("| " + " | ".join(str(r[h]) for h in heads) + " |" for r in rows), ""]


def report(work: Path, paths: list[Path]) -> str:
    try:
        told = json.loads((work / "rewards.json").read_text())
    except (OSError, ValueError):
        raise Refused(f"{work} has no sample in it") from None
    rewards = {r["number"]: r for r in told["rewards"]}
    answers = _answers(told["work"], told["animals"], set(rewards), paths)

    unseen, unclear, differ, both, agreed = 0, 0, 0, 0, 0
    known = []                      # the rewards whose drinkers are known, each with them
    for number, r in rewards.items():
        seen = answers.get(number, [])
        if len(seen) > 1 and all(s != {UNCLEAR} for s in seen):
            both += 1
            agreed += len(set(seen)) == 1
        if not seen:
            unseen += 1
        elif any(s == {UNCLEAR} for s in seen):
            unclear += 1
        elif len(set(seen)) > 1:
            differ += 1
        else:
            known.append((r, seen[0]))
    if not known:
        raise Refused("nobody could tell of any reward who drank")

    def count(some: list) -> dict:
        good = sum(right(r["result"], r["animals"], r["unknown_drinker"], seen) for r, seen in some)
        return {"Right": good, "Wrong": len(some) - good, "Wrong, share": f"{100 * (len(some) - good) / len(some):.1f}%" if some else "",
                "Wrong, at most": _at_most(len(some) - good, len(some))}

    named = [(r, seen) for r, seen in known if r["result"] == "animal"]
    empty = [(r, seen) for r, seen in known if r["result"] == NOBODY]
    left = [(r, seen) for r, seen in known if r["result"] not in ("animal", NOBODY)]
    wrong = [(r, seen) for r, seen in named + empty if not right(r["result"], r["animals"], r["unknown_drinker"], seen)]
    days = len({r["day"] for r, _ in known})
    out = ["# Who drank: the camera program against people", "",
           f"{len(known)} rewards on {days} day{'s' if days > 1 else ''}, taken by chance from {told['of']} that had pictures; {told['without']} had none. "
           "The people were not told what the program judged.", "",
           f"Not counted: {unseen} rewards nobody has looked at, {unclear} that a person could not tell, {differ} that two people saw differently."
           + (f" So of {both} that two people could tell, they agreed on {agreed}." if both else " **Nobody checked a second time,** so how sure people are is not known."), "",
           "\"At most\" is the upper end of a 95% interval. It takes each reward for a separate try; mistakes come in runs, so the truth may be worse, the more so with few days.", "",
           "## When it named an animal", "", "Right: every drinker named, and no other. Below its threshold the program would say \"not judged\".", ""]
    rows = []
    for t in THRESHOLDS:
        some = [(r, seen) for r, seen in named if (r["confidence"] or 0) >= t]
        rows.append({"Threshold": f"{t:g}", "Named": len(some), "Of all": f"{100 * len(some) / len(known):.0f}%", **count(some)})
    out += _table(rows)
    out += ["## When it said that nobody drank", "", *(_table([{"Said": len(empty), **count(empty)}]) if empty else ["Never.", ""])]
    out += ["## When it could not judge", ""]
    if left:
        reasons = Counter(r["reason"] for r, _ in left)
        out += _table([{"Reason": why, "Rewards": n, "An animal could be named by a person": sum(r["reason"] == why and seen not in ({NOBODY}, {SOMEONE}) for r, seen in left)}
                       for why, n in reasons.most_common()])
    else:
        out += ["Never.", ""]
    out += ["## Each wrong answer", ""]
    if wrong:
        out += _table([{"Reward": r["number"], "Day": r["day"], "Said": " ".join([*r["animals"], *([SOMEONE] if r["unknown_drinker"] else [])]) or NOBODY,
                        "Seen": " ".join(sorted(seen)), "Confidence": r["confidence"] if r["confidence"] is not None else "", "First picture": f"<{r['pictures'][0]['src']}>"}
                       for r, seen in sorted(wrong, key=lambda w: -(w[0]["confidence"] or 0))])
    else:
        out += ["None.", ""]
    return "\n".join(out)


_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Who drank?</title><style>
body { background: #FAF8F3; color: #16202E; font: 15px sans-serif; margin: 0; display: grid; grid-template-rows: auto 1fr auto auto; height: 100vh }
header, footer { padding: 10px 16px; display: flex; flex-wrap: wrap; gap: 8px; align-items: center }
header { border-bottom: 1px solid #8894A6 } footer { border-top: 1px solid #8894A6 }
h1 { font-size: 18px; margin: 0 auto 0 0 }
main { min-height: 0; display: flex; justify-content: center; background: #030711 }
main img { max-width: 100%; max-height: 100%; object-fit: contain }
#strip { display: flex; gap: 2px; height: 14px; padding: 4px 16px }
#strip span { flex: 1; background: #8894A6; cursor: pointer } #strip span.now { background: #16202E }
button { font: inherit; padding: 8px 14px; background: #FAF8F3; color: #16202E; border: 2px solid #55606F; border-radius: 4px; cursor: pointer }
button[aria-pressed=true] { background: #16202E; color: #FAF8F3 }
#save { border-color: #C9187B } input { font: inherit; width: 5em; padding: 6px }
.quiet { color: #55606F }
</style></head><body>
<header><h1>Who drank from the spout?</h1><span id="where" class="quiet" role="status"></span>
<button id="back">Back</button><button id="next">Next</button>
<label>Your initials <input id="by" maxlength="12"></label><button id="save">Save answers</button></header>
<main><img id="picture" alt=""></main>
<div id="strip"></div>
<footer id="choices">ANIMALS<button data-seen="?">Another, or cannot tell which</button><button data-seen="nobody">Nobody drank</button><button data-seen="unclear">Cannot see it</button>
<span class="quiet">Mark every animal that drank. Arrow keys: pictures. Enter: next reward.</span></footer>
<script type="application/json" id="rewards">REWARDS</script>
<script>
const $ = id => document.getElementById(id), rewards = JSON.parse($("rewards").textContent), key = "drank-WORK";
const alone = ["nobody", "unclear"], choices = [...document.querySelectorAll("#choices button")];
let kept = {};
try { kept = JSON.parse(localStorage.getItem(key)) || {}; } catch (e) {}
const answers = kept.answers || {};
let at = Math.max(0, rewards.findIndex(r => !(r.number in answers))), k = 0;
$("by").value = kept.by || "";
const store = () => { try { localStorage.setItem(key, JSON.stringify({answers, by: $("by").value})); } catch (e) {} };
function picture(to) {
  const all = rewards[at].pictures;
  k = Math.min(Math.max(to, 0), all.length - 1);
  $("picture").src = all[k].src;
  $("picture").alt = "Picture " + (k + 1) + " of " + all.length;
  [...$("strip").children].forEach((s, i) => s.classList.toggle("now", i === k));
}
function show() {
  const r = rewards[at], seen = answers[r.number] || [];
  $("where").textContent = "Reward " + (at + 1) + " of " + rewards.length + ", " + Object.keys(answers).length + " answered";
  choices.forEach(b => b.setAttribute("aria-pressed", seen.includes(b.dataset.seen)));
}
function reward(to) {
  at = Math.min(Math.max(to, 0), rewards.length - 1);
  $("strip").replaceChildren(...rewards[at].pictures.map((p, i) => {
    const s = document.createElement("span");
    s.title = (p.ms / 1000).toFixed(1) + " s"; s.onclick = () => picture(i);
    return s;
  }));
  show(); picture(0);
}
choices.forEach(b => b.onclick = () => {
  const n = rewards[at].number, what = b.dataset.seen, had = answers[n] || [];
  const now = had.includes(what) ? had.filter(x => x !== what) : alone.includes(what) ? [what] : [...had.filter(x => !alone.includes(x)), what];
  if (now.length) answers[n] = now; else delete answers[n];
  store(); show(); b.blur();
});
$("back").onclick = () => reward(at - 1);
$("next").onclick = () => reward(at + 1);
$("by").oninput = store;
$("save").onclick = () => {
  const by = $("by").value.trim();
  if (!/^[A-Za-z0-9]+$/.test(by)) { $("where").textContent = "First give your initials: letters and numbers"; $("by").focus(); return; }
  const rows = ["work,by,number,seen", ...rewards.filter(r => r.number in answers).map(r => ["WORK", by, r.number, answers[r.number].join(" ")].join(","))];
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([rows.join("\\n") + "\\n"], {type: "text/csv"}));
  a.download = "answers-" + by + ".csv"; a.click();
};
document.onkeydown = e => {
  if (e.target.tagName === "INPUT" || e.target.tagName === "BUTTON") return;
  if (e.key === "ArrowRight") picture(k + 1); else if (e.key === "ArrowLeft") picture(k - 1); else if (e.key === "Enter") reward(at + 1); else return;
  e.preventDefault();
};
reward(at);
</script></body></html>
"""


def main() -> None:
    parse = argparse.ArgumentParser(prog="drank", description=__doc__.splitlines()[0])
    do = parse.add_subparsers(dest="do", required=True)
    one = do.add_parser("sample", help="take rewards by chance and make the page to look at them")
    one.add_argument("--pictures", type=Path, required=True, help="the camera program's folder of pictures; the page shows them from there")
    one.add_argument("--animals", nargs="+", required=True, help="every animal that can reach the spout")
    one.add_argument("--rewards", type=int, required=True, help="how many to look at")
    one.add_argument("--seed", type=int, required=True, help="any number: the same one takes the same rewards")
    one.add_argument("work", type=Path)
    two = do.add_parser("report", help="compare the answers with what the program judged")
    two.add_argument("work", type=Path)
    two.add_argument("answers", type=Path, nargs="+")
    given = parse.parse_args()
    try:
        if given.do == "sample":
            print(sample(given.pictures, given.work, animals=given.animals, rewards=given.rewards, seed=given.seed))
            print(f"\nNow open {given.work / 'page.html'}, and save the answers. {given.work / 'rewards.json'} says what the program judged: look at it afterwards.")
        else:
            print(report(given.work, given.answers))
    except Refused as e:
        sys.exit(f"drank: {e}")


if __name__ == "__main__":
    main()
