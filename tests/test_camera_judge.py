"""Who is at the screen and who drinks (camera/src/judge.cpp), from faces the test makes up. Two animals, a01 and a02, whose pictures lie
along two axes; the spout is at (500, 500), and a mouth within 60 of it drinks."""

import math

import pytest

from camera_build import Check
from test_camera_model import axis, make

S = 1_000_000_000
STEP = S // 5
SPOUT = [500, 500, 60]


@pytest.fixture(scope="module")
def tool():
    c = Check("judge-check")
    yield c
    c.close()


class Eyes:
    def __init__(self, tool, folder, **changed):
        self.tool, self.at, self.run = tool, 0, "r1"
        changed = {"known": ((0, axis(0)), (1, axis(1))), **changed}
        [told] = tool.many([{"op": "model", "folder": str(make(folder, **changed).folder), "spout": SPOUT}])
        assert "field" not in told, told

    def see(self, *faces, spout_visible=True, after=STEP):
        self.at += after
        [seen] = self.tool.many([{"op": "see", "at": self.at, "run": self.run, "faces": list(faces), "spout_visible": spout_visible}])
        return seen


@pytest.fixture
def eyes(tool, tmp_path):
    return Eyes(tool, tmp_path / "m")


def toward(first, second=0.0):
    """A vector at these angles from a01's axis: `first` degrees toward a02's, and `second` away from both."""
    a, b = math.radians(first), math.radians(second)
    return {0: math.cos(a) * math.cos(b), 1: math.sin(a) * math.cos(b), 300: math.sin(b)}


A01, A02 = toward(5), toward(85)
BETWEEN = toward(45)            # 0.29 from each: near enough to be known, and no nearer to one
CLOSE = toward(43)              # a margin of 0.05 or so: the first step
STRANGER = toward(0, 80)


def face(vector, mouth=(100, 300, 0.9), box=(0, 100, 200, 340), score=0.9):
    return {"vector": {str(k): v for k, v in vector.items()}, "mouth": list(mouth), "box": list(box), "score": score}


def confidences(seen):
    return [s["confidence"] for s in seen]


def test_nobody(eyes):
    seen = eyes.see()
    assert (seen["seen"], seen["animal"], seen["face"], seen["spout_seen"], seen["drinkers"]) == ("nobody", None, False, True, [])


def test_each_animal_is_named_and_sure_only_after_three_pictures(eyes):
    first = [eyes.see(face(A01)) for _ in range(4)]
    assert {(s["seen"], s["animal"]) for s in first} == {("confirmed", "a01")} and confidences(first) == [0, 0, 0.99, 0.99]
    other = [eyes.see(face(A02)) for _ in range(3)]
    assert {s["animal"] for s in other} == {"a02"} and confidences(other) == [0, 0, 0.99]


def test_one_wrong_picture_gives_nobody_a_confidence(eyes):
    seen = [eyes.see(face(v)) for v in (A01, A01, A01, A02, A01, A01, A01)]
    assert confidences(seen) == [0, 0, 0.99, 0, 0, 0, 0.99]


@pytest.mark.parametrize("vector", [STRANGER, toward(0, 60), toward(45, 45), {300: 1.0}, {}, toward(180)])
def test_a_stranger_is_never_named(eyes, vector):
    for _ in range(6):
        seen = eyes.see(face(vector, mouth=(500, 500, 0.9)))
        assert (seen["seen"], seen["animal"], seen["confidence"]) == ("unknown", None, None)
        assert seen["drinkers"] == [] and seen["unknown_drinker"] and seen["unsure_face"]


def test_a_stranger_between_two_pictures_breaks_the_row(eyes):
    seen = [eyes.see(face(v)) for v in (A01, A01, A01, STRANGER, A01, A01)]
    assert confidences(seen) == [0, 0, 0.99, None, 0, 0]


def test_a_close_call_has_no_confidence_and_a_nearly_close_one_a_low_one(eyes):
    assert confidences([eyes.see(face(BETWEEN)) for _ in range(5)]) == [0] * 5
    eyes.see()
    eyes.see(after=2 * S)
    assert confidences([eyes.see(face(toward(41))) for _ in range(3)])[-1] == 0.5


def test_the_confidence_is_the_lowest_of_the_row(eyes):
    seen = [eyes.see(face(v)) for v in (A01, toward(41), A01, A01, A01)]
    assert confidences(seen) == [0, 0, 0.5, 0.5, 0.99]


