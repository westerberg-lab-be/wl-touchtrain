"""Check E's solver and its report (hardware/gen/copper_mesh.py, power_mesh.py): shapes whose resistance is known, then the routed board's own files."""

import math
import re
import sys
import tomllib
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "hardware" / "gen"))

import copper_mesh as cm  # noqa: E402
import fab_read as fr  # noqa: E402
import power_mesh as pm  # noqa: E402
import read_back as rb  # noqa: E402

STACK = cm.Stack([35.0, 35.0], [0.0, 1.5], 18.0, 2e-5)
SQUARE = 2e-5 / 0.035  # ohm a square


def _between(mesh, one, two, layers=((0,), (0,))):
    b = np.zeros(mesh.n)
    p, q = mesh.pad(one, list(layers[0])), mesh.pad(two, list(layers[1]))
    np.add.at(b, p, 1 / len(p))
    np.add.at(b, q, -1 / len(q))
    v = mesh.solve(b)
    return v[p].mean() - v[q].mean(), v


@pytest.mark.parametrize("angle", [0, 20, 45, 73])
@pytest.mark.parametrize("width,h", [(0.5, 0.1), (0.25, 0.05), (3.0, 0.1)])
def test_a_track_at_any_angle_has_its_resistance(angle, width, h):
    """The drop between two places far from the ends, over squares = length / width."""
    a = math.radians(angle)
    d = np.array([math.cos(a), math.sin(a)])
    line = fr.Shape(fr.capsule(0, 0, *(20 * d), width), True, "stroke")
    mesh = cm.Mesh([[line]], [], cm.Stack([35.0], [0.0], 18.0, 2e-5), h)
    _, v = _between(mesh, fr.circle(0, 0, width / 2), fr.circle(*(20 * d), width / 2))
    drop = v[mesh.pad(fr.circle(*(5 * d), width / 3), [0])].mean() - v[mesh.pad(fr.circle(*(15 * d), width / 3), [0])].mean()
    assert drop == pytest.approx(SQUARE * 10 / width, rel=0.05)
    k = mesh.sheet(v)[0]
    r, c = mesh.grid.cell(*(10 * d))
    assert k[r - 1:r + 2, c - 1:c + 2].mean() == pytest.approx(1 / width, rel=0.12)


def test_a_ring_between_two_circles():
    """ln(r2 / r1) / 2 pi squares, a shape no straight-line sum gives."""
    disc = fr.Shape(fr.circle(0, 0, 10, 400), True, "flash")
    hole = fr.Hole(0, 0, 2.0, True)
    mesh = cm.Mesh([[disc]], [hole], cm.Stack([35.0], [0.0], 18.0, 2e-5), 0.1)
    b = np.zeros(mesh.n)
    rim = fr.Grid.window(mesh.grid, fr.circle(0, 0, 9.9, 400))
    inner = fr.Grid.window(mesh.grid, fr.circle(0, 0, 9.7, 400))
    edge = np.zeros(mesh.shape[1:], bool)
    edge[rim[0], rim[1]] |= rim[2]
    edge[inner[0], inner[1]] &= ~inner[2]
    k = mesh.node[0][edge]
    np.add.at(b, k, -1 / len(k))
    b[mesh.via_node[0, 0]] += 1
    v = mesh.solve(b)
    assert v[mesh.via_node[0, 0]] - v[k].mean() == pytest.approx(SQUARE * math.log(9.8 / 1.0) / 2 / math.pi, rel=0.03)


def test_vias_carry_the_layer_change_and_do_not_share_equally():
    """Two strips joined by two vias in a row: each barrel's wall, and more in the via that is met first."""
    strips = [[fr.Shape(np.array([[0, 0], [10, 0], [10, 1], [0, 1]], float), True, "region")],
              [fr.Shape(np.array([[8, 0], [20, 0], [20, 1], [8, 1]], float), True, "region")]]
    holes = [fr.Hole(8.5, 0.5, 0.3, True), fr.Hole(9.5, 0.5, 0.3, True)]
    mesh = cm.Mesh(strips, holes, STACK, 0.05)
    _, v = _between(mesh, np.array([[0, 0], [.3, 0], [.3, 1], [0, 1]]), np.array([[19.7, 0], [20, 0], [20, 1], [19.7, 1]]), ((0,), (1,)))
    i = mesh.barrel_currents(v)
    assert i.sum() == pytest.approx(1, rel=1e-3)
    one = 2e-5 * 1.5 / (math.pi * 0.318 * 0.018)
    dv = v[mesh.via_node[0, 0]] - v[mesh.via_node[0, 1]]
    assert dv == pytest.approx(one * i[0], rel=1e-6)
    single = cm.Mesh(strips, holes[:1], STACK, 0.05)
    _, v = _between(single, np.array([[0, 0], [.3, 0], [.3, 1], [0, 1]]), np.array([[19.7, 0], [20, 0], [20, 1], [19.7, 1]]), ((0,), (1,)))
    assert single.barrel_currents(v)[0] == pytest.approx(1, rel=1e-3)


