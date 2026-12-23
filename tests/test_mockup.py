"""The plywood mock-up (mechanical/mockup): the parts fit each other, the screen and the sight lines."""

from __future__ import annotations

import dataclasses
import sys
from itertools import combinations
from pathlib import Path

import pytest

pytest.importorskip("cadquery")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mechanical" / "mockup"))

import mockup as m  # noqa: E402


@pytest.fixture(scope="module", params=[12.0, 18.0], ids=["12mm", "18mm"])
def front(request):
    return m.build(dataclasses.replace(m.Settings(), board=request.param))


def apart(a, b) -> bool:
    """Whether their bounding boxes are, so that they cannot overlap: saves the slow exact check."""
    p, q = a.BoundingBox(), b.BoundingBox()
    return any(lo1 >= hi2 - 1e-6 or lo2 >= hi1 - 1e-6 for lo1, hi1, lo2, hi2 in (
        (p.xmin, p.xmax, q.xmin, q.xmax), (p.ymin, p.ymax, q.ymin, q.ymax), (p.zmin, p.zmax, q.zmin, q.zmax)))


def overlaps(solids: dict) -> list[tuple[str, str]]:
    return [(a, b) for (a, one), (b, two) in combinations(solids.items(), 2)
            if not apart(one, two) and one.intersect(two).Volume() >= 1.0]


def test_no_two_parts_fill_the_same_space(front):
    fixed = {p.name: p.solid() for p in front.parts if not p.name.startswith("insert")}
    fixed["screen"] = m.screen_solid(front.settings)
    assert overlaps(fixed) == []
    for p in front.parts:                                               # one insert at a time
        if p.name.startswith("insert"):
            assert not [n for n, other in fixed.items() if overlaps({n: other, p.name: p.solid()})], p.name


def test_two_parts_in_one_place_are_noticed(front):
    p = front.part("spout foot")
    assert overlaps({"foot": p.solid(), "again": dataclasses.replace(p, at=(p.at[0] + 5, *p.at[1:])).solid()})


def test_every_cut_lies_inside_its_board_with_wood_around_it(front):
    for p in front.parts:
        for c in p.cuts:
            x0, y0, x1, y1 = c.box()
            # A screw into the middle of another board's edge is half a board from this one's.
            least = m.LEAST_WOOD if c.name != "screw" else min(m.LEAST_WOOD, front.settings.board / 2 - c.r)
            assert min(x0, y0, p.width - x1, p.height - y1) >= least, (p.name, c)


def test_no_two_cuts_of_a_board_run_into_each_other(front):
    for p in front.parts:
        for a, b in combinations(p.cuts, 2):
            ax0, ay0, ax1, ay1 = a.box()
            bx0, by0, bx1, by1 = b.box()
            assert max(ax0 - bx1, bx0 - ax1, ay0 - by1, by0 - ay1) >= m.LEAST_WOOD, (p.name, a, b)


def test_the_whole_picture_shows_and_the_glass_edge_does_not(front):
    o = front.part("screen board").cut("screen")
    assert m.PICTURE[0] <= o.w < m.GLASS[0] and m.PICTURE[1] <= o.h < m.GLASS[1]


def test_the_screens_own_holes_meet_the_boards(front):
    p, s = front.part("screen board"), front.settings
    got = {(round(c.x - p.width / 2, 2), round(c.y + p.at[2], 2)) for c in p.cuts if c.name.startswith("strip")}
    assert got == {(y, z) for y in (-253.25, 253.25) for z in (-125.9, 0.0, 125.9)}
    assert s.board > 0


def test_the_camera_stands_on_its_plate_and_clears_the_screens_body(front):
    s = front.settings
    plate = front.part("camera plate").solid().BoundingBox()
    assert plate.zmax + m.CAMERA_BODY / 2 == pytest.approx(s.camera_z) and plate.zmin > m.SCREEN[1] / 2
    assert s.camera_z - m.CAMERA_BODY / 2 > m.SCREEN[1] / 2


@pytest.mark.parametrize("target", ["eyes", "spout"])
def test_the_camera_sees_the_eyes_and_the_spout_past_every_board(front, target):
    ray = front.sight_line(target)
    for p in front.parts:
        if p.name.startswith("spout") or (p.name.startswith("insert") and not p.shown):
            continue
        board = p.solid()
        assert apart(ray, board) or ray.intersect(board).Volume() < 1e-6, f"{p.name} hides the {target}"


def test_a_board_in_the_way_is_noticed(front):
    """The control: the sight-line check must fail when the camera's window is closed."""
    p = front.part("screen board")
    closed = dataclasses.replace(p, cuts=tuple(c for c in p.cuts if c.name != "camera"))
    assert front.sight_line("eyes").intersect(closed.solid()).Volume() > 1


def test_the_spouts_place_is_inside_what_the_slots_allow(front):
    s = front.settings
    assert front.spout_reach_x[0] <= s.spout_x <= front.spout_reach_x[1]
    assert front.spout_reach_z[0] <= s.spout_z <= front.spout_reach_z[1]
    assert front.spout_reach_x[1] - front.spout_reach_x[0] >= 40
    assert front.spout_reach_z[1] - front.spout_reach_z[0] >= 60


def test_every_insert_leaves_an_opening_no_larger_than_the_picture(front):
    inserts = [p for p in front.parts if p.name.startswith("insert")]
    assert len(inserts) == len(front.settings.openings)
    for p in inserts:
        c = p.cut("head")
        assert c.w <= m.PICTURE[0] and c.h <= m.PICTURE[1]


def test_the_cutting_files_read_back_at_the_size_drawn(front, tmp_path):
    import ezdxf
    from ezdxf import bbox

    for path, p in zip(m.write_dxf(front, tmp_path), front.parts, strict=True):
        doc = ezdxf.readfile(path)
        assert doc.header["$INSUNITS"] == 4                             # millimetres
        size = bbox.extents(doc.modelspace().query('*[layer=="CUT"]')).size
        assert (size.x, size.y) == pytest.approx((p.width, p.height), abs=0.01)
        assert len(doc.modelspace().query('*[layer=="CUT"]')) == 1 + len(p.cuts)


def test_every_screw_goes_into_the_edge_of_another_board(front):
    """Each screw hole, run on through its board, meets the wood behind it, in no other board's hole."""
    shown = [p for p in front.parts if not p.name.startswith("insert")]
    for p in shown:
        a, u = m.cq.Vector(*p.along), m.cq.Vector(*p.up)
        out = a.cross(u)
        for c in (c for c in p.cuts if c.name == "screw"):
            at = m.cq.Vector(*p.at) + a * c.x + u * c.y
            met = [q.name for q in shown if q is not p for way in (at + out * (p.thick + 10), at - out * 10)
                   if q.solid().isInside(way, 1e-3)]
            assert len(met) == 1, (p.name, c, met)


def test_the_animal_sees_the_whole_picture(front):
    eyes = m.cq.Vector(front.settings.eyes_x, 0, 0)
    for y in (-0.5, 0.0, 0.5):
        for z in (-0.5, 0.0, 0.5):
            there = m.cq.Vector(0, y * m.PICTURE[0], z * m.PICTURE[1])
            ray = m.cq.Edge.makeLine(eyes, there)
            for p in front.parts:
                board = p.solid()
                assert apart(ray, board) or ray.distance(board) > 0, f"{p.name} hides the picture at {there.toTuple()}"
