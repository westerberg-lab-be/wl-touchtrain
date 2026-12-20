"""The routed carrier's judge: floorplan.md s5's routing rules, measured on the board file.

    <KiCad python> hardware/gen/judge_carrier.py [BOARD] > facts.json

It runs under KiCad's own Python (pcbnew) and prints what it measures as JSON; the verdicts
are tests/test_routing.py's. It reads the board as written, after the zones are filled, and
trusts nothing the router or route_carrier.py said about it. DRC (kicad-cli) is the other
half of the gate, and covers the rules the .kicad_dru states (camera_barrier, adc_miso_length,
adc_clk_length, power_width, pcbway_edge, the clearances).
"""
from __future__ import annotations

import json
import math
import re
import shutil
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import pcbnew

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import tomllib  # noqa: F401
except ModuleNotFoundError:     # KiCad 10's Python is 3.9: pip's vendored tomli reads the TOML
    import types
    from pip._vendor import tomli as _tomli
    sys.modules["tomllib"] = types.SimpleNamespace(
        load=lambda fp, **kw: _tomli.loads(fp.read().decode(), **kw), loads=_tomli.loads)
import gen_carrier_fibre  # noqa: E402  (the fibre parts' designators, by role)

FIB = gen_carrier_fibre.build()[1]
BOARD = ROOT / "hardware" / "carrier" / "routed" / "carrier.kicad_pcb"
NM = 1_000_000
POWER_NETS = ("+12V", "VIN_12V_RAW", "VIN_12V_FUSED", "+5V",
              "LIGHT_R_SINK", "LIGHT_G_SINK", "LIGHT_A_SINK", "+5V_FIB", "FIB_LED_A", "FIB_LED_K")
# the nets s5 (and the task) want over unbroken In1
OVER_IN1 = ("ADC_MISO", "ADC_MOSI", "ADC_SCLK", "ADC_CS_N", "LC_CS_N", "ADC_CLK", "LC_REFP",
            "LC_REFN", "PD_K", "PD_INN", "WITNESS", "WITNESS_IN", "USB_DP",
            "USB_DM", "MASS_AINP", "MASS_AINN", "LC_AINP", "LC_AINN",
            # the fibre revision: the reward line to the LED's switch, and the status USB
            "DOSE_5V", "USB_STAT_DP", "USB_STAT_DM")
CLAMPS = [("J12", "1", "D13", "1", "2"),
          ("J8", "1", "D5", "2", "1"), ("J9", "2", "D6", "2", "1"), ("J9", "3", "D7", "2", "1"),
          ("J10", "5", "D8", "1", "2"), ("J10", "3", "D9", "1", "2")]


def mm(v):
    return v / NM


def _seg_dist(p, a, b) -> float:
    """Distance (nm) from point p to segment ab."""
    ax, ay, bx, by, px, py = a.x, a.y, b.x, b.y, p.x, p.y
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    u = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(ax + u * dx - px, ay + u * dy - py)


def pt(p):
    return (round(mm(p.x), 4), round(mm(p.y), 4))


class Net:
    """One net's copper as a graph: nodes are pads (by "REF.NUM"), vias and track ends;
    tracks are edges. Two ends join when they coincide on a layer they share, or when one
    lies in a pad's copper on that layer. Ends that meet inside a pad join through the pad
    only: two tracks drawn to a clamp pad's centre meet at the clamp, and a walk from the
    connector must pass the clamp's pad to reach the line beyond it."""

    def __init__(self, board, name, skip_layers=()):
        self.board, self.name = board, name
        self.pads = [p for p in board.GetPads() if p.GetNetname() == name]
        self.tracks = [t for t in board.GetTracks() if t.GetNetname() == name
                       and t.Type() != pcbnew.PCB_VIA_T and t.GetLayer() not in skip_layers]
        self.vias = [t for t in board.GetTracks() if t.GetNetname() == name
                     and t.Type() == pcbnew.PCB_VIA_T]
        self.adj = defaultdict(set)
        self.length = {}
        for i, t in enumerate(self.tracks):
            a, b = ("end", i, 0), ("end", i, 1)
            self.adj[a].add(b)
            self.adj[b].add(a)
            self.length[(a, b)] = self.length[(b, a)] = mm(t.GetLength())
        ends = [(("end", i, k), (t.GetStart() if k == 0 else t.GetEnd()), t.GetLayer())
                for i, t in enumerate(self.tracks) for k in (0, 1)]
        in_pad = {n: any(pad.IsOnLayer(l) and pad.HitTest(p) for pad in self.pads)
                  for n, p, l in ends}
        for n1, p1, l1 in ends:
            for n2, p2, l2 in ends:
                if n1 < n2 and l1 == l2 and (p1 - p2).EuclideanNorm() < 1000 and not in_pad[n1]:
                    self.join(n1, n2)
            for j, v in enumerate(self.vias):
                if (p1 - v.GetPosition()).EuclideanNorm() < v.GetWidth(l1) / 2:
                    self.join(n1, ("via", j))
            # an end on another track's body (a T): joined to that track's two ends, at the
            # distances along it
            if not in_pad[n1]:
                for j, t in enumerate(self.tracks):
                    if j == n1[1] or t.GetLayer() != l1:
                        continue
                    a, b = t.GetStart(), t.GetEnd()
                    if min((p1 - a).EuclideanNorm(), (p1 - b).EuclideanNorm()) < 1000:
                        continue
                    if _seg_dist(p1, a, b) < t.GetWidth() / 2:
                        for k, q in ((0, a), (1, b)):
                            e = ("end", j, k)
                            self.adj[n1].add(e)
                            self.adj[e].add(n1)
                            self.length[(n1, e)] = self.length[(e, n1)] = mm((p1 - q).EuclideanNorm())
            for pad in self.pads:
                if pad.IsOnLayer(l1) and pad.HitTest(p1):
                    self.join(n1, self.pad_node(pad))

    def join(self, a, b):
        self.adj[a].add(b)
        self.adj[b].add(a)
        self.length.setdefault((a, b), 0.0)
        self.length.setdefault((b, a), 0.0)

    @staticmethod
    def pad_node(pad):
        return ("pad", f"{pad.GetParentFootprint().GetReference()}.{pad.GetNumber()}")

    def first_pads_from(self, start, transparent=()):
        """Walk the copper out of pad `start`; return the pads met first on every branch
        (pads whose ref is in `transparent` are walked through), and how many vias the walk
        passes before it meets them (a via could reach a plane, which this graph does not
        follow)."""
        s = ("pad", start)
        seen, stack, met, vias = {s}, [s], set(), set()
        while stack:
            n = stack.pop()
            nxt = [m for m in self.adj[n] if m not in seen]
            if n[0] == "via":
                vias.add(n)
            for m in nxt:
                seen.add(m)
                if m[0] == "pad" and m[1].split(".")[0] not in transparent:
                    met.add(m[1])
                    continue
                stack.append(m)
        return sorted(met), len(vias)

    def _dijkstra(self, src):
        import heapq
        dist = {src: 0.0}
        todo = [(0.0, src)]
        while todo:
            d, n = heapq.heappop(todo)
            if d > dist[n]:
                continue
            for m in self.adj[n]:
                nd = d + self.length.get((n, m), 0.0)
                if nd < dist.get(m, 1e18):
                    dist[m] = nd
                    heapq.heappush(todo, (nd, m))
        return dist

    def path_mm(self, a, bs):
        """The shortest track path (mm) from pad `a` to the nearest of pads `bs` through this
        net's tracks and vias, or None if no track path joins them (a plane does not count)."""
        d = self._dijkstra(("pad", a))
        got = [d[("pad", b)] for b in bs if ("pad", b) in d]
        return round(min(got), 3) if got else None

    def tree_arms(self, pads):
        """For a net of three pads routed as a tree: the length of copper from each pad to
        the point where the three paths meet."""
        def dijkstra(src):
            dist = {src: 0.0}
            todo = [(0.0, src)]
            import heapq
            while todo:
                d, n = heapq.heappop(todo)
                if d > dist[n]:
                    continue
                for m in self.adj[n]:
                    nd = d + self.length.get((n, m), 0.0)
                    if nd < dist.get(m, 1e18):
                        dist[m] = nd
                        heapq.heappush(todo, (nd, m))
            return dist
        ds = {p: dijkstra(("pad", p)) for p in pads}
        a, b, c = pads
        # the meeting node minimises the sum of the three distances
        meets = [(ds[a][n] + ds[b][n] + ds[c][n], n) for n in ds[a] if n in ds[b] and n in ds[c]]
        if not meets:       # the three pads are not joined: no tree to measure
            return None, None
        best = min(meets)
        n = best[1]
        return {p: round(ds[p][n], 3) for p in pads}, round(best[0], 3)


