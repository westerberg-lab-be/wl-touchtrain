"""The bench's check of the fast pump (wl_xarcade/pump_check.py; docs/bench-day.md, step 13a), on recordings made by the simulated pump."""

import dataclasses
import json

import pytest
from fast_rig import Rig

from wl_xarcade import pump_check as pc
from wl_xarcade.bridge.fast_pump import MS
from wl_xarcade.bridge.protocol import RewardEnd

GPIO = {"rwd_cmd": 20, "rwd_dlvr": 23, "lick": 24}
HEADER = {"schema_version": 1, "gpio_map": GPIO, "process_uuid": "p1"}
PLAN = [1, 1, 2, 3, 15, 17, 40]


@pytest.fixture(scope="module")
def recorded():
    """What the recorder and `bench series` would have written: (edges, results)."""
    r = Rig(5).open()
    for n, k in enumerate(PLAN, 1):
        r.dose(n, k)
        r.run(k * 75 + 450)
    edges, before = [], (0, 1)
    for inp, out in r.log:
        now = (int(out.dose_mcu), int(inp.witness_high))
        edges += [(inp.now_us, GPIO[line], b) for line, a, b in zip(("rwd_cmd", "rwd_dlvr"), before, now) if a != b]
        before = now
    return edges, [{**dataclasses.asdict(x), "end": x.end.name, "fw": 1} for x in r.results()]


def check(tmp_path, edges, results, header=HEADER, more=(), need=None, **given):
    seg, series = tmp_path / "seg-0.log", tmp_path / "series.jsonl"
    seg.write_text("\n".join([json.dumps(header), *(f"E,{t},{g},{v}" for t, g, v in edges), *more]) + "\n")
    series.write_text("".join(json.dumps(x) + "\n" for x in results))
    return pc.check(series, [seg], need=need or {k: PLAN.count(k) for k in PLAN}, pump_given=given.pop("pump_given", sum(PLAN)), **given)


def test_a_good_recording_passes_and_says_what_is_still_open(tmp_path, recorded):
    c = check(tmp_path, *recorded)
    assert c.problems == []
    assert {row.what for row in c.rows if row.n} == {row.what for row in c.rows}
    text = pc.report(c)
    assert "**No problem in what was measured.**" in text and "signal generator" in text and "weigh" in text.lower()


def test_every_dark_is_measured_against_the_limit_the_board_used(tmp_path, recorded):
    rows = {row.what: row for row in check(tmp_path, *recorded).rows}
    assert sum(row.n for what, row in rows.items() if what.startswith("Dark,")) == sum(PLAN)
    assert 79 <= rows["Dark, a single dose"].least and rows["Dark, a single dose"].most <= 84.1 and rows["Dark, a single dose"].n == 2
    assert 36 <= rows["Dark, a middle dose"].least and rows["Dark, a middle dose"].most <= 39.1
    assert 94 <= rows["Dark, the first after the rest"].least <= 99 and rows["Dark, the first after the rest"].n == 3
    assert 22.3 <= rows["Light between two doses of a run"].least <= 22.6


def moved(edges, which, by_us):
    """The light's edges with one kind of dark made longer or shorter, by moving its end."""
    dark, out = None, []
    for t, g, v in edges:
        if g == GPIO["rwd_dlvr"]:
            if v:
                dark = t
            elif dark is not None and which(t - dark):
                t += by_us
        out.append((t, g, v))
    return sorted(out)


def test_a_time_close_to_its_limit_fails(tmp_path, recorded):
    edges, results = recorded
    c = check(tmp_path, moved(edges, lambda d: 36 * MS <= d <= 39.5 * MS, -6 * MS), results)
    assert any("a middle dose" in p and "less than 3 ms" in p for p in c.problems), c.problems


