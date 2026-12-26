"""The carrier's whole-board netlist contract (plan Task 12): parsers and the reachability walk
that tests/test_netlist.py and tests/test_pin_maps_agree.py assert with.

Every function here takes a netlist object as tests/carrier_netlist.py builds it from
`kicad-cli sch export netlist` of the root schematic (.nets, .comps, .pintype, .unit_of), so
the connectivity is KiCad's, not the generators' intentions. The generators' own tables are
imported, never parsed: gen_carrier_pi_mcu.MCU_GPIO_NETS is built with comprehensions.

  pi_map(nl)        Pi BCM GPIO -> net, through the header's physical pin numbering
                    (datasheet-params.toml [rpi_header]).
  mcu_map(nl)       RP2350 GPIO -> net, through the PGA2350's pad names ([pga2350]). For
                    GPIO 0-16 the pad sits on "<net>_MCU" and a 33 Ohm joins it to <net>
                    (gen_carrier_pi_mcu.CODE_SERIES); the map folds that through, and checks
                    the resistor is a single 33 Ohm with nothing else on the pad's net.
  pins_h_map()      the same, from firmware/target/pins.h.
  plan_net_table()  the plan's net table (the "| Class | Names |" table).
  reachable()       the walk; its device model is in tests/test_netlist.py's docstring.
  pulls(nl, net)    resistors from a net (or a net joined to it by <= 100 Ohm) to a rail.

Run: `python3 hardware/gen/check_carrier_netlist.py` re-exports hardware/carrier/carrier.net,
normalised (normalised_netlist, ruling R48), and prints the two maps. `pytest tests/test_netlist.py tests/test_pin_maps_agree.py` is the
check.
"""
from __future__ import annotations

import re
import sys
import tomllib
from collections import deque
from pathlib import Path

GEN = Path(__file__).resolve().parent
REPO = GEN.parents[1]
sys.path.insert(0, str(GEN))

import gen_carrier_fibre  # noqa: E402
import gen_carrier_pi_mcu  # noqa: E402
import gen_carrier_power_light  # noqa: E402
import gen_carrier_reward  # noqa: E402
import gen_carrier_scales  # noqa: E402
import gen_carrier_sensors  # noqa: E402

PARAMS = tomllib.load(open(REPO / "hardware" / "datasheet-params.toml", "rb"))
PINS_H = REPO / "firmware" / "target" / "pins.h"
PLAN = REPO / "docs" / "superpowers" / "plans" / "2026-12-06-carrier-and-bridge.md"
SHEET_MODULES = {m.NAME: m for m in (gen_carrier_pi_mcu, gen_carrier_power_light,
                                     gen_carrier_reward, gen_carrier_sensors,
                                     gen_carrier_scales, gen_carrier_fibre)}

PASSIVE_TYPES = frozenset({"passive", "unspecified", "no_connect", "free"})
DRIVER_TYPES = frozenset({"output", "tri_state", "open_collector", "open_emitter",
                          "bidirectional", "power_out"})
SINK_TYPES = frozenset({"input", "bidirectional"})

# Parts whose KiCad symbols type pins passive (or mix types) but whose pins are NOT one
# galvanic lump: lib:part -> the pin groups that conduct among themselves. A pin in no
# group conducts to nothing. TLP291: LED (1, 2) and phototransistor (3, 4) sides are
# isolated. AO3400A: drain-source is a channel (conservatively, always on); the gate is not
# a path. Pin numbers from datasheet-params.toml.
_TLP = PARAMS["tlp291"]["pins"]
_FET = PARAMS["ao3400a"]["pins"]
_TPD = PARAMS["tpd2e2u06"]["pins_drl"]
GROUPS: dict[str, list[frozenset[str]]] = {
    "Isolator:TLP291": [frozenset({str(_TLP["ANODE"]), str(_TLP["CATHODE"])}),
                        frozenset({str(_TLP["EMITTER"]), str(_TLP["COLLECTOR"])})],
    "wl-xarcade:AO3400A": [frozenset({str(_FET["D"]), str(_FET["S"])})],
    # The USB ESD array (R46): each data line has its own clamp to GND; D+ and D- are not
    # joined (SLLSEG9C: CCROSS 0.03 pF). Its symbol types every pin passive.
    "Power_Protection:TPD2E2U06DRL": [frozenset({str(_TPD["IO1"]), str(_TPD["GND"])}),
                                      frozenset({str(_TPD["IO2"]), str(_TPD["GND"])})],
}


def base_type(pintype: str) -> str:
    """'passive+no_connect' (KiCad's spelling for a typed pin with a no-connect flag) ->
    'passive'."""
    return pintype.split("+", 1)[0]


