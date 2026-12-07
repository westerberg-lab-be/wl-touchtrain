# Carrier floorplan and routing rules (plan Task 13)

`hardware/gen/gen_carrier_pcb.py` writes `carrier.kicad_pcb` (placement only) and
`carrier.kicad_dru` (the rules below that DRC can check). `tests/test_placement.py` reads the
board file back and holds every geometric claim here. A person routes the board (Step 3);
the rules in §5 are theirs to keep, and the ones marked **DRC** are also enforced by the
rules file.

Regenerating overwrites the board. The generator refuses to run over a board with tracks
unless `--force` is given.

## 1. Sources

Every Raspberry Pi dimension is from Raspberry Pi's own documents. The PDFs are kept,
git-ignored, in `.superpowers/sdd/2026-12-06-carrier-and-bridge/datasheets/`:

| Document | sha256 | Used for |
|---|---|---|
| Raspberry Pi 5 mechanical drawing (`rpi5-mechanical-drawing.pdf`) | `5dd680d6…68d7f2` | board 85 × 56; holes Ø2.7 at 3.5 from the edges on a 58 × 49 grid; header centre 29 mm right of the left hole line, on the top hole line; the two MIPI connectors (about 47–56 mm from the left edge, 39–52 mm from the top) |
| Raspberry Pi HAT+ Specification, build 2024-12-05 (`hat-plus-specification.pdf`) | `3a093225…54ca1e` | ch.7: the HAT+ is 65 × 56.5 and uses the Pi's holes; 16 mm spacers for the Active Cooler; "should not interfere with access to camera, display, and PCIe flex connectors" |
| Raspberry Pi GPIO pinout figure (`rpi-gpio-pinout-diagram-2.png`) | — | pin 1 at the end away from the USB and Ethernet jacks; odd pins on the row away from the board edge |
| Raspberry Pi Active Cooler product brief (`rpi-active-cooler-brief.pdf`) | `8cfa494a…2eed3` | 63.5 × 42.5 × 13.7 mm |
| KiCad 10's `template/RaspberryPi-HAT/RaspberryPi-HAT.kicad_pcb` | (installed with KiCad 10.0.5) | the socket as KiCad draws it on a HAT: `PinSocket_2x20_P2.54mm_Vertical` on **B.Cu** at (108.37, 48.77, −90) for a board whose corner is (100, 44) |
| Samtec ESQ catalog (`samtec-esq.pdf`) | `a2145f4f…55b8` | ESQ-120-23-G-D, lead style −23: body 13.59 mm |

## 2. The stack

**The carrier is a HAT+ above the Pi.** Its 2×20 socket J1 is on its **bottom** side and
takes the Pi's header.

- Neither the design spec (§6.1: "a Raspberry Pi 5 with NVMe storage, plus one custom
  carrier board") nor the plan states how the two stack. part-selection §11 does: J1 is "a
  2×20, 2.54 mm socket mating the Pi 5's header, e.g. Samtec ESQ-120-xx-G-D (elevated)".
  An elevated socket that mates the Pi's male header has to come down onto it from above.
  The brief asks for a board that fits a HAT+ footprint.
- Review K10 said the header "mounts under the Pi". That came from the Task 9 report, which
  left it to the mechanical choice. A board under the Pi cannot reach a header on the Pi's
  top side, so K10's premise does not hold. Its requirement does: pin 1 must meet the Pi's
  pin 1.
- **Is the footprint mirrored?** Not as drawn from above. A socket on the bottom side,
  looking down through the carrier, has pad n over the Pi's pin n. So J1 is KiCad's own
  footprint, *flipped* to B.Cu, exactly as KiCad's HAT template places it. Pin 1 is at
  (108.37, 104.77), the square pad, on the inner row at the microSD end. Pin 2 is at
  (108.37, 102.23). Pin 2k+1 is at x = 108.37 + 2.54k.
  `test_the_40_pin_socket_is_on_the_pi_header_grid_and_on_the_bottom_side` checks all 40
  pads. It also checks that a top-side copy at the same position would put pin 3 elsewhere.
  DRC's `lib_footprint_mismatch` check finds the flipped part identical to the library's.
- **Height.** ESQ-120-23-G-D is a 13.59 mm body. With the Pi header's plastic (about 2.5 mm,
  ASSUMED: not read from a drawing), the boards are about 16.1 mm apart. HAT+ ch.7 asks for
  16 mm spacers over the Active Cooler. **[call]** Confirm the lead style against the
  standoffs bought; `procurement-check.md` B5.
- **The Active Cooler** is 13.7 mm tall, which leaves about 2.3 mm under the carrier. No
  through-hole tail may enter its footprint. `COOLER_ZONE` is x 100–164, y 106–149. It was
  estimated from the cooler's holes on the Pi drawing, so it is approximate; the margin
  is the 2.3 mm. `test_no_through_hole_pad_is_over_the_active_cooler` checks it. Every
  bottom-side part is excluded, except J1
  (`test_only_the_socket_is_on_the_bottom_side`).
