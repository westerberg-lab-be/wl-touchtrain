"""Finish the carrier's routing with wl-pcbr's negotiated rip-up (the user's fallback order,
Task 13): the connections Freerouting and route_carrier.py's own finish left open, as one
stage, with everything else fixed. Writes hardware/carrier/routes/pcbr.json, which
`route_carrier.py build` replays after the Freerouting route file.

    pip install "wl-pcbr @ git+https://github.com/westerberg-lab-be/wl-pcbr.git@<wl.yaml's pin>"
    python hardware/gen/pcbr_finish.py            # then: <KiCad python> route_carrier.py build

It runs in an ordinary Python with wl-pcbr (and so numpy) installed, and calls KiCad's
Python twice: `route_carrier.py leftovers` (builds the board without pcbr.json, and lists
each net still in pieces, with the board's net class and board rules as KiCad reads them)
and wl-pcbr's `board_io extract` (that board's obstacles, its copper included, all hard).

The stage:
- nets: every net leftovers.json lists; one connection per piece after the first, from that
  piece to any earlier one (a pad, a track's copper, a via);
- layers: F.Cu and B.Cu; In2.Cu as well for the four nets ruling R74 lets cross the code bus
  (route_carrier.IN2_NETS), only inside IN2_AREA, at IN2_COST per mm; never In1.Cu;
- In2 tracks, at their full width, only under In1's filled GND (ruling R74a): every opening
  in the filled base board's In1 is a keep-out for them, and IN2_VIA_CLEARANCE keeps In1
  whole between the vias laid here. A run's own via holes are the only exception. After the
  search, IN2_EXITS can redraw an exit that clipped a cusp neither of those can see (the
  first board's search had one; the fibre revision's, Task 7, has none);
- rules: carrier.kicad_dru less the four rules wl-pcbr cannot apply (NOT_FOR_THE_ROUTER,
  each stricter without it or graded after), and a project file holding the net class and the
  board rules KiCad applies (carrier.kicad_pro holds none, so KiCad's defaults:
  leftovers.json);
- the search: `wl_pcbr.route.negotiate.negotiate`, the connections soft to each other and
  all other copper hard. The result is written only if it is complete (converged, nothing
  hard-blocked) and every In2 run is within IN2_RUN_CAP (R74a); otherwise this says what
  blocks it and writes nothing.

The route file is stamped with the Freerouting route file's sha256, the rules' digest, the
wl-pcbr commit and a hash of its own copper; `route_carrier.py build` refuses it if any of
the first or the last no longer holds.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
from importlib import metadata
from pathlib import Path

from wl_pcbr import kicad
from wl_pcbr.route.grid import Grid
from wl_pcbr.route.negotiate import Connection, negotiate
from wl_pcbr.route.rules import Rules
from wl_pcbr.route.search import Area

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CARRIER = ROOT / "hardware" / "carrier"
ROUTES = CARRIER / "routes"
ROUTE_FILE = ROUTES / "freerouting.json"
PCBR_FILE = ROUTES / "pcbr.json"
WORK = ROOT / "build" / "route-carrier" / "pcbr"
RC = HERE / "route_carrier.py"
PITCH = 0.05
MAX_ROUNDS = 120    # effort, not a rule: the search converges at round 91; negotiate's own
                    # default of 40 leaves one contested pair


def sha256(data: bytes | str) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def body_sha(doc: dict) -> str:
    """route_carrier.pcbr_body_sha, the same bytes."""
    return sha256(json.dumps({"tracks": doc["tracks"], "vias": doc["vias"],
                              "ripped": doc["ripped"]}, sort_keys=True))


def rc_constants() -> dict:
    """route_carrier.py's R74 constants and the board outline, read from its source (it
    imports pcbnew, which this Python does not have)."""
    tree = ast.parse(RC.read_text())
    want = {"IN2_NETS", "IN2_AREA", "IN2_COST", "IN2_MAX_RUN"}
    out = {}
    for n in tree.body:
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if getattr(t, "id", "") in want:
                    out[t.id] = ast.literal_eval(n.value)
    assert set(out) == want, out
    return out


def wl_pcbr_commit() -> str:
    d = json.loads(metadata.distribution("wl-pcbr").read_text("direct_url.json") or "{}")
    return d.get("vcs_info", {}).get("commit_id", "unknown")


# carrier.kicad_dru's rules wl-pcbr's reader refuses (it applies clearance,
# physical_clearance and track_width only, and refuses the rest rather than route against a
# default). Each is left out of the router's copy for a stated reason; kicad-cli DRC on the
# routed board, which reads the real file, grades every one of them.
NOT_FOR_THE_ROUTER = {
    "pcbway_edge": "edge_clearance 0.3 mm: carried as the board's copper-to-edge minimum "
                   "instead (EDGE_CLEARANCE)",
    "usb4105_shell": "hole_clearance 0.19 mm inside J2: the board's 0.25 mm holds instead, "
                     "which is stricter",
    "adc_miso_length": "a length: no router constraint; DRC and the judge grade it",
    "adc_clk_length": "a length: no router constraint; DRC grades it",
    "relief_0603": "how a pour meets a pad: the router lays no pour; DRC grades it",
}


# KiCad's DRC applies pcbway_edge's 0.3 mm over the board setup's 0.5 mm default: the routed
# board passes DRC with GND vias 0.35 mm from the edge. wl-pcbr reads no edge_clearance rule,
# so the project file and the obstacles carry 0.3 mm as the board's own minimum, the edge
# clearance KiCad enforces. Routing to 0.5 mm walled +5V off U1.A3, whose only way in is the
# 1.2 mm strip between U1's A column and the edge.
EDGE_CLEARANCE = 0.3


# Ruling R74a, condition 3: unbroken In1 over every In2 run. The openings In1 already has are
# keep-outs for In2 tracks (stage(), from the filled base board). The vias this search lays
# open In1 too, 0.2 mm round their pads: no further than the board's clearance keeps a track.
# But a web of In1 thinner than the pour's 0.25 mm minimum is not filled at all, and a 0.2 mm
# run between two vias at 0.2 mm clearance lies under just such a web. This much round a via
# keeps the web whole. It is stricter than the board's rule.
IN2_VIA_CLEARANCE = 0.23

# What IN2_VIA_CLEARANCE cannot see: two via holes in In1 less than 1.25 mm apart (two 0.5 mm
# radii and the pour's 0.25 mm) leave a cusp between them that the pour does not fill, and a run
# that leaves its own via on that side clips it. The exact measure (judge_carrier._in1_over_in2)
# found one, ADC_MOSI's via beside CODE6's, by 0.02 mm. The run's exit is redrawn after the
# search: the same net, layer and ends, the same length, straight up 0.3 mm before the diagonal.
# (net, the search's corners, the corners laid.) A search that gives other copper stops here.
# The first board's entry, ADC_MOSI's exit from (110.85, 107.9), went with that board's search:
# the fibre revision (Task 7) searched again, and the judge grades the new exits.
# The fibre revision's final route (seed 2, after the final review) has one: ADC_SCLK's run
# enters its via at (120.0, 88.05) up x = 119.95, and that via stands 0.84 mm from X1.1's
# +3V3 fanout via at (120.612, 88.625), down and right of it. The run's right edge clipped
# the cusp between the two holes by 0.000361 mm^2. Redrawn 0.15 mm left, back to x = 119.95 by
# y 88.1, and the same last 0.07 mm into the via, which the build trims as a corner fragment
# inside the via's pad, as before. Its ends and its length (7.043 mm) are unchanged. The cusp is
# now 0.15 mm farther off, and judge_carrier finds In1 whole over it. Other shapes were measured:
# x = 119.7 is also whole, and x = 120.0, straight up into the via, clips 0.0026 mm^2. A last leg
# drawn to the via's centre put copper at y 87.95, outside IN2_AREA.
IN2_EXITS: list = [
    ("ADC_SCLK", [(117.0, 93.85), (119.95, 90.9), (119.95, 88.1), (120.0, 88.05)],
                 [(117.0, 93.85), (119.8, 91.05), (119.8, 88.25), (119.95, 88.1),
                  (120.0, 88.05)]),
]


def redraw_exits(tracks: list) -> list:
    """`tracks` with each of IN2_EXITS's runs redrawn in place."""
    for net, old, new in IN2_EXITS:
        def segs(pts):
            return [{"net": net, "layer": "In2.Cu", "a": list(a), "b": list(b), "w": 0.2}
                    for a, b in zip(pts, pts[1:])]
        was = segs(old)
        at = [i for i in range(len(tracks)) if tracks[i:i + len(was)] == was]
        if len(at) != 1:
            raise SystemExit(f"pcbr: IN2_EXITS: {net}'s run from {old[0]} is not in this search's "
                             "copper; check the exits against judge_carrier.py and edit the list")
        tracks = tracks[:at[0]] + segs(new) + tracks[at[0] + len(was):]
    return tracks


