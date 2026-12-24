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
    path.write_text("doses,rewards,grams\n" + "".join(f"{k},10,{10 * (a + b * k) + noise * (-1) ** i:.4f}\n" for k in ks for i in range(each)))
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
