# Carrier: procurement check (plan Task 13)

This is the third of wl-sync's three BOM files. The other two:

- `carrier-bom.csv` is the export. It is `python hardware/gen/export_fab.py bom`, unedited,
  and `test_the_raw_bom_is_todays_kicad_export` proves it.
- `carrier-bom-order.csv` is the buying file. It has every board line with its order code,
  plus the 36 off-board items.

`carrier-bom-pcbway.csv` is the export again, in PCBWay's turnkey columns.
`tests/test_bom_matches_netlist.py` pins all three to `carrier.net`.

**The order (ruling R53, the lab standard).** PCBWay, **5 boards, 1 of them assembled**,
4 layers, 1.6 mm, **outer copper 1 oz, inner copper 1 oz**, ENIG. State the inner copper in so
many words: the board file's stackup (B6) is drawn for it. Assembly is **partial turnkey**:

- PCBWay sources every line by MPN.
- The lab ships the Pimoroni PGA2350 (PIM722) to them, **pre-pinned** on its four Samtec
  HTSW headers (ruling R57; §2 and the assembly notes below).

PCBWay quotes assembly by hand (1–2 business days). The four bare boards are spares, for
rework or a second kiosk.

**Checked 2026-12-07**, against the DigiKey Product Information API v4. Every MPN was looked up
exactly, and Newark was searched where DigiKey had nothing. Stock is a snapshot: re-check
before ordering. **Board revision 2's parts were checked 2026-12-25**, the same way. "stock not shown" means the API returned no quantity for the product, not
that it has none.

## 1. Blockers: resolve before the order is placed