@pytest.mark.parametrize("spoil, says", [
    (lambda e, r: r[3].update(confirmed=2), "reward 4: the board confirmed 2 doses, and its own rule on the recording gives 3"),
    (lambda e, r: r[3].update(end="WENT_DARK"), "reward 4 ended WENT_DARK"),
    (lambda e, r: r[3].update(odd_darks=1), "reward 4: 1 odd darks"),
    (lambda e, r: e.remove(next(x for x in e if x[1:] == (20, 1))), "the recorder saw 78 pulses"),
    (lambda e, r: r.pop(), "the recorder saw 79 pulses"),
], ids=["confirmed", "end", "odd", "a pulse not recorded", "a result missing"])
def test_what_does_not_agree_is_told(tmp_path, recorded, spoil, says):
    edges, results = list(recorded[0]), [dict(x) for x in recorded[1]]
    spoil(edges, results)
    c = check(tmp_path, edges, results)
    assert any(says in p for p in c.problems), c.problems


@pytest.mark.parametrize("pulse, says", [(lambda t, v: t + (0 if v else 1500), "pulse of 11.5 ms"), (lambda t, v: t - (0 if v else 1500), "pulse of 8.5 ms")])
def test_a_pulse_of_the_wrong_length_is_told(tmp_path, recorded, pulse, says):
    edges = sorted((pulse(t, v) if g == GPIO["rwd_cmd"] else t, g, v) for t, g, v in recorded[0])
    assert any(says in p for p in check(tmp_path, edges, recorded[1]).problems)


def test_the_pumps_own_total_must_agree_and_must_be_given(tmp_path, recorded):
    assert any("the pump says it gave 78" in p for p in check(tmp_path, *recorded, pump_given=78).problems)
    c = check(tmp_path, *recorded, pump_given=None)
    assert c.problems == [] and any("pump's own total" in o for o in c.open)


@pytest.mark.parametrize("header, more, says", [
    (HEADER, ("L,40400,E,23,2,exact,buffer_overflow,40100,40400",), "lost edges"),
    (HEADER, ("L,40400,E,,2,at_least,buffer_overflow,40100,40400",), "lost edges"),
    ({**HEADER, "gpio_map": {"rwd_cmd": 20}}, (), "no line rwd_dlvr"),
    ({**HEADER, "schema_version": 2}, (), "format 2"),
])
def test_a_recording_that_can_not_be_trusted_is_refused(tmp_path, recorded, header, more, says):
    with pytest.raises(pc.Unusable, match=says):
        check(tmp_path, *recorded, header=header, more=more)


def test_a_loss_on_another_line_does_not_matter_and_a_torn_last_line_is_left_out(tmp_path, recorded):
    c = check(tmp_path, *recorded, more=("L,40400,E,24,2,exact,buffer_overflow,40100,40400", "L,1,W,,3,at_least,desync,1,", "W,5,7", "B,6,8", "T,x"))
    assert c.problems == []
    seg = tmp_path / "seg-0.log"
    seg.write_text(seg.read_text() + "E,999999999,20,1")
    assert pc.check(tmp_path / "series.jsonl", [seg], need={1: 1}, pump_given=79).problems == []


def test_segments_of_two_recorder_runs_have_no_common_clock(tmp_path, recorded):
    check(tmp_path, *recorded)
    other = tmp_path / "seg-1.log"
    other.write_text(json.dumps({**HEADER, "process_uuid": "p2"}) + "\n")
    with pytest.raises(pc.Unusable, match="two runs of the recorder"):
        pc.check(tmp_path / "series.jsonl", [tmp_path / "seg-0.log", other], need={1: 1}, pump_given=79)


def test_too_few_rewards_of_a_size_is_told(tmp_path, recorded):
    c = check(tmp_path, *recorded, need={1: 20, 137: 5})
    assert "2 rewards of 1, and 20 are asked for" in c.problems and "0 rewards of 137, and 5 are asked for" in c.problems


def weights(tmp_path, a, b, noise=0.0, ks=(1, 2, 3, 15, 137), each=4):
    path = tmp_path / "w.csv"
    n = {137: 1}                    # the largest one at a time, as the page has it
    path.write_text("doses,rewards,grams\n" + "".join(f"{k},{n.get(k, 10)},{n.get(k, 10) * (a + b * k + noise / 10 * (-1) ** i):.4f}\n" for k in ks for i in range(each)))
    return path


