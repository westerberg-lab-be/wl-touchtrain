"""Shared machinery for the carrier's child-sheet generators (gen_carrier_<sheet>.py).

The house idiom is wl-xreward's (gen_juicer_interface.py's docstring): every component pin
gets a global label at its own schematic coordinate, two pins share a net if and only if
their labels share text, and no wires are drawn. Global labels join nets across the five
sheets by name, so the root needs no hierarchical pins.

What this module adds to kicad_sch.py (vendored, not edited here):

- ``child_sch()``: a Sch for one sheet of hardware/carrier/carrier.kicad_sch, with the real
  ancestor path read from the committed root (find_sheet_instance_path) and reference
  numbers seeded past the sheets named in ``seed_from`` (find_max_refs). Seeding is by an
  explicit, fixed list of the sheets generated BEFORE this one, never "whatever siblings are
  on disk": two sheets that each seeded past the other would shift each other's numbers on
  every regeneration. The order is pi_mcu, power_light (Task 9), then the Task 10-11 sheets,
  each of which seeds past everything before it. If an earlier sheet gains a part, the
  sheets after it must be regenerated; Task 12's annotation check catches a miss.
- ``LATE_REFS``: a part added to an early sheet after the numbering was settled takes an
  explicit reference past every sheet's numbers, and seeding ignores it, so no part on a
  later sheet renumbers (the layout, tests and documents name parts by reference). Numbering
  steps over them.
- ``write_sheet()``: keeps the ids of the sheet it replaces when only parts' text changed.
  kicad_sch mints random ones on every run, and the board links each footprint to its symbol
  by id, so a corrected buying note would otherwise rewrite every link on the board.
- ``Sheet``: (Task 13) writes each part's MPN, Manufacturer and BOM Comments from
  carrier_parts.PARTS, and a thin wrapper that refuses to put two different labels, or a label and a
  no-connect, on one coordinate. A coincident point silently shorts two nets in this idiom,
  so the generator checks it rather than trusting the layout.
- ``Sheet.retire``: (carrier-fibre Task 3) burns a removed part's reference in place, so every
  part placed after it on the sheet keeps its number. The generator calls it where the part
  used to be placed, with the reference the part had; it fails if that is not the next number.
"""
from __future__ import annotations

import re
from pathlib import Path

from carrier_parts import props as part_props
from kicad_sch import (
    Pin, Sch, find_max_refs, find_root_uuid, find_sheet_instance_path, merge_max_refs, pin_pos,
)
import kicad_sch as _kicad_sch_lib  # noqa: E402
_kicad_sch_lib.LOCAL_SYMDIR = Path(__file__).resolve().parents[1] / "lib"  # ruling R80: our library folder

CARRIER = Path(__file__).resolve().parent.parent / "carrier"
ROOT_SCH = CARRIER / "carrier.kicad_sch"
SHEETS = CARRIER / "sheets"

G = 1.27


def GRID(v: float) -> float:
    """Snap to KiCad's 1.27 mm connection grid."""
    return round(round(v / G) * G, 2)


def sheet_path(name: str) -> Path:
    return SHEETS / f"{name}.kicad_sch"


# References placed explicitly after the numbering was settled (module docstring), with the
# reason. Seeding past an earlier sheet skips them.
LATE_REFS = {
    "D14": "pi_mcu: VBUS_HOST's clamp at J2 (ruling R75), after scales' D13",
    # board revision 2, after the fibre sheet's R67, C34 and D14
    "R68": "pi_mcu: MCU_RUN's pull-up (ruling R128)",
    "C35": "pi_mcu: MCU_RUN's capacitor (ruling R128)",
    "R69": "pi_mcu: GPIO23's 330 Ohm (ruling R129)",
    "R70": "sensors: LICK_MOD's pull-down (ruling R129)",
    "R71": "reward: WITNESS's pull-up (ruling R127)",
    "D15": "sensors: LICK_MOD's clamp at J10 (ruling R129)",
    "TP5": "sensors: the photodiode amplifier's test pad (ruling R130), after the fibre sheet's TP4",
}


# Symbols that are copper on the board and nothing to buy: out of the BOM.
COPPER_ONLY = {"TestPoint"}

# The last numbers retire()d at the end of a sheet. No part after them shows them in the sheet's
# text, so the sheets that seed past it are told here; otherwise they would use them again.
BURNT_LAST = {
    "scales": {"U": 14, "J": 13, "R": 59, "C": 26, "NT": 2},   # the load cell's parts (ruling R123)
}


def _seed_refs(sch_text: str) -> dict[str, int]:
    for ref in LATE_REFS:
        sch_text = sch_text.replace(f'(property "Reference" "{ref}"', '(property "Reference" "late"')
    return find_max_refs(sch_text)


def child_sch(name: str, seed_from: list[str]) -> Sch:
    root_text = ROOT_SCH.read_text()
    root_uuid = find_root_uuid(root_text)
    prefix = find_sheet_instance_path(root_text, root_uuid, f"sheets/{name}.kicad_sch")
    seeds = [_seed_refs(sheet_path(s).read_text()) for s in seed_from]
    seeds += [BURNT_LAST[s] for s in seed_from if s in BURNT_LAST]
    return Sch(project="carrier", instance_path_prefix=prefix,
               ref_start=merge_max_refs(*seeds) if seeds else None)