| # | Line | What blocks it | To clear it |
|---|---|---|---|
| **B1** | U11, TLP291(GB-TP,SE | **Closed 2026-12-07: GB is unchanged where the design relies on it.** Toshiba's current datasheet, TLP291(SE **Rev.3.0, 2026-09-30** (PDF title `TLP291(SE_E_20260929`; sha256 `f83be3f0…00a8`), fetched from the link DigiKey's API gives for TLP291(GB-TP,SE (`toshiba.semicon-storage.com/info/docget.jsp?did=14152&prodName=TLP291(SE`). The rank table is now on **p.3** (§8, Table 8.1), not p.4. (1) **GB exists**, marking "GB", IC/IF 100–600 % at IF 5 mA, VCE 5 V; p.13 §15.1's own ordering example is "TLP291(GB-TP,SE" (rank GB, tape TP). (2) **IC/IF(sat) min 30 %** at IF 1 mA, VCE 0.4 V, for "(GR, GB, BL, GRL, GRH, BLL) Rank". (3) **VCE(sat) max 0.3 V** at IC 0.2 mA, IF 1 mA, same ranks. GB was not split or renamed: GRL and GRH are new sub-ranks of GR, not of GB. **One figure changed:** GB's CTR ceiling is 600 %, not 400 % (Blank too). No check uses a CTR ceiling. Every guaranteed row the design does use (CTR floor, saturated CTR, VF, IF, IC(off), IDARK at 85 °C) is unchanged (`datasheet-params.toml` `[tlp291]`, `*_current`). The 2019 Farnell copy (`fd306864…2fd8`) is superseded. | — (no part change). DigiKey: Active, 428 004 in stock. |
| **B2** | **Off the board since R123.** C23, C24 (CDIF1, the load-cell differential filter cap, SBAS501D Figure 9-11) | **Cleared (ruling R56, fix round 1). The original blocker was false.** C0G at 1 µF can be ordered: the reviewer found that DigiKey API v4's capacitance facet lists 11 parts at 1 µF and 4 at 0.94 µF. Task 13's keyword searches never returned more than 0.1 µF, and its exact-MPN guesses all missed. Option (b) above was unsound as well: SBAS501D §9.2.1.2 says "Limit the filter resistor values to below 1kΩ, if possible", and it would have left CDIF/CCM at 4.7. CDIF1 is now **two Murata GRM31C5C1E474JE01L in parallel** (0.47 µF, C0G, 25 V, 1206; DigiKey Active, 76 160 in stock, 2026-12-07): 0.94 µF. Both 1 kΩ stay. The corner is 1/(2π · 2 kΩ · 0.99 µF) ≈ 80 Hz, and CDIF/CCM is 9.4, just under §9.2.1.2's "at least an order of magnitude", which R56 accepts. `test_cdif_is_two_orderable_c0g_parts_in_parallel`. | — |
| **B3** | (off the board since R123) | **Cleared at Task 13.** The two 100 nF C0G common-mode caps (now C25, C26) had no orderable 0805. They moved to 1206: TDK C3216C0G1H104J160AA, C0G 50 V ±5 %, Active, 309 363 in stock. The value and dielectric are unchanged; only the package was a [call] (part-selection §16). `test_loadcell_common_mode_caps_are_an_orderable_c0g_1206`. | — |
| **B4** | J1, ESQ-120-23-G-D | **Closed 2026-12-07: −23 is right; the stack is 16.09 mm nominal.** **J8 is a Toby THD-20-R.** RP-008099-DD-1's `CM5IO.kicad_pcb` gives J8 the value `THD-20-R`, fields "Toby" and "THD-20-R", and the datasheet link `toby.co.uk/uploads/publications/1673.pdf`; `CM5IOBOM.txt` line 9 agrees. That link is now a 404, but Toby's THD-20-R product page serves the same file, 1673.pdf, the Valcon "THD-xx-R Series" data sheet (sha256 `2ffcec53…cdf2`). Its side view gives **insulator 2.50 mm**, post 6.1 mm above it, tail 3.0 mm, 11.6 mm overall; its tolerance is ±0.20 on .XX and ±0.30 on .X. **ESQ −23:** Samtec's ESQ print (revision CN, sheet 2, Table 1; sha256 `6e6d233d…e475`) gives "C" .535 [13.59] ± .010 [0.25] for −23. "C" is the insulator height, Fig 1. B is 4.83 and D is 18.41. F-226 gives an "Insertion Depth" of 3.68 to 6.35 mm. J8's 6.1 mm post is inside it, so the socket face seats on J8's insulator: **2.50 + 13.59 = 16.09 mm** (15.64–16.54 with both tolerances). Samtec prints no mated-height figure; this sum is read from Fig 1. Table 1's only bodies are 11.05, 13.59, 16.13 and 18.67 mm. The 16 mm standoffs want a 13.50 mm body, and 13.59 (−23 or −24) is the nearest. −24 differs only in a 9.65 mm tail. **No MPN change.** The 0.09 mm stands under the R66 support, as R69/R70's shims assume. Caveat: the KiCad file names the part, but a production IO Board could carry another maker's header. | — (no part change). Bring-up step 2 still measures J8's insulator, as a check. (R65: no Active Cooler under the carrier now; the CM5's cooler is beside it.) |
| **B5** | U1, PGA2350 mounting | **Changed at fix round 1 (ruling R57).** The module cannot sit flush: Pimoroni's mechanical diagram shows an IC and passives on its underside. It stands on 64 pins: Samtec **HTSW-110-07-G-D × 2** (rows A–B, I–J) and **HTSW-106-07-G-D × 2** (columns 1–2, 9–10 over rows C–H). Samtec F-226 gives 0.025" (0.64 mm) square posts, a 2.54 mm insulator and lead style −07 (5.84 mm post, 2.54 mm tail). It gives the **recommended hole as 1.02 ± 0.03 mm**, and U1's drill is now 1.02 mm (`test_pga2350_holes_take_the_header_pins_it_is_mounted_on`). HTSW (LCP) rather than TSW (PBT): F-226 rates HTSW lead-free solderable and TSW "Lead Wave Only". What was open: the drawing gives **no heights** for the underside parts, which must clear the 2.54 mm insulator. **Checked 2026-12-07 against published sources: clearance is bounded, but the ≤ 1 mm figure is not confirmed.** Pimoroni publishes no 3D, STEP or KiCad model: not on the product page, and `github.com/pimoroni/pga` holds firmware only. Its pinout diagram puts the RP2350B (QFN-80) on **top**, so the drawing's other view is the underside. That view shows a ~5 × 6 mm IC, a ~3 × 2 mm part, a small box and passives. The product page says "approx 25.4mm x 25.4mm x 3.6mm (L x W x H)". RP2350 datasheet §14.2 gives the QFN-80 "A" max as 0.900 mm. So underside ≤ 3.6 − 0.90 − PCB thickness, which is under 2.54 mm for any PCB over 0.16 mm thick. Bounds on the parts the schematic names, whichever side they sit on: the APS6404L-3SQR-ZR PSRAM, USON-8L 3 × 2 mm, "A" max **0.50 mm** (AP Memory Rev 2.3, §4.2); the AP7366EA-33SN-7 LDO, U-DFN2020-6, "A" max **0.63 mm** (Diodes DS43719, p.14). **The flash ("16MB"), crystal X1 and passives have no part number in the schematic**, so their heights are unpublished. The ≤ 1 mm assumption stands for them. | Pre-pin the module: solder the four headers into it, insulators under it and posts up through it, soldered on its top. Then ship it. Before pinning, measure the underside's tallest part with calipers (the ≤ 1 mm figure). The 3.6 mm bound already says it clears 2.54 mm; this confirms it. |
| **B6** | Stackup | **Closed in Task 13: the board file matches PCBWay's published build** (read 2026-12-07). PCBWay's stackup page (`pcbway.com/multi-layer-laminated-structure.html`, "4 Layers", entry 1, 1.6 mm, finished outer 1 oz, inner 1 oz, inner residual copper 70 %) is outer copper 0.5 oz base (0.0175) "Plating to 1OZ" (0.035 finished); prepreg 7628 RC46 %, DK 4.74, 0.1960 mm, **0.1855 after lamination**; inner copper **1 oz, 0.0350**; core DK 4.6, **1.0300** (1.1 with its copper). "Thickness after lamination: 1.51mm"; "Finished PCB Thickness: 1.61mm", ±10 %. Entries 2 and 3 (50 %, 30 % residual copper) differ only in prepreg after lamination: 0.1785 and 0.1715. All 112 four-layer entries were read, and **none at 1.6 mm has ½ oz inner copper**. The board file (`carrier.kicad_pcb` `(stackup …)`, from `gen_carrier_pcb.py` `STACKUP`) had the old figures (inner 0.0175, prepreg 0.2104, core 1.065, εr 4.4) and now has `outer_cu=0.035, inner_cu=0.035, prepreg=0.1855, core=1.03`, material "7628 RC46%", and one εr, the prepreg's 4.74, because `four_layer_stackup()` takes one (the core's is 4.6). Nothing is impedance-controlled, so only the nominal thickness moved: 1.591 → 1.541 mm copper and dielectric. PCBWay states 1.61 finished. Entry 1 fits: In1 is a solid GND plane (> 60 % copper, PCBWay's rule for the 70 % structure). The mask thickness and loss tangent are not on PCBWay's page. | Done; `tests/test_stackup.py` holds the board file to it. At order time, state **inner copper 1 oz** and confirm the build on the PCBWay quote. |
| **B7** | The recorder's storage (off-board, §4) | **Closed: decided by the user, R65** (it was R60's provisional choice between PIM699 and a USB SSD). The recorder is a CM5 (CM5004000) on the CM5 IO Board, with the NVMe SSD in the IO Board's own M.2 socket, as wl-sync's rig box: "Onboard M.2 removes the PCIe flex cable" (wl-sync breakout spec, decision 2a, line 35 at `72da929`; §4.1, lines 222–225). That meets wl-sync's rules: no SD card in the boot or log path, boot from NVMe, no header-mounted storage HAT. PIM699 is off the order. | — |
| **B8** | **Retired 2026-12-19 by R77** (R34 left the board with J7; `docs/wl-juicer-counterpart-note.md` r4 no longer has the §3 it cites; history follows). R34, the witness pull-up: 10 kΩ ±0.1 %, YAGEO RT0603BRB0710KL since ruling R71 (1 % RC0603FR-0710KL before it) (`design.witness_pullup_kohm`, `design.witness_pullup_tol_pct`; `docs/wl-juicer-counterpart-note.md` §3) | **Closed: R34 meets wl-xreward's floor as its ruling R-L71 states it** (no part change for the floor; R71 later changed R34's tolerance for the budget, below). R63 tracked wl-xreward's Step 9h (ruling R-L65), which made its floor "10 kΩ or more — a requirement" and left a 1 % part's 9.9 kΩ under it read literally. wl-xreward's Step 9i (merge **a7c1132** on its `wl-juicer-build`) answered with R-L71: the floor is "10 kΩ nominal with ±1 % allowed, so ≥ 9.90 kΩ actual" (its spec `docs/superpowers/specs/2026-09-12-wl-juicer-design.md` §2.3, lines 579–584, and §2.2, lines 122–124, at a7c1132; its `docs/wl-sync-interface-note.md` lines 101–104), and its §2.3 computes our receiver's own ceiling, (3.2505 − 2.74) V / 50 µA = 10.2 kΩ, "which its 10 kΩ ±1 % (at most 10.1 kΩ) meets". R-L71 also promises ≤ 43 µA of released leakage at 66 °C on every board (its §12). At the 1 % part's +1 % end our budget for it was 43.5 µA, 0.45 µA over the promise; **ruling R71 made R34 0.1 %** (B8 stays closed: the value is unchanged, the tolerance tightened), which puts the budget at 44.00 µA at 10.01 kΩ and leaves about 0.95 µA (part-selection §15.4; `tests/test_spice_reward.py::test_released_high_budget_is_taken_at_the_pullups_tolerance_end`). The released-HIGH cases are re-run at 10.01 kΩ and the LOW cases at 9.99 kΩ (same file). **Caveat closed: a7c1132 is pushed.** It is an ancestor of `origin/wl-juicer-build` at 134ff0a (wl-xreward's Step 9k merge), a branch, not wl-xreward's `main` (checked 2026-12-07 with `git ls-remote`). Counterpart note r3 re-read §2.3 and §12 there: the floor and the 43 µA promise are unchanged, §2.3 now gives R34 as 10 kΩ 0.1 %, and §12 adds each board's raw record, the fixture's uncertainty and ruling R-L72's pass rule (leakage plus that uncertainty ≤ 43 µA). | — |