def zone_fill(board, net, layer):
    for z in board.Zones():
        if not z.GetIsRuleArea() and z.GetNetname() == net and z.IsOnLayer(layer):
            yield z.GetFilledPolysList(layer)


def judge(path: Path) -> dict:
    b = pcbnew.LoadBoard(str(path))
    facts: dict = {}
    pads_all = list(b.GetPads())
    tracks = [t for t in b.GetTracks() if t.Type() != pcbnew.PCB_VIA_T]
    vias = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    facts["counts"] = {"tracks": len(tracks), "vias": len(vias),
                       "zones": len([z for z in b.Zones() if not z.GetIsRuleArea()]),
                       "rule_areas": len([z for z in b.Zones() if z.GetIsRuleArea()])}
    facts["track_length_mm"] = round(sum(mm(t.GetLength()) for t in tracks), 1)

    # --- the spark gaps: the stubs as s5 prescribes them -----------------------------------
    sg = {}
    for ref in ("SG1", "SG2"):
        fp = b.FindFootprintByReference(ref)
        out = {}
        for pad in fp.Pads():
            net = pad.GetNetname()
            on = [t for t in tracks if t.GetNetname() == net and t.GetLayer() == pcbnew.F_Cu
                  and (pad.HitTest(t.GetStart()) or pad.HitTest(t.GetEnd()))]
            out[pad.GetNumber()] = {
                "net": net,
                "tracks": [{"start": pt(t.GetStart()), "end": pt(t.GetEnd()),
                            "width": mm(t.GetWidth())} for t in on]}
        gv = [v for v in vias if v.GetNetname() == "GND"
              and any((v.GetPosition() - t.GetEnd()).EuclideanNorm() < 1000
                      or (v.GetPosition() - t.GetStart()).EuclideanNorm() < 1000
                      for t in tracks if t.GetNetname() == "GND"
                      and fp.Pads()[0].GetNetname() != "GND"
                      and any(p.HitTest(t.GetStart()) or p.HitTest(t.GetEnd())
                              for p in fp.Pads() if p.GetNetname() == "GND"))]
        out["gnd_via"] = [pt(v.GetPosition()) for v in gv]
        # does the via land in GND copper on In1 (the plane), and is it in a pour anywhere?
        out["gnd_via_in_plane"] = [any(fs.Contains(v.GetPosition()) for fs in
                                       zone_fill(b, "GND", pcbnew.In1_Cu)) for v in gv]
        out["pos"] = pt(fp.GetPosition())
        sg[ref] = out
    facts["spark_gaps"] = sg

    # --- nets as graphs ----------------------------------------------------------------------
    def layers_of(net):
        return sorted({t.GetLayerName() for t in tracks if t.GetNetname() == net})

    def nvias(net):
        return len([v for v in vias if v.GetNetname() == net])

    def length(net):
        return round(sum(mm(t.GetLength()) for t in tracks if t.GetNetname() == net), 3)

    miso = Net(b, "ADC_MISO")
    arms, total = miso.tree_arms(["U1.I10", "U13.15", "U14.15"])
    facts["adc_miso"] = {"arms": arms, "tree_length": total, "length": length("ADC_MISO"),
                         "vias": nvias("ADC_MISO")}
    facts["adc_clk"] = {"layers": layers_of("ADC_CLK"), "vias": nvias("ADC_CLK"),
                        "length": length("ADC_CLK")}
    facts["lc_ref"] = {n: {"layers": layers_of(n), "vias": nvias(n), "length": length(n)}
                       for n in ("LC_REFP", "LC_REFN")}

    # clamps: from the connector pin, the first pad met is the clamp's, and nothing forks
    cl = {}
    for conn, pin, clamp, sig, gnd in CLAMPS:
        net = b.FindFootprintByReference(conn).FindPadByNumber(pin).GetNetname()
        met, nv = Net(b, net).first_pads_from(f"{conn}.{pin}")
        # the clamp's GND pad: its own via, and how far it is
        gp = b.FindFootprintByReference(clamp).FindPadByNumber(gnd)
        g_on = [t for t in tracks if t.GetNetname() == "GND"
                and (gp.HitTest(t.GetStart()) or gp.HitTest(t.GetEnd()))]
        gvia = []
        for t in g_on:
            for v in vias:
                if v.GetNetname() == "GND" and any(
                        (v.GetPosition() - p).EuclideanNorm() < 1000 for p in (t.GetStart(), t.GetEnd())):
                    gvia.append(round(mm((v.GetPosition() - gp.GetPosition()).EuclideanNorm()), 3))
        cl[f"{conn}.{pin}"] = {"net": net, "clamp": f"{clamp}.{sig}", "first_pads": met,
                               "vias": nv, "gnd_via_mm": sorted(gvia)}
    facts["clamps"] = cl
    usb = {}
    for net in ("USB_DP", "USB_DM"):
        g = Net(b, net)
        for pad in g.pads:
            ref = pad.GetParentFootprint().GetReference()
            if ref == "J2":
                met, nv = g.first_pads_from(f"J2.{pad.GetNumber()}", transparent=("J2",))
                usb[f"J2.{pad.GetNumber()}"] = {"net": net, "first_pads": met}
    facts["usb"] = usb
    # the status USB-C (R79): each of its data pads meets its TPD2E2U06 first
    usb_stat = {}
    j = FIB["JUSB_STAT"]
    for net in ("USB_STAT_DP", "USB_STAT_DM"):
        g = Net(b, net)
        for pad in g.pads:
            if pad.GetParentFootprint().GetReference() == j:
                met, nv = g.first_pads_from(f"{j}.{pad.GetNumber()}", transparent=(j,))
                usb_stat[f"{j}.{pad.GetNumber()}"] = {"net": net, "first_pads": met}
    facts["usb_stat"] = usb_stat

    # each receiver's 100 nF (the contract: leads <= 20 mm): the track path from the receiver's
    # VCC pin (2) to the capacitor's +5V_FIB pad, and from its GND pad to the receiver's pin 3
    # (the contract: "100 nF pin 2 to pin 3"; pin 7, the HFBR's other COMMON, does not count)
    vcc, gnd = Net(b, "+5V_FIB"), Net(b, "GND")
    byp = {}
    for rx, cap in (("WIT_RX", "WIT_RX_C"), ("STAT_RX", "STAT_RX_C")):
        r, c = FIB[rx], FIB[cap]
        if not (b.FindFootprintByReference(c) and b.FindFootprintByReference(r)):
            byp[r] = {"cap": c, "vcc_mm": None, "gnd_pin": None, "gnd_mm": None}  # none here
            continue
        cp = {p.GetNetname(): p.GetNumber() for p in b.FindFootprintByReference(c).Pads()}
        (g3,) = [p for p in b.FindFootprintByReference(r).Pads() if p.GetNumber() == "3"]
        byp[r] = {"cap": c, "vcc_mm": vcc.path_mm(f"{r}.2", [f"{c}.{cp['+5V_FIB']}"]),
                  "gnd_pin": f"{r}.3 {g3.GetNetname()}",
                  "gnd_mm": gnd.path_mm(f"{c}.{cp['GND']}", [f"{r}.3"])}
    facts["rx_bypass"] = byp
    # the MCP2221A's capacitors (the final review), measured as the receivers' are: the track
    # path from each capacitor's +3V3 pad to its own pin (the 470 nF to VUSB, the 100 nF to VDD)
    v33, u = Net(b, "+3V3"), FIB["USBSER"]
    mb = {}
    for cap, pin in (("USBSER_C", "11"), ("USBSER_C_VDD", "1")):      # [mcp2221a].pins_sl
        c = FIB[cap]
        if not b.FindFootprintByReference(c):
            mb[c] = {"pin": f"{u}.{pin}", "mm": None}
            continue
        cp = {p.GetNetname(): p.GetNumber() for p in b.FindFootprintByReference(c).Pads()}
        mb[c] = {"pin": f"{u}.{pin}", "mm": v33.path_mm(f"{u}.{pin}", [f"{c}.{cp['+3V3']}"])}
    facts["mcp_bypass"] = mb

    # the reward LED's switched loop (a routing note, not a rule): each leg's track path
    tx, res, q = FIB["TX"], FIB["TX_R"], FIB["TX_Q"]
    led = Net(b, "FIB_LED_A"), Net(b, "FIB_LED_K")
    facts["led_loop"] = {
        "C_HF-R": vcc.path_mm(f"{FIB['TX_C_HF']}.1", [f"{res}.1"]),
        "R-anode": led[0].path_mm(f"{res}.2", [f"{tx}.2"]),
        "cathode-Q": led[1].path_mm(f"{tx}.3", [f"{q}.3"])}

    # DOSE_5V (a routing note): its length, layers, vias and nearest LIGHT_* or +12V copper on
    # its own layer
    dt = [t for t in tracks if t.GetNetname() == "DOSE_5V"]
    # (every LIGHT_* net: the sinks, the rails and, since Task 7 fix round 2, the gates)
    far = [t for t in tracks + vias
           if t.GetNetname() == "+12V" or t.GetNetname().startswith("LIGHT_")]
    near_mm = None
    for t in dt:
        for o in far:
            if o.Type() != pcbnew.PCB_VIA_T and o.GetLayer() != t.GetLayer():
                continue
            gap = _track_gap(t, o)
            near_mm = gap if near_mm is None or gap < near_mm else near_mm
    facts["dose_5v"] = {"length": length("DOSE_5V"), "layers": layers_of("DOSE_5V"),
                        "vias": nvias("DOSE_5V"),
                        "nearest_light_or_12v_mm": None if near_mm is None else round(near_mm, 3)}
    # VBUS_HOST's clamp (R75): from each of J2's VBUS pads (through J2's own VBUS pads) the
    # copper meets D14's line pad first, with no via, and D14's GND pad has its own via
    vb = Net(b, "VBUS_HOST")
    gp = b.FindFootprintByReference("D14").FindPadByNumber("2")
    g_on = [t for t in tracks if t.GetNetname() == "GND"
            and (gp.HitTest(t.GetStart()) or gp.HitTest(t.GetEnd()))]
    gvia = sorted(round(mm((v.GetPosition() - gp.GetPosition()).EuclideanNorm()), 3)
                  for t in g_on for v in vias if v.GetNetname() == "GND" and any(
                      (v.GetPosition() - q).EuclideanNorm() < 1000 for q in (t.GetStart(), t.GetEnd())))
    vbus = {}
    for pad in vb.pads:
        if pad.GetParentFootprint().GetReference() == "J2":
            met, nv = vb.first_pads_from(f"J2.{pad.GetNumber()}", transparent=("J2",))
            vbus[f"J2.{pad.GetNumber()}"] = {"first_pads": met, "vias": nv}
    r21 = b.FindFootprintByReference("R21").FindPadByNumber("1")
    j2a9 = b.FindFootprintByReference("J2").FindPadByNumber("A9")
    facts["vbus_clamp"] = {"pads": vbus, "gnd_via_mm": gvia,
                           "r21_from_j2_mm": round(mm((r21.GetPosition() - j2a9.GetPosition())
                                                      .EuclideanNorm()), 2)}
    kel = {}
    for ref, pin in (("NT1", "1"), ("NT2", "1")):
        pad = b.FindFootprintByReference(ref).FindPadByNumber(pin)
        net = pad.GetNetname()
        met, nv = Net(b, net).first_pads_from(f"{ref}.{pin}")
        in_pour = any(_touches(fs, pad) for fs in zone_fill(b, net, pcbnew.F_Cu))
        kel[f"{ref}.{pin}"] = {"net": net, "first_pads": met, "vias": nv,
                               "touches_pour": in_pour}
    facts["kelvin"] = kel

    # PD_INN: other nets' tracks and vias within 1 mm of its tracks
    # (the placement puts other nets' pads within 1 mm of the node: a track of theirs is not
    # counted while it is within 0.35 mm of its own pad, where it leaves the pad)
    pdt = [t for t in tracks if t.GetNetname() == "PD_INN" and t.GetLayer() == pcbnew.F_Cu]
    pd_bb = pcbnew.BOX2I()
    for p in pdt:
        pd_bb.Merge(p.GetBoundingBox())
    pd_bb.Inflate(2 * NM)
    near = []
    for t in tracks + vias:
        if t.GetNetname() == "PD_INN" or not t.IsOnLayer(pcbnew.F_Cu):
            continue
        if not pd_bb.Intersects(t.GetBoundingBox()):
            continue
        own = [p.GetEffectivePolygon(pcbnew.F_Cu, pcbnew.ERROR_INSIDE) for p in pads_all
               if p.GetNetname() == t.GetNetname() and p.IsOnLayer(pcbnew.F_Cu)
               and pd_bb.Intersects(p.GetBoundingBox())]
        gap = _pd_gap(pdt, t, own)
        if gap is not None and gap < 1.0 - 1e-6:
            near.append({"net": t.GetNetname(), "gap": round(gap, 3), "at": pt(t.GetStart())})
    facts["pd_inn"] = {"length": length("PD_INN"), "layers": layers_of("PD_INN"),
                       "vias": nvias("PD_INN"), "other_routing_within_1mm": near}

    # power widths
    facts["power_min_width"] = {n: min([mm(t.GetWidth()) for t in tracks if t.GetNetname() == n]
                                       or [None]) for n in POWER_NETS}

    # In1 under the critical nets: sample every 0.25 mm along every outer-layer track
    # In1's GND fill with every drilled item's antipad filled back in (its copper grown by
    # 0.6 mm): what is still missing is a split or a cut-out (a rule area, another zone, the
    # edge), not the clearance round a hole
    in1 = pcbnew.SHAPE_POLY_SET()
    for fs in zone_fill(b, "GND", pcbnew.In1_Cu):
        in1.BooleanAdd(fs)
    for it in [p for p in pads_all if p.HasHole()] + vias:
        ps = pcbnew.SHAPE_POLY_SET()
        it.TransformShapeToPolygon(ps, pcbnew.In1_Cu, int(0.6 * NM), int(0.005 * NM),
                                   pcbnew.ERROR_OUTSIDE)
        if ps.OutlineCount() == 0:          # a via or pad with no In1 copper: use its hole
            c = it.GetPosition()
            r = int(0.6 * NM + (it.GetDrillSizeX() if it.Type() == pcbnew.PCB_PAD_T
                                else it.GetDrillValue()) / 2 + 0.25 * NM)
            ps.NewOutline()
            for k in range(16):
                a2 = math.radians(22.5 * k)
                ps.Append(int(c.x + r * math.cos(a2)), int(c.y + r * math.sin(a2)))
        in1.BooleanAdd(ps)
    in1.Simplify()
    gaps = defaultdict(list)
    for t in tracks:
        if t.GetNetname() not in OVER_IN1:
            continue
        L = mm(t.GetLength())
        n = max(1, int(L / 0.25))
        for k in range(n + 1):
            s0, e0 = t.GetStart(), t.GetEnd()
            p = pcbnew.VECTOR2I(int(s0.x + (e0.x - s0.x) * k / n), int(s0.y + (e0.y - s0.y) * k / n))
            if not in1.Contains(p):
                gaps[t.GetNetname()].append(pt(p))
    facts["off_in1"] = {k: v[:5] + ([f"... {len(v)} points"] if len(v) > 5 else [])
                        for k, v in gaps.items()}

    # vias in SMD pads, and via-to-pad gaps of any net
    vip, close = [], []
    pads = list(b.GetPads())
    for v in vias:
        for p in pads:
            if not p.IsOnLayer(pcbnew.F_Cu) and not p.IsOnLayer(pcbnew.B_Cu):
                continue
            bb = p.GetBoundingBox()
            if not bb.Inflate(NM).Contains(v.GetPosition()):
                continue
            for lay in (pcbnew.F_Cu, pcbnew.B_Cu):
                if not p.IsOnLayer(lay):
                    continue
                ps = p.GetEffectivePolygon(lay, pcbnew.ERROR_INSIDE)
                vs = v.GetEffectiveShape(lay)
                gap = _poly_gap(ps, v, lay)
                if gap <= 0 and p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD:
                    vip.append({"via": pt(v.GetPosition()), "net": v.GetNetname(),
                                "pad": f"{p.GetParentFootprint().GetReference()}.{p.GetNumber()}"})
                elif 0 < gap < 0.2 - 1e-6:
                    close.append({"via": pt(v.GetPosition()), "gap": round(gap, 3),
                                  "pad": f"{p.GetParentFootprint().GetReference()}.{p.GetNumber()}"})
    facts["via_in_smd_pad"] = vip
    facts["via_to_pad_under_0_2"] = close
    facts["via_sizes"] = sorted({(mm(v.GetWidth(pcbnew.F_Cu)), mm(v.GetDrillValue())) for v in vias})

    # --- the inner layers (R74): nothing on In1; on In2 only short runs of the U14 crossing
    #     nets, and the In2 planes' regions reach the same vias and pins as without them --------
    facts["in1_tracks"] = sorted({t.GetNetname() for t in tracks if t.GetLayer() == pcbnew.In1_Cu})
    in2 = [t for t in tracks if t.GetLayer() == pcbnew.In2_Cu]
    facts["in2_runs"] = _in2_runs(b)
    # ADC_MISO's U13-to-U14 leg needs no In2: U14.15 still reaches U13.15 with In2 left out
    met, _ = Net(b, "ADC_MISO", skip_layers=(pcbnew.In2_Cu,)).first_pads_from("U14.15")
    facts["adc_miso_u14_leg_without_in2"] = met
    facts["in2_planes"] = _in2_planes(path)

    # GND stitching along the edges: the longest stretch of each edge without a GND via
    # the outline as the board draws it on Edge.Cuts (R84 grew it): its stroke's centre line
    ec = [q for d in b.GetDrawings() if d.GetLayer() == pcbnew.Edge_Cuts
          for q in (d.GetStart(), d.GetEnd())]
    x0, y0 = round(mm(min(q.x for q in ec)), 4), round(mm(min(q.y for q in ec)), 4)
    x1, y1 = round(mm(max(q.x for q in ec)), 4), round(mm(max(q.y for q in ec)), 4)
    facts["outline"] = [x0, y0, x1, y1]
    # a GND via, or a plated GND hole (a connector's pin or shell), ties every layer to In1
    gv = [pt(v.GetPosition()) for v in vias if v.GetNetname() == "GND"]
    gv += [pt(p.GetPosition()) for p in pads_all if p.GetNetname() == "GND"
           and p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]
    edge_gap = {}
    for name, coord, lo, hi, axis, at in (("top", 1, x0, x1, 0, y0), ("bottom", 1, x0, x1, 0, y1),
                                          ("left", 0, y0, y1, 1, x0), ("right", 0, y0, y1, 1, x1)):
        along = sorted(p[axis] for p in gv if abs(p[1 - axis] - at) <= 3.0)
        marks = [lo] + along + [hi]
        edge_gap[name] = round(max(b2 - a2 for a2, b2 in zip(marks, marks[1:])), 2)
    facts["edge_stitch_max_gap_mm"] = edge_gap
    return facts


