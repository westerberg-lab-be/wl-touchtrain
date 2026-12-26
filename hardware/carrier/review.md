# Carrier schematic review (plan Task 12)

> **Since ruling R77 (2026-12-19) J6, J7, R31, R33, R34 and D2 to D4 are off the board** (the
> reward, witness and status links are fibre; `docs/rulings.md` R77, R79, R81). Findings below that
> name them (K1, EP-AUD, the BAT54S on the witness, DOSE_BNC and WITNESS_BNC) are the review as it
> stood at Task 12 and are kept as history.

The whole-board gate before layout (Task 13). It covers the schematic only: there is no PCB
yet. Each finding has one of these dispositions:

- **fixed**;
- **explained**: not a defect, with the reason;
- **deferred to Task 13**, with the reason;
- **open**: needs a circuit decision that this task may not make. These are listed again at
  the end.

No circuit was changed in the first pass of this task. Fix round 1 (rulings R46, R47, R48)
fitted ESD protection at every conductor that leaves the board (K1, K2, J11). Fix round 2
(rulings R49, R50, R51) put 1 kΩ between `PD_K` and the OPA376's −IN, moved `LICK_RAW` to the
T08LC, and made the camera's common-mode strike a Task 13 layout requirement. The figures
below are from those rounds.

## 1. What was run

| Check | Result |
|---|---|
| `tests/test_netlist.py`, `tests/test_pin_maps_agree.py` (the netlist contract) | 43 pass |
| `kicad-cli sch erc` (root, every sheet) | 0 errors, 0 warnings (earlier tasks; unchanged) |
| kicad-happy `analyze_schematic.py` 2.1.0 | 123 components, 148 nets. 73 findings: 10 error, 8 warning, 55 info (§2) |
| kicad-happy `analyze_emc.py` (schematic JSON only) | 0 categories checked (§3) |
| kicad-happy `simulate_subcircuits.py` (ngspice) | 20 subcircuits, 20 pass (§4) |
| `analyze_pcb.py`, `cross_analysis.py`, `analyze_thermal.py`, `analyze_gerbers.py` | not run: there is no `.kicad_pcb` and no Gerbers. Task 13. |
| Lifecycle audit, datasheet sync | not run: no symbol has an MPN property (see DS-001 / SS-001) |

The analyzer JSON was written to a scratch directory, not committed. It can be regenerated
with `python3 <kicad-happy>/skills/kicad/scripts/analyze_schematic.py
hardware/carrier/carrier.kicad_sch --output schematic.json`.

## 2. Schematic analyzer findings

Reference designators in §2–§4 are the first-pass analyzer's (commit 4408e2f). The fix rounds
added parts, and later references moved. U2 is now the TPD2E2U06, so every U from U2 on in
pi_mcu and after is one higher. D references moved with the ESD parts. In sensors and scales,
every R from R40 on is one higher: R40 is now R49's 1 kΩ, and the comparator's hysteresis input
is R41.

### Errors and warnings