## 2. Watch items: orderable, with a caveat

| Line | Caveat |
|---|---|
| F1, F3, MF-MSMF050/24X | **Land pattern.** Bourns' (Rev. BE p.7, style 2): pads 1.68 × 2.95 mm, 3.1 mm apart. Ours is KiCad's `Fuse_1812_4532Metric`: 1.125 × 3.4 mm, 3.15 mm apart. The gap is the same, and our pads cover the part's width (3.07 to 3.41 mm); outward they reach 0.29 to 0.52 mm past its ends, where Bourns' reach 0.8 to 1.05. Kept: that is room enough for a fillet, and longer pads would come nearer to J4's and J14's 5 V and 12 V neighbors. |
| F2, MF-MSMF014-2 | DigiKey: **Not For New Designs**, 82 773 in stock. Enough for this build. For a later build, find a 140 mA hold, 60 V, 1812 replacement. |
| R49, RC0603FR-0722KL | Active but **only 349 in stock**. Any 22 kΩ 1 % 0603 thick-film part is equivalent (part-selection: not a precision position). |
| U5–U7, U10, U12, U23, SN74LVC1G17DBVR; **U21, SN74LVC1G97DBVR** | **U21 must be the 1G97: 1G57, 1G58 and 1G98 have the same package and pins, and with a 1G98 the stop light is lit at rest (R132).** For U5 and the others, DigiKey's exact match is listed under **UMW**, a second-source maker using TI's number. Order **Texas Instruments** (the BOM comment says so). The TI listing is the one the datasheets cite. |
| SW1, SW2, PTS645SM43SMTR92 LFS | DigiKey lists the maker as "Littelfuse/C&K". Same part. |
| ESQ-120-23-G-D, PIM722, 1407285, 1556854 | Low or unshown stock: confirm the lead time before PCBWay's quote is accepted. |
| U1, PIM722 | **The lab supplies it** (consigned), **pre-pinned** (B5). The method, for PCBWay's assembly notes: "U1 is a customer-supplied module, already fitted with four 2.54 mm pin headers. Insert its 64 pins (0.64 mm square, 2.54 mm tails) into U1's 1.02 mm holes from the top, with the header insulators resting on the board, and hand- or selective-solder them on the bottom. Do not reflow it. ORIENTATION: module pad A1 (the corner next to GP0/GP1/GP2) goes to U1's square pad, at the corner mark on the silkscreen. Any other way round puts +5V on a GPIO and destroys the module." The module fits four ways round, and the other three put the board's +5V (pad A3) on the module's GP44, GP28 or GP14. A1 and its neighbours were read off Pimoroni's pinout diagram on 2026-12-13 (`pga2350_pinout_diagram.webp`, sha256 `03d28296…0747`); the square pad and the corner mark are in `wl-xarcade.pretty/PGA2350.kicad_mod`, and `tests/test_bom_matches_netlist.py` holds this text to the order files. Fallback, if PCBWay asks for parts instead: ship the module and the four HTSW headers loose, and ask them to pin the module first. |
| J3, HTSW-103-07-G-S | **Cleared (ruling R58, fix round 1).** Samtec F-226 rates TSW (PBT) "Lead Wave Only" and HTSW (LCP) lead-free solderable; PCBWay assembles lead-free, so J3 moved from TSW-103-07-G-S to HTSW-103-07-G-S. Same F-226 page, same 2.54 mm pitch, 0.64 mm post and recommended 1.02 ± 0.03 mm hole, so the footprint is unchanged: KiCad's PinHeader_1x03_P2.54mm_Vertical, 1.0 mm drill. DigiKey Active, 8 380 in stock (2026-12-07). |
| J1 | **Bottom side**, through-hole: PCBWay must fit it on the opposite side to every other part. Hand-solder after reflow is the fallback. Put both in the assembly notes. |

