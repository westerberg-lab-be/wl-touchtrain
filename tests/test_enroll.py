"""The enrolling tool (wl_xarcade/faceid/enroll.py), on made-up animals whose answers are known: a kiosk's folders as the camera program
and wl-xcon write them, with a stand-in for kiosk-faces that knows who each picture shows."""

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from PIL import Image

import tiny_networks
from wl_xarcade.faceid import enroll
from wl_xarcade.faceid.model import LENGTH, load_model

S = 1_000_000_000
DAY0 = datetime(2027, 3, 1, 8, 0, tzinfo=timezone.utc)


class Kiosk:
    """Each day is one boot, one run and one session. `show` takes a picture; what it shows is kept for the stand-in."""

    def __init__(self, folder):
        self.pictures, self.sessions, self.shown = folder / "pictures", folder / "sessions", {}
        self.pictures.mkdir()
        self.sessions.mkdir()

    def day(self, k, boot=None, after_s=0.0):
        self.boot_utc = int((DAY0 + timedelta(days=k, seconds=after_s)).timestamp()) * S
        self.mono, self.count = 100 * S, 0
        stamp = datetime.fromtimestamp(self.boot_utc // S + 100, timezone.utc)
        self.run, self.name = f"{stamp:%Y%m%dT%H%M%SZ}-{k:04x}", f"s{k}"
        self.folder = self.pictures / f"{stamp:%Y-%m-%d}"
        self.folder.mkdir(exist_ok=True)
        start = {"format": 1, "run": self.run, "boot_id": boot or f"boot{k}{after_s}", "mono_ns": self.mono, "utc_ns": self.boot_utc + self.mono}
        (self.folder / f"{self.run}.csv").write_text("# " + json.dumps({"start": start}) + "\nframe,camera_ns,mono_ns,utc_ns,exposure_ns,complete\n")
        self.log = self.sessions / self.name / "kiosk" / "session.jsonl"
        self.log.parent.mkdir(parents=True, exist_ok=True)
        self.row("opened")
        return self

    def row(self, kind, late_s=0.0, **fields):
        with self.log.open("a") as file:
            file.write(json.dumps({"kind": kind, "at": (self.boot_utc + self.mono) / S + late_s, **fields}) + "\n")

    def staff(self, what, animal=None, late_s=0.0, **fields):
        self.row("assertion", late_s, **{"what": what, "animal": animal, "by": {"name": "x"}, "mono": self.mono / S, **fields})

    def show(self, *vectors, after_s=0.5, why="training"):
        self.mono += int(after_s * S)
        self.count += 1
        path = self.folder / f"{self.run}-{self.count:08d}.jpg"
        Image.new("L", (64, 48), 40 + self.count % 200).save(path)
        self.shown[str(path)] = vectors
        kept = self.folder / "kept.csv"
        new = not kept.exists()
        with kept.open("a") as file:
            file.write(("run,frame,mono_ns,utc_ns,why,reward\n" if new else "") + f"{self.run},{self.count},{self.mono},{self.boot_utc + self.mono},{why},\n")
        return path

    def named(self, animal, *vectors):
        self.staff("asserted", animal)
        paths = [self.show(v) for v in vectors]
        self.mono += S
        self.staff("assertion_ended", animal)
        self.mono += S
        return paths

    def faces(self, folder, paths):
        """What kiosk-faces would say."""
        load_model(folder)
        for p in paths:
            yield {"path": str(p), **dict(zip(("width", "height"), Image.open(p).size)), "ms": {}, "faces": [
                {"box": [8, 8, 40, 40], "score": 0.9, "points": [[20, 20, 1]] * 68, "vector": list(v)} for v in self.shown[str(p)]]}


def unit(v):
    return v / np.linalg.norm(v)


class Animals:
    """Each a direction; a picture is that direction, a little of the day's own, and noise."""

    def __init__(self, n, seed=1, spread=0.35, days=0.25):
        self.r = np.random.default_rng(seed)
        self.of = {f"a{k + 1:02d}": unit(self.r.normal(size=LENGTH)) for k in range(n)}
        self.spread, self.day_spread = spread, days

    def new_day(self, spread=None):
        self.today = unit(self.r.normal(size=LENGTH)) * (self.day_spread if spread is None else spread)

    def picture(self, animal):
        return unit(self.of[animal] + self.today + self.spread * unit(self.r.normal(size=LENGTH)))


def pairs(apart, **how):
    """Four animals, of which two and two look alike."""
    animals = Animals(4, **how)
    for a, b in (("a01", "a02"), ("a03", "a04")):
        animals.of[b] = unit(animals.of[a] + apart * animals.of[b])
    return animals


@pytest.fixture
def networks(tmp_path):
    made = tmp_path / "networks"
    made.mkdir()
    told = {}
    for which, (path, size) in tiny_networks.write(tmp_path).items():
        path.rename(made / f"{which}.onnx")
        told[which] = {"file": f"{which}.onnx", "size": size, "sha256": hashlib.sha256((made / f"{which}.onnx").read_bytes()).hexdigest()}
    (made / "networks.json").write_text(json.dumps(told))
    return made


def join(kiosk, networks, work, longest_min=30.0, longest_trial_s=0.0, timezone="UTC"):
    return enroll.join(kiosk.pictures, sorted(kiosk.sessions.iterdir()), networks, work, longest_min=longest_min, longest_trial_s=longest_trial_s,
                       timezone=timezone, faces=kiosk.faces)


def used(work):
    return [json.loads(line) for line in (work / "faces.jsonl").read_text().splitlines()]


V = [1.0] + [0.0] * (LENGTH - 1)


# Who a picture shows ---------------------------------------------------------------------------------------------------------------

def test_a_picture_has_the_name_that_staff_gave_at_its_time(tmp_path, networks):
    k = Kiosk(tmp_path).day(0)
    k.show(V)
    k.staff("enrolling")
    k.show(V)
    k.mono += 1
    k.staff("asserted", "a01", late_s=40.0)                 # its row written at the end of a trial
    one = [k.show(V), k.show(V, why="reward")]
    k.mono += 1
    k.staff("asserted", "a02")                              # ends the one before, with no row of its own
    two = [k.show(V)]
    k.mono += 1
    k.staff("assertion_ended", "a02")
    k.show(V)
    k.staff("enrolling_ended")
    join(k, networks, tmp_path / "work")
    assert [(f["path"], f["animal"], f["day"]) for f in used(tmp_path / "work")] == [(str(p), a, "2027-03-01") for p, a in [(one[0], "a01"), (one[1], "a01"), (two[0], "a02")]]


def test_pictures_kept_at_half_size_are_left_out_and_counted(tmp_path, networks):
    k = Kiosk(tmp_path).day(0)
    log = k.folder / f"{k.run}.csv"
    log.write_text(log.read_text().replace('"format": 1', '"format": 1, "width": 64, "height": 48'))
    whole, half = k.named("a01", V, V)
    Image.new("L", (32, 24)).save(half)
    assert "1 kept at half size" in join(k, networks, tmp_path / "work")
    assert [f["path"] for f in used(tmp_path / "work")] == [str(whole)]


def test_logs_of_format_2_are_read_and_a_newer_one_is_refused(tmp_path, networks):
    k = Kiosk(tmp_path).day(0)
    log = k.folder / f"{k.run}.csv"
    first = log.read_text()
    [picture] = k.named("a01", V)
    log.write_text(first.replace('"format": 1', '"format": 2') + ",,1,2,,0\n")
    join(k, networks, tmp_path / "work")
    assert [f["path"] for f in used(tmp_path / "work")] == [str(picture)]
    log.write_text(first.replace('"format": 1', '"format": 3'))
    with pytest.raises(enroll.Refused, match="not a log this tool can read"):
        join(k, networks, tmp_path / "work2")


def test_pictures_with_two_faces_or_none_are_left_out_and_one_kept_twice_counts_once(tmp_path, networks):
    k = Kiosk(tmp_path).day(0)
    k.staff("asserted", "a01")
    k.show()
    k.show(V, V)
    good = k.show(V)
    with (k.folder / "kept.csv").open("a") as file:
        file.write(f"{k.run},{k.count},{k.mono},{k.boot_utc + k.mono},reward,4\n{k.run},9")          # near a reward too; and a half-written row
    k.mono += 1
    k.staff("assertion_ended")
    told = join(k, networks, tmp_path / "work")
    assert [f["path"] for f in used(tmp_path / "work")] == [str(good)]
    assert "1 with no face" in told and "1 with several" in told


@pytest.mark.parametrize("ending, why", [
    (lambda k: None, "no end"), (lambda k: k.staff("assertion_ended", "a01", mono=None), "no end"),
    (lambda k: (k.staff("camera_disagrees", "a01", camera="a02"), k.show(V), k.staff("assertion_ended", "a01")), "the camera saw another"),
    (lambda k: (setattr(k, "mono", k.mono + 1801 * S), k.staff("assertion_ended", "a01")), "longer than 30 min")])
def test_a_naming_in_doubt_is_left_out_whole_and_listed(tmp_path, networks, ending, why):
    k = Kiosk(tmp_path).day(0)
    k.named("a02", V)
    k.staff("asserted", "a01")
    k.show(V)
    ending(k)
    told = join(k, networks, tmp_path / "work")
    assert {f["animal"] for f in used(tmp_path / "work")} == {"a02"}
    assert re.search(rf"s0.*a01.*{why}", told)


def test_a_session_is_never_matched_to_another_boots_pictures(tmp_path, networks):
    """Both boots' running clocks pass the same numbers. The second is 4 minutes after the first."""
    k = Kiosk(tmp_path).day(0)
    first = k.show(V)
    k.day(0, after_s=240)
    k.name = "s9"
    second = k.named("a01", V)
    join(k, networks, tmp_path / "work")
    assert [f["path"] for f in used(tmp_path / "work")] == [str(p) for p in second] and str(first) not in k.log.read_text()


def test_a_session_of_a_boot_with_no_pictures_names_none(tmp_path, networks):
    k = Kiosk(tmp_path).day(0)
    k.show(V, after_s=1.0)
    k.day(0, after_s=240)
    (k.folder / f"{k.run}.csv").unlink()                    # the camera was off in the second
    k.staff("asserted", "a01")
    k.mono += 60 * S
    k.staff("assertion_ended", "a01")
    with pytest.raises(enroll.Refused, match="no picture"):
        join(k, networks, tmp_path / "work")


def test_a_session_over_two_boots_or_with_a_broken_row_is_refused_by_name_and_the_others_used(tmp_path, networks):
    k = Kiosk(tmp_path).day(0)
    k.named("a01", V)
    k.day(1)
    k.named("a01", V)
    k.mono = 50 * S
    k.staff("asserted", "a02")
    k.day(2)
    k.named("a01", V)
    with k.log.open("a") as file:
        file.write('{"kind": "asser\n{"kind": "closed", "at": 1}\n')
    k.day(3)
    k.named("a01", V)
    with k.log.open("a") as file:
        file.write('{"kind": "asser')                       # a power cut's half row, at the end, is nothing
    told = join(k, networks, tmp_path / "work")
    assert {f["day"] for f in used(tmp_path / "work")} == {"2027-03-01", "2027-03-04"}
    assert "s1" in told and "s2" in told


def test_a_session_that_goes_on_after_a_restart_is_read_in_its_two_parts(tmp_path, networks):
    k = Kiosk(tmp_path).day(0)
    one = k.named("a01", V)
    k.staff("asserted", "a02")
    k.show(V)                                               # the computer dies here, in the middle of a row
    with k.log.open("a") as file:
        file.write('{"kind": "asser\n')
    log = k.log
    k.day(0, after_s=240)
    log.write_text(log.read_text().rstrip("\n").rpartition("\n")[0] + "\n")
    k.row("restarted")
    k.mono += S
    two = k.named("a01", V)
    told = join(k, networks, tmp_path / "work")
    assert [f["path"] for f in used(tmp_path / "work")] == [str(p) for p in one + two] and "no end" in told


def test_a_folder_of_work_is_never_written_over(tmp_path, networks):
    k = Kiosk(tmp_path).day(0)
    k.named("a01", V)
    join(k, networks, tmp_path / "work")
    with pytest.raises(enroll.Refused, match="work"):
        join(k, networks, tmp_path / "work")


def test_the_last_pictures_of_a_naming_are_left_out_because_its_end_is_written_late(tmp_path, networks):
    """wl-xcon takes a command between trials, so the animal may have changed up to a trial before the end it writes."""
    k = Kiosk(tmp_path).day(0)
    k.staff("asserted", "a01")
    good = [k.show(V, after_s=5) for _ in range(4)]
    k.show(V, after_s=5)
    k.show(V, after_s=5)
    k.mono += 1
    k.staff("asserted", "a02")
    k.mono += S
    k.staff("assertion_ended", "a02")                       # shorter than a trial: nothing of it is sure
    told = join(k, networks, tmp_path / "work", longest_trial_s=10.0)
    assert [f["path"] for f in used(tmp_path / "work")] == [str(p) for p in good]
    assert "2 from the last 10 s of a naming" in told


def test_a_changed_network_is_refused_by_name(tmp_path, networks):
    k = Kiosk(tmp_path).day(0)
    k.named("a01", V)
    with (networks / "landmarks.onnx").open("ab") as file:
        file.write(b"x")
    with pytest.raises(enroll.Refused, match="landmarks.onnx"):
        join(k, networks, tmp_path / "work")
    assert not (tmp_path / "work").exists()


def test_a_day_is_the_kiosks_own_and_not_greenwichs(tmp_path, networks):
    k = Kiosk(tmp_path).day(0, after_s=16 * 3600 - 102)     # 18:58 in Chicago, two seconds before midnight in UTC once the clock reads 100
    k.named("a01", *[V] * 8)
    join(k, networks, tmp_path / "work", timezone="America/Chicago")
    assert {f["day"] for f in used(tmp_path / "work")} == {"2027-03-01"} and len(used(tmp_path / "work")) == 8


def test_a_boot_whose_clock_was_set_is_left_out_alone(tmp_path, networks):
    k = Kiosk(tmp_path).day(0)
    k.named("a01", V)
    log = k.folder / f"{k.run}.csv"
    k.day(1)
    k.named("a01", V)
    first, *rest = log.read_text().split("\n")
    start = json.loads(first[2:])["start"]
    start["run"], start["utc_ns"] = "20270301T090000Z-ffff", start["utc_ns"] + 3 * S
    (log.parent / "20270301T090000Z-ffff.csv").write_text("# " + json.dumps({"start": start}) + "\n" + "\n".join(rest))
    told = join(k, networks, tmp_path / "work")
    assert {f["day"] for f in used(tmp_path / "work")} == {"2027-03-02"}
    assert "2027-03-01" in told and "clock was set" in told


def test_a_picture_named_twice_is_refused(tmp_path, networks):
    k = Kiosk(tmp_path).day(0)
    k.named("a01", V)
    other = k.sessions / "s7" / "kiosk"
    other.mkdir(parents=True)
    (other / "session.jsonl").write_text(k.log.read_text().replace("a01", "a02"))
    with pytest.raises(enroll.Refused, match="named twice"):
        join(k, networks, tmp_path / "work")


@pytest.mark.parametrize("bad", [[0.0] * LENGTH, [float("nan")] * LENGTH, [2.0] + [0.0] * (LENGTH - 1)])
def test_a_face_with_no_proper_vector_is_left_out(tmp_path, networks, bad):
    k = Kiosk(tmp_path).day(0)
    k.named("a01", V, bad)
    assert "1 with no proper vector" in join(k, networks, tmp_path / "work")
    assert len(used(tmp_path / "work")) == 1


# From names to a model -------------------------------------------------------------------------------------------------------------

def colony(tmp_path, networks, animals, days=9, each=12, odd_day=None, wrong=()):
    k = Kiosk(tmp_path)
    for d in range(days):
        k.day(d)
        animals.new_day(2.5 if d == odd_day else None)
        for a in animals.of:
            shown = [animals.picture("a02" if (d, a, i) in wrong else a) for i in range(each)]
            k.named(a, *shown)
    join(k, networks, tmp_path / "work")
    return k


def table(report, title):
    """The rows of the report's table under a heading."""
    part = report.split(f"## {title}")[1].split("\n## ")[0]
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in part.splitlines() if line.startswith("|")]
    return [dict(zip(rows[0], r)) for r in rows[2:]]


