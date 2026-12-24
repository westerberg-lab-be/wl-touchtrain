"""The three networks in the camera program (camera/src/networks.cpp), by kiosk-faces. The tiny networks are made up; the real ones are
used where KIOSK_NETWORKS is a folder that camera/networks/convert.py made and KIOSK_PHOTOS one of pictures."""

import json
import os
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import tiny_networks as tiny
from camera_build import binary
from test_camera_model import NUMBERS
from wl_xarcade.faceid.model import write_model

MEAN, SPREAD = np.array([0.485, 0.456, 0.406])[:, None, None], np.array([0.229, 0.224, 0.225])[:, None, None]


def model(folder, networks=None, **others):
    return write_model(folder / "model", name="made up", networks=networks or tiny.write(folder, **others), animals=[], known=[], **{**NUMBERS, "sure": []}).folder


def faces(folder, *pictures, check=True):
    done = subprocess.run([binary("kiosk-faces"), str(folder)], input="".join(f"{p}\n" for p in pictures), capture_output=True, text=True, timeout=120)
    if not check:
        return done
    assert done.returncode == 0, done.stderr
    return [json.loads(line) for line in done.stdout.splitlines()]


def save(path, gray):
    Image.fromarray(np.asarray(gray, "u1")).save(path, quality=98)
    return path


def sample(gray, centre, across, down, n):
    """What the C++ does, plainly: n x n points, `across` and `down` being one step; the mean of enough places in each, black outside."""
    h, w = gray.shape
    kx, ky = (max(1, int(np.ceil(np.hypot(*step)))) for step in (across, down))
    u = (np.arange(n * kx) + 0.5) / kx - n / 2
    v = (np.arange(n * ky) + 0.5) / ky - n / 2
    x = centre[0] + u[None] * across[0] + v[:, None] * down[0]
    y = centre[1] + u[None] * across[1] + v[:, None] * down[1]
    inside = (x >= 0) & (x <= w) & (y >= 0) & (y <= h)
    fx, fy = np.clip(x - 0.5, 0, w - 1), np.clip(y - 0.5, 0, h - 1)
    x0, y0 = np.minimum(fx.astype(int), max(w - 2, 0)), np.minimum(fy.astype(int), max(h - 2, 0))
    x1, y1 = np.minimum(x0 + 1, w - 1), np.minimum(y0 + 1, h - 1)
    ax, ay = fx - x0, fy - y0
    g = gray.astype(float)
    got = (g[y0, x0] * (1 - ax) + g[y0, x1] * ax) * (1 - ay) + (g[y1, x0] * (1 - ax) + g[y1, x1] * ax) * ay
    return (got * inside).reshape(n, ky, n, kx).mean((1, 3))


def ready(square):
    return ((np.stack([square / 255] * 3) - MEAN) / SPREAD)[None].astype("f4")


def two_eyes(tilt=0.0, shift=(0, 0)):
    """640 x 480; the left half bright, with two eyes and a mouth brighter still, turned by `tilt` about the face's middle."""
    g = np.zeros((480, 640))
    g[:, :320] = 150
    y, x = np.mgrid[:480, :640] + 0.5
    c, s = np.cos(tilt), np.sin(tilt)
    places = {}
    for name, (dx, dy) in {"left": (-60, -60), "right": (60, -60), "mouth": (0, 80)}.items():
        px, py = 160 + shift[0] + c * dx - s * dy, 240 + shift[1] + s * dx + c * dy
        g[(x - px) ** 2 + (y - py) ** 2 < 20 ** 2] = 255
        places[name] = (px, py)
    return g, places


def test_the_face_its_eyes_and_its_mouth_are_found_where_they_are(tmp_path):
    folder = model(tmp_path)
    for tilt in (0.0, 0.2, -0.2):
        picture, places = two_eyes(tilt)
        [seen] = faces(folder, save(tmp_path / "p.jpg", picture))
        assert (seen["width"], seen["height"]) == (640, 480) and set(seen["ms"]) == {"faces", "landmarks", "vectors"}
        [face] = seen["faces"]                                      # the dark half is none
        assert face["box"] == pytest.approx([0.1 * 640, 0.2 * 480, 0.4 * 640, 0.8 * 480], abs=0.01)
        points = np.array(face["points"])
        assert points.shape == (68, 3) and points[:, 2].min() > 0.9
        for name, which in (("left", slice(36, 42)), ("right", slice(42, 48)), ("mouth", slice(48, 68))):
            assert np.hypot(*(points[which, :2].mean(0) - places[name])) < 20, (tilt, name)