## 3. Every board line (DigiKey, 2026-12-07)

Every MPN below was an exact match and **Active** unless the table says otherwise.

| MPN | Manufacturer | Lines | Stock |
|---|---|---|---|
| CL32B106KBJNNNE | Samsung | C1 (replaces the discontinued GRM32ER71H106KA12L) | 235 436 |
| CL10B105KA8NNNC | Samsung | C2, C3, C8, C15, C16, C18, C36–C38 | not shown |
| CL10B104KB8NNNC | Samsung | 17 × 100 nF X7R | not shown |
| CL10B224KO8NNNC | Samsung | C17 | 618 253 |
| CC0603FRNPO9BN220 | Yageo | C10 (Cf, C0G 1 %) | 25 108 |
| GRM1885C1H103JA01D | Murata | C19 | not shown |
| CL21B475KAFNNNE | Samsung | C39, 4.7 µF: never 10 µF (R125) | 307 000 (2026-12-25) |
| RC0603FR-07xxxL (15 values) | Yageo | the 0603 1 % resistors | ≥ 6 065 for every value except 22K (349) |
| RT0603BRD07100RL, RT0603BRD0782K5L, RT0603BRD0722K1L | Yageo | R53–R55 (0.1 % thin film) | not shown |
| RT0603BRB0710KL | Yageo | **Not on the board since R77** (it was R34, the witness pull-up, retired with J7; the row is kept as the 2026-12-07 reading). 0.1 %, 10 ppm/°C thin film, ruling R71. RT0603BRD0710KL, the 25 ppm/°C part, is Active but had 0 in stock; Panasonic ERA-3AEB103V (0.1 %, 25 ppm/°C, 145 636) is a second source | 5 986 |
| RC2512FK-071KL | Yageo | R47 (1 W) | 11 847 |
| RC2512FK-0743RL | Yageo | R60, R72 (1 W) | Active (2026-12-25) |
| 3314J-1-103E | Bourns | RV1 | 8 922 |
| MBRS140T3G | onsemi | D1 | 81 978 |
| CDSOD323-T08LC / -T24LC | Bourns | D8, D9, D13–D16 / D11 | 45 215 / 14 055 |
| ESD321DYAR | TI | D5–D7 | 364 801 |
| BAT54S-7-F / BAT54-7-F | Diodes Inc. | D10 / D12 | not shown / 37 197 |
| MF-MSMF050/24X-2 / MF-MSMF014-2 | Bourns | F1, F3 / F2 (NRND) | 866 (2026-12-25) / 82 773 |
| AO3400A | AOS | Q1–Q5 (Q4: the reward LED's switch, R77; Q5: the stop light's, R125) | 66 945 |
| PIM722 | Pimoroni | U1 (consigned, pre-pinned: B5) | not shown |
| TPD2E2U06DRLR | TI | U2, U20 | 62 122 (2026-12-07, for U2) |
| AP2112K-3.3TRG1 | Diodes Inc. | U3 | 395 444 |
| SN74AHCT1G126DBVR | TI | U4 | 30 508 |
| SN74LVC1G17DBVR | TI | U5–U7, U10, U12, U23 | (see §2) |
| SN74LVC1G97DBVR | TI | U21, the stop light's gate (R132) | Active, 57 925 (2026-12-25; see §2) |
| OPA376AIDBVR / TLV3201AIDBVR | TI | U8 / U9 | not shown |
| TLP291(GB-TP,SE | Toshiba | U11 | 428 004 (**B1**) |
| ADS131M02IPWR | TI | U13 | 3 485 |
| CDC6CE008192ADLER | TI | X1 | 2 598 |
| ESQ-120-23-G-D | Samtec | J1 | 165 |
| USB4105-GF-A | GCT | J2, J14 | 296 283 (2026-12-07, for J2) |
| HTSW-103-07-G-S | Samtec | J3 (R58) | 8 380 |
| 1803277, 1803293, 1803280, 1803332 | Phoenix Contact | J4, J5, J9, J10 | 49 984, 19 080, 12 210, 2 385 |
| 1757242 | Phoenix Contact | J11 (MSTBA 5.08) | 51 171 |
| 60312002114503 | Würth Elektronik | J8, J12 (R76; R77 took J6 and J7 off the board) | 2 000 (2026-12-13) |
| PTS645SM43SMTR92 LFS | C&K | SW1, SW2 | 119 371 |
| TPS7B8150QDRVRQ1 | TI | U15 (+5V_FIB regulator, R82) | status and stock UNVERIFIED (no product page read) |
| HFBR-1414TZ | Broadcom | U16 (reward), U22 (stop light) | Active, 3 020, $31.91 (2026-12-25) |
| HFBR-2412TZ | Broadcom | U17, U18 (witness and status receivers) | status and stock UNVERIFIED (no product page read) |
| CP2105-F01-GM | Silicon Labs | U19 (R124) | Active, 2 198, $5.70 (2026-12-25) |

## 4. Off-board items (in `carrier-bom-order.csv`, Reference "--")

| Order code | Item | Note |
|---|---|---|
| **GST18E12-P1J** | **the 12 V supply for J4 (R131)**, MEAN WELL | **12 V ±3 %, 1.5 A, Class II, 4242 VDC input to output** (GST18E-SPEC 2026-04-03). EU plug; GST18U is the US one, GST18B the UK one. Active, 48 in stock, $12.20 (2026-12-25). Cut off its barrel plug, fit the 1803578, + to pin 1, and check with a meter. **For any other supply: safety-isolated, 12 V ±5 %, at most 2 A, never 24 V.** A 24 V one passes the fuse and overheats U15 |
| GENERIC USB-A to open wires | the camera's 5 V, for J11 pin 1 | From a USB-A port of the PC the camera is on (`docs/camera-choice.md`). Its black wire goes to the camera's own GPIO ground, never to the board's GND: J11 is isolated |
| (with the camera) | the camera's GPIO cord with open ends | The adapter from the camera's own connector to J11 pin 2 and to that ground. **Not on the order: the camera is not chosen, and its connector decides the cord** |
| 1803578, 1803594, 1803581, 1803633 | MC 1,5/n-ST-3,81 plugs for J4, J5, J9, J10 | all Active, ≥ 3 731 in stock |
| 1757019 | MSTB 2,5/2-ST-5,08 plug for J11 | Active, 50 008. Its pitch differs from J4's plug, so the two cannot be swapped (K6). |
| 1407285 | M12 A-coded 8-pos cable, shielded, 2 m | the front-module cable (R40). Active, stock not shown. |
| 1556854 | M12 8-pos female panel feed-through | Active, stock not shown |
| NBB75FI × 2 | Neutrik insulated BNC female-to-female feedthrough, panel mount | **R76, first choice**, with the cable below: J12 and J8 to the back box's wall (two, not four: R77). **Buy nothing until the box's depth and panel thickness are known.** **The shell must be insulated from the panel** (it is DGND; the box may be earthed). Neutrik: "Isolated panel mount (solves potential grounding problems …)", "Insulation resistance > 5 GΩ", "Dielectric strength 1,5 kVdc", rated < 50 V; it does not say between which parts the two figures hold, so bring-up 2.8 measures it. 75 Ω, harmless at these lines' speeds. Panel hole Ø12.7 +0.1/0 with a flat 5.6 ± 0.05 from the centre; 34 mm long, 11 mm of it each end; 16 mm hex, so 18.5 mm across the corners. **The drawing gives no maximum panel thickness.** DigiKey Active, $13.35, 165 in stock (2026-12-13) |
| 415-0028-012 × 2 | Cinch Johnson cable, SMA straight plug to BNC straight plug, RG-316, 12 in | **R76, first choice.** The BNC plug mates the feedthrough's inside end, the SMA plug the board's jack. Its SMA plug is Cinch's 142-0403-011 (the maker's cable guide): 5/16 in nut, 17.9 mm long. That drawing says 7–10 in-lb, the jack's datasheet 0.57 N·m (5 in-lb): use the jack's. DigiKey Active, $27.33, 282 in stock (2026-12-13). Same series: 6 in ($26.66, 140), 500 mm ($28.80, 29) |
| SM-BF50+ | Mini-Circuits adapter, SMA male to BNC female | **R76,** bench only. DigiKey Active, 1 414 in stock (2026-12-13). Not on two neighbouring jacks at once |
| DSTCP-ST × 2 | L-com ST dust cap, for the two HFBR-2412TZ ports (U17, U18) | **Opaque (metal or black), never clear:** room light through a clear cap can make the witness receiver read "armed and idle" (wl-xreward contract s4). DigiKey 5073-DSTCP-ST-ND: black rubber, Active, 652 in stock, $7.62 (2026-12-19). L-com's page says only "plastic" and gives no colour, so check the cap is black and opaque on arrival. If it is not, L-com FOC-STMSC (metal cap and chain, $11.39) replaces it. |
| 472706201 × 4 | C&K hex nut, 3/8-32 UNEF-2B, 2.29 mm thick | One per HFBR port (U16-U18, U22), no washer: the box wall must be <= 2.81 mm. DigiKey CKN1828-ND, Active, 2 195 in stock, $0.82 (2026-12-19). |
| FODSTC50-03 | L-com ST-ST duplex cord, 50/125 OM2, 3 m | Reward (U16) and witness (U17). OM2 to OM4 all work. Length assumed until the box is known. l-com.com, 2026-12-19; price, stock and status UNVERIFIED. |
| FCA-M2SR-STST-03M × 2 | L-com ST-ST simplex cord, 50/125 OM2, 3 m | Status (U18), and the stop light (U22). l-com.com 2026-12-19: $10.09, 2 to ship. Length assumed. |
| USB2AC1M | StarTech USB 2.0 cable, A male to C male, 1 m, shielded | J14 (the stop and status port, R79, R124) to a **Type-A** port on the **kiosk's PC, not the recorder**. The length is assumed until the box is known. DigiKey 5214-USB2AC1M-ND, Active, 46 in stock, $17.13 (2026-12-19). |
| NC3FD-LX-BAG | XLR 3-pole female panel receptacle | Active, 271. Do not fit its optional pin-1-to-shell link. |
| NC3MXX | XLR 3-pole male cable plug | Active, 643. **Its shell must not be linked to pin 1** (review K7). Neutrik's datasheet (17.06.2025) gives a zinc die-cast shell and no shell contact, so nothing in the plug links them. The cable builder must not add one. |
| 8761 06010000 | Belden 8761, cut to length | the photodiode cable (R44). It runs **≤ 25 m**, pigtail included (part-selection §16.4). 8 ft per kiosk at the assumed 2.3 m. The bare number 8761 is not a DigiKey MPN; this cut-to-length listing is (Active, 1 891 ft). |
| GENERIC M2.5 × 16 mm standoff | 4 male-female standoffs with screws | IO Board to carrier (HAT+ ch.7) at the CM5 IO Board's four HAT holes, male end down through the IO Board, a nut below. H6 and H8–H14 (the fibre ports' and the bottom row's posts, R84 and revision 2) land on the back box's own posts. Screwdriver, not a nut driver, at H6, H8, H9, H14: parts stand just outside the 3.5 mm circle. |
| 970160155 × 2 | Würth M2.5 × 16 mm female-female hex standoff, polyamide, 5 mm across flats | **R67:** H5, on the IO Board's H7. **R66:** the jack row's compression support at the carrier's H7, bearing on the IO Board's solder mask over live HDMI0 traces: never substitute a conductive part (floorplan.md §3). DigiKey "HEX STANDOFF M2.5 POLYAMIDE 16MM", Active, 689 in stock (2026-12-07). |
| 971100155 | Würth M2.5 male-female hex standoff, polyamide, 5 mm hex, 10 mm body, 8 mm stud | **R68:** the back box's floor standoff under the IO Board's H7; its stud goes up through H7 into H5's 970160155, clamping the IO Board. 10 mm is provisional: the back box sets it (8 and 15 mm are Active in the same family). DigiKey Active, 1 030 in stock (2026-12-07). |
| 50M025045P005 | Essentra nylon 6/6 M2.5 × 5 mm pan-head screw | **R70:** H5's top screw: 3.4 mm into H5's standoff, against the floor stud's 6.4 mm from below, 9.8 of 16 mm: they cannot meet. DigiKey Active, 2 905 in stock (2026-12-07). **Confirmed 2026-12-07.** DigiKey API v4: "Thread Size M2.5x0.45", "Screw Head Type Pan Head", Phillips, "Length - Below Head 0.197" (5.00mm)", "Material Nylon", head Ø 5.00 mm. Essentra's own page (en-za and en-gb): "Screw M2.5 x 0.45 5.0 mm Nylon 6/6 Natural", thread length 5.0 mm, head height 2.1 mm. Essentra's catalog p.226, which is DigiKey's datasheet for this part (Micro Plastics, Section XIII; sha256 `55476ce3…f209`): "50M025045P005 M2.5 X .45 X 5MM Pan Phil", M2.5 pan head A 4.7–5.0, H 1.9–2.1, length ±0.3. |
| 50M025045P006 | Essentra nylon 6/6 M2.5 × 6 mm pan-head screw | **R66:** the compression support's screw, through the carrier and its shims. DigiKey Active, 4 197 in stock (2026-12-07). **Confirmed 2026-12-07.** DigiKey API v4: "Thread Size M2.5x0.45", Pan Head, Phillips, "Length - Below Head 0.236" (6.00mm)", "Material Nylon". Essentra's catalog p.226: "50M025045P006 M2.5 X .45 X 6MM Pan Phil". The catalog's p.248 says the 6/6 grade covers every Micro Plastics screw: "molded nylon components are accurately molded of Type 6/6 Nylon". Essentra's own page says only "Nylon" / "PA", thread length 6.0 mm, Pan Head, Crossed Drive. It also lists "Pitch Diameter 0.5 mm" and head height 1.6 mm against P005's 2.1 mm; both disagree with the catalog (0.45 pitch; H 1.9–2.1), so they read as listing errors. |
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