def test_the_weighing_gives_both_parts(tmp_path):
    w = pc.weigh(weights(tmp_path, 0.012, 0.0651, noise=0.002))
    assert w.a == pytest.approx(0.012, abs=0.001) and w.b == pytest.approx(0.0651, abs=0.0001) and w.problems == []
    assert w.reward(137) == pytest.approx(0.012 + 137 * 0.0651, abs=0.01)


@pytest.mark.parametrize("a, b, noise, says", [
    (0.0, 0.0731, 0, "137 doses can be 10.0"), (0.0, 0.0729, 0, "275 doses can be 20.0"), (0.0, 0.0725, 0.6, "137 doses can be 10")])
def test_a_dose_too_big_fails_with_the_fits_doubt_counted_against_it(tmp_path, a, b, noise, says):
    assert any(says in p for p in pc.weigh(weights(tmp_path, a, b, noise)).problems)


def test_a_size_that_was_not_weighed_or_does_not_fit_the_line_is_told(tmp_path):
    assert "no weighing of 137 doses" in " ".join(pc.weigh(weights(tmp_path, 0, .065, ks=(1, 2, 3, 15))).problems)
    path = weights(tmp_path, 0.0, 0.065)
    path.write_text(path.read_text().replace("3,10,1.9500", "3,10,2.3500"))
    assert any("3 doses" in p and "the line gives" in p for p in pc.weigh(path).problems)


def test_the_program_ends_with_1_on_a_problem_and_writes_the_report(tmp_path, recorded, capsys):
    check(tmp_path, *recorded)
    args = [str(tmp_path / "series.jsonl"), str(tmp_path / "seg-0.log"), "--pump-given", "79", "--preset", "q250", "--out", str(tmp_path / "r.md")]
    assert pc.main(args) == 1                       # too few rewards for the real thing
    text = (tmp_path / "r.md").read_text()
    assert "q250" in text and "firmware 1" in text and "are asked for" in text
    assert pc.main(args) == 2 and "is there already" in capsys.readouterr().err


def test_from_the_bench_program_to_the_report(tmp_path, monkeypatch):
    """bench series on the fake bridge, a recording of its two lines, and the check of both."""
    from fake_bridge import FakeBridge
    from wl_xarcade import bench
    monkeypatch.setattr(bench, "MINUTE_HOST_S", 0.5)
    series, seg, edges, last = tmp_path / "s.jsonl", tmp_path / "seg-0.log", [], [False, None]
    with FakeBridge() as fake:
        step = fake.pump.step

        def watched(now, line):
            lit = step(now, line)
            for i, (name, level) in enumerate((("rwd_cmd", line), ("rwd_dlvr", not lit))):
                if level != last[i]:
                    edges.append((now, GPIO[name], int(level)))
                    last[i] = level
            return lit
        fake.pump.step = watched
        assert bench.main(["--port", fake.path, "series", "1x2", "2x2", "40x1", "--out", str(series)]) == 0
    seg.write_text("\n".join([json.dumps(HEADER), *(f"E,{t},{g},{v}" for t, g, v in edges)]) + "\n")
    c = pc.check(series, [seg], need={1: 2, 2: 2, 40: 1}, pump_given=46)
    assert c.problems == [] and sum(w.n for w in c.rows if w.what.startswith("Dark,")) == 46


def with_light(edges, *more):
    """The recording with more edges of the light's line in it."""
    return sorted([*edges, *((t, GPIO["rwd_dlvr"], v) for t, v in more)])


def dark(edges, n):
    """When the n-th dark of the pump began and ended."""
    light = [(t, v) for t, g, v in edges if g == GPIO["rwd_dlvr"]]
    starts = [i for i, (t, v) in enumerate(light) if v]
    return light[starts[n]][0], light[starts[n] + 1][0]


def test_a_flash_in_a_dark_is_told_and_does_not_end_it(tmp_path, recorded):
    edges, results = recorded
    start, end = dark(edges, 0)
    c = check(tmp_path, with_light(edges, (start + 20 * MS, 0), (start + 30 * MS, 1)), results)
    assert c.problems == [f"the light came on for less than 18 ms 1 times, first at {start + 20 * MS} us"]
    assert c.rows[0].least == pytest.approx((end - start) / 1000, abs=5)


