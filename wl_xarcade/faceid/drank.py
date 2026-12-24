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

from .enroll import SLACK, Refused, S, kept_pictures
from .feed import FeedError, check_ids

JUDGED = ("utc_ns", "session", "n", "dose_at", "result", "animal", "animals", "unknown_drinker", "confidence", "reason", "run", "first_frame", "last_frame", "heard",
          "end_at", "model")
AFTER, NO_END = 3 * S, 30 * S       # the time judged: from the dose to 3 s after its end, or after 30 s without one (docs/identity-feed-note.md)
GAP = 1 * S                         # with no picture for longer in that time, nobody can say who drank
THRESHOLDS = (0, 0.5, 0.8, 0.9, 0.95, 0.99)
NOBODY, UNCLEAR, SOMEONE = "nobody", "unclear", "?"
CANNOT, DIFFER, SKIPPED = "cannot tell", "seen differently", "skipped"


def _judged(path: Path) -> list[dict]:
    """The file's whole rows: a last line without its end was cut off, and one of another length is damaged."""
    rows = csv.DictReader(io.StringIO(path.read_bytes().rpartition(b"\n")[0].decode()))
    if tuple(rows.fieldnames or ()) != JUDGED:
        raise Refused(f"{path} has not the columns that this tool reads")
    out = []
    for r in rows:
        if None in r or None in r.values():
            continue
        try:
            out.append({**r, "path": path, "n": int(r["n"]), "dose": int(r["dose_at"]), "utc": int(r["utc_ns"]), "end": int(r["end_at"]) if r["end_at"] else None,
                        "confidence": float(r["confidence"]) if r["confidence"] else None})
        except ValueError as e:
            raise Refused(f"{path} is damaged: {e}") from None
    return out


def sample(pictures: Path, work: Path, *, animals: list[str], rewards: int, seed: int, model: str | None = None, first: str = "", last: str = "9999") -> str:
    """Rewards taken by chance, for `page.html`, and in `rewards.json` what the program judged of each. Returns what was left out."""
    if work.exists():
        raise Refused(f"{work} is there already")
    if rewards < 1:
        raise Refused("--rewards is at least 1")
    try:
        check_ids(tuple(animals), "animals")
    except FeedError as e:
        raise Refused(f"--animals {' '.join(animals)}: {e}") from None
    if taken := {NOBODY, UNCLEAR} & set(animals):
        raise Refused(f"{min(taken)} is an answer on the page, and cannot be an animal's name")
    listed = sorted(pictures.glob("*/judged.csv"))
    if not listed:
        raise Refused(f"no day in {pictures} has a judged.csv")
    kept, zero, told = kept_pictures(pictures)
    boot_of_run = {k.path.name.rpartition("-")[0]: k.boot for k in kept}
    judged = [r for path in listed for r in _judged(path)]
    for r in judged:
        # A judgment comes after its reward, so its computer had started by then. The last that had is the one.
        r["boot"] = boot_of_run.get(r["run"]) or max((b for b in zero if zero[b] <= r["utc"] - r["dose"] + SLACK), key=zero.get, default=None)
    ours = [r for r in judged if r["heard"] == "no" and first <= r["path"].parent.name <= last and model in (None, r["model"])]
    if not ours:
        raise Refused(f"no judgment of those days{f' by {model}' if model else ''}")
    if len(models := sorted({r["model"] for r in ours})) > 1:
        raise Refused(f"judged by {', '.join(models)}: what one gets right says nothing of another. Choose one with --model")

    pictures_of, doses = defaultdict(list), defaultdict(set)
    for k in kept:
        pictures_of[k.boot].append(k)
    for r in judged:
        doses[r["boot"]].add(r["dose"])
    found, few = [], 0
    for r in ours:
        if new := {*r["animals"].split(), r["animal"]} - {"", *animals}:
            raise Refused(f"{r['path']} names {min(new)}, which is not one of --animals")
        dose, until = r["dose"], min(r["end"] if r["end"] is not None else r["dose"] + NO_END, r["dose"] + NO_END) + AFTER
        until = min([until, *(d - 1 for d in doses[r["boot"]] if d > dose)])        # the next reward's drinker is not this one's
        mine = sorted((k.mono, k.path) for k in pictures_of[r["boot"]] if dose <= k.mono <= until)
        seen = [dose, *(mono for mono, _ in mine), until]
        if not mine or max(b - a for a, b in zip(seen, seen[1:])) > GAP:
            few += 1
            continue
        found.append({"n": r["n"], "session": r["session"], "day": r["path"].parent.name, "dose_at": dose, "result": r["result"], "animal": r["animal"],
                      "animals": r["animals"].split() or r["animal"].split(), "unknown_drinker": r["unknown_drinker"] == "yes", "confidence": r["confidence"],
                      "reason": r["reason"], "pictures": [{"src": p.resolve().as_uri(), "ms": round((mono - dose) / 1e6)} for mono, p in mine]})
    if not found:
        raise Refused("no reward has pictures of all the time that was judged")
    taken = random.Random(seed).sample(found, min(rewards, len(found)))
    for number, r in enumerate(taken, 1):
        r["number"] = number
    name = secrets.token_hex(4)
    show = json.dumps([{"number": r["number"], "pictures": r["pictures"]} for r in taken]).replace("<", "\\u003c")
    page = _PAGE.replace("ANIMALS", "".join(f"<button data-seen='{html.escape(a)}'>{html.escape(a)}</button>" for a in animals)).replace("WORK", name).replace("REWARDS", show)
    work.mkdir(parents=True)
    (work / "rewards.json").write_text(json.dumps({"work": name, "model": models[0], "animals": list(animals), "seed": seed, "of": len(found), "few": few, "rewards": taken}, indent=1))
    (work / "page.html").write_text(page)
    return "\n".join([f"{len(taken)} of {len(found)} rewards that have pictures throughout, taken by chance; judged by {models[0]}.",
                      f"Left out: {few} with too few pictures.", *told])