def test_a_gap_or_a_new_run_begins_again(eyes):
    for _ in range(3):
        last = eyes.see(face(A01))
    assert last["confidence"] == 0.99
    assert eyes.see()["seen"] == "nobody"                                   # a face missed once
    assert eyes.see(face(A01))["confidence"] == 0.99
    assert eyes.see(face(A01), after=S + 1)["confidence"] == 0
    eyes.see(face(A01))
    assert eyes.see(face(A01))["confidence"] == 0.99
    eyes.run = "r2"
    assert eyes.see(face(A01))["confidence"] == 0


def test_two_faces_are_several_whoever_they_are(eyes):
    far = (600, 100, 800, 340)
    for one, two, named in ((A01, A02, {"a01", "a02"}), (A01, STRANGER, {"a01"}), (STRANGER, STRANGER, set()), (A01, A01, {"a01"}), (A01, BETWEEN, {"a01"})):
        for _ in range(4):
            seen = eyes.see(face(one), face(two, box=far))
            assert (seen["seen"], seen["animal"], seen["confidence"], set(seen["animals"])) == ("several", None, None, named)
    assert eyes.see(face(A01))["confidence"] == 0


def test_one_face_found_twice_is_one_animal(eyes):
    for _ in range(3):
        seen = eyes.see(face(A01), face(A02, box=(10, 110, 190, 350), score=0.6))
    assert (seen["seen"], seen["animal"], seen["confidence"]) == ("confirmed", "a01", 0.99)


@pytest.mark.parametrize("one, two", [((0, 0, 400, 400), (300, 100, 420, 220)), ((200, 200, 560, 560), (440, 440, 570, 570)), ((0, 0, 400, 400), (100, 100, 200, 200))])
@pytest.mark.parametrize("surer", [0, 1])
def test_a_small_face_partly_or_wholly_in_a_large_one_is_a_second_animal(eyes, one, two, surer):
    """A face near the camera may hide most of one behind it. Taking them for one would name an animal, and lose the other."""
    for _ in range(4):
        seen = eyes.see(face(A01, box=one, score=0.9 - 0.1 * surer), face(A02, box=two, score=0.8 + 0.1 * surer))
        assert (seen["seen"], set(seen["animals"])) == ("several", {"a01", "a02"})


def test_a_face_scored_too_low_or_with_no_size_is_none(eyes):
    assert eyes.see(face(A01, score=0.49))["seen"] == "nobody"
    assert eyes.see(face(A01, box=(50, 50, 50, 90)), face(A01, box=(90, 50, 40, 90)))["seen"] == "nobody"
    assert eyes.see(face(A01, box=(-80, -20, 60, 90)))["seen"] == "confirmed"           # cut by the picture's edge


def test_with_no_animals_every_face_is_unknown(tool, tmp_path):
    eyes = Eyes(tool, tmp_path / "m", animals=(), known=(), sure=[])
    assert {eyes.see(face(A01))["seen"] for _ in range(5)} == {"unknown"}


def test_an_animal_alone_is_measured_against_strangers(tool, tmp_path):
    eyes = Eyes(tool, tmp_path / "m", animals=("a01",), known=((0, axis(0)),))
    assert [eyes.see(face(A01))["confidence"] for _ in range(3)][-1] == 0.99
    assert [eyes.see(face(toward(0, 51)))["confidence"] for _ in range(3)][-1] == 0     # just near enough to be named at all
    assert eyes.see(face(toward(0, 54)))["seen"] == "unknown"


def test_the_nearest_pictures_count_not_the_far_ones(tool, tmp_path):
    many = [(0, axis(0))] * 5 + [(0, axis(k)) for k in range(10, 30)] + [(1, axis(1))] * 2
    eyes = Eyes(tool, tmp_path / "m", known=many)
    assert [eyes.see(face(A01))["confidence"] for _ in range(3)][-1] == 0.99
    assert eyes.see(face(A02))["animal"] == "a02"


AT_SPOUT, AWAY, HIDDEN = (520, 450, 0.9), (500, 439, 0.9), (500, 500, 0.1)
OVER = (380, 260, 620, 560)     # a face in front of the spout


