"""Comparing who drank, as the camera program judged it unheard, with what people see (wl_xarcade/faceid/drank.py)."""

import csv
import json
import re

import pytest

from wl_xarcade.faceid import drank

S = 1_000_000_000
ZERO = 1_800_000_000 * S            # UTC when the kiosk's running clock was 0
JUDGED = "utc_ns,session,n,dose_at,result,animal,animals,unknown_drinker,confidence,reason,run,first_frame,last_frame,heard"
IDS = ["a01", "a02", "a03"]


class Pictures:
    """The camera program's folder, a reward every 20 s."""

    def __init__(self, folder):
        self.folder, self.rows, self.kept, self.at = folder, {}, {}, 100 * S

    def reward(self, result="animal", animals=("a01",), confidence=0.97, *, n=None, session="s1", unknown=False, reason="", pictures=3, day="2027-01-15", heard="no",
               zero=ZERO):
        self.at += 20 * S
        rows = self.rows.setdefault(day, [])
        n = n or len(rows) + 1
        rows.append([zero + self.at + 4 * S, session, n, self.at, result, animals[0] if animals else "", " ".join(animals), "yes" if unknown else "no",
                     confidence if confidence is not None else "", reason, "r1", 1, 9, heard])
        for k in range(pictures):
            frame, mono = self.at // S * 30 + k, self.at + k * S // 5
            self.kept.setdefault(day, []).append(["r1", frame, mono, zero + mono, "reward", n])
            (self.folder / day).mkdir(parents=True, exist_ok=True)
            (self.folder / day / f"r1-{frame:08d}.jpg").write_bytes(b"\xff\xd8")
        return self

    def write(self):
        for day in self.rows:
            (self.folder / day).mkdir(parents=True, exist_ok=True)
            for name, head, rows in (("judged.csv", JUDGED, self.rows[day]), ("kept.csv", "run,frame,mono_ns,utc_ns,why,reward", self.kept.get(day, []))):
                (self.folder / day / name).write_text("\n".join([head, *(",".join(map(str, r)) for r in rows)]) + "\n")
        return self.folder


def sample(p, tmp_path, rewards=100, **more):
    return drank.sample(p.write(), tmp_path / "work", animals=IDS, rewards=rewards, seed=more.pop("seed", 1), **more)


def shown(tmp_path):
    """What the page holds for each reward, by its number there."""
    page = (tmp_path / "work" / "page.html").read_text()
    return {r["number"]: r for r in json.loads(re.search(r'<script type="application/json" id="rewards">(.*?)</script>', page, re.S)[1])}


def truth(tmp_path):
    return {r["number"]: r for r in json.loads((tmp_path / "work" / "rewards.json").read_text())["rewards"]}


def answer(tmp_path, seen, by="kk"):
    """`seen`: from a reward's row to what the person marks."""
    path = tmp_path / f"answers-{by}.csv"
    with path.open("w", newline="") as file:
        out = csv.writer(file)
        out.writerow(["work", "by", "number", "seen"])
        work = json.loads((tmp_path / "work" / "rewards.json").read_text())["work"]
        for number, r in truth(tmp_path).items():
            if (what := seen(r)) is not None:
                out.writerow([work, by, number, what])
    return path


def table(report, heading):
    lines = report.split(f"## {heading}\n")[1].split("\n## ")[0].splitlines()
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in lines if line.startswith("|")]
    return [dict(zip(rows[0], r)) for r in rows[2:]]