def unconnected(net: str) -> bool:
    return net.startswith("unconnected-(")


def _one(nl, lib_part: str) -> str:
    refs = nl.refs(lib_part)
    assert len(refs) == 1, (lib_part, refs)
    return refs[0]


def _net(nl, ref: str, pin: str) -> str:
    return nl.net_of(ref, pin)


# --- the maps -----------------------------------------------------------------------

def pi_header_nets(nl) -> dict[int, str]:
    pi = _one(nl, "Connector:Raspberry_Pi_4")
    return {int(g): _net(nl, pi, str(p)) for g, p in PARAMS["rpi_header"]["gpio_pins"].items()}


def pi_map(nl) -> dict[int, str]:
    return {g: n for g, n in pi_header_nets(nl).items() if not unconnected(n)}


def pi_unconnected(nl) -> set[int]:
    """GPIOs whose header pin touches nothing: an 'unconnected-' net of that one pin."""
    out = set()
    for g, n in pi_header_nets(nl).items():
        if unconnected(n):
            assert len(nl.nets[n]) == 1, (g, n, nl.nets[n])
            out.add(g)
    return out


def mcu_pad_nets(nl) -> dict[int, str]:
    u = _one(nl, "wl-xarcade:PGA2350")
    return {int(g): _net(nl, u, pad) for g, pad in PARAMS["pga2350"]["gpio_pads"].items()}


def mcu_map(nl) -> dict[int, str]:
    """GPIO -> net, with its series resistor folded through. For the GPIOs in
    gen_carrier_pi_mcu.SERIES_OHM (0-16: 33 Ohm; 23: 330 Ohm, ruling R129) the pad's net must be '<X>_MCU', and hold exactly
    the pad plus one such resistor whose other end is <X>."""
    u = _one(nl, "wl-xarcade:PGA2350")
    out = {}
    for g, n in mcu_pad_nets(nl).items():
        if unconnected(n):
            continue
        if g in gen_carrier_pi_mcu.SERIES_OHM:
            assert n.endswith("_MCU"), (g, n)
            others = [(r, p) for r, p in nl.nets[n] if r != u]
            assert len(others) == 1, (g, n, others)
            (r, p), = others
            assert nl.comps[r] == (gen_carrier_pi_mcu.SERIES_OHM[g], "Device:R"), (g, n, nl.comps[r])
            far = _net(nl, r, "2" if p == "1" else "1")
            assert far == n[: -len("_MCU")], (g, n, far)
            n = far
        out[g] = n
    return out


def mcu_unconnected(nl) -> set[int]:
    return {g for g, n in mcu_pad_nets(nl).items() if unconnected(n)}


_DEFINE = re.compile(r"^#define PIN_(\w+) (\d+)u\b", re.M)


def pins_h_defines(path: Path = PINS_H) -> dict[str, int]:
    """Every `#define PIN_<NAME> <n>u` in pins.h, as {NAME: n}."""
    found = _DEFINE.findall(path.read_text())
    names = [k for k, _ in found]
    assert len(names) == len(set(names)), names
    return {k: int(v) for k, v in found}


def pins_h_map(path: Path = PINS_H) -> dict[int, str]:
    """pins.h as GPIO -> net. PIN_CODE0 opens the 16-line bus (pins.h: 'CODE0..CODE15 on
    0..15'); every other define is one net on one GPIO."""
    out: dict[int, str] = {}
    for name, gpio in pins_h_defines(path).items():
        if name == "CODE0":
            items = [(gpio + i, f"CODE{i}") for i in range(16)]
        else:
            items = [(gpio, name)]
        for g, n in items:
            assert g not in out, f"GPIO{g} defined twice: {out[g]}, {n}"
            out[g] = n
    return out


# --- the net table ------------------------------------------------------------------

def plan_net_table(path: Path = PLAN) -> set[str]:
    """The names in the plan's '| Class | Names |' table. `CODE0`…`CODE15` expands."""
    lines = path.read_text().splitlines()
    start = lines.index("| Class | Names |")
    names: set[str] = set()
    for line in lines[start + 2:]:
        if not line.startswith("|"):
            break
        cell = line.split("|")[2]
        cell = re.sub(r"\(.*?\)", "", cell)           # "(ADS1220 for ch0, ruling R18)"
        m = re.search(r"`CODE0`…`CODE15`", cell)
        if m:
            names |= {f"CODE{i}" for i in range(16)}
            cell = cell.replace(m.group(0), "")
        names |= set(re.findall(r"`([^`]+)`", cell))
    return names


def contract_nets_by_sheet() -> dict[str, set[str]]:
    return {name: set(m.CONTRACT_NETS) for name, m in SHEET_MODULES.items()}


