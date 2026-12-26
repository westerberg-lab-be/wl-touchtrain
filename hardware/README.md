# The reward board ("the carrier")

A circuit board of 89 × 135.5 mm that sits on the recorder, a Raspberry Pi CM5 on its official IO board. It carries a Pimoroni PGA2350
microcontroller, four fiber ports to the pump, and the inputs for the screen's light sensor, the lick sensor, the camera and a scale.
**It has not been ordered or made.** Its circuit is at revision 2; **the board in `carrier/` is still revision 1's** until it is laid out again
([what that needs](carrier/floorplan.md#0-board-revision-2-what-the-layout-must-do)).

**The KiCad files are generated.** Change the programs in `gen/`, not the files in `carrier/`: the tests compare the two. They need KiCad 10.0.5.

| | |
|---|---|
| [`part-selection.md`](part-selection.md) | Each part, why it was chosen, and where every number comes from |
| `datasheet-params.toml` | Those numbers, for the tests |
| `gen/` | The programs that make the schematic, the board and the files for the maker |
| `lib/` | Our own symbols and footprints |
| `spice/` | Circuit simulations; `tests/test_spice_*.py` runs them |
| [`carrier/floorplan.md`](carrier/floorplan.md) | Where everything goes, and the rules for routing |
| [`carrier/review.md`](carrier/review.md) | The schematic's review |
| [`carrier/procurement-check.md`](carrier/procurement-check.md) | **Read before ordering:** what has to be cleared first |
| [`carrier/bringup.md`](carrier/bringup.md) | A new board's first power |
| `carrier/fab/` | The files for the maker |