def test_a_dark_that_is_no_dose_is_told(tmp_path, recorded):
    """The fourth dose (the first of reward 3's two, sent already) goes dark 25 ms for nothing first."""
    edges, results = recorded
    start, _ = dark(edges, 2)
    late = [(t + 60 * MS if t >= start and g == GPIO["rwd_dlvr"] else t, g, v) for t, g, v in edges]
    c = check(tmp_path, with_light(late, (start, 1), (start + 25 * MS, 0)), results)
    assert any("darks on the recording are no doses" in p for p in c.problems), c.problems


def test_a_dark_near_the_longest_allowed_is_told(tmp_path, recorded):
    edges, results = recorded
    start, end = dark(edges, 0)                                     # reward 1 is one dose, with 300 ms of light after it
    longer = [(start + 298 * MS if (t, v) == (end, 0) else t, g, v) for t, g, v in edges]
    c = check(tmp_path, longer, results)
    assert any("a single dose" in p and "less than 3 ms" in p for p in c.problems), c.problems


def test_an_edge_that_the_recorder_missed_without_saying_so_is_refused(tmp_path, recorded):
    edges = list(recorded[0])
    edges.remove([e for e in edges if e[1:] == (GPIO["rwd_dlvr"], 0)][5])
    with pytest.raises(pc.Unusable, match="two edges the same way"):
        check(tmp_path, edges, recorded[1])


@pytest.mark.parametrize("change", [{"boot": 5}, {"fw": 2}])
def test_a_board_that_changed_in_between_is_told(tmp_path, recorded, change):
    results = [dict(x) for x in recorded[1]]
    results[-1].update(change)
    assert "the board restarted, or got another firmware, during the series" in check(tmp_path, recorded[0], results).problems


def test_the_fits_doubt_is_the_textbooks(tmp_path):
    """By hand: sizes 1, 2 and 3 once each, 1 g/mL, giving 1, 2 and 4 mL. b 1.5, a -2/3, variance 1/6; of b 1/12, of a 7/18, together -1/6."""
    path = tmp_path / "w.csv"
    path.write_text("doses,rewards,grams\n1,1,1\n2,1,2\n3,1,4\n")
    w = pc.weigh(path)
    assert (w.a, w.b) == (pytest.approx(-2 / 3), pytest.approx(1.5))
    assert w.doubt == (pytest.approx(7 / 18), pytest.approx(1 / 12), pytest.approx(-1 / 6))
    assert w.most(2) == pytest.approx(7 / 3 + 3 * (1 / 18) ** 0.5) and w.most_b == pytest.approx(1.5 + 3 * (1 / 12) ** 0.5)


def test_a_heavier_drink_is_less_volume(tmp_path):
    w = pc.weigh(weights(tmp_path, 0.0, 0.0651), density=1.05)
    assert w.b == pytest.approx(0.062)


def test_two_weighings_of_a_size_are_too_few(tmp_path):
    assert "15 doses were weighed 2 times, and three are asked for" in pc.weigh(weights(tmp_path, 0, .065, each=2)).problems


@pytest.mark.parametrize("a, told", [(0.012, True), (0.0, False)])
def test_the_report_shows_the_owner_a_minute_of_single_doses(tmp_path, recorded, a, told):
    c = check(tmp_path, *recorded)
    c.weighing = pc.weigh(weights(tmp_path, a, 0.0651))
    assert ("for the lab owner to look at" in pc.report(c)) is told and c.weighing.problems == []


@pytest.mark.parametrize("b, code", [(0.065, 0), (0.08, 1)])
def test_a_bad_weighing_alone_ends_with_1(tmp_path, recorded, monkeypatch, capsys, b, code):
    check(tmp_path, *recorded)
    monkeypatch.setattr(pc.check, "__kwdefaults__", {"need": {1: 2}, "pump_given": None})
    args = [str(tmp_path / "series.jsonl"), str(tmp_path / "seg-0.log"), "--preset", "q250", "--weighings", str(weights(tmp_path, 0, b)), "--out", str(tmp_path / "r")]
    assert pc.main(args) == code