def consumed_nets_by_sheet() -> dict[str, set[str]]:
    return {name: set(m.CONSUMED_NETS) for name, m in SHEET_MODULES.items()}


# --- the walk -----------------------------------------------------------------------

def _comp_pins(nl, extra) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for (r, p) in nl.unit_of:
        out.setdefault(r, []).append(p)
    for r, pins in extra.items():
        out[r] = list(pins)
    return out


def reachable(nl, seeds, *, cuts, mode: str, exclude=frozenset(), extra=None,
              groups=None):
    """Nets reachable from `seeds`. mode 'passive': cross only parts whose pins are all
    passive (split by `groups`, default GROUPS); 'signal': also cross any other part from an
    input (or bidirectional) pin to the output AND passive pins of the same unit. The passive
    pins are there for gate control: an input steering a channel (a FET's gate, an analogue
    switch's control) reaches whatever that channel joins. `cuts` are never entered.
    `exclude` are parts treated as absent. `extra` adds parts {ref: {pin: net}}, every pin
    passive, or {ref: {pin: (net, pintype)}} (negative controls).
    Returns (seen, trace); trace[net] = (from_net, ref, in_pin, out_pin)."""
    assert mode in ("passive", "signal")
    extra = extra or {}
    groups = GROUPS if groups is None else groups
    comp_pins = _comp_pins(nl, extra)
    net_pins = {n: list(nodes) for n, nodes in nl.nets.items()}
    pin_net = {rp: n for n, nodes in nl.nets.items() for rp in nodes}
    lib_of = {r: lp for r, (_, lp) in nl.comps.items()}
    ptype = {rp: base_type(t) for rp, t in nl.pintype.items()}
    unit_of = dict(nl.unit_of)
    for r, pins in extra.items():
        unit_of.update({(r, p): "A" for p in pins})
        for p, n in pins.items():
            n, t = n if isinstance(n, tuple) else (n, "passive")
            net_pins.setdefault(n, []).append((r, p))
            pin_net[(r, p)] = n
            ptype[(r, p)] = t

    def controlled(ref: str, pin: str, pins: list[str]) -> list[str]:
        """signal mode: an input pin reaches the outputs and channels of its own unit."""
        if mode == "passive" or ptype.get((ref, pin)) not in SINK_TYPES:
            return []
        unit = unit_of.get((ref, pin))
        return [p for p in pins if p != pin and unit_of.get((ref, p)) == unit
                and ptype.get((ref, p)) in DRIVER_TYPES | PASSIVE_TYPES]

    def crossings(ref: str, pin: str) -> list[str]:
        pins = [p for p in comp_pins[ref] if (ref, p) in pin_net]
        lp = lib_of.get(ref, "")
        if lp in groups:
            return ([p for grp in groups[lp] if pin in grp for p in grp if p != pin]
                    + controlled(ref, pin, pins))
        if all(ptype.get((ref, p), "passive") in PASSIVE_TYPES for p in pins):
            return [p for p in pins if p != pin]
        return controlled(ref, pin, pins)

    seen = {n for n in seeds if n not in cuts}
    trace: dict[str, tuple[str, str, str, str]] = {}
    queue = deque(sorted(seen))
    while queue:
        net = queue.popleft()
        for ref, pin in net_pins.get(net, ()):
            if ref in exclude:
                continue
            for p in crossings(ref, pin):
                nxt = pin_net[(ref, p)]
                if nxt in cuts or nxt in seen or unconnected(nxt):   # an NC pin ends there
                    continue
                seen.add(nxt)
                trace[nxt] = (net, ref, pin, p)
                queue.append(nxt)
    return seen, trace


def path(trace, target) -> list[tuple[str, str, str, str]]:
    """The hops from a seed to `target`, seed first: (from_net, ref, in_pin, out_pin)."""
    out, cur = [], target
    while cur in trace:
        out.append(trace[cur])
        cur = trace[cur][0]
    return list(reversed(out))


def format_path(trace, target) -> str:
    hops = path(trace, target)
    if not hops:
        return f"    (seed or unreached) {target}"
    dests = [h[0] for h in hops[1:]] + [target]
    return "\n".join([f"    (seed) {hops[0][0]}"] + [
        f"    {src} --[{ref} pin {a} -> pin {b}]--> {dst}"
        for (src, ref, a, b), dst in zip(hops, dests)])


# --- membership by role ---------------------------------------------------------------

_ORIENTLESS = frozenset({"Device:R", "Device:C"})