def _drop_rule(text: str, name: str) -> str:
    i = text.index(f'(rule "{name}"')
    depth = 0
    for j in range(i, len(text)):
        depth += {"(": 1, ")": -1}.get(text[j], 0)
        if depth == 0:
            return text[:i] + text[j + 1:]
    raise ValueError(name)


def project_files(left: dict) -> Path:
    """carrier.kicad_dru less NOT_FOR_THE_ROUTER plus IN2_VIA_CLEARANCE's rule (first, so the
    board's own rules win over it), and a carrier.kicad_pro holding what KiCad applies."""
    d = WORK / "rules"
    d.mkdir(parents=True, exist_ok=True)
    dru = (CARRIER / "carrier.kicad_dru").read_text()
    for name in NOT_FOR_THE_ROUTER:
        dru = _drop_rule(dru, name)
    nets = " || ".join(f"B.NetName == '{n}'" for n in rc_constants()["IN2_NETS"])
    head = "(version 1)\n"
    assert dru.startswith(head)
    dru = head + f'''(rule "in2_run_between_vias"
\t(layer "In2.Cu")
\t(constraint clearance (min {IN2_VIA_CLEARANCE}mm))
\t(condition "A.Type == 'Via' && B.Type == 'Track' && ({nets})"))
''' + dru[len(head):]
    (d / "carrier.kicad_dru").write_text(dru)
    pro = {"net_settings": {"classes": [{"name": "Default", **left["default_netclass"]}],
                            "netclass_patterns": []},
           "board": {"design_settings": {"rules": {
               **left["board_rules"], "min_copper_edge_clearance": EDGE_CLEARANCE}}}}
    (d / "carrier.kicad_pro").write_text(json.dumps(pro, indent=1, sort_keys=True) + "\n")
    return d