def test_two_pulses_too_close_are_told(tmp_path, recorded):
    edges, results = recorded
    line = [(t, v) for t, g, v in edges if g == GPIO["rwd_cmd"]]
    i = min((n for n in range(1, len(line) - 1) if line[n][1] == 0), key=lambda n: line[n + 1][0] - line[n][0])
    fall, rise = line[i][0], line[i + 1][0]
    moved = [(fall + 40 * MS if (t, g, v) == (rise, GPIO["rwd_cmd"], 1) else t, g, v) for t, g, v in edges]
    assert f"only 40.0 ms between two pulses at {fall} us, and the board leaves 50 ms" in check(tmp_path, sorted(moved), results).problems


# Found by the independent review (2026-12-24): each of these passed, or crashed.

def test_a_pump_that_runs_unasked_between_rewards_is_told(tmp_path, recorded):
    edges, results = recorded
    _, end = dark(edges, 0)
    c = check(tmp_path, with_light(edges, (end + 60 * MS, 1), (end + 140 * MS, 0)), results)
    assert "during or after reward 1: 1 darks on the recording are no doses" in c.problems


def test_a_light_that_stays_dark_after_the_last_reward_is_told(tmp_path, recorded):
    edges, results = recorded
    c = check(tmp_path, with_light(edges, (edges[-1][0] + 60 * MS, 1)), results)
    assert any("still dark at the end" in p for p in c.problems), c.problems


def test_what_the_light_does_before_the_first_pulse_is_not_judged(tmp_path, recorded):
    edges, results = recorded
    first = min(t for t, g, v in edges if g == GPIO["rwd_cmd"])
    before = [(t, g, v) for t, g, v in edges if t >= first]          # the light was on already
    assert check(tmp_path, with_light(before, (first - 900 * MS, 1), (first - 400 * MS, 0)), results).problems == []


def test_one_weighed_reward_over_10_ml_fails(tmp_path):
    path = tmp_path / "w.csv"
    small = "".join(f"{k},20,{20 * .0665 * k:.4f}\n" for k in (1, 2, 3, 15) for _ in range(3))
    path.write_text("doses,rewards,grams\n" + small + "137,1,8.80\n137,1,9.00\n137,1,10.05\n")
    problems = pc.weigh(path).problems
    assert any("one weighing of 137 doses gave 10.05 mL a reward" in p for p in problems), problems


def test_large_rewards_that_differ_much_fail_though_the_line_is_good(tmp_path):
    path = tmp_path / "w.csv"
    small = "".join(f"{k},20,{20 * .0665 * k:.4f}\n" for k in (1, 2, 3, 15) for _ in range(9))
    path.write_text("doses,rewards,grams\n" + small + "137,1,8.70\n137,1,9.10\n137,1,9.60\n")
    assert any("137 doses can be 1" in p for p in pc.weigh(path).problems)


@pytest.mark.parametrize("dose", [0.065 / 20, 0.04, 0.09])
def test_a_dose_far_from_what_the_pump_is_built_for_is_told(tmp_path, dose):
    assert any("is grams the total" in p for p in pc.weigh(weights(tmp_path, 0.0, dose)).problems)


@pytest.mark.parametrize("grams", ["inf", "nan"])
def test_a_weight_that_is_no_number_is_refused(tmp_path, grams):
    path = tmp_path / "w.csv"
    path.write_text(f"doses,rewards,grams\n1,1,0.065\n2,1,0.13\n3,1,{grams}\n")
    with pytest.raises(pc.Unusable, match="three weighings"):
        pc.weigh(path)


def test_a_light_just_under_30_ms_is_too_close(tmp_path):
    """Over 30 ms of light the board wants a dark of 60 ms, and a middle dose has 38: that reward would fail."""
    light, at = [], 1_004_000
    for d in (80, 38, 48):                                  # one run of 3, with 29.6 ms of light between
        light += [(at, GPIO["rwd_dlvr"], 1), (at + d * MS, GPIO["rwd_dlvr"], 0)]
        at += d * MS + 29_600
    edges = light + [(p + dt, GPIO["rwd_cmd"], v) for p in (1_000_000, 1_060_000, 1_135_000) for dt, v in ((0, 1), (10 * MS, 0))]
    results = [{"boot": 1, "fw": 1, "reward": 1, "asked": 3, "sent": 3, "confirmed": 3, "end": "DONE", "odd_darks": 0, "odd_lights": 0,
                "first_sent_us": 1_000_000}]
    c = check(tmp_path, sorted(edges), results, need={3: 1}, pump_given=3)
    assert any(p.startswith("Light between two doses of a run: 29.6 to 29.6 ms, less than 3 ms") for p in c.problems), c.problems