def test_the_model_names_animals_on_days_it_was_not_fitted_on(tmp_path, networks):
    animals = Animals(4)
    colony(tmp_path, networks, animals)
    report = enroll.fit(tmp_path / "work", tmp_path / "model", name="first")
    m = load_model(tmp_path / "model")
    assert (m.name, m.animals, len(m.known), m.sizes) == ("first", ("a01", "a02", "a03", "a04"), 4 * 9 * 12, tiny_networks.SIZES)
    assert report == (tmp_path / "model" / "report.md").read_text()
    rows = table(report, "Each animal, on the days held back")
    assert [r["Animal"] for r in rows] == list(m.animals)
    for r in rows:
        assert int(r["Pictures"]) == 3 * 12 and int(r["Wrong"]) == 0 and int(r["Right"]) > 30
        assert int(r["Right"]) + int(r["Wrong"]) + int(r["Not named"]) == int(r["Pictures"])
    animals.new_day()
    judge = enroll.Judged(np.array([v for _, v in m.known]), np.array([w for w, _ in m.known]), 4, m.nearest, m.unknown_beyond, m.sure)
    who, sure = judge(np.array([animals.picture("a03") for _ in range(50)]))
    assert (who == 2).mean() > 0.9 and (sure[who == 2] > 0.5).mean() > 0.9