def test_open_copper_is_refused():
    two = [[fr.Shape(fr.rect(2, 1), True, "region"), fr.Shape(fr.rect(2, 1) + np.array([4, 0]), True, "region")]]
    mesh = cm.Mesh(two, [], cm.Stack([35.0], [0.0], 18.0, 2e-5), 0.1)
    with pytest.raises(ValueError, match="no way back"):
        _between(mesh, fr.rect(1, 1), fr.rect(1, 1) + np.array([4, 0]))


@pytest.fixture(scope="module")
def cu():
    return pm.Copper()


def test_a_faults_heat_by_the_formulas_themselves():
    """A 1 mm track of 35 um outside, 5 A: by IPC-2221, 0.048 x dT^0.44 x (mil^2)^0.725, 28 degC; for 1 ms, Onderdonk's, far less."""
    area = 0.035 / 0.0254 ** 2
    assert pm.fault_rise(1.0, 5.0, 0.035, False, 1e9, 45) == pytest.approx((5 / 0.048 / area ** 0.725) ** (1 / 0.44))
    assert pm.fault_rise(1.0, 5.0, 0.035, False, 1e-3, 45) == pytest.approx(0.111, abs=0.001)
    assert pm.fault_rise(2.0, 5.0, 0.035, False, 1e9, 45) == pytest.approx((5 / 0.048 / (area / 2) ** 0.725) ** (1 / 0.44)), "half the width"


def test_every_pin_of_the_limits_file_is_on_its_net_and_every_supply_goes_back(cu):
    """`check` refuses a pin on another net; and what goes out by the plugs comes back by them."""
    rails, takes = cu.limits["rail"], cu.limits["return"]["take"]
    for name, r in rails.items():
        net = cu.net_of(r["source"][0])
        assert {cu.net_of(p) for x in r["loads"] for p in x["pins"]} == {net} == {cu.net_of(p) for p in r["source"]}, name
        assert all(cu.net_of(p) == "GND" for x in r["loads"] for p in x["gnd"]), name
    assert all(cu.net_of(p) == "GND" for t in takes for p in t["pins"])
    names = {t["rail"] for t in takes}
    back = {n: pm.returned(rails, names, n) for n in names}
    assert back["VIN_12V_RAW"] + back["LIGHT_A"] + back["LIGHT_G"] == pytest.approx(65.4 + 65.4 + 52.2 + 104.4)
    assert back["USB_STAT_VBUS"] == pytest.approx(rails["USB_STAT_VBUS"]["loads"][0]["ma"])


def _alone(cu, *names, limits=None):
    """The named rails' drops, no ground."""
    lim = limits or cu.limits
    res = pm.Result()
    pm.drops(cu, {"rail": {n: lim["rail"][n] for n in names}}, res, [])
    return res


def _inside(poly, x, y):
    x0, y0 = poly.min(axis=0)
    x1, y1 = poly.max(axis=0)
    return x0 <= x <= x1 and y0 <= y <= y1


