# Carrier revision 2: plan

**Spec:** `docs/superpowers/specs/2026-12-26-carrier-revision-2-design.md` (approved 2026-12-26). **Goal:** a board that sends the fourth fibre and has none of the faults four reviewers found.

## Rules for every task

- The KiCad files are generated: change `hardware/gen/`, never `hardware/carrier/` by hand. KiCad 10.0.5.
- A failing test first; every new check is proved by a planted fault. Tests of parts that leave the board (J13, U14) are removed with them; no other test is loosened.
- Every number has a key and a source in `hardware/datasheet-params.toml`; every decision is a ruling in `docs/rulings.md` (from R123).
- Parts that stay keep their reference numbers. Numbers of removed parts are not used again.
- No reward limit, time or counting rule changes. The dose path (U4, Q4, U16) changes only in R32's value.
- Runs of over a minute: `labrun -j N -- …`, in the background. Stage files by name.

## Task 1: the circuit

1. **Load cell off:** J13, U14 and everything that serves only them, in `gen_carrier_scales.py`, the pin map, `pins.h`, the bills of materials. GPIO23 and 24 become free.
   `firmware/target/adc.c` starts the ADS131M02 without waiting for the ADS1220. `Scale` keeps its 13 bytes; `ch0` is always 0, and its status bits read as wl-xcon expects of a quiet, healthy channel
   (interface note §7). `BC_FW_VERSION` follows the rule in `firmware/README.md`; `BC_BOARD_REV` becomes 2.
2. **U19 becomes a CP2105-F01-GM** (data sheet Rev. 1.2, sha256 `377bb3576a291a4278a62908b8948254aa80f46552b6d03befc96dafcb5cdf44`; QFN-24, 4 × 4 mm; own symbol, checked against Table 7):
   REGIN and VBUS on J14's VBUS, VDD = VIO = its own 3.45 V output, bypass as Figure 8, RST pulled up as the data sheet says. **`TXD_ECI` sends, `RXD_SCI` reads.** `RXD_ECI` tied to idle; unused pins open. J14's four VBUS pads
   carry the net behind a resettable fuse; a clamp as on J2's VBUS.
3. **The sender:** HFBR-1414TZ, 43 Ω 1 % 1 W, AO3400A, gate pull-down 4.7 kΩ, 10 µF + 100 nF, all from J14's fused VBUS. An inverting buffer on the chip's own supply between `TXD_ECI` and the gate, its input
   pulled up. Budget test: 51 to 94 mA; dark with the chip in reset, suspended, missing, or without VBUS. USB: at most 500 mA in all, at most 10 µF on VBUS at plug-in; if the bulk needs more, a soft start.
4. **The status receiver** stays on `+5V_FIB`. Its output goes through an SN74LVC1G17 on the CP2105's 3.45 V; the pull-up goes to that supply too. No path from `+5V_FIB` or +3V3 into the CP2105 when the PC is off.
5. **R32 is 4.7 kΩ.** First repeat the moisture simulation (a film from +5V to the gate, buffer released) for 47 and 4.7 kΩ and keep it as a test. U4's output still lifts the gate enough.
6. **`WITNESS` pull-up 100 kΩ to +3V3.** Prove it against the pull-downs of the RP2350 and the CM5 (both must be off: `pins.h`, `deploy/recorder/config.txt` with its test), and that U6 still drives it LOW.
7. **`MCU_RUN`:** 10 kΩ to the module's 3.3 V and 100 nF to GND; BOOTSEL and SWD still work.
8. **38 kHz:** GPIO23 through 330 Ω and a clamp to J10 pin 4, net `LICK_MOD`; dark by default (100 kΩ to GND); the firmware leaves the pin an input.
9. Test pads for DOSE_5V, +5V_FIB, WITNESS_IN, PD_TIA, GND; three fiducials.
10. Bills of materials, `part-selection.md`, `procurement-check.md` (with the 12 V supply, J14's cable to the kiosk PC, the camera's 5 V and adapter), rulings.

**Done when:** all tests but those of the layout pass; the netlist check and ERC are clean; the layout's tests fail only because the board is not laid out yet, and are listed.

## Task 2: the layout

1. The stop port on the left edge in J13's place, with its own post, plugs clear of J4 and U1. Its sender parts beside it.
2. No copper on any layer within 3.5 mm of the centres of H1 to H13. At H1 the 40-pin header may force an exception: then nylon there, by name in the order list, and the judge knows that one exception.
3. `USB_DP`/`USB_DM` as a pair, routed first: at most 4 vias each, at most 5 mm of difference. The same for the status pair.
4. R42 beside U9; thermal reliefs for 0603 pads; the RUN parts at U1.
5. Silkscreen: part names where they fit; BOOTSEL, RUN; REWARD, READY LIGHT, STATUS, STOP at the four ports; pins of J9, J10, J11. "REV 2". An assembly drawing (PDF) in `fab/`.
6. The judge gets a check for each of 2, 3 and the R42 distance.

**Done when:** DRC 0 / 0 / 0 on the routed board; every test passes; `fab/` made anew; `floorplan.md`, `review.md` §9, `bringup.md`, `bench-day.md` tell of this board.

**The lab's board protocol holds** (wl-pcbr `docs/board-protocol.md` at `3265280`):

- **Check B, a trial routing before the placement is approved:** all nets together, power included, on a copy, with the real clearances, layers and keep-outs. Parts move until nothing fails.
- **Rules C and D:** supply pins and the USB pairs get their way out first. One list of every relaxed rule (where, from what to what, why, who) in `floorplan.md`. A blocked wire is reported with the pad, what shuts it in,
  the distance, and whether that can move.
- **Check E, limits declared now [call]:** copper at most 20 °C warmer than its surroundings, at 66 °C and all loads together; each load's pin at or above its data sheet's minimum from the lowest input
  (12 V: 11.4 V; the recorder's 5 V: 4.75 V at the header; USB: 4.4 V), counting copper, vias, fuses, diodes and the ground's way back; 5 V from a short's current until F1, F3 or the recorder's supply opens: the copper stays whole.
  At every neck that carries more than 50 mA. One result checked by hand. Its control: a neck cut into a plane.
- **Gate 7, the files read back with another tool than the exporter:** four copper layers there, drills on pads, side, rotation and pin 1 of every part; the box's holes against a STEP export, and its mirror image must not fit
  (when the box is drawn). DRC with a planted fault that shows that our rules are loaded.
- **First, carry the exporter's fix:** `hardware/gen/export_fab.py` is a copy of wl-pcbr's, whose main at `28e0ccf` reads the copper layers from the board, refuses copper on an undeclared layer and deletes the
  old zip first. Merge it, keep our own changes, show that the four-layer files stay the same, and move `forked_from.commit` in `wl.yaml` to the full sha.
- **Screws (gate 6 of the protocol):** nothing under the hardware at its largest size plus clearance, except the net it is meant to join; best as a keep-out in the footprint itself.
- **Check A** by the controller, for every order code, now and on the day of the order.

A check without shared code is written so that others can use it, and declared under `tools:` in `wl.yaml`.

## Task 3: reviews

A fresh reviewer for the circuit after Task 1, one for the layout after Task 2. Serious findings are fixed before the merge.

## Review focus

The sender lit by a fault while nobody asked (it stops the pump: safe, but no juice); power in every order between the PC, 12 V and the recorder; swapped ports; the reservoir's channel without the load cell's;
anything that changes the dose path.