**The box cable's alternatives (R76),** all read on DigiKey on 2026-12-13, none on the order:

| Part | For | What was read |
|---|---|---|
| Pasternack PE3W01634-12 | the feedthrough and the cable in one | $69.84, Active, stock not shown. SMA male to "BNC Female Bulkhead Isolated Ground", RG58C/U, 12 in. D-hole Ø12.83 +0.13/0, flat at 11.99, panel ≤ 3.30 mm. Its hole is larger than the NBB75FI's: cut the panel only once the part is chosen. Bend radius 24.9 mm. No test voltage given |
| Amphenol RF 112443 | the NBB75FI | $5.88, 6 070 in stock, "Isolated" in DigiKey's listing, 50 Ω by the reviewer's reading. **Its drawing could not be opened** (amphenolrf.com refuses the request), so its hole and insulation are unread: open it before buying |
| Amphenol RF 245101-01-12.00 | the 415-0028-012 | $22.92, 214 in stock; BNC plug to SMA plug, RG-316, 12 in. Drawing not opened, for the same reason |
| Mueller BU-4150028012 | the 415-0028-012 | $15.90, 130 in stock; BNC plug to SMA plug, RG-316, 12 in. The datasheet was opened; it has no dimensions |

First choice: 2 × ($13.35 + $27.33) = **$81** a kiosk. Pasternack: 2 × $69.84 = $140.