def by_hand(cu, net, one, two, amps) -> float:
    """mV from pin `one` to `two` by another way: length over width of `net`'s tracks and its barrels, a network of a few dozen
    resistors from the board file."""
    text = rb.BOARD.read_text()
    c = cu.limits["copper"]
    um = {"F.Cu": c["outer_um"], "B.Cu": c["outer_um"]}
    rho, wall, near = cu.stack.rho, c["barrel_um"] * 1e-3, {}

    def join(a, b, ohm):
        near.setdefault(a, []).append((b, ohm))
        near.setdefault(b, []).append((a, ohm))

    num, tag = r"([\d.]+)", f'(net "{net}")'
    pads = [p for ps in cu.pads.values() for p in ps if p.net == net]
    tracks = []
    for b in re.findall(r"\n\t\(segment\n.*?\n\t\)", text, re.S):
        if tag in b:
            ends = tuple(map(float, re.search(rf"start {num} {num}\)\s*\(end {num} {num}", b).groups()))
            tracks.append((re.search(r'layer "(.*?)"', b)[1], float(re.search(rf"width {num}", b)[1]), ends[:2], ends[2:]))
    for layer, w, a, b in tracks:
        stops = {p for la, _, *ends in tracks if la == layer for p in ends if abs(math.dist(a, p) + math.dist(p, b) - math.dist(a, b)) < 1e-4}
        stops = sorted(stops, key=lambda p: math.dist(a, p))  # another track may start on the way
        for p, q in zip(stops, stops[1:]):
            way = [(p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f) for f in np.linspace(0, 1, 201)]
            bare = np.mean([not any(_inside(o.poly, x, -y) for o in pads if layer in o.layers) for x, y in way])  # a pad is wide copper
            join((layer, *p), (layer, *q), 1e-7 + bare * rho * math.dist(p, q) / w / (um[layer] * 1e-3))
    for b in re.findall(r"\n\t\(via\n.*?\n\t\)", text, re.S):
        if tag in b:
            x, y = map(float, re.search(rf"at {num} {num}", b).groups())
            d = float(re.search(rf"drill {num}", b)[1])
            on = [min((k for k in near if k[0] == la), key=lambda k: math.dist(k[1:], (x, y))) for la in um]
            join(*on, rho * c["z_mm"][-1] / (math.pi * (d + wall) * wall))
    for p in pads:  # tracks that meet on a pad
        on = [k for k in near if k[0] in p.layers and _inside(p.poly, k[1], -k[2])]
        for k in on[1:]:
            join(on[0], k, 1e-7)
    ids = {k: i for i, k in enumerate(near)}
    g = np.zeros((len(ids), len(ids)))
    for k, ways in near.items():
        for n, r in ways:
            g[ids[k], ids[k]] += 1 / r
            g[ids[k], ids[n]] -= 1 / r
    at = [next(k for k in near if _inside(cu.pads[p][0].poly, k[1], -k[2]) and k[0] in cu.pads[p][0].layers) for p in (one, two)]
    push = np.zeros(len(ids))
    push[ids[at[0]]], push[ids[at[1]]] = amps, -amps
    v = np.linalg.lstsq(g, push, rcond=None)[0]
    return float(v[ids[at[0]]] - v[ids[at[1]]]) * 1000


def test_a_track_of_the_board_by_a_sum_of_its_pieces(cu):
    """One result by another way: the front module's 40 mA from F2 to J10. That track is only 7 mm long since revision 2, so what the sum
    leaves out counts: the way the current takes in a pad, about one square of copper for each of the three (F2, D9, J10)."""
    fall = _alone(cu, "FM_5V", limits={"rail": {"FM_5V": {k: v for k, v in cu.limits["rail"]["FM_5V"].items() if k != "feed"}}}).drops[0]["fall"]
    square = cu.stack.rho / (cu.limits["copper"]["outer_um"] * 1e-3) * 0.040 * 1000
    assert fall > 0.5
    assert fall == pytest.approx(by_hand(cu, "FM_5V", "F2.2", "J10.3", 0.040) + 3 * square, rel=0.07)


def test_a_long_track_of_the_board_by_a_sum_of_its_pieces(cu):
    """The same without that allowance on a long track with a via: ADC_SCLK, 45 mm, as if it carried 40 mA."""
    mesh = cu.mesh("U13.14")
    push = np.zeros(mesh.n)
    cu.put(mesh, push, ["U13.14"], 0.040)
    cu.put(mesh, push, ["U1.H10"], -0.040)
    v = mesh.solve(push)
    fall = (np.mean(cu.volts(mesh, v, "U13.14")) - np.mean(cu.volts(mesh, v, "U1.H10"))) * 1000
    assert fall == pytest.approx(by_hand(cu, "ADC_SCLK", "U13.14", "U1.H10", 0.040), rel=0.05)