def _in2_runs(b) -> dict:
    """Each In2 run, by net: the tracks whose copper is one piece on In2. Two tracks are joined
    where their copper overlaps or touches, whether or not their ends meet, and where both reach
    one via of the net (its pad is copper on In2 too). `length` is the tracks' length plus what
    the current crosses in the overlaps between centre lines that do not meet; `extent` is the
    box round the tracks' copper, x0, y0, x1, y1 (mm)."""
    out: dict = {}
    vias = [v for v in b.GetTracks() if v.Type() == pcbnew.PCB_VIA_T]
    in2 = [t for t in b.GetTracks()
           if t.Type() != pcbnew.PCB_VIA_T and t.GetLayer() == pcbnew.In2_Cu]
    for net in sorted({t.GetNetname() for t in in2}):
        ts = [t for t in in2 if t.GetNetname() == net]
        # (centre line, half width): a via's is the point at its centre
        nodes = [(pcbnew.SEG(t.GetStart(), t.GetEnd()), t.GetWidth() / 2) for t in ts]
        nodes += [(pcbnew.SEG(v.GetPosition(), v.GetPosition()), v.GetWidth(pcbnew.In2_Cu) / 2)
                  for v in vias if v.GetNetname() == net]
        up = list(range(len(nodes)))

        def top(k):
            while up[k] != k:
                up[k] = up[up[k]]
                k = up[k]
            return k
        links = sorted((nodes[i][0].Distance(nodes[j][0]), i, j)
                       for i in range(len(nodes)) for j in range(i + 1, len(nodes))
                       if nodes[i][0].Distance(nodes[j][0]) <= nodes[i][1] + nodes[j][1])
        crossed = [0.0] * len(nodes)
        for d, i, j in links:            # nearest first: each join counts once, the short way
            a, c = top(i), top(j)
            if a != c:
                up[a] = c
                crossed[c] += crossed[a] + d
        runs = []
        for r in sorted({top(k) for k in range(len(ts))}):
            g = [t for k, t in enumerate(ts) if top(k) == r]
            h = [t.GetWidth() / 2 for t in g]
            xs = [(p.x - w, p.x + w) for t, w in zip(g, h) for p in (t.GetStart(), t.GetEnd())]
            ys = [(p.y - w, p.y + w) for t, w in zip(g, h) for p in (t.GetStart(), t.GetEnd())]
            runs.append({"length": round(sum(mm(t.GetLength()) for t in g) + mm(crossed[r]), 3),
                         "pieces": len(g),
                         "extent": [round(mm(v), 3) for v in (
                             min(x for x, _ in xs), min(y for y, _ in ys),
                             max(x for _, x in xs), max(y for _, y in ys))]})
        out[net] = sorted(runs, key=lambda r: -r["length"])
    return out