## 5. Tools

- **kicad-happy `bom` (`bom_manager.py analyze --recursive`).** After fix round 1: 63 lines,
  134 parts, every line with an MPN (before it, 62 of 63, the gap being C23). The field convention found was MPN/Manufacturer,
  "names_canonical". There are no DigiKey, Mouser, LCSC or element14 PN columns: PCBWay
  sources by MPN.
- **kicad-happy `pcbway`.** The column set in `carrier-bom-pcbway.csv`, and the 0.3 mm
  copper-to-edge rule in `carrier.kicad_dru`.

## 6. Notes for PCBWay

Send these with the order, besides U1's and J1's notes in §2.

- **The through-hole GND pads need heat.** The outer GND pours join them solidly, with no thermal
  relief (`connect_pads yes` in the routed board; only the inner planes have reliefs). Preheat the
  board, or use a hot iron with a large tip, and check that the solder fills the hole. U1 and
  every connector except J5 and J11 have such pads.
- **Solder the three fibre ports against a straight edge** (U16, U17, U18, and U22 where the layout puts it; R84). Before
  soldering, press each port's housing face against a straight-edge fixture laid along the
  board's left edge (x 76.0), so the three faces are in one plane, flush with the edge. Hold
  them there while soldering: the leads float about ±0.3 mm in their holes, and a port set back
  from the edge does not seat on the box wall.