def test_a_stranger_is_seldom_named_and_the_report_counts_it(tmp_path, networks):
    animals = Animals(5)
    colony(tmp_path, networks, animals)
    report = enroll.fit(tmp_path / "work", tmp_path / "model", name="first")
    rows = table(report, "Each animal as a stranger")
    assert [r["Animal"] for r in rows] == list(animals.of)
    assert all(int(r["Pictures"]) == 3 * 12 and int(r["Named as another"]) <= 2 for r in rows)


def test_a_stranger_is_judged_by_a_model_that_never_saw_it(tmp_path, networks):
    """Its line and its confidences too: here they are worked out again, from the other animals' pictures alone."""
    animals = pairs(0.4, spread=0.9, days=0.5)
    colony(tmp_path, networks, animals)
    report = enroll.fit(tmp_path / "work", tmp_path / "model", name="first")
    held = set(re.search(r"Held back: (.*)", report)[1].split(", "))
    faces, names, total = used(tmp_path / "work"), list(animals.of), 0
    days = sorted({f["day"] for f in faces})
    for r in table(report, "Each animal as a stranger"):
        others = [a for a in names if a != r["Animal"]]
        known = [f for f in faces if f["animal"] != r["Animal"] and f["day"] not in held]
        x, y = np.array([f["vector"] for f in known]), np.array([others.index(f["animal"]) for f in known])
        line, sure = enroll.calibrate(x, y, np.array([days.index(f["day"]) for f in known]), 3)
        mine = np.array([f["vector"] for f in faces if f["animal"] == r["Animal"] and f["day"] in held])
        who, confidence = enroll.Judged(x, y, 3, enroll.NEAREST, line, sure)(mine)
        assert int(r["at 0.5"]) == ((who >= 0) & (confidence >= 0.5)).sum()
        total += int(r["Named as another"])
    assert total > 0