def in2_runs_with(path: Path, net: str, *lines) -> dict:
    """For the tests' negative checks: _in2_runs on the board with more In2 tracks of `net`,
    one per (a, c) in `lines`."""
    add = "".join(_in2_track(net, a, c, k) for k, (a, c) in enumerate(lines, 1))
    return _in2_runs(_edited(path, add=add, fill=False))


def _plane_regions(b, net) -> list[list[str]]:
    """Each filled region of `net`'s In2 pour: the vias and drilled pads of the net it
    touches (sorted), regions sorted."""
    items = [v for v in b.GetTracks() if v.Type() == pcbnew.PCB_VIA_T and v.GetNetname() == net]
    items += [p for p in b.GetPads() if p.GetNetname() == net and p.HasHole()]
    out = []
    for fs in zone_fill(b, net, pcbnew.In2_Cu):
        for i in range(fs.OutlineCount()):
            region = pcbnew.SHAPE_POLY_SET(fs.UnitSet(i))
            got = []
            for it in items:
                ps = pcbnew.SHAPE_POLY_SET()
                it.TransformShapeToPolygon(ps, pcbnew.In2_Cu, int(0.01 * NM), int(0.005 * NM),
                                           pcbnew.ERROR_OUTSIDE)
                if ps.OutlineCount() == 0:
                    continue
                ps.BooleanIntersection(region)
                if ps.OutlineCount():
                    q = it.GetPosition()
                    name = (f"{it.GetParentFootprint().GetReference()}.{it.GetNumber()}"
                            if it.Type() == pcbnew.PCB_PAD_T else "via")
                    got.append(f"{name}@{round(mm(q.x), 3)},{round(mm(q.y), 3)}")
            out.append(sorted(got))
    return sorted(out)


