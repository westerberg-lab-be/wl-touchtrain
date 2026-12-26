# Carrier floorplan and routing rules (plan Task 13)

`hardware/gen/gen_carrier_pcb.py` writes `carrier.kicad_pcb` (placement only) and
`carrier.kicad_dru` (the rules below that DRC can check). `tests/test_placement.py` reads the
board file back and holds every geometric claim here. `hardware/gen/route_carrier.py` routes it
(Step 3) into `routed/`, by the rules in §5; those marked **DRC** are also in the rules file.
`tests/test_routing.py` measures the routed board against them.

Regenerating overwrites the board. The generator refuses to run over a board with tracks
unless `--force` is given (`test_the_generator_refuses_to_overwrite_a_routed_board`).

## 0. Board revision 2

This document describes board revision 2, laid out on 2026-12-26 (circuit: rulings R123 to R134; layout: R135 to R141; design:
`docs/superpowers/specs/2026-12-26-carrier-revision-2-design.md`). The outline and the places of the connectors are revision 1's, but for the stop
port, which stands where the load cell's plug (J13) stood. Passages that tell how revision 1 was made are kept where they explain why a part
stands where it does; they name parts that have left the board (J6, J7, J13, U14 and their small parts).

**What the layout holds, and where each is measured:**

- **Moisture.** Bare copper (pads, test pad, open vias) of `DOSE_5V`, TP1 and `STOP_GATE` stays at least 3 mm from bare copper of any 5 V, and 8 mm from 12 V
  and the light's switched lines. A film lights the reward or stop LED at 35 to 38 kΩ from 5 V, and at only 91 kΩ from 12 V, so 12 V needs 2.6 times the way. The one exception
  is inside U4's package, whose pins 4 (`DOSE_5V`) and 5 (`+5V`) are neighbors; the coating covers them. No bare GND strip was needed.
- **Screws.** No copper of any net on any layer within 3.5 mm of the centre of any of the fourteen screw holes (§3).
- **Two supplies.** `+5V_USB`, `USBSER_5V`, `+3V45_USB` and `USB_STAT_VBUS` are the kiosk PC's; everything else is the board's. They share GND only.
- **The stop light:** R72 and Q5 at U22's anode and cathode pins, C39 and C40 at R72's supply end, R73 at Q5's gate.
- **U19:** R75 and C36 at pins 7 and 8, so that the light's current does not pass R75; C34, C37 and C38 at pin 6; R76 at U21's pin 1.
- **J14:** its 5 V meets the clamp D16 first, then the fuse F3.

**Measured on the routed board** (`hardware/gen/judge_carrier.py`, `power_mesh.py`; DRC 0 violations, 0 unconnected, 0 parity):

| What | Asked | On the board |
|---|---|---|
| Copper nearest a screw's centre, any net, any layer | ≥ 3.5 mm | 3.505 mm |
| `DOSE_5V` and TP1, bare, to bare 5 V | ≥ 3 mm, but inside U4 | 1.3 mm between U4's own pins 4 and 5; nothing else under 3 mm |
| `DOSE_5V` and TP1, bare, to bare 12 V | ≥ 8 mm | 10.1 mm (R32 to Q2's drain) |
| `STOP_GATE`, bare, to bare 5 V / 12 V | ≥ 3 / 8 mm | 6.0 mm (U21 to C39) / 12.1 mm |
| J2's pair | ≤ 5 mm apart in length, ≤ 4 vias a line | 134.4 and 137.8 mm, 3.5 mm apart, 1 via each; about 112 mm run side by side |
| J14's pair | the same | 105.0 and 106.3 mm, 1.3 mm apart, 2 vias each; about 98 mm run side by side |
| Ground vias along the edges | ≤ 10 mm apart | 8.9 mm at most |

Under the solder mask `+5V` and `+12V` come to 1.0 mm from `DOSE_5V`; the rule above is about bare copper. `STOP_GATE` is 0.35 mm from `+3V45_USB` inside U21 (pins 4 and 5, side by side), and
that supply's tracks come to 0.24 mm from pin 4: one bridge there lights the stop light, and the pump stops: a nuisance, and the safe way to fail.

**One bridge from the reward (R141).** At rest 4.7 kΩ holds `DOSE_5V` down, so whatever is or can be high keeps 1 mm from it: pours, tracks, vias and pads, on every layer. `FIB_LED_K` keeps 1 mm from
everything that can be low. The places with less, all where `DOSE_5V` crosses the recorder's header (rules `reward_at_j1`, `reward_at_r71`):

| Beside `DOSE_5V` | Gap | Why not 1 mm |
|---|---|---|
| J1's pins 17 (the recorder's 3.3 V), 18 (LICK), 19 (CODE10) | 0.32 mm | the pads leave 0.84 mm between their rows, and the line has to cross the header |
| J1's pin 18, from the via above it | 0.56 mm | the via stands between pin 18 and STROBE's track |
| STROBE's track, on the bottom | 0.51 mm | the same, and R71 on the other side |
| R71's `MCU_3V3` track; its WITNESS pad | 0.51; 0.58 mm | the way down from TP1 between R71 and STROBE |
| WITNESS's track; CODE11's via | 0.60; 0.90 mm | above and below the header's pads |

Two pins of one part are left out: U4's 4 and 5 (1.3 mm), Q4's (0.65 mm), U16's (0.74 mm).

**The trial routing** (check B) found that every net can be joined on four layers. Of the three seeds of the last search that ran to the end, one (seed 2) joined
all; the other two each left one code line open.

### Relaxed rules

Every place where the board is allowed less than the general rule (0.2 mm between copper; 0.25 mm from copper to a hole; thermal reliefs or solid
pours as set per zone). All are in `carrier.kicad_dru` and nothing else is relaxed: DRC runs with no exclusion, and with no check off but the five KiCad itself has off by default (`fab/drc.json` names them).

| Where | From | To | Why | Who |
|---|---|---|---|---|
| Between the two points of one spark gap, SG1 or SG2 (`camera_spark_gap`) | 2.5 mm (`camera_barrier`) | 0.15 mm | the gap is 0.2 mm by design: a strike must fire there and nowhere else | R50, R59 |
| Between the pads of U2, and of U20 (`sot553_pitch`) | 0.2 mm | 0.125 mm | the package's own 0.5 mm pitch; PCBWay's limit is 0.09 mm | R46 |
| J2's and J14's shell pads to their own locating holes (`usb4105_shell`) | 0.25 mm | 0.19 mm | the maker's land pattern | R46, R79 |
| `DOSE_5V` to other nets, between J1's pads and beside them (`reward_at_j1`, `reward_at_r71`) | 1 mm (`reward_gate`) | 0.3 and 0.5 mm | the table above | R141 |
| The two ground vias in U19's centre pad (`via_clear_of_smd_pads`) | none in a pad | allowed there | its only ground; covered from below | R141 |
| Mask openings at J2, J14, U15, U19, U2, U20 (`mask_*`) | 0.05 mm wider than the pad | 0.024 to 0.06 mm | a web of 4 mil between pads 0.15 to 0.25 mm apart | R140 |

## 1. Sources

Every Raspberry Pi dimension is from Raspberry Pi's own documents. The PDFs are kept,
git-ignored, in `.superpowers/sdd/2026-12-06-carrier-and-bridge/datasheets/`. The rows for the
Active Cooler and the PIM699 are the R55 stack's, kept for the record: ruling R65 replaced the
Pi 5 and its NVMe base with a CM5 on the CM5 IO Board (§2). The Pi 5 drawing still defines the
frame (the Pi frame), which the IO Board's header and HAT holes reproduce.

