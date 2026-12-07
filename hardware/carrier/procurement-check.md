# Carrier: procurement check (plan Task 13)

This is the third of wl-sync's three BOM files. The other two:

- `carrier-bom.csv` is the export. It is `python hardware/gen/export_fab.py bom`, unedited,
  and `test_the_raw_bom_is_todays_kicad_export` proves it.
- `carrier-bom-order.csv` is the buying file. It has every board line with its order code,
  plus the twelve off-board items.

`carrier-bom-pcbway.csv` is the export again, in PCBWay's turnkey columns.
`tests/test_bom_matches_netlist.py` pins all three to `carrier.net`.

**The order (ruling R53, the lab standard).** PCBWay, **5 boards, 1 of them assembled**,
4 layers, 1.6 mm, ENIG. Assembly is **partial turnkey**:

- PCBWay sources every line by MPN.
- The lab ships the Pimoroni PGA2350 (PIM722) to them.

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
| **B2** | C23, 1 µF C0G 1206 (the load-cell differential filter cap, SBAS501D Figure 9-11) | **No orderable 1 µF C0G part was found in any package.** DigiKey keyword and exact-MPN searches for 1206, 1210 and 1812 found nothing; the largest C0G returned was 0.1 µF. Newark's keyword search returned 0 results. | A design decision, for the controller. Options: (a) 1 µF film (PPS or PEN, e.g. 1210/1812 SMD) if one is orderable; (b) 0.47 µF C0G with both 1 kΩ raised to about 2.0 kΩ, which keeps the 76 Hz corner (the ADS1220 input current through the larger resistors needs checking against SBAS501D §9.1.2); (c) X7R, accepting the dielectric absorption and voltage coefficient C0G was chosen to avoid. Until then the line has no MPN, and `export_fab.py fab` refuses to write the outputs. |
| **B3** | — | **Cleared at Task 13.** The two 100 nF C0G common-mode caps (C24, C25) had no orderable 0805. They moved to 1206: TDK C3216C0G1H104J160AA, C0G 50 V ±5 %, Active, 309 363 in stock. The value and dielectric are unchanged; only the package was a [call] (part-selection §16). `test_loadcell_common_mode_caps_are_an_orderable_c0g_1206`. | — |
| **B4** | J1, ESQ-120-23-G-D | 165 in stock. The lead style (−23, 13.59 mm body) sets the stack height at about 16.1 mm (floorplan.md §2). The Pi header's plastic height (about 2.5 mm) is ASSUMED, not read from a drawing. | Measure a Pi 5 header, or read Samtec's ESQ mating chart. Then confirm −23 against the 16 mm standoffs and the Active Cooler's 13.7 mm. If the stack must be taller, pick the lead style that gives it, and change `carrier_parts.PARTS`. |
| **B5** | U1, PGA2350 pads | The 1.7 mm pad on a 1.0 mm drill is a [call]. Pimoroni's drawing gives the 2.54 mm grid and the ring A1..J10, but no recommended hole. A 1.0 mm drill takes 0.64 mm square header pins with margin. | Confirm with Pimoroni's footprint, or fit the module on a test board first. The footprint is in `gen_touchtrain_footprints.py`. |
| **B6** | Stackup | The layer thicknesses in the board file are ASSUMED (PCBWay's usual 1.6 mm four-layer build). Nothing is impedance-controlled. | Confirm the build on the PCBWay quote. |

## 2. Watch items: orderable, with a caveat

| Line | Caveat |
|---|---|
| F2, MF-MSMF014-2 | DigiKey: **Not For New Designs**, 82 773 in stock. Enough for this build. For a later build, find a 140 mA hold, 60 V, 1812 replacement. |
| R49, RC0603FR-0722KL | Active but **only 349 in stock**. Any 22 kΩ 1 % 0603 thick-film part is equivalent (part-selection: not a precision position). |
| U5–U7, U10, U12, SN74LVC1G17DBVR | DigiKey's exact match is listed under **UMW**, a second-source maker using TI's number. Order **Texas Instruments** (the BOM comment says so). The TI listing is the one the datasheets cite. |
| SW1, SW2, PTS645SM43SMTR92 LFS | DigiKey lists the maker as "Littelfuse/C&K". Same part. |
| ESQ-120-23-G-D, PIM722, 1407285, 1556854 | Low or unshown stock: confirm the lead time before PCBWay's quote is accepted. |
| U1, PIM722 | **The lab supplies it** (consigned). Ship one module with the order. PCBWay fits it as a through-hole part. |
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
| C3216C0G1H104J160AA | TDK | C24, C25 | 309 363 |
| — | — | C23 | **B2** |
| RC0603FR-07xxxL (15 values) | Yageo | the 0603 1 % resistors | ≥ 6 065 for every value except 22K (349) |
| RT0603BRD07100RL, RT0603BRD0782K5L, RT0603BRD0722K1L | Yageo | R53–R55 (0.1 % thin film) | not shown |
| RC2512FK-071KL | Yageo | R47 (1 W) | 11 847 |
| 3314J-1-103E | Bourns | RV1 | 8 922 |
| MBRS140T3G | onsemi | D1 | 81 978 |
| CDSOD323-T08LC / -T24LC | Bourns | D2, D8, D9, D13 / D11 | 45 215 / 14 055 |
| ESD321DYAR | TI | D3, D5–D7 | 364 801 |
| BAT54S-7-F / BAT54-7-F | Diodes Inc. | D4, D10 / D12 | not shown / 37 197 |
| MF-MSMF050/24X-2 / MF-MSMF014-2 | Bourns | F1 / F2 (NRND) | 879 / 82 773 |
| AO3400A | AOS | Q1–Q3 | 66 945 |
| PIM722 | Pimoroni | U1 (consigned) | not shown |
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
| TSW-103-07-G-S | Samtec | J3 | 65 362 |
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
| GENERIC M2.5 × 16 mm standoff | 4 standoffs with screws | Pi to carrier (HAT+ ch.7). H5 and H6 land on the enclosure's posts (floorplan.md §3). |

## 5. Tools

- **kicad-happy `bom` (`bom_manager.py analyze --recursive`).** 63 lines, 133 parts. 62 lines
  carry an MPN; the gap is C23 (B2). The field convention found was MPN/Manufacturer,
  "names_canonical". There are no DigiKey, Mouser, LCSC or element14 PN columns: PCBWay
  sources by MPN.
- **kicad-happy `pcbway`.** The column set in `carrier-bom-pcbway.csv`, and the 0.3 mm
  copper-to-edge rule in `carrier.kicad_dru`.