# Rulings R74a and R74b, the feeds: each In2 pour's source, the pad its current enters by (+3V3: U3's
# VOUT, the LDO; +12V: D1's cathode, after the input PTC and Schottky). Every other via and
# drilled pad of the net on the pour is a load's way off it.
FEED_SOURCE = {"+3V3": "U3.5", "+12V": "D1.1"}
FEED_PITCH = 0.25       # mm: the raster the feed paths are measured on


def _feed_paths(b, net: str) -> dict:
    """The shortest way through `net`'s filled In2 pour from its source (FEED_SOURCE: the
    pour's via or drilled pad nearest that pad) to each of the pour's other vias and drilled
    pads, in mm on a FEED_PITCH raster: {"at,at": mm}, None where the pour does not reach."""
    import heapq
    fills = list(zone_fill(b, net, pcbnew.In2_Cu))
    if not fills:
        return {}
    ref, num = FEED_SOURCE[net].split(".")
    src_pad = [p for p in b.GetPads() if p.GetParentFootprint().GetReference() == ref
               and p.GetNumber() == num][0]
    items = [v.GetPosition() for v in b.GetTracks()
             if v.Type() == pcbnew.PCB_VIA_T and v.GetNetname() == net]
    items += [p.GetPosition() for p in b.GetPads() if p.GetNetname() == net and p.HasHole()]
    if not items:
        return {}
    sp = src_pad.GetPosition()
    start = min(items, key=lambda q: (q - sp).EuclideanNorm())
    bb = [fs.BBox() for fs in fills]
    x0 = min(r.GetX() for r in bb); y0 = min(r.GetY() for r in bb)
    x1 = max(r.GetRight() for r in bb); y1 = max(r.GetBottom() for r in bb)
    P = int(FEED_PITCH * NM)
    nx, ny = (x1 - x0) // P + 1, (y1 - y0) // P + 1

    def cell(q):
        return (int(round((q.x - x0) / P)), int(round((q.y - y0) / P)))
    inside = set()
    for j in range(ny):
        for i in range(nx):
            q = pcbnew.VECTOR2I(x0 + i * P, y0 + j * P)
            if any(fs.Contains(q) for fs in fills):
                inside.add((i, j))

    def near_inside(c):
        """The pour cell nearest c (a via's centre lies in its own pad hole, off the fill)."""
        if c in inside:
            return c
        for r in range(1, 8):
            ring = [(c[0] + di, c[1] + dj) for di in range(-r, r + 1) for dj in range(-r, r + 1)
                    if max(abs(di), abs(dj)) == r and (c[0] + di, c[1] + dj) in inside]
            if ring:
                return min(ring, key=lambda k: (k[0] - c[0]) ** 2 + (k[1] - c[1]) ** 2)
        return None
    s = near_inside(cell(start))
    dist = {s: 0.0}
    heap = [(0.0, s)]
    steps = [(di, dj, math.hypot(di, dj) * FEED_PITCH) for di in (-1, 0, 1) for dj in (-1, 0, 1)
             if di or dj]
    while heap:
        d, c = heapq.heappop(heap)
        if d > dist.get(c, math.inf):
            continue
        for di, dj, w in steps:
            n2 = (c[0] + di, c[1] + dj)
            if n2 in inside and d + w < dist.get(n2, math.inf):
                dist[n2] = d + w
                heapq.heappush(heap, (d + w, n2))
    out = {}
    for q in items:
        c = near_inside(cell(q))
        out[f"{round(mm(q.x), 3)},{round(mm(q.y), 3)}"] = (
            None if c is None or c not in dist else round(dist[c], 2))
    return out


