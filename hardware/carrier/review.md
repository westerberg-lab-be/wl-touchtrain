# Carrier schematic review (plan Task 12)

The whole-board gate before layout (Task 13). It covers the schematic only: there is no PCB
yet. Each finding has one of these dispositions:

- **fixed**;
- **explained**: not a defect, with the reason;
- **deferred to Task 13**, with the reason;
- **open**: needs a circuit decision that this task may not make. These are listed again at
  the end.

No circuit was changed in this task.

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
| UC-002 | No ESD/TVS on VBUS at J2 | **Open (known gap K2).** part-selection.md chose no USB ESD part. |

### Info findings worth a disposition

| Rule | Finding | Disposition |
|---|---|---|
| DO-DET | "IC U1 missing decoupling on VBUS_SENSE" | **Explained (false positive).** GPIO25 is an input, not a supply pin. |
| RC-DET | R40/C10 "RC filter at 723 kHz" | **Explained (false grouping).** R40 is the comparator's 10 kΩ hysteresis input and C10 is the TIA's Cf. They share only the PD_TIA node and do not form a filter. The pd_comp SPICE tests cover the real dynamics. |
| RC-DET | RV1/C12 at 159 Hz | **Explained.** This is the intended 100 nF on the comparator threshold (`design.pd_vth_cap_nf`). |
| RC-DET | R56/C19 at 15.9 kHz | **Explained.** This is the ADS131M02 antialias filter (SBAS853A Fig. 9-1, 1 kΩ / 10 nF). The analyzer takes one 1 kΩ. The differential corner, with 2 × 1 kΩ, is 7.96 kHz. |
| RC-DET | R57, R58 with C23, C24, C25 at 159 Hz and 1.59 kHz | **Explained.** This is the ADS1220 input filter (CDIF 1 µF, CCM 100 nF, 2 × 1 kΩ). The analyzer pairs the parts singly. The differential corner is 1/(2π · 2 kΩ · (1 µF + 50 nF)) = 76 Hz, as the scales docstring states. |
| VD-DET | R17/R18 (33 Ω / 10 kΩ), R31/R32 (100 Ω / 47 kΩ), R55/R54 | **Explained.** These are not dividers. Each is a series resistor followed by a pull-down, or a filter resistor behind the ch1 divider. SPICE: ratio 0.997 and 0.998. |
| VD-DET | R21/R22, R37/R38, R53/R54 | **Explained.** These are the intended dividers: VBUS_SENSE at 0.591 (R34), PD_BIAS at 0.388 V, and ch1 at 0.211 (≈ 1/4.74 unloaded; 4.98 with the ADC's input in parallel, scales docstring). |
| VD-004 | R22 (68k) package over-designed (0.4 mW in 0603) | **Explained.** All the 0603s are one size by choice. No action. |
| EP-AUD | J12 (MASS IN BNC): full coverage | Expected: the CDSOD323-T08LC TVS (ruling R42). |
| EP-AUD | J6, J7, J8 (dose, witness and barcode BNCs): none | **Open (known gap K1).** |
| EP-AUD | J9 (photodiode): none; J10 (front module): partial | **Open (known gap K1)** for PD_K and LICK_RAW. The analyzer counts F2 on FM_5V. It does not count the BAT54S behind LICK_RAW's 100 Ω. |
| EP-AUD | J2 (USB): none | **Open (known gap K2).** |
| EP-AUD | J1 (Pi header), J3 (SWD) | **Explained.** J1 is board-to-board inside the enclosure. J3 is a bench debug header. |
| EP-AUD | J11 (camera): none | **Explained.** The input is isolated. The LED side sits behind 1 kΩ (2512, 1 W) with a BAT54 across the LED in reverse. A strike stays on the camera side of the TLP291 (`test_camera_connector_has_no_galvanic_path_to_gnd`). The barrier's rating is the TLP291's. |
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
- USB full speed (USB_DP, USB_DM): no ESD (K2), and no common-mode choke.
- Cables that leave the board:
  - the M12 to the front module (shielded, Phoenix 1407285 class);
  - Belden 8761 to the photodiode (drain on carrier GND only);
  - four BNCs;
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
- **Pulls**, as a union across sheets, folded through any series resistor ≤ 100 Ω:
  - STROBE: 10k down, on the Pi side;
  - DOSE_OE: 10k down;
  - DOSE_MCU: 10k down;
  - ADC_SYNC_RST_N: 10k down;
  - ADC_CS_N and LC_CS_N: 4.7k up each;
  - the three light gates: 10k down each;
  - VBUS_SENSE: the 47k/68k divider only;
  - no opposing pull on any of them (negative control committed).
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
  walk, with the opto treated as one lump, reaches GND.
- **Labels.** Every global label on every sheet joins at least two nodes. No named net has a
  single node; the documented exceptions are none.
- **carrier.net.** `hardware/carrier/carrier.net` is exported fresh in the test and compared,
  so a stale copy fails.

## 6. Known gaps carried from earlier task reviews

| # | Gap | Disposition |
|---|---|---|
| K1 | No ESD protection on our three reward BNCs (J6 dose, J7 witness, J8 barcode), on PD_K or on LICK_RAW. The BAT54S on WITNESS_IN (and on LICK_IN) steers a strike into +3V3, and the AP2112K cannot sink current. | **Open: needs a circuit decision.** Figures: an IEC 61000-4-2 8 kV contact discharge is 150 pF × 8 kV = 1.2 µC. The +3V3 rail carries 4 × 1 µF + 10 × 100 nF = 5.0 µF nominal, about 3.5 µF after X7R DC-bias loss (assumed 30 %; no capacitor curve opened). The rail therefore rises by about 0.34 V, to about 3.64 V. The peak current in the BAT54S, roughly 8 kV / (330 Ω + 100 Ω) ≈ 19 A for nanoseconds, is outside anything DS11005 rates (`bat54s.ifrm_ma` = 300 mA). The dose BNC has no clamp at all: its 74AHCT1G126 output meets the strike behind 100 Ω. wl-juicer's own TVS at its end (R35) protects its board, not this one, and does nothing while the cable is unplugged. A CDSOD323-T08LC-class TVS from each BNC centre to its shell, as on J12, is the obvious remedy. It is a circuit change. |
| K2 | No USB ESD (J2: USB_DP, USB_DM, VBUS_HOST) | **Open: needs a circuit decision.** part-selection.md chose none. The PGA2350's 27 Ω series resistors are the only impedance between the receptacle and the RP2350. J2 is a cable port that people plug and unplug. |
| K3 | The ADS1220 Kelvin reference (REFP0/REFN0 routed from the load-cell connector's EXC pins) exists only as a note | **Deferred to Task 13.** Task 13 adds a net-tie, or a DRC rule area, so that DRC enforces it rather than a note. |
| K4 | The CDC6C footprint is a stand-in (`Oscillator_SMD_Abracon_ASE-4Pin_3.2x2.5mm` for TI's DLE land pattern) | **Deferred to Task 13.** Compare the pads with SNAS843D's DLE land pattern, or draw a footprint from it. The pin order (1 OE, 2 GND, 3 OUT, 4 VDD) already matches (`cdc6c_8m192.pins`). |
| K5 | The BAT54W symbol stands in for a single BAT54-7-F in SOT-23 (D4) | **Explained.** The pin numbering is the same (1 A, 2 NC, 3 K; `bat54s.pins_sot23_bat54`, DS11005 p.1), and the footprint is SOT-23. The netlist and `test_sheet_sensors.py` hold the numbering. The BOM line must carry the BAT54-7-F MPN (SS-001, Task 13). |
| K6 | Two identical 2-pole MC 1,5/2-G-3,81 connectors (J4 12 V in, J11 camera) can be mis-mated | **Explained (benign), and Task 13 should still key or label them.** 12 V into J11 the right way round: (12 − 1.2) V / 1 kΩ ≈ 10.8 mA into the TLP291 LED (`tlp291.if_max_ma` = 50 mA) and 0.12 W in the 1 W resistor. Nothing is damaged, but CAM_FRAME reads "exposing". Reversed: the BAT54 conducts about 11.6 mA (ifrm 300 mA) and holds the LED's reverse voltage near 0.4 V, against its 5 V limit (`tlp291.vr_led_max_v`). At 24 V the figures double, all still within ratings. The camera lead into J4 cannot drive anything. Task 13: silkscreen both, and consider a keyed or coded variant. |
| K7 | The XLR mating plug's shell must not link pin 1 (the drain): it is the duplex ground contact | **Deferred to assembly documentation (Task 13 fab notes, and the front-module cable build).** The carrier's own receptacle link is not fitted (sensors docstring). No mating plug datasheet was opened (part-selection s16.4). |
| K8 | The RP2350-E9 10 kΩ pull-down is moot on A4 | **Explained.** part-selection.md s2: "The RP2350-E9 erratum (pad leakage with the pull-down enabled) applies to stepping A2 only and is fixed in A3. The module carries A4." No external pull-down is fitted against it. The default-state pulls this board needs are the ones in §5, and they are asserted. |
| K9 | Backlight PWM ripple | **Deferred to Task 13 and the bench.** It couples into PD_K: keep PD_K short, guarded and away from the display connector, per the sensors-sheet layout notes. The bench measures PD_TIA ripple with the backlight at its operating PWM duty. It is not a netlist property. |
| K10 | The 2×20 header must be mirrored, because it mounts under the Pi | **Deferred to Task 13.** The schematic symbol numbering is right (`test_stock_pi_symbol_numbering_matches_raspberry_pis_own_figure`). The footprint must be the bottom-side, mirrored socket, so that pin 1 meets the Pi's pin 1. |
| K11 | The ADS131M02 MISO path must be ≤ 10 ns | **Deferred to Task 13.** This is a routing budget (ruling R31). |

## 7. Observations from the cross-sheet review (not analyzer output)

- **O1. Pi GPIO0/1 (CODE0/CODE1) during the Pi's boot. Concern, unverified.** GPIO0/1 are
  ID_SD/ID_SC on the Pi header. The plan fits no HAT EEPROM, so these pins can be code bits.
  If the Pi 5's firmware still probes for an ID EEPROM on them at boot, it drives them as
  I2C while the MCU may be driving CODE0/1 push-pull through 33 Ω. Neither part would be
  damaged. The current is about 3.3 V / (33 Ω plus two driver impedances), a few tens of mA,
  in bursts, and the probe lasts until the Pi gives up. The fault would be over-current
  stress on two GPIOs at every Pi boot.
  - Not verified: I opened no Raspberry Pi document about the probe in this task. The Pi
    documents should be checked for whether the probe happens and whether a `config.txt`
    setting suppresses it.
  - Possible remedies: a config row; or firmware that keeps CODE0/1 high-impedance until the
    host first speaks over USB.
  - Not a netlist defect, and no circuit change follows from it here.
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

1. **K1**: no ESD clamp on J6, J7, J8, PD_K or LICK_RAW. The witness and lick clamps dump
   into a rail that cannot sink: about +0.34 V on +3V3 per 8 kV contact event, with an
   unrated pulse current in the BAT54S.
2. **K2**: no USB ESD on J2.
3. **O1**: the Pi GPIO0/1 boot-probe contention with CODE0/1 (unverified; needs a Raspberry Pi
   source).