def role(nl, ref: str, pin: str) -> tuple[str, str, str]:
    """(lib:part, value, pin) for a node; '*' for the pin of a resistor or capacitor, whose
    two pin numbers depend only on how it was placed. Refdes are left out on purpose: they
    are assigned by placement order and shift when an earlier sheet gains a part."""
    value, lp = nl.comps[ref]
    return (lp, value, "*" if lp in _ORIENTLESS else pin)


def net_roles(nl, net: str) -> list[tuple[str, str, str]]:
    return sorted(role(nl, r, p) for r, p in nl.nets[net])


# --- pulls --------------------------------------------------------------------------

PULL_DOWN_RAILS = frozenset({"GND"})
# Anything that sits HIGH at power-up: the logic rails, the fused front-module 5 V, the
# host's VBUS (present whenever a host is plugged in), the module's own 3.3 V, and the kiosk PC's
# 5 V at J14 with what U19 makes of it.
PULL_UP_RAILS = frozenset({"+3V3", "+5V", "FM_5V", "VBUS_HOST", "MCU_3V3", "USB_STAT_VBUS", "+5V_USB",
                           "USBSER_5V", "+3V45_USB"})
SERIES_MAX_OHM = 100.0


def ohms(value: str) -> float:
    m = re.match(r"([\d.]+)\s*([kM]?)", value)
    assert m, value
    return float(m.group(1)) * {"": 1, "k": 1e3, "M": 1e6}[m.group(2)]


def _resistors_on(nl, net):
    for r, p in nl.nets[net]:
        if nl.comps[r][1] == "Device:R":
            yield r, _net(nl, r, "2" if p == "1" else "1")


def dc_node(nl, net: str) -> set[str]:
    """`net` plus every net joined to it by a series resistor <= 100 Ohm (rails excluded):
    one node at DC, so a pull on any of them pulls all of them."""
    node, todo = {net}, [net]
    while todo:
        n = todo.pop()
        for r, far in _resistors_on(nl, n):
            if (ohms(nl.comps[r][0]) <= SERIES_MAX_OHM and far not in node
                    and far not in PULL_DOWN_RAILS | PULL_UP_RAILS):
                node.add(far)
                todo.append(far)
    return node


def pulls(nl, net: str) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """([(ref, value)] to GND, [(ref, value)] to a PULL_UP_RAILS net), over net's DC node.
    A pull behind more than 100 Ohm (net -> 1k -> x -> 4.7k -> +3V3) is not counted here:
    tests/test_netlist.py pins each pulled node's exact membership (node_roles) for that."""
    down, up = [], []
    for n in sorted(dc_node(nl, net)):
        for r, far in _resistors_on(nl, n):
            if far in PULL_DOWN_RAILS:
                down.append((r, nl.comps[r][0]))
            elif far in PULL_UP_RAILS:
                up.append((r, nl.comps[r][0]))
    return sorted(down), sorted(up)


# --- the committed netlist ------------------------------------------------------------

def normalised_netlist(text: str) -> str:
    """kicad-cli's s-expression netlist as committed (ruling R48): the design header's export
    `date` removed, and its `source`, the absolute path of the exporting checkout, made
    relative to the repository. Those are the only lines that differ between two exports of
    one schematic from two checkouts. The `tool` line ("Eeschema 10.0.5") is kept, so a
    KiCad upgrade shows up as a change to the committed file."""
    text = re.sub(r'^\t\t\(date "[^"]*"\)\n', "", text, count=1, flags=re.M)

    def rel(m: re.Match) -> str:
        p = Path(m.group(1))
        if p.is_absolute():
            p = p.resolve().relative_to(REPO)
        return f'\t\t(source "{p.as_posix()}")\n'
    return re.sub(r'^\t\t\(source "([^"]*)"\)\n', rel, text, count=1, flags=re.M)


def write_committed_netlist(out: Path = REPO / "hardware" / "carrier" / "carrier.net") -> Path:
    """Export the root schematic's netlist and write it normalised: hardware/carrier/carrier.net."""
    import tempfile
    sys.path.insert(0, str(REPO / "tests"))
    from carrier_netlist import export_netlist
    with tempfile.TemporaryDirectory() as d:
        raw = export_netlist(Path(d) / "carrier.net").read_text()
    out.write_text(normalised_netlist(raw))
    return out


def main() -> None:
    sys.path.insert(0, str(REPO / "tests"))
    from carrier_netlist import netlist

    out = write_committed_netlist()
    print(f"wrote {out}")
    nl = netlist()
    print("Pi  :", dict(sorted(pi_map(nl).items())))
    print("MCU :", dict(sorted(mcu_map(nl).items())))
    print("pins.h agrees:", mcu_map(nl) == pins_h_map())


if __name__ == "__main__":
    main()