def test_with_two_animals_nothing_is_said_of_strangers(tmp_path, networks):
    colony(tmp_path, networks, Animals(2), days=4)
    report = enroll.fit(tmp_path / "work", tmp_path / "model", name="first")
    assert "takes three animals" in report and "| Named as another" not in report


def test_strangers_lower_the_confidence_that_a_margin_gives():
    """In both groups the animals' own pictures are told apart without fault, but in one a stranger is often taken for its like."""
    lowest = []
    for animals in (pairs(0.9, spread=0.6, days=0.3), pairs(0.6, spread=0.9, days=0.5)):
        x, y, day = [], [], []
        for d in range(6):
            animals.new_day()
            for k, a in enumerate(animals.of):
                x += [animals.picture(a) for _ in range(12)]
                y += [k] * 12
                day += [d] * 12
        x, y, day = np.array(x), np.array(y), np.array(day)
        line, sure = enroll.calibrate(x, y, day, 4)
        far = enroll.nearest_means(x, x, y, 4, enroll.NEAREST, allowed=day[:, None] != day[None])
        assert (far.argmin(1) == y).all()                   # with no strangers every margin would earn the same trust
        lowest.append(min(c for _, c in sure))
    assert lowest[1] < 0.8 < lowest[0]


def test_two_animals_that_look_alike_get_no_high_confidence(tmp_path, networks):
    animals = Animals(4)
    animals.of["a02"] = unit(animals.of["a01"] + 0.05 * animals.of["a02"])
    colony(tmp_path, networks, animals)
    report = enroll.fit(tmp_path / "work", tmp_path / "model", name="first")
    m = load_model(tmp_path / "model")
    judge = enroll.Judged(np.array([v for _, v in m.known]), np.array([w for w, _ in m.known]), 4, m.nearest, m.unknown_beyond, m.sure)
    animals.new_day()
    who, sure = judge(np.array([animals.picture("a01") for _ in range(200)]))
    assert (sure[who == 1] >= 0.9).mean() < 0.05
    rows = {r["Animal"]: r for r in table(report, "Each animal, on the days held back")}
    assert int(rows["a03"]["Right"]) > int(rows["a01"]["Right"])