def test_a_face_is_turned_until_its_eyes_are_level_before_its_vector(tmp_path):
    folder = model(tmp_path)
    picture, _ = two_eyes(0.25)
    save(tmp_path / "p.png.jpg", picture)
    gray = np.asarray(Image.open(tmp_path / "p.png.jpg"))
    [seen] = faces(folder, tmp_path / "p.png.jpg")
    [face] = seen["faces"]
    x0, y0, x1, y1 = face["box"]
    points = np.array(face["points"])
    dx, dy = points[42:48, :2].mean(0) - points[36:42, :2].mean(0)
    angle = np.arctan2(dy, dx)
    assert 0.1 < angle < 0.4
    step = max(x1 - x0, y1 - y0) / 64 * np.array([np.cos(angle), np.sin(angle)])
    crop = ready(sample(gray, ((x0 + x1) / 2, (y0 + y1) / 2), step, (-step[1], step[0]), 64))[0]
    want = crop.reshape(3, 8, 8, 16, 4).mean((2, 4)).ravel()
    assert np.array(face["vector"]) == pytest.approx(want / np.linalg.norm(want), abs=2e-3)


def test_faces_are_told_apart_and_scored(tmp_path):
    folder = model(tmp_path)
    both = np.zeros((90, 200))
    both[:, :100], both[:, 100:] = 180, 240
    none = np.full((90, 200), 60)
    [seen, nobody] = faces(folder, save(tmp_path / "a.jpg", both), save(tmp_path / "b.jpg", none))
    assert [f["box"][0] for f in seen["faces"]] == pytest.approx([0.6 * 200, 0.1 * 200], abs=0.1)     # the surer first
    logit = lambda gray: 4 * (gray / 255 - 0.485) / 0.229  # noqa: E731
    assert [f["score"] for f in seen["faces"]] == pytest.approx([1 / (1 + np.exp(-logit(g))) for g in (240, 180)], abs=1e-3)
    assert nobody["faces"] == []


def test_one_face_found_twice_is_given_once_and_never_more_than_four(tmp_path):
    folder = model(tmp_path, faces=tiny.faces(boxes=((0.5, 0.5, 0.4, 0.4), (0.52, 0.5, 0.4, 0.4))))
    white = save(tmp_path / "w.jpg", np.full((64, 64), 250))
    assert len(faces(folder, white)[0]["faces"]) == 1
    (tmp_path / "2").mkdir()
    many = model(tmp_path / "2", faces=tiny.faces(boxes=[(0.06 + k / 8, 0.5, 0.1, 0.5) for k in range(8)]))
    assert len(faces(many, white)[0]["faces"]) == 4


@pytest.mark.parametrize("box", [(0.0, 0.0, 0.9, 0.9), (1.0, 1.0, 0.5, 0.5), (0.5, 0.5, 3.0, 3.0), (0.5, 0.5, 1e-6, 1e-6), (0.5, 0.5, 0.0, 0.3), (0.5, 0.5, -0.2, 0.3),
                                 (float("nan"), 0.5, 0.2, 0.2), (0.5, 0.5, float("inf"), 0.2), (1e30, 0.5, 0.2, 0.2)])
def test_a_box_that_is_cut_or_senseless_does_no_harm(tmp_path, box):
    folder = model(tmp_path, faces=tiny.faces(boxes=(box, box)))
    [seen] = faces(folder, save(tmp_path / "w.jpg", np.full((50, 70), 250)))
    if min(box[2:]) <= 0 or not np.isfinite(box).all() or abs(box[0]) > 9:
        assert seen["faces"] == []
    for face in seen["faces"]:
        assert np.isfinite(face["vector"]).all() and np.isfinite(face["points"]).all()


