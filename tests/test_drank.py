"""Comparing who drank, as the camera program judged it unheard, with what people see (wl_xarcade/faceid/drank.py)."""

import csv
import json
import re

import pytest

from wl_xarcade.faceid import drank

S = 1_000_000_000
ZERO = 1_800_000_000 * S            # UTC when the kiosk's running clock was 0
JUDGED = "utc_ns,session,n,dose_at,result,animal,animals,unknown_drinker,confidence,reason,run,first_frame,last_frame,heard,judged_until,model"
IDS = ["a01", "a02", "a03"]


class Pictures:
    """The camera program's folder: a reward every 20 s, and its pictures 5 a second from 1 s before the dose to 3 s after its end."""

    def __init__(self, folder):
        self.folder, self.at, self.rows, self.count = folder, 100 * S, 0, 0
        self.last = None                # the last row's file, its judged_until and where that is judged to
        self.boot("r1")

    def boot(self, run, zero=ZERO, day="2027-01-15"):
        """The computer started, or only the camera did if `zero` is the same."""
        self.run, self.zero, self.day, self.last = run, zero, day, None
        there = self.folder / day
        there.mkdir(parents=True, exist_ok=True)
        start = {"format": 1, "run": run, "boot_id": f"boot{zero}", "mono_ns": 0, "utc_ns": zero, "width": 64, "height": 48}
        (there / f"20270115T000000Z-{run}.csv").write_text("# " + json.dumps({"start": start}) + "\nframe,camera_ns,mono_ns,utc_ns,exposure_ns,complete\n")
        return self

    def line(self, name, head, values, day=None):
        path = self.folder / (day or self.day) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(head + "\n")
        with path.open("a") as file:
            file.write(",".join(map(str, values)) + "\n")

    def reward(self, result="animal", animals=("a01",), confidence=0.97, *, n=None, session="s1", unknown=False, reason="", heard="no", after=20.0, row=True,
               lasts=0.4, end=True, model="m1", late=4.0, pictures=(-1.0, 3.4), but=()):
        self.at += round(after * S)
        self.rows += 1
        self.n = n or self.rows
        at, until = self.at, self.at + (round(lasts * S) if end else 30 * S) + 3 * S
        if self.last and self.last[1] >= at:                                    # the next reward cuts the last one's time short
            file, was = self.last
            file.write_text(file.read_text().replace(f",no,{was},", f",no,{at - 1},"))
        self.last = None
        if row:
            self.line("judged.csv", JUDGED, [self.zero + at + round(late * S), session, self.n, at, result, animals[0] if result == "animal" else "", " ".join(animals),
                                             "yes" if unknown else "no", confidence if result == "animal" else "", reason, self.run, 1, 9, heard, "" if reason == "restarted" else until, model])
            self.last = (self.folder / self.day / "judged.csv", until)
        for k in range(round(pictures[0] * 5), round(pictures[1] * 5) + 1):
            if k / 5 not in but:
                self.picture(at + k * S // 5, self.n)
        return self

    def picture(self, mono, n, day=None):
        self.count += 1
        self.line("kept.csv", "run,frame,mono_ns,utc_ns,why,reward", [self.run, self.count, mono, self.zero + mono, "reward", n], day)
        (self.folder / (day or self.day) / f"{self.run}-{self.count:08d}.jpg").write_bytes(b"\xff\xd8")


@pytest.fixture
def p(tmp_path):
    return Pictures(tmp_path / "pictures")


def sample(p, tmp_path, rewards=1000, **more):
    return drank.sample(p.folder, tmp_path / "work", **{"animals": IDS, "rewards": rewards, "seed": 1, **more})


def shown(tmp_path):
    """What the page holds for each reward, by its number there."""
    page = (tmp_path / "work" / "page.html").read_text()
    return {r["number"]: r for r in json.loads(re.search(r'<script type="application/json" id="rewards">(.*?)</script>', page, re.S)[1])}


def truth(tmp_path):
    return {r["number"]: r for r in json.loads((tmp_path / "work" / "rewards.json").read_text())["rewards"]}


def answer(tmp_path, seen, by="kk"):
    """`seen`: from a reward's row to what the person marks, None for nothing."""
    path = tmp_path / f"answers-{by}.csv"
    with path.open("w", newline="") as file:
        out = csv.writer(file)
        out.writerow(["work", "by", "number", "seen"])
        work = json.loads((tmp_path / "work" / "rewards.json").read_text())["work"]
        for number, r in truth(tmp_path).items():
            if (what := seen(r)) is not None:
                out.writerow([work, by, number, what])
    return path


def report(tmp_path, *paths):
    return drank.report(tmp_path / "work", list(paths))


def table(report, heading):
    lines = report.split(f"## {heading}\n")[1].split("\n## ")[0].splitlines()
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in lines if line.startswith("|")]
    return [dict(zip(rows[0], r)) for r in rows[2:]]


