# Carrier: procurement check (plan Task 13)

This is the third of wl-sync's three BOM files. The other two:

- `carrier-bom.csv` is the export. It is `python hardware/gen/export_fab.py bom`, unedited,
  and `test_the_raw_bom_is_todays_kicad_export` proves it.
- `carrier-bom-order.csv` is the buying file. It has every board line with its order code,
  plus the twenty-seven off-board items.

`carrier-bom-pcbway.csv` is the export again, in PCBWay's turnkey columns.
`tests/test_bom_matches_netlist.py` pins all three to `carrier.net`.

**The order (ruling R53, the lab standard).** PCBWay, **5 boards, 1 of them assembled**,
4 layers, 1.6 mm, ENIG. Assembly is **partial turnkey**:

- PCBWay sources every line by MPN.
- The lab ships the Pimoroni PGA2350 (PIM722) to them, **pre-pinned** on its four Samtec
  HTSW headers (ruling R57; §2 and the assembly notes below).

PCBWay quotes assembly by hand (1–2 business days). The four bare boards are spares, for
rework or a second kiosk.

**Checked 2026-12-07**, against the DigiKey Product Information API v4. Every MPN was looked up
exactly, and Newark was searched where DigiKey had nothing. Stock is a snapshot: re-check
before ordering. "stock not shown" means the API returned no quantity for the product, not
that it has none.

## 1. Blockers: resolve before the order is placed