def terminals(grid: Grid, piece: list, layers: tuple) -> list:
    pads = {p.key: p for p in grid.pads}
    out = []
    for it in piece:
        if "pad" in it:
            out.append(pads[f"{it['pad'][0]}.{it['pad'][1]}"])
        elif "via" in it:
            x, y = it["via"]
            r = 0.2
            out.append(Area(((x - r, y - r), (x + r, y - r), (x + r, y + r), (x - r, y + r)),
                            tuple(l for l in ("F.Cu", "B.Cu", "In2.Cu") if l in layers)))
        else:
            t = it["track"]
            if t["layer"] not in layers:
                continue
            (ax, ay), (bx, by) = t["a"], t["b"]
            L = math.hypot(bx - ax, by - ay)
            if L < 1e-6:
                continue
            h = t["w"] / 2 * 0.8
            nx, ny = -(by - ay) / L * h, (bx - ax) / L * h
            out.append(Area(((ax + nx, ay + ny), (bx + nx, by + ny), (bx - nx, by - ny),
                             (ax - nx, ay - ny)), (t["layer"],)))
    return out


def _seg_gap(a: dict, b: dict) -> float:
    """The distance between two tracks' centre lines (0 where they cross)."""
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    def to(p, s):
        (x0, y0), (x1, y1) = s["a"], s["b"]
        n = (x1 - x0) ** 2 + (y1 - y0) ** 2
        u = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - x0) * (x1 - x0)
                                                  + (p[1] - y0) * (y1 - y0)) / n))
        return math.dist(p, (x0 + u * (x1 - x0), y0 + u * (y1 - y0)))
    if (side(a["a"], a["b"], b["a"]) * side(a["a"], a["b"], b["b"]) < 0
            and side(b["a"], b["b"], a["a"]) * side(b["a"], b["b"], a["b"]) < 0):
        return 0.0
    return min(to(a["a"], b), to(a["b"], b), to(b["a"], a), to(b["b"], a))


