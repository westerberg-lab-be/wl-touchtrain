#!/usr/bin/env python3
"""Turn runs of touch_latency.py into summary.json: python3 analyse.py results/touch/*

The latency is from the tip's impact, as the piezo heard it, to the kernel's stamp on the touch.
Exits 1 if any run is not valid; the summary says why.
"""
import csv
import hashlib
import json
import math
import pathlib
import sys

ENOUGH = 0.95  # of the taps
GAP_US = 200
RESID_US = 500


def percentile(values, p):
    """Nearest rank, so it is always a value that was measured."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


def fit_clock(pings):
    """(slope, intercept, 99th percentile residual) in us: host = slope * pico + intercept.

    Uses the middle of each round trip, and only the faster half of the pings."""
    trip = lambda p: p["t_recv_host_ns"] - p["t_send_host_ns"]
    kept = sorted(pings, key=trip)[:len(pings) // 2]
    if len(kept) < 5:
        raise ValueError(f"{len(pings)} pings are too few to align the clocks")
    xs = [p["t_pico_us"] for p in kept]
    ys = [(p["t_send_host_ns"] + p["t_recv_host_ns"]) / 2000 for p in kept]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    intercept = my - slope * mx
    return slope, intercept, percentile([abs(y - my - slope * (x - mx)) for x, y in zip(xs, ys)], 99)


def latency_ms(rows, fit):
    slope, intercept, _ = fit
    return [(r["t_touch_host_ns"] / 1000 - slope * r["t_impact_pico_us"] - intercept) / 1000
            for r in rows if r["t_impact_pico_us"] >= 0 and r["t_touch_host_ns"] is not None]


def read(path):
    text = {"touch_kind"}
    with path.open() as f:
        return [{k: v if k in text else int(v) if v else None for k, v in row.items()} for row in csv.DictReader(f)]


def check_sums(run):
    for line in (run / "SHA256SUMS").read_text().splitlines():
        want, name = line.split()
        if hashlib.sha256((run / name).read_bytes()).hexdigest() != want:
            sys.exit(f"{run / name} has changed since it was recorded")


def summarise(run):
    run = pathlib.Path(run)
    check_sums(run)
    info = json.loads((run / "run.json").read_text())
    taps, pings = read(run / "taps.csv"), read(run / "pings.csv")
    kind, n = info["kind"], len(taps)
    touched = sum(r["t_touch_host_ns"] is not None for r in taps)
    heard = sum(r["t_impact_pico_us"] >= 0 for r in taps)
    gap = max((r["max_gap_us"] for r in taps), default=None)
    problems = []
    try:
        fit = fit_clock(pings)
        lat = latency_ms(taps, fit)
        if fit[2] > RESID_US:
            problems.append(f"the clocks align only to {fit[2]:.0f} us")
    except ValueError as e:
        fit, lat = (None, None, None), []
        problems.append(str(e))
    if not info["complete"]:
        problems.append(f"stopped early, after {n} of {info['taps_asked']} taps")
    if gap is not None and gap > GAP_US:
        problems.append(f"the piezo went unread for {gap} us")
    if info["events_dropped"]:
        problems.append("the kernel dropped touch events")
    if info["stray_touches"]:
        problems.append(f"{info['stray_touches']} touches came without a tap")
    if kind in ("bare", "pane4mm"):
        if heard < ENOUGH * n:
            problems.append(f"no impact heard on {n - heard} of {n} taps: see waves.csv, lower --threshold")
        if lat and min(lat) < -1:
            problems.append(f"a touch came {-min(lat):.1f} ms before its impact: see waves.csv")
    if kind == "bare" and touched < ENOUGH * n:
        problems.append(f"the bare screen missed {n - touched} of {n} taps: check the tip and its ground wire")
    if kind == "lifted":
        if touched:
            problems.append(f"{touched} touches with the tip lifted clear")
        if heard:
            problems.append(f"{heard} impacts heard with the tip lifted clear: the piezo hears the solenoid")
    out = dict(kind=kind, valid=not problems, problems=problems, n_taps=n, n_touched=touched,
               n_impact_missing=n - heard, n_latencies=len(lat), n_repeat_touches=sum(r["touch_downs"] > 1 for r in taps),
               latency_ms_min=min(lat, default=None), latency_ms_max=max(lat, default=None),
               fit_slope=fit[0], fit_resid_us_p99=fit[2],
               ping_round_trip_us_p50=percentile([(p["t_recv_host_ns"] - p["t_send_host_ns"]) / 1000 for p in pings], 50)
               if pings else None,
               max_gap_us=gap, touch_kind=info["touch_kind"], touch_device=info["touch_device"])
    for p in (5, 50, 95):
        out[f"latency_ms_p{p}"] = percentile(lat, p) if lat else None
    (run / "summary.json").write_text(json.dumps(out, indent=2) + "\n")
    return out


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    ok = True
    for run in sys.argv[1:]:
        s = summarise(run)
        ok &= s["valid"]
        line = f"{run}: {s['n_touched']} of {s['n_taps']} taps touched"
        if s["n_latencies"]:
            line += ", latency {latency_ms_p50:.1f} ms (5 to 95%: {latency_ms_p5:.1f} to {latency_ms_p95:.1f}, " \
                    "longest {latency_ms_max:.1f})".format(**s)
        print(line)
        for p in s["problems"]:
            print(f"  NOT VALID: {p}")
    sys.exit(not ok)


if __name__ == "__main__":
    main()