def test_a_wrong_name_is_first_on_the_sheet_and_gone_once_struck_out(tmp_path, networks):
    colony(tmp_path, networks, Animals(3), wrong={(4, "a01", 5)})
    faces = used(tmp_path / "work")
    [bad] = [f["number"] for f in faces if f["animal"] == "a01" and f["day"] == "2027-03-05" and f["path"].endswith("-00000006.jpg")]
    sheet = (tmp_path / "work" / "sheets" / "a01.html").read_text()
    assert int(re.search(r'data-number="(\d+)"', sheet)[1]) == bad
    assert sheet.count("data-number=") == 9 * 12 and "http" not in sheet


def test_a_whole_day_named_wrongly_is_first_on_the_sheet(tmp_path, networks):
    """Compared with its own day's pictures, each would look right."""
    colony(tmp_path, networks, Animals(3), each=6, wrong={(4, "a01", i) for i in range(6)})
    bad = {f["number"] for f in used(tmp_path / "work") if f["animal"] == "a01" and f["day"] == "2027-03-05"}
    sheet = (tmp_path / "work" / "sheets" / "a01.html").read_text()
    assert {int(n) for n in re.findall(r'data-number="(\d+)"', sheet)[:6]} == bad


def test_a_picture_struck_out_is_not_in_the_model(tmp_path, networks):
    colony(tmp_path, networks, Animals(3), wrong={(4, "a01", 5)})
    [bad] = [f["number"] for f in used(tmp_path / "work") if f["animal"] == "a01" and f["day"] == "2027-03-05" and f["path"].endswith("-00000006.jpg")]
    (tmp_path / "work" / "struck.txt").write_text(f"a01: {bad}\n")
    enroll.fit(tmp_path / "work", tmp_path / "model", name="first")
    assert len(load_model(tmp_path / "model").known) == 3 * 9 * 12 - 1


