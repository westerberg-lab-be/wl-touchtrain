"""The carrier's stackup is PCBWay's own 1.6 mm four-layer build (procurement-check B6).

PCBWay, "Stackup for 4, 6, 8,..., 18 layers Multi-layer laminated structure"
(https://www.pcbway.com/multi-layer-laminated-structure.html, read 2026-12-07), 4 layers,
entry 1: "4-layers PCB Regular, Thickness: 1.6MM Finished Outer Copper: 1OZ Inner Copper: 1OZ",
7628 RC46 % prepreg 0.1855 mm after lamination, core 1.03 mm, inner copper 1 oz (0.035 mm).
PCBWay lists no 1.6 mm build with 0.5 oz inner copper, which the board carried before. The
figures are read back from both board files: the placement and the routed board.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
BOARDS = [REPO / "hardware" / "carrier" / "carrier.kicad_pcb",
          REPO / "hardware" / "carrier" / "routed" / "carrier.kicad_pcb"]
PCBWAY_4L_1V6 = {"F.Cu": 0.035, "dielectric 1": 0.1855, "In1.Cu": 0.035, "dielectric 2": 1.03,
                 "In2.Cu": 0.035, "dielectric 3": 0.1855, "B.Cu": 0.035}


def _stackup(text: str) -> dict[str, float]:
    block = text[text.index("(stackup"):]
    block = block[:block.index("(copper_finish")]
    return {m.group(1): float(m.group(2)) for m in
            re.finditer(r'\(layer "([^"]+)" \(type "[^"]+"\) \(thickness ([\d.]+)\)', block)}


@pytest.mark.parametrize("board", BOARDS, ids=["placed", "routed"])
def test_the_stackup_is_pcbways_1v6_four_layer_build(board):
    if not board.exists():
        pytest.skip(f"{board} not built")
    layers = _stackup(board.read_text())
    got = {k: v for k, v in layers.items() if k in PCBWAY_4L_1V6}
    assert got == PCBWAY_4L_1V6
    assert re.search(r'\(layer "dielectric 1" \(type "prepreg"\)[^\n]*7628 RC46%', board.read_text())


def test_the_generator_states_the_same_stackup():
    import sys
    sys.path.insert(0, str(REPO / "hardware" / "gen"))
    import gen_carrier_pcb as g
    layers = _stackup(g.STACKUP)
    assert {k: v for k, v in layers.items() if k in PCBWAY_4L_1V6} == PCBWAY_4L_1V6