| Document | sha256 | Used for |
|---|---|---|
| Raspberry Pi 5 mechanical drawing (`rpi5-mechanical-drawing.pdf`) | `5dd680d6…68d7f2` | board 85 × 56; holes Ø2.7 at 3.5 from the edges on a 58 × 49 grid; header centre 29 mm right of the left hole line, on the top hole line; the two MIPI connectors (about 47–56 mm from the left edge, 39–52 mm from the top) |
| Raspberry Pi HAT+ Specification, build 2024-12-05 (`hat-plus-specification.pdf`) | `3a093225…54ca1e` | ch.7: the HAT+ is 65 × 56.5 and uses the Pi's holes; 16 mm spacers for the Active Cooler; "should not interfere with access to camera, display, and PCIe flex connectors" |
| Raspberry Pi GPIO pinout figure (`rpi-gpio-pinout-diagram-2.png`) | — | pin 1 at the end away from the USB and Ethernet jacks; odd pins on the row away from the board edge |
| Raspberry Pi Active Cooler product brief (`rpi-active-cooler-brief.pdf`) | `8cfa494a…2eed3` | 63.5 × 42.5 × 13.7 mm |
| KiCad 10's `template/RaspberryPi-HAT/RaspberryPi-HAT.kicad_pcb` | (installed with KiCad 10.0.5) | the socket as KiCad draws it on a HAT: `PinSocket_2x20_P2.54mm_Vertical` on **B.Cu** at (108.37, 48.77, −90) for a board whose corner is (100, 44) |
| Samtec ESQ catalog (`samtec-esq.pdf`) | `a2145f4f…55b8` | ESQ-120-23-G-D, lead style −23: body 13.59 mm; insertion depth 3.68–6.35 mm |
| Samtec ESQ print, revision CN (`samtec-esq-print.pdf`, from samtec.com/products/esq, read 2026-12-07) | `6e6d233d…e475` | sheet 2 Table 1: −23 "C" (insulator) 13.59 ± 0.25 mm, "B" 4.83; the other bodies 11.05, 16.13, 18.67 |
| Toby / Valcon THD-xx-R data sheet (`toby-thd-xx-r.pdf`, Toby's 1673.pdf, read 2026-12-07) | `2ffcec53…cdf2` | the IO Board's J8 (THD-20-R in RP-008099-DD-1): insulator 2.50 mm (±0.20), post 6.1, tail 3.0, overall 11.6 |
| PCBWay stackup page (<https://www.pcbway.com/multi-layer-laminated-structure.html>, read 2026-12-07) | — | §7: the 1.6 mm four-layer build |
| Samtec TSW/HTSW catalog, page F-226 (`samtec-tsw-htsw.pdf`) | `3a5770b1…e71bc` | the PGA2350's headers (ruling R57): 0.64 mm square posts, 2.54 mm insulator, lead style −07 (5.84 mm post, 2.54 mm tail), recommended hole 1.02 ± 0.03 mm |
| Pimoroni PGA2350 mechanical diagram (`PGA2350-mechanical-diagram.pdf`) | `deb185ce…2e04` | 25.4 mm square, 2.54 mm grid; its second view shows the underside carrying an IC and passives, with no heights |
| Pimoroni NVMe Base drawing (`pimoroni-nvme-base-drawing.pdf`, PIM699) | `03ddf302…7309` | (R55 only) 87.6 × 56, holes on 58 × 49 (the Pi's grid), Z heights "PCB: 1.6mm, M.2 Connector: 3.2mm, Standoffs: 7mm" |
| **RP-008099-DD-1**, "CM5 IO Board, revision 2, KiCAD files" (`cm5io-rev2-kicad-RP-008099-DD-1.zip`, from <https://rpltd.co/cm5io-design-files>, the link in IO-DS Appendix A), `CM5IO.kicad_pcb` | zip `48b14a67…496b` | the IO Board's outline, eight holes, J8's pads and every part's extent (`hardware/gen/cm5io.py`, read by `extract_cm5io.py`); its 1.6 mm thickness; its netlist (`kicad-cli sch export netlist`): J8 pins 2/4 on the USB-C VBUS net, 27/28 on ID_SD/ID_SC and J6 |
| Raspberry Pi CM5 IO Board datasheet (**IO-DS**, `cm5io-datasheet.pdf`), build 11/09/2026 | `4fd7f9ed…3f8f8e` | §1.3 features, §2.1 USB-C PD 5 V 5 A, §2.4 CR2032, §3.2 and §5.3 J6, §4.1 M.2 Gen 2 ×1, §4.2 the HAT connector and holes, §5.1 J2 |
| Raspberry Pi CM5 datasheet (**CM5-DS**, `cm5-datasheet.pdf`), build 19/11/2026 | `47f4eada…1f92` | §2.6.2 `force_eeprom_read=0`, §2.9 GPIO, §4.1.1 module height |
| CM5 IO Board product brief (`cm5io-product-brief.pdf`, "Published December 2025") | `251f5d5c…28d0` | 160 × 90 mm, the physical drawing |
| Raspberry Pi documentation, Compute Module hardware (<https://www.raspberrypi.com/documentation/computers/compute-module.html>, read 2026-12-07) | — | M.2 "compatible with the 2230, 2242, 2260, and 2280 form factors"; the CM5 Cooler "approximately 41 mm × 56 mm × 12.7 mm"; CAM1 on CM5IO uses "GPIOs 0 and 1 (i2c-0), routed through J6" |

## 2. The stack

**The carrier is a HAT+ above the recorder.** Its 2×20 socket J1 is on its **bottom** side
and takes the recorder's 40-pin header.

**The recorder is a Compute Module 5 on the official CM5 IO Board (ruling R65),** with its
NVMe SSD in the IO Board's own M.2 socket: wl-sync's rig platform (wl-sync breakout spec
§4.1–4.2, `docs/superpowers/specs/2026-08-13-syncbox-breakout-pcb-design.md:211-262` at
`72da929`; its box `wl-rig0-sync` (then called `wl-rig-sync0`; renamed 2026-12-19, wl-stack `docs/naming.md`), `deploy/README.md:531-616`). It replaces R55's Pi 5 and
PIM699 base, and closes R60. The carrier is still a HAT+: the IO Board's header and four HAT
holes are a Pi 5's, in the same place relative to its left and bottom edges.

- **The IO Board in the carrier's frame.** In RP-008099-DD-1 the IO Board's J8 pin 1 is at
  (87.37, 108.77) and its pin 2 at (87.37, 106.23). The carrier's frame is the Pi frame
  (a Pi 5's top-left corner at (100, 100)), so **Pi frame = IO KiCad + (21, −4)**. Then:
  - J8's 40 pads land on J1's, pin 1 (the square pad, the only one) on pin 1;
  - the IO Board's HAT holes H3, H5, H2, H4 land on the Pi's four holes (103.5, 103.5),
    (161.5, 103.5), (103.5, 152.5), (161.5, 152.5);
  - the IO Board spans **x 100–260, y 66–156**: its left and bottom edges are the Pi 5's.
  `test_the_socket_and_hat_holes_land_on_the_io_boards_j8_and_hat_holes` checks all of it
  against `hardware/gen/cm5io.py`, which `hardware/gen/extract_cm5io.py` reads out of the
  KiCad file with KiCad's own pcbnew (`test_the_io_board_table_is_raspberry_pis_kicad_file`
  re-runs it). IO-DS §4.2: "the HAT should be oriented such that it covers the battery on the
  CM5IO"; it does.
- **Same pinout, same power pins.** IO-DS §4.2: "The CM5IO provides a standard 40-pin Raspberry Pi
  HAT connector"; "The connector exposes GPIO, I2C, SPI, UART, PWM, and power rails as defined
  in the Raspberry Pi HAT specification." In RP-008099-DD-1's netlist
  (`kicad-cli sch export netlist`), J8 pins 2 and 4 are on `/+5v` with the USB-C input's VBUS
  pins (J11 A4, A9, B4, B9) and the CM5's 5 V pins, with no switch: the raw input rail. J8
  pins 27 and 28 are ID_SD and ID_SC (module pins 36 and 35), which the CM5 datasheet calls
  RP1 GPIO 0 and 1. CM5-DS §2.9: the 28 GPIOs "correspond to the GPIO pins on the Raspberry Pi
  5 40-pin header". The pin map is unchanged.
- Neither the design spec nor the plan states how the two stack. part-selection §11 does: J1
  is "a 2×20, 2.54 mm socket mating the Pi 5's header, e.g. Samtec ESQ-120-xx-G-D
  (elevated)". An elevated socket that mates a male header has to come down onto it from
  above. Review K10 said the header "mounts under the Pi". That came from the Task 9 report,
  which left it to the mechanical choice. A board under the recorder cannot reach a header on
  its top side, so K10's premise does not hold. Its requirement does: pin 1 must meet pin 1.
- **Is the footprint mirrored?** Not as drawn from above. A socket on the bottom side,
  looking down through the carrier, has pad n over the header's pin n. So J1 is KiCad's own
  footprint, *flipped* to B.Cu, exactly as KiCad's HAT template places it. Pin 1 is at
  (108.37, 104.77), the square pad, on the inner row at the microSD end of a Pi 5 (the end
  away from the IO Board's RJ45 and USB). Pin 2 is at (108.37, 102.23). Pin 2k+1 is at
  x = 108.37 + 2.54k.
  `test_the_40_pin_socket_is_on_the_pi_header_grid_and_on_the_bottom_side` checks all 40
  pads against the Pi frame. It also checks that a top-side copy at the same position would
  put pin 3 elsewhere. DRC's `lib_footprint_mismatch` check finds the flipped part identical
  to the library's.
- **Height (B4, closed 2026-12-07).** RP-008099-DD-1 gives J8 the value `THD-20-R`, maker
  fields "Toby", and the datasheet `toby.co.uk/uploads/publications/1673.pdf`. That URL is now
  a 404; Toby's THD-20-R product page serves the same 1673.pdf. That Valcon THD-xx-R data
  sheet gives a **2.50 mm insulator** (±0.20) and a 6.1 mm post. ESQ-120-23-G-D's body ("C",
  Samtec's ESQ print, Table 1) is **13.59 mm** (±0.25). J8's post is inside the ESQ's
  3.68–6.35 mm insertion depth, so the socket seats on J8's insulator, and the boards are
  **16.09 mm** apart (15.64–16.54). Samtec states no mated height; the sum is read from its
  Fig 1. −23 is the closest body to the 16 mm standoffs: the next are 11.05 and 16.13 mm.
  Bring-up step 2 still measures J8, since a built board could carry another maker's header.
- **No through-hole tail over `COOLER_ZONE`** (x 100–164, y 106–149). It was the Pi 5's
  Active Cooler, 13.7 mm tall under a 16 mm stack. There is no cooler under the carrier now:
  the CM5 and its cooler are at the IO Board's far end (below). The zone is kept: over the IO
  Board it covers BT1, the CR2032 holder (Pi frame 100.5–121.5 × 106.8–131.6), the IO Board's
  H1, and the backs of the two HDMI receptacles.
  `test_no_through_hole_pad_is_over_the_active_cooler` checks it. Every bottom-side part is
  excluded, except J1 (`test_only_the_socket_is_on_the_bottom_side`).
- **No tail on an IO Board part (R65).** Every through-hole tail but J1's keeps **1.0 mm in
  plan** from every top-side IO Board part under the carrier. A part is the union of its
  courtyard and its footprint's extent in RP-008099-DD-1 (a courtyard is not always an
  extent: wl-xtilt `docs/lessons-for-future-projects.md` §3). A tail is taken as its drill
  hole, since the pin is no wider. No vertical margin is counted on: the SMA jacks'
  tails are 3.94 mm (the maker's drawing, part-selection §11), about 2.3 mm under the carrier,
  but the IO Board's part heights are UNCONFIRMED. The IO Board's underside carries only test-point pads (TP1–TP5).
  `test_no_through_hole_tail_lands_on_an_io_board_part`, with a negative control
  (`test_the_tail_check_finds_a_tail_on_an_io_board_part`). The tightest, on the placed board:

  | Carrier tail | IO Board part | Plan gap |
  |---|---|---|
  | U1 pad J10 (PGA2350, 100.93, 73.57) | J5, CAM/DISP0 FPC connector | 1.46 mm |
  | J8 shell leg (barcode SMA, 156.26, 78.96) | R8, a 2.2 kΩ 0402 | 2.10 mm |
  | J12 shell leg (mass SMA, 118.46, 78.96) | H7, the IO Board's corner hole (its DIN965 courtyard) | 3.96 mm |
  | J3 pin 1 (SWD, 105.8, 85.5) | H7 | 4.12 mm |
  | U16 pin 3 (reward port, 84.89, 154.78) | H2, the IO Board's HAT hole | 15.41 mm |

  Before R65 moved them, the BNC row's shell pins stood on J5, J16, SW1 and H7, and J11's
  pins on the IO Board's D1/D2 LEDs and HDMI1. Until R77 the table also had J7's shell leg
  (J16, 4.06 mm) and J6's (SW1, 4.71 mm); until R84 it had the bottom row, J11 pin 2 on HDMI1
  at 1.21 mm and J10 pin 8 and J9 pin 2 at 3.31 mm. Since R84 the bottom row (y 194.7–205.5)
  is 38 mm past the IO Board's bottom edge, and the three fibre ports (x 76–89.2) are 10.8 mm
  left of its left edge (§8).
- **The stack, bottom to top (R65).** IO Board on the back box's floor on its own standoffs;
  CM5 and SSD on the IO Board; the carrier on 16 mm standoffs in the IO Board's HAT holes.

  | Layer | Height | Source |
  |---|---|---|
  | back-box floor standoffs, under the IO Board's four corner holes (H1, H6, H7, H8) and its HAT holes; at H7 a nylon male-female standoff whose stud goes up into H5's (R68, §3) | not set: the back box is not drawn yet (971100155's 10 mm is provisional) | they must clear the IO Board's through-hole tails underneath (J8, J9, J6, J2, BT1, SW1, the USB, RJ45, HDMI and M.2 pins): length UNCONFIRMED |
  | CM5 IO Board PCB | 1.6 mm | RP-008099-DD-1, `CM5IO.kicad_pcb` `(general (thickness 1.6))` |
  | J8 + J1: IO Board top to the carrier's underside | 16.09 mm (J8's insulator 2.50 ± 0.20; ESQ body 13.59 ± 0.25) | Toby/Valcon THD-xx-R; Samtec ESQ print Table 1; bring-up check: B4 |
  | standoffs, IO Board to carrier | 16 mm: M2.5 male-female, metal, in the IO Board's four HAT holes; H5's, nylon female-female (Würth 970160155), on its H7; the R66 support, the same nylon part, bearing on its PCB (§3) | HAT+ ch.7; the order |
  | the carrier | 1.6 mm (PCBWay's build: 1.61 finished, ±10 %) | §7 |
  | PGA2350 on its HTSW headers, on the carrier's top | module underside 2.54 mm above the carrier; post tips 8.38 mm above it | Samtec F-226 |
  | **Total**, IO Board underside to the carrier's top | 1.6 + 16 + 1.6 = **19.2 mm** (19.3 at the socket's 16.1); **27.6 mm** to the PGA2350's post tips | the rows above. **The SMA jacks (R76)** stand 9.56 mm above the carrier, with 3.94 mm tails (the maker's drawing), but what counts is the cable on them: a straight plug, 17.9 mm long with its crimp sleeve (Cinch 142-0403-011's drawing, .706 in), then RG-316, whose bend radius Cinch's guide does not give (15.2 mm for Crystek's double-shielded RG316DS; the alternative cable's RG58 needs 24.9 mm). The box must leave that room over the jacks. Floor standoffs and MC headers are not tallied either (their heights were not opened) |

  Beside the carrier, not under it: the CM5, its footprint at Pi frame x 179.9–220.1,
  y 65.9–121.1 (RP-008099-DD-1, `Module1`),
  mounted 4.94 mm high on the 1.5 mm-stack connector (CM5-DS §4.1.1: "4.94 mm or 7.44 mm,
  depending on the chosen stacking height"; the 1.5 mm part, Amphenol 10164227-1001A1RLF, is
  the one whose model ships in RP-008099-DD-1's `CM5IO.3dshapes`, so it is ASSUMED fitted),
  under its cooler (Raspberry Pi's CM5 Cooler is "approximately 41 mm × 56 mm × 12.7 mm",
  Raspberry Pi documentation, Compute Module hardware, "CM5 Cooler"). The M.2 SSD lies flat
  in J4 at Pi frame x ≈ 236–259. Both are clear of the carrier, which ends at x 165.

  The R55 stack (PIM699 1.6 + 7 mm under a 1.4 mm Pi 5) totalled 27.6 mm to the carrier's
  top; this one is 19.2 mm, because the storage is on the IO Board, not under it.
- **The back box's plan footprint.** Carrier x 76–165 × y 70–205.5 (R84); IO Board x 100–260 ×
  y 66–156; the IO Board's power button SW1 sticks out to y 63 (its footprint, Pi frame), and
  its RJ45, USB 3 and USB-C bodies to y 157.8. Together: **x 76–260 × y 63–205.5, about
  184 × 142.5 mm**, with the box's wall on the left at x 76 below y 149 (the fibre ports, §8), before plugs, cables and their bend radii: the carrier's left-edge and
  bottom-edge plugs (−x, +y), the IO Board's USB-C and RJ45 (+y, at Pi x 208 and 174). The
  R55 stack was about 109 × 96.5 mm. The back box is a CadQuery model not yet written (design
  spec §12), so this is an input to it, not a rework.
- **Which IO Board connectors are in service.**
  - **In service:** J11, the USB-C power input, 5 V at 5 A by USB PD (IO-DS §2.1: "You can
    power CM5IO with a standard Raspberry Pi 5 power supply"); U3, the RJ45, wired Ethernet,
    as on wl-sync's box (`deploy/README.md:546-549`, NTP at `:576`); J4, the M.2 socket, with
    the NVMe SSD; BT1, the CR2032 (`deploy/README.md:758`); J8, under the carrier.
  - **Unused:** both HDMI receptacles (the display is on the host, D11); both USB 3 ports;
    both MIPI FPC connectors, J5 and J16 (wl-sync uses none); the microSD slot, which stays
    empty (`deploy/README.md:543`); the PoE header J9; the fan header J14 (a fan only if the
    cooler fitted is an active one, §4 of `procurement-check.md`); the J2 and J3 jumper
    headers, none fitted.
  - **Covered by the carrier, so set before it goes on:** J6 (the CAM/DISP1 I²C jumpers, Pi
    frame 139.6–145.8 × 94.8–101.0, between J8 and the jack row) must be **open**
    (`firmware/README.md`, "Recorder configuration (CM5 on the CM5 IO Board)"); J2 (Pi frame 158–177 × 66–72),
    whose pins 1–2 are nRPIBOOT (IO-DS §5.1), is at the carrier's top-right edge: plan on
    lifting the carrier for a USB recovery boot; J5 and J16.
- **MIPI connectors: accepted (R55, carried over).** The carrier covers the IO Board's two
  MIPI FPC connectors, J5 and J16, as it covered the Pi 5's. The kiosk uses neither: the
  display is on the kiosk host (spec §6, D11), and wl-sync uses no MIPI on any of its boards.
  Fitting a flex there later means lifting the carrier.
- **The PGA2350 on headers (ruling R57).** The module cannot sit on the carrier: Pimoroni's
  drawing shows parts on its underside. It stands on four Samtec HTSW dual-row headers
  (HTSW-110-07-G-D on rows A–B and I–J, HTSW-106-07-G-D on columns 1–2 and 9–10 over rows
  C–H: 64 pins). Their 2.54 mm insulators hold the module's underside 2.54 mm above the
  carrier. The drawing gives no heights for the underside parts; a QFN and passives are
  normally ≤ 1 mm (ASSUMED), which leaves an underside margin of **≥ 1.54 mm** (2.54 − 1.0) to the carrier. **Measure one module before the order** (procurement-check
  B5). The 2.54 mm tails pass through U1's 1.02 mm holes and stand 0.94 mm below the
  1.6 mm carrier. U1 is mostly off the IO Board (x < 100); its right column (x 100.93) is
  over the IO Board, 1.46 mm in plan from J5 (above).
- **Tails over the IO Board's plugs (fix round 1, revised for R65; resolved by R84).** *Since
  ruling R84 the bottom row stands at y 194.7–205.5, 38 mm below the IO Board's bottom edge,
  so no carrier tail is over the HDMI receptacles. Kept as the record of the problem.* The bottom extension
  (y 156–168.5) overhangs the IO Board's bottom edge (y 156), as it overhung the Pi 5's. Under
  it now are the IO Board's two **full-size HDMI** receptacles (J22 at Pi x 123, J10 at
  x 148; IO-DS Figure 2, 23 mm and 48 mm from the left edge), not a power plug: the IO
  Board's USB-C power input is at Pi x 208, outside the carrier.
  - **Plan view.** J10's eight pins run x 99–125.67 at y 160, past HDMI0's mouth (x 114.6–131.5).
    J11's two, at x 135 and 140.08, y 158, are at HDMI1's left edge (x 139.6). J9's three, at
    x 150–157.62, y 160, are past HDMI1's mouth.
  - **The tails.** The headers' solder pins are 3.5 mm long (Phoenix, `phoenix-1757019.pdf`,
    "solder pin [P]: 3.5 mm", MSTB 2,5; the same ASSUMED for MC 1,5). Through 1.6 mm, a tail
    stands 1.9 mm below the carrier: its tip is 16.1 − 1.9 ≈ **14.2 mm above the IO Board**.
  - **The plugs.** Full-size HDMI plugs are larger than the micro-HDMI the Pi 5 took. No size
    for the receptacle or a plug's overmold was opened (the EDAC 690-019-298-412 drawing that
    RP-008099-DD-1 links served HTML), so the clearance is **UNCONFIRMED**.
  - **No plug is there in service:** HDMI is unused (D11). It matters only on the bench.
    **Check at first fit** if a bench HDMI cable is used.

## 3. The outline

x 76–165, y 70–205.5 (89 × 135.5 mm), in the Pi frame. This is the HAT+'s 65 × 56.5,
extended 24 mm to the left, 30 mm up and 49 mm down. It never goes right: x = 165 is the HAT+'s
own right edge. R65 added 2 mm at the bottom, so the bottom-edge connectors could move down off
the IO Board's LEDs and HDMI1 (§2), with their mating faces still at the edge. **R84 (the
owner's decision, 2026-12-19) added 37 mm more**, the least whole-millimetre growth that lets
the three fibre ports stand on the left edge below J5 with the bottom row under them (§8);
before it the board was 89 × 98.5 (y 70–168.5).

The extension exists because the board's through-hole parts have to go somewhere:

- the PGA2350;
- two SMA jacks (four, BNCs until ruling R76, until R77 retired J6 and J7);
- five MC/MSTB headers;
- two USB-Cs (J14, the status port's, since R79);
- four fibre ports (R77, R84; the stop port with revision 2; §8).

None of them may sit over `COOLER_ZONE`, and none within 1 mm, in plan, of an IO Board part
(§2).

There are fourteen holes, all NPTH, and **no copper of any net on any layer within 3.5 mm of a hole's centre** (revision 2). A steel standoff or
washer lies there, and solder mask is no insulation: revision 1 had tracks under some of them and allowed a nylon screw instead. The hole's own footprint
(`wl-xarcade:MountingHole_2.7mm_M2.5_Clear3.5mm`) shuts the circle on all four layers, so no hole can lose it
(`test_every_screw_keeps_copper_off_its_hardware_on_every_layer`; on the routed board `test_no_copper_lies_under_a_screw`). Steel or nylon may be used at
every hole but H5 and H7, which stay nylon for the IO Board's sake (below). The holes:

- the four HAT holes, on the IO Board's own HAT holes (`test_the_pi_mounting_holes_are_on_the_pi_5_grid`);
- **H5 at (111, 79), which carries the jack row's left end**, on the IO Board's corner hole H7
  (below);
- H6 at (92.3, 194.5), the status port's post, which also holds J14 (J2 too until the final
  review gave J2 its own post, H13). Until R84 it was
  at (80, 164.5), the old bottom-left corner, where the reward port now stands. It is off the
  IO Board (x < 100, y > 156) and stands on a post from the back box's floor;
- **H14 at (92.3, 110.2), the stop port's post** (revision 2, §8), on a post from the back box's floor like H6;
- **H8 at (92.3, 149.48) and H9 at (93.0, 170.32), the reward and witness ports' posts** (R84,
  §8), on posts from the back box's floor like H6;
- **H10 at (109.5, 190.2), H11 at (136.76, 187.3), H12 at (159.26, 189.5) and H13 at
  (100.9, 192.7), the bottom row's posts** (R84, fix round 1 and the final review; §8), on
  posts from the back box's floor like H6;
- **H7 at (161.5, 91), the jack row's compression support** (ruling R66, below). It bears on
  bare IO Board PCB, not in a hole.

`test_every_post_needs_no_io_board_hole_it_does_not_have` checks that each post but H7 either
stands in an IO Board hole or keeps 1 mm (as a 5 mm across-flats standoff) off the IO Board;
`test_the_bnc_rows_compression_support_is_clear_on_both_boards` checks H7.

### H5: the jack row's support (ruling R65)

*The row was BNCs when R65 to R67 were decided. Ruling R76 made them SMA jacks on the same
centres; the text below says which figures changed.*

**The problem.** R55 put H5 at (161.5, 75.5), at the BNC row's right end, on a post from the
back box's floor. Over the IO Board that point is IO KiCad (140.5, 79.5), plain board: the IO
Board's eight holes (RP-008099-DD-1) are its four HAT holes and its corner mounts H1 (111, 148),
H7 (111, 79), H6 (232.5, 79) and H8 (232.5, 148), in the Pi frame. The whole top extension
(y 70–100) is over the IO Board, which starts at y 66.

**The options.**

1. *Off the IO Board's footprint.* Nothing under the top extension is off the IO Board. A post
   off it means growing the carrier about 15 mm up past the IO Board's top edge, with the BNC
   row moved there too to stay on it, over the IO Board's power button and FPC connectors.
2. *A standoff in an existing IO Board hole.* H7, the IO Board's top-left corner mount, is at
   Pi (111, 79), under the top extension. **Chosen.**
3. *From the back box or the BNC panel.* A post hung from the lid or panel, or a bracket.
   Neither exists yet (the back box is not drawn), and a second support set by the box, not by
   the IO Board, over-constrains the carrier: its height is already set by the HAT standoffs.

**Why H7.** The post is a 16 mm M2.5 standoff, the HAT standoffs' height. Ruling R67 makes it
nylon (so its hex cannot short J12's GND pad or anything else it touches): Würth 970160155,
polyamide, female-female, 5 mm across the flats (DigiKey: "HEX STANDOFF M2.5 POLYAMIDE 16MM",
Active, 2026-12-07; no nylon male-female part of 16 mm was confirmed: Würth's 971160155, the
WA-SPAIE stud, is listed at L 20 in its own table). A nylon M2.5 × 5 mm screw from above
(Essentra 50M025045P005, ruling R70) holds the carrier to it. Below it (ruling R68), the back box's floor standoff at the IO Board's H7 is a
nylon **male-female** standoff, Würth 971100155 (M2.5, 5 mm hex, 10 mm body, 8 mm stud;
DigiKey "HEX STANDOFF M2.5 POLYAMIDE 10MM", male-female, Active, 2026-12-07): its stud goes up
through H7 into H5's standoff and clamps the IO Board between the two, with no screw head
between the IO Board and the floor post. The 10 mm body is provisional: **the back box sets
the floor height** (the same family is Active at 8 and 15 mm). The 8 mm stud reaches 6.4 mm
into H5's standoff past the 1.6 mm IO Board, and the 5 mm top screw 3.4 mm past the 1.6 mm
carrier: 6.4 + 3.4 = 9.8 mm of a 16 mm body, so **the stud and the screw cannot meet inside
H5, whatever its thread depth** (6.2 mm between their tips). That depth was not read (Würth
refuses the datasheet download), so check at assembly that both engage. The load path is plug → jack → carrier → H5's standoff → the IO Board's
corner → the floor post. J12 is at x 121 (R67, below), and the row moved down (y 77 → 81.5) to
clear the IO Board's FPC connectors, power button and R8; the row is x 121–158.8 at a
12.6 mm pitch (13 mm before R67). The BNCs' courtyards, 11.1 mm across, were 1.5 mm apart, which
is all this section checked: see "The mating plugs", below.

**Is the row still supported against plug insertion force?** A vertical BNC is pushed down
and turned to mate, and the kiosk moves between cages with "quick-disconnect cabling" (spec D19).
Since ruling R76 the plugs on the board are SMA, threaded on once when the box is built, and
people plug into the box's BNC bulkheads, whose force the panel takes. The support stays. R55's
figure of merit, each jack's distance to its nearest support, a post or a J1 pin (J1 is soldered to the
carrier and mated over 48 mm on J8, between the two upper HAT standoffs):

| Jack | R55 (Pi 5) | R65 (IO Board) | R66/R67 (now) |
|---|---|---|---|
| J12, mass | 25.2 mm (J1) | 9.2 mm (H5's post) | 10.3 mm (H5's post) |
| J6, dose (retired, R77) | 25.2 mm (J1) | 20.7 mm (J1) | 20.7 mm (J1) |
| J7, witness (retired, R77) | 25.2 mm (J1) | 20.7 mm (J1) | 18.0 mm (the R66 support) |
| J8, barcode | 9.6 mm (old H5) | 20.8 mm (J1) | **9.9 mm** (the R66 support) |

Distance alone hid the problem (the review, fix round 1): under R65 alone the row's right end
was a true cantilever, J8 18.6 mm and J7 12.9 mm outside the line from H5 to the upper-right
HAT standoff (161.5, 103.5). With the R66 support they are 8.6 mm and 5.7 mm outside the line
from H5 to it. `test_every_bnc_is_near_a_support` holds every jack within 22 mm (J12 and J8
since R77).

### The compression support (ruling R66)

R65's fallback, "the back box adds a support at that corner", cannot be built: a floor post
there meets the IO Board (its J2 header is at Pi 158–177 × 66–72), and a lid bumper on the
carrier's corner would press on parts (R36, D5, J8). R66 puts the support between the boards.

- **Where:** H7, an NPTH at **(161.5, 91)**, the carrier's right edge below J8. Nothing above
  J8 or to its right can take it: the BNC's courtyard reached x 164.35 of the edge's 165, and
  above the row the IO Board has J2 and J16 (y ≤ 74) and R8.
- **The part:** the same nylon standoff as H5, Würth 970160155, 16 mm, female-female, a nylon
  M2.5 screw from above through the carrier. Its lower face rests on the IO Board's PCB and is
  fastened to nothing: it pushes and never pulls, so the carrier's height stays the HAT
  standoffs'.
- **Shims (rulings R69, R70).** The standoff is 16.0 mm and the socket stack 16.09 mm nominal (15.64–16.54)
  (§2), so at rest it may not touch. Shims go between it and the carrier's underside, inside
  the 7 mm copper-free circle, until a 0.05 mm feeler just fails to pass under its lower face,
  with no preload that lifts the carrier off its HAT standoffs (one 0.51 mm washer against a
  0.1 mm gap would bow the carrier on its four HAT holes). The fine step (R70) is 3M 5413
  polyimide tape, "Total Tape Thickness: 2.7 mils (.07mm)" (3M Technical Data, 5413; copy in
  the datasheets folder, `3m-5413-tds-tedpella.pdf`), cut as rings with a 2.7 mm hole and an
  OD of at most 6 mm and stacked: about 0.07 mm a ring. The coarse step is Essentra MFW020A,
  a nylon washer, 0.51 mm, OD 5.99 mm (DigiKey, Active); no nylon M2.5 washer near 0.25 mm
  was found. Both are insulators. Every washer or ring near J12 (there are none at H5) and
  these at the support have an OD ≤ 6.0 mm, ISO 7089's d2 for M2.5, the figure R67's J12
  clearance assumes.
- **On the carrier:** no part's courtyard and no copper within **3.5 mm** of the hole (Ø 7:
  the hex face's corners, 2.89 mm, below, and an M2.5 pan head, 5 mm, above), and a keepout
  rule area on F.Cu and B.Cu, "BNC row support (R66)", so no track, via or pour goes there
  either. The nearest pad is J8's shell leg, 5.8 mm from the hole's centre.
- **On the IO Board below:** no top-side part within 1 mm of the hex face's corners
  (RP-008099-DD-1): the nearest are its H5 and J8 header, 7.0 mm off. The face bears on
  **solder mask over live F.Cu traces**: within the hex's 2.89 mm corner circle, pcbnew finds
  HDMI0_HOTPLUG, HDMI0_SDA and HDMI0_SCL tracks and the F.Cu GND pour, with HDMI0_CEC within
  3.5 mm; no vias. Nylon on mask is harmless. **A conductive part (a metal standoff, washer
  or shim) must never be used there.**
- **Bring-up (step 2.7), rulings R66, R69 and R70:** shim the support first (above); then a dial
  indicator or feeler gauge at the carrier's top-right corner; a firm hand push on J8 (J7 is gone,
  R77) deflects it **≤ 0.2 mm**. That limit was set for a BNC's mating push. An SMA plug is threaded
  on, 0.57 N·m (the jack's datasheet) in the board's plane, so the push is the harsher check.

`test_the_bnc_rows_compression_support_is_clear_on_both_boards` holds all of it.

### J12 and H5's post (ruling R67)

Measured from J12's copper, not its drill. J12's GND shell pad (Ø 2.25 since ruling R76) at
(118.46, 78.96) keeps **3.16 mm** (1.78 mm with the BNC) from a 5.5 mm hex (3.18 mm to its corners: the part bought is 5 mm, 2.89 mm)
or an M2.5 washer (ISO 7089: d2 5.7–6.0 mm, so 3.0 mm), whichever reaches further, on H5 at
(111, 79). Before R67 (J12 at x 119.8) it was 0.58 mm.
`test_j12_clears_the_io_boards_h7` holds it at ≥ 1.5 mm. J12's nearest tail is 3.96 mm in plan
from H7's DIN965 courtyard in RP-008099-DD-1.

### The mating plugs (ruling R76)

**The fault.** The row was checked by its courtyards only. A BNC plug is 14.5 mm across (Pasternack
PE3067's datasheet: "0.571 in [14.5 mm]") and the jacks are 12.6 mm apart, so neighbouring plugs
overlap by 1.9 mm: at most every second jack could be used.

**The change.** The jacks are SMA, on the same centres and nets.

| At the 12.6 mm pitch | Figure | Source |
|---|---|---|
| SMA nut, 5/16 in hex | 7.94 mm across the flats, 9.17 mm across the corners | Cinch 142-0403-011's drawing, the plug on the first-choice cable, "HEX .312 REF"; Pasternack PE3W01634's, "5/16 HEX" |
| between two mated nuts, corner to corner | 3.43 mm | 12.6 − 9.17 |
| jack centre to a mated neighbour's nut corner | 8.02 mm | 12.6 − 9.17 / 2 |
| half the width of a 5/16 in wrench's head | about 7.9 mm (ASSUMED) | scaled from Fairview ST-SMA-516-BO5's drawing, which does not dimension it |
| the nearest part's courtyard to a jack's centre | 5.77 mm (R33 to J7), against the nut's 4.58 mm radius | `carrier.kicad_pcb` |

A wrench only just passes a mated neighbour, so fit the cables in order along the row, and come
in from the board's front or back. Every part within the wrench's reach is lower than the top of
the jack's flange, 1.66 mm, and the nut never goes below that. The two exceptions are the screw
heads on H5 and H7: 5 mm heads, 7.8 mm from J12's centre and 7.4 mm from J8's, so 3.2 mm and
2.8 mm clear of the nuts' corners, but inside a wrench's reach. Keep the wrench off them.
**The test leaves those two screw heads out of its wrench check**, so it passing says nothing
about them. For the rest,
`test_a_plug_mates_on_every_jack_with_its_neighbours_mated` holds all of this, and
`test_the_plug_check_fails_for_the_bnc_row_it_replaced` shows that it fails for the old row.

## 4. Where things are

| Edge or area | Parts |
|---|---|
| Top edge (y 81.5) | the two SMA jacks, J12 mass at x 121 and J8 barcode at x 158.8 (`test_the_bncs_are_on_one_edge`; J6 and J7, at 133.6 and 146.2, retired with R77); their clamps above them, and H5's post at (111, 79) left of J12 |
| Bottom edge (pins at y 195–202, R84) | left to right: J14 status USB-C (x 86.2), J2 USB-C (x 99.06; 12.86 mm apart, USB Type-C r2.0 Figure 3-79's 12.85 mm), J10 front module (M12), J11 camera, J9 photodiode; above them their posts H6, H13, H10, H11, H12 (§8) (`test_bottom_row_plugs_mate_side_by_side`) (`test_the_front_module_connector_and_usb_c_are_on_the_opposite_edge`, `test_the_status_usb_c_is_on_the_bottom_edge_beside_j2`) |
| Left edge (mating faces to −x) | U22, the stop port, with its post H14; J4 12 V in; J5 light; below J5, the three fibre ports U16 (reward Tx), U17 (witness Rx), U18 (status Rx), noses through the box wall (§8) |
| Right of the stop port (x 89–107, y 99–118) | H14; above it Q5 at the cathode pin, R73, R74, U21 and C41; below it R72 at the anode pins, C39, C40; right of them U19 (CP2105, turned a quarter) at (101.5, 114.4) with C34, C36 to C38, R63, R75 and R76 |
| Right of the other ports (x 89–100) | their posts H8, H9, H6; the reward LED's switch Q4 at the cathode, its resistor R60 at the anode, R32, C29, C30; the receivers' 100 nF C31, C32 |
| Between the witness and the status port | U23, the status line's buffer, with R62 and C42; R61 (the witness receiver's pull-up) above the witness port's lead holes |
| Between the ports and the bottom row | U20 (the status USB-C's TPD2E2U06) at (79.65, 199.2, 270), between J14 and the left edge; D16 right of J14 and F3 above H6; U15, the `+5V_FIB` regulator, at (110, 163) in its copper room with C27 and C28; TP2 beside C28 |
| Top left | U1 PGA2350 (rot 90: columns 1–2, the code bus, face down toward J1; rows G–I, columns 9–10, the SPI pads, face up and right); under it one row with the code bus's 33 Ω resistors, then R68 and C35 (RUN) at the left edge |
| Between U1 and the jacks | J3 SWD, U13 ADS131M02 and X1, the reward buffers U4–U7, TP1, TP3, TP4 |
| Left extension | the 12 V entry (F1, D1, C1), U3, the light FETs |
| Over the IO Board's HAT area (SMD only) | SW1 (BOOTSEL), SW2 (RUN) |
| Above the bottom row, off the IO Board (R84) | the photodiode front end (U8, U9, RV1, TP5; **R42 beside U9**, 1.95 mm on copper from its pin 3), the lick buffer U10, the camera opto U11 and U12 |
| Fiducials (R130) | FID1 (105.0, 72.2), FID2 (162.6, 161.0), FID3 (78.5, 164.68): 1 mm dots with 2 mm of mask opening, board-only |

**U14 and the Kelvin pair** are off the board. How they were placed and routed is in this document's history (until `e5b550f`), and rulings R74 to R74b.

**The labels.** The 12 V and light terminals are look-alike blocks and the four fibre ports are look-alike grey housings, so a hidden or doubtful label is a
wrong-plug risk. Each label is clear by 0.2 mm of every part, pad, mask opening, hole and other silk, and clearly nearest to its own connector
(`test_every_connector_label_can_be_read_on_the_assembled_board`). The ports read **STOP**, **REWARD**, **READY LIGHT** and **STATUS**; the two USB-Cs **PUMP** (J14)
and **USB** (J2); the buttons **BOOTSEL** and **RUN**. A key in clear board gives the board's name, "REV 2", and the pins of the 12 V, light, front (its unused ones too), camera and
photodiode terminals and the SWD header by number (`test_the_pin_key_is_readable_and_says_what_the_netlist_says`).

**The parts' names.** 99 of the 165 names stand on the silkscreen, 0.8 mm high, each clear of everything and nearer to its own part than to any other;
`hardware/gen/fit_refs.py` finds the places on the routed board and writes `ref_silk.json`. The rest would have to stand on another part or be read as
its neighbor's: they are only on the assembly drawings, `fab/carrier-assembly-top.pdf` and `fab/carrier-assembly-bottom.pdf`, which name every part. The route files
are stamped with the placement less its labels and names (`route_carrier.without_silk_text`), so moving one makes no route stale.



Every clamp is within 10 mm of its connector pin:
`test_every_esd_part_and_bat54s_is_within_10_mm_of_its_connector_pin` covers every clamp.
The ESD321s have pad 1 on GND, which is the ID-band pin in SLVSEN8C Table 4-2
(`test_the_esd321_pad_1_is_gnd`).

## 5. Routing rules

### Stackup and planes

- **4 layers:** F.Cu signal, In1.Cu a solid GND plane, In2.Cu power (+3V3, with a +12V pour at the 12 V entry and the light), B.Cu signal. GND is poured on both
  outer layers in the free areas and stitched to In1 at ≤ 10 mm intervals along every edge, and around every connector. (EMC VS-001 asks for ≤ 48 mm; the connectors want more.)
- **Do not split GND.** There is one GND: the camera side is not a ground domain, it is a floating input (below).
- **No track on an inner layer.** Revision 1 let four nets cross the code bus on In2 (rulings R74, R74a, R74b), for the scale's converter U14. With U14 gone
  nothing needs it: `route_carrier.IN2_NETS` is empty, and the judge finds no track on In1 or In2 (`test_nothing_is_routed_on_in1_and_only_the_r74_nets_on_in2`). The
  measures behind R74a's three conditions still run, on the empty list and on planted faults.
- **Every +12V via and drilled pad** is reached from D1 through copper at least 0.5 mm wide, and every +3V3 one from U3 (R74b's measure, `feed_wide`).

### The camera barrier (rulings R26, R50) — DRC

- CAM_IN_P, CAM_IN_N and CAM_LED_A keep **2.5 mm** from every other net (rule
  `camera_barrier`). That is about ten times the spark gap, so a common-mode strike fires
  at a gap, not along the board.
- No GND pour, plane or track may enter that clearance. Draw a rule area on all four
  layers over the LED side: J11, R47, R48, D11, D12 and U11's pins 1–2. Keep In1 and In2
  out from under it, so the isolation is not through 0.2 mm of prepreg.
- **Spark gaps SG1 (CAM_IN_P) and SG2 (CAM_IN_N).** Each is two copper points 0.20 mm apart,
  mask open, no paste. Pad 1 faces J11 and pad 2 is GND.
  - **Each point has a neck (ruling R59).** A 0.5 mm copper neck runs along the gap's axis
    from each triangle to 3.2 mm from the gap's centre, inside the footprint and part of
    the same pad. **Join tracks only at the neck ends**, never on the triangles: a track
    there is ≥ 2.95 mm from the other tip (for tracks up to 0.5 mm wide).
  - SG1 sits left of J11 pin 1 and SG2 right of pin 2, with D11 (the differential clamp)
    between the pins. Each line pad's neck ends directly above its J11 pin (x 135 and
    140.08, y 154.5): route the line as a straight stub down to the pin, with no via.
  - Each GND pad's neck points outward, away from J11 and D11 (x 128.6 and 146.48). Route a
    stub from 0.1 mm inside the neck end 1.5 mm outward, on the gap's axis, to a GND via. SG2's via
    stands aside of the axis since revision 2, at (152.2, 194.4), 2.4 mm from `PD_K`'s copper (R141).
  - The rule `camera_spark_gap` relaxes the barrier only between two items of the *same* gap
    footprint (fix round 1). The necks are in the footprint, so the rule covers them
    against the other point. A track joining a neck is outside it and is held to 2.5 mm,
    which the neck's length provides.
    - Its first form (`A.memberOfFootprint('SG*') || B.memberOfFootprint('SG*')`) relaxed
      every pair with one end in a gap, and so hid D11 1.72 mm from SG1's GND tip.
    - Without the necks the narrowed rule made both gaps unroutable: a stub on a 1 mm point
      came 0.825 mm from the other point (R59).
  - `test_the_spark_gaps_route_as_floorplan_prescribes_without_a_barrier_violation` adds
    exactly these stubs and vias on a scratch copy of the board, then runs DRC. It requires
    no error and no dangling track.
  - They are board-only footprints: no symbol, no BOM line, no position-file line
    (`wl-xarcade:SparkGap_0.2mm`, generated by `gen_xarcade_footprints.py`).
  - **Why a footprint and not a net-tie construct:** a net tie joins two nets in copper, and
    this must not. A footprint with two pads on two nets lets the ratsnest and DRC see both
    connections, and keeps the gap as drawn.
  - `test_the_camera_has_a_spark_gap_from_each_line_to_gnd_at_j11` and
    `test_the_spark_gap_footprint_is_0_2_mm_tip_to_tip_mask_open_and_unpasted` check them.
  - **After routing:** check in the 3D viewer, or on the Gerbers, that the F.Mask opening
    spans both tips.



### The ADS131M02 MISO path (K11, ruling R31) — DRC

- The budget is ≤ 10 ns. On FR-4 (about 7 ps/mm on an inner layer, about 6 ps/mm on an outer
  one), that would allow about 1.4 m. The placement keeps U13's DOUT within 60 mm (Manhattan)
  of U1's GP32 pad I10 (`test_the_adcs_sit_near_the_mcus_spi_pads`).
- The rule `adc_miso_length` caps the routed ADC_MISO at **150 mm** (< 1.1 ns): a tenfold
  margin that still allows any reasonable route.
- Route ADC_MISO from I10 to U13 pin 15, with no stub longer than 10 mm.
- SCLK, MOSI and the chip selects go with it, over unbroken In1.

### ADC_CLK — DRC

- X1 sits within 8 mm of U13's CLKIN (`test_the_adc_clock_is_beside_clkin`). The rule
  `adc_clk_length` caps it at 15 mm.
- Route it on F.Cu over In1, with no via, away from MASS_AINP/N. Its 50 Ω source is
  unterminated (SNAS843D Fig. 8-1), so short is the termination.

### The code bus and the recorder header

- Run R1–R17 (33 Ω, at the MCU end) to J1 pins as a bus on F.Cu or B.Cu over In1, with
  GND on the header's GND pins 6, 9, 14, 20, 25, 30, 34 and 39 stitched to In1 at each pin.
- J1 is a through-hole socket on the bottom side. Its pads are on every layer, so tracks
  may leave on F.Cu.

### Photodiode (R49, K9)

- R40 (1 kΩ), R39 (Rf) and C10 (Cf) sit at U8's −IN (pin 4).
- Keep PD_INN to a few mm and guard it with GND on F.Cu, with no other net within 1 mm.
- Route PD_K from J9 pin 2, past D6, to R40 over unbroken In1.
- J9 pin 2 (PD_K) enters 39 mm from J10 pin 5 (LICK_RAW)
  (`test_pd_k_enters_far_from_lick_raw`, ≥ 10 mm). Keep the two routes apart. LICK_RAW is a
  cable conductor that shares the M12 with FM_5V.
- Keep PD_K and PD_INN away from the display's cable. The display is on the host, but its
  backlight PWM can still couple through the back box (K9).

### Clamps (R46)

- Every clamp's signal pad goes to its connector pin by the shortest track, before any other
  part.
- Its GND pad goes to GND through its own via, next to the pad. For the two SMA jacks (four
  until R77 retired J6 and J7), that via is beside the shell leg.
- The clamp sits between the connector and everything it protects. Do not route the
  protected line to the connector first and back to the clamp.

### USB (J2)

- USB_DP/USB_DM are a 90 Ω differential pair: full speed, so the length match is loose.
  Route them through U2's pins, then to U1's A6/A7. U2 sits at (96.6, 190.2, 90°), above the gap between H6's
  and H13's bare circles, on the way to U1, so neither line forks at J2.
- **Both USB pairs are laid first, each as a pair** (revision 2; revision 1's took two vias in one line and none in the other, and were 3.3 mm apart in length): 0.2 mm wide, 0.2 mm apart, at most 4 vias a line and 5 mm between the two
  lengths (`test_both_usb_pairs_are_routed_as_pairs`). §0 has the lengths.
- VBUS_HOST (ruling R75): J2's VBUS pads meet the clamp D14 (CDSOD323-T08LC) first, with no
  via, and D14's GND pad has its own via. Since the final review D14 sits above H13 at
  (101.6, 188.8); since revision 2 it stands right of H13 at (105.1, 192.9), its pad 1 toward J2's A9. The divider's top R21 (47 kΩ) sits beside D14, so
  the long run to U1's GPIO25 pad is VBUS_SENSE, behind both.
- Ground the shell pads to GND at the receptacle (the schematic ties SH to GND).
- **J14, the pump's status USB-C (R79, placed by R84):** USB_STAT_DP/USB_STAT_DM run J14 → U20 (the TPD2E2U06, between J14 and the left edge) → U19's D+/D− (pins 3, 4),
  a full-speed pair like J2's. Its VBUS pads feed `+5V_USB` since revision 2: D16 (clamp) first, then F3. Its Rd pair (R66, R67) sits at its CC pins.

### Power

- **Every supply and every light's loop is ≥ 0.5 mm wide** (rule `power_width`), but for what a pin itself is narrower than.
- **The 12 V entry is laid before the signals and 1 mm wide**: J4 → F1 → D1 → C1 → J5, and the PC's 5 V from J14 → D16 → F3 with it (`route_carrier.supplies`). A dead short there can draw
  8 A for 0.2 s before the fuse opens (F1, F3). After the search
  each supply also gets a pour of its own over its tracks on the outer layers (`route_carrier.swell_zones`), which fills what room its neighbors leave, so that no neck stays
  that need not. §9 has what that gives.
- +5V comes from the recorder header's pins 2 and 4. Feed both. On the CM5 IO Board they are
  its USB-C input's VBUS, unswitched (RP-008099-DD-1's netlist: J11 VBUS, J8 pins 2 and 4 and
  the CM5's 5 V pins on one net, `/+5v`).
- **0603 pads have thermal reliefs** in every pour (rule `relief_0603`), so that a small part neither stands up in the oven nor stays cold on one side. Bigger parts' pads are joined solid,
  for their current and heat.

### PCBWay — DRC

- Copper must be ≥ 0.3 mm from the board edge (rule `pcbway_edge`).
- PCBWay's four-layer minimums are 0.09 mm track and space and a 0.15 mm drill (kicad-happy
  `pcbway` skill). The board default of 0.2 mm clearance is used everywhere except two stock
  footprints:
  - U2's and U20's SOT-553 (0.125 mm, rule `sot553_pitch`);
  - J2's and J14's shell pads to their locating holes (0.19 mm, rule `usb4105_shell`).

## 6. After routing

1. DRC: `kicad-cli pcb drc --severity-all --schematic-parity hardware/carrier/routed/carrier.kicad_pcb`.
   It must report 0 errors and 0 unconnected items. The routed board is
   `hardware/carrier/routed/carrier.kicad_pcb`, built by `hardware/gen/route_carrier.py`; the
   placement, `hardware/carrier/carrier.kicad_pcb`, stays unrouted.
2. Re-run the EMC analysis and disposition it in review.md §9 (done 2026-12-12).
3. Run the fab outputs: `hardware/gen/export_fab.py` (Gerbers, drill, position file and the
   PCBWay BOM, into `hardware/carrier/fab/`).
4. Run `.venv/bin/pytest -q`. `test_the_board_file_is_what_the_generator_writes_today`
   skips itself once the board has tracks, because a routed board is no longer the
   generator's. Every other placement test reads the routed file just as well. Do not run
   the generator on a routed board: it refuses unless `--force` is given.
5. **Re-check the spark gaps on the routed board** (rulings R50, R59). The stub-route test,
   `test_the_spark_gaps_route_as_floorplan_prescribes_without_a_barrier_violation`, adds trial
   stubs to the placed board and counts DRC errors and `track_dangling` among them; it does
   not count `via_dangling` (a deferred Task 13 minor). On the routed board, where the real
   stubs, the GND vias and the GND pour now exist, run the DRC of step 1 and check SG1's and
   SG2's line and GND stubs: no error, no `track_dangling`, and **no `via_dangling`** on either
   GND via, so each via really lands in the pour. A via the pour does not reach leaves that
   gap's GND point floating, and the gap fires nowhere.
6. **The VBUS_HOST strike question: decided (ruling R75, the user's decision).** It was a
   deferred Task 12 minor (ruling R46, `review.md` UC-002): R21, the 47 kΩ the strike was to
   meet, sat about 80 mm from J2. R75 takes both measures: the clamp D14
   (CDSOD323-T08LC) at J2, and R21 moved beside it (§5 USB). `review.md` UC-002 records the
   part and its figures.

## 7. Stackup (B6: PCBWay's published build, read 2026-12-07)

The board uses PCBWay's standard 1.6 mm four-layer build, from PCBWay's stackup page
(<https://www.pcbway.com/multi-layer-laminated-structure.html>, "4 Layers", entry 1: 1.6 mm,
finished outer 1 oz, inner 1 oz, inner residual copper 70 %):

| Layer | PCBWay | Board file now |
|---|---|---|
| F.Cu, B.Cu | 0.5 oz base (0.0175), "Plating to 1OZ": 0.035 | 0.035 |
| prepreg ×2 | 7628 RC46 %, DK 4.74: 0.1960, **0.1855 after lamination** | 0.1855, εr 4.74 |
| In1.Cu, In2.Cu | **1 oz, 0.0350** | 0.035 |
| core | DK 4.6, **1.0300** (1.1 with its copper) | 1.03, εr 4.74 (the file takes one εr: the prepreg's) |
| total | "after lamination 1.51mm"; "Finished PCB Thickness: 1.61mm", ±10 % | 1.541 copper + dielectric |

PCBWay publishes 112 four-layer builds and **none at 1.6 mm has ½ oz inner copper**, so the
earlier "½ oz inner" was wrong. Entries 2 and 3 (50 % and 30 % inner copper) differ only in
prepreg after lamination (0.1785, 0.1715). Entry 1 fits: In1 is a solid GND plane, and
PCBWay's rule for the 70 % structure is "> 60 %". **The board file has these figures** since
Task 13: `gen_carrier_pcb.py` `STACKUP`, held by `tests/test_stackup.py`
(`procurement-check.md` B6). Nothing here is impedance-controlled, so the only effect is the
board's nominal thickness. The order must say **inner copper 1 oz**; confirm the build on the
quote.

## 8. Fibre ports and the box wall (ruling R84)

**The stop port (revision 2)** stands apart from the other three, in the load cell's old place **above J4**: U22 (HFBR-1414TZ), pin column (84.89, 110.2), rot 180, its axis at **y 110.2**,
its housing face on the same edge, its post H14 at (92.3, 110.2), 7.41 mm away. Its nut (14.29 mm across the corners) and 3 mm round it for a finger end 1.35 mm above the plug in J4 and clear of U1
(`test_the_stop_ports_nut_turns_between_the_module_and_the_12_v_plug`). **The wall needs a fourth keyed cut-out at y 110.2**, 5.1 mm above the carrier's top surface, like the three below, with the rebate and
the wall's inner face carried up to it (y 103.4–117.0) and room for J4's and J5's plugs between; label it STOP. Its fibre goes to the pump.

**Where.** The other three HFBR ports (R77) stand on the **left edge, below J5**, with their housing
faces on the edge (`hfbr_housing_face_x()` = 8.89 mm from the pin column, at x 76.0) and their
threaded noses pointing out (−x) through the back box's wall. The owner chose this edge and
the outline growth on 2026-12-19 (R84). The brief preferred the top edge, but no edge of the
89 × 98.5 board could take them (see "Why not the top edge", below).

| Port | Part | Pin column (footprint origin) | Port axis, in plan | Its post |
|---|---|---|---|---|
| reward transmitter | U16, HFBR-1414TZ | (84.89, 156.03), rot 180 | y 156.03 | H8 (92.3, 149.48), 9.89 mm |
| witness receiver | U17, HFBR-2412TZ | (84.89, 173.32), rot 180 | y 173.32 | H9 (93.0, 170.32), 8.65 mm |
| status receiver | U18, HFBR-2412TZ | (84.89, 190.61), rot 180 | y 190.61 | H6 (92.3, 194.5), 8.37 mm |

- **Where the column starts.** The reward port's courtyard starts 0.15 mm (the board's
  courtyard gap) under J5's. The generator reads J5's courtyard from its footprint and
  position (`PORT_Y0`), so moving J5 moves the ports. The status port's courtyard ends 0.18 mm
  above J14's (and above J2's, until the final review moved J2 right of it).

- **The order, top to bottom: reward, witness, status.** The transmitter, the heaviest
  `+5V_FIB` load (up to 84 mA), is nearest the 12 V entry and the regulator. The status
  receiver is nearest its USB-C at the bottom-left. (Its USB chip stood there too; since revision 2 the CP2105 stands by the stop port, whose light it switches.) `test_the_ports_run_stop_reward_witness_status_from_the_top`.
- **The pitch** is 17.29 mm: the C&K 472706201 nut's 14.29 mm across its corners
  (`[ck_472706201]`) plus 3 mm, so a nut turns past its tightened neighbour with a finger
  between them (`test_the_st_ports_are_spaced_for_the_nut_and_a_finger`).
- **The faces.** `test_the_st_ports_share_one_edge_with_their_housing_faces_flush` carries
  each face's two ends through its footprint's position and rotation. They lie on x 76.0
  within 0.2 mm, and each nose points along −x, the left edge's outward normal. It also checks
  that the CM5 IO Board and all its parts lie on the board's side of that line (the IO Board
  starts at x 100). A negative control turns a port a quarter turn and sets one 0.5 mm in, and
  both fail.

**The wall the box must provide** (carrier-fibre spec §4; R76's "buy nothing until the box is
known" carries over):

- **Its inner face is the plane x = 76.0**, the carrier's left edge, at least from y 149.2 to
  y 197.5 (the ports' bodies, 12.7 mm wide, ±6.35 about each axis) and from the carrier's top
  surface up past the housings (10.2 mm). Each housing seats on it.
- **Three keyed cut-outs** (Broadcom's ST panel cut-out: Ø 9.80 mm with flats 8.0 mm apart).
  Their centres, in the carrier's frame: **y 156.03, 173.32 and 190.61**, each **5.1 mm above
  the carrier's top surface** (`[hfbr_st_port].port_axis_height_mm`, half the 10.2 mm
  housing).
  **The flats are horizontal**, parallel to the carrier: each cut-out spans ±4.0 mm in height
  about its centre, from 1.1 mm to 9.1 mm above the carrier's top surface, and ±4.9 mm along
  the wall. **The web below each cut-out**, down to the rebate (below), is about **1.0 mm**:
  from the cut-out's lower flat, 1.1 mm above the board's top surface, to the rebate's top,
  about 0.1 mm above it. Turned the other way (flats vertical), the round edge would come
  down to 5.1 − 4.9 = 0.2 mm above the board and leave about 0.1 mm of wall over the rebate. In height the carrier is set by the HAT stack: its underside 16.09 mm above the IO
  Board's top (§2). The ports' corner is off the IO Board, so the posts under H6 and H8–H13
  must be cut to that same height from the box floor, and the cut-outs' height follows from
  them.
- **A rebate where the board meets the wall.** The housings' faces are on the board's edge
  (x 76.0), so without one the board's edge, from its top surface down to its solder side,
  could bear on the wall before a housing does. The contract's R-L96 requires each housing to seat on the wall
  "at every tolerance corner". The wall's inner face therefore carries a rebate across the
  ports' run (y 149.2–197.5). It is **≥ 1.8 mm high**, covering the board's 1.61 mm finished
  thickness at +10 % (§7), set level with the board from just above its top surface to below
  its underside. It is **≥ 0.6 mm deep** into the wall, covering the outline's ±0.2 mm and the
  housing's float on its leads before soldering (about ±0.3 mm). Only the housings then bear on
  the wall. The housing's lowest 0.1 mm or so is over the rebate; the remaining 10 mm of its
  face seats. The wall stays ≤ 2.81 mm at the cut-outs; the rebate only thins it below them.
- **Solder the ports against a straight edge.** At assembly, each of U16–U18 is soldered with
  its housing face pressed against a straight-edge fixture laid along x 76.0, the board's left
  edge. That way the three faces are in one plane, flush with the edge, and lead float does
  not set one port back from the wall. This is in PCBWay's notes (`procurement-check.md` §6).
- **Wall thickness ≤ 2.81 mm** at the cut-outs, with the C&K 472706201 nut and no washer
  (5.1 mm of thread less the nut's 2.29 mm: `[ck_472706201].max_wall_mm`). With a washer the
  limit is 5.1 mm for wall + nut + washer (AV02-3593EN; contract §12).
- **Label each cut-out on the box** as the board labels its port: STOP, REWARD, READY LIGHT, STATUS. A transmitter on a receiver's fibre, or the reverse,
  fails dark: no command, and the witness reads a fault.
- **The rest of the left edge.** The stop port (above), J4 and J5 (y 118–149.0) face the same plane. Their plugs
  pass through the wall in cut-outs, or the wall steps out above y 149. That is the box's
  choice; only the ports need the wall on the edge.
- **The bottom wall.** The bottom row's mating faces are at y 205.5, 37 mm lower than before
  R84. J14 (status USB) and J2 (bridge USB) both go to the kiosk PC.

**Supports.** A port takes a nut's torque at assembly and a plug's push and twist in service.
The ports' corner of the board is off the IO Board, so each port has its own M2.5 post to the
box floor, within 10 mm of its pin column (`test_every_st_port_is_near_a_support`, ≤ 10 mm, as
`test_every_bnc_is_near_a_support` counts supports). Each post stands just right of its port's
courtyard, and all keep 4.1 mm or more off the IO Board
(`test_every_post_needs_no_io_board_hole_it_does_not_have`):
- H8, 6.55 mm above the reward port's axis (9.89 mm), leaving Q4 and R60 the space at U16's
  cathode and anode pins;
- H9, 3 mm above the witness port's axis (8.65 mm);
- H6, 3.89 mm below the status port's axis (8.37 mm), which also puts it 9.98 mm from J14
  (9.51 mm, and 9.63 mm from J2, until the final review moved both receptacles).

**The bottom row's posts** (R84, fix round 1). The move took the bottom row 37 mm down, off the
IO Board, 15–47 mm from any support. A plug is pushed in and pulled out there by hand, so each
of J14, J2, J10, J11 and J9 has an M2.5 post within 10 mm, counted as the port test counts
(`test_every_bottom_row_connector_is_near_a_support`). All of them are off the IO Board, on
the box floor like H6, and clear of every courtyard:

| Connector | Its post | Distance |
|---|---|---|
| J14 (86.2, 202.4) | H6 (92.3, 194.5) | 9.98 mm |
| J2 (99.06, 202.4) | H13 (100.9, 192.7) | 9.87 mm |
| J10 (107.76, 197) | H10 (109.5, 190.2) | 7.02 mm |
| J11 (141.76, 195) | H11 (136.76, 187.3), left of R47, above SG1 | 9.18 mm |
| J9 (154.26, 197) | H12 (159.26, 189.5), above D6 and D7 | 9.01 mm |

**The USB-C pitch** (the final review). J14 and J2 stood 10.8 mm apart, and two plugs need
12.85 mm (USB Type-C r2.0 §3.10.2, Figure 3-79, p.136; the overmold is up to 12.35 mm wide,
Figure 3-3 cont., p.47). Their plugs overlapped by 1.55 mm though the courtyards were 0.16 mm
apart. J14 moved 0.8 mm left (U20 0.55 mm with it, R66 into the corner beside it), as far as
H6's 10 mm and its pads' nearer-the-bottom-edge rule allow; J2, J10, J11 and J9 moved
1.26 mm right with every part that moves with them, leaving J9's courtyard 0.02 mm inside the
right edge. One post can then no longer hold both USB-Cs (H6 reaches at most 12.26 mm of
pitch), so J2 has H13. U2, D14 and R21 moved to make its room, R19 and R20 moved 1.6 mm
right in their row so that J2's USB label (now 0.8 mm) has the row's left end, and the STATUS
label went to 0.8 mm at the corner's edge. With a plug in every
bottom-row connector, no two plug bodies overlap along the edge
(`test_bottom_row_plugs_mate_side_by_side`, with the terminal plugs' bodies from their own
data sheets).

The bottom row first moved 1 mm further right to clear H6's square above J14 and J2, with every part
that moves with it (U2, D14, R21, D11, SG1, SG2, U8–U12 and their labels). Two other spots
were checked and are not used. (130, 185) is free but 14.5 mm from J11. (160, 185) overlaps
R40 and is 13.9 mm from J9. An NPTH has no copper, so the placer's 2.5 mm camera barrier
(R50) does not apply to the holes; H11 stands 0.27 mm from R47 and 0.45 mm from SG1.

**The receivers' bypass.** Each 100 nF (C31, C32) sits right of its port, 5.4 mm from VCC
(pin 2) and 5.7 mm from COMMON (pin 3)
(`test_each_receivers_bypass_capacitor_is_within_10_mm_of_its_vcc_pin`, ≤ 10 mm). The
contract's limit is 20 mm of lead, which Task 7 checks on the tracks.

**The transmitter's parts.** The switched loop, C30 → R60 → U16 → Q4 → GND, is kept small.
- **Q4** (AO3400A) is fixed at (91.4, 154.35), rot 180, just right of the port's courtyard, its
  drain (pin 3) facing U16's cathode (pin 3).
- **R60**, the 43 Ω 2512, is fixed below Q4 at (93.6, 158.55), rot 180. Its `FIB_LED_A` pad
  faces the anode pins. C29 (10 µF) and C30 (100 nF) are at its `+5V_FIB` end.
- **R32** (4.7 kΩ since revision 2) is fixed near Q4's gate, 3 mm from R60's `+5V_FIB` pad (moisture, §0). The gate net `DOSE_5V` comes from U4, which stays
by the MCU at (128, 89), so that run is about 70 mm in a straight line: a buffered 5 V logic line held low by R32 at the gate.

**The regulator (R82).** U15 sits at (110, 163), off the IO Board and far from
the mass input's converter (U13, X1:
`test_the_regulator_has_its_copper_and_is_clear_of_the_scale_adcs`, ≥ 20 mm).
- **Its copper room.** A 10 × 10 mm square about it holds only U15 and its two 10 µF
  capacitors, C27 (IN, +12V) and C28 (OUT). R82's 72.8 °C/W is TI's JEDEC high-K figure: the
  thermal pad soldered to GND copper with vias into a buried plane.
- **The thermal pad's copper, as routed.** There are **no vias in the exposed pad.** The rule
  `via_clear_of_smd_pads` keeps every via 0.2 mm off an SMD pad, the exposed pad included, and
  it has no exception. The pad (1.0 × 1.6 mm) is joined to the **F.Cu GND pour** that covers
  the room, and that pour reaches In1, the solid GND plane, through **10 GND vias 1.3–2.3 mm
  from the pad's centre** (0.5–1.45 mm from its edge), set by `special()` around U15. That is
  less than the JEDEC board's vias in the pad, so the real θJA is higher than 72.8 °C/W. R82
  records the estimate (+10 to 20 °C/W, TJ about 130–140 °C at the worst case) and bench
  step 4a's case-rise limit checks it.
- **Its feeds.** +12V comes down from the 12 V entry (F1, D1 at y 118–127, ≥ 0.5 mm wide,
  rule `power_width`). `+5V_FIB` runs to R60 and to the two receivers' VCC pins.

**The status path.** U18's DATA has R62 (1.5 kΩ) beside it and goes to U23, 8 mm away between the two ports; U23 drives `STATUS_RXD`'s long run up to U19 (CP2105), so
the run carries a chip's output and not a receiver's open collector. U19's capacitors each have their own short track to its pin
(`test_each_cp2105_capacitor_has_its_own_short_track_to_its_pin`). U20 clamps D+/D− from the strip between J14 and the left edge, and J14 sits at the left of J2 in the bottom row.

### Why not the top edge

The brief preferred the top edge, where J6 and J7 stood. Three ports need 2 × 17.29 + 13.7 =
48.3 mm of one edge.

- **On the top edge,** H5's post (111, 79) and the IO Board's R8 (153.2–155.2 × 75.2–76.2,
  under the ports' second pin column, which keeps 1 mm in plan: §2) leave port centres only in
  x 120.95–147.88. That is 26.9 mm, against 34.6 mm needed at this pitch, and 27.4 mm even with
  the bodies touching.
- **The kept jacks J12 and J8** stay in that band (`test_the_bncs_are_on_one_edge`, R67, the
  R66 support), and the R76 wrench check keeps tall parts 7.9 mm from their centres.
- **No wall can stand at y 70:** the IO Board's top edge (y 66) and its power button (to y 63)
  are beyond it.
- **The right edge** is over the IO Board along its whole length.
- **On the 98.5 mm board,** the left and bottom edges gave about 151 mm of usable edge. Their
  connectors and the ports need 179 mm.

## 9. The supplies, computed (check E)

`hardware/gen/power_mesh.py` computes the copper of the routed board from the limits in `hardware/power_limits.toml`: least copper thickness, 66 °C round the board,
every load at once. `tests/test_power_mesh.py` holds it, checks two tracks by hand and finds a neck cut into a plane.

| Load, from the lowest input | Least it needs | It gets |
|---|---|---|
| The light (J5), 12 V | 10.2 V [call] | 10.42 V |
| U15, the fibre ports' regulator | 5.66 V | 10.42 V |
| U1 (the Pico's module), 5 V | 3.7 V | 4.74 V |
| U3, U4 | 3.55 V, 4.5 V | 4.74 V, 4.75 V |
| The fibre receivers | 4.75 V | 4.92 V |
| The reward port's LED (R60) | 4.045 V | 4.92 V |
| The stop port's LED, from the PC's USB at 4.4 V | 4.045 V | 4.24 V |
| U19 | 3.6 V | 3.90 V |
| Any `+3V3` part | | 3.25 V |

- **Heat, steady:** the warmest copper is 2.2 °C over the board round it (`+5V`); the limit is 20 °C. The parts' own 1.87 W warm the board by at most 21 °C more. U15 is the warmest
  part: 97 °C, or 130 °C if the air round it stands still; its limit is 150 °C.
- **A dead short** of `+12V` or before it: at most 211 °C anywhere, by a bound that is too high (U15's input pin, 8 A for 0.2 s); the limit is 260 °C. At U15's enable pin, where the same bound says
  352 °C, the heat computed in three dimensions gives 92 °C: the neck is 0.6 mm wide but so short that the pour beside it takes the heat. The same computation finds a planted neck of 0.2 mm, 3 mm long, at
  over 260 °C. The supply named in R131 gives 2 A at most, so 8 A would need a stronger one.
- **A dead short of `+5V`** (6.5 A for 0.1 s): at most 238 °C by the same bound, in a bottom track 0.44 mm wide at (115.1, 97.1). It is the place nearest to the 260 °C limit.
- **A lasting fault that F1 never opens** (1.0 A, just its trip current at 23 °C): the warmest copper is 87 °C, limit 170 °C. Nothing on the board ends it; the 12 V supply does, or a person. In a warm
  box F1 opens sooner: from about 0.4 A in 66 °C air.
- **F1 in normal use:** 170 mA (one tier of the light, and U15 with the reward light lit) against 265 mA that it holds at its own 82 °C in 66 °C air. With two tiers lit, which takes a FET
  that has failed shorted, 236 of 261 mA. **With all three, two failed FETs, 288 of 257 mA: it may open.** F3: 117 of 287 mA.
- **Not known:** how much current the recorder's 5 V and a USB port give into a short (`UNVERIFIED` in the file).