@pytest.mark.parametrize("text", ["a01: 99999", "a09: 1", "a01 1", "a02: 1"])
def test_a_struck_out_number_that_is_not_that_animals_is_refused(tmp_path, networks, text):
    colony(tmp_path, networks, Animals(2), days=4, each=3)
    assert used(tmp_path / "work")[0]["number"] == 1 and used(tmp_path / "work")[0]["animal"] == "a01"
    (tmp_path / "work" / "struck.txt").write_text(text)
    with pytest.raises(enroll.Refused, match="struck.txt"):
        enroll.fit(tmp_path / "work", tmp_path / "model", name="first")
    assert not (tmp_path / "model").exists()


def test_a_day_is_never_split_between_fitting_and_testing(tmp_path, networks):
    colony(tmp_path, networks, Animals(3))
    report = enroll.fit(tmp_path / "work", tmp_path / "model", name="first")
    fitted = set(re.search(r"Fitted on: (.*)", report)[1].split(", "))
    held = set(re.search(r"Held back: (.*)", report)[1].split(", "))
    assert len(fitted) == 6 and len(held) == 3 and not fitted & held
    assert {r["Day"] for r in table(report, "Each day held back")} == held


def test_a_day_unlike_the_others_is_marked(tmp_path, networks):
    animals = Animals(3)
    colony(tmp_path, networks, animals, odd_day=2)          # one of those held back
    report = enroll.fit(tmp_path / "work", tmp_path / "model", name="first")
    rows = {r["Day"]: r for r in table(report, "Each day held back")}
    assert "2027-03-03" in rows
    assert {d for d, r in rows.items() if r["Unlike the others"] == "yes"} == {"2027-03-03"}