| Rule | Finding | Disposition |
|---|---|---|
| DS-001 (error) | No `datasheets/` directory, and no MPN properties | **Explained; MPN fields deferred to Task 13.** The datasheets are cited per value in `hardware/datasheet-params.toml` (document, revision, URL, sha256) and in `part-selection.md`. The analyzer reads neither. MPNs are in each symbol's Value field (`SN74AHCT1G126DBVR`, `OPA376AIDBVR`, ...), not in an `MPN` property. As a result, every analyzer statement about a datasheet is a consistency check only. The datasheet checks are the sheet tests and `datasheet-params.toml`. |
| SS-001 (error) | MPN coverage 0/60 | **Deferred to Task 13.** The fab BOM (PCBWay) needs MPN and manufacturer properties. Task 13 adds them when it writes the fab outputs. Nothing about connectivity depends on them. |
| VM-001 ×8 (error) | ADC_CS_N, ADC_DRDY, ADC_MISO, ADC_MOSI, ADC_SCLK, ADC_SYNC_RST_N, LC_CS_N, LC_DRDY: "5.0 V / 3.3 V crossing without level shifter" | **Explained (false positive).** The analyzer puts U1 in a 5 V domain because its VB pad is on +5V. The RP2350's IOVDD comes from the module's own 3.3 V regulator (`pga2350.module_3v3_en_pullup_kohm` cites R4 to U1 AP7366 on Pimoroni's sheet 2), so these are 3.3 V to 3.3 V. Every MCU GPIO in use (0-25, 32-38) is FT (`rp2350.ft_gpio_first..last` = 0-39). See O2 for the two-regulator question this raises. |
| PU-001 | U1 3V3_EN has no pull-up | **Explained.** The module carries a 100 kΩ pull-up from VB to 3V3_EN (`pga2350.module_3v3_en_pullup_kohm`). pi_mcu leaves the pad open on purpose. |
| RS-001 | +12V, VIN_12V_RAW, VIN_12V_FUSED have no declared source | **Explained.** The source is the external 12 V supply on J4. No IC has a power_in pin on these nets, so ERC needs no driver. The contract forbids PWR_FLAGs (`test_no_power_flags_or_power_symbols_anywhere`): a flag is a second driver, and it can hide a missing one. |
| RS-001 | VBUS_HOST has no declared source | **Explained.** The host supplies it through J2. It feeds only the 47k/68k divider (`test_vbus_host_never_joins_plus_5v`). |
| RS-001 | VBUS_SENSE has no declared source | **Explained (false positive).** VBUS_SENSE is a divider output into GPIO25, not a rail. The analyzer matched the name "VBUS". |
| UC-001 | No decoupling capacitor on VBUS at J2 | **Explained.** The carrier is self-powered. VBUS_HOST powers nothing: it is a sense input drawing 46 µA (pi_mcu docstring, ruling R34). There is no load to decouple. |
| UC-002 | No ESD/TVS on VBUS at J2 | **Fixed (K2 for the data lines; ruling R75 for VBUS, the user's decision, Task 13).** A TPD2E2U06DRLR clamps USB_DP and USB_DM at J2. VBUS_HOST feeds only the 47k/68k divider into an FT pad (`rp2350.vpin_ft_*`). The first disposition gave it no clamp because a strike "meets 47 kΩ before the pad", but R21 sat about 80 mm away by U1, so the strike crossed the board on VBUS_HOST first. R75 takes both measures. **The clamp:** D14, a Bourns CDSOD323-T08LC (bidirectional TVS, SOD-323) from VBUS_HOST to GND at J2 (`cdsod323_t08lc`, CDSOD323-TxxLC data sheet REV. 04/25/23, p.1): VWM 8.0 V, above USB's 5.25 V VBUS (5.5 V worst case), so it does not conduct in use; VBR ≥ 8.5 V at 1 mA; ≤ 2 µA at VWM; 13.4 V max at 1 A; 18.3 V typical at 15 A (8/20 µs); ±8 kV contact (IEC 61000-4-2); 350 W. It is the part already on J6, J10.3 and J12, so the BOM gains a fifth of an existing line (D2, D8, D9, D13, D14). The ESD321 does not fit: its VRWM is 3.6 V (`esd321.vrwm_v`, §5.6), below VBUS, so it would conduct from a 5 V host. **R21 at J2:** the divider's top (47 kΩ) sits beside D14, so the long run to GPIO25 is VBUS_SENSE, behind both; R22 (68 kΩ) stays by U1. Routed as the other clamps are (R46): J2's VBUS pads meet D14's line pad first with no via, and D14's GND pad has its own via (`test_vbus_host_meets_its_clamp_d14_first_and_r21_sits_at_j2`). The clamp is added by `hardware/gen/gen_carrier_pi_mcu.py`; `test_vbus_host_reaches_only_the_receptacle_and_the_sense_divider` now admits exactly the receptacle's four pins, R21 and D14's line pin (its other pin GND). |

### Info findings worth a disposition

| Rule | Finding | Disposition |
|---|---|---|
| DO-DET | "IC U1 missing decoupling on VBUS_SENSE" | **Explained (false positive).** GPIO25 is an input, not a supply pin. |
| RC-DET | R40/C10 "RC filter at 723 kHz" | **Explained (false grouping).** R40 is the comparator's 10 kΩ hysteresis input and C10 is the TIA's Cf. They share only the PD_TIA node and do not form a filter. The pd_comp SPICE tests cover the real dynamics. |
| RC-DET | RV1/C12 at 159 Hz | **Explained.** This is the intended 100 nF on the comparator threshold (`design.pd_vth_cap_nf`). |
| RC-DET | R56/C19 at 15.9 kHz | **Explained.** This is the ADS131M02 antialias filter (SBAS853A Fig. 9-1, 1 kΩ / 10 nF). The analyzer takes one 1 kΩ. The differential corner, with 2 × 1 kΩ, is 7.96 kHz. |
| RC-DET | R58, R59 with C23–C26 | **Explained.** This is the ADS1220 input filter: 2 × 1 kΩ (R58, R59), CDIF 0.94 µF (C23 ∥ C24, two 0.47 µF C0G, ruling R56), CCM 100 nF each (C25, C26). The differential corner is 1/(2π · 2 kΩ · (0.94 µF + 50 nF)) = **80 Hz**, inside SBAS501D §9.1.2's 20–200 Hz, as the scales docstring states; CDIF/CCM = 9.4 (R56). The analyzer pairs the parts singly (1 kΩ with one 0.47 µF: 339 Hz; with 100 nF: 1.59 kHz), which is not the circuit. Before R56 (Task 12): CDIF 1 µF, 76 Hz, and the analyzer's single pairing gave 159 Hz. |
| VD-DET | R17/R18 (33 Ω / 10 kΩ), R31/R32 (100 Ω / 47 kΩ), R55/R54 | **Explained.** These are not dividers. Each is a series resistor followed by a pull-down, or a filter resistor behind the ch1 divider. SPICE: ratio 0.997 and 0.998. |
| VD-DET | R21/R22, R37/R38, R53/R54 | **Explained.** These are the intended dividers: VBUS_SENSE at 0.591 (R34), PD_BIAS at 0.388 V, and ch1 at 0.211 (≈ 1/4.74 unloaded; 4.98 with the ADC's input in parallel, scales docstring). |
| VD-004 | R22 (68k) package over-designed (0.4 mW in 0603) | **Explained.** All the 0603s are one size by choice. No action. |
| EP-AUD | J12 (MASS IN; a BNC then, SMA since R76): full coverage | Expected: the CDSOD323-T08LC TVS (ruling R42). |
| EP-AUD | J6, J7, J8 (dose, witness and barcode BNCs): none | **Fixed (K1).** A CDSOD323-T08LC on J6, an ESD321 on J7 and J8. |
| EP-AUD | J9 (photodiode): none; J10 (front module): partial | **Fixed (K1).** An ESD321 on PD_K, PD_BIAS and LICK_RAW; a CDSOD323-T08LC on FM_5V. |
| EP-AUD | J2 (USB): none | **Fixed (K2).** TPD2E2U06DRLR on USB_DP and USB_DM. |
| EP-AUD | J1 (Pi header), J3 (SWD) | **Explained.** J1 is board-to-board inside the enclosure. J3 is a bench debug header. |
| EP-AUD | J11 (camera): none | **Differential strike: fixed (ruling R46). Common-mode strike: deferred to Task 13 as a layout requirement (ruling R50).** The first pass called this "explained" because the barrier's rating is the TLP291's. That was wrong. **The ratings:** the TLP291's guaranteed isolation is BVS 3750 Vrms for 1 minute (p.3, Note 3; `tlp291.bvs_min_vrms_1min`), about 5.3 kV peak. Its highest permissible transient overvoltage is VTR 6000 Vpk (the EN 60747 isolation characteristics table, `tlp291.vtr_vpk`). That table is stated for the EN 60747-5-5 Option (V4) parts; the fitted TLP291(GB-TP,SE is not a V4 part, so for it the figure is indicative, not certified. Its 10 kV figure is a typical, for 1 s, in oil (`tlp291.bvs_typ_v_1s_oil`), not a rating. **Differential:** a CDSOD323-T24LC now sits across the pair, CAM_IN_P to CAM_IN_N, at the connector. It is bidirectional, VWM 24 V (the input's maximum), VBR ≥ 26.7 V, 43 V at 1 A and 56 V typical at 6 A (8/20 µs). At an ESD current its clamp rises further: about 80–100 mA through the 1 kΩ for tens of ns. That is inside the LED's 1 A pulsed IFP (p.3) and the BAT54's 600 mA IFSM, so the conclusion holds: the LED and the BAT54 survive the strike. Across the pair the input stays floating, and the isolation walk still passes. **Common mode:** a strike on both conductors at once, against carrier GND, puts about 7.8 kV across the barrier from an 8 kV contact discharge (the re-review's figure: the floating input's stray capacitance to ground is small beside the barrier's). That exceeds VTR 6000 Vpk. Where the barrier then breaks down is not designed, and it could land on U12 (CAM_FRAME's buffer, now U12) and reach a Pi GPIO. **No part is added (R50).** The fix is a PCB spark gap from CAM_IN_P and from CAM_IN_N to carrier GND, about 0.2 mm, at the connector. A gap that size fires well below 6 kV, conducts nothing in normal use, and keeps the input floating. See §4 and §8. |
| EP-AUD | J5 (light), J13 (load cell): none | **Deferred to Task 13.** J5's three sink lines go to AO3400A drains (30 V VDS, `ao3400a.vds_max_v`). J13's signals sit behind 1 kΩ + 100 nF CCM, and its EXC+ is +3V3 itself (O3). Neither cable leaves the kiosk enclosure. Task 13 decides on the connector-area ground and stitching. Neither is a schematic defect. |
| EP-AUD | X1 (CDC6C oscillator): none | **Explained (false positive).** The analyzer classified the oscillator as a connector. |
| LS-DET, PD-DET, AD-DET, TR-DET, DI-DET, PR-DET, DC-DET | Detections | Informational; they match the design. AU-DET calls the TLV3201 an "audio codec": a misclassification with no effect. |
| LC-007 | Lifecycle audit not run | **Deferred to Task 13**, with the MPN properties (SS-001). |

## 3. EMC analyzer

`analyze_emc.py` run on the schematic JSON alone reported 0 findings, with **0 categories
checked**. Every one of its 44 rules needs PCB geometry. Its 100/100 score therefore means
"nothing measured", not "low risk".

**Deferred to Task 13**, to run once `carrier.kicad_pcb` exists. These are the inputs from the
schematic that the layout must carry:

- ADC_CLK: 8.192 MHz from the CDC6C's 50 Ω output with no series termination (scales
  docstring, SNAS843D Fig. 8-1). Keep it short and on an inner layer if there is one.
- SPI0 at 9.375 MHz (ruling R31). The MISO flight time must be ≤ 10 ns (K11).
- The code bus: 17 lines with 33 Ω at the MCU end. Edges run up to the PIO's rate.
- USB full speed (USB_DP, USB_DM): TPD2E2U06DRLR at J2 (1.9 pF max per line); no common-mode
  choke.
- ESD clamps (R46) at J6-J11 and J2: Task 13 places each within a few mm of its connector pin,
  with its ground pad straight to the plane at the shell.
- **The camera's spark gaps (R50, a Task 13 requirement).** Two PCB spark gaps of about
  0.2 mm, one from CAM_IN_P and one from CAM_IN_N to carrier GND, at J11. They limit a
  common-mode strike below the TLP291's 6000 Vpk VTR, so the barrier never breaks down at an
  undesigned point. They are copper only: no netlist change, no part. Solder mask must be
  open over the gap.
- **The 1 kΩ on PD_K (R49).** Keep it next to the OPA376's −IN, with J9's ESD321 on the
  connector side. The `PD_INN` node (−IN, Rf, Cf, the 1 kΩ) stays small and guarded.
- Cables that leave the board:
  - the M12 to the front module (shielded, Phoenix 1407285 class);
  - Belden 8761 to the photodiode (drain on carrier GND only);
  - four coaxial lines (dose, witness, barcode, mass): SMA on the board, a cable each, and an
    insulated BNC bulkhead on the box (ruling R76). Their shells are the carrier's DGND;
  - the 12 V input (PTC, series Schottky and 10 µF only: no common-mode filter);
  - the light's four leads (switched at blink rates of hundreds of ms in `plat_light.c`, no PWM);
  - the camera pair (isolated);
  - the load-cell cable (spiral shield to GND on pin 5).
- Display backlight PWM ripple (K9).

## 4. SPICE (kicad-happy)

20 of 20 subcircuits pass. Every check passes trivially: the RC corners and divider ratios it
detects, the three AO3400A switches, and the decoupling impedance. The project's own SPICE
tests do the real work: `test_spice_pd.py` (pd_comp, pd_loop), `test_spice_reward.py` (dose
out, witness in) and `test_spice_ch1_esd.py`. They are unchanged and pass.

## 5. The netlist contract (what the tests now hold)

`hardware/gen/check_carrier_netlist.py` and the two test files read KiCad's own netlist of
the root schematic. They assert:

- **Pin maps.**
  - The Pi map equals the brief's dict.
  - Pi GPIO 18, 19, 21 and 26 touch nothing.
  - The MCU map, folded through the 33 Ω for GPIO 0-16, equals `firmware/target/pins.h`
    exactly, including VBUS_SENSE 25, LC_CS_N 23 and LC_DRDY 24, with every `PIN_*` define
    wired.
  - Every other MCU GPIO is unconnected.
  - The union of the five sheets' CONTRACT_NETS is exactly the plan's net table: 45 names,
    no name owned twice.
- **The dose path.** In a walk from every MCU net, the dose BNC is reached only through the
  74AHCT1G126. With the buffer removed it is not reached, and no copper-and-passives path
  reaches it either. Walking back from the BNC through passives gives only the 100 Ω and
  DOSE_5V, whose one driver is the buffer's Y. A committed negative control injects a
  resistor and confirms the check sees it.
  - Fix round 1: the signal walk also crosses from an input pin to the passive pins of its
    own unit, which is how a gate steers a channel. A negative control injects a FET with
    its gate on LIGHT_A and its channel from +5V to the BNC, and the walk now sees it.
  - Fix round 1: DOSE_5V and DOSE_BNC have their exact membership pinned by role
    (lib:part, value, pin; refdes shift between generations). DOSE_5V is the buffer's Y,
    the RWD_CMD tap's A and the 100 Ω. DOSE_BNC is J6's centre, the 100 Ω, the 47 kΩ and
    the T08LC. Any part the walk cannot see fails here.
- **Pulls**, as a union across sheets, folded through any series resistor ≤ 100 Ω:
  - STROBE: 10k down, on the Pi side;
  - DOSE_OE: 10k down;
  - DOSE_MCU: 10k down;
  - ADC_SYNC_RST_N: 10k down;
  - ADC_CS_N and LC_CS_N: 4.7k up each;
  - the three light gates: 10k down each;
  - VBUS_SENSE: the 47k/68k divider only, counted as 68k down and 47k up, since VBUS_HOST
    and FM_5V now count as pull-up nets beside +3V3 and +5V;
  - no opposing pull on any of them (negative control committed);
  - fix round 1: each pulled DC node's exact membership by role, so a pull hidden behind a
    series resistor over 100 Ω (STROBE → 1k → x → 4.7k → +3V3) still fails (negative
    control committed).
- **Rails.**
  - +12V reaches only J4, F1, D1, C (bulk), the light connector and the FET drains, and
    powers no IC.
  - Nothing that can exceed 5 V reaches the M12 or the photodiode connector.
  - VBUS_HOST reaches only VBUS_SENSE.
  - +3V3 has one power_out: the AP2112K.
  - +5V and GND have one each: the Pi header.
  - No other net has a power_out, and there are no power symbols or flags.
- **Isolation.** The camera connector's walk, through passives, diodes and the TLP291's LED
  side, stays on CAM_IN_P, CAM_IN_N and CAM_LED_A. A negative control shows that the same
  walk, with the opto treated as one lump, reaches GND. Fix round 1: the walk stops at IC
  pins, so the three nets also have their exact (part, pin) membership pinned: J11, the
  1 kΩ, the 4.7 kΩ, the BAT54, the T24LC and the TLP291's pins 1 and 2.
- **Labels.** Every global label on every sheet joins at least two nodes. No named net has a
  single node; the documented exceptions are none.
- **carrier.net.** `hardware/carrier/carrier.net` is exported fresh in the test and compared,
  so a stale copy fails. Fix round 1 (ruling R48): `check_carrier_netlist.py` writes it
  normalised, without the export date and with the source path relative to the repository.
  The `tool` line ("Eeschema 10.0.5") is kept and pinned in the test, so a KiCad upgrade is a
  deliberate edit. No tracked file names a local home directory (tested).

## 6. Known gaps carried from earlier task reviews

| # | Gap | Disposition |
|---|---|---|
| K1 | No ESD protection on our three reward BNCs (J6 dose, J7 witness, J8 barcode), on PD_K or on LICK_RAW. The BAT54S on WITNESS_IN (and on LICK_IN) steers a strike into +3V3, and the AP2112K cannot sink current. | **Fixed (ruling R46).** The first pass's figures were: an 8 kV contact discharge is 1.2 µC; it would lift +3V3 about 0.34 V; and the BAT54S would see about 19 A. Each line now has a clamp at its connector, cited in `datasheet-params.toml` with a sha256. **J6 dose:** a CDSOD323-T08LC, VWM 8 V, above the 5.25 V the buffer can reach; it clamps 13.4 V at 1 A. **J7 witness, J8 barcode, PD_K, PD_BIAS:** a TI ESD321DYAR, VRWM 3.6 V at ≤ 50 nA across temperature, 1.1 pF max, holding voltage 5.1 V (so a strike cannot latch it on), 6.8 V at 16 A TLP. Behind the ESD321, the 100 Ω passes (6.8 − 3.6) V / 100 Ω ≈ 32 mA into the BAT54S, inside its 300 mA IFRM. **FM_5V and LICK_RAW:** a T08LC. LICK_RAW had an ESD321 in fix round 1. Ruling R51 moved it: LICK_RAW (M12 pin 5) and FM_5V (pin 3) share the cable, and a short between them would hold an ESD321 (VBRF 4.5 V min) in breakdown through the polyfuse, at up to about 0.7 W in a SOD-523. The T08LC (VWM 8 V) stays off at 5 V. The lick front end itself tolerates 5 V on LICK_RAW (`test_the_lick_front_end_tolerates_5v_on_lick_raw`): see §8 for what the short costs +3V3. **PD_K behind 1 kΩ (ruling R49):** with no series resistor, the OPA376's −IN diode conducts from about V+ + 0.5 V, below the ESD321's VBRF, and took roughly 0.6–1.5 A of an 8 kV strike, against a 10 mA absolute maximum (SBOS406G §6.1). The 1 kΩ from `PD_K` to −IN (Rf and Cf on the −IN side) bounds it. At the IEC 8 kV first peak with its +15 %, the ESD321 clamps at about 9.2 V positive and 8.4 V negative (16 A TLP figures carried up the published RDYN). That gives 5.4 mA powered, 8.7 mA unpowered and 7.9 mA negative (`test_the_series_resistor_bounds_the_in_minus_current_at_the_clamp`). **SPICE with the clamps' capacitance and leakage:** dose bounded 0.612 mA, with a 32 µA hot TVS leakage (ASSUMED: Bourns gives 2 µA at 25 °C only, ×16); 0.613 mA without; > 0.5 mA, and even 1 mA of leakage leaves it above. Dose OE-released 0.3 nA (< 10 µA). Witness released HIGH at 66 °C: 2.990 V (−0.5 mV, against VT+ 2.74 V); its LOWs are unchanged (the clamp can only draw the line down). PD loop: 80.9° with the clamps in fix round 1, 49.1° at 25 m. With R49's 1 kΩ it is 121° at 2.3 m and 119° at 25 m. The resistor adds a signal pole of 0.42 µs at 2.3 m and 3.8 µs at 25 m. The edges now come 5.7 µs (2 µA) and 4.3 µs (10 µA) after the light, and 11.6 µs at 25 m, still the same each way. PD_K leakage: 50 nA × 200 kΩ = 10 mV on PD_TIA. If the rig is commissioned with none and run with all of it, the dark side's room to the band falls from 0.275 V to 0.265 V, the lick margin is 0.115 V (≥ 0.1 V; the bench gives 0.160 V with R49), and the two latencies skew by 0.6 µs. PD_BIAS: 50 nA × 882 Ω = 44 µV. The ch1 window is untouched: its J12 TVS was already there and nothing on ch1 changed (`test_spice_ch1_esd.py` passes). |
| K2 | No USB ESD (J2: USB_DP, USB_DM, VBUS_HOST) | **Fixed (ruling R46).** TI TPD2E2U06DRLR at J2, IO1 on USB_DP and IO2 on USB_DM, GND pin 4: 1.5 pF typical and 1.9 pF max per line, nothing at 12 Mb/s full speed; 0.03 pF line to line; VRWM 5.5 V; 10 nA at 2.5 V; ±25 kV contact (SLLSEG9C §6.2, §6.5). The netlist walk treats its two lines as separate clamps to GND, not as one node. For VBUS_HOST, see UC-002. |
| K3 | The ADS1220 Kelvin reference (REFP0/REFN0 routed from the load-cell connector's EXC pins) exists only as a note | **Fixed at Task 13.** LC_REFP and LC_REFN are their own nets, tied to +3V3 and GND by NetTie_2 NT1/NT2 placed on J13's EXC pads (`test_loadcell_connector_excitation_is_the_ads1220_reference`, `test_the_reference_net_ties_sit_on_the_load_cell_connectors_excitation_pins`). DRC now enforces the join: a reference fed off the plane is a short between two nets. floorplan.md §5. |
| K4 | The CDC6C footprint is a stand-in (`Oscillator_SMD_Abracon_ASE-4Pin_3.2x2.5mm` for TI's DLE land pattern) | **Fixed at Task 13.** `wl-xarcade:TI_DLE0004A_VSON-4_2.5x3.2mm`, drawn from SNAS843D p.56 (4225945/C 08/2025): 0.6 × 0.7 mm pads at ±0.8, ±1.05, NSMD. The stand-in's pads were 1.3 × 1.1 mm in landscape, about four times TI's area. `test_the_oscillator_is_on_tis_dle0004a_land_pattern`. |
| K5 | The BAT54W symbol stands in for a single BAT54-7-F in SOT-23 (D4) | **Explained.** The pin numbering is the same (1 A, 2 NC, 3 K; `bat54s.pins_sot23_bat54`, DS11005 p.1), and the footprint is SOT-23. The netlist and `test_sheet_sensors.py` hold the numbering. Task 13: the part (D12; the numbering moved at R46) carries MPN BAT54-7-F, Diodes Incorporated, in the schematic and the BOM. |
| K6 | Two identical 2-pole MC 1,5/2-G-3,81 connectors (J4 12 V in, J11 camera) can be mis-mated | **Fixed at Task 13.** J11 is now Phoenix MSTBA 2,5/2-G-5,08 (1757242), whose plug MSTB 2,5/2-ST-5,08 is 5.08 mm pitch (phoenix-1757019.pdf: "MSTB 2,5/...-ST-5,08 with MSTBA 2,5/...-G-5,08"); J4's plug MC 1,5/2-ST-3,81 is 3.81 mm (phoenix-mc-1803zzz.pdf). Neither plug enters the other's header. Both are labelled on the silkscreen ("12V IN", "CAMERA"). `test_camera_connector_is_a_different_pitch_from_the_12v_input`, `test_j4_and_j11_have_different_pitches`. |
| K7 | The XLR mating plug's shell must not link pin 1 (the drain): it is the duplex ground contact | **Carried into the order and assembly notes at Task 13** (`procurement-check.md` A3; `carrier-bom-order.csv`, the NC3MXX line). The plug ordered is Neutrik NC3MXX. Its datasheet (17.06.2025; sha256 0e6c7403…fb92a0) gives a zinc die-cast, nickel-plated shell and solder-cup contacts, and its text mentions no shell, ground or pin-1 contact. So nothing in the part links them, and the cable builder must not add a link. Still a cable-build step, not a board item. |
| K8 | The RP2350-E9 10 kΩ pull-down is moot on A4 | **Explained.** part-selection.md s2: "The RP2350-E9 erratum (pad leakage with the pull-down enabled) applies to stepping A2 only and is fixed in A3. The module carries A4." No external pull-down is fitted against it. The default-state pulls this board needs are the ones in §5, and they are asserted. |
| K9 | Backlight PWM ripple | **Deferred to Task 13 and the bench.** It couples into PD_K: keep PD_K short, guarded and away from the display connector, per the sensors-sheet layout notes. The bench measures PD_TIA ripple with the backlight at its operating PWM duty. It is not a netlist property. Task 13: floorplan.md §5 carries the layout part (PD_K short, guarded, over unbroken In1; 39 mm from LICK_RAW). |
| K10 | The 2×20 header must be mirrored, because it mounts under the Pi | **Resolved at Task 13, premise corrected.** The carrier is a HAT+ above the Pi, with J1 on its bottom side (floorplan.md §2). Seen from above, pad n is then over the Pi's pin n: KiCad's socket flipped to B.Cu, as KiCad's RaspberryPi-HAT template places it. `test_the_40_pin_socket_is_on_the_pi_header_grid_and_on_the_bottom_side` checks all 40 pads and DRC finds no footprint mismatch. |
| K11 | The ADS131M02 MISO path must be ≤ 10 ns | **Placed at Task 13; a routing rule.** U13 and U14's DOUT are within 60 mm of GP32; the DRC rule `adc_miso_length` caps the routed net at 150 mm (< 1.1 ns). floorplan.md §5. Bench row 7 stands. |

## 7. Observations from the cross-sheet review (not analyzer output)

- **O1. Pi GPIO0/1 (CODE0/CODE1) during the Pi's boot. Explained (ruling R47), with a
  configuration requirement and a bench row.** GPIO0/1 are ID_SD/ID_SC.
  - The HAT+ Specification (build 2024-12-05) reserves them for an ID EEPROM and its
    3.9 kΩ pull-ups (§2.3, IMPORTANT box). Its Chapter 3 says the firmware probes them for
    an EEPROM at boot. So the contention is real unless the probe is turned off.
  - `config.txt`'s `force_eeprom_read=0` turns it off: "prevent the firmware from trying to
    read an I2C HAT EEPROM (connected to pins ID_SD & ID_SC) at power up".
  - Only Pi 5 bootloaders from 2025-08-20 on stop the early scan as well. The `rpi-eeprom`
    firmware-2712 release notes for that date say the setting "does not prevent an early
    scan to see if such an EEPROM exists", and that the release makes it "cut all HAT I2C
    probing off at the knees".
  - `dtparam=i2c_arm` and `i2c_vc` must stay off: those buses are on GPIO2/3 and GPIO0/1,
    which carry code bits.
  - `gpio=16=ip,pd` in `config.txt` (ruling R54), and no pull-up on GPIO16 (STROBE): against the 10 kΩ pull-down, RP1's 37 kΩ minimum pull-up
    puts STROBE at 0.70 V, against VIL 0.8 V (Raspberry Pi documentation, "GPIO on
    Raspberry Pi", RP1 voltage specifications). wl-sync sets no pad bias (its
    `wl_sync/rp1/backend.py:1343`, libgpiod AS_IS), so config.txt sets it; bring-up checks
    `pinctrl get 16`.
  - The settings, with their sources, are `firmware/README.md` "Recorder configuration (CM5 on the CM5 IO Board)", formerly "Recorder Pi configuration".
    Bench row 15 checks them: a logic analyser on header pins 27 and 28 across a warm
    `reboot`, with the MCU holding word 0x0003. Pass: no I²C activity.
  - No circuit change.
- **O2. Two 3.3 V regulators.** The RP2350's IOVDD comes from the module's regulator. The
  ADCs, buffers, comparator and oscillator are on the carrier's AP2112K. Both run from the
  Pi's +5V. **Explained.**
  - Steady state: each holds about ±1.5 %, so the two differ by at most about 0.1 V. That is
    inside the ADCs' DVDD + 0.3 V input limit.
  - During ramps, carrier outputs into the MCU (ADC_DRDY, ADC_MISO, LC_DRDY, WITNESS,
    BARCODE) land on FT pins, which tolerate 3.63 V with IOVDD at 0 V
    (`rp2350.vpin_ft_max_v_iovdd_0v`).
  - MCU pads are inputs with pull-downs until firmware runs, and the CS pull-ups go to the
    ADCs' own rail.
  - Bench row worth adding (Task 14): scope both rails at power-up.
- **O3. The load cell's EXC+ is +3V3 itself, on J13 pin 1.** A short in the load-cell cable
  pulls down the whole +3V3 rail, which feeds every buffer and ADC, until the AP2112K's
  current limit acts. **Explained.** The measurement is ratiometric: EXC must be REF (scales
  docstring), so a series element would put its drop into the reading. The cable stays
  inside the enclosure. Noted for Task 13 so that the connector is not placed where a
  mis-plugged cable is likely.

## 8. Open items for the controller

K1, K2 and O1 were closed in fix round 1. Fix round 2 closed the PD_K strike current (R49) and
placed the camera's common-mode strike with Task 13 (R50). Fix round 3 closed the LICK_RAW
short (R52). Left:

1. **Done at Task 13 (layout): the camera's spark gaps.** SG1/SG2 (`wl-xarcade:SparkGap_0.2mm`) at J11, 0.20 mm, mask open; DRC rules `camera_barrier` (2.5 mm) and `camera_spark_gap`. floorplan.md §5. Original requirement: **Task 13 requirement (R50): the camera's spark gaps.** About 0.2 mm, CAM_IN_P and
   CAM_IN_N each to carrier GND, at J11, mask open. Without them, a common-mode 8 kV strike puts
   about 7.8 kV across the TLP291, above its 6000 Vpk VTR, and the breakdown point is
   undesigned. Not a netlist item: Task 13's layout review must check that they exist.
2. **A short from FM_5V to LICK_RAW in the M12 cable. Fixed (ruling R52).** LICK_RAW's series
   resistor is now 1 kΩ (was 100 Ω). The short back-feeds at most (5.25 − 3.25) V / 1 kΩ =
   2.0 mA through the BAT54S, with the diode drop taken as 0 (about 1.7 mA at 0.3 V), plus
   0.2 mA through the 10 kΩ pull-up: ≤ 2.2 mA into +3V3, against about 20 mA at 100 Ω. LICK_IN
   stays within 0.40 V of +3V3 (DS11005 VF at 10 mA, bounding 2 mA), inside the LVC1G17's 5.5 V input.
   The lick edge is unaffected. 1 kΩ × 27.5 pF (the buffer's CI 4.5 pF typical, the BAT54S at
   2 × 10 pF max, 3 pF of trace assumed) is 28 ns, against a beam break of milliseconds. The
   LOW moves 7 mV (7 µA of leakage). A strike that the T08LC clamps at 13.4 V puts ≤ 10 mA into
   the BAT54S (`test_the_lick_series_resistor_leaves_the_edge_and_the_low_alone`).
3. **Done at Task 13: pad 1 is GND on D3, D5, D6 and D7** (`test_the_esd321_pad_1_is_gnd`; KiCad's D_SOD-523 draws its band at pad 1). Original item: **The ESD321's pad 1 at layout.** Every clamp is drawn with KiCad's two-pin `Device:D_TVS`,
   whose pins are numbered, not polarised. The ESD321's pin 1 is GND and pin 2 is IO
   (`esd321.pins_dya`, Table 4-2). Task 13 must check the SOD-523 footprint's pad 1 against it.

## 9. EMC pre-compliance (Task 13, kicad-happy `emc`)

### Revision 2, on the routed board (2026-12-26)

The same three commands on revision 2's schematic and `routed/carrier.kicad_pcb`. **149 findings (41 errors, 95 warnings, 13 info), score 0/100**; revision 1 had 137. The
score counts findings and does not weigh them. "Measured" means again on the board file with KiCad's geometry. The two runs below it are revision 1's.

| Rule | Findings | Disposition |
|---|---|---|
| GP-001 (31 errors, 56 warnings) | Plane cover under tracks | **By design at the camera** (its barrier keeps every plane away). **Accepted elsewhere.** Measured: no track of another net runs more than 2.05 mm without In1's GND under it (the light's three lines and 12 V, in the ring of a pad's own hole). In1 has no split and no track. |
| RP-001 (1 error, 14 warnings, 7 info) | Layer changes with no GND via within 1 mm | **Accepted; a real weakness, as in revision 1.** Measured over 199 signal vias: 16 have a GND hole within 1 mm, 72 within 2 mm, 115 within 3 mm, 156 within 5 mm; the median is 2.6 mm and the worst 17.6 mm. If the board fails a scan, look here first. |
| CK-001, CK-003 (7 warnings) | ADC_SCLK, ADC_CLK, MCU_SWCLK on outer layers or near a connector | **Accepted, and better than before.** ADC_SCLK is 45 mm with 1 via (it was 121.5 mm with 9) and passes 4.2 mm from J12's shell; ADC_CLK is 3.8 mm; MCU_SWCLK is idle in service. |
| BE-001 (1 error, 5 warnings) | Six nets near the board edge | **False positive.** Measured, the nearest of the six is 16 mm from the edge. |
| DC-002 (2 errors) | No capacitor near U16 and U22 | **False positive.** They are the reward and stop ports' LEDs, with no supply pin. The capacitors stand at their resistors: C29 and C30 at R60, C39 and C40 at R72. |
| DC-001 (5 warnings) | Capacitor a little far from U1, U2, U11, U17, U18 | **Accepted.** U1 carries its own, U2 is a clamp and U11 an optocoupler (as below). U17 and U18 have C31 and C32 (`test_placement.py` holds how near). |
| DP-001, DP-003, DP-004 (4 errors, 8 warnings) | Both USB pairs: skew, vias, outer layers; the camera pair | **Accepted.** Full speed, 12 Mb/s: 3.5 and 1.3 mm of skew are about 20 and 8 ps of an 83 ns bit. The camera's is an LED loop. |
| IO-001, IO-002, ES-002, EE-001 | J1, J3, J4, J5, J12, U2, resonances | **As below.** |

None of these calls for a change before the board is ordered.

### On the placed board (2026-12-07)

This was run on the placed, unrouted board. The commands were
`analyze_schematic.py carrier.kicad_sch`, then `analyze_pcb.py carrier.kicad_pcb --full`,
then `analyze_emc.py --market us`. It found 12 findings and scored 56.5/100. An unrouted
board has no tracks, vias or zones, so several rules could not run. The run on the routed board
is below; where the two differ, that one stands.

| Rule | Finding | Disposition |
|---|---|---|
| GP-002 (error) | No ground plane zones | **Routing.** In1.Cu is the solid GND plane (floorplan.md §5). Re-run after routing. |
| GP-001 (info) | No return-path data | **Routing.** It needs tracks. Re-run after routing. |
| VS-001 (warning) | No stitching vias | **Routing.** Stitching at ≤ 10 mm along the edges and around the connectors. Re-run after routing. |
| DC-001 (error) | Decoupling cap 8 mm from U11 | **False positive.** U11 is the TLP291 optocoupler. It has no supply pin: its pins are the LED's anode and cathode and the transistor's emitter and collector (`tlp291.pins`). C14 is U12's bypass. |
| DC-002 (error) | No capacitor within 10 mm of U1 | **Closed (fix round 1): no capacitor added.** U1 is the Pimoroni PGA2350 module, which carries its own 3.3 V regulator and the RP2350's decoupling (review VM-001). Its VBUS pad (A3) takes +5V from the Pi's header pins 2 and 4. Pimoroni's schematic (PGA2350 (PIM722), sheet 2/2, "LDO", generated 29/08/2024) puts C3 = 2.2 µF from VBUS to GND at U1 = AP7366EA-33SN-7's VIN, and Diodes' AP7366EA datasheet (DS43719 Rev. 1-2, Pin Descriptions, IN) asks: "Bypass to ground through at least 1µF MLCC capacitor". The module meets its own regulator's requirement on the module; the analyser cannot see inside it. |
| IO-001 (error) | J12 (mass BNC): no filtering | **False positive for ESD.** D13 (CDSOD323-T08LC) sits at J12's centre pin (`test_every_esd_part_and_bat54s_is_within_10_mm_of_its_connector_pin`). No ferrite is fitted, by design: ch1 is a precision analogue input behind 100 Ω + 82.5k/22.1k + the 1k/10 nF antialiasing filter. |
| IO-001 (error) | J13 (load cell): no filtering | **Explained** (EP-AUD above). The signals sit behind 1 kΩ + 100 nF C0G to GND and 0.94 µF C0G across (two 0.47 µF, R56), an 80 Hz filter. The cable stays inside the kiosk enclosure. Layout: J13's GND pins 2 and 5 go straight to In1 (floorplan.md §5). |
| IO-001 (info) | J1, J3, J4 | **Explained.** J1 is board-to-board onto the Pi. J3 is SWD, a bench connector that is empty in service. J4 is 12 V power, with PTC, series Schottky and 10 µF only (§3). |
| IO-002 (info) | J5 (light) has no GND pin | **Explained.** The light's return is its common +12V on pin 1: the three FETs sink R, A and G. No signal returns through GND. |
| EE-001 (info) | Cavity resonances 741 MHz and up | **Noted** for the lab. Nothing on the board runs near them (the fastest clock is 8.192 MHz; edges on the code bus are softened by 33 Ω). |

### On the routed board (2026-12-12; again 2026-12-13 with the SMA jacks)

The same three commands, with `analyze_pcb.py` on `routed/carrier.kicad_pcb`. **137 findings (32
errors, 95 warnings, 10 info), score 0/100.** The score counts findings and does not weigh them,
so more tracks give a lower score. The run with the SMA jacks (ruling R76) gave the same count
for every rule. GP-002 (no ground plane) and VS-001 (no stitching) no longer
appear. Where a rule's number looked doubtful it was measured again on the board file with KiCad's
own geometry; those figures are given as "measured".

| Rule | Findings | Disposition |
|---|---|---|
| GP-001, camera nets (3 errors) | CAM_IN_P, CAM_IN_N and CAM_LED_A have 0 % plane cover | **By design.** The camera barrier keeps every plane 2.5 mm away from them (floorplan.md §5; rulings R26, R50). They are an optocoupler's LED loop, not a clock. |
| GP-001, the rest (21 errors, 52 warnings) | 56–95 % plane cover | **Accepted.** Measured: the openings are pads' and vias' own holes in In1, and no single track crosses more than 2.0 mm without In1 under it. In1 has no split, no cut-out beyond the rule areas and no track. 87 % of the F.Cu signal length is over In1's GND, and 90 % of the B.Cu length is over In2's +3V3/+12V. **B.Cu's nearest plane is a power plane, not GND**, as in any build of this kind: its return current reaches GND through the bypass capacitors. |
| RP-001 (1 error, 17 warnings, 4 info) | Layer changes with no GND via within 1 mm | **Accepted; a real weakness, not a false positive.** Measured over 174 signal vias: 8 have a GND hole within 1 mm, 39 within 2 mm, 74 within 3 mm and 132 within 5 mm; the median is 3.3 mm and the worst 10.1 mm. The floorplan asks for stitching along the edges and at the connectors, not at each via, and the code-bus area has no room for a GND via at each. The busiest net, ADC_SCLK (9 vias, 121.5 mm), runs at 9.375 MHz at most (`firmware/target/adc.c`), and the code bus has 33 Ω in series. If the board fails a scan, look here first. |
| CK-001, CK-002, CK-003 (10 warnings) | ADC_SCLK, ADC_CLK and MCU_SWCLK on outer layers, long, or near a connector | **Accepted.** No signal may run on In1, and only R74's four may use In2. ADC_CLK is 3.8 mm long. MCU_SWCLK is idle in service. Measured copper to copper on 2026-12-13 with the SMA jacks (ruling R76): ADC_SCLK passes **0.87 mm from J12's centre pad** (MASS_BNC; 0.36 mm with the BNC) and 0.37 mm from its shell, 7.3 mm from J6's centre pad and 3.6 mm from its shell, 0.2 mm from J1 (board to board) and 8 mm from J3 (empty in service). LC_CS_N passes 0.95 mm from J12's centre pad (it was 0.20 mm) and 0.89 mm from J6's, and ADC_CS_N 0.89 mm from J6's. ADC_SCLK and LC_CS_N couple into MASS_BNC, whose cable could carry the clock out of the box. If the board fails a scan, or the mass channel shows SPI noise, look here. |
| BE-001 (8 warnings) | Eight nets 0.01–0.18 mm from the board edge | **False positive.** Measured to Edge.Cuts, the nearest of the eight (PD_BIAS) is 6.5 mm away and the rest are 8.3 to 23.7 mm. DRC's 0.3 mm edge rule also passes. |
| DP-001, DP-003, DP-004, USB | 3.3 mm of skew, two vias in USB_DM, outer layers | **Accepted.** The module's USB is full speed (12 Mb/s), where a bit is 83 ns and the skew is 19 ps. USB_DP has no via. |
| DP-001, DP-003, DP-004, camera and load cell | Skew, vias, outer layers | **False positive.** Neither is a high-speed pair: one is an optocoupler's LED loop, the other a bridge read at tens of samples per second behind an 80 Hz filter. |
| ES-002 (info) | One GND via near U2 | **Accepted.** U2's GND pin has its own via, as the clamp rule asks (R46). A second would halve about 0.5 nH. |
| DC-001, DC-002, IO-001, IO-002 | U11, U1, J12, J13, J1, J3, J4, J5 | **As in the table above.** Routing changes none of them. |
| EE-001 (info) | Cavity resonances from 699 MHz | **Noted**, as above. |

None of these calls for a change before the board is ordered. This is an analyser's estimate, not
a measurement: nothing here predicts that the board passes FCC Part 15.