def test_a_neck_cut_into_a_plane_is_found():
    """The control: +3V3's plane on In2, cut all round the two vias at U3 but for a neck of 0.12 mm. All of the board's 3.3 V passes there.
    With its loads raised to 330 mA together (+12V's plane was cut here before revision 2, with its 288 mA; that current is on F.Cu now), a neck
    that wide is over the limit by IPC-2221, and the whole plane is far under it."""
    whole = pm.Copper()
    rail = whole.limits["rail"]["+3V3"]
    more = 330.0 / sum(x["ma"] for x in rail["loads"])
    raised = {**whole.limits, "rail": {"+3V3": {**rail, "loads": [{**x, "ma": x["ma"] * more, "gnd": []} for x in rail["loads"]]}}}
    res = _alone(whole, "+3V3", limits=raised)
    assert res.tops["+3V3"] < 10 and not any("copper" in f for f in res.faults), res.faults
    files = rb.unzip((rb.FAB / "carrier-gerber.zip").read_bytes())
    name = "carrier-In2_Cu.g2"
    u3 = whole.pads["U3.5"][0]
    vias = [h for h in whole.holes if h.d < 0.35 and whole.pieces[2][whole.grid.cell(h.x + 0.25, h.y)] == whole.piece_at("U3.5")]
    under = [h for h in vias if math.hypot(h.x - u3.x, h.y - u3.y) < 3]
    assert len(under) == 2, under
    x0, x1 = min(h.x for h in under) - 0.6, max(h.x for h in under) + 0.6
    y0, y1 = min(h.y for h in under) - 0.6, max(h.y for h in under) + 0.6
    at = (y0 + y1) / 2
    path = [(x1, at - 0.16), (x1, y0), (x0, y0), (x0, y1), (x1, y1), (x1, at + 0.16)]  # a 0.2 mm slot, its ends round
    draw = "".join(f"X{round(x * 1e6)}Y{round(y * 1e6)}D0{1 if i else 2}*\n" for i, (x, y) in enumerate(path))
    cut = pm.Copper(files | {name: files[name].replace("M02*", f"%LPC*%\n%ADD99C,0.2*%\nD99*\n{draw}M02*")})
    res = _alone(cut, "+3V3", limits=raised)
    n = max((n for n in res.necks if n["net"] == "+3V3"), key=lambda n: n["rise"])
    assert n["layer"] == "In2.Cu" and math.hypot(n["x"] - x1, n["y"] - at) < 0.4, n
    assert res.tops["+3V3"] > whole.limits["limits"]["rise_c"] and any(f.startswith("+3V3: copper") for f in res.faults)


def _shorted(cu, pin):
    res = pm.Result()
    pm.shorts(cu, {"rail": {"+12V": cu.limits["rail"]["+12V"]}}, res, only={pin})
    (s,) = res.shorts
    return s, res.faults


def test_a_long_neck_at_u15s_pins_fails_a_short(cu):
    """The control of the shorts: +12V's copper at U15's pins 1 and 2 cut free but for a neck of 0.2 mm, 3 mm long. With F1's 8 A for 0.2 s that
    neck passes 260 degC, by heat in three dimensions; the same place uncut does not, with no limit of its own for any pin."""
    assert "short_known" not in str(cu.limits)
    s, faults = _shorted(cu, "U15.2")
    assert faults == [] and s["temp"] < 260, s
    files = rb.unzip((rb.FAB / "carrier-gerber.zip").read_bytes())
    name = "carrier-F_Cu.gtl"
    at, draw = -162.6, ""
    for side in (1, -1):  # a 0.2 mm slot each side, then round the pins
        path = [(105.4, at + side * 0.2), (108.5, at + side * 0.2), (108.5, at + (1.2 if side > 0 else -2.2))]
        draw += "".join(f"X{round(x * 1e6)}Y{round(y * 1e6)}D0{1 if i else 2}*\n" for i, (x, y) in enumerate(path))
    cut = pm.Copper(files | {name: files[name].replace("M02*", f"%LPC*%\n%ADD99C,0.2*%\nD99*\n{draw}M02*")})
    s, faults = _shorted(cut, "U15.2")
    assert s["temp"] > 260 and faults and s["layer"] == "F.Cu", s
    assert 105 < s["x"] < 108.9 and abs(s["y"] - at) < 0.3, s


def test_a_fuse_is_judged_as_warm_as_its_place():
    """The plan's normal current passes; more air, or a second and third tier of the light in normal use, does not."""
    f = tomllib.loads(pm.LIMITS.read_text())["fuse"]["F1"]
    assert pm.hold(f, 60) == 0.37 and pm.hold(f, 77.5) == pytest.approx(0.29) and pm.hold(f, 86) == 0.0, "the sheet's table, and nothing past it"
    faults = []
    pm.fuse("F1", f, 66.0, 13.0, 40.0, faults)
    assert faults == []
    pm.fuse("F1", f, 75.0, 13.0, 40.0, faults)
    assert len(faults) == 1 and "may open" in faults[0]
    pm.fuse("F1", {**f, "runs": [[0.288, "all three", True]]}, 66.0, 18.0, 40.0, faults)
    assert len(faults) == 2


def test_the_board_passes_check_e():
    """Every supply together, at the declared limits; then each supply shorted. (Some minutes of one processor.)"""
    res = pm.check()
    assert res.faults == []
    assert max(res.tops.values()) <= 20.0