ARC_ERROR = 5000   # nm: KiCad's own tolerance for a circle drawn as a polygon (0.005 mm)


def _in1_over_in2(b) -> dict:
    """Ruling R74a's third condition, unbroken In1 above every In2 run: by net, the area of
    In2 track copper (mm^2) not under In1's GND fill, and where. One exception: the hole In1
    must have round a via the run itself ends on, a disc of that via's own pad radius plus the
    GND pour's clearance and no more (`own_via_radius_mm`). KiCad draws that hole as a polygon
    round the circle, up to ARC_ERROR outside it, so the disc is taken that much larger; with
    that, the measure is exact and the area must be 0. `raw_mm2` is the area with no exception
    made."""
    gnd = pcbnew.SHAPE_POLY_SET()
    gap = 0
    for z in b.Zones():
        if not z.GetIsRuleArea() and z.GetNetname() == "GND" and z.IsOnLayer(pcbnew.In1_Cu):
            gnd.BooleanAdd(z.GetFilledPolysList(pcbnew.In1_Cu))
            gap = max(gap, z.GetLocalClearance())

    def area(ps) -> float:
        return sum(abs(ps.Outline(i).Area()) - sum(abs(ps.Hole(i, h).Area())
                                                   for h in range(ps.HoleCount(i)))
                   for i in range(ps.OutlineCount())) / NM / NM
    out: dict = {}
    vias = [v for v in b.GetTracks() if v.Type() == pcbnew.PCB_VIA_T]
    for t in b.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T or t.GetLayer() != pcbnew.In2_Cu:
            continue
        e = out.setdefault(t.GetNetname(), {"uncovered_mm2": 0.0, "raw_mm2": 0.0, "at": [],
                                            "own_via_radius_mm": []})
        ps = pcbnew.SHAPE_POLY_SET()
        t.TransformShapeToPolygon(ps, pcbnew.In2_Cu, 0, int(0.005 * NM), pcbnew.ERROR_INSIDE)
        ps.BooleanSubtract(gnd)
        e["raw_mm2"] = round(e["raw_mm2"] + area(ps), 4)
        for v in vias:
            # a via of the run: some In2 track end of its net lies in it, and it is the hole
            # this track passes, not another net's
            if v.GetNetname() == t.GetNetname() and any(
                    v.HitTest(q) for r in b.GetTracks() if r.Type() != pcbnew.PCB_VIA_T
                    and r.GetLayer() == pcbnew.In2_Cu and r.GetNetname() == v.GetNetname()
                    for q in (r.GetStart(), r.GetEnd())):
                own = pcbnew.SHAPE_POLY_SET()
                v.TransformShapeToPolygon(own, pcbnew.In1_Cu, gap + ARC_ERROR, 500,
                                          pcbnew.ERROR_OUTSIDE)
                ps.BooleanSubtract(own)
                r = round(mm(v.GetWidth(pcbnew.In1_Cu) / 2 + gap), 3)
                if r not in e["own_via_radius_mm"]:
                    e["own_via_radius_mm"].append(r)
        left = area(ps)
        e["uncovered_mm2"] = round(e["uncovered_mm2"] + left, 6)
        if left > 0:
            e["at"].append([pt(t.GetStart()), pt(t.GetEnd())])
    return out


# Ruling R74b: what a cut across a feed is. Copper this wide (carrier.kicad_dru's power_width
# floor) must lead from the pour's source to each of its vias and drilled pads.
FEED_WIDTH = 0.5


def _feed_wide(b, net: str) -> dict:
    """Ruling R74b: which of `net`'s vias and drilled pads on its In2 pour are reached from the
    source (as in _feed_paths) through copper at least FEED_WIDTH wide. The filled pour is
    eroded by half of FEED_WIDTH; what stays in one piece is joined by copper that wide. An
    item is on every piece that comes within its own pad, its own gap to the pour (a thermal
    relief's, for a drilled pad; none for a via, which the pour joins solidly) and the erosion."""
    half = int(FEED_WIDTH / 2 * NM)
    pour = pcbnew.SHAPE_POLY_SET()
    gap = 0
    for z in b.Zones():
        if not z.GetIsRuleArea() and z.GetNetname() == net and z.IsOnLayer(pcbnew.In2_Cu):
            pour.BooleanAdd(z.GetFilledPolysList(pcbnew.In2_Cu))
            gap = max(gap, z.GetThermalReliefGap())
    pour.Simplify()
    pour.Deflate(half, pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, int(0.005 * NM))
    parts = [pcbnew.SHAPE_POLY_SET(pour.UnitSet(i)) for i in range(pour.OutlineCount())]
    items = [(v, 0) for v in b.GetTracks()
             if v.Type() == pcbnew.PCB_VIA_T and v.GetNetname() == net]
    items += [(p, gap) for p in b.GetPads() if p.GetNetname() == net and p.HasHole()]

    def on(it, g) -> set:
        own = pcbnew.SHAPE_POLY_SET()
        it.TransformShapeToPolygon(own, pcbnew.In2_Cu, g + half + int(0.02 * NM),
                                   int(0.005 * NM), pcbnew.ERROR_OUTSIDE)
        got = set()
        for k, part in enumerate(parts):
            x = pcbnew.SHAPE_POLY_SET(own)
            x.BooleanIntersection(part)
            if x.OutlineCount():
                got.add(k)
        return got
    ref, num = FEED_SOURCE[net].split(".")
    (sp,) = [p.GetPosition() for p in b.GetPads()
             if p.GetParentFootprint().GetReference() == ref and p.GetNumber() == num]
    src = on(*min(items, key=lambda i: (i[0].GetPosition() - sp).EuclideanNorm()))
    missed = []
    for it, g in items:
        if not on(it, g) & src:
            q = it.GetPosition()
            missed.append(f"{round(mm(q.x), 3)},{round(mm(q.y), 3)}")
    return {"width_mm": FEED_WIDTH, "items": len(items), "source_pieces": len(src),
            "pieces": len(parts), "not_reached": sorted(missed)}