- **The fibre ports' leads have a soldering limit, and the receivers' COMMON pins sit in GND
  copper.** U17's and U18's COMMON pins (3 and 7) are joined to the GND pour on both outer
  layers, with no relief, as above; U16, the transmitter, has no COMMON pin (its leads are on
  tracks). Broadcom limits the lead soldering cycle to **260 °C for 10 s, measured 2.0 mm from
  where the leads enter the case** (AV02-0176EN p.26, the HFBR-24x2Z receivers' absolute
  maximum ratings, note a; p.19 gives the transmitter the same 260 °C and 10 s). Solder all
  three, U16–U18, by **selective or wave soldering to that profile**, not by prolonged hand
  soldering: a hand iron held long on a pad in a pour, to fill the hole, can exceed it.
- **The job file's inner PadToPad and PadToTrack read 0.0; the board's inner clearance is
  0.2 mm.** `carrier-job.gbrjob` lists 0.0 for both on the inner layers. The cause is KiCad's
  job-file writer, not a rule: it takes the clearance of every pad on every layer other than
  F.Cu and B.Cu as an "inner" clearance, and U15's footprint (KiCad's stock
  `WSON-6-1EP_2x2mm_P0.65mm_EP1x1.6mm`) has two paste-only apertures over its exposed pad, with
  no copper and no net, for which no clearance rule applies, so it reports 0. Without those two
  apertures the same board's job file reads 0.2 (checked 2026-12-20). The board's clearance on
  every copper layer is 0.2 mm, which DRC enforces with no error. Quote the board at 0.2 mm.
  The rules that go below it are on F.Cu only: 0.125 mm between U2's own pads and between U20's
  (`sot553_pitch`), and 0.15 mm at the spark gaps (`camera_spark_gap`).