def in2_runs(tracks: list) -> list[float]:
    """Each connected chain of In2 tracks, by length (mm). Tracks are one chain where their
    copper touches, whether or not their ends meet; judge_carrier._in2_runs, which grades the
    board, also counts a join through a via and the way across an overlap."""
    ts = [t for t in tracks if t["layer"] == "In2.Cu"]
    up = list(range(len(ts)))

    def top(k):
        while up[k] != k:
            up[k] = up[up[k]]
            k = up[k]
        return k
    for i, a in enumerate(ts):
        for j in range(i + 1, len(ts)):
            b = ts[j]
            if a["net"] == b["net"] and _seg_gap(a, b) <= (a["w"] + b["w"]) / 2:
                up[top(i)] = top(j)
    runs: dict = {}
    for k, t in enumerate(ts):
        runs[top(k)] = runs.get(top(k), 0.0) + math.dist(t["a"], t["b"])
    return sorted(runs.values())


# Ruling R74a (the controller, 2026-12-08): an In2 run may be up to 30 mm, if the judge finds
# no In2 plane island, no In2 cut across the +12V or +3V3 feed between source and loads, and
# unbroken In1 above every run. The first complete finish took LC_DRDY down In2 for 24.8 mm,
# over the 20 mm this file first held (route_carrier.IN2_MAX_RUN, which the grid router's own
# In2 joins still keep; it laid no In2 copper on this board). Narrower In2 windows tried
# afterwards (a y band, a per-net strip, a vertical preference) did not converge, or made
# longer runs.
IN2_RUN_CAP = 30.0

KEEP = ("GND", "+3V3", "+12V")     # plane nets: their copper is never taken up
# Each stage after the first takes up the Freerouting copper (not a plane net's, never
# special copper) of the nets that wall a stuck connection in and lie within this distance
# (mm) of its pieces: near first, wider only if that is not enough.
RIP_RADII = (1.5, 3.0, 6.0)


def _seg_d(p, a, b) -> float:
    ax, ay, bx, by = a[0], a[1], b[0], b[1]
    L2 = (bx - ax) ** 2 + (by - ay) ** 2
    u = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - ax) * (bx - ax)
                                               + (p[1] - ay) * (by - ay)) / L2))
    return math.dist(p, (ax + u * (bx - ax), ay + u * (by - ay)))


def walls_near(neg, left: dict, pad_at: dict, radius: float) -> list:
    """The Freerouting items (tracks and vias, as the route file holds them) of the nets
    named as walls of a stuck connection (hard-blocked, or still contested) that come within
    `radius` of that connection's net's pieces. Item by item, not whole nets: a net loses
    only its copper near the stuck connection, and its pieces join the next stage."""
    fr = json.loads(ROUTE_FILE.read_text())
    stuck = [k for k, _ in neg.hard_blocked] + [k for k, _ in neg.contested]
    named = {n for _, bl in neg.hard_blocked for n, o in bl if o == "freerouting+finish"}
    named |= {n for n, o in neg.blockers if o == "freerouting+finish"}
    named -= set(KEEP)
    pts = []
    for key in stuck:
        for piece in left["nets"].get(key.split("#")[0], []):
            for it in piece:
                if "pad" in it:
                    pts.append(pad_at[f"{it['pad'][0]}.{it['pad'][1]}"])
                elif "via" in it:
                    pts.append(tuple(it["via"]))
                else:
                    pts += [tuple(it["track"]["a"]), tuple(it["track"]["b"])]
    out = [t for t in fr["tracks"] if t["net"] in named and any(
        _seg_d(q, t["a"], t["b"]) - t["w"] / 2 <= radius for q in pts)]
    out += [v for v in fr["vias"] if v["net"] in named and any(
        math.dist(q, v["at"]) - 0.3 <= radius for q in pts)]
    return out