def test_the_reports_counts_are_those_counted_by_hand(tmp_path, networks):
    animals = Animals(3, spread=0.9, days=0.6)
    animals.of["a02"] = unit(animals.of["a01"] + 0.4 * animals.of["a02"])
    colony(tmp_path, networks, animals)
    report = enroll.fit(tmp_path / "work", tmp_path / "model", name="first")
    held = set(re.search(r"Held back: (.*)", report)[1].split(", "))
    faces, names = used(tmp_path / "work"), ["a01", "a02", "a03"]
    m = load_model(tmp_path / "model")
    before = [f for f in faces if f["day"] not in held]
    for threshold in ("0.5", "0.9"):
        count = {n: [0, 0, 0] for n in names}
        for f in faces:
            if f["day"] not in held:
                continue
            far = []
            for n in names:
                d = sorted(1 - float(np.dot(f["vector"], b["vector"])) for b in before if b["animal"] == n)[:m.nearest]
                far.append((sum(d) / len(d), n))
            far.sort()
            margin = min(far[1][0], m.unknown_beyond) - far[0][0]
            sure = max([c for least, c in m.sure if margin >= least], default=0)
            said = far[0][1] if far[0][0] <= m.unknown_beyond and sure >= float(threshold) else None
            count[f["animal"]][2 if said is None else said != f["animal"]] += 1
        rows = [r for r in table(report, "At each threshold") if r["Threshold"] == threshold]
        got = {r["Animal"]: [int(r["Right"]), int(r["Wrong"]), int(r["Not named"])] for r in rows}
        assert got == count
    assert sum(c[2] for c in count.values()) > 0      # there was something to count