def test_a_recorder_that_stamps_a_little_late_does_not_fail_a_good_pump(tmp_path, recorded):
    edges, results = recorded
    late = sorted((t + (i * 7919) % 400, g, v) for i, (t, g, v) in enumerate(edges))
    assert check(tmp_path, late, results).problems == []


def test_a_missing_segment_is_refused(tmp_path, recorded):
    edges, results = recorded
    paths = []
    for n in (0, 2):
        paths.append(tmp_path / f"seg-{n}.log")
        paths[-1].write_text(json.dumps({**HEADER, "segment_index": n}) + "\n")
    (tmp_path / "s").write_text(json.dumps(results[0]) + "\n")
    with pytest.raises(pc.Unusable, match="segment 1 is not among the files"):
        pc.check(tmp_path / "s", paths)


@pytest.mark.parametrize("line", ["E,12,x,1", "E,12", "L,1"])
def test_a_line_that_can_not_be_read_is_refused(tmp_path, recorded, line):
    with pytest.raises(pc.Unusable, match="can't be read"):
        check(tmp_path, *recorded, more=[line])


def test_a_series_file_cut_off_is_refused(tmp_path, recorded):
    check(tmp_path, *recorded)
    series = tmp_path / "series.jsonl"
    series.write_text(series.read_text()[:-20])
    with pytest.raises(pc.Unusable, match="series.jsonl"):
        pc.check(series, [tmp_path / "seg-0.log"])


def test_a_minute_is_judged_by_the_worse_of_the_line_and_the_largest_rewards():
    w = pc.Weighing(0.0, 0.065, [], [], (0.0, 0.0001 ** 2, 0.0), largest=9.98)
    assert w.most_minute == pytest.approx(275 * 9.98 / 137)
    w.largest = 0.0
    assert w.most_minute == pytest.approx(275 * 0.0653)


# Found by the second review (2026-12-24): each of these passed too.

def test_a_dark_longer_than_the_pump_ever_makes_is_told(tmp_path, recorded):
    """The board takes up to 300 ms; wl-xreward says that a healthy pump is never dark for more than 120 ms."""
    c = check(tmp_path, moved(recorded[0], lambda d: 79 * MS <= d <= 84.5 * MS, 50 * MS), recorded[1])
    assert any("a single dose" in p and "120 ms" in p and "fibre or the receiver" in p for p in c.problems), c.problems


def test_times_unlike_those_on_paper_stay_open(tmp_path, recorded):
    """No limit is broken, but the pump is not the one that was calculated."""
    assert not any("on paper" in o for o in check(tmp_path, *recorded).open)
    late = sorted((t + (30 * MS if g == GPIO["rwd_dlvr"] else 0), g, v) for t, g, v in recorded[0])
    c = check(tmp_path, late, recorded[1])
    assert any("From the pulse to the dark" in o and "3 to 5" in o and "on paper" in o for o in c.open), c.open


@pytest.mark.parametrize("preset", ["q200", "q250s50", "banana"])
def test_a_preset_that_the_rule_does_not_fit_is_refused(tmp_path, recorded, capsys, preset):
    check(tmp_path, *recorded)
    out = tmp_path / "r.md"
    assert pc.main([str(tmp_path / "series.jsonl"), str(tmp_path / "seg-0.log"), "--preset", preset, "--out", str(out)]) == 2
    assert "q250" in capsys.readouterr().err and not out.exists()


def test_a_series_file_of_another_run_is_refused(tmp_path, recorded):
    """The same plan, given again: the counts agree and the times between the rewards don't."""
    results = [dict(x) for x in recorded[1]]
    results[3]["first_sent_us"] += 7 * MS
    with pytest.raises(pc.Unusable, match="not of the same run"):
        check(tmp_path, recorded[0], results)