def stage(c: dict, rip: list, **neg_kw):
    """One wl-pcbr stage: the board without pcbr.json and without the Freerouting items in
    `rip`, every net still in pieces as connections, everything else hard. Returns
    (leftovers, rules, connections, Negotiated or None when nothing is open)."""
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "rip.json").write_text(json.dumps(rip) + "\n")
    r = subprocess.run([str(kicad.KICAD_PY), str(RC), "leftovers", "--out", str(WORK),
                        "--rip", str(WORK / "rip.json")], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stdout + r.stderr)
    left = json.loads((WORK / "leftovers.json").read_text())
    if left["freerouting_sha256"] != sha256(ROUTE_FILE.read_text()):
        raise SystemExit("leftovers.json was built from another route file")
    if not left["nets"]:
        return left, None, [], None
    obs_path = WORK / "obstacles.json"
    r = kicad.run_module("wl_pcbr.route.board_io", "extract",
                         str(WORK / "base" / "carrier.kicad_pcb"), str(obs_path))
    if r.returncode:
        raise SystemExit(r.stdout + r.stderr)
    obs = json.loads(obs_path.read_text())
    obs["design"]["min_copper_edge_clearance"] = EDGE_CLEARANCE    # EDGE_CLEARANCE's note
    rules = Rules.load(project_files(left), "carrier")
    xs = [q[0] for q in obs["outline"]["outer"]]
    ys = [q[1] for q in obs["outline"]["outer"]]
    grid = Grid((min(xs), min(ys), max(xs), max(ys)), pitch=PITCH, rules=rules)
    grid.add_obstacles(obs, origin="freerouting+finish")
    for k, poly in enumerate(left["in1_openings"]):     # the track's full width stays clear
        grid.add_keepout(poly, ("In2.Cu",), forbids=("tracks",), name=f"In1 opening {k}")

    a0, b0, a1, b1 = c["IN2_AREA"]
    X0, Y0, X1, Y1 = min(xs) - 1, min(ys) - 1, max(xs) + 1, max(ys) + 1
    not_in2 = tuple(Area(((p, q), (r_, q), (r_, s), (p, s)), ("In2.Cu",)) for p, q, r_, s in (
        (X0, Y0, X1, b0), (X0, b1, X1, Y1), (X0, b0, a0, b1), (a1, b0, X1, b1)))
    conns = []
    for net, pcs in sorted(left["nets"].items()):
        in2 = net in c["IN2_NETS"]
        layers = ("F.Cu", "B.Cu", "In2.Cu") if in2 else ("F.Cu", "B.Cu")
        kw = (("avoid", list(not_in2)), ("layer_cost", {"In2.Cu": c["IN2_COST"]})) if in2 else ()
        for i in range(1, len(pcs)):
            src = terminals(grid, pcs[i], layers)
            dst = [t for p in pcs[:i] for t in terminals(grid, p, layers)]
            conns.append(Connection(f"{net}#{i}", net, tuple(src), tuple(dst), layers, kw))
    print(f"pcbr: rip {len(rip)} Freerouting items of {sorted({i['net'] for i in rip})}; "
          f"{len(conns)} connections over {len(left['nets'])} nets", flush=True)
    neg = negotiate(grid, conns, group="pcbr", **neg_kw)
    print(f"pcbr: stop {neg.stop}, converged {neg.converged}, rounds {len(neg.rounds)}, "
          f"attempts {neg.attempts}, hard-blocked {[k for k, _ in neg.hard_blocked]}",
          flush=True)
    stage.pad_at = {p.key: tuple(p.at) for p in grid.pads}
    return left, rules, conns, neg