@pytest.mark.parametrize("faces, visible, want", [
    ([], True, (True, [], False, False)),
    ([], False, (False, [], False, False)),                                             # dark, or moved, or covered by a hand
    ([face(A01, AT_SPOUT, OVER)], False, (True, ["a01"], False, False)),
    ([face(A01, AWAY, OVER)], False, (True, [], False, False)),
    ([face(A01, AWAY)], False, (False, [], False, False)),                              # a face elsewhere says nothing of the spout
    ([face(A01, HIDDEN, OVER)], False, (True, [], False, True)),
    ([face(A01, HIDDEN)], True, (True, [], False, False)),
    ([face(STRANGER, AT_SPOUT, OVER)], True, (True, [], True, False)),
    ([face(BETWEEN, AT_SPOUT, OVER)], True, (True, [], False, True)),
    ([face(A01, AT_SPOUT, (300, 260, 530, 560)), face(A02, AT_SPOUT, (510, 260, 740, 560))], True, (True, ["a01", "a02"], False, False)),
    ([face(A01, AT_SPOUT, (300, 260, 530, 560)), face(STRANGER, AT_SPOUT, (510, 260, 740, 560))], True, (True, ["a01"], True, False)),
    ([face(A01, AT_SPOUT, (300, 260, 530, 560)), face(A01, AT_SPOUT, (510, 260, 740, 560))], True, (True, ["a01"], False, True)),
])
def test_who_drinks(eyes, faces, visible, want):
    for _ in range(3):
        seen = eyes.see(*faces, spout_visible=visible)
    assert (seen["spout_seen"], sorted(seen["drinkers"]), seen["unknown_drinker"], seen["unsure"]) == want
    assert (seen["sure_of_drinkers"] is None) == (not seen["drinkers"])


def test_the_drinkers_confidence_is_the_lowest(eyes):
    for _ in range(3):
        seen = eyes.see(face(A02, AT_SPOUT, (300, 260, 530, 560)), face(toward(41), AT_SPOUT, (510, 260, 740, 560)))
    assert sorted(seen["drinkers"]) == ["a01", "a02"] and seen["sure_of_drinkers"] == 0.5


def test_the_spout_is_seen_only_where_and_as_it_was(tool, tmp_path):
    import numpy as np
    from PIL import Image
    r = np.random.default_rng(1)
    there = np.full((60, 80), 100.0)
    there[25:35, 38:42] = 220                               # the spout, bright on gray
    there[28:32, 30:50] = 180
    moved = np.roll(there, 9, axis=1)
    covered = there.copy()
    covered[20:40, 28:52] = 130 + r.normal(0, 12, (20, 24))
    elsewhere = there.copy()
    elsewhere[:15] = 255                                    # something bright, far from it
    pictures = {"same": there, "noisy": there + r.normal(0, 6, there.shape), "dimmer": there * 0.6, "brighter": there * 1.1 + 5, "elsewhere": elsewhere,
                "dark": there * 0.1, "moved": moved, "covered": covered, "plain": there * 0 + 120, "smaller": there[:50, :70]}
    for name, gray in pictures.items():
        Image.fromarray(np.clip(gray, 0, 255).astype("u1")).save(tmp_path / f"{name}.jpg", quality=95)
    ask = {"op": "spout", "x": 40, "y": 30, "reach": 10, "picture": str(tmp_path / "same.jpg"), "dark_below": 25, "unlike_above": 0.4, "width": 80, "height": 60,
           "pictures": [str(tmp_path / f"{n}.jpg") for n in pictures]}
    [seen] = tool.many([ask])
    assert dict(zip(pictures, seen)) == {n: n in ("same", "noisy", "dimmer", "brighter", "elsewhere") for n in pictures}


def drinking(seen):
    return seen["drinkers"], seen["unsure"], seen["spout_seen"]


def test_a_drinker_is_named_only_after_three_pictures(eyes):
    """Until then the picture says that it cannot tell, so that a reward with no more than these is not judged, and not nobody's."""
    at = face(A02, AT_SPOUT, OVER)
    assert [drinking(eyes.see(at)) for _ in range(4)] == [([], False, False)] * 2 + [(["a02"], False, True)] * 2


def test_a_drinker_named_in_one_picture_only_makes_the_reward_unsure(eyes):
    right, wrong = face(A01, AT_SPOUT, OVER), face(A02, AT_SPOUT, OVER)
    seen = [drinking(eyes.see(f)) for f in (right, right, right, wrong, right, right, right, right, right, right, right)]
    assert not any("a02" in d for d, _, _ in seen)
    assert [u for _, u, _ in seen].count(True) == 1             # said once, when it had not come again for a second


def test_two_drinkers_side_by_side_are_each_agreed_on(eyes):
    left, right = (300, 260, 530, 560), (510, 260, 740, 560)
    for _ in range(3):
        eyes.see(face(A01, AT_SPOUT, left))
    seen = [eyes.see(face(A01, AT_SPOUT, left), face(A02, AT_SPOUT, right)) for _ in range(3)]
    assert [sorted(s["drinkers"]) for s in seen] == [["a01"], ["a01"], ["a01", "a02"]]