@pytest.mark.parametrize("which, made", [
    ("faces", b"not a network"), ("faces", tiny.landmarks(32)), ("faces", tiny.faces(64)), ("landmarks", tiny.landmarks(points=67)), ("landmarks", tiny.vectors()),
    ("vectors", tiny.vectors(size=128)), ("vectors", b""), ("vectors", tiny.vectors(kind=10)), ("vectors", tiny.vectors(kind=11)), ("vectors", tiny.vectors(kind=3))],
    ids=["not one", "another", "another size", "67 points", "a third", "too long a vector", "empty", "half numbers", "doubles", "whole numbers"])
def test_a_network_of_another_kind_or_size_is_refused_by_name(tmp_path, which, made):
    networks = tiny.write(tmp_path)
    networks[which][0].write_bytes(made)
    done = faces(model(tmp_path, networks=networks), check=False)
    assert done.returncode == 1 and f"networks.{which}" in done.stderr


def test_a_picture_that_cannot_be_read_is_said_and_the_next_one_read(tmp_path):
    (tmp_path / "bad.jpg").write_bytes(b"\xff\xd8 no")
    good = save(tmp_path / "w.jpg", np.full((50, 70), 250))
    seen = faces(model(tmp_path), tmp_path / "bad.jpg", tmp_path / "gone.jpg", good)
    assert ["error" in s for s in seen] == [True, True, False] and seen[2]["path"] == str(good)


NETWORKS, PHOTOS = os.environ.get("KIOSK_NETWORKS"), os.environ.get("KIOSK_PHOTOS")


@pytest.mark.skipif(not (NETWORKS and PHOTOS), reason="needs KIOSK_NETWORKS and KIOSK_PHOTOS")
def test_the_real_networks_say_the_same_as_in_python(tmp_path):
    ort = pytest.importorskip("onnxruntime")
    made, sizes = Path(NETWORKS), {"faces": 384, "landmarks": 256, "vectors": 224}
    folder = model(tmp_path, networks={n: (made / f"{n}.onnx", s) for n, s in sizes.items()})
    run = {n: ort.InferenceSession(made / f"{n}.onnx") for n in sizes}
    ask = lambda n, square: run[n].run(None, {run[n].get_inputs()[0].name: ready(square)})  # noqa: E731
    pictures = [save(tmp_path / f"{p.stem}.jpg", Image.open(p).convert("L")) for p in sorted(Path(PHOTOS).glob("*.jpg"))]
    found = 0
    for path, seen in zip(pictures, faces(folder, *pictures), strict=True):
        gray = np.asarray(Image.open(path))
        h, w = gray.shape
        dets, labels = ask("faces", sample(gray, (w / 2, h / 2), (w / 384, 0), (0, h / 384), 384))
        score = 1 / (1 + np.exp(-labels[0][:, 0]))
        assert bool(seen["faces"]) == bool(score.max() >= NUMBERS["face_least"])
        if not seen["faces"]:
            continue
        found += 1
        face, best = seen["faces"][0], score.argmax()
        cx, cy, bw, bh = dets[0][best] * [w, h, w, h]
        assert face["score"] == pytest.approx(score[best], abs=0.01)
        assert face["box"] == pytest.approx([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], abs=0.01 * max(w, h))
        x0, y0, x1, y1 = face["box"]                # from here on from the same box, so that one difference is not counted twice
        centre, side = ((x0 + x1) / 2, (y0 + y1) / 2), max(x1 - x0, y1 - y0)
        [maps] = ask("landmarks", sample(gray, centre, (1.25 * side / 256, 0), (0, 1.25 * side / 256), 256))
        points = np.array(face["points"])
        rows, columns = np.divmod(maps[0].reshape(68, -1).argmax(1), 64)
        plain = np.stack([centre[0] + (columns * 4 + 0.5 - 128) * 1.25 * side / 256, centre[1] + (rows * 4 + 0.5 - 128) * 1.25 * side / 256], 1)
        assert np.median(np.hypot(*(points[:, :2] - plain).T)) < 1.5 * 1.25 * side / 256
        assert points[:, 2] == pytest.approx(maps[0].max((1, 2)), abs=0.02)
        dx, dy = points[42:48, :2].mean(0) - points[36:42, :2].mean(0)
        step = side / 224 * np.array([dx, dy]) / np.hypot(dx, dy)
        [vector] = ask("vectors", sample(gray, centre, step, (-step[1], step[0]), 224))
        assert np.dot(face["vector"], vector[0] / np.linalg.norm(vector[0])) > 0.999
    assert found >= len(pictures) / 2