# The sample ------------------------------------------------------------------------------------------------------------------------

def test_the_page_shows_a_rewards_pictures_in_order_and_not_what_was_judged(p, tmp_path):
    p.reward(animals=("a02",), confidence=0.876).reward("nobody", ()).reward("not_judged", (), reason="view_blocked", session="secret")
    sample(p, tmp_path)
    page = (tmp_path / "work" / "page.html").read_text()
    for told in ("0.876", "view_blocked", "not_judged", "secret", "confidence", "m1"):
        assert told not in page
    rewards = shown(tmp_path)
    assert len(rewards) == 3 and all(set(r) == {"number", "pictures"} for r in rewards.values())
    for r in rewards.values():
        assert [q["ms"] for q in r["pictures"]] == list(range(0, 3401, 200))        # from the dose to 3 s after its end
        assert all(q["src"].startswith("file://") and q["src"].endswith(".jpg") for q in r["pictures"])
    assert "http://" not in page and "https://" not in page


def test_only_the_time_that_was_judged_is_shown_not_the_next_rewards(p, tmp_path):
    p.reward().reward(after=2.0)
    sample(p, tmp_path)
    ends = {truth(tmp_path)[n]["n"]: r["pictures"][-1]["ms"] for n, r in shown(tmp_path).items()}
    assert ends == {1: 1800, 2: 3400}


def test_the_next_reward_ends_the_pictures_though_it_never_got_a_row(p, tmp_path):
    p.reward().reward(after=2.0, row=False)
    sample(p, tmp_path)
    [r] = shown(tmp_path).values()
    assert r["pictures"][-1]["ms"] == 1800


def test_a_reward_written_twice_is_taken_once_as_it_was_first_judged(p, tmp_path):
    p.reward()
    p.line("judged.csv", JUDGED, [p.zero + p.at + 9 * S, "s1", 1, p.at, "not_judged", "", "", "no", "", "restarted", "r1", "", "", "no", "", "m1"])
    told = sample(p, tmp_path)
    assert "1 of 1" in told and truth(tmp_path)[1]["result"] == "animal"


def test_what_was_left_out_is_told_with_what_the_program_said_of_it(p, tmp_path):
    p.reward().reward(pictures=(-1.0, 2.0)).reward("not_judged", (), reason="camera_stopped", pictures=(-1.0, 1.0)).reward("not_judged", (), reason="restarted")
    told = sample(p, tmp_path)
    got = report(tmp_path, answer(tmp_path, lambda r: "a01"))
    for text in (told, got):
        assert "3 with too few pictures (1 animal, 1 camera_stopped, 1 restarted)" in text


def test_a_file_of_another_time_does_not_stop_the_days_asked_for(p, tmp_path):
    p.boot("r0", day="2027-01-14").line("judged.csv", "old,columns", [1, 2])
    p.boot("r1").reward()
    sample(p, tmp_path, first="2027-01-15")
    got = report(tmp_path, answer(tmp_path, lambda r: "a01"))
    assert "days asked for: from 2027-01-15" in got


def test_a_reward_that_has_no_row_lends_its_pictures_to_no_other(p, tmp_path):
    """One still open when its session ended, and the next session's first, with the same number."""
    p.reward(n=1, row=False).reward(n=1, session="s2", after=5.0)
    sample(p, tmp_path)
    [r] = shown(tmp_path).values()
    assert r["pictures"][0]["ms"] == 0 and len(r["pictures"]) == 18


def test_another_start_of_the_computer_is_told_apart_by_its_log(p, tmp_path):
    p.reward(n=1)
    p.at = 100 * S
    p.boot("r2", zero=ZERO + 300 * S).reward(n=1, pictures=(-1.0, 3.6))            # the same number at the same time of the running clock
    sample(p, tmp_path)
    assert sorted(len(r["pictures"]) for r in shown(tmp_path).values()) == [18, 18]
    assert all(len({q["src"].rpartition("/")[2][:2] for q in r["pictures"]}) == 1 for r in shown(tmp_path).values())