def main() -> int:
    global WORK
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--max-rounds", type=int, default=MAX_ROUNDS,
                    help="negotiation rounds per constant set (effort, not a rule)")
    ap.add_argument("--work", type=Path, default=WORK, help="scratch directory")
    ap.add_argument("--out", type=Path, default=PCBR_FILE, help="the route file to write")
    args = ap.parse_args()
    WORK, out_file = args.work.resolve(), args.out.resolve()
    c = rc_constants()
    WORK.mkdir(parents=True, exist_ok=True)
    rip: list = []
    log = []
    for esc in range(len(RIP_RADII) + 1):
        left, rules, conns, neg = stage(c, rip, max_rounds=args.max_rounds,
                                        stall_rounds=args.max_rounds)
        if neg is None:
            print("nothing is open: no pcbr.json needed")
            if out_file.exists():
                out_file.unlink()
            return 0
        log.append({"rip": rip, "stop": neg.stop, "converged": neg.converged,
                    "rounds": len(neg.rounds), "hard_blocked": neg.hard_blocked,
                    "contested": neg.contested, "blockers": neg.blockers,
                    "routed": sorted(neg.paths)})
        (WORK / "negotiation.json").write_text(json.dumps(log, indent=1, default=str) + "\n")
        if neg.complete:
            break
        # negotiated rip-up reaches only the group's copper: take up the Freerouting copper
        # that walls the stuck connections in, nearest first (RIP_RADII)
        if esc == len(RIP_RADII):
            break
        rip = rip + [it for it in walls_near(neg, left, stage.pad_at, RIP_RADII[esc])
                     if it not in rip]
    if not neg.complete:
        print(f"pcbr: INCOMPLETE after {len(log)} stages; nothing written (the whole report: "
              f"{WORK / 'negotiation.json'})")
        return 4
    tracks, vias = [], []
    for key in sorted(neg.paths):
        p = neg.paths[key]
        for t in p.tracks():
            pts = t["pts"]
            for a, b in zip(pts, pts[1:]):
                tracks.append({"net": t["net"], "layer": t["layer"],
                               "a": [round(a[0], 4), round(a[1], 4)],
                               "b": [round(b[0], 4), round(b[1], 4)], "w": t["width"]})
        for v in p.vias():
            vias.append({"net": v["net"], "at": [round(v["at"][0], 4), round(v["at"][1], 4)]})
    tracks = redraw_exits(tracks)
    if any(t["layer"] == "In1.Cu" for t in tracks):
        raise SystemExit("pcbr: a track on In1 (R74 forbids it)")
    bad = [t for t in tracks if t["layer"] == "In2.Cu" and t["net"] not in c["IN2_NETS"]]
    if bad:
        raise SystemExit(f"pcbr: a net R74 does not allow on In2: {bad[0]}")
    runs = in2_runs(tracks)
    if runs and max(runs) > IN2_RUN_CAP:
        (WORK / "rejected.json").write_text(json.dumps({"tracks": tracks, "vias": vias,
                                                         "ripped": rip}, indent=1) + "\n")
        print(f"pcbr: an In2 run of {max(runs):.2f} mm (> {IN2_RUN_CAP}, R74a); nothing written "
              f"(the copper: {WORK / 'rejected.json'})")
        return 5
    doc = {"what": "wl-pcbr's negotiated finish of the connections Freerouting and "
                   "route_carrier.py's finish left open, replayed by route_carrier.py build "
                   "after freerouting.json, less the Freerouting items in `ripped`, whose nets it "
                   "re-joined. "
                   "Never hand-edited: re-run hardware/gen/pcbr_finish.py.",
           "stages": [{"rip": len(s["rip"]), "stop": s["stop"], "rounds": s["rounds"],
                       "hard_blocked": [k for k, _ in s["hard_blocked"]]} for s in log],
           "connections": [{"key": k.key, "net": k.net} for k in conns],
           "max_rounds": args.max_rounds, "rounds": len(neg.rounds),
           "attempts": neg.attempts, "constants": neg.constants,
           "ripped": rip, "tracks": tracks, "vias": vias}
    doc["stamp"] = {"freerouting_sha256": left["freerouting_sha256"],
                    "rules_sha256": rules.sha256, "wl_pcbr": wl_pcbr_commit(),
                    "pitch": PITCH, "body_sha256": body_sha(doc)}
    out_file.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    print(f"pcbr: {len(tracks)} tracks, {len(vias)} vias, ripped {len(rip)} items, "
          f"In2 runs {runs} -> {out_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