def test_two_clocks_that_run_a_little_apart_are_the_same_run(tmp_path, recorded):
    results = [{**x, "first_sent_us": 5_000_000 + round(x["first_sent_us"] * 1.00005)} for x in recorded[1]]
    assert check(tmp_path, recorded[0], results).problems == []


def test_the_pumps_total_too_high_is_told(tmp_path, recorded):
    assert any("the pump says it gave 80" in p for p in check(tmp_path, *recorded, pump_given=80).problems)


def test_odd_lights_are_told(tmp_path, recorded):
    results = [dict(x) for x in recorded[1]]
    results[3]["odd_lights"] = 1
    assert "reward 4: 1 odd lights" in check(tmp_path, recorded[0], results).problems


def test_the_amounts_asked_for_are_the_pages(tmp_path):
    assert pc.NEED == {1: 20, 2: 20, 3: 20, 15: 20, 17: 20, 40: 20, 137: 5}


def test_a_kind_of_time_that_never_came_is_told(tmp_path):
    r = Rig(5).open()
    r.dose(1, 1)
    r.run(500)
    edges, before = [], (0, 1)
    for inp, out in r.log:
        now = (int(out.dose_mcu), int(inp.witness_high))
        edges += [(inp.now_us, GPIO[line], b) for line, a, b in zip(("rwd_cmd", "rwd_dlvr"), before, now) if a != b]
        before = now
    c = check(tmp_path, edges, [{**dataclasses.asdict(x), "end": x.end.name, "fw": 1} for x in r.results()], need={1: 1}, pump_given=1)
    assert "Dark, the first after the rest: none was seen" in c.problems


def test_the_dark_after_the_rest_is_held_to_its_own_limit(tmp_path, recorded):
    c = check(tmp_path, moved(recorded[0], lambda d: 94 * MS <= d <= 99.5 * MS, -23 * MS), recorded[1])
    assert any("the first after the rest" in p for p in c.problems), c.problems


@pytest.mark.parametrize("density", ["0.9", "1.2"])
def test_a_density_that_is_no_drinks_is_refused(tmp_path, recorded, capsys, density):
    """0.080 g a dose is too much, and looks right with 1.2."""
    check(tmp_path, *recorded)
    assert pc.main([str(tmp_path / "series.jsonl"), str(tmp_path / "seg-0.log"), "--preset", "q250", "--density", density, "--out", str(tmp_path / "r")]) == 2
    assert "density" in capsys.readouterr().err


def weighed_well(tmp_path, a=0.0, b=0.065):
    path = weights(tmp_path, a, b, ks=(1, 2, 3, 15))
    path.write_text(path.read_text() + f"137,1,{a + 137 * b:.4f}\n" * 3)
    return path


def test_the_largest_rewards_are_weighed_one_at_a_time(tmp_path):
    path = weighed_well(tmp_path)
    assert pc.weigh(path).problems == []
    path.write_text(path.read_text().replace(f"137,1,{137 * .065:.4f}", f"137,2,{274 * .065:.4f}"))
    assert any("137" in p and "one at a time" in p for p in pc.weigh(path).problems)


@pytest.mark.parametrize("a, stays", [(0.05, True), (-0.05, True), (0.0, False)])
def test_a_single_dose_unlike_what_the_pump_is_built_for_stays_open_for_the_owner(tmp_path, recorded, a, stays):
    c = check(tmp_path, *recorded)
    c.weighing = pc.weigh(weighed_well(tmp_path, a))
    still = pc.report(c).split("**Still open.")[1].split("| Time |")[0]
    assert ("a single dose gives" in still and "lab owner" in still) is stays


def test_the_clocks_drift_in_a_long_wait_is_the_same_run(tmp_path, recorded):
    """62 s between two rewards, and 100 parts in a million between the clocks: 6 ms."""
    edges, results = recorded
    at = results[4]["first_sent_us"] - 100 * MS
    far = [(t + (62_000 * MS if t > at else 0), g, v) for t, g, v in edges]
    assert check(tmp_path, far, [{**x, "first_sent_us": x["first_sent_us"] + (62_006 * MS + 200 if x["first_sent_us"] > at else 0)} for x in results]).problems == []