def _edited(path: Path, strip_in2: bool = False, add: str = "", fill: bool = True):
    """The board at `path` from its text, without its In2 tracks and with `add` before its
    end, its zones filled again under the same project and rules (unless `fill` is off: the
    filler also gives a track that meets another net's copper that net). (Taking tracks off a loaded
    board leaves KiCad 10's Python wrapper unusable.)"""
    text = path.read_text()
    if strip_in2:
        text, n = re.subn(r'\n\t\(segment\n(?:\t\t.*\n)*?\t\t\(layer "In2\.Cu"\)\n'
                          r'(?:\t\t.*\n)*?\t\)', "", text)
        assert n == len(re.findall(r'\n\t\(segment\n(?:\t\t(?!\(layer).*\n)*\t\t\(layer "In2\.Cu"\)',
                                   path.read_text())), n
    if add:
        i = text.rindex(")")
        text = text[:i] + add + text[i:]
    with tempfile.TemporaryDirectory(prefix="judge-in2-") as d:
        p = Path(d) / path.name
        p.write_text(text)
        for ext in (".kicad_pro", ".kicad_dru"):
            if path.with_suffix(ext).exists():
                shutil.copyfile(path.with_suffix(ext), p.with_suffix(ext))
        b = pcbnew.LoadBoard(str(p))
        if fill:
            pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    return b


def _in2_track(net: str, a, c, k: int = 1) -> str:
    return (f'\t(segment\n\t\t(start {a[0]} {a[1]})\n\t\t(end {c[0]} {c[1]})\n'
            f'\t\t(width 0.2)\n\t\t(layer "In2.Cu")\n\t\t(net "{net}")\n'
            f'\t\t(uuid "00000000-0000-4000-8000-{k:012d}")\n\t)\n')


def feed_with_cut(path: Path, a, c) -> dict:
    """For the tests' negative check: R74b's measure, and the old connectivity one, on the
    board with one more In2 track, from `a` to `c`, laid across the +3V3 feed."""
    b = _edited(path, add=_in2_track("LC_DRDY", a, c))
    return {"wide": _feed_wide(b, "+3V3"), "regions": len(_plane_regions(b, "+3V3"))}


def in1_over_with(path: Path, net: str, a, c) -> dict:
    """For the tests' negative check: _in1_over_in2 on the board with one more In2 track of
    `net`, from `a` to `c`."""
    return _in1_over_in2(_edited(path, add=_in2_track(net, a, c)))


def _in2_planes(path: Path) -> dict:
    """The In2 pours (+3V3, +12V) as filled with the In2 tracks, and filled again with them
    taken off: each region's vias and pins, and the regions that reach none (islands); each
    pour's feeds both ways, as copper FEED_WIDTH wide (_feed_wide, ruling R74b's measure of a
    cut) and as path length (_feed_paths: how much longer the runs make any of them); and In1's
    cover over every In2 track (_in1_over_in2)."""
    b = pcbnew.LoadBoard(str(path))
    nets = ("+3V3", "+12V")
    with_t = {n: _plane_regions(b, n) for n in nets}
    feed_with = {n: _feed_paths(b, n) for n in nets}
    in1 = _in1_over_in2(b)
    wide = {n: _feed_wide(b, n) for n in nets}
    b = _edited(path, strip_in2=True)
    wide0 = {n: _feed_wide(b, n) for n in nets}
    without = {n: _plane_regions(b, n) for n in nets}
    feed_without = {n: _feed_paths(b, n) for n in nets}
    longer = {}
    for n in nets:
        worst = [0.0, None]
        for k, d in feed_with[n].items():
            d0 = feed_without[n].get(k)
            if d is None or d0 is None:
                if d != d0:
                    worst = [math.inf, k]
                continue
            if d - d0 > worst[0]:
                worst = [round(d - d0, 2), k]
        longer[n] = {"mm": worst[0], "at": worst[1], "items": len(feed_with[n]),
                     "unreached": sorted(k for k, d in feed_with[n].items() if d is None),
                     "longest_mm": max((d for d in feed_with[n].values() if d is not None),
                                       default=None)}
    return {"regions": {n: len(with_t[n]) for n in nets},
            "regions_without_in2_tracks": {n: len(without[n]) for n in nets},
            "islands": {n: sum(1 for r in with_t[n] if not r) for n in nets},
            "same_reach": {n: with_t[n] == without[n] for n in nets},
            "feed_wide": wide, "feed_wide_without_in2_tracks": wide0,
            "feed_path_longer": longer,
            "in1_over_in2": in1}


LABEL_GAP = 0.2      # mm from a label's text box to anything on the top side
# The status USB-C (R79) is the same part as J2 (USB4105-GF-A), so no value tells the two apart:
# its label names its role, and the fibre sheet's role names the part
NAMED_LABELS = {"STATUS": FIB["JUSB_STAT"]}