@pytest.mark.parametrize("n, days, match", [(1, 6, "two animals"), (3, 2, "3 days")])
def test_too_little_to_fit_is_refused(tmp_path, networks, n, days, match):
    colony(tmp_path, networks, Animals(n), days=days)
    with pytest.raises(enroll.Refused, match=match):
        enroll.fit(tmp_path / "work", tmp_path / "model", name="first")


def test_the_report_says_when_there_are_fewer_pictures_than_planned(tmp_path, networks):
    colony(tmp_path, networks, Animals(2), days=4)
    assert "fewer than 300 pictures or 10 days: a01, a02" in enroll.fit(tmp_path / "work", tmp_path / "model", name="first")


def test_it_runs_as_a_program_with_the_real_kiosk_faces(tmp_path, networks):
    import subprocess
    import sys

    from camera_build import binary
    k = Kiosk(tmp_path).day(0)
    k.staff("asserted", "a01")
    for _ in range(3):
        path = k.show(V)
        there = np.zeros((48, 64), "u1")
        there[:, :32] = 200                                 # the tiny networks' one face
        Image.fromarray(there).save(path)
    k.mono += 1
    k.staff("assertion_ended")
    done = subprocess.run([sys.executable, "-m", "wl_xarcade.faceid.enroll", "join", "--pictures", k.pictures, "--sessions", k.sessions / "s0", "--networks", networks,
                           "--longest-naming-min", "30", "--longest-trial-s", "0", "--timezone", "Europe/Brussels", "--kiosk-faces", binary("kiosk-faces"), tmp_path / "work"], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert len(used(tmp_path / "work")) == 3 and "a01: 3 pictures" in done.stdout
    done = subprocess.run([sys.executable, "-m", "wl_xarcade.faceid.enroll", "fit", "--name", "x", tmp_path / "work", tmp_path / "model"], capture_output=True, text=True)
    assert done.returncode == 1 and "two animals" in done.stderr and "Traceback" not in done.stderr




def test_the_camera_program_judges_as_the_report_did(tmp_path, networks):
    from camera_build import Check
    animals = Animals(4, spread=0.9, days=0.6)
    animals.of["a02"] = unit(animals.of["a01"] + 0.4 * animals.of["a02"])
    colony(tmp_path, networks, animals)
    enroll.fit(tmp_path / "work", tmp_path / "model", name="first")
    told = json.loads((tmp_path / "model" / "model.json").read_text())
    (tmp_path / "model" / "model.json").write_text(json.dumps({**told, "agree": 1}))        # one picture at a time, as the report
    m = load_model(tmp_path / "model")
    animals.new_day()
    vectors = [animals.picture(a) for a in m.animals for _ in range(30)] + [unit(animals.r.normal(size=LENGTH)) for _ in range(30)]
    who, sure = enroll.Judged(np.array([v for _, v in m.known]), np.array([w for w, _ in m.known]), 4, m.nearest, m.unknown_beyond, m.sure)(np.array(vectors))
    check = Check("judge-check")
    asked = [{"op": "see", "at": k * S, "run": "r", "spout_visible": True, "faces": [
        {"box": [0, 0, 9, 9], "score": 0.9, "mouth": [500, 500, 1], "vector": {str(i): x for i, x in enumerate(v)}}]} for k, v in enumerate(vectors)]
    [loaded, *seen] = check.many([{"op": "model", "folder": str(tmp_path / "model"), "spout": [0, 0, 1]}, *asked])
    check.close()
    assert "field" not in loaded
    assert [s["animal"] for s in seen] == [None if w < 0 else m.animals[w] for w in who]
    assert [s["confidence"] or 0 for s in seen] == pytest.approx(list(sure))
    assert (who < 0).any() and len(set(sure)) > 2           # each kind of answer was among them