| # | Line | What blocks it | To clear it |
|---|---|---|---|
| **B1** | U11, TLP291(GB-TP,SE | Toshiba's current (SE datasheet (dated September 2026) has a different rank table. **It could not be obtained:** Toshiba's site returned HTML to an automated download (brief item 9). The copy read here is Farnell 3622562's (SE datasheet, 2019-05-27 (sha256 `fd306864…2fd8`). Its p.3 Coupled Electrical Characteristics give rank GB as CTR 100–400 % at IF 5 mA; IC/IF(sat) ≥ 30 % at IF 1 mA; VCE(sat) ≤ 0.3 V at IC 0.2 mA, IF 1 mA. Those agree with what the design uses (part-selection §9.2, §15.3). It also lists new ranks (YH, GRL, GRH, BLL). | Download Toshiba's current TLP291 (SE datasheet by hand. On its p.4, confirm three things: rank GB still exists under (GB-TP,SE; its saturated CTR is ≥ 30 % at IF 1 mA; VCE(sat) is ≤ 0.3 V. If GB has been split or renamed, choose the rank whose guaranteed rows meet §9.2 and change `carrier_parts.PARTS`. DigiKey: Active, 428 004 in stock. |
| **B2** | C23, C24 (CDIF1, the load-cell differential filter cap, SBAS501D Figure 9-11) | **Cleared (ruling R56, fix round 1). The original blocker was false.** C0G at 1 µF can be ordered: the reviewer found that DigiKey API v4's capacitance facet lists 11 parts at 1 µF and 4 at 0.94 µF. Task 13's keyword searches never returned more than 0.1 µF, and its exact-MPN guesses all missed. Option (b) above was unsound as well: SBAS501D §9.2.1.2 says "Limit the filter resistor values to below 1kΩ, if possible", and it would have left CDIF/CCM at 4.7. CDIF1 is now **two Murata GRM31C5C1E474JE01L in parallel** (0.47 µF, C0G, 25 V, 1206; DigiKey Active, 76 160 in stock, 2026-12-07): 0.94 µF. Both 1 kΩ stay. The corner is 1/(2π · 2 kΩ · 0.99 µF) ≈ 80 Hz, and CDIF/CCM is 9.4, just under §9.2.1.2's "at least an order of magnitude", which R56 accepts. `test_cdif_is_two_orderable_c0g_parts_in_parallel`. | — |
| **B3** | — | **Cleared at Task 13.** The two 100 nF C0G common-mode caps (now C25, C26) had no orderable 0805. They moved to 1206: TDK C3216C0G1H104J160AA, C0G 50 V ±5 %, Active, 309 363 in stock. The value and dielectric are unchanged; only the package was a [call] (part-selection §16). `test_loadcell_common_mode_caps_are_an_orderable_c0g_1206`. | — |
| **B4** | J1, ESQ-120-23-G-D | 165 in stock. The lead style (−23, 13.59 mm body) sets the stack height at about 16.1 mm (floorplan.md §2). The header's plastic height (about 2.5 mm) is ASSUMED, not read from a drawing. Under R65 the header is the CM5 IO Board's J8, which its KiCad files name only as a generic `THD-20-R` 2×20 header (floorplan.md §2). | Measure the CM5 IO Board's J8, or read Samtec's ESQ mating chart. Then confirm −23 against the 16 mm standoffs. (R65: no Active Cooler under the carrier now; the CM5's cooler is beside it.) If the stack must be taller, pick the lead style that gives it, and change `carrier_parts.PARTS`. |
| **B5** | U1, PGA2350 mounting | **Changed at fix round 1 (ruling R57).** The module cannot sit flush: Pimoroni's mechanical diagram shows an IC and passives on its underside. It stands on 64 pins: Samtec **HTSW-110-07-G-D × 2** (rows A–B, I–J) and **HTSW-106-07-G-D × 2** (columns 1–2, 9–10 over rows C–H). Samtec F-226 gives 0.025" (0.64 mm) square posts, a 2.54 mm insulator and lead style −07 (5.84 mm post, 2.54 mm tail). It gives the **recommended hole as 1.02 ± 0.03 mm**, and U1's drill is now 1.02 mm (`test_pga2350_holes_take_the_header_pins_it_is_mounted_on`). HTSW (LCP) rather than TSW (PBT): F-226 rates HTSW lead-free solderable and TSW "Lead Wave Only". What is still open: the drawing gives **no heights** for the underside parts, which must clear the 2.54 mm insulator. | Measure a PIM722's underside parts (ASSUMED ≤ 1 mm). Pre-pin the module: solder the four headers into it, insulators under it and posts up through it, soldered on its top. Then ship it. |
| **B6** | Stackup | The layer thicknesses in the board file are ASSUMED (PCBWay's usual 1.6 mm four-layer build). Nothing is impedance-controlled. | Confirm the build on the PCBWay quote. |
| **B7** | The recorder's storage (off-board, §4) | **Closed: decided by the user, R65** (it was R60's provisional choice between PIM699 and a USB SSD). The recorder is a CM5 (CM5004000) on the CM5 IO Board, with the NVMe SSD in the IO Board's own M.2 socket, as wl-sync's rig box: "Onboard M.2 removes the PCIe flex cable" (wl-sync breakout spec, decision 2a, line 35 at `72da929`; §4.1, lines 222–225). That meets wl-sync's rules: no SD card in the boot or log path, boot from NVMe, no header-mounted storage HAT. PIM699 is off the order. | — |
| **B8** | R34, the witness pull-up: 10 kΩ ±0.1 %, YAGEO RT0603BRB0710KL since ruling R71 (1 % RC0603FR-0710KL before it) (`design.witness_pullup_kohm`, `design.witness_pullup_tol_pct`; `docs/wl-juicer-counterpart-note.md` §3) | **Closed: R34 meets wl-juicer's floor as its ruling R-L71 states it** (no part change for the floor; R71 later changed R34's tolerance for the budget, below). R63 tracked wl-juicer's Step 9h (ruling R-L65), which made its floor "10 kΩ or more — a requirement" and left a 1 % part's 9.9 kΩ under it read literally. wl-juicer's Step 9i (merge **a7c1132** on its `wl-juicer-build`) answered with R-L71: the floor is "10 kΩ nominal with ±1 % allowed, so ≥ 9.90 kΩ actual" (its spec `docs/superpowers/specs/2026-09-12-wl-juicer-design.md` §2.3, lines 579–584, and §2.2, lines 122–124, at a7c1132; its `docs/wl-sync-interface-note.md` lines 101–104), and its §2.3 computes our receiver's own ceiling, (3.2505 − 2.74) V / 50 µA = 10.2 kΩ, "which its 10 kΩ ±1 % (at most 10.1 kΩ) meets". R-L71 also promises ≤ 43 µA of released leakage at 66 °C on every board (its §12). At the 1 % part's +1 % end our budget for it was 43.5 µA, 0.45 µA over the promise; **ruling R71 made R34 0.1 %** (B8 stays closed: the value is unchanged, the tolerance tightened), which puts the budget at 44.00 µA at 10.01 kΩ and leaves about 0.95 µA (part-selection §15.4; `tests/test_spice_reward.py::test_released_high_budget_is_taken_at_the_pullups_tolerance_end`). The released-HIGH cases are re-run at 10.01 kΩ and the LOW cases at 9.99 kΩ (same file). **Caveat closed: a7c1132 is pushed.** It is an ancestor of `origin/wl-juicer-build` at 134ff0a (wl-juicer's Step 9k merge), a branch, not wl-juicer's `main` (checked 2026-12-07 with `git ls-remote`). Counterpart note r3 re-read §2.3 and §12 there: the floor and the 43 µA promise are unchanged, §2.3 now gives R34 as 10 kΩ 0.1 %, and §12 adds each board's raw record, the fixture's uncertainty and ruling R-L72's pass rule (leakage plus that uncertainty ≤ 43 µA). | — |

## 2. Watch items: orderable, with a caveat

| Line | Caveat |
|---|---|
| F2, MF-MSMF014-2 | DigiKey: **Not For New Designs**, 82 773 in stock. Enough for this build. For a later build, find a 140 mA hold, 60 V, 1812 replacement. |
| R49, RC0603FR-0722KL | Active but **only 349 in stock**. Any 22 kΩ 1 % 0603 thick-film part is equivalent (part-selection: not a precision position). |
| U5–U7, U10, U12, SN74LVC1G17DBVR | DigiKey's exact match is listed under **UMW**, a second-source maker using TI's number. Order **Texas Instruments** (the BOM comment says so). The TI listing is the one the datasheets cite. |
| SW1, SW2, PTS645SM43SMTR92 LFS | DigiKey lists the maker as "Littelfuse/C&K". Same part. |
| ESQ-120-23-G-D, PIM722, 1407285, 1556854 | Low or unshown stock: confirm the lead time before PCBWay's quote is accepted. |
| U1, PIM722 | **The lab supplies it** (consigned), **pre-pinned** (B5). The method, for PCBWay's assembly notes: "U1 is a customer-supplied module, already fitted with four 2.54 mm pin headers. Insert its 64 pins (0.64 mm square, 2.54 mm tails) into U1's 1.02 mm holes from the top, with the header insulators resting on the board, and hand- or selective-solder them on the bottom. Do not reflow it." Fallback, if PCBWay asks for parts instead: ship the module and the four HTSW headers loose, and ask them to pin the module first. |
| J3, HTSW-103-07-G-S | **Cleared (ruling R58, fix round 1).** Samtec F-226 rates TSW (PBT) "Lead Wave Only" and HTSW (LCP) lead-free solderable; PCBWay assembles lead-free, so J3 moved from TSW-103-07-G-S to HTSW-103-07-G-S. Same F-226 page, same 2.54 mm pitch, 0.64 mm post and recommended 1.02 ± 0.03 mm hole, so the footprint is unchanged: KiCad's PinHeader_1x03_P2.54mm_Vertical, 1.0 mm drill. DigiKey Active, 8 380 in stock (2026-12-07). |
| J1 | **Bottom side**, through-hole: PCBWay must fit it on the opposite side to every other part. Hand-solder after reflow is the fallback. Put both in the assembly notes. |

## 3. Every board line (DigiKey, 2026-12-07)

Every MPN below was an exact match and **Active** unless the table says otherwise.

| MPN | Manufacturer | Lines | Stock |
|---|---|---|---|
| CL32B106KBJNNNE | Samsung | C1 (replaces the discontinued GRM32ER71H106KA12L) | 235 436 |
| CL10B105KA8NNNC | Samsung | C2, C3, C8, C15, C16, C18 | not shown |
| CL10B104KB8NNNC | Samsung | 12 × 100 nF X7R | not shown |
| CL10B224KO8NNNC | Samsung | C17 | 618 253 |
| CC0603FRNPO9BN220 | Yageo | C10 (Cf, C0G 1 %) | 25 108 |
| GRM1885C1H103JA01D | Murata | C19 | not shown |
| GRM31C5C1E474JE01L | Murata | C23, C24 (CDIF1, two in parallel, R56) | 76 160 |
| C3216C0G1H104J160AA | TDK | C25, C26 | 309 363 |
| RC0603FR-07xxxL (15 values) | Yageo | the 0603 1 % resistors | ≥ 6 065 for every value except 22K (349) |
| RT0603BRD07100RL, RT0603BRD0782K5L, RT0603BRD0722K1L | Yageo | R53–R55 (0.1 % thin film) | not shown |
| RT0603BRB0710KL | Yageo | R34 (0.1 %, 10 ppm/°C thin film, ruling R71). RT0603BRD0710KL, the 25 ppm/°C part, is Active but had 0 in stock; Panasonic ERA-3AEB103V (0.1 %, 25 ppm/°C, 145 636) is a second source | 5 986 |
| RC2512FK-071KL | Yageo | R47 (1 W) | 11 847 |
| 3314J-1-103E | Bourns | RV1 | 8 922 |
| MBRS140T3G | onsemi | D1 | 81 978 |
| CDSOD323-T08LC / -T24LC | Bourns | D2, D8, D9, D13 / D11 | 45 215 / 14 055 |
| ESD321DYAR | TI | D3, D5–D7 | 364 801 |
| BAT54S-7-F / BAT54-7-F | Diodes Inc. | D4, D10 / D12 | not shown / 37 197 |
| MF-MSMF050/24X-2 / MF-MSMF014-2 | Bourns | F1 / F2 (NRND) | 879 / 82 773 |
| AO3400A | AOS | Q1–Q3 | 66 945 |
| PIM722 | Pimoroni | U1 (consigned, pre-pinned: B5) | not shown |
| TPD2E2U06DRLR | TI | U2 | 62 122 |
| AP2112K-3.3TRG1 | Diodes Inc. | U3 | 395 444 |
| SN74AHCT1G126DBVR | TI | U4 | 30 508 |
| SN74LVC1G17DBVR | TI | U5–U7, U10, U12 | (see §2) |
| OPA376AIDBVR / TLV3201AIDBVR | TI | U8 / U9 | not shown |
| TLP291(GB-TP,SE | Toshiba | U11 | 428 004 (**B1**) |
| ADS131M02IPWR / ADS1220IPWR | TI | U13 / U14 | 3 485 / not shown |
| CDC6CE008192ADLER | TI | X1 | 2 598 |
| ESQ-120-23-G-D | Samtec | J1 | 165 |
| USB4105-GF-A | GCT | J2 | 296 283 |
| HTSW-103-07-G-S | Samtec | J3 (R58) | 8 380 |
| 1803277, 1803293, 1803280, 1803332, 1803303 | Phoenix Contact | J4, J5, J9, J10, J13 | 49 984, 19 080, 12 210, 2 385, 2 106 |
| 1757242 | Phoenix Contact | J11 (MSTBA 5.08) | 51 171 |
| 112404 | Amphenol RF | J6–J8, J12 | 15 136 |
| PTS645SM43SMTR92 LFS | C&K | SW1, SW2 | 119 371 |

## 4. Off-board items (in `carrier-bom-order.csv`, Reference "--")

| Order code | Item | Note |
|---|---|---|
| 1803578, 1803594, 1803581, 1803633, 1803604 | MC 1,5/n-ST-3,81 plugs for J4, J5, J9, J10, J13 | all Active, ≥ 3 731 in stock |
| 1757019 | MSTB 2,5/2-ST-5,08 plug for J11 | Active, 50 008. Its pitch differs from J4's plug, so the two cannot be swapped (K6). |
| 1407285 | M12 A-coded 8-pos cable, shielded, 2 m | the front-module cable (R40). Active, stock not shown. |
| 1556854 | M12 8-pos female panel feed-through | Active, stock not shown |
| NC3FD-LX-BAG | XLR 3-pole female panel receptacle | Active, 271. Do not fit its optional pin-1-to-shell link. |
| NC3MXX | XLR 3-pole male cable plug | Active, 643. **Its shell must not be linked to pin 1** (review K7). Neutrik's datasheet (17.06.2025) gives a zinc die-cast shell and no shell contact, so nothing in the plug links them. The cable builder must not add one. |
| 8761 06010000 | Belden 8761, cut to length | the photodiode cable (R44). It runs **≤ 25 m**, pigtail included (part-selection §16.4). 8 ft per kiosk at the assumed 2.3 m. The bare number 8761 is not a DigiKey MPN; this cut-to-length listing is (Active, 1 891 ft). |
| GENERIC M2.5 × 16 mm standoff | 4 male-female standoffs with screws | IO Board to carrier (HAT+ ch.7) at the CM5 IO Board's four HAT holes, male end down through the IO Board, a nut below. H6 lands on the back box's own post. |
| 970160155 × 2 | Würth M2.5 × 16 mm female-female hex standoff, polyamide, 5 mm across flats | **R67:** H5, on the IO Board's H7. **R66:** the BNC row's compression support at the carrier's H7, bearing on the IO Board's solder mask over live HDMI0 traces: never substitute a conductive part (floorplan.md §3). DigiKey "HEX STANDOFF M2.5 POLYAMIDE 16MM", Active, 689 in stock (2026-12-07). |
| 971100155 | Würth M2.5 male-female hex standoff, polyamide, 5 mm hex, 10 mm body, 8 mm stud | **R68:** the back box's floor standoff under the IO Board's H7; its stud goes up through H7 into H5's 970160155, clamping the IO Board. 10 mm is provisional: the back box sets it (8 and 15 mm are Active in the same family). DigiKey Active, 1 030 in stock (2026-12-07). |
| 50M025045P005 | Essentra nylon M2.5 × 5 mm pan-head screw | **R70:** H5's top screw: 3.4 mm into H5's standoff, against the floor stud's 6.4 mm from below, 9.8 of 16 mm: they cannot meet. DigiKey Active, 2 905 in stock (2026-12-07). |
| 50M025045P006 | Essentra nylon M2.5 × 6 mm pan-head screw | **R66:** the compression support's screw, through the carrier and its shims. DigiKey Active, 4 197 in stock (2026-12-07). |
| MFW020A × 4 | Essentra nylon M2.5 washer, 0.51 mm, OD 5.99 mm | **R69:** shims for the R66 support (bring-up 2.7). OD within ISO 7089's 6.0. DigiKey Active, 8 290 in stock (2026-12-07). No ~0.25 mm nylon M2.5 washer was found; the fine step is 3M 5413 tape (R70). |
| 5413 AMBER 1/2IN X 36YD | 3M polyimide film tape, 12.7 mm | **R70:** the support's fine shim, cut as rings (2.7 mm hole, OD ≤ 6.0 mm), 0.07 mm each ("Total Tape Thickness: 2.7 mils (.07mm)", 3M Technical Data, 5413); MFW020A is the coarse step. DigiKey Active, 4 243 in stock (2026-12-07). |
| GENERIC M2.5 nut × 4 | ISO 4032 nuts | on the HAT standoffs' male ends, so the stack assembles on the bench (fix round 1). |
| HTSW-110-07-G-D × 2, HTSW-106-07-G-D × 2 | the PGA2350's 64 header pins (R57) | Active: 1 161 and 3 823 in stock. The lab fits them to the PIM722 before consigning it (B5). |
| CM5004000 | Raspberry Pi Compute Module 5, 4 GB, Lite, no wireless | **R65.** wl-sync's part (breakout spec §4.2: "The part wanted here is **`CM5004000`**"; `deploy/README.md:562-564`). `CM5104000` is the wireless one. |
| CM5 IO Board | Raspberry Pi CM5 IO Board | **R65.** No part number in its product brief: order by name. Production until at least January 2036 (product brief). Fit no J6 jumpers. |
| OM8SGP4256K2-A00 | Kingston NVMe SSD, M.2 2280, 256 GB | **R65:** in the IO Board's M.2 socket, "compatible with the 2230, 2242, 2260, and 2280 form factors" (Raspberry Pi documentation, Compute Module hardware), PCIe Gen 2 ×1 by default (IO-DS §4.1). Active, 31 in stock. About 1 GB per 8 h session (wl-sync breakout spec §4.1). Not checked against a compatibility list: bring-up boots from it. |
| CR2032 | the IO Board's RTC cell | **R65.** IO-DS §2.4; wl-sync `deploy/README.md:758`: "Nothing on the board can detect its absence." |
| CM5 Cooler | Raspberry Pi CM5 Cooler | **R65; passive, by the user's decision (2026-12-07).** wl-sync's "Active cooler fitted." (breakout spec §4.1, line 249) names no part. Raspberry Pi's CM5 Cooler is "a passive heat sink", about 41 × 56 × 12.7 mm, beside the carrier. No fan. Bench-day step 18a soaks it in the closed box. |
| 27W USB-C Power Supply | Raspberry Pi 27W USB-C Power Supply | **Fix round 1.** "Output voltage: 5.1V", "Output current: 5.0A" (Raspberry Pi's product page; no part number printed). IO-DS §2.1: a standard Raspberry Pi 5 power supply powers the CM5IO. The boot check reads `max_current` 5000. |

## 5. Tools

- **kicad-happy `bom` (`bom_manager.py analyze --recursive`).** After fix round 1: 63 lines,
  134 parts, every line with an MPN (before it, 62 of 63, the gap being C23). The field convention found was MPN/Manufacturer,
  "names_canonical". There are no DigiKey, Mouser, LCSC or element14 PN columns: PCBWay
  sources by MPN.
- **kicad-happy `pcbway`.** The column set in `carrier-bom-pcbway.csv`, and the 0.3 mm
  copper-to-edge rule in `carrier.kicad_dru`.