def _labels(b, at: dict | None = None) -> dict:
    """The board's own F.SilkS texts as an assembled board shows them. For each: the box round
    its drawn strokes; everything within LABEL_GAP of that box (`hits`: a part's courtyard or
    body, a pad, a mask opening, a hole, a via's drill, other silk, another label, the board
    edge); and the distance from the box to each connector's courtyard (`to`). The texts that are
    no connector's own name (the board's name and the pin key) come apart, as `key`. `at` moves
    labels first: {text: [x, y, turn, size]} (the tests' negative check)."""
    lay = pcbnew.F_SilkS
    texts = [d for d in b.GetDrawings() if d.Type() == pcbnew.PCB_TEXT_T and d.GetLayer() == lay]
    for d in texts:
        if at and d.GetText() in at:
            x, y, turn, size = at[d.GetText()]
            d.SetPosition(pcbnew.VECTOR2I(int(x * NM), int(y * NM)))
            d.SetTextAngleDegrees(turn)
            d.SetTextSize(pcbnew.VECTOR2I(int(size * NM), int(size * NM)))

    def poly(it, layer, grow=0):
        ps = pcbnew.SHAPE_POLY_SET()
        it.TransformShapeToPolygon(ps, layer, grow, ARC_ERROR, pcbnew.ERROR_OUTSIDE)
        return ps

    def box(bb, grow=0):
        ps = pcbnew.SHAPE_POLY_SET()
        ps.NewOutline()
        x0, y0, x1, y1 = (bb.GetX() - grow, bb.GetY() - grow, bb.GetRight() + grow,
                          bb.GetBottom() + grow)
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            ps.Append(x, y)
        return ps
    things, conns = [], {}
    for f in b.GetFootprints():
        ref = f.GetReference()
        cy = f.GetCourtyard(pcbnew.F_CrtYd)
        if cy.OutlineCount():
            things.append(("courtyard", ref, cy))
            if re.fullmatch(r"J\d+", ref):
                conns[ref] = (cy.BBox(), f.GetValue())
        for g in f.GraphicalItems():
            for layer, kind in ((pcbnew.F_Fab, "body"), (lay, "silk"), (pcbnew.F_Mask, "mask")):
                if g.GetLayer() == layer and not (layer == pcbnew.F_Fab
                                                  and g.Type() == pcbnew.PCB_TEXT_T):
                    things.append((kind, ref, poly(g, layer)))
        for fl in f.GetFields():
            if fl.IsVisible() and fl.GetLayer() == lay:
                things.append(("silk", ref, poly(fl, lay)))
        for p in f.Pads():
            name = f"{ref}.{p.GetNumber()}"
            if p.IsOnLayer(pcbnew.F_Cu):
                things.append(("pad", name, poly(p, pcbnew.F_Cu)))
            if p.IsOnLayer(pcbnew.F_Mask):
                things.append(("mask", name, poly(p, pcbnew.F_Mask,
                                                  p.GetSolderMaskExpansion(pcbnew.F_Mask))))
            if p.HasHole():
                ps = pcbnew.SHAPE_POLY_SET()
                p.TransformHoleToPolygon(ps, 0, ARC_ERROR, pcbnew.ERROR_OUTSIDE)
                things.append(("hole", name, ps))
    for v in b.GetTracks():
        if v.Type() == pcbnew.PCB_VIA_T:
            ps = pcbnew.SHAPE_POLY_SET()
            s = pcbnew.SHAPE_CIRCLE(v.GetPosition(), v.GetDrillValue() // 2)
            s.TransformToPolygon(ps, ARC_ERROR, pcbnew.ERROR_OUTSIDE)
            things.append(("via hole", v.GetNetname(), ps))
    boxes = {d.GetText(): poly(d, lay).BBox() for d in texts}
    things += [("label", t, box(bb)) for t, bb in boxes.items()]
    edge = b.GetBoardEdgesBoundingBox()
    out = {}
    for d in texts:
        t, bb = d.GetText(), boxes[d.GetText()]
        near = box(bb, int(LABEL_GAP * NM))
        hits = set()
        for kind, name, ps in things:
            if (kind, name) == ("label", t):
                continue
            x = pcbnew.SHAPE_POLY_SET(near)
            x.BooleanIntersection(ps)
            if x.OutlineCount():
                hits.add((kind, name))
        if not all(edge.Contains(near.Outline(0).CPoint(i)) for i in range(4)):
            hits.add(("edge", ""))

        def to(c):
            dx = max(c.GetX() - bb.GetRight(), bb.GetX() - c.GetRight(), 0)
            dy = max(c.GetY() - bb.GetBottom(), bb.GetY() - c.GetBottom(), 0)
            return round(mm(math.hypot(dx, dy)), 2)
        out[t] = {"hits": sorted(map(list, hits)), "size_mm": mm(d.GetTextSize().y),
                  "line_mm": mm(d.GetTextThickness()),
                  "to": {r: to(c) for r, (c, _) in sorted(conns.items())}}
    # a connector's label is the start of its value in the schematic, or names its role
    # (NAMED_LABELS); the rest is the key
    key = [t for t in out if t not in NAMED_LABELS
           and not any(v.replace("_", " ").startswith(t) for _, v in conns.values())]
    return {"labels": {t: e for t, e in out.items() if t not in key},
            "key": {t: out[t] for t in key},
            "connectors": {r: v for r, (_, v) in sorted(conns.items())},
            "named": {t: r for t, r in NAMED_LABELS.items() if t in out}}


def _in_outline(fs, p) -> bool:
    for i in range(fs.OutlineCount()):
        if fs.COutline(i).PointInside(p):
            return True
    return False


def _touches(fs, pad) -> bool:
    ps = pad.GetEffectivePolygon(pcbnew.F_Cu, pcbnew.ERROR_INSIDE)
    a = pcbnew.SHAPE_POLY_SET(fs)
    a.BooleanIntersection(ps)
    return a.OutlineCount() > 0


def _poly_gap(pad_poly, via, lay) -> float:
    """The edge-to-edge gap between a pad's copper and a via's copper on `lay` (<= 0 when they
    overlap)."""
    c = via.GetPosition()
    r = via.GetWidth(lay) / 2
    if pad_poly.Contains(c):
        return -1.0
    d = math.sqrt(pad_poly.SquaredDistance(c))
    return mm(d - r)


def _pd_gap(pdt, t, own):
    """The least edge gap from PD_INN's tracks to track or via `t`, leaving out the parts of
    `t` within 0.35 mm of its own net's pads `own` (None if nothing is left)."""
    if t.Type() == pcbnew.PCB_VIA_T:
        pts_, half = [t.GetPosition()], t.GetWidth(pcbnew.F_Cu) / 2
    else:
        s0, e0 = t.GetStart(), t.GetEnd()
        n = max(1, int(mm(t.GetLength()) / 0.05))
        pts_ = [pcbnew.VECTOR2I(int(s0.x + (e0.x - s0.x) * k / n), int(s0.y + (e0.y - s0.y) * k / n))
                for k in range(n + 1)]
        half = t.GetWidth() / 2
    best = None
    for q in pts_:
        if any(o.Contains(q) or math.sqrt(o.SquaredDistance(q)) < 0.35 * NM + half for o in own):
            continue
        for p in pdt:
            d = mm(pcbnew.SEG(p.GetStart(), p.GetEnd()).Distance(q) - p.GetWidth() / 2 - half)
            best = d if best is None or d < best else best
    return best


def _track_gap(a, b) -> float:
    """Edge-to-edge gap between track `a` and a track or via `b` on F.Cu."""
    sa = pcbnew.SHAPE_SEGMENT(a.GetStart(), a.GetEnd(), a.GetWidth())
    if b.Type() == pcbnew.PCB_VIA_T:
        d = sa.GetSeg().Distance(b.GetPosition())
        return mm(d - a.GetWidth() / 2 - b.GetWidth(pcbnew.F_Cu) / 2)
    sb = pcbnew.SEG(b.GetStart(), b.GetEnd())
    d = sa.GetSeg().Distance(sb)
    return mm(d - a.GetWidth() / 2 - b.GetWidth() / 2)


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else BOARD
    if len(sys.argv) > 3 and sys.argv[2] == "--cut":       # --cut x1,y1 x2,y2
        a, c = ([float(v) for v in q.split(",")] for q in sys.argv[3:5])
        print(json.dumps(feed_with_cut(path, a, c)))
        raise SystemExit(0)
    if len(sys.argv) > 4 and sys.argv[2] == "--in2-runs":  # --in2-runs NET x1,y1 x2,y2 [...]
        q = [[float(v) for v in p.split(",")] for p in sys.argv[4:]]
        print(json.dumps(in2_runs_with(path, sys.argv[3], *zip(q[::2], q[1::2]))))
        raise SystemExit(0)
    if len(sys.argv) > 2 and sys.argv[2] == "--labels":   # --labels [JSON, _labels' `at`]
        print(json.dumps(_labels(pcbnew.LoadBoard(str(path)),
                                 json.loads(sys.argv[3]) if len(sys.argv) > 3 else None)))
        raise SystemExit(0)
    if len(sys.argv) > 4 and sys.argv[2] == "--in1-over":  # --in1-over NET x1,y1 x2,y2
        a, c = ([float(v) for v in q.split(",")] for q in sys.argv[4:6])
        print(json.dumps(in1_over_with(path, sys.argv[3], a, c)))
        raise SystemExit(0)
    print(json.dumps(judge(path), indent=1, sort_keys=True, default=str))