def test_a_judgment_written_long_after_its_reward_still_has_its_pictures(p, tmp_path):
    p.reward(late=3000.0)
    sample(p, tmp_path)
    assert len(shown(tmp_path)) == 1


def test_a_reward_over_midnight_has_the_pictures_of_both_days(p, tmp_path):
    p.reward(pictures=(-1.0, 1.0))
    for k in range(6, 18):
        p.picture(p.at + k * S // 5, 1, day="2027-01-16")
    sample(p, tmp_path)
    [r] = shown(tmp_path).values()
    assert len(r["pictures"]) == 18


@pytest.mark.parametrize("how", [{"pictures": (-1.0, -0.4)}, {"pictures": (1.4, 3.4)}, {"pictures": (-1.0, 2.0)}, {"but": (1.0, 1.2, 1.4, 1.6, 1.8)}],
                         ids=["before only", "a late start", "an early end", "a gap"])
def test_a_reward_whose_time_is_not_covered_by_pictures_is_left_out_and_counted(p, tmp_path, how):
    p.reward().reward(**how)
    told = sample(p, tmp_path)
    assert len(shown(tmp_path)) == 1 and "1 with too few pictures" in told
    assert "1 with too few pictures" in report(tmp_path, answer(tmp_path, lambda r: "a01"))


def test_a_reward_with_no_end_is_judged_for_33_s(p, tmp_path):
    p.reward(end=False, pictures=(-1.0, 33.0)).reward(end=False, pictures=(-1.0, 30.0), after=60)
    sample(p, tmp_path)
    [r] = shown(tmp_path).values()
    assert r["pictures"][-1]["ms"] == 33000


def test_the_sample_is_by_chance_and_the_same_for_the_same_seed(p, tmp_path):
    for _ in range(40):
        p.reward()
    told = sample(p, tmp_path, rewards=20)
    first = [r["dose_at"] for r in truth(tmp_path).values()]
    assert len(first) == 20 and first != sorted(first) and "20 of 40" in told
    (tmp_path / "work").rename(tmp_path / "one")
    sample(p, tmp_path, rewards=20)
    assert [r["dose_at"] for r in truth(tmp_path).values()] == first
    (tmp_path / "work").rename(tmp_path / "two")
    sample(p, tmp_path, rewards=20, seed=2)
    assert [r["dose_at"] for r in truth(tmp_path).values()] != first


def test_two_models_are_never_counted_together(p, tmp_path):
    p.reward().boot("r2", day="2027-01-16").reward(model="m2").reward(model="m2")
    with pytest.raises(drank.Refused, match="m1, m2"):
        sample(p, tmp_path)
    sample(p, tmp_path, model="m2")
    assert len(shown(tmp_path)) == 2
    assert "m2" in report(tmp_path, answer(tmp_path, lambda r: "a01"))
    with pytest.raises(drank.Refused, match="m3"):
        drank.sample(p.folder, tmp_path / "other", animals=IDS, rewards=9, seed=1, model="m3")


def test_days_may_be_chosen_and_the_report_counts_each(p, tmp_path):
    p.reward().boot("r2", day="2027-01-16").reward().reward().boot("r3", day="2027-01-17").reward()
    sample(p, tmp_path, first="2027-01-15", last="2027-01-16")
    got = report(tmp_path, answer(tmp_path, lambda r: "a01"))
    assert [(r["Day"], r["Rewards"]) for r in table(got, "Each day")] == [("2027-01-15", "1"), ("2027-01-16", "2")]


def test_a_reward_that_was_heard_and_a_torn_row_are_passed_over(p, tmp_path):
    p.reward().reward(heard="yes")
    with (p.folder / p.day / "judged.csv").open("a") as file:
        file.write("18000")
    sample(p, tmp_path)
    assert len(shown(tmp_path)) == 1


@pytest.mark.parametrize("wrong, why", [({"rewards": 0}, "rewards"), ({"rewards": -1}, "rewards"), ({"animals": ["a01", "nobody"]}, "nobody"),
                                        ({"animals": ["a01", "unclear"]}, "unclear"), ({"animals": ["A 1"]}, "A 1"), ({"animals": ["a02"]}, "a01")])
def test_a_sample_that_makes_no_sense_is_refused(p, tmp_path, wrong, why):
    p.reward()
    with pytest.raises(drank.Refused, match=why):
        sample(p, tmp_path, **wrong)
    assert not (tmp_path / "work").exists()


@pytest.mark.parametrize("name", ["kept.csv", "judged.csv"])
def test_a_damaged_number_is_refused_by_its_file(p, tmp_path, name):
    p.reward()
    path = p.folder / p.day / name
    path.write_text(path.read_text().replace(str(p.at), "12x", 1) if name == "judged.csv" else path.read_text().replace("r1,1,", "r1,x,", 1))
    with pytest.raises(drank.Refused, match=name):
        sample(p, tmp_path)


def test_it_never_writes_over_a_folder_and_names_a_wrong_one(p, tmp_path):
    p.reward()
    sample(p, tmp_path)
    with pytest.raises(drank.Refused, match="work"):
        sample(p, tmp_path)
    (tmp_path / "empty").mkdir()
    with pytest.raises(drank.Refused, match="judged.csv"):
        drank.sample(tmp_path / "empty", tmp_path / "other", animals=IDS, rewards=9, seed=1)
    assert not (tmp_path / "other").exists()


# The report ------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("claim, animals, unknown, seen, right", [
    ("animal", ("a01",), False, "a01", True), ("animal", ("a01",), False, "a02", False), ("animal", ("a01",), False, "a01 a02", False),
    ("animal", ("a01",), False, "a01 ?", False), ("animal", ("a01",), False, "?", False), ("animal", ("a01",), False, "nobody", False),
    ("nobody", (), False, "nobody", True), ("nobody", (), False, "a01", False), ("nobody", (), False, "?", False),
    ("several", ("a01", "a02"), False, "a02 a01", True), ("several", ("a01", "a02"), False, "a01", False), ("several", ("a01", "a02"), False, "a01 a02 a03", False),
    ("several", ("a01",), True, "a01 a03", True), ("several", ("a01",), True, "a01 ?", True), ("several", ("a01",), True, "a01", False),
    ("several", ("a01",), True, "a02 a03", False), ("several", (), True, "a01", False),
    ("not_enrolled", (), True, "?", True), ("not_enrolled", (), True, "a01", False), ("not_enrolled", (), True, "nobody", False)])