- **NVMe.** The spec's NVMe drive cannot be on an M.2 HAT on top of the Pi, because the
  carrier is there. It goes under the Pi (an "NVMe base" type board), on the Pi's PCIe FFC.
  That FFC connector is at the Pi's left edge, under the carrier's left extension. Fit the
  FFC before the carrier.
- **MIPI connectors.** The kiosk uses neither the Pi's camera nor its DSI connectors: the
  display is on the UM890 host (spec §6, D11). The carrier covers both, which HAT+ ch.7
  advises against. This is a deliberate deviation. Fitting a camera or DSI flex later means
  lifting the carrier.

## 3. The outline

x 76–165, y 70–166.5 (89 × 96.5 mm), in a frame with the Pi's top-left corner at (100, 100).
This is the HAT+'s 65 × 56.5, extended 24 mm to the left, 30 mm up and 10 mm down. It never
goes right: x = 165 is the HAT+'s own right edge, so nothing overhangs the Pi's USB and
Ethernet jacks.

The extension exists because the board's through-hole parts have to go somewhere:

- the PGA2350;
- four BNCs;
- six MC/MSTB headers;
- USB-C.

None of them may sit over the cooler.

There are six holes:

- the Pi's four (`test_the_pi_mounting_holes_are_on_the_pi_5_grid`);
- H5 at (161.5, 75.5), which carries the BNC row;
- H6 at (80, 162.5), which carries the bottom-left corner.

The extension's own standoffs need a support in the back box. The enclosure (generated in CadQuery,
per the spec) must provide two posts at H5 and H6, 16 mm above the Pi's mounting plane.

## 4. Where things are

| Edge or area | Parts |
|---|---|
| Top edge (y ≈ 77) | the four BNCs, left to right: J12 mass, J6 dose, J7 witness, J8 barcode (`test_the_bncs_are_on_one_edge`) |
| Bottom edge (pins at y 156–163) | J2 USB-C, J10 front module (M12), J11 camera, J9 photodiode (`test_the_front_module_connector_and_usb_c_are_on_the_opposite_edge`) |
| Left edge (mating faces to −x) | J13 load cell, J4 12 V in, J5 light |
| Top left | U1 PGA2350 (rot 90: columns 1–2, the code bus, face down toward J1; rows G–I, columns 9–10, the SPI pads, face up and right) |
| Between U1 and the BNCs | J3 SWD, U13 ADS131M02 and X1, the reward buffers U4–U7 |
| Left extension | U14 ADS1220 beside J13, the code-bus 33 Ω resistors under U1, the 12 V entry and U3, the light FETs |
| Over the Pi (SMD only) | SW1/SW2, the photodiode front end (U8, U9, RV1), the lick buffer U10, the camera opto U11 and U12 |

Every clamp is within 10 mm of its connector pin:
`test_every_esd_part_and_bat54s_is_within_10_mm_of_its_connector_pin` covers twelve parts.
The ESD321s have pad 1 on GND, which is the ID-band pin in SLVSEN8C Table 4-2
(`test_the_esd321_pad_1_is_gnd`).

## 5. Routing rules

### Stackup and planes

- **4 layers:** F.Cu signal, In1.Cu a solid GND plane, In2.Cu power (+3V3, with +5V and
  +12V as pours where they run), B.Cu signal. Pour GND on both outer layers in the free
  areas. Stitch them to In1 at ≤ 10 mm intervals along every edge, and around every
  connector. (EMC VS-001 asks for ≤ 48 mm; the connectors want more.)
- **Do not split GND.** There is one GND: the camera side is not a ground domain, it is a
  floating input (below).

### The camera barrier (rulings R26, R50) — DRC

- CAM_IN_P, CAM_IN_N and CAM_LED_A keep **2.5 mm** from every other net (rule
  `camera_barrier`). That is about ten times the spark gap, so a common-mode strike fires
  at a gap, not along the board.
- No GND pour, plane or track may enter that clearance. Draw a rule area on all four
  layers over the LED side: J11, R47, R48, D11, D12 and U11's pins 1–2. Keep In1 and In2
  out from under it, so the isolation is not through 0.2 mm of prepreg.
- **Spark gaps SG1 (CAM_IN_P) and SG2 (CAM_IN_N).** Each is two copper points 0.20 mm apart,
  mask open, no paste. Pad 1 faces J11 and pad 2 is GND.
  - Route each pad 1 straight to its J11 pin: a short stub, no via.
  - Route each pad 2 straight up to a GND via, at least 2.5 mm from J11's pads. The rule
    `camera_spark_gap` relaxes the barrier only inside the two footprints.
  - They are board-only footprints: no symbol, no BOM line, no position-file line
    (`wl-touchtrain:SparkGap_0.2mm`, generated by `gen_touchtrain_footprints.py`).
  - **Why a footprint and not a net-tie construct:** a net tie joins two nets in copper, and
    this must not. A footprint with two pads on two nets lets the ratsnest and DRC see both
    connections, and keeps the gap as drawn.
  - `test_the_camera_has_a_spark_gap_from_each_line_to_gnd_at_j11` and
    `test_the_spark_gap_footprint_is_0_2_mm_tip_to_tip_mask_open_and_unpasted` check them.
  - **After routing:** check in the 3D viewer, or on the Gerbers, that the F.Mask opening
    spans both tips.