- **U19 is a QFN-24 with a centre pad (0.5 mm pitch).** X-ray or inspect its leads. Do not program it.
- **U21 is the SN74LVC1G97** (six leads), never the 1G57, 1G58 or 1G98.
- **No substitute for the SMA jacks** (J8, J12; Würth 60312002114503) except Cinch
  142-0701-201, which has the same hole pattern.
- **Send a photo of U1, from above, before shipping**, with the silkscreen's corner mark in view: U1's lower left corner, the one nearest the STOP port, with the board's name upright.
- **Panel rails.** FID1 is 2.2 mm from the board's top edge, FID2 2.4 mm from its right edge and FID3 2.5 mm from its left one, too near for a machine that grips the board: add rails of 5 mm or more, with fiducials of your own if you need them. Two USB-C receptacles (J2, J14) stand 0.6 mm over the bottom edge, and the four fibre ports 14.6 mm over the left one, so cut those rails free there. Fit the ports after the panel is broken up.
- **Solder mask, as drawn.** The openings in the files are already wider than the pads: 0.05 mm on each side; 0.045 mm at J2, J14 and U15; 0.06 mm at U19, but 0.038 mm at its centre pad; 0.024 mm at U2 and U20. **Don't widen them again.** Every web is then 0.10 mm (4 mil) or more. U2's and U20's pads are 0.15 mm apart, which is closer than your table gives for a 4 mil web: if you can't hold it there, tell us before you make the boards; don't remove the web unasked. The two spark gaps SG1 and SG2 are open on purpose.
- **U19's centre pad has a tented ground via in it** (0.3 mm): it is covered from below. Don't fill it.

## 7. Before paying

1. The quote says 4 layers, 1.6 mm, ENIG, **outer copper 1 oz and inner copper 1 oz**, 5 boards,
   1 of them assembled.
2. The PGA2350's headers are on its underside, the short 2.54 mm tails pointing down, away from
   the module. Pad A1, the corner next to GP0/GP1/GP2, is marked on the module before it is sent.
3. J1 is on the **bottom** in PCBWay's preview, and its pin 1 (the square pad, at (108.37, 104.77)) is where the board has it: **look at J1's side and turn in their preview before paying.** KiCad's file gives a bottom part's turn as the board does. PCBWay's help page says positions are read from the top for both sides, but not which way a turn counts, how a part lies at 0 degrees or where its pin 1 is then, so the file alone doesn't settle it.
4. D1, U11, the clamps and other diodes (D5–D16) and the ICs are turned as on the board in PCBWay's preview.
5. Stock on the day: R49 (349 on 2026-12-07), J1 (165) and the SMA jacks (2 000 on 2026-12-13).
6. The fibre parts (R77, R79, R125): U16, U22, U17 and U18 (HFBR-1414TZ ×2, HFBR-2412TZ ×2) are **through-hole**,
   marked THT on PCBWay's BOM and **assembled by PCBWay**; only U1 is consigned. U15 (TPS7B8150),
   U19 (CP2105) and J14 (the second USB-C) are surface-mount. The quote still says 5 boards,
   1 assembled.
7. Off the board, for the fibre ports: **ST dust caps for U17 and U18, opaque (metal or black),
   never clear** (DSTCP-ST ×2; a clear cap lets room light read as "armed, idle"), four C&K
   472706201 nuts, a duplex and two simplex 50/125 ST-ST cords, and the USB cable for J14 (USB-A end to
   the kiosk PC). Two BNC feedthroughs and two cables, not four.
8. **The owner's items before the order** (wl.yaml `next`; none can be done from this repository):
   - the **UNVERIFIED rows** of §3 and §4 (TPS7B8150QDRVRQ1, HFBR-2412TZ,
     FODSTC50-03): read each product page for status and stock before paying;
   - the **fibre cord lengths**, assumed to be 3 m (FODSTC50-03 and its simplex mate), inside
     wl-xreward's 100 m and two-mating corner;
   - the **B5 caliper**: the PGA2350's underside parts against the 2.54 mm header insulator
     (§1's B5, `bringup.md`);
   - the **back box**: its wall at most **2.81 mm** with the C&K nut alone (otherwise buy the
     HFBR-4411Z hardware, wl-xreward's R-L96), the **rebate** where the board's edge meets the wall
     (`floorplan.md` §8), and **seven floor posts** (H6, H8 to H13).
9. **The ST dust caps, on arrival:** black and opaque, never clear. DSTCP-ST is the choice;
   **FOC-STMSC (metal) is the fallback** (`docs/bench-day.md` step 1).