def test_what_counts_as_right(claim, animals, unknown, seen, right):
    assert drank.right(claim, animals, unknown, frozenset(seen.split())) is right


def test_the_report_counts_right_and_wrong_at_each_threshold(p, tmp_path):
    for _ in range(40):
        p.reward(animals=("a01",), confidence=0.99)
    for _ in range(10):
        p.reward(animals=("a02",), confidence=0.6)
    for _ in range(8):
        p.reward("nobody", ())
    for _ in range(5):
        p.reward("not_judged", (), reason="unsure", unknown=True)
    sample(p, tmp_path)
    got = report(tmp_path, answer(tmp_path, lambda r: {"a01": "a01", "a02": "a03" if r["n"] % 2 else "a02"}.get(
        r["animal"], "nobody" if r["result"] == "nobody" and r["n"] % 8 else "a01")))
    rows = {r["Threshold"]: r for r in table(got, "When it named an animal")}
    assert [rows["0"][k] for k in ("Named", "Right", "Wrong")] == ["50", "45", "5"]
    assert [rows["0.8"][k] for k in ("Named", "Right", "Wrong")] == ["40", "40", "0"]
    assert rows["0.8"]["Wrong, at most"] == "8.8%"                              # Wilson's upper bound for 0 of 40, 95% both sides
    [nobody] = table(got, "When it said that nobody drank")
    assert [nobody[k] for k in ("Said", "Right", "Wrong")] == ["8", "7", "1"]
    [left] = table(got, "When it could not judge")
    assert (left["Reason"], left["Rewards"], left["A person could name an animal"]) == ("unsure", "5", "5")