_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def keep_ids(new: str, old: str) -> str:
    """`new` with `old`'s ids, matched by position, if the two sheets differ in nothing but ids,
    the text of symbol properties other than Reference, and the words of the sheet's notes;
    otherwise `new` as it is."""
    def skeleton(text: str) -> str:
        text = re.sub(r'(\(property "(?!Reference")[^"]+" )"(?:[^"\\]|\\.)*"', r'\1""', text)
        text = re.sub(r'(?m)^(\t\(text )"(?:[^"\\]|\\.)*"', r'\1""', text)
        return _ID.sub("", text)
    if skeleton(new) != skeleton(old):
        return new
    ours, theirs = _ID.findall(new), _ID.findall(old)
    same = dict(zip(ours, theirs))
    assert [same[i] for i in ours] == theirs, "an id is used differently in the two sheets"
    return _ID.sub(lambda m: same[m.group(0)], new)


def write_sheet(path: Path, rendered: str) -> None:
    """Write a rendered sheet, with the ids of the one it replaces where keep_ids allows."""
    path.write_text(keep_ids(rendered, path.read_text()) if path.exists() else rendered)


class Sheet:
    """Sch plus a coordinate ledger: {(x, y): label text or '<NC>'}."""

    def __init__(self, sch: Sch):
        self.sch = sch
        self.points: dict[tuple[float, float], str] = {}
        self.unwired: set[tuple[str, str]] = set()  # (ref, pin number) placed, not yet wired
        self.retired: list[str] = []                # references burnt by retire(), in order

    def _claim(self, x: float, y: float, what: str) -> bool:
        """True if the point is new; False if it already carries `what` (stacked pins)."""
        key = (round(x, 2), round(y, 2))
        have = self.points.get(key)
        assert have is None or have == what, (
            f"{what!r} and {have!r} at the same point {key}: that would short two nets")
        self.points[key] = what
        return have is None

    def label(self, net: str, x: float, y: float) -> None:
        if self._claim(x, y, net):
            self.sch.label(net, x, y)

    def nc(self, x: float, y: float) -> None:
        if self._claim(x, y, "<NC>"):
            self.sch.no_connect(x, y)

    def _next(self, prefix: str) -> str:
        """The next free number, past any that LATE_REFS gives to another sheet's part."""
        ref = self.sch.next_ref(prefix)
        while ref in LATE_REFS:
            ref = self.sch.next_ref(prefix)
        return ref

    def retire(self, ref: str) -> None:
        """Burn `ref`, a removed part's reference, at the place the part used to take its
        number: it must be the next number for its prefix, and taking it advances the counter,
        so the parts after it keep theirs."""
        m = re.fullmatch(r"([A-Z]+)(\d+)", ref)
        assert m, f"{ref!r} is not a reference"
        got = self._next(m.group(1))
        assert got == ref, f"retiring {ref}, but the next {m.group(1)} reference is {got}"
        self.retired.append(ref)

    def place(self, lib: str, sym: str, prefix: str, value: str, x: float, y: float,
              footprint: str = "", ref: str | None = None) -> tuple[str, dict[str, Pin]]:
        ref = ref or self._next(prefix)
        # MPN, Manufacturer, BOM Comments from carrier_parts.PARTS (plan Task 13): every part
        # carries its buying decision, or the generator stops here.
        pins = self.sch.place(lib, sym, ref, value, GRID(x), GRID(y), footprint=footprint,
                              extra_props=part_props(lib, sym, value))
        if sym in COPPER_ONLY:   # copper, not a part: out of the BOM
            self.sch.body[-1] = self.sch.body[-1].replace("(in_bom yes)", "(in_bom no)", 1)
        self.unwired |= {(ref, n) for n in pins}
        return ref, pins

    def wire(self, ref: str, x: float, y: float, pins: dict[str, Pin],
             nets: dict[str, str | None]) -> None:
        """Label each pin number in `nets` with its net; None means a no-connect flag.
        Stacked pins (same coordinate) may be named together only with one net."""
        for num, net in nets.items():
            self.unwired.discard((ref, num))
            px, py = pin_pos(GRID(x), GRID(y), pins[num])
            if net is None:
                self.nc(px, py)
            else:
                self.label(net, px, py)

    def two_pin(self, lib: str, sym: str, prefix: str, value: str, x: float, y: float,
                net1: str, net2: str, footprint: str = "", ref: str | None = None) -> str:
        assert ref is None or ref in LATE_REFS, f"{ref}: an explicit reference must be a LATE_REFS entry"
        ref, pins = self.place(lib, sym, prefix, value, x, y, footprint, ref=ref)
        self.wire(ref, x, y, pins, {"1": net1, "2": net2})
        return ref

    def check_all_wired(self) -> None:
        """Every placed pin carries a label or a no-connect flag. An unlabelled pin is
        either a floating input or, worse, a pin that lands on another part's pin."""
        assert not self.unwired, f"pins left unwired: {sorted(self.unwired)}"


_GLOBAL_LABEL_RE = re.compile(r'\(global_label "([^"]+)"')


def label_names(rendered: str) -> set[str]:
    return set(_GLOBAL_LABEL_RE.findall(rendered))


def note_block(sch: Sch, lines: list[str], x: float, y0: float, dy: float = 5.08) -> None:
    for i, line in enumerate(lines):
        sch.text(line, x, y0 + i * dy)