### The Kelvin reference (K3)

- LC_REFP and LC_REFN are their own nets. NT1 (+3V3 to LC_REFP) and NT2 (GND to LC_REFN)
  sit on J13's EXC+ (pin 1) and EXC− (pin 2) pads
  (`test_the_reference_net_ties_sit_on_the_load_cell_connectors_excitation_pins`).
- Join each net tie's supply pad to its J13 pin with a stub and nothing else. Run LC_REFP
  and LC_REFN as a pair, on F.Cu over the In1 plane, to U14's REFP0 (pin 9) and REFN0
  (pin 8), with C22 at U14.
- Feed the bridge's +3V3 and GND to J13 pins 1–2 from the planes. The ADC then reads the
  excitation at the connector, not at the plane.

### The ADS131M02 MISO path (K11, ruling R31) — DRC

- The budget is ≤ 10 ns. On FR-4 (about 7 ps/mm on an inner layer, about 6 ps/mm on an outer
  one), that would allow about 1.4 m. The placement keeps U13's DOUT within 60 mm (Manhattan)
  of U1's GP32 pad I10 (`test_the_adcs_sit_near_the_mcus_spi_pads`).
- The rule `adc_miso_length` caps the routed ADC_MISO at **150 mm** (< 1.1 ns): a tenfold
  margin that still allows any reasonable route.
- Route ADC_MISO as one net from I10 to U13 pin 15, then U14 pin 15, with no stub longer
  than 10 mm.
- SCLK, MOSI and the chip selects go with it, over unbroken In1.

### ADC_CLK — DRC

- X1 sits within 8 mm of U13's CLKIN (`test_the_adc_clock_is_beside_clkin`). The rule
  `adc_clk_length` caps it at 15 mm.
- Route it on F.Cu over In1, with no via, away from MASS_AINP/N. Its 50 Ω source is
  unterminated (SNAS843D Fig. 8-1), so short is the termination.

### The code bus and the Pi header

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
- Its GND pad goes to GND through its own via, next to the pad. For the BNCs, that via is
  beside the shell pin.
- The clamp sits between the connector and everything it protects. Do not route the
  protected line to the connector first and back to the clamp.

### USB (J2)

- USB_DP/USB_DM are a 90 Ω differential pair: full speed, so the length match is loose.
  Route them through U2's pins, then to U1's A6/A7.
- Ground the shell pads to GND at the receptacle (the schematic ties SH to GND).

### Power

- +12V, VIN_12V_RAW, VIN_12V_FUSED, +5V and the three LIGHT sinks are ≥ 0.5 mm wide (rule
  `power_width`; up to 0.5 A).
- +5V comes from the Pi header's pins 2 and 4. Feed both.

### PCBWay — DRC

- Copper must be ≥ 0.3 mm from the board edge (rule `pcbway_edge`).
- PCBWay's four-layer minimums are 0.09 mm track and space and a 0.15 mm drill (kicad-happy
  `pcbway` skill). The board default of 0.2 mm clearance is used everywhere except two stock
  footprints:
  - U2's SOT-553 (0.125 mm, rule `sot553_pitch`);
  - J2's shell pads to their locating holes (0.19 mm, rule `usb4105_shell`).

## 6. After routing

1. DRC: `kicad-cli pcb drc --severity-all --schematic-parity hardware/carrier/carrier.kicad_pcb`.
   It must report 0 errors and 0 unconnected items.
2. Re-run the EMC analysis. See review.md §9 for the findings that wait on routing.
3. Run the fab outputs: `hardware/gen/export_fab.py` (Gerbers, drill, position file and the
   PCBWay BOM, into `hardware/carrier/fab/`).
4. Run `.venv/bin/pytest -q`. `test_the_board_file_is_what_the_generator_writes_today`
   skips itself once the board has tracks, because a routed board is no longer the
   generator's. Every other placement test reads the routed file just as well. Do not run
   the generator on a routed board: it refuses unless `--force` is given.

## 7. Stackup (ASSUMED)

The board uses PCBWay's standard 1.6 mm four-layer build: 1 oz outer, ½ oz inner, FR-4,
ENIG. Its layer figures in the generator are the usual ones for that build, not figures read
from PCBWay's page. Nothing here is impedance-controlled, so the only effect is the board's
nominal thickness. Confirm the build on the quote.