def test_a_wrong_several_is_a_wrong_answer(p, tmp_path):
    """It is `not_judged`, but it says who drank, and the reward may be credited to nobody for it."""
    p.reward("not_judged", ("a01", "a02"), reason="several").reward("not_judged", (), reason="not_enrolled", unknown=True)
    sample(p, tmp_path)
    got = report(tmp_path, answer(tmp_path, lambda r: "a03"))
    assert {r["It said"]: (r["Said"], r["Wrong"]) for r in table(got, "When it said that several, or a stranger, drank")} == {
        "several": ("1", "1"), "not_enrolled": ("1", "1")}
    assert sorted(r["Said"] for r in table(got, "Each wrong answer")) == ["?", "a01 a02"]
    assert "## When it could not judge\n\nNever." in got


def test_a_persons_unclear_never_hides_a_mistake_another_saw(p, tmp_path):
    for _ in range(30):
        p.reward(confidence=0.99)
    sample(p, tmp_path)
    one = answer(tmp_path, lambda r: "a02" if r["n"] <= 4 else "a01", by="kk")
    two = answer(tmp_path, lambda r: "unclear" if r["n"] <= 4 else "a01", by="ab")
    for order in ([one, two], [two, one]):
        got = report(tmp_path, *order)
        row = table(got, "When it named an animal")[-1]
        assert [row[k] for k in ("Named", "Right", "Wrong")] == ["30", "26", "4"] and len(table(got, "Each wrong answer")) == 4


def test_what_nobody_can_settle_is_counted_beside_each_threshold_and_listed(p, tmp_path):
    for _ in range(10):
        p.reward(confidence=0.99)
    p.reward("nobody", ())
    sample(p, tmp_path)
    order = [r["n"] for r in truth(tmp_path).values()]
    skipped = next(n for n in order[:5] if n != 11)                             # with others answered after it
    unclear, differ = [n for n in order if n not in (skipped, 11)][:2]
    one = answer(tmp_path, lambda r: None if r["n"] == skipped else "unclear" if r["n"] in (unclear, 11) else "a01", by="kk")
    two = answer(tmp_path, lambda r: "a02" if r["n"] == differ else None, by="ab")
    got = report(tmp_path, one, two)
    row = table(got, "When it named an animal")[0]
    assert [row[k] for k in ("Named", "Right", "Wrong", "Cannot tell", "Seen differently", "Skipped")] == ["10", "7", "0", "1", "1", "1"]
    assert row["Wrong, if all unsettled are"] == "30.0%"
    assert [table(got, "When it said that nobody drank")[0][k] for k in ("Said", "Right", "Cannot tell")] == ["1", "0", "1"]
    assert {(r["Said"], r["Why"]) for r in table(got, "Each unsettled answer")} == {("a01", "cannot tell"), ("a01", "seen differently"), ("a01", "skipped"), ("nobody", "cannot tell")}


def test_rewards_not_reached_yet_count_for_nothing_since_the_order_is_by_chance(p, tmp_path):
    for _ in range(10):
        p.reward()
    sample(p, tmp_path)
    got = report(tmp_path, answer(tmp_path, lambda r: "a01" if r["number"] <= 6 else None))
    row = table(got, "When it named an animal")[0]
    assert (row["Named"], row["Skipped"]) == ("6", "0") and "4 were not reached" in got


def test_somebody_drank_is_a_mistake_of_nobody_and_settles_no_name(p, tmp_path):
    for _ in range(5):
        p.reward("nobody", ())
    p.reward().reward("not_judged", ("a01", "a02"), reason="several")
    sample(p, tmp_path)
    got = report(tmp_path, answer(tmp_path, lambda r: "nobody" if r["n"] in (1, 2) else "somebody"))
    assert [table(got, "When it said that nobody drank")[0][k] for k in ("Said", "Right", "Wrong", "Cannot tell")] == ["5", "2", "3", "0"]
    assert [table(got, "When it named an animal")[0][k] for k in ("Right", "Wrong", "Cannot tell")] == ["0", "0", "1"]
    assert table(got, "When it said that several, or a stranger, drank")[0]["Cannot tell"] == "1"
    assert [r["Seen"] for r in table(got, "Each wrong answer")] == ["somebody"] * 3


def test_two_people_who_both_contradict_the_program_make_it_wrong_though_they_differ(p, tmp_path):
    for _ in range(6):
        p.reward()
    p.reward("nobody", ())
    sample(p, tmp_path)
    got = report(tmp_path, answer(tmp_path, lambda r: "a02" if r["n"] in (1, 2, 7) else "a01", by="kk"),
                 answer(tmp_path, lambda r: {1: "a03", 2: "a02 a03", 3: "a03", 7: "somebody"}.get(r["n"], "a01"), by="ab"))
    row = table(got, "When it named an animal")[0]
    assert [row[k] for k in ("Named", "Right", "Wrong", "Seen differently")] == ["6", "3", "2", "1"]
    assert table(got, "When it said that nobody drank")[0]["Wrong"] == "1"
    assert sorted(r["Seen"] for r in table(got, "Each wrong answer")) == ["a02 / a02 a03", "a02 / a03", "a02 / somebody"]