def test_the_page_shows_a_rewards_pictures_in_order_and_not_what_was_judged(tmp_path):
    p = Pictures(tmp_path / "pictures")
    p.reward(animals=("a02",), confidence=0.876).reward("nobody", (), None).reward("not_judged", (), None, reason="view_blocked", session="secret")
    sample(p, tmp_path)
    page = (tmp_path / "work" / "page.html").read_text()
    for told in ("0.876", "view_blocked", "not_judged", "secret", "confidence"):
        assert told not in page
    rewards = shown(tmp_path)
    assert len(rewards) == 3 and all(set(r) == {"number", "pictures"} for r in rewards.values())
    for number, r in rewards.items():
        assert len(r["pictures"]) == 3 and [q["ms"] for q in r["pictures"]] == [0, 200, 400]
        assert all(q["src"].startswith("file://") and q["src"].endswith(".jpg") for q in r["pictures"])
        assert str(truth(tmp_path)[number]["dose_at"] // S * 30) in r["pictures"][0]["src"]
    assert "http://" not in page and "https://" not in page


def test_the_same_number_in_another_session_or_after_a_restart_is_another_reward(tmp_path):
    p = Pictures(tmp_path / "pictures")
    p.reward(n=1, session="s1").reward(n=1, session="s2")
    p.at = 100 * S                                                          # the computer started again: its clock too
    p.reward(n=1, session="s3", zero=ZERO + 7200 * S, day="2027-01-16", pictures=2)
    sample(p, tmp_path)
    assert sorted(len(r["pictures"]) for r in shown(tmp_path).values()) == [2, 3, 3]


def test_a_reward_over_midnight_has_the_pictures_of_both_days(tmp_path):
    p = Pictures(tmp_path / "pictures").reward(pictures=4)
    p.kept["2027-01-16"] = [p.kept["2027-01-15"].pop()]
    p.rows["2027-01-16"] = []
    folder = p.write()
    [last] = [f for f in (folder / "2027-01-15").glob("*.jpg") if f.name.endswith(f"{p.kept['2027-01-16'][0][1]:08d}.jpg")]
    last.rename(folder / "2027-01-16" / last.name)
    drank.sample(folder, tmp_path / "work", animals=IDS, rewards=9, seed=1)
    [r] = shown(tmp_path).values()
    assert len(r["pictures"]) == 4


def test_the_sample_is_by_chance_and_the_same_for_the_same_seed(tmp_path):
    p = Pictures(tmp_path / "pictures")
    for k in range(60):
        p.reward(day=f"2027-01-{15 + k // 20}")
    told = sample(p, tmp_path, rewards=20)
    first = [r["dose_at"] for r in truth(tmp_path).values()]
    assert len(first) == 20 and first != sorted(first) and "20 of 60" in told
    (tmp_path / "work").rename(tmp_path / "one")
    sample(p, tmp_path, rewards=20)
    assert [r["dose_at"] for r in truth(tmp_path).values()] == first
    (tmp_path / "work").rename(tmp_path / "two")
    sample(p, tmp_path, rewards=20, seed=2)
    assert [r["dose_at"] for r in truth(tmp_path).values()] != first


def test_rewards_nobody_can_check_are_counted_and_left_out(tmp_path):
    p = Pictures(tmp_path / "pictures").reward().reward(pictures=0).reward(heard="yes")
    told = sample(p, tmp_path)
    assert len(shown(tmp_path)) == 1 and "1 with no pictures" in told


def test_a_torn_row_is_passed_over(tmp_path):
    p = Pictures(tmp_path / "pictures").reward().reward()
    with (p.write() / "2027-01-15" / "judged.csv").open("a") as file:
        file.write("18000")
    drank.sample(tmp_path / "pictures", tmp_path / "work", animals=IDS, rewards=9, seed=1)
    assert len(shown(tmp_path)) == 2


@pytest.mark.parametrize("result, animals, unknown, seen, right", [
    ("animal", ("a01",), False, "a01", True), ("animal", ("a01",), False, "a02", False), ("animal", ("a01",), False, "a01 a02", False),
    ("animal", ("a01",), False, "a01 ?", False), ("animal", ("a01",), False, "?", False), ("animal", ("a01",), False, "nobody", False),
    ("animal", ("a01", "a02"), False, "a02 a01", True), ("animal", ("a01", "a02"), False, "a01", False),
    ("animal", ("a01",), True, "a01 a03", True), ("animal", ("a01",), True, "a01 ?", True), ("animal", ("a01",), True, "a01", False), ("animal", ("a01",), True, "a02 a03", False),
    ("nobody", (), False, "nobody", True), ("nobody", (), False, "a01", False), ("nobody", (), False, "?", False)])
def test_what_counts_as_right(result, animals, unknown, seen, right):
    assert drank.right(result, animals, unknown, frozenset(seen.split())) is right


def test_the_report_counts_right_and_wrong_at_each_threshold(tmp_path):
    p = Pictures(tmp_path / "pictures")
    for _ in range(40):
        p.reward(animals=("a01",), confidence=0.99)
    for _ in range(10):
        p.reward(animals=("a02",), confidence=0.6)
    for _ in range(8):
        p.reward("nobody", (), None)
    for _ in range(5):
        p.reward("not_judged", (), None, reason="unsure", day="2027-01-16")
    sample(p, tmp_path)
    one = answer(tmp_path, lambda r: {"a01": "a01", "a02": "a03" if r["n"] % 2 else "a02"}.get(r["animal"], "nobody" if r["result"] == "nobody" and r["n"] % 8 else "a01"))
    report = drank.report(tmp_path / "work", [one])
    rows = {r["Threshold"]: r for r in table(report, "When it named an animal")}
    assert [rows["0"][k] for k in ("Named", "Right", "Wrong")] == ["50", "45", "5"]
    assert [rows["0.8"][k] for k in ("Named", "Right", "Wrong")] == ["40", "40", "0"]
    assert rows["0.8"]["Wrong, at most"] == "8.8%"                              # Wilson's upper bound for 0 of 40, 95% both sides
    [nobody] = table(report, "When it said that nobody drank")
    assert [nobody[k] for k in ("Said", "Right", "Wrong")] == ["8", "7", "1"]
    [left] = table(report, "When it could not judge")
    assert (left["Reason"], left["Rewards"], left["An animal could be named by a person"]) == ("unsure", "5", "5")
    assert "2 days" in report


def test_each_wrong_answer_is_listed_with_its_number_and_a_link(tmp_path):
    p = Pictures(tmp_path / "pictures").reward(animals=("a01",), confidence=0.93).reward(animals=("a02",))
    sample(p, tmp_path)
    report = drank.report(tmp_path / "work", [answer(tmp_path, lambda r: "a02")])
    [row] = table(report, "Each wrong answer")
    assert (row["Said"], row["Seen"], row["Confidence"]) == ("a01", "a02", "0.93") and "file://" in row["First picture"]


def test_what_a_person_cannot_tell_or_two_see_differently_is_not_counted(tmp_path):
    p = Pictures(tmp_path / "pictures")
    for _ in range(10):
        p.reward()
    sample(p, tmp_path)
    one = answer(tmp_path, lambda r: "unclear" if r["n"] == 1 else "a01" if r["n"] < 9 else None, by="kk")
    two = answer(tmp_path, lambda r: "a02" if r["n"] == 2 else "a01" if r["n"] < 6 else None, by="ab")
    report = drank.report(tmp_path / "work", [one, two])
    assert table(report, "When it named an animal")[0]["Named"] == "6"            # 3 to 8; 1 has an "unclear", 2 is seen two ways, 9 and 10 nobody looked at
    assert "2 rewards nobody has looked at" in report and "1 that a person could not tell" in report and "1 that two people saw differently" in report
    assert "of 4 that two people could tell, they agreed on 3" in report


@pytest.mark.parametrize("change, why", [
    (lambda s: s.replace(",a01", ",a09"), "a09"), (lambda s: s.replace(",a01", ",nobody a01"), "nobody"), (lambda s: s.replace(",a01", ","), "row"),
    (lambda s: re.sub(r"\n[0-9a-f]+,", "\nother,", s), "another sample"), (lambda s: s.replace("kk,", "kk,9"), "9"), (lambda s: s + s.splitlines()[1] + "\n", "twice")])
def test_answers_that_make_no_sense_are_refused(tmp_path, change, why):
    p = Pictures(tmp_path / "pictures").reward()
    sample(p, tmp_path)
    path = answer(tmp_path, lambda r: "a01")
    path.write_text(change(path.read_text().replace("\r\n", "\n")))
    with pytest.raises(drank.Refused, match=why):
        drank.report(tmp_path / "work", [path])


def test_it_never_writes_over_a_folder_and_names_a_wrong_one(tmp_path):
    p = Pictures(tmp_path / "pictures").reward()
    sample(p, tmp_path)
    with pytest.raises(drank.Refused, match="work"):
        sample(p, tmp_path)
    (tmp_path / "empty").mkdir()
    with pytest.raises(drank.Refused, match="judged.csv"):
        drank.sample(tmp_path / "empty", tmp_path / "other", animals=IDS, rewards=9, seed=1)
    assert not (tmp_path / "other").exists()


def test_an_animal_the_person_could_not_have_chosen_is_refused(tmp_path):
    p = Pictures(tmp_path / "pictures").reward(animals=("a07",))
    with pytest.raises(drank.Refused, match="a07"):
        sample(p, tmp_path)


def test_the_camera_programs_own_files_are_read(tmp_path):
    from camera_build import ROOT
    source = (ROOT / "camera" / "src" / "unheard.cpp").read_text()
    assert f'"{JUDGED}"' in source and f'"{",".join(drank.JUDGED)}"' in source
    assert '"run,frame,mono_ns,utc_ns,why,reward"' in (ROOT / "camera" / "src" / "keep.cpp").read_text()


def test_an_answers_file_saved_by_a_spreadsheet_loses_no_answer(tmp_path):
    p = Pictures(tmp_path / "pictures").reward().reward()
    sample(p, tmp_path)
    path = answer(tmp_path, lambda r: "a01")
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes().rstrip())           # a mark before the first line, and no end to the last
    assert table(drank.report(tmp_path / "work", [path]), "When it named an animal")[0]["Named"] == "2"


@pytest.mark.parametrize("text", [None, "", "work;by;number;seen\nx;kk;1;a01\n", "work,by,number,seen\nx,kk\n"], ids=["missing", "empty", "semicolons", "short row"])
def test_what_is_not_a_file_of_answers_is_refused_by_name(tmp_path, text):
    p = Pictures(tmp_path / "pictures").reward()
    sample(p, tmp_path)
    if text is not None:
        (tmp_path / "wrong.csv").write_text(text)
    with pytest.raises(drank.Refused, match="wrong.csv"):
        drank.report(tmp_path / "work", [tmp_path / "wrong.csv"])