def claim(r: dict) -> str:
    """What the program said, if it said who drank. "several" and "not_enrolled" are `not_judged` too, and credit follows from them."""
    return r["result"] if r["result"] in ("animal", NOBODY) else r["reason"] if r["reason"] in ("several", "not_enrolled") else ""


def right(said: str, animals: tuple[str, ...] | list[str], unknown: bool, seen: frozenset[str]) -> bool:
    """Whether a claim is the whole truth: every drinker it names, no other, and one unnamed only if it said so."""
    if said in (NOBODY, "not_enrolled"):
        return seen == {NOBODY if said == NOBODY else SOMEONE}
    return len(seen) > (said == "several") and (set(animals) < seen if unknown else set(animals) == seen)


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
                key = (r["by"].strip().lower(), number)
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


def _share(part: int, of: int) -> str:
    return f"{100 * part / of:.1f}%" if of else ""


def report(work: Path, paths: list[Path]) -> str:
    try:
        told = json.loads((work / "rewards.json").read_text())
    except (OSError, ValueError):
        raise Refused(f"{work} has no sample in it") from None
    rewards = {r["number"]: r for r in told["rewards"]}
    answers = _answers(told["work"], told["animals"], set(rewards), paths)

    # What people say of each: who drank, or why that is not settled. One who cannot tell takes nothing from what another saw.
    both, agreed, truth = 0, 0, []
    for number, r in rewards.items():
        seen = [s for s in answers.get(number, []) if s != {UNCLEAR}]
        both += len(seen) > 1
        agreed += len(seen) > 1 and len(set(seen)) == 1
        if number > max(answers, default=0):
            continue                        # not reached: by chance, so nothing is lost
        truth.append((r, DIFFER if len(set(seen)) > 1 else seen[0] if seen else CANNOT if number in answers else SKIPPED))
    if not any(isinstance(t, frozenset) for _, t in truth):
        raise Refused("nobody could tell of any reward who drank")

    def is_wrong(r: dict, t) -> bool:
        return isinstance(t, frozenset) and bool(claim(r)) and not right(claim(r), r["animals"], r["unknown_drinker"], t)

    def count(some: list) -> dict:
        bad, settled = sum(is_wrong(r, t) for r, t in some), sum(isinstance(t, frozenset) for _, t in some)
        why = Counter(t for _, t in some if not isinstance(t, frozenset))
        return {"Right": settled - bad, "Wrong": bad, "Cannot tell": why[CANNOT], "Seen differently": why[DIFFER], "Skipped": why[SKIPPED],
                "Wrong, share": _share(bad, settled), "Wrong, at most": _at_most(bad, settled), "Wrong, if all unsettled are": _share(bad + len(some) - settled, len(some))}

    of = {what: [(r, t) for r, t in truth if claim(r) == what] for what in ("animal", NOBODY, "several", "not_enrolled", "")}
    days = Counter(r["day"] for r, _ in truth)
    settled = sum(isinstance(t, frozenset) for _, t in truth)
    out = [f"# Who drank: {told['model']} against people", "",
           f"{len(rewards)} rewards were taken by chance from {told['of']} that had pictures of all the time judged; {told['few']} with too few pictures were left out. "
           f"{len(rewards) - len(truth)} were not reached. Of the other {len(truth)}, on {len(days)} day{'s' if len(days) > 1 else ''}, people settled {settled}. "
           "The page did not tell them what the program judged.", "",
           (f"Of {both} rewards that two people could tell, they agreed on {agreed}." if both else "**Nobody checked a second time,** so how sure people are is not known."), "",
           "**How to read it.** \"Wrong, share\" counts only what people settled. \"At most\" is the upper end of its 95% interval, which takes each reward for a separate "
           "try: mistakes come in runs, so the truth may be worse, the more so with few days. The last column takes every unsettled reward for a mistake: those are the hard "
           "ones, where the program errs most. A threshold chosen from this table looks better here than it is; a second sample tells.", "",
           "## When it named an animal", "", "Right: that animal drank, and no other. Below its threshold the program would say \"not judged\".", ""]
    rows = []
    for threshold in THRESHOLDS:
        some = [(r, t) for r, t in of["animal"] if (r["confidence"] or 0) >= threshold]
        rows.append({"Threshold": f"{threshold:g}", "Named": len(some), "Of all": _share(len(some), len(truth)), **count(some)})
    out += _table(rows)
    out += ["## When it said that nobody drank", "", *(_table([{"Said": len(of[NOBODY]), **count(of[NOBODY])}]) if of[NOBODY] else ["Never.", ""])]
    others = [{"It said": what, "Said": len(of[what]), **count(of[what])} for what in ("several", "not_enrolled") if of[what]]
    out += ["## When it said that several, or a stranger, drank", "", *(_table(others) if others else ["Never.", ""])]
    out += ["## When it could not judge", ""]
    if of[""]:
        out += _table([{"Reason": why, "Rewards": n, "A person could name an animal": sum(r["reason"] == why and isinstance(t, frozenset) and bool(t - {NOBODY, SOMEONE})
                                                                                        for r, t in of[""])}
                       for why, n in Counter(r["reason"] for r, _ in of[""]).most_common()])
    else:
        out += ["Never.", ""]
    out += ["## Each day", "", *_table([{"Day": day, "Rewards": n, "Wrong": sum(is_wrong(r, t) for r, t in truth if r["day"] == day)} for day, n in sorted(days.items())])]

    def listed(some: list, last: str) -> list[str]:
        return _table([{"Reward": r["number"], "Day": r["day"], "Said": " ".join([*r["animals"], *([SOMEONE] if r["unknown_drinker"] else [])]) or NOBODY,
                        last: " ".join(sorted(t)) if isinstance(t, frozenset) else t, "Confidence": "" if r["confidence"] is None else r["confidence"],
                        "First picture": f"<{r['pictures'][0]['src']}>"} for r, t in sorted(some, key=lambda x: -(x[0]["confidence"] or 0))]) if some else ["None.", ""]

    out += ["## Each wrong answer", "", *listed([(r, t) for r, t in truth if is_wrong(r, t)], "Seen")]
    out += ["## Each unsettled answer", "", *listed([(r, t) for r, t in truth if claim(r) and not isinstance(t, frozenset)], "Why")]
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
<header><h1>Who drank from the spout?</h1><span id="where" class="quiet" role="status">Give your initials to begin.</span>
<label>Your initials <input id="by" maxlength="12"></label><button id="begin">Begin</button>
<button id="back" disabled>Back</button><button id="next" disabled>Next</button><button id="save" disabled>Save answers</button></header>
<main><img id="picture" alt=""></main>
<div id="strip"></div>
<footer id="choices">ANIMALS<button data-seen="?">Another animal</button><button data-seen="nobody">Nobody drank</button><button data-seen="unclear">Cannot tell</button>
<span class="quiet">Mark every animal that drank. Arrow keys: pictures. Enter: next reward.</span></footer>
<script type="application/json" id="rewards">REWARDS</script>
<script>
const $ = id => document.getElementById(id), rewards = JSON.parse($("rewards").textContent);
const alone = ["nobody", "unclear"], choices = [...document.querySelectorAll("#choices button")];
let by = "", answers = {}, at = 0, k = 0, missing = false;        // each person has their own answers, and sees no other's
const store = () => { try { localStorage.setItem("drank-WORK-" + by, JSON.stringify(answers)); } catch (e) {} };
function picture(to) {
  const all = rewards[at].pictures;
  k = Math.min(Math.max(to, 0), all.length - 1);
  $("picture").src = all[k].src;
  $("picture").alt = "Picture " + (k + 1) + " of " + all.length;
  [...$("strip").children].forEach((s, i) => s.classList.toggle("now", i === k));
}
function show() {
  const seen = answers[rewards[at].number] || [];
  $("where").textContent = missing ? "A picture of this reward cannot be shown, so it cannot be answered"
    : "Reward " + (at + 1) + " of " + rewards.length + ", " + Object.keys(answers).length + " answered";
  choices.forEach(b => { b.disabled = missing || !by; b.setAttribute("aria-pressed", seen.includes(b.dataset.seen)); });
}
function reward(to) {
  at = Math.min(Math.max(to, 0), rewards.length - 1);
  missing = false;
  const mine = at;
  $("strip").replaceChildren(...rewards[at].pictures.map((p, i) => {
    const s = document.createElement("span"), early = new Image();
    s.title = (p.ms / 1000).toFixed(1) + " s"; s.onclick = () => picture(i);
    early.onerror = () => { if (at === mine) { missing = true; show(); } };
    early.src = p.src;
    return s;
  }));
  show(); picture(0);
}
function begin() {
  const given = $("by").value.trim().toLowerCase();
  if (!/^[a-z0-9]+$/.test(given)) { $("where").textContent = "Give your initials to begin: letters and numbers"; $("by").focus(); return; }
  by = given;
  try { answers = JSON.parse(localStorage.getItem("drank-WORK-" + by)) || {}; } catch (e) {}
  $("by").value = by; $("by").disabled = $("begin").disabled = true;
  ["back", "next", "save"].forEach(id => { $(id).disabled = false; });
  reward(Math.max(0, rewards.findIndex(r => !(r.number in answers))));
}
$("begin").onclick = begin;
choices.forEach(b => {
  b.disabled = true;
  b.onclick = () => {
    const n = rewards[at].number, what = b.dataset.seen, had = answers[n] || [];
    const now = had.includes(what) ? had.filter(x => x !== what) : alone.includes(what) ? [what] : [...had.filter(x => !alone.includes(x)), what];
    if (now.length) answers[n] = now; else delete answers[n];
    store(); show();
  };
});
$("back").onclick = () => reward(at - 1);
$("next").onclick = () => reward(at + 1);
$("save").onclick = () => {
  const rows = ["work,by,number,seen", ...rewards.filter(r => r.number in answers).map(r => ["WORK", by, r.number, answers[r.number].join(" ")].join(","))];
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([rows.join("\\n") + "\\n"], {type: "text/csv"}));
  a.download = "answers-" + by + ".csv"; a.click();
};
document.addEventListener("click", e => { if (e.target.tagName === "BUTTON") e.target.blur(); });     // so that the keys go on working
document.onkeydown = e => {
  if (!by) { if (e.key === "Enter" && e.target.id === "by") begin(); return; }
  if (e.target.tagName === "BUTTON" && e.key === "Enter") return;
  if (e.key === "ArrowRight") picture(k + 1); else if (e.key === "ArrowLeft") picture(k - 1); else if (e.key === "Enter") reward(at + 1); else return;
  e.preventDefault();
};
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
    one.add_argument("--model", help="judgments of this model only, by the name it was fitted with")
    one.add_argument("--from", dest="first", default="", help="the first day, such as 2027-03-01")
    one.add_argument("--to", dest="last", default="9999", help="the last day")
    one.add_argument("work", type=Path)
    two = do.add_parser("report", help="compare the answers with what the program judged")
    two.add_argument("work", type=Path)
    two.add_argument("answers", type=Path, nargs="+")
    given = parse.parse_args()
    try:
        if given.do == "sample":
            print(sample(given.pictures, given.work, animals=given.animals, rewards=given.rewards, seed=given.seed, model=given.model,
                         first=given.first, last=given.last))
            print(f"\nNow open {given.work / 'page.html'}, and save the answers. {given.work / 'rewards.json'} says what the program judged: look at it afterwards.")
        else:
            print(report(given.work, given.answers))
    except Refused as e:
        sys.exit(f"drank: {e}")


if __name__ == "__main__":
    main()