def test_the_doubt_of_a_second_person_shows(p, tmp_path):
    for _ in range(6):
        p.reward()
    sample(p, tmp_path)
    got = report(tmp_path, answer(tmp_path, lambda r: "a01", by="kk"), answer(tmp_path, lambda r: "unclear" if r["n"] <= 2 else "a01", by="ab"))
    assert "they agreed on 4" in got and "Of 2 more, one could tell and another could not" in got


def test_people_are_compared_with_each_other(p, tmp_path):
    for _ in range(6):
        p.reward()
    sample(p, tmp_path)
    got = report(tmp_path, answer(tmp_path, lambda r: "a01", by="kk"), answer(tmp_path, lambda r: {1: "a02", 2: "unclear"}.get(r["n"], "a01") if r["n"] < 6 else None, by="ab"))
    assert "Of 4 rewards that two people could tell, they agreed on 3" in got
    assert "Nobody checked a second time" in report(tmp_path, answer(tmp_path, lambda r: "a01", by="kk"))


def test_one_person_is_not_two(p, tmp_path):
    p.reward()
    sample(p, tmp_path)
    with pytest.raises(drank.Refused, match="kk answered reward 1 twice"):
        report(tmp_path, answer(tmp_path, lambda r: "a01", by="kk"), answer(tmp_path, lambda r: "a01", by="KK "))


def test_each_wrong_answer_is_listed_with_its_number_and_a_link(p, tmp_path):
    p.reward(animals=("a01",), confidence=0.93).reward(animals=("a02",))
    sample(p, tmp_path)
    [row] = table(report(tmp_path, answer(tmp_path, lambda r: "a02")), "Each wrong answer")
    assert (row["Said"], row["Seen"], row["Confidence"]) == ("a01", "a02", "0.93") and "file://" in row["First picture"]


@pytest.mark.parametrize("change, why", [
    (lambda s: s.replace(",a01", ",a09"), "a09"), (lambda s: s.replace(",a01", ",nobody a01"), "nobody"), (lambda s: s.replace(",a01", ",somebody a01"), "somebody"), (lambda s: s.replace(",a01", ","), "row"),
    (lambda s: re.sub(r"\n[0-9a-f]+,", "\nother,", s), "another sample"), (lambda s: s.replace("kk,", "kk,9"), "9"), (lambda s: s + s.splitlines()[1] + "\n", "twice")])
def test_answers_that_make_no_sense_are_refused(p, tmp_path, change, why):
    p.reward()
    sample(p, tmp_path)
    path = answer(tmp_path, lambda r: "a01")
    path.write_text(change(path.read_text().replace("\r\n", "\n")))
    with pytest.raises(drank.Refused, match=why):
        report(tmp_path, path)


def test_an_answers_file_saved_by_a_spreadsheet_loses_no_answer(p, tmp_path):
    p.reward().reward()
    sample(p, tmp_path)
    path = answer(tmp_path, lambda r: "a01")
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes().rstrip())           # a mark before the first line, and no end to the last
    assert table(report(tmp_path, path), "When it named an animal")[0]["Named"] == "2"


@pytest.mark.parametrize("text", [None, "", "work;by;number;seen\nx;kk;1;a01\n", "work,by,number,seen\nx,kk\n"], ids=["missing", "empty", "semicolons", "short row"])
def test_what_is_not_a_file_of_answers_is_refused_by_name(p, tmp_path, text):
    p.reward()
    sample(p, tmp_path)
    if text is not None:
        (tmp_path / "wrong.csv").write_text(text)
    with pytest.raises(drank.Refused, match="wrong.csv"):
        report(tmp_path, tmp_path / "wrong.csv")


def test_the_camera_programs_own_file_is_read():
    from camera_build import ROOT
    source = (ROOT / "camera" / "src" / "unheard.cpp").read_text()
    assert f'"{JUDGED}"' in source and JUDGED == ",".join(drank.JUDGED)
