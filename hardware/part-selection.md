# Part selection: the carrier board

Plan Task 4 (`docs/superpowers/plans/2026-12-06-carrier-and-bridge.md`). For each part this
records the choice, the alternatives and the reason, and every check against an opened primary
document. The numbers that Tasks 8–11 compute with are in
[`datasheet-params.toml`](datasheet-params.toml), each with its source.

**Rules this document keeps.**

- A value is written only if it was read in a document that was opened. The document, its
  revision and the table or figure are cited.
- A value that could not be sourced is written **UNVERIFIED**, with the reason.
- A choice made by judgement rather than by a datasheet is marked **[call]**.
- The PDFs are not committed. They are vendor documents. Local copies were kept, git-ignored,
  under `.superpowers/sdd/2026-12-06-carrier-and-bridge/datasheets/`, as wl-xreward keeps its own.
  The SHA-256 of each copy is in `datasheet-params.toml`.
- Distributor status was read from the DigiKey Product Information API v4 on 2026-12-06. JLCPCB
  status was read from jlcsearch (the LCSC/JLCPCB parts library). "Basic" and "extended" are
  JLCPCB's assembly classes. A part jlcsearch did not return is **not found**, which means
  JLCPCB assembly is UNVERIFIED for it, not that it is unavailable.

---

## 1. The headline finding

*(Board revision 2 has no load cell and no ADS1220: ruling R123. §3, §4.2 and the ch0 rows of §16.2 are kept as the record.)* **The ADS131M02 is rejected for ch0, the drip-catch load cell. The load cell moves to a TI
ADS1220, read ratiometrically. The ADS131M02 stays for ch1, the mass module.**

The check is a 50 mg step (one nominal 50 µL dose, spec §9.3) seen at ≥ 5σ between two 1 s
plateau means. **The 5σ threshold is a [call]**, not a datasheet value. On the chosen cell
(Tedea 1004, 0.6 kg, 0.9 mV/V) at 3.3 V excitation, one dose is **0.2475 µV**.

| ADC, setting | Noise (source) | σ of a 1 s mean difference | One dose | Verdict |
|---|---|---|---|---|
| ADS131M02, gain 4, 250 SPS, 3.3 V excitation | 1.56 µVrms (SBAS853A Table 7-1) | 0.140 µV | **1.77σ** | fails the [call] |
| ADS131M02, gain 32–128, 250 SPS, 2.5 V excitation | 0.42 µVrms (Table 7-1) | 0.0376 µV | 0.1875 µV = **4.99σ** | fails the [call], just |
| ADS131M02, gain 32–128, 250 SPS, 2.6–2.95 V excitation | 0.42 µVrms (Table 7-1) | 0.0376 µV | 0.195–0.221 µV = **5.2–5.9σ** | passes the [call]; rejected for the reasons below |
| **ADS1220, gain 128, 20 SPS, ratiometric 3.3 V** | 0.09 µVrms (SBAS501D Table 7-1) | 0.0285 µV | **8.7σ** (7.7σ at the cell's minimum 0.8 mV/V) | **pass** |

**Why the ADS131M02 is rejected for ch0.** It is not noise alone. The first version of this
document called it a noise failure, but its excitation search stopped at 2.5 V. Between 2.6 and
2.95 V, at gain 32–128, the ADS131M02 clears 5σ by 4–18 %. It is rejected because of how it
would have to be wired to get there:

- **It cannot be read ratiometrically.** The ADS131M02 has only its internal 1.2 V reference
  (SBAS853A §6.5: ±0.1 %, 7.5 typ and 20 max ppm/°C) and no reference input pins (Table 5-1).
  The bridge's excitation would come from a separate regulator, and any drift in that regulator
  or in the reference shows up directly as a gain error. Read ratiometrically on the ADS1220,
  both cancel (SBAS501D §9.1.3).
- **Its common-mode headroom would be thin.** At gain ≥ 8 the absolute input range is
  AGND − 1.3 V to AVDD − 1.8 V (SBAS853A §6.3), which is 1.5 V at AVDD = 3.3 V. A bridge excited
  at 2.95 V sits at 1.475 V, 25 mV inside that limit, and the limit itself moves with AVDD's
  tolerance. At 3.3 V excitation (1.65 V common mode) only gain ≤ 4 is legal, and that gives
  1.77σ.
- **Its pass margin over the [call] would be small** (1.04–1.18×), and it rests on the
  white-noise assumption below.

The σ column assumes white noise, so that a mean of *n* samples has σ/√*n*, and two means
differ by √2 times that. **This is an assumption, not a datasheet value.** Low-frequency (1/f)
noise would make it optimistic. The bench (plan Task 14) measures it.

**Consequences, for the plan and the controller** (§13 lists them all):

- The `scales` sheet (plan **Task 11**; the brief says "Task 9", but the scales sheet is Task 11
  in the plan) carries two ADCs on SPI0, with a second chip-select and a second data-ready.
- `ADC_DRDY` stays the ADS131M02's. It is the sample-index master and still goes to the
  recorder's `scale_drdy`. The ADS1220's data-ready goes to the MCU only.
- `Scale.ch0` becomes the latest ADS1220 conversion, held between its 20 SPS updates. This is a
  change in what ch0 means, not in the frame. The interface note states it (§7), under ruling
  R18.

---

## 2. MCU module: Pimoroni PGA2350 (PIM722)

**Choice:** Pimoroni PGA2350. It carries an RP2350B, 16 MB flash, 8 MB PSRAM, a crystal and a
3.3 V regulator on a 25.4 × 25.4 mm, 64-pin, 2.54 mm pin-grid module (Pimoroni product page,
retrieved 2026-12-06). The product page says it carries the "latest A4 stepping". DigiKey:
Active.

**Alternative:** RP2350B chip-down, the plan's fallback. It costs a QFN-80 and an
external flash, crystal and regulator for no gain on this board.

**JLCPCB:** not a JLCPCB part. It is consigned to PCBWay, pre-pinned on its headers (R57).

### Check 1: GPIO0–38 are on its pins

Source: Pimoroni `pga2350.sch` (schematic dated 2024-08-29, modified 2025-08-13), connector U$1.
Every GPIO the plan uses is on a pin:

| GPIO | Pad | GPIO | Pad | GPIO | Pad | GPIO | Pad |
|---|---|---|---|---|---|---|---|
| 0 | B3 | 10 | F1 | 20 | J4 | 30 | J9 |
| 1 | A2 | 11 | G2 | 21 | I4 | 31 | I9 |
| 2 | B1 | 12 | G1 | 22 | J5 | 32 | I10 |
| 3 | C2 | 13 | H2 | 23 | I5 | 33 | H9 |
| 4 | C1 | 14 | H1 | 24 | J6 | 34 | H10 |
| 5 | D2 | 15 | I2 | 25 | I6 | 35 | G9 |
| 6 | D1 | 16 | I1 | 26 | J7 | 36 | G10 |
| 7 | E2 | 17 | J2 | 27 | I7 | 37 | F9 |
| 8 | E1 | 18 | J3 | 28 | J8 | 38 | F10 |
| 9 | F2 | 19 | I3 | 29 | I8 | | |

GPIO39–46 are also brought out (E9, E10, D9, D10, C9, C10, B10, A9). GPIO47 (B8) is the PSRAM
chip-select by a cuttable trace (product page). It is not free.

Pimoroni's pinout diagram labels GP32 SPI0 RX, GP33 SPI0 CSn, GP34 SPI0 SCK and GP35 SPI0 TX.
That agrees with the plan's `ADC_MISO`, `ADC_CS_N`, `ADC_SCLK`, `ADC_MOSI` on 32–35.

### Check 2: power, USB and SWD pins

From the same schematic: VBUS A3, 3V3 B4, 3V3_EN A4, ADC_VREF B5, RUN A5, SWCLK B6, SWDIO B7,
BOOTSEL A8, USB_DP A6, USB_DM A7.

**GND pads are derived, not printed.** The schematic shows GND as one pin, "A1", with a ×6
multiplier. The six pads left on the two-deep 10 × 10 ring after every named pad is placed are
**A1, A10, B2, B9, J1, J10**. That matches the four corner GND labels on the pinout diagram, but
**Task 8 must confirm all six against the mechanical drawing** before the footprint is made.
*Task 9: confirmed from Pimoroni's pinout diagram (§14.1).*

Supply: the product page gives VB 3.0–5.5 V and the on-board 3.3 V regulator at 300 mA maximum.
Its module notes say USB needs VB, GND, U+ and U−, and that 5 V goes to VB only.

### Check 3: 5 V tolerance of inputs

Source: Raspberry Pi *RP2350 Datasheet*, Release 9 (build 2026-11-19, f6dffdf503a8).

- Table 1674 (QFN-80 pin list): **GPIO0–39 are type FT**. GPIO40–47 are analogue-capable and
  **not** FT. Every GPIO resets with its pull-down enabled.
- Table 1680: an FT pin tolerates **5.5 V only while IOVDD = 3.3 V**. At IOVDD = 0 V (unpowered)
  the limit is **3.63 V**. A non-FT pin tolerates IOVDD + 0.5 V.
- Table 1683: VIH 2.0 V min, VIL 0.8 V max, VOH 2.62 V min, VOL 0.5 V max. The pull-down is
  36–113 kΩ and the pull-up 32–86 kΩ.

**Design rule from this check:** no 5 V signal reaches an MCU pin through a pull-up or a driver
that can be powered while the MCU is not. Every 5 V input reaches the MCU through a 3.3 V-powered
Schmitt buffer (§6). This rule also chooses the dose buffer's polarity (§5). The plan's pins
(0–38) are all FT, so a fault that does put 5 V on a powered pin is survived.

The RP2350-E9 erratum (pad leakage with the pull-down enabled) applies to stepping A2 only and is
fixed in A3. The module carries A4.

---

## 3. Load cell: VPG Tedea-Huntleigh 1004, 0.6 kg

**Choice:** Tedea-Huntleigh 1004, 0.6 kg capacity, single-point aluminium cell.

Source: VPG Tedea-Huntleigh document 12002, revision 13-Apr-2015, as served by Totalcomp (VPG's
own link did not download). Read from its specification table:

| Property | Value |
|---|---|
| Capacities offered | 0.3, 0.6, 1.2, 1.5, 3.0 kg |
| Rated output | 0.9 ± 0.1 mV/V |
| Zero balance | ± 0.04 mV/V |
| Temperature effect on zero | 0.004 % R.O./°C (C3/JW) |
| Temperature effect on output | 0.001–0.002 % applied load/°C |
| Excitation | 10 V recommended, 15 V maximum |
| Input / output resistance | 415 ± 20 Ω / 350 ± 3 Ω |
| Safe / ultimate overload | 150 % / 250 % of R.C. |
| Compensated range | +5 to +45 °C |
| Protection | IP66 |
| Wiring | +In green, −In black, +Out red, −Out white |

**Capacity [call].** 0.6 kg is the largest 1004 capacity that passes the dose check. 1.2 kg
halves the signal to 0.124 µV and gives 4.3σ. 0.6 kg holds the cup plus up to wl-xreward's 500 g
daily ceiling of undrunk fluid (mass spec §3.3: 0 → 500 g). The cup's mass is not chosen, so the
headroom is **UNVERIFIED**. A session in which a monkey drinks nothing and the full day's
allowance drains to the catch is the case that sets it.

**One dose against the cell:** 0.9 mV/V × 3.3 V × 50 mg / 600 g = **0.2475 µV**. At the rated
output's minimum, 0.8 mV/V, it is 0.22 µV.

**Excitation at 3.3 V,** not the recommended 10 V. The cell's maximum is 15 V and the datasheet
sets no minimum. The ADS1220 reference cannot exceed AVDD (§4.2), so ratiometric reading fixes
the excitation at AVDD. The current is 3.3 V / 415 Ω = **8.0 mA** from the analogue 3.3 V rail.

**Drift is the cell's limit, not the ADC's noise.** Zero drift is 0.004 % × 2.97 mV = 0.119 µV/°C,
which is **24 mg/°C, about half a dose per degree**. Spec §9.3 reads the drip catch at a
session's start and end. A temperature change between those readings shows up as mass. The
ADS1220's own offset drift adds 0.08 µV/°C typ, 0.3 max (SBAS501D §6.5), which is 16 mg/°C typ
and 61 mg/°C at the maximum. Section 13 lists the mitigations.

**Alternatives.**

- **SparkFun TAL221 100 g.** Its rated output (0.6 ± 0.15 mV/V) was seen only in a search
  snippet. No datasheet was opened, so it is **UNVERIFIED**. 100 g is too small for the catch.
- **1004 at 0.3 kg.** It doubles the signal but cannot hold a full day of undrunk fluid.

**Distributor:** DigiKey did not return `1004-00.6-JW00`. Lifecycle is **UNVERIFIED**. This is a
cell bought from a load-cell distributor, not assembled.

---

## 4. Scale ADCs

### 4.1 ch1, the mass module: TI ADS131M02 (kept)

Source: TI SBAS853A, *ADS131M02*, January 2020, revised April 2021. DigiKey: ADS131M02IPWR
Active. jlcsearch: **not found**.

**Setting: gain 1, internal 1.2 V reference, OSR 16384, 250 SPS, HR mode, 8.192 MHz CLKIN.**

| Check | Value | Source |
|---|---|---|
| Full scale at gain 1 | ±1.2 V | §6.3, VIN = ±VREF/Gain; §6.5 VREF 1.2 V |
| Reference accuracy, drift | ±0.1 % at 25 °C; 7.5 typ, 20 max ppm/°C | §6.5 |
| Absolute input at gain 1, 2, 4 | AGND − 1.3 V to AVDD | §6.3 |
| Input impedance, gain ≤ 4 | 330 kΩ × 4.096 MHz / fMOD (Eq. 4); 300 kΩ typ in §6.5 | §8.3.3, §6.5 |
| Input bias current, gain 1 | 0.6 µA typ | §6.5 |
| Data rate | OSR 16384 → 250 SPS at 8.192 MHz HR | Table 8-2 |
| Noise | 1.90 µVrms at 250 SPS, gain 1 | Table 7-1 |
| One code | (2.4 / Gain) / 2²⁴ = 1.2 V / 2²³ = 0.143 µV at gain 1 | Eq. 10 |
| Clip codes | 7FFFFFh and 800000h, 24-bit two's complement | Table 8-10 |
| CLKIN | 8.192 MHz nominal (0.3–8.4 MHz) in HR mode; duty 40–60 % | §6.3 (fCLKIN, duty cycle) |
| AVDD, DVDD | 2.7–3.6 V | §6.3 |

**The divider.** ±5 V from the mass module through **82.5 kΩ over 22.1 kΩ** (0.1 % parts,
[call]). The lower leg is in parallel with the ADC's input impedance:

- with 330 kΩ (Eq. 4 at fMOD 4.096 MHz): 22.1 ∥ 330 = 20.71 kΩ; ratio (82.5 + 20.71) / 20.71 =
  **4.983**;
- with the 300 kΩ typical of §6.5: ratio **5.008**;
- the 100 Ω series resistor moves the ratio by 0.1 %.

So ±5.0 V reaches the pin as about **±1.004 V**. That is inside ±1.2 V full scale with 16 %
headroom, and above the −1.3 V absolute minimum. The input resistance seen by the module is
82.5 + 20.71 = **103 kΩ**, which meets "≥ 100 kΩ" (plan Task 11).

**The ratio is a nominal 4.98 and must be measured on each board.** The datasheet gives the
input impedance as a typical only, with no tolerance, and its two statements differ by 10 %.
The ratio that decodes ch1 is measured at bring-up against a known voltage (plan Task 14) and
recorded with the board.

**Resolution:** one dose is 0.49 mV at the module (mass spec §3.3), which is 98 µV at the pin,
**52 times** the 1.90 µVrms noise. The input bias current through the divider's 17.4 kΩ
Thevenin resistance gives about 10 µV of offset at the pin. That is a fixed offset, far below
the module's 50 mV dead band.

**The plan's "100 Ω + clamp" must not be a BAT54S to ground on ch1.** §8.3.1 says the
ADS131M02's inputs go below AGND by an internal charge pump, so "shunt diodes between the inputs
and AGND cannot be used to clamp excessive negative input voltages". A clamp to ground would
clip the mass module's whole negative band (−5 to −0.5 V means "alive but not valid").

**What the input survives (ruling R42; this replaces a claim that checked only the current).**
§6.1 bounds the pin to AGND − 1.6 V … AVDD + 0.3 V as well as to ±10 mA, and §8.3.1 says a
negative excursion is clamped only at the AVDD diode's reverse breakdown, which is not given.
With nothing conducting, the pin is the BNC divided by (82.5 k + 100 + 20.7 k) / 20.7 k = 4.98,
where 20.7 kΩ = 22.1 kΩ ‖ (330 kΩ + 2 kΩ). The pin window alone would allow the BNC
−1.6 V × 4.98 = −7.97 V to (3.25 V + 0.3 V) × 4.98 = +17.7 V (AVDD at the AP2112's −1.5 %;
`design.ch1_protect_min_v`, `ch1_pin_window_max_v`). The BNC's TVS (§16.2) narrows the top:
the CDSOD323-T08LC's working voltage is 8 V and its breakdown 8.5 V minimum, and it is rated for
8/20 µs pulses only (`cdsod323_t08lc.vwm_v`, `vbr_min_v_1ma`, `ppp_w_8_20us`), so a source held
between 8.5 V and 17.7 V would hold it in breakdown. **The sustained window is −7.97 V to +8 V**
(`ch1_protect_max_v`: the TVS's VWM; its −8 V VWM lies just outside the pin's −7.97 V). A 24 V
source is outside it: **not protected**. The intended source is wl-xreward's mass module:
battery-powered, −5.0 to +5.0 V at its BNC, with its own series resistance, clamps and choke
there (wl-xreward `docs/superpowers/plans/2026-09-19-wl-juicer-mass-module.md`, line 5 and Task M7
steps 1 and 3, read at wl-xreward 4f3ed4a): inside, with 2.97 V and 3.0 V to spare. A sustained
fault outside −7.97 … +8 V is out of scope. ESD on the panel BNC is §16.2's TVS.

**With the carrier off and the mass module on.** The module is battery-powered, so it can drive
the BNC while the carrier's +3V3 is down. AVDD is then near 0 V, and +5 V at the BNC forward-biases
the ADS131M02's AIN1P-to-AVDD diode: the divider's Thevenin source, about 1.05 V behind
82.6 kΩ ‖ 22.1 kΩ + 1 kΩ ≈ 18.4 kΩ, settles at about **0.45 V and 33 µA** into the pin. That is
1/300 of the ±10 mA continuous input current SBAS853A §6.1 allows (`ads131m02.input_current_abs_max_ma`),
and 33 µA into an unpowered +3V3 rail back-powers nothing of note. It is outside §6.1's
AVDD + 0.3 V voltage bound, so it is called low risk on the current figure, not a rated
condition. Powering the carrier before the module avoids it.

**ch0 of the ADS131M02 is unused.** §9.1.1 says unused analogue inputs float or go to AGND. Tie
them to AGND.

**Why 250 SPS:** it is the lowest rate in high-resolution mode at the 8.192 MHz CLKIN
(Table 8-2, OSR 16384), and the lowest-noise row of Table 7-1. It is not the lowest rate the
part offers. §6.5 lists 125 SPS in low-power mode (fCLKIN 4.096 MHz) and 62.5 SPS in
very-low-power mode (2.048 MHz). Table 7-1's noise figures are for HR mode at 8.192 MHz, so those
rates have no noise figure in an opened table, and they are not chosen. ch1 does not need them:
one dose is already 52 times the noise at 250 SPS. 250 edges/s on `scale_drdy` and 250 frames/s
of 21 bytes on USB are both small.

**Global-chop mode** (§8.4.3.2) lowers offset drift from 300 to 200 nV/°C typ (§6.5), at the
cost of a lower output rate and its own timing (Figure 8-16). It is not needed: ch1's offset is
a fixed few µV against the mass module's 50 mV dead band. It stays available to Task 6 if the
bench shows drift.

### 4.2 ch0, the load cell: TI ADS1220 (the replacement)

Source: TI SBAS501D, *ADS1220*, revised May 2026. DigiKey: ADS1220IPWR Active. jlcsearch:
**not found**.

**Setting: gain 128, PGA enabled, 20 SPS, normal mode. REFP0/REFN0 taken from the bridge's
excitation at the connector (ratiometric). Internal oscillator (CLK pin to DGND).**

| Check | Value | Source |
|---|---|---|
| Noise | 0.09 µVrms (0.41 µVpp) at 20 SPS, gain 128 | Table 7-1 (internal 2.048 V reference; §7.1 says input-referred noise "only changes marginally" with an external reference) |
| Full scale | ±VREF / Gain = ±3.3 / 128 = ±25.8 mV | §9.1.3 |
| Bridge signal | (0.9 + 0.04) mV/V × 3.3 V ≈ 3.1 mV at capacity plus zero offset | §3 |
| Reference input | VREF 0.75 V to AVDD − AVSS; REFPx up to AVDD + 0.1 V | §6.3 |
| Common mode, Eq. 12 | VCM ≥ AVSS + 0.2 + ½ × 128 × 3.1 mV = 0.40 V | §8.3.2 |
| Common mode, Eq. 13 | VCM ≤ AVDD − 0.2 − 0.198 = 2.90 V | §8.3.2 |
| Common mode, Eq. 14 | VCM ≥ AVSS + ¼ (AVDD − AVSS) = 0.825 V | §8.3.2 |
| Bridge common mode | 1.65 V: **inside 0.825–2.90 V** | — |
| One code | (2 × VREF / Gain) / 2²⁴ (Eq. 15) | §8.5.2 |
| Clip codes | 7FFFFFh and 800000h | Table 8-6 |
| Conversion time at 20 SPS | 204768 tCLK = 49.99 ms at 4.096 MHz | Table 8-4 |
| Internal oscillator | ±2 % (normal mode) | §6.5 |
| Offset drift | 0.08 µV/°C typ, 0.3 max | §6.5 |
| Data rates | 20, 45, 90, 175, 330, 600, 1000 SPS (normal) | §6.5 |
| SCLK period | ≥ 150 ns | §6.6 |
| SPI | mode 1 only (CPOL 0, CPHA 1); DOUT is high-impedance while CS is high | §8.5.1 |
| AVDD | 2.3–5.5 V | §6.3 |

**Ratiometric:** one code is a fixed fraction of the excitation, so the excitation's value and
drift cancel. The bridge ratio is

    ratio (V/V) = code / (128 × 2²³) = code × 9.313 × 10⁻¹⁰

One dose is 7.5 × 10⁻⁸ V/V, which is **about 80 codes nominally**. Grams per code depend on the
individual cell, so they are calibrated per cell (tare and reference mass), not set here.

**Sharing SPI0 with the ADS131M02 works.** Both use SPI mode 1 (ADS131M02 §8.5.1, ADS1220
§8.5.1), and both put DOUT in high impedance while their CS is high. The ADS1220 needs SCLK
≤ 6.67 MHz (150 ns). The ADS131M02 allows a 40 ns period. The firmware sets the rate per
chip-select.

**Alternatives considered for ch0.**

- **ADS131M02 at gain 128 with a 2.5 V excitation regulator:** 4.99σ, and not ratiometric (§1).
- **One ADS1220 for both channels:** its inputs cannot go below AVSS − 0.1 V, so ±5 V would need a
  level-shifting divider. Muxing would halve the rate and change the reference per conversion.
  That is more new design than a second chip.
- **ADS1220 with an external 4.096 MHz clock:** better 50/60 Hz rejection at 20 SPS (§6.5 NMRR
  rows). Not needed for a reading taken at session start and end.

### 4.3 ADC clock: TI CDC6CE008192ADLER, 8.192 MHz (for the ADS131M02)

Source: TI SNAS843D, *CDC6Cx*, December 2024, revised January 2026. DigiKey: Active.

| Check | Value | Source |
|---|---|---|
| Frequency | 8.192 MHz is a standard frequency option | §1 and Figure 4-1 |
| Supply | 1.62–3.63 V | §6.4 |
| Output | LVCMOS. Pin 1 OE (active high, or NC), 2 GND, 3 CLK, 4 VDD | Table 5-1, Figure 4-1 |
| Duty cycle | 45–55 %. **Inside** the ADS131M02's 40–60 % | §6.6 |
| Frequency stability | ±25 ppm (−40 to 105 °C, all effects) | §6.6 |
| Start-up | < 3 ms | §1 |
| Package | "DLE" = 3.2 × 2.5 mm VSON; "A" = −40 to 105 °C, normal mode; "R" = reel | Figure 4-1 |

**JLCPCB:** **not found** under this MPN. The LCSC oscillator **C5452654**
(SX2M8.192M20F30TNN, 2520 package, extended) was found, but LCSC served no datasheet for it, so
its duty cycle is **UNVERIFIED** and it is not chosen.

---

## 5. Dose buffer: TI SN74AHCT1G126 (OE active high), not the 1G125

> **Since R77 (2026-12-19) the dose buffer drives the reward LED's FET gate, not J6.** The
> copper analysis below (the 100 Ω to J6, wl-xreward's opto input, the loop currents, `dose_out.cir`)
> is history; §17 is the current design. The buffer's part choice and its OE pull-down stand.

Source: TI SCLS380L, *SN74AHCT1G126*, revised March 2024. DigiKey: SN74AHCT1G126DBVR Active.
jlcsearch: **not found**.

**The polarity decision.** TI writes the power-up rule for each part in its §7.1 Overview:

- 1G126 (SCLS380L): "To ensure the high-impedance state during power up or power down, OE should
  be tied to GND through a pulldown resistor".
- 1G125 (SCLS378P, revised March 2024): OE "should be tied to VCC through a pullup resistor".

The buffer runs on 5 V. A 1G125's OE pull-up to 5 V would put 5 V on an MCU pin that may be
unpowered, where the RP2350's limit is 3.63 V (Table 1680, §2). A 1G126's OE pull-down to ground
puts nothing on the pin. It also agrees with the RP2350's own reset state: at first power-up
every Bank 0 pad is high-impedance and pulled low (RP2350 Datasheet §9.3, Table 1674). **So the
default-off pull is a pull-down, and the part is the 1G126.**

**The caveat for Task 6: the pull-down does not cover every MCU state.** The RP2350's pads pass
through isolation latches (§9.7). When the switched core domain powers down, "all Bank 0 and
Bank 1 pads maintain the output state they held immediately before the power down", and after
power-up they stay latched until software clears each pad's ISO bit (§9.3, §9.7). A `DOSE_OE`
driven HIGH when the core powers down therefore stays driven HIGH. The external 10 kΩ pull-down
cannot override a driven output. **Task 6 must either never enter a switched-core power-down
state, or drive `DOSE_OE` LOW (and `DOSE_MCU` LOW) before it does.** The pull-down covers
power-up, an unpowered MCU, and a pad that is not driven.

**This renames a plan net.** The plan's `DOSE_OE_N` (active low) becomes **`DOSE_OE`**
(active high), under ruling R19, now in the plan. The policy's `dose_oe`
output is already active high (`wl_xarcade/bridge/policy.py`). See §13.

| Check | Value | Source |
|---|---|---|
| VCC | 4.5–5.5 V | SCLS380L §5.3 |
| VIH, VIL | 2.0 V min, 0.8 V max (TTL levels) | §5.3 |
| Input range | 0–5.5 V, at any VCC 0–5.5 V | §5.3, §5.5 (II ±1 µA at VCC 0–5.5 V) |
| **VIH margin** | RP2350 VOH 2.62 V min − 2.0 V = **0.62 V** | RP2350 Table 1683 |
| VOH, VCC 4.5 V | 4.4 V min at IOH −50 µA (no-load row, **not** for the dose load); **3.8 V min at IOH −8 mA**, −40 to 125 °C (the row that covers the dose load) | §5.5 |
| Off-state leakage | IOZ ±2.5 µA | §5.5 |
| Extra supply current at a 3.4 V input | ΔICC 1.35 mA per input | §5.5 |
| tpd, A to Y, CL 15 pF | 5.5 ns max at 25 °C; 7 ns max at −40 to 125 °C | §5.6 |
| Pins (DBV) | 1 OE, 2 A, 3 GND, 4 Y, 5 VCC | §4 |

**What the dose line drives at wl-xreward (updated at plan Task 10, ruling R36; designators
and tolerances at counterpart note r2).** wl-xreward's input is Step 9f's, read now on its
`wl-juicer-build` at **a7c1132** (Step 9i merged; pushed since: `origin/wl-juicer-build` at
134ff0a contains it, checked 2026-12-07). Its spec §4.1 (`docs/superpowers/specs/2026-09-12-wl-juicer-design.md`) and
`hardware/spice/bnc_loops.py` at that commit give the loop as: our buffer → our 100 Ω → coax
centre → J4 → FB1 (ferrite) → R17 100 Ω 1 % → R18 3.6 kΩ 1 % → U6 LED, a **TLP291(GB,E)** →
`RWD_RTN` → net tie NT1 → J4's own shell → coax braid → our DGND. Beside the LED, on the line:
D4, a single BAT54 (anode on `RWD_RTN`), and TVS1, a Bourns **CDSOD323-T08L** (cathode on the
line). The earlier wording here (rank Y, a BAT54S to their +5V/GND, the LED returning to their
box GND, the "TLP2361-class" name) described wl-xreward before Step 9f and is retired. Their
designators are published in `hardware/gen/bnc_designators.py` (Step 9h, ruling R-L66): Step
9g's power-sheet parts moved R14–R20 to R17–R23, D2/D3 to D4/D5 and C29/C30 to C31/C32 (the
map is in `docs/wl-juicer-counterpart-note.md` §6).

**LED current.** The buffer's guaranteed row that covers this load is **VOH ≥ 3.8 V at
IOH = −8 mA, VCC 4.5 V, −40 to 125 °C** (SCLS380L §5.5). The 4.4 V row is guaranteed only at
−50 µA, so it does not apply to a ~0.7–1 mA load. The first version of this document used the
4.4 V row, which was wrong. With wl-xreward's 1.2 V LED figure (its §4.1) and 3800 Ω in the
loop (100 + 100 + 3600):

- **bounded worst case (ruling R37): 0.613 mA** in SPICE. VOH 3.8 V; the LED at **1.4285 V**,
  the TLP291's VF max of 1.4 V (p.3, stated at IF 10 mA and 25 °C; p.5's IF–VF curves rise
  with IF, so it bounds VF at 0.6 mA) plus 15 K × 1.9 mV/K for the lab's 10 °C cold end
  (wl-xreward spec §2.3's cold end, the lab's 25 ± 15 °C from its §6.4; p.5's ΔVF/ΔTa–IF
  reference curve near 0.6 mA);
  our 100 Ω and wl-xreward's R17 100 Ω and R18 3.6 kΩ at +1 %; our 47 kΩ at −1 %
  (`tlp291.vf_max_v_10ma`, `tlp291.vf_dvdt_mv_c_06ma`, `wl_juicer.lab_ambient_min_c`,
  `design.dose_r_tol_pct`, `wl_juicer.input_r_tol_pct`). Against wl-xreward §12's requirement,
  "switches at ≤ 0.5 mA", the margin is **23 %** (`test_dose_on_current_bounded_worst_case`);
  wl-xreward's own figure is 1.23× (its §4.1 and §12, ruling R-L66);
- **nominal VF (wl-xreward §4.1 arithmetic):** (3.8 − 1.2) / 3800 = **0.68 mA** (ruling R25).
  SPICE with the BNC-side 47 kΩ pull-down and wl-xreward's TVS leakage gives 0.682 mA
  (`hardware/spice/dose_out.cir`). The LED is at its nominal 1.2 V here, so this is not a
  worst case;
- nominal at 5 V: 1.02 mA in SPICE (wl-xreward §4.1's 1.03 mA counts only its own 100 Ω);
- the most it can be, VOH = VCC max 5.5 V: 1.15 mA, against the TLP291's 50 mA IF.

**Assumptions in the bounded case.** (1) **VCC ≥ 4.5 V at the buffer**, which the 3.8 V VOH
row needs. The buffer runs from the recorder header's +5V. Under R65 that is the CM5 IO
Board's 5 V net, the CM5's own input, which the CM5 datasheet §3.1 holds "at least 4.75 V and
remain above this level during operation". Only the drop across J8/J1 and the carrier's trace
(≤ 0.25 V) is assumed (`design.dose_vcc_min_v`), and it is measured on the bench
(`firmware/README.md`, bench row 10: +5V at the buffer, under load). (2) wl-xreward's R17 and
R18 were an assumption here until its Step 9h; they are now **1 %** parts in its own
documents: "`R17` and `R18` are 1 % parts (ruling R-L66): their Value says so (`100 1%`,
`3.6k 1%`)" (its spec §4.1 at a7c1132).

**What the drive must switch.** U6's phototransistor has R19, 100 kΩ, to wl-xreward's +5 V
(its §4.1). It needs 5 V / 100 kΩ = 0.05 mA, so the CTR needed is **≈ 7.4 %** at the
nominal-VF 0.68 mA and **≈ 8.2 %** at the bounded 0.613 mA.
Rank GB is guaranteed at **IF = 1 mA: saturated CTR IC/IF(sat) ≥ 30 % at VCE 0.4 V**, and
VCE(sat) ≤ 0.3 V at IC 0.2 mA (TLP291 datasheet 2014-09-22, p.4, Coupled Electrical
Characteristics, Rank GB rows; `tlp291.ctr_sat_min_pct_gb_1ma`). **0.68 mA lies below that
1 mA guarantee point** (and so does 0.613 mA), so the guarantee does not reach them. wl-xreward's spec §12
per-board row is the proof: on every board, "it switches at ≤ 0.5 mA", at lab ambient and at
the hot soak. Our bounded worst case, 0.613 mA, is above 0.5 mA, so a board that passes that
row switches on it (`tests/test_spice_reward.py::test_dose_ctr_needed_against_the_gb_guarantee`).

**Timing.** wl-xreward's input turns off in about 2 ms (TLP291 p.7 switching time at
RL = 100 kΩ, its §4.1), so it needs **≥ 5 ms LOW between commands** (its §3.1). The bridge
holds the line LOW for at least 50 ms (`DOSE_LOW_MIN_US`, `wl_xarcade/bridge/policy.py`).
Its §3.1 now also records **≥ 1 ms HIGH per command as an accepted minimum** (ruling R-L66);
turn-on at 0.613 mA is estimated there at ~15–50 µs, not a data-sheet figure, and its §12
per-board input row measures it with a 1 ms command. Our pulses are 10 ms (`DOSE_HIGH_US`).

**Power-up:** OE pulled down (10 kΩ, [call]); A pulled down (10 kΩ, [call]); a 47 kΩ pull-down
at the BNC side (§15). With OE low, Y is high-impedance and at most IOZ = 2.5 µA can flow. With
every leakage sourced into the line, SPICE puts the LED at under 1 nA, against Task 10's 10 µA
bound.

---

## 6. Input buffers: TI SN74LVC1G17 (Schmitt), at 3.3 V

Source: TI SCES351Y, *SN74LVC1G17*, revised October 2025. DigiKey: SN74LVC1G17DBVR Active.
jlcsearch: **not found**.

Used for: `RWD_CMD` (the 5 V dose line, tapped), `WITNESS`, `LICK`, `CAM_FRAME`, and the drive
from `BARCODE` to its BNC. `BARCODE` reaches the MCU directly, unbuffered (§15.1).

| Check | Value | Source |
|---|---|---|
| VCC | 1.65–5.5 V | §5.3 |
| Input | 0–5.5 V at any VCC; Ioff ±10 µA at 5.5 V for partial power-down | §5.3, §5.5 |
| VT+ at VCC 3 V | 1.48–1.92 V | §5.5 |
| VT+ at VCC 4.5 V | 2.19–2.74 V | §5.5 |
| VT− at VCC 3 V | 0.89–1.2 V | §5.5 |
| Hysteresis at 3 V | 0.51–0.83 V | §5.5 |
| VOH at 3 V | 2.4 V min at −16 mA | §5.5 |
| tpd, CL 15 pF | 4.6 ns max at 3.3 V ± 0.3 V, −40 to 85 °C | §5.6 |

The table gives thresholds at 3 V and 4.5 V, not at 3.3 V. For a 3.3 V ± 10 % supply the safe
bounds are **VT− ≥ 0.89 V** (the 3 V row's minimum) and **VT+ ≤ 2.74 V** (the 4.5 V row's
maximum). A 3.3 V pull-up clears 2.74 V. A low from a saturated opto transistor (≈ 0.4 V,
§7) is 0.49 V below 0.89 V.

The output goes to an MCU or Pi pin at 3.3 V, so no 5 V reaches either (§2's rule). The input
takes the 5 V dose line directly.

**Witness fallback (rulings R71, R72): none verified yet.** The SN74LVC1G34 (SCES519O) has a
guaranteed VIH of 2.0 V at VCC 3–3.6 V, but it is unusable here: it has no hysteresis, and its
10 ns/V input edge limit is far faster than U9's release. The SN74LVC1G14 has the same 2.74 V
bound as this part at our rail, and it inverts. The candidate to evaluate is the SN74AUP1G17
(SCES579J), a non-inverting Schmitt part with the same DBV pinout. Its VT+ is 1.88–2.29 V at
VCC 3 V, but its datasheet has no row at 3.3 V. §15.4 has the details and the open items.

---

## 7. Witness and the 5 V front ends: BAT54S, 100 Ω, 10 kΩ pull-up

> **Retired by R77 (2026-12-19) for the witness.** J7, its 100 Ω, the BAT54S (D4) and the 10 kΩ
> pull-up R34 are gone, with `witness_in.cir`; the witness is a fibre receiver and a 680 Ω pull-up
> (§17.3). This section is the copper analysis as it stood. The lick and barcode front ends use the
> same BAT54S-7-F (D10) and 100 Ω pattern (§9, §16).

Source: Diodes Inc. DS11005, *BAT54/A/C/S*, Rev. 35-2 (© 2026). LCSC **C571351** (extended).
DigiKey: BAT54S-7-F Active.

| Check | Value | Source |
|---|---|---|
| VRRM | 30 V | Maximum Ratings |
| IFRM / IFSM | 300 mA / 600 mA (< 1 s) | Maximum Ratings |
| VF max | 240 mV at 0.1 mA; 320 mV at 1 mA; 400 mV at 10 mA; 800 mV at 100 mA | Electrical Characteristics |
| IR | 2 µA at 25 V | Electrical Characteristics |
| CT | 10 pF | Electrical Characteristics |

**Witness:** BNC → 100 Ω → BAT54S (to +3V3 and GND) → node with a **10 kΩ pull-up to +3V3**
→ 74LVC1G17. With nothing connected, the node reads HIGH, which is a fault, as plan Task 10
wants. Every level is referenced to the BNC shell, which is our DGND.

**What sinks it (updated at plan Task 10, ruling R36; designators at counterpart note r2).**
At wl-juicer-build **a7c1132** (its spec §2.3; `hardware/spice/bnc_loops.py`;
`hardware/gen/bnc_designators.py`), the witness driver is U9, a **TLP291(GB,E)**. Its LED runs
from R22, 470 Ω, at (5 V − 1.2 V) / 470 Ω ≈ 8.1 mA nominal and **6.3 mA at the weakest drive**
(VF 1.4 V max, +4.75 V, ~0.4 V across its mux). Its collector goes through R23 (100 Ω) and FB2
(a ferrite) to J5's centre. Its emitter returns on `WIT_RTN` to J5's own shell, which is our
DGND through the braid. D5 (a BAT54) and TVS2 (CDSOD323-T08L) sit across it, both anodes on
`WIT_RTN`. (Until wl-xreward's Step 9g these were R19, R20 and D3.) The rank-Y, emitter-to-GND
topology this section used to quote is retired.

**The floor, as wl-xreward states it (ruling R-L71): "10–47 kΩ to +5V or 10–18 kΩ to +3V3 — a
requirement", the floor "10 kΩ nominal with ±1 % allowed, so ≥ 9.90 kΩ actual"** (its spec
§2.3 and §2.2 at a7c1132; the floor became a requirement under R-L65, the rail-specific
ceilings came with R-L70/R-L70a). It was "4.7 kΩ or more, 10 kΩ recommended" under R-L64, and
3.3 kΩ before that. The LOW is held to ≤ 0.65 V at wl-sync's pin (an LVC541A V_IL of 0.8 V
less a 0.15 V guard). Its worst case uses VCE(sat) = 0.3 V (TLP291 p.4, a guarantee at
Ta = 25 °C), the 6.3 mA drive and a 5.25 V pull-up rail, and its hot case scales them to the
box's 66 °C interior limit with p.7's reference curves: VCE(sat) × 1.20 and IC × 0.75. Its
results at 10 kΩ: **0.399 V at 25 °C and 0.458 V at 66 °C**, and 0.511 V aged ten years at
Toshiba's application-note Dt = 0.5 (0.512 V at 9.90 kΩ). At 4.7 kΩ the aged LOW is "not a
LOW", which is why R-L65 made 10 kΩ the floor. **The ceilings are computed against wl-sync's
LVC541 V_IH; "a receiver with a higher threshold computes its own ceiling"**: ours, the
LVC1G17 at VT+ max 2.74 V, allows (3.2505 − 2.74) V / 50 µA = 10.2 kΩ, which its §2.3 says
R34's 10 kΩ ±1 % (at most 10.1 kΩ) meets. Since our ruling R71 R34 is 0.1 %, at most
10.01 kΩ, which meets it too (§15.4 here; counterpart note r2 §0 tells wl-xreward).

**Ours, to +3V3 (plan Task 10, `hardware/spice/witness_in.cir`).** Our pull-up rail is at most
3.3495 V (AP2112K ±1.5 %), not 5.25 V. Our threshold is the LVC1G17's VT− minimum, 0.89 V
(§6), less the same 0.15 V guard: a LOW of ≤ 0.74 V. With U9's sink derated (§15.2), the
design case being LED ageing × 0.25 (ruling R38(b)), and × 0.5 reported beside it:

| Pull-up | Ageing | LOW at 25 °C | LOW at 66 °C | Margin to 0.74 V at 66 °C |
|---|---|---|---|---|
| **10 kΩ (fitted)** | **× 0.25 (design)** | **0.365 V** | **0.425 V** | **0.31 V** |
| 10 kΩ | × 0.5 (reported) | 0.363 V | 0.4225 V | 0.32 V |
| 4.7 kΩ (wl-xreward's floor under R-L64, retired) | × 0.5 (reported) | 0.430 V | 0.4885 V | 0.25 V |

At × 0.25, 4.7 kΩ asks U9 for 0.61–0.63 mA, more than the 0.35–0.47 mA it can give and stay
inside the VCE(sat) guarantee, so no LOW is claimed for 4.7 kΩ at the design ageing. 4.7 kΩ was
wl-xreward's floor under R-L64, never our design.

**The fitted pull-up must clear max(our derived floor, wl-xreward's floor)** (ruling R38(a)).
Our derived floor at × 0.25 and 66 °C is **8.24 kΩ** (§15.2); wl-xreward's is now 10 kΩ
nominal, ±1 % allowed (R-L71), the larger, so it binds. R34, 10 kΩ 0.1 % since ruling R71
(9.99–10.01 kΩ; 1 % before it), meets it: nominal against nominal, and 9.99 kΩ against its
9.90 kΩ. (At × 0.5 ours would be 4.0 kΩ;
reported only.) Unplugged, the node sits at 3.18 V at the low rail, above VT+ max 2.74 V, so
it reads Fault. With wl-xreward powered and U9 off, the node is 2.99 V at 66 °C with the
leakages interpolated to 66 °C (also with R34 at 10.01 kΩ), but 2.35 V, below VT+ max, on
the unscaled 85 °C rows (§15.4).

**The earlier "never below 2.2 kΩ" was unsourced.** No wl-xreward document states it. Ruling R21
removed it from this repository's spec. 10 kΩ is kept.

---

## 8. Photodiode chain

### 8.1 Photodiode (front module): Vishay BPW34

Source: Vishay document 81521, Rev. 2.1, 23 August 2011. DigiKey: Active.

| Check | Value |
|---|---|
| Reverse light current | 75 µA at 1 klx (illuminant A), VR 5 V |
| Short-circuit current | 70 µA at 1 klx |
| Capacitance | 70 pF at 0 V; 25 pF at 3 V |
| Dark current | 2 nA at 10 V |
| Spectral range; peak | 430–1100 nm; 900 nm |
| Rise / fall | 100 ns |
| Half-angle | ±65° |

**The screen's light at the patch is UNVERIFIED.** The screen is not chosen. The 75 µA figure is
for illuminant A, whose spectrum is not an LCD's. Task 11 sets the TIA gain (an Rf of about
20 kΩ gives 1.5 V at 75 µA, as an order) and keeps the threshold on a trimmer, as the brief asks.

**Alternative:** a visible-corrected photodiode (BPW21R class). No datasheet was opened, so it is
**UNVERIFIED**.

### 8.2 Transimpedance amplifier: TI OPA376

Source: TI SBOS406G, revised December 2015. DigiKey: OPA376AIDBVR Active.

| Check | Value |
|---|---|
| VOS | 5 µV typ, 25 µV max |
| IB | 0.2 pA typ, 10 pA max |
| Input noise | 7.5 nV/√Hz |
| GBW | 5.5 MHz |
| VCM | (V−) − 0.1 V to (V+) + 0.1 V |
| Output swing | 10 mV typ, 20 mV max from the rails at 10 kΩ |
| Supply | 2.2–5.5 V; IQ 760 µA typ, 950 max |

It runs on +3V3, so the photodiode works at zero bias and the output stays inside the comparator's
range. The photodiode's 70 pF plus the front-module cable's capacitance sit at the inverting
input, so Task 11 sizes a feedback capacitor. **The cable's capacitance is UNVERIFIED** (the cable
is not chosen).

### 8.3 Comparator: TI TLV3201

Source: TI SBOS561C, March 2012, revised May 2024. LCSC **C105188** (extended). DigiKey:
TLV3201AIDBVR Active.

| Check | 2.7 V table | 5 V table |
|---|---|---|
| VIO | 1 mV typ, 3 mV max | 1 mV typ, 3 mV max |
| Internal hysteresis | 1.2 mV | 1.2 mV |
| VCM | (VEE) − 0.2 to (VCC) + 0.2 | same |
| VOL at 4 mA | 230 / 260 mV | 175 / 190 mV |
| VOH from rail at 4 mA | 210 / 250 mV | 120 / 140 mV |
| tPD, 20 mV overdrive | — | 47 / 50 ns |
| Supply; IQ | 2.7–5.5 V; 40 / 50 µA | same |
| Output | push-pull | push-pull |

1.2 mV of internal hysteresis is too little for a slow LCD transition. **External positive
feedback sets the hysteresis**, and Task 11's SPICE (`pd_comp.cir`) proves one clean edge. On
+3V3 the push-pull output drives Pi GPIO20 directly. Pins (DBV): 1 OUT, 2 GND, 3 IN+, 4 IN−,
5 VCC (Figure 5-1).

---

## 9. Lick sensor and camera

### 9.1 Lick: Adafruit 2168 IR break-beam (5 mm, 50 cm)

Source: Adafruit product pages 2167 (3 mm) and 2168 (5 mm), retrieved 2026-12-06. No numbered
datasheet exists.

| Check | Value |
|---|---|
| Supply | 3.3–5.5 V |
| Emitter current | 10 mA at 3.3 V, 20 mA at 5 V |
| Receiver | open collector, sinks up to 100 mA, needs a pull-up (10 kΩ suggested) |
| Response | < 2 ms |
| Range | 25 cm (3 mm), 50 cm (5 mm) |

**Front end:** emitter and receiver powered from +5 V over the front-module cable. The receiver's
output is pulled up on the carrier with 10 kΩ to **+3V3**, then 1 kΩ (ruling R52; 100 Ω before it) → BAT54S → 74LVC1G17 →
`LICK`. The open collector never needs 5 V on the signal line.

**UNVERIFIED:**

- the output's polarity (LOW when the beam is broken, or when it is made) was not found in an
  opened document. It is checked on the bench;
- the part is **not sealed**. It sits at a spout that is licked and washed (spec §9.4).

**Alternative:** a sealed industrial through-beam sensor (M8 or M12 body, NPN output). None was
opened. This is the likely replacement if the hobby part fails in the cage.

### 9.2 Camera exposure input: an isolated opto LED, driven from the camera side

**Ruling R26.** The exposure input is isolated and driven from the camera side:

- the connector carries the opto LED's **anode and cathode** and nothing else;
- the LED side has a series resistor, a shunt and a reverse diode, sized for camera outputs of
  3.3–24 V;
- the carrier side is the **phototransistor only**, pulled up to +3V3.

No carrier rail reaches the camera, and no camera rail reaches the carrier. The first version of
this section powered the LED from the carrier's +3V3. That did not isolate, and a 24 V output
would have driven the LED backwards from the camera side. The camera is chosen in the host plan
(ruling R22).

**The camera outputs this has to accept.**

- **Basler ace 2 Basic a2A1920-160ucBAS** (Basler documentation AW001406, version 139, 19
  November 2026; marked as a draft of a model not yet in series production):
  - the M8 6-pin connector has **no opto-coupled output**. Pin 2 (Line 1) is an opto
    *input*; pins 4 and 5 (Lines 2 and 3) are GPIO; pin 6 is GPIO ground;
  - a GPIO used as an output: 3.3–24 VDC safe range, "≈ 650 Ω, with open collector" internal
    pull-up, residual ≈ 0.4 V at 50 mA, leakage < 60 µA, 50 mA maximum load.
- **FLIR Blackfly S** (wl-sync's `hardware/datasheet-params.toml`, `[flir_bfs_gpio]`, from
  FLIR's GPIO page): opto output, open collector, 24 V and 25 mA maximum. Its LOW level in
  FLIR's own table is 0.87–1.46 V (1.46 V at 3.3 V and 200 Ω).

**Define V_in** as the voltage the camera side puts across our two input pins when its output
is active. For an open-collector output pulled to V_ext, V_in = V_ext − the output's LOW level.
**The design range is V_in = 2.9–24 V.** 2.9 V is a 3.3 V supply less Basler's 0.4 V residual.

**Parts and values.**

| Ref | Part | Role |
|---|---|---|
| R_s | 1.0 kΩ 1 %, rated ≥ 1 W (2512) [call] | sets I_F |
| R_sh | 4.7 kΩ across the LED [call] | holds the LED off against output leakage |
| D_r | BAT54 (single), antiparallel to the LED | reverse protection |
| U | TLP291, rank **GB** | the isolator |
| R_pu | 22 kΩ to +3V3, carrier side [call] | collector pull-up, then 74LVC1G17 → `CAM_FRAME` |

**The arithmetic.** TLP291 figures are from the Toshiba datasheet dated 2014-09-22. BAT54 figures
are from Diodes DS11005 Rev. 35-2. VF is 1.1 min, 1.25 typ and 1.4 max at 10 mA.

- **Least LED current**, at V_in = 2.9 V with VF taken at its 1.4 V maximum:
  - I(R_s) = (2.9 − 1.4) / 1010 Ω (R_s at +1 %) = 1.49 mA;
  - R_sh takes at most 1.4 / 4.7 kΩ = 0.30 mA;
  - **I_F ≥ 1.19 mA**. That is above the 1 mA at which Toshiba guarantees rank GB's
    saturated CTR (≥ 30 % at IF = 1 mA, VCE = 0.4 V).
- **Most LED current**, at V_in = 24 V with VF taken at its 1.1 V minimum (VF rises with current,
  so 1.1 V is a floor above 10 mA):
  - (24 − 1.1) / 990 Ω (R_s at −1 %) = **23.1 mA** (less R_sh's 0.23 mA);
  - that is within the TLP291's 50 mA IF rating, Basler's 50 mA and the BFS's 25 mA;
  - R_s dissipates 23.1² mA² × 1.0 kΩ = **0.53 W**, so it is rated ≥ 1 W.
- **One resistor covers the range**, because 2.9–24 V spans 8.3× and the allowed current spans
  1–25 mA (25×). A constant-current diode or CCR would cut R_s's dissipation. None was opened,
  so none is chosen (**UNVERIFIED** alternative).
- **Off state.** Toshiba specifies the phototransistor's IC(off) ≤ 10 µA at VF = 0.7 V,
  VCE = 48 V. R_sh keeps the LED below 0.7 V for any camera-side leakage up to
  0.7 V / 4.7 kΩ = 149 µA. Basler's < 60 µA gives 0.28 V. On the carrier side, 10 µA × 22 kΩ =
  0.22 V, so the node stays at ≥ 3.08 V, above the LVC1G17's VT+ ceiling of 2.74 V (§6).
- **On state, carrier side.** The pull-up needs (3.3 − 0.4) / 22 kΩ = 0.13 mA. Rank GB's
  guaranteed saturated CTR at IF = 1 mA gives ≥ 0.30 mA at VCE 0.4 V, so the node is ≤ 0.4 V,
  under VT− 0.89 V. **The CTR guarantee is stated at IF = 1 mA only.** Applying it at
  ≥ 1.19 mA assumes CTR does not fall as IF rises above 1 mA. Rank Y has no saturated-CTR
  minimum, so GB is required.
- **Reverse polarity.** With 24 V applied backwards, D_r conducts (24 − 0.5) / 1.0 kΩ ≈ 24 mA,
  inside the BAT54's 200 mA IO. The LED sees at most the BAT54's VF, ≤ 0.5 V at 30 mA, against
  its 5 V VR rating. In normal use D_r is reverse-biased at ≤ 1.4 V, and its IR is ≤ 2 µA even
  at 25 V.

**Cases outside the range, and UNVERIFIED cases.**

- **A BFS on a 3.3 V external supply** gives V_in = 3.3 − 1.46 = 1.84 V. That is below 2.9 V, and
  I_F would be ≈ 0.14 mA. **Run a BFS's output from ≥ 5 V**: FLIR's 5 V row gives a 0.87 V LOW,
  so V_in is 4.13 V.
- **The Basler's internal ≈ 650 Ω pull-up goes to a rail Basler does not state.** If an external
  V_ext above that rail is wired through our input to the line, current flows through our LED
  into the pull-up while the output is *off*. The LED could light in the off state. Use of the
  ace 2 Basic GPIO with this input is **UNVERIFIED until the bench checks it**, with V_ext ≤
  that rail or the GPIO used in its sourcing sense.
- **Polarity:** an active camera output lights the LED and pulls `CAM_FRAME` LOW. The recorder
  records both edges either way.
- **Speed.** Toshiba gives ton 0.5 µs, ts 25 µs and toff 40 µs typ at RL 1.9 kΩ, VCC 5 V,
  IF 16 mA (TLP291(SE Rev.3.0, 2026-09-30, p.4 §10; the 2014 copy gave 2, 30 and 60). With
  22 kΩ the turn-off is slower. A fixed delay is calibratable; a varying one is not. A
  logic-output opto is the alternative if the bench shows jitter. None was opened, so it is
  **UNVERIFIED**.

**TLP291 (GB):** LCSC **C55144**, TLP291(GB-TP,SE, extended; DigiKey TLP291(GB,SE Active. CTR at
IF 5 mA, VCE 5 V: Y 50–150 %, GR 100–300 %, GB 100–600 % (Toshiba TLP291(SE Rev.3.0,
2026-09-30, p.3 Table 8.1; the 2014 copy gave GB 100–400 %, and no check uses the ceiling).
Isolation 3750 Vrms. The PCB keeps
the LED side's copper apart from DGND; the clearance is Task 13's.

---

## 10. Light: Patlite LE-301 (12 V, R/A/G) and three AO3400A

### 10.1 Signal light: Patlite LE, 3 tiers, 12 V AC/DC

Source: Patlite LE series datasheet (PDF dated 2015-12-18 / 2016-02-12) and catalog page 65, as
served by Wolf Automation.

| Check | Value |
|---|---|
| Model code | LE-3**01**…: 3 tiers, "01" = AC/DC 12 V |
| Signal-line current per tier at 12 V | R and Y 50 mA; G and C 40 mA; B 44 mA |
| Input | NPN or PNP compatible |
| Protection | IP54 (pole mount IP23) |
| Suffix | W = direct mount; FB = built-in flashing and buzzer; none = steady |

The **steady** version is chosen, because the MCU makes the flash patterns (GREEN_SLOW,
RED_FAST, `light.py`). The largest current is 50 + 50 + 40 = **140 mA**, if all three tiers are on
at once.

**UNVERIFIED:** the exact order code (LE-301W-RYG?) and its lifecycle. DigiKey did not return it.
Spec §10 allows ≤ 24 V.

**Rejected:** Patlite LR4. patlite.com lists it at 24 V DC or AC only (LED unit 40 mA typ, 45 mA
max), with no 12 V model.

### 10.2 Low-side switches: AOS AO3400A

Source: Alpha & Omega AO3400A datasheet, Rev 3.1, July 2023. LCSC **C20917** (**basic**).

| Check | Value |
|---|---|
| VDS; VGS | 30 V; ±12 V |
| ID | 5.7 A |
| VGS(th) | 0.65 / 1.05 / 1.45 V |
| RDS(on) | < 48 mΩ at VGS 2.5 V; < 32 mΩ at 4.5 V |
| Ciss | 630 pF |

The gate is driven from an RP2350 pin: VOH 2.62 V min (Table 1683) is above 2.5 V, the voltage
at which RDS(on) is guaranteed. At 50 mA the drop is 2.4 mV. Each gate gets a pull-down (plan
Task 9), so the light is dark through boot.

---

## 11. Connectors

| Use | Part | Checked values | Source | JLCPCB |
|---|---|---|---|---|
| Dose out, witness in, barcode out, mass module in (ruling R76) | Würth Elektronik **60312002114503**, WR-SMA jack, 50 Ω, vertical, through-hole (×4). Second source, same holes: Cinch **142-0701-201** | Würth: DigiKey Active, 2 000 in stock, $5.47 (2026-12-13). Holes Ø1.5 ±0.05 and 4 × Ø1.7 ±0.05 on a 5.08 mm square; tails 3.94 mm; 9.56 mm above the board; flange top 1.66 mm. KiCad's `Connector_Coaxial:SMA_Wurth_60312002114503_Vertical` has the same holes. Cinch: Active, 28 613 in stock, $6.92; 5.08 mm square, holes 1.57 and 1.70, tails 3.94 mm | Würth datasheet rev 001.000, 2018-03-19 (sha256 `988148de…6964`); Cinch datasheet (sha256 `1410f930…3ee0`); both drawings viewed | not checked |
| Board to box, for each of the four (ruling R76) | First choice: Neutrik **NBB75FI**, an insulated BNC feedthrough in the panel (×4), and Cinch **415-0028-012**, BNC plug to SMA plug, RG-316, 12 in (×4). Alternative for both: Pasternack **PE3W01634-12**, 12 in of RG58C/U, SMA male to "BNC Female Bulkhead Isolated Ground" (×4) | **Nothing is bought until the box's depth and panel thickness are known.** NBB75FI: DigiKey Active, $13.35, 165 in stock; "Isolated panel mount", > 5 GΩ, 1.5 kV DC (between which parts is not said), < 50 V, 75 Ω; hole Ø12.7 +0.1/0, flat 5.6 from the centre, 34 mm long, no maximum panel thickness given. 415-0028-012: DigiKey Active, $27.33, 282 in stock; its SMA plug has a 5/16 in nut. SMA torque 0.57 N·m, the jack's datasheet. Others: procurement-check §4. Pasternack: DigiKey Active, $69.84 (2026-12-13; stock not shown). Panel: D-hole Ø12.83 +0.13/0, flat at 11.99 +0.13/0, panel ≤ 3.30 mm, 5/8 in hex nut. Cable Ø4.95 mm, bend radius 24.9 mm once, 49.8 mm repeated. The isolation is stated in the maker's table only, with no test voltage, and no IP rating is given | Neutrik data sheet, 06.08.2025 (sha256 `f1337197…b940`) and drawing 3102 ST 2505 (`0708eda8…4e2d`); Cinch cable guide (`725dc2ca…ef8f`) and plug drawing C-142-0403-011/020 (`4ec49bac…a6d8`); Pasternack datasheet Rev 1.0 (sha256 `9d0c2d93…bf8e`) | panel part, not assembled |
| Front module | Phoenix Contact **1556854**, SACC-DSIV-M12FS-8CON-L180: M12, 8-pos, A-coded female, rear mount, M12 × 1 with locking nut | Rated 30 V (≥ 12 V), 2 A at 40 °C, IP67, coding A, IEC 61076-2-101, solder pins | Phoenix online-catalog PDF, 11.11.2013 | panel part, not assembled |
| Front module, photodiode (ruling R44, §16.4) | Neutrik **NC3FD-LX-BAG**, XLR 3-pole female panel receptacle, solder cups; cable Belden **8761** (one shielded pair) | ≤ 4 pF between contacts, 16 A, < 50 V; 8761 150 pF/m conductor to other + shield, 100 % foil, drain | Neutrik data sheet (26.08.2026); Belden Technical Data Sheet Rev. 0.537 | panel part, not assembled |
| Camera exposure in | 2-pos terminal carrying only the opto LED's anode and cathode (§9.2, R26), wired from the camera's own I/O cable (a Basler M8 6-pin, for example) | Basler: camera side M8 6-pin male, A-coded (IEC 61076-2-104); ≥ 0.14 mm², shielded twisted pair; ≤ 10 m | Basler page (§9.2) | not checked |
| 12 V in | 2-pos pluggable terminal block, Phoenix MC 1,5/2-G-3,81 (**1803277**) [call] | DigiKey Active | Phoenix's PDF **did not download**: ratings **UNVERIFIED** | not checked |
| Host USB | GCT **USB4105-GF-A**, USB 2.0 Type-C receptacle | 5 A on VBUS pins collectively; 48 V DC rating | GCT drawing Rev A3, 27/02/23 | C3020560, extended |
| Pi | 2×20, 2.54 mm socket mating the Pi 5's header, e.g. Samtec ESQ-120-xx-G-D (elevated) [call] | 5.7 A per pin (2 pins powered); stack height set by the enclosure. Fitted: ESQ-120-23-G-D, 13.59 mm body on the CM5 IO Board's THD-20-R (2.50 mm insulator): 16.09 mm (procurement-check B4) | Samtec ESW/ESQ catalog page; ESQ print Table 1; Toby/Valcon THD-xx-R | not checked |
| Load cell | 4-pin header or terminal block | — | not chosen: **UNVERIFIED** | — |

**The front-module connector:**

- **Panel or PCB.** 1556854 is a panel feed-through with solder cups, wired to the board, not
  soldered to it. The PCB-mount variant (1557549, -THR) appeared in a search but was not opened,
  so it is **UNVERIFIED**.
- **The shield.** An M12 A-coded 8-pin has no ninth pin for it. The shield bonds through the
  coupling nut to the panel. Phoenix's sheet does not state the shield path: **UNVERIFIED**.
- **Proposed allocation [call], for Task 11:** photodiode anode and cathode (2), lick +5 V, GND
  and signal (3), and 3 spare. Every conductor is ≤ 5 V, inside the ≤ 12 V rule.

**The Pi header's pin numbering** (Pi GPIO → header pin) is not repeated here. Task 9 reads it
from Raspberry Pi's documentation (§14.2).

**USB-C on a device needs Rd on CC1 and CC2.** Task 9 sourced it: 5.1 kΩ (§14.3).

---

## 12. JLCPCB summary

| Part | LCSC | Class |
|---|---|---|
| AO3400A | C20917 | basic |
| TLP291 (GB) | C55144 | extended |
| TLV3201 | C105188 | extended |
| BAT54S | C571351 | extended |
| Würth 60312002114503 | not looked up | — |
| USB4105-GF-A | C3020560 | extended |
| ADS131M02, ADS1220, SN74AHCT1G126, SN74LVC1G17, OPA376, CDC6CE008192, BPW34 | not found by MPN | **UNVERIFIED** |
| PGA2350, load cell, signal light, M12, break-beam | modules or off-board | PGA2350 consigned pre-pinned (R57); the rest off-board, wired |

The LCSC website API (`wmsc.lcsc.com`) returned non-JSON on 2026-12-06. Passives are not listed;
JLCPCB's basic library covers 0.1 % resistors only partly, which Task 13 checks.

---

## 13. What this changes, and the rulings it led to

**Ruled** (2026-12-06; every ruling is in `docs/rulings.md`):

1. **R18, two ADCs.** ch0 is the ADS1220's latest conversion, held between its 20 SPS updates.
   `index` and `scale_drdy` stay on the ADS131M02's 250 SPS data-ready, and the ADS131M02
   starts only after the ADS1220's first conversion. The interface note (§7) states this.
   `policy.py`'s `adc_drdy` is the ADS131M02's.
2. **R19, `DOSE_OE_N` → `DOSE_OE`** (active high, pulled down). The plan carries it.
3. **R25, the dose LED-current floor is 0.68 mA** (§5), and the CTR needed is ≈ 7.4 %. That is the
   nominal-VF figure; R37 adds the bounded worst case, 0.613 mA (CTR ≈ 8.2 %), against wl-xreward
   §12's 0.5 mA.
   wl-xreward's §12 row will accept ≤ 0.5 mA.
4. **R26, the camera input is isolated and driven from the camera side** (§9.2).
5. **R20/R21** (wl-xreward's opto part and the witness floor) are reflected in §5 and §7.

**Plan changes for the sheets (Task 11, `scales`):**

- new nets `LC_CS_N` and `LC_DRDY` on free FT pins, proposed **MCU GPIO23 and GPIO24**
  (PGA2350 pads I5 and J6). `LC_DRDY` goes to the MCU only;
- the ADS1220's REFP0/REFN0 go to the bridge's excitation at the connector; excitation is
  +3V3_A, 8 mA;
- the ADS131M02's ch0 inputs go to AGND;
- ch1: 100 Ω, then 82.5 kΩ / 22.1 kΩ, with **no diode to AGND** (§4.1);
- the oscillator feeds the ADS131M02's CLKIN only; the ADS1220 runs on its internal oscillator.

**Concerns:**

- **Cell temperature drift** (24 mg/°C) and the ADS1220's offset drift (16 typ, 61 max mg/°C)
  are the limit on a start-to-end drip-catch reading, not noise. The datasheet offers two
  mitigations: shorting the inputs (mux 1110b) to read the offset, and reversing the input
  polarity (mux 0110b against 0000b) (SBAS501D §8.6.2, register 00h, MUX bits). Both change what the
  stream carries, so they are not adopted here. The ADS1220 also has an internal temperature
  sensor.
- The white-noise assumption behind every σ in §1.
- The ch1 divider ratio has to be measured per board (§4.1).
- The Basler GPIO pull-up rail and the break-beam's polarity are unknown (§9).
- **Task 6 must keep `DOSE_OE` from being latched HIGH** across a switched-core power-down
  (RP2350 §9.7; §5 here).
- wl-xreward's Step 9f return path, its witness floor (now 10 kΩ nominal, ±1 % allowed, a
  requirement: rulings R-L65, R-L71) and its ≤ 0.5 mA acceptance row are committed at
  wl-juicer-build a7c1132, pushed since (`origin/wl-juicer-build` at 134ff0a contains it;
  §5, §7; updated at counterpart notes r2 and r3).
- The Basler page is a draft of a model not yet in production.
- Patlite's order code and lifecycle are unverified (§10.1).

---

## 14. Added at plan Task 9 (the `pi_mcu` and `power_light` sheets)

Every number below is in `datasheet-params.toml` under the key named.

### 14.1 PGA2350 GND pads: read from Pimoroni's pinout diagram

The schematic draws GND as one pin "A1" ×6 (§2). The pinout diagram (the PDF already hashed as
`pga2350.sha256_pinout`; the same artwork is `pga2350_pinout_diagram.webp` in Pimoroni's own
`github.com/pimoroni/pga` @ 98b58de) has four GND callouts. At the top left one line runs
through **A1** and ends on **B2**, with a connection dot on each pad and a copper link drawn
between them; the top right does the same through **A10** to **B9**; the bottom callouts end on
**J1** and **J10**. That is all six pads, from Pimoroni's drawing, and it agrees with the
elimination. Three community KiCad symbols that use the A1–J10 names (UzixLS/kicad-libs-my,
bytendomods/BYT-KICAD-LIB, MaverickUK/IDESynthBay) list the same six; they are corroboration,
not a source. No Pimoroni KiCad footprint was found. **Bench-day check kept:** continuity from
each of the six pads to the module's GND before first power.

The schematic also shows what the module already carries, so the carrier does not repeat it:
27.4 Ω series resistors on USB_DP/USB_DM (R1, R2), which the RP2350 requires (RP2350
datasheet Table 1678); 2.2 µF on VB; and a 100 kΩ pull-up from VB to 3V3_EN (R4), so 3V3_EN is
left open (`pga2350.module_*`).

### 14.2 Pi 5 header numbering

No Pi 5 symbol is stocked; the sheet uses `Connector:Raspberry_Pi_4`. Raspberry Pi's
documentation (`gpio-on-raspberry-pi.adoc`, figure `GPIO-Pinout-Diagram-2.png`, repository
@ dca9d9c) says every current classic SBC has the 40-pin header and that the figure is the
standard layout for the B+ and later; `sbc-models.adoc` calls the Pi 5 the fifth-generation
classic SBC. The figure's BCM-to-pin map is `rpi_header.gpio_pins`. All 28 GPIOs, both 5 V pins,
both 3V3 pins and the eight GND pins of the KiCad symbol agree with it
(`tests/test_sheet_pi_mcu.py`).

### 14.3 USB-C device termination

Rd = **5.1 kΩ** to GND on each CC pin (USB Type-C Cable and Connector Specification R2.0,
August 2019, Table 4-25; `usb_typec.rd_kohm`). A ±10 % resistor lets the sink read the
source's current; 1 % parts are fitted. No ESD part was chosen in §11, so none is fitted.
The module runs from the Pi's +5V, never from VBUS_HOST.

**VBUS_SENSE (ruling R34).** A self-powered device must drop its D+ pull-up when the host's VBUS
goes away (USB 2.0 §7.1.5.1), and TinyUSB forces VBUS detect, so the carrier senses it:
VBUS_HOST → 47 kΩ → VBUS_SENSE → 68 kΩ → GND, to MCU GPIO25 (`design.vbus_sense_*`, 1 %). At
5.25 V the node is ≤ 3.13 V, under 3.3 V and under the 3.63 V an FT pin tolerates unpowered
(`rp2350.vpin_ft_max_v_iovdd_0v`, Table 1680); at 4.40 V it is ≥ 2.58 V, over VIH 2.0 V
(`rp2350.vih_min_v`, Table 1683); 115 kΩ total. Firmware must disable GPIO25's reset
pull-down (36–113 kΩ): at 36 kΩ it would pull the 4.40 V case to 1.47 V.

### 14.4 Power and light parts [call where marked]

| Use | Part | Values used | Source |
|---|---|---|---|
| +12 V fuse | Bourns **MF-MSMF050/24X** PTC, 1812 | Vmax 24 V; Ihold 0.50 A (23 °C), 0.25 A (85 °C); Itrip 1.00 A; R1max 1.3 Ω | MF-MSMF datasheet Rev. BE, Electrical Characteristics and Thermal Derating Table |
| Reverse polarity | onsemi **MBRS140T3G**, series Schottky, SMB | 40 V; 1 A; VF ≤ 0.6 V at 1 A | MBRS140T3/D Rev. 15 |
| +3V3 | Diodes **AP2112K-3.3TRG1**, SOT-23-5 | VIN ≤ 6.5 V abs.; 600 mA; dropout ≤ 200 mV at 300 mA; 1 µF X7R/X5R in and out | DS39724 Rev. 2-2 |
| Light fuse rating | — | "External Fuse 1A" in the supply line; LE-301 2.2 W | Patlite LE datasheet, wiring diagrams and model table |
| Gate network | 100 Ω series, 10 kΩ pull-down [call] | gate 2.62 × 10/10.1 = 2.59 V ≥ 2.5 V | `rp2350.voh_min_v`, `ao3400a.rds_on_max_mohm_2v5` |
| 12 V bulk | 10 µF 50 V X7R, 1210 [call] | — | no datasheet asks for it |
| Light connector | Phoenix MC 1,5/4-G-3,81, pin 1 +12V, 2 red, 3 amber, 4 green [call] | — | same family as the 12 V input (§11) |

**Why the LDO and not the module's regulator.** The plan's brief takes +3V3 from +5V through an
LDO, and nothing here says the PGA2350's own 3V3 output feeds the carrier; the module's
regulator is rated 300 mA for the module. The two 3.3 V rails both come from the Pi's +5V. If
the carrier's rail is up while the module's is not, a 3.3 V signal is still inside the FT pins'
unpowered limit of 3.63 V (`rp2350.vpin_ft_max_v_iovdd_0v`).

**The voltage the light sees** is the supply less ≤ 0.24 V across the PTC and ≤ 0.6 V across the
diode: 11.2–11.6 V from 12.0 V. Patlite's sheet gives no tolerance for the 12 V model, so
whether 11.2 V lights it fully is **UNVERIFIED** (a bench row).

**The AO3400A pin numbers** are now in `ao3400a.pins` (G 1, S 2, D 3): the page-1 SOT23 top
view puts the pin-1 dot beside G.

---

## 15. Added at plan Task 10 (the `reward` sheet)

> **Most of this section is retired by R77 (2026-12-19).** Its numbers were for the copper dose
> and witness links (J6, J7, R31, R33, R34, the BAT54S and `dose_out.cir`, `witness_in.cir`).
> §17 holds the fibre design. What stays current: the dose buffer's OE pull-down and the `RWD_CMD`
> tap's role (§15.1, §17.5).

Every number below is in `datasheet-params.toml` under the key named. wl-xreward's values are
under `[wl_juicer]`, read at wl-juicer-build a7c1132 (efd5a27 until counterpart note r2; its
designators from its `hardware/gen/bnc_designators.py`).

### 15.1 Parts and values

| Use | Part or value | Source |
|---|---|---|
| Dose buffer | SN74AHCT1G126DBVR on +5V, OE active high (§5) | SCLS380L |
| `DOSE_OE` pull-down | 10 kΩ [call] | `design.dose_oe_pulldown_kohm`; TI §7.1's rule |
| `DOSE_MCU` pull-down | 10 kΩ [call] | `design.dose_in_pulldown_kohm`; spec §6.5 |
| Dose series | 100 Ω | `design.dose_series_ohm`; spec §6.5, wl-xreward §2.1 |
| Gate pull-down (R32; the BNC-side pull-down until R81) | **4.7 kΩ** (R126; 47 kΩ before) | `design.fib_gate_pulldown_kohm`, §17.5 |
| `RWD_CMD`, witness, barcode buffers | SN74LVC1G17DBVR on +3V3 (§6) | SCES351Y |
| Witness clamp | BAT54S-7-F, pin 1 to GND, pin 2 to +3V3, pin 3 on the node (§7) | DS11005 p.1, SOT23 BAT54S drawing |
| Witness series, pull-up | 100 Ω; 10 kΩ to +3V3 | spec §6.3; `design.witness_pullup_kohm` |
| Barcode series | 100 Ω [call] | `design.barcode_series_ohm` |
| Barcode input pull-down | 100 kΩ [call] | `design.barcode_pulldown_kohm`; SCES351Y §8.4.1 |
| Bypass | 100 nF X7R, 0603, one per IC | SCLS380L §8.3, SCES351Y §8.3 ("0.1 µF") |
| Jacks | Würth 60312002114503 SMA ×3, `SMA_Wurth_60312002114503_Vertical`; BNC at the box's wall (nets keep the name `_BNC`) | §11; ruling R76 |
| wl-xreward's TVS (modelled, not fitted here) | Bourns CDSOD323-T08L: VWM 8.0 V, VBR ≥ 8.5 V, ID ≤ 2 µA at VWM, 1.0 pF typ | Bourns CDSOD323-TxxLC data sheet REV. 04/25/23, p.1 (`[cdsod323_t08l]`) |
| wl-xreward's D5 clamp (D3 before its Step 9g; modelled, not fitted here) | Nexperia BAT54,215: IR ≤ 2 µA at VR 25 V, 25 °C (Table 7, a maximum only); Fig 2 typical IR at 25/85/125 °C | Nexperia BAT54 series product data sheet Rev. 5, 2012-10-05 (`[nexperia_bat54]`); nexperia.com refused the download (403), copy from a distributor mirror, hashed |

**The 47 kΩ (retired with J6, R77; R32 is now the gate pull-down, §17.5 and R81).** With the buffer Hi-Z and the juicer unplugged, the line and the `RWD_CMD` tap
are held only by this resistor, against IOZ 2.5 µA plus the tap's II 5 µA: 0.35 V, under the
LVC1G17's VT− minimum of 0.89 V. 100 kΩ would give 0.75 V, 0.14 V from the threshold. It costs
the LED about 2 µA (0.682 mA in SPICE, not 0.684 mA, in the nominal-VF case).

**The barcode buffer is 3.3 V, not 5 V [call].** A lab receiver uses the house front end,
100 Ω → BAT54S to its own +3V3. A 5 V drive through our 100 Ω and theirs would push about
(5 − 3.3 − 0.3) V / 200 Ω ≈ 7 mA into that receiver's 3.3 V rail. The LVC1G17's VOH ≥ 2.4 V at
−16 mA (§6) still clears a TTL VIH of 2.0 V. `BARCODE` reaches MCU GPIO20 directly (3.3 V to
3.3 V), as the plan's pin table has it: the pin table and the `pi_mcu` sheet put both pins on
one net, and no 5 V is involved, so no buffer is needed there. (An earlier §6 listed a buffered
"tap to the MCU"; there is none.)

### 15.2 The witness pull-up floor, derived (rulings R21, R35, R36, R38)

U9's sink, from the GB CTR floor at the witness LED's weakest current, derated:

| Factor | Value | Source |
|---|---|---|
| CTR floor, Rank GB | ≥ 100 % at IF 5 mA, VCE 5 V; no credit taken for the rise to 6.3 mA | TLP291 2014-09-22, p.2 rank table (`tlp291.ctr_min_pct_gb_5ma`) |
| LED current | 6.3 mA, the weakest drive | wl-xreward a7c1132, `bnc_loops.py` ISINK_WORST (`wl_juicer.witness_if_worst_ma`) |
| Temperature, 25 → 66 °C | IC × 0.75 | TLP291 p.7 IC–Ta reference curve at IF 1 mA, the steeper one, as wl-xreward's §2.3 and its part-selection §13.2 read it (`wl_juicer.witness_ic_k_66c`). Reference, not guaranteed |
| VCE(sat), 25 → 66 °C | 0.30 V × 1.20 = 0.36 V | TLP291 p.4 guarantee (25 °C) and p.7 VCE(sat)–Ta reference curve, as wl-xreward §2.3 (`wl_juicer.witness_vce_sat_k_66c`) |
| LED ageing | CTR × 0.25, **the design case** (ruling R38(b)); × 0.5 reported beside it | **The TLP291 datasheet gives no CTR-against-hours curve.** Toshiba's one published figure is generic: application note AKX00788 Rev 3.0, p.12 §2.4.1, "consider the degradation of CTR to be 50% (Dt =0.5)" over ten years, from a life test at IF 20 mA, 25 °C (read in wl-xreward's spec §2.3, which designs to it, ruling R-L65). **× 0.25 is our own extra conservatism beyond that figure**, not a source. Toshiba's FAQ opto-009 says LED degradation dominates; Renesas R08AN0015 (Rev.1.00, 2024-08-30) says such data is supplied per request. wl-xreward's §12 re-measures the witness headroom after 1000 h armed. `design.witness_k_age`, `design.witness_k_age_reported` |

Sink at 66 °C: 1.00 × 6.3 mA × 0.75 × 0.25 = **1.18 mA** (× 0.5: 2.36 mA). A pull-up R asks
I = (rail − VCE(sat)) / (R + 200 Ω), at the rail's +1.5 % end of 3.3495 V. The floor is the
largest R needed by three constraints, at 66 °C (the binding corner):

| Constraint | Current limit | Floor |
|---|---|---|
| Constraint | Current limit (× 0.25) | Floor (× 0.25, design) | Floor (× 0.5, reported) |
|---|---|---|---|
| U9 can sink it | 1.18 mA | 2.33 kΩ | 1.07 kΩ |
| **U9 stays inside the VCE(sat) guarantee** (forced ratio IC/IF ≤ 0.3, the p.4 test point of 2.4 mA at 8 mA, scaled by the same 0.75 and ageing factor) | 0.354 mA | **8.24 kΩ** | 4.02 kΩ |
| LOW ≤ VT− min 0.89 V − 0.15 V guard | 1.9 mA | 1.37 kΩ | 1.37 kΩ |

**The fitted pull-up must clear max(our derived floor, wl-xreward's floor) = max(8.24 kΩ,
10 kΩ nominal ±1 %) = 10 kΩ: since R-L65/R-L71 wl-xreward's floor binds, and the fitted 10 kΩ
0.1 % (ruling R71) meets it** (rulings R38(a), R38(b); wl-xreward R-L71: "10 kΩ nominal with ±1 % allowed, so
≥ 9.90 kΩ actual"). Under R-L64 (4.7 kΩ) ours bound. Since ruling R71 R34 is 0.1 %
(§15.4), so its low end is 9.99 kΩ. At 10 kΩ and 66 °C the loop asks 0.299 mA, 84 % of the
0.354 mA saturation limit; R34's −0.1 % end, 9.99 kΩ, is the LOW's corner and is tested too.
(`tests/test_spice_reward.py::test_witness_pullup_floor_is_derived_and_10k_clears_it`,
`::test_witness_reads_low_when_sunk`.)

### 15.3 TLP291 document status

The 2014-09-22 datasheet copy hashed in `[tlp291]` carries a "Not Recommended for New Design"
watermark on its curve pages. wl-xreward's `gen_juicer_interface.py` (efd5a27, the `TLP291_RANK`
comment, citing its spec §14) names the current orderable as the (SE series (TLP291(GB,SE and
TLP291(GB-TP,SE, Active at DigiKey on 2026-12-06), and says its tables are confirmed against
these before BOM lock. That is wl-xreward's part to order. Our camera input (§9.2) uses
the same part and inherits the same check.

### 15.4 The released HIGH at 66 °C (ruling R38(c))

With wl-xreward powered and U9 off, every leakage on its side is drawn through our pull-up,
R34. The node must stay above the LVC1G17's VT+ max, 2.74 V, at the +3V3 rail's low end,
3.2505 V. The larger the pull-up, the less may leak, so **the budget is taken at R34's
tolerance end, 10.01 kΩ**: since ruling R71 R34 is a 0.1 % thin-film part, **YAGEO
RT0603BRB0710KL** (YAGEO RT series product specification V.17, 2026-02-12, p.2 ordering code:
B = ±0.1 %, B = 10 ppm/°C; Table 2: RT0603 1/10 W at 70 °C, 0.1 % at ±10 ppm/°C from 4.7 Ω to
680 kΩ; DigiKey Active, 5 986 in stock, 2026-12-07; `[yageo_rt]`,
`design.witness_pullup_tol_pct`, `design.witness_pullup_mpn`). It dissipates 1.1 mW. That
gives at most **51.00 µA in all, 44.00 µA** once our own 7 µA (LVC1G17 II 5 µA, BAT54S 2 µA,
the carrier at lab ambient ≤ 40 °C, assumed) is taken out. Our ESD321 at J7 (ruling R46) adds
≤ 50 nA, which leaves 43.95 µA. R34's TCR, 10 ppm/°C over the carrier's ≤ 15 K above 25 °C,
adds ≤ 0.015 %, under 10 nA. The 9.99 kΩ low end still meets wl-xreward's 9.90 kΩ floor
(§15.2). wl-xreward's interior is at 66 °C.

**43 µA is a hard ceiling** (ruling R71). Against wl-xreward's promise of ≤ 43 µA the margin
is about **0.95 µA, about 9.5 mV** at the node (10.01 kΩ, the low rail, the ESD321 counted).
The 2.74 V it is measured against is VT+ max from SCES351Y §5.5's **VCC 4.5 V row**:
the table has no 3.3 V row, and its 3 V row's maximum, 1.92 V, is lower, so 2.74 V is
conservative, but it is the only bound the datasheet guarantees at our rail (§6). The hot
case rests entirely on wl-xreward's per-board measurement at its §12 hot soak: our own bench
row 11 checks the released HIGH at lab ambient only, so nothing on our side tests it at
66 °C.

*Corrected at counterpart note r2, then at ruling R71.* This section used the nominal 10 kΩ
until r2, and so said 51 µA in all and 44 µA for wl-xreward; wl-xreward adopted that 44 µA as
its promise (its Step 9h, ruling R-L69). At the 1 % part's 10.1 kΩ, R34 until R71, a 44 µA
leak put the node at 2.735 V, under VT+ max. Our
error, reported to wl-xreward; its ruling R-L71 (Step 9i, a7c1132) now promises **≤ 43 µA at
66 °C on every board**, measured at its §12 hot soak on a 5.00 V / 10 kΩ 0.1 % fixture
(≥ 4.57 V) and sent to us per board (`wl_juicer.witness_leak_promise_ua_66c`). Its design
estimate is ≈ 18 µA (U9 7.5, D5 8.3, TVS2 2; its part-selection §13.3, spec §14), from
reference curves, **not a datasheet guarantee**. r2 then took the budget at the 1 % part's
10.1 kΩ, 50.5 µA in all and 43.5 µA for wl-xreward, which left 43 µA only 0.45 µA (5 mV);
ruling R71 made R34 0.1 % to widen that. At 10.01 kΩ with exactly 43 µA (counted once:
the bench's own juicer-side shunt and diode model switched off) SPICE puts the node at
2.7495 V, 9.5 mV over VT+ max, and 44 µA puts it under
(`tests/test_spice_reward.py::test_released_high_budget_is_taken_at_the_pullups_tolerance_end`).

| Leak at 66 °C | Interpolated (asserted) | Unscaled guaranteed rows (reported) | Source |
|---|---|---|---|
| U9 ICEO | 7.5 µA | 50 µA | TLP291 p.3, **ICEO ≤ 50 µA at Ta 85 °C, VCE 48 V** (the guaranteed hot row; `tlp291.iceo_max_ua_85c`). Carried down 19 K along p.6's ICEO–Ta reference curve, a straight line on its log axis from 0 to 110 °C at 0.0435 decade/K (`tlp291.iceo_dec_per_c`): × 0.149. The curve is a reference, not a guarantee |
| D5 (D3 before wl-xreward's Step 9g), Nexperia BAT54,215 | 8.3 µA | 30 µA | Nexperia BAT54 series Rev. 5, 2012-10-05 (`[nexperia_bat54]`). **Table 7 gives only a maximum, IR ≤ 2 µA at VR 25 V, 25 °C; no typical.** Fig 2 (typical): 0.42 µA at 25 °C and 24 µA at 85 °C at VR 3.3 V; log-interpolated to 66 °C, 6.7 µA; × 1.25, Table 7's 2 µA maximum over Fig 2's own 1.6 µA typical reading at 25 V, 25 °C. The 85 °C column takes Fig 2's 85 °C curve × 1.25 |
| TVS2, CDSOD323-T08L | 2 µA (assumed) | 2 µA (assumed) | Bourns REV. 04/25/23 p.1: ID ≤ 2 µA at VWM 8 V, 25 °C. **No temperature data.** Assumed not to exceed 2 µA at 3.3 V and 66 °C |
| **Node** | **2.99 V, clears 2.74 V by 0.25 V** (also at 10.01 kΩ) | **2.35 V, below 2.74 V** | `test_witness_reads_high_when_released_at_66c`, `test_witness_released_66c_headroom_for_the_record` |

The interpolated column leaves about 26.2 µA of the 44.00 µA budget unused, so TVS2 could leak
up to about 28 µA at 66 °C before the node falls to 2.74 V. **On the unscaled rows the HIGH is
not proven.** No pull-up satisfies both: that case needs ≤ 5.7 kΩ, and the × 0.25 floor is 8.24 kΩ.
**Ruling R39.** The design case is the guaranteed leakage rows scaled to 66 °C along each
vendor's own reference curve (Toshiba p.6, Nexperia Fig 2 × 1.25): 2.99 V. The unscaled 85 °C
rows, taken at 66 °C beside the × 0.25 ageing floor, are reported and not designed to, because
that stack combines worst cases that no source gives at this temperature. A lost released HIGH
is not silent: no witness pulse arrives, so acknowledged-but-unwitnessed doses reach the 15
that ruling R12 lets wl-xcon hold (`docs/wl-xcon-interface-note.md` §4; the same 15 as
`DOSE_QUEUE` in `wl_xarcade/bridge/policy.py`), dosing stops, and the recorder log shows
`Ack`s without witnesses. Each board is checked at commissioning (`firmware/README.md`, bench
row 11: LOW ≤ 0.89 V and released HIGH ≥ 2.74 V at our pin). If one fails, the fallback is a
receiver with a lower guaranteed VIH (none verified yet; below), decided on wl-xreward's
per-board figures, before or at bring-up; wl-xreward's spec §14 names it as our action, fed by its per-board hot-soak leakage
figures (§12).

**No verified fallback receiver exists yet (ruling R72, replacing R71's choice).** Three TI
single gates in the LVC1G17's SOT-23-5 (DBV) pinout were read:

| Part | Input | Threshold at our 3.25–3.35 V rail | Verdict |
|---|---|---|---|
| SN74LVC1G34 (SCES519O, `[sn74lvc1g34]`) | buffer, **no hysteresis** | VIH ≥ 2.0 V, guaranteed at VCC 3–3.6 V (§5.3) | **Unusable on this line.** §5.3 limits the input transition rate to **10 ns/V** at VCC 3.3 V ± 0.3 V. U9's release through 10 kΩ is far slower: TLP291 p.7's Switching time–RL reference curve puts toff near 150 µs at RL 10 kΩ (IF 16 mA, VCC 5 V, 25 °C; our reading of the figure), tens of µs per volt. Outside that condition an input can oscillate as it crosses the threshold, and every extra edge reaches the MCU and the recorder. No budget is claimed for it |
| SN74LVC1G14 (SCES218AA, `[sn74lvc1g14]`) | Schmitt, **inverting** | VT+ ≤ 1.87 V at VCC 3 V, ≤ 2.74 V at 4.5 V (§5.5): no 3.3 V row | **No gain.** The same shape as the 1G17: the only bound that covers our rail is still 2.74 V. It would also invert `WITNESS` |
| **SN74AUP1G17** (SCES579J, September 2017, `[sn74aup1g17]`) | Schmitt, non-inverting | VT+ 1.88–2.29 V at VCC 3 V (§6.5); **no row above 3 V** | **The candidate to evaluate.** Not verified; see below |

What SCES579J says about the SN74AUP1G17:
- **Pins:** DBV 1 NC, 2 A, 3 GND, 4 Y, 5 VCC (§5 Pin Functions): the same as the LVC1G17, so it
  would fit U6's footprint.
- **Thresholds, −40 to 85 °C, VCC 3 V (§6.5):** VT+ 1.88–2.29 V, VT− 0.88–1.24 V, hysteresis
  0.79–1.31 V. VT− min is 0.88 V, so the LOW requirement with the 0.15 V guard becomes 0.73 V.
  Our LOW, 0.425 V at 66 °C (§7), meets it.
- **Supply and input (§6.3, §6.1):** VCC 0.8–3.6 V, and VI ≤ 3.6 V recommended (4.6 V absolute).
  The node is pulled to +3V3, which is at most 3.3495 V. The input does not take 5 V, unlike the
  LVC1G17, which matters only for the witness, not for `RWD_CMD`. The operating range is
  −40 to 85 °C.
- **II (§6.5):** ≤ 0.5 µA (−40 to 85 °C; 0.1 µA at 25 °C), against the LVC1G17's 5 µA. Our own
  leakage would fall from 7 µA to 2.5 µA.
- **Drive (§6.3, §6.5):** IOH/IOL ±4 mA at VCC 3 V; VOH ≥ 2.55 V at −4 mA, VOL ≤ 0.45 V at
  4 mA. Lower than the LVC1G17's.
- **DigiKey (2026-12-07):** Texas Instruments, Active, 93 795 in stock.

**Open, with SCES579J giving no answer:**
1. **VT+ at 3.3 V is unbounded by the datasheet.** The 3 V row is the highest, and VCC max is
   3.6 V, so no row brackets our rail from above. Whether its VT+ at 3.35 V sits below the
   LVC1G17's 2.74 V is not guaranteed. No budget is claimed for it.
2. **Its input-edge requirement, if any.** §6.3 has no Δt/Δv row, and §8.1 says the
   Schmitt-trigger inputs allow "slow input transition". But §8.3.2's generic text says inputs
   "need to have fast edge rates, as defined by Δt/Δv in Recommended Operating Conditions", a
   row that table does not contain. That is unresolved until TI or a bench answers it.
3. **Its drive into what `WITNESS` feeds.** In our netlist `WITNESS` runs from U6 pin 4
   directly to J1 pin 16 (the recorder's GPIO23) and U1 GP19, with no series resistor; the
   33 Ω parts are on the code bus (ruling R30). The DC load is two CMOS inputs. The edge into
   that trace with a ±4 mA part has not been analysed.

The decision point is unchanged: on wl-xreward's per-board figures, before or at bring-up
(`tests/test_spice_reward.py::test_no_fallback_receiver_is_verified_yet`).


---

## 16. Added at plan Task 11 (the `sensors` and `scales` sheets)

Every number below is in `datasheet-params.toml` under the key named. The generators'
docstrings (`hardware/gen/gen_carrier_sensors.py`, `gen_carrier_scales.py`) carry the same
citations next to the parts.

### 16.1 `sensors`: parts and values

| Use | Part or value | Source |
|---|---|---|
| Front-module (lick) connector | 8-pole MC 1,5/8-G-3,81 header; the 1556854 feed-through is wired to it [call] | §11; `design.front_module_pins` |
| Its pins | 3 `FM_5V`, 5 `LICK_RAW`, 7 GND, 8 GND; 1, 2, 4, 6 spare [call] | ruling R44, §16.4; nothing above +5V (spec §5.2's ≤ 12 V) |
| Photodiode connector | Neutrik NC3FD-LX-BAG XLR 3-pole panel receptacle, wired by an 8761 pigtail to a 3-pole MC 1,5/3-G-3,81 header [call] | ruling R44, §16.4; `[neutrik_nc3fd_lx_bag]`, `design.pd_pins` |
| Its pins | 1 GND (the drain; the shield's only bond), 2 `PD_K`, 3 `PD_BIAS` [call] | §16.4 |
| Photodiode cable | Belden 8761: one 22 AWG pair, foil shield 100 %, drain; 150 pF/m conductor to other + shield | `[belden_8761]` (Rev. 0.537, 2026-02-20) |
| Front-module +5V | Bourns MF-MSMF014 PTC, 1812: +5V → `FM_5V` | ruling R41, §16.3 |
| TIA | OPA376AIDBVR on +3V3; −IN `PD_INN`, +IN `PD_BIAS` | §8.2; `opa376.pins_dbv` (SBOS406G §5) |
| `PD_K` → −IN | **1 kΩ 0603** (`PD_K` → `PD_INN`); J9 and its ESD321 on `PD_K` | ruling R49, `design.pd_k_series_ohm`: bounds −IN current behind the ESD321 to ≤ 8.7 mA against the 10 mA absolute maximum (SBOS406G §6.1, `opa376.iin_abs_max_ma`) |
| Rf ‖ Cf | 200 kΩ ‖ **22 pF** C0G, `PD_TIA` to `PD_INN`; Rf Cf = 4.4 µs | `design.pd_rf_kohm`, `pd_cf_pf`; the smallest E12 value above the loop's floor (4.7 pF with R49's 1 kΩ; 6.8 pF before it) and the lick residual's (18.9 pF): ruling R44, §16.4 |
| `PD_BIAS` | 7.5 kΩ / 1 kΩ from +3V3, 1 µF: 0.388 V [call] | `design.pd_bias_*`; below |
| Comparator | TLV3201AIDBVR on +3V3, R1 10 kΩ, R2 220 kΩ: 150 mV band [call] | §8.3; SBOS561C §8.1.2.2 Eq. 4–6; `design.pd_hys_*` |
| Threshold | 8.2 kΩ + 10 kΩ trimmer + 3.3 kΩ, 100 nF on the wiper [call] | `design.pd_vth_*`; trimmer Bourns 3314J class, **no datasheet opened** |
| Lick | 10 kΩ to +3V3, 1 kΩ (R52: a FM_5V short back-feeds ≤ 2.2 mA; 28 ns into LICK_IN), BAT54S-7-F, SN74LVC1G17 | §9.1; `adafruit_breakbeam.pullup_suggested_kohm`, `design.lick_series_ohm` |
| Camera LED side | 1.0 kΩ 1 % 2512 ≥ 1 W, 4.7 kΩ shunt, BAT54-7-F antiparallel | §9.2; `design.cam_in_*`; DS11005 p.1 (`bat54s.pins_sot23_bat54`) |
| Camera opto | TLP291(GB-TP,SE on `SOIC-4_4.55x2.6mm_P1.27mm` | §9.2, §15.3; Toshiba 11-3C1 drawing (`tlp291.package`, `tlp291.pins`) |
| Camera carrier side | 22 kΩ to +3V3, SN74LVC1G17 → `CAM_FRAME` | §9.2; `design.cam_in_pullup_kohm` |
| Bypass | 100 nF X7R per IC | SBOS406G §10.1, SBOS561C §8.4.1, SCES351Y §8.3 |

**The photodiode's bias [call].** The anode is not grounded. It sits on `PD_BIAS`, 0.388 V,
which is also the OPA376's +IN, so the photodiode works at zero bias as §8.2 asks. The reason
is the saturated case: a white bright enough to rail the TIA drives the excess photocurrent
through the photodiode's forward junction. With the anode on GND, −IN would fall to about
−0.35 V (the BPW34's open-circuit voltage, `bpw34.vo_mv_1mw`), outside the OPA376's
(V−) − 0.1 V input range, and SBOS406G says nothing about phase reversal there. With the anode
at 0.388 V, −IN stays near +0.04 V (`pd_comp.cir`, `test_saturating_white_keeps_the_tia_input_in_its_common_mode_range`).
The cost is a dark level of 0.388 V instead of the swing limit; the band is set above it.

**The photocurrent is an ASSUMPTION.** No screen luminance and no front-module window was
opened. The design range for full white at the patch is **2–50 µA**
(`design.pd_iph_white_min_ua`, `pd_iph_white_max_ua`). The top: 75 µA/klx of illuminant A
(`bpw34.ira_ua_1klx`) at E ≈ π L sin²65° ≈ 650 lx from a 250 cd/m² panel, less for an LCD's
spectrum. The bottom: 25× less, for the visible-only spectrum, a dimmer panel and the window.
Rf saturates above about 14.5 µA, which the design accepts. `firmware/README.md` bench row 12
records the real levels and sets the trimmer. The photodiode cable is cited (§16.4); its run
(`design.pd_cable_len_m`, 2 m, plus a 0.3 m panel pigtail, `pd_pigtail_len_m`) is ASSUMED. The
backlight ripple (`design.pd_ripple_frac`, `pd_ripple_hz`, ±5 % at 5 kHz; `pd_ripple_hz_low`,
1 kHz) is ASSUMED as well.

**`pd_comp.cir` and `pd_loop.cir` results** (`tests/test_spice_pd.py`, ruling R44's model: RO
150 Ω, 2.3 m of 8761, Cf 22 pF, 5 ns step cap around edges; with R46's ESD321 at `PD_K` and
`PD_BIAS` (1.1 pF, 50 nA, the commissioning rule including the leakage) and R49's 1 kΩ from
`PD_K` to −IN; each case with the threshold set by the commissioning rule unless stated. The
1 kΩ puts `PD_K`'s ~420 pF behind a resistor: a pole of 0.42 µs at 2.3 m and 3.8 µs at 25 m in
the signal, and more phase margin in the loop):

| Case | Result | Note |
|---|---|---|
| Loop gain, 2.3 m | **121° phase margin**, crossover 361 kHz | `pd_loop.cir`; ≥ 45° asserted (81°, 266 kHz before R49) |
| Loop gain, 25 m (`design.pd_cable_len_max_m`) | 119°, 67 kHz | 127° at 100 m: with R49 the cable no longer sets a stability limit (49° at 25 m and 43° at 35 m before it) |
| Loop gain, Cf 4.7 pF / 3.9 pF, 2.3 m | 48.9° / 43.2° | the loop's floor is 4.7 pF (6.8 pF before R49) |
| Loop gain, round 1 (3.3 nF, M12 570 pF, no series R) | 22° with RO 150 Ω | the negative control: the review's finding |
| 1 µA small-signal step, 2.3 m / 25 m | 0.08 % / 6.8 % overshoot; settled to 1 % in 18 µs / 42 µs | |
| Step 0 → 2 µA, 100 µs white | 1 rise (+5.74 µs), 1 fall (+5.75 µs) | TIA 0.398 → 0.798 V; band 0.523–0.673 V; two-pole prediction (Rf Cf, 1 kΩ × C(`PD_K`)) 5.56 µs |
| Step 0 → 10 µA | 1 rise (+4.27 µs), 1 fall (+4.28 µs) | band 1.323–1.473 V; prediction 3.83 µs, plus 0.44 µs of loop and comparator, both edges |
| Step 0 → 50 µA (TIA saturated) | 1 rise (+1.69 µs), 1 fall (+13.3 µs) | −IN min +0.060 V; the fall waits for Rf to recharge `PD_K` from the forward-biased diode |
| 50 µA, threshold set for 2 µA | 1 rise (+0.69 µs), 1 fall (+22.1 µs) | a brighter screen than commissioned |
| 2 µA on 25 m of 8761 | 1 rise (+11.56 µs), 1 fall (+11.62 µs) | the 3.8 µs pole at 25 m |
| 5 ms ramps, ±5 % ripple at 5 kHz and at 1 kHz, 2 µA and 10 µA | 1 rise, 1 fall | Rf Cf passes the ripple unfiltered |
| 5 ms ramp, ±25 % ripple at 1 kHz, 2 µA | 1 rise, 1 fall | |
| Same, no external hysteresis (R2 → 1 TΩ) | 4 edges | the negative control: the bench sees chatter |
| 5 ms ramp, no ripple, 10 µA | trip at 1.474 V and 1.323 V | Eq. 4 and 5 give 1.473 V and 1.323 V |
| Lick edges through the 1 pF residual, patch dark, commissioned at 2 and 10 µA | no edge; `PD_TIA` peaks 0.503 V | 0.170 V below VIN1 at 2 µA |
| Same, patch white | 1 rise for the light, no fall; dips to 0.693 V (2 µA), 2.294 V (10 µA) | 0.170 V above VIN2 at 2 µA |
| Same residual with Cf 6.8 pF, patch dark | peaks 0.602 V, 71 mV from VIN1 | the negative control: the margin is gone |
| ESD321 leakage drift: commissioned with none, run with 50 nA | +10 mV on `PD_TIA`; lick peak 0.503 V, 0.160 V below VIN1; edges skew 0.6 µs | R46; `test_the_esd_clamp_leakage_*` |
| −IN current behind the ESD321 at an 8 kV contact strike (arithmetic) | ≤ 8.7 mA (unpowered), 5.4 mA (powered), 7.9 mA (negative) | R49; 10 mA absolute maximum |

### 16.2 `scales`: parts and values

| Use | Part or value | Source |
|---|---|---|
| ch1 ADC | ADS131M02IPWR, `TSSOP-20_4.4x6.5mm_P0.65mm` | §4.1; `ads131m02.pins_tssop` |
| Its supplies | AVDD, DVDD 1 µF each; CAP 220 nF to DGND | SBAS853A §10.3, §10.1 (`avdd_cap_uf`, `dvdd_cap_uf`, `cap_pin_nf`) |
| ch1 input | BNC → 100 Ω → 82.5 kΩ / 22.1 kΩ, 0.1 %; **no clamp at the ADC** | §4.1; `design.ch1_*` |
| ch1 BNC ESD | Bourns CDSOD323-T08LC, bidirectional TVS, centre to shell, `D_SOD-323` | ruling R42, §16.3; `[cdsod323_t08lc]` |
| ch1 antialiasing | 1 kΩ each leg, 10 nF C0G across | SBAS853A §9.1.2 Figure 9-1 ("an analog low-pass filter is required"), §11.1 (`aaf_r_ohm`, `aaf_c_nf`) |
| Unused ch0 | AIN0P, AIN0N to AGND | SBAS853A §9.1.1 |
| Clock | CDC6CE008192ADLER, OE to +3V3, 1 µF; `Oscillator_SMD_Abracon_ASE-4Pin_3.2x2.5mm` | §4.3; SNAS843D §9.3, Table 8-1 |
| ch0 ADC | ADS1220IPWR, `TSSOP-16_4.4x5mm_P0.65mm`; CLK to DGND | §4.2; SBAS501D §9.1.5 |
| Its supplies | AVDD, DVDD 100 nF each | SBAS501D §9.3.3 (`ads1220.bypass_uf`) |
| Load-cell connector | 5-pole MC 1,5/5-G-3,81: EXC+, EXC−, SIG+, SIG−, shield [call] | `design.loadcell_pins`; `tedea_1004.wiring` |
| Reference | REFP0 = EXC+ = +3V3, REFN0 = EXC− = GND; 100 nF across [call] | §4.2; SBAS501D Figure 9-11 (CDIF2, no value) |
| Load-cell filter | 1 kΩ + 1 kΩ (SBAS501D §9.2.1.2: "Limit the filter resistor values to below 1kΩ, if possible"); CDIF two 0.47 µF C0G 1206 in parallel, 0.94 µF (ruling R56: Murata GRM31C5C1E474JE01L; was 1 µF C0G, for which Task 13 found no orderable part); 100 nF C0G (1206; Task 13: no 0805 C0G was orderable) to GND each [call]. CDIF/CCM = 9.4, just under §9.2.1.2's "at least an order of magnitude (10 times)", accepted by R56 | SBAS501D Figure 9-11, §9.1.2: 1/(2π · 2 kΩ · 0.99 µF) = 80 Hz, inside 20–200 Hz |
| CS pull-ups | 4.7 kΩ to +3V3 on `ADC_CS_N` and `LC_CS_N` [call] | below |
| `ADC_SYNC_RST_N` | 10 kΩ to GND | ruling R33 |

**Both DOUTs are tri_state.** The ADS131M02's DOUT and the ADS1220's DOUT/DRDY share MISO
(ruling R18). Both go to high impedance while CS is high (SBAS853A §8.5.1.1, SBAS501D §8.5.1.5),
so the custom symbols type them tri_state. The stock `Analog_ADC:ADS1220xPW` types its DOUT
"output", and two outputs on one net are an ERC error, so the ADS1220 is now a custom symbol too
(`hardware/gen/gen_xarcade_lib.py`).

**The CS pull-ups [call].** An RP2350 pad resets as an input with a pull-down, 36 kΩ at its
strongest (`rp2350.pulldown_min_kohm`). With nothing else on the line, a resetting or unflashed
MCU pulls both chip selects LOW, and both ADCs drive MISO at once. 4.7 kΩ to +3V3 leaves
36 / 40.7 = 0.885 DVDD, above the ADS131M02's VIH 0.8 DVDD (`ads131m02.vih_frac_dvdd`). 10 kΩ
would leave 0.78 DVDD.

**The ADS131M02's VIH against the RP2350's VOH.** VIH is 0.8 DVDD = 2.64 V at DVDD 3.3 V, the
carrier's +3V3 from the AP2112K (SBAS853A §6.5). The RP2350's guaranteed VOH is 2.62 V at 4 mA
(`rp2350.voh_min_v`, Table 1683), on its IOVDD: the module's own 3V3, from its AP7366
(`pga2350.module_ldo`), a different regulator. The ADC's inputs draw microamps, so the pad sits
much nearer IOVDD, but no guaranteed row covers that load. **UNVERIFIED margin**; bench row 7's
CRC count would show a failure.

**Superseded from the brief.** The brief's ch1 "100 Ω + clamp" is §4.1's "no clamp to AGND"
(the ADS131M02's input diodes "cannot be used to clamp excessive negative input voltages",
SBAS853A §8.3.1). Its "÷5 divider of ≥ 100 kΩ" is §4.1's 82.5 kΩ / 22.1 kΩ: ratio ~4.98,
103 kΩ. §13's `+3V3_A` was not created: both ADCs run from +3V3, as §4 draws them.

### 16.3 Review fix round 1 (rulings R40, R41, R42)

**R40: the lick edge must not reach `PD_COMP`. SUPERSEDED by ruling R44 (§16.4).** Round 1 kept
`PD_K` in the shared M12 cable (Phoenix 1407285, `[phoenix_1407285]`), took `LICK_RAW` as its
neighbour for the whole 2 m run (160 pF), and raised Cf to 3.3 nF so the coupled charge moved
`PD_TIA` only 0.16 V. Its model drove the output through 10 Ω. With the OPA376's cited 150 Ω
(SBOS406G §6.7 RO) that stage has about 22° of phase margin (`pd_loop.cir`), and the minimum-Cf
rule it was checked against could not see it. R40's Cf, its 0.51–0.77 ms delay, R43's request to
accept 0.5–0.8 ms and its 2 m limit all lapse; the photodiode now has its own cable (§16.4).

**R41: the front module's +5V is fused.** +5V → **Bourns MF-MSMF014** (1812, the MF-MSMF family
already fitted at the 12 V input) → `FM_5V` → J pin 3.
- The load is about 40 mA (`design.fm_5v_load_ma`). That is the lick emitter's 20 mA at 5 V
  (`adafruit_breakbeam.emitter_ma_5v`) plus the receiver, **ASSUMED** to be 20 mA because
  Adafruit does not list it (`receiver_ma_5v_assumed`). The photodiode draws nothing from +5V:
  `PD_BIAS` comes from +3V3.
- It holds 0.12 A at 40 °C (`mf_msmf014.ihold_a_40c`, Thermal Derating Table), at least 2 × the
  load. It trips by 0.34 A (`itrip_a_23c`), under the M12's 2 A (`phoenix_1556854.rated_a_40c`,
  `phoenix_1407285.rated_a`).
- R1max 6.5 Ω drops 0.26 V at 40 mA.

**R42: what ch1 survives, and ESD.**
- **Sustained.** §4.1 carries the derivation. The BNC may sit between −7.97 V (SBAS853A §6.1's
  pin window over the 4.98 divider) and +8 V (the TVS's VWM; fix round 2, §16.4). The mass
  module's ±5 V is inside that window, and a sustained fault outside it is out of scope.
- **ESD.** The divider alone does not survive an IEC 61000-4-2 contact discharge. In
  `hardware/spice/ch1_esd.cir` (150 pF, 330 Ω, 8 kV) the pin reaches +4.2 V with 85 mA in the
  AVDD diode, or −96 V, and the 0603 82.5 kΩ sees 7.8 kV.
- **The TVS.** A **Bourns CDSOD323-T08LC** (bidirectional, VWM 8 V, VC 13.4 V max at 1 A,
  18.3 V typ at 15 A, ±8 kV contact min; REV. 04/25/23) from centre to shell holds the BNC to
  ±21.5 V. The pins stay within ±0.24 V, and the 82.5 kΩ sees 21 V. The divided static clamp,
  18.3 V / 4.98 = 3.7 V, would breach §6.1. It does not here, because the clamp lasts a few
  microseconds against the 1 kΩ / 10 nF antialias filter's ~0.2 ms (`tests/test_spice_ch1_esd.py`).
- The TVS's leakage: see §16.4 (fix round 2 corrected the reasoning given here).

### 16.4 Review fix round 2 (ruling R44; R42 and R41 follow-ups)

**R44: the photodiode leaves the shared cable.**
- **The cable and connector.** `PD_K` and `PD_BIAS` run on their own **Belden 8761**: one
  22 AWG (7×30) tinned-copper pair, PE, Beldfoil (aluminium-polyester) shield with 100 %
  coverage and a 22 AWG drain, 4.45 mm PVC jacket (Technical Data Sheet, Revision 0.537,
  2026-02-20; `[belden_8761]`). The panel connector is a **Neutrik NC3FD-LX-BAG**, XLR 3-pole
  female receptacle, all-metal D housing, ≤ 4 pF between contacts, 16 A, < 50 V
  (`[neutrik_nc3fd_lx_bag]`). A short 8761 pigtail joins it to a 3-pole MC 1,5/3-G-3,81 header
  [call], pin n to XLR pin n (`design.pd_pins`): **1 GND (the drain), 2 `PD_K`, 3 `PD_BIAS`**.
  The shield is bonded to carrier GND there and nowhere else: the front-module end leaves the
  drain open, and the receptacle's optional pin-1-to-shell link is not fitted. The mating XLR
  male cable plug is a **Neutrik NC3MXX**, its shell not linked to pin 1 (`procurement-check.md`
  §4; review K7). The cable's front-module end is the front module's design.
- **The M12** (J, `design.front_module_pins`) now carries `FM_5V` on 3, `LICK_RAW` on 5 and GND
  on 7 and 8. Pins 1, 2, 4 and 6 are spare and unconnected. Netlist tests check both connectors
  carry exactly these nets, and that `PD_K` and `PD_BIAS` reach no other connector
  (`tests/test_sheet_sensors.py`).
- **The model** (`hardware/spice/pd_comp.cir`, and `pd_loop.cir`, the same stage linearised).
  The OPA376 drives its output through **RO = 150 Ω** (SBOS406G §6.7, open-loop output
  impedance, typical; `opa376.ro_ohm_typ`). §7.3.3: the capacitive load and that resistance put
  a pole in the loop. The load here is Cf in series with everything at `PD_K`. Figure 1's phase
  falls below −90° above 1 MHz (read as −98°, −114°, −136° at 2, 5, 9 MHz); two poles at
  22 MHz reproduce it within 3° (`opa376.excess_pole_mhz_fit`, a fit, not a datasheet value).
  `PD_K`'s capacitance is counted once: the 8761's 150 pF/m conductor to other conductor and
  shield (both AC grounds) over 2.3 m (`design.pd_cable_len_m`, 2 m between the units, ASSUMED,
  plus `pd_pigtail_len_m`, 0.3 m, ASSUMED), the receptacle's 4 pF, the BPW34's 70 pF and the
  OPA376's 13 + 6.5 pF. The cable-to-cable coupling is not added again.
- **The phase margin.** `pd_loop.cir` breaks the loop between the amplifier's ideal output and
  RO, where the break is exact, and `tests/test_spice_pd.py` asserts ≥ 45°
  (`design.pd_pm_min_deg`). A 1 µA step at a 5 ns step cap checks the same thing in time.
- **Cf = 22 pF C0G**, the smallest E12 value above two floors. The loop's floor was **6.8 pF**
  (45.5° at 2.3 m; 5.6 pF gives 38.6°); with R49's 1 kΩ it is 4.7 pF (48.9°). The lick residual's floor is **18.9 pF**: the coupled
  charge moves `PD_TIA` by at most ΔV·Cres/Cf = 3.3 V × 1 pF / Cf, whatever the edge, and that
  must leave `design.pd_lick_margin_v` (0.1 V) of the 0.275 V from the dark level to VIN1 (and
  from the white level to VIN2) at the weakest commissioned white. At 22 pF: 0.15 V by that bound,
  0.17 V simulated with R49; 121° of phase margin at 2.3 m. At 6.8 pF the same residual leaves 71 mV, so the
  smallest stable value is not used (`test_negative_control_at_the_loop_floor_cf_the_residual_eats_the_margin`).
- **The photodiode delay.** Rf·Cf = 4.4 µs, and since ruling R49 a second pole, 1 kΩ × the
  ~420 pF at `PD_K` = 0.42 µs at 2.3 m. With the band commissioned, both `PD_COMP` edges
  follow the light by **5.7 µs at 2 µA and 4.3 µs at 10 µA**, equal each way within 0.02 µs.
  A white that saturates the TIA (above 14.5 µA) is the exception: at 50 µA the rise comes at
  1.7 µs and the fall at 13.3 µs, because Rf must first recharge `PD_K` from the forward-biased
  photodiode. Bench row 12 records both delays. R43's 0.5–0.8 ms no longer applies, and there is
  nothing left for the controller to accept on latency.
- **The length limit.** Before R49 the loop kept 45° to about 30 m of 8761 (42.7° at 35 m), and
  the 45° floor set the limit. **The declared limit stays 25 m, pigtail included**
  (`design.pd_cable_len_max_m`). With R49's 1 kΩ the loop has 119° there (67 kHz crossover,
  7 % small-signal overshoot) and more than 120° at 100 m, so the cable no longer sets a
  stability limit. What it sets instead is the delay: 1 kΩ × C(`PD_K`) is 3.8 µs at 25 m, and
  the 2 µA edges come at +11.6 µs, still equal each way. R43's 2 m limit lapses.
- **The lick residual (ASSUMED, 1 pF; `design.pd_lick_residual_pf`).** Its basis: the two
  cables are separately shielded and both shields are at GND, so cable-to-cable coupling is
  negligible. What remains is the unshielded ends: solder cups, wire tails and headers at each
  end, and the board traces. Two 0.6 mm conductors 10 mm apart in air couple
  π·ε0 / acosh(d/2r) ≈ 8 pF/m, so 5 cm of parallel unshielded run at each end is about
  0.4 pF + 0.4 pF. 1 pF covers that with some room; the layout (Task 13) and the front module
  must keep the unshielded `LICK_RAW` and `PD_K` ends ≤ 5 cm and ≥ 10 mm apart, over a ground
  plane where they cross the board. By the bound, PD_COMP would fire at about 1.8 pF. Bench row
  12's 100 + 100 lick toggles, patch dark and white, with 0 `PD_COMP` edges, is the check on
  hardware.

**R42 follow-ups.**
- **The sustained window is −7.97 … +8 V**, not +17.7 V (§4.1). The TVS's VBR is 8.5 V minimum
  and it is rated for 8/20 µs pulses, so a source held above its 8 V VWM is outside what it is
  rated for. `design.ch1_protect_max_v` is now 8.0, tied to `cdsod323_t08lc.vwm_v`; the pin
  window's 17.7 V is kept as `ch1_pin_window_max_v`.
- **The carrier off, the module on**: about 0.45 V and 33 µA into the AVDD diode, 1/300 of
  §6.1's ±10 mA; low risk on that figure (§4.1).
- **The TVS's leakage.** It shunts the BNC, upstream of the divider. A per-board ratio
  measurement drives the BNC from a stiff source, which supplies the leakage, so the ratio never
  sees it. In use the mass module drives the BNC through its own output resistance, and the
  leakage drops across that: the error is I_leak × R_source. The datasheet bounds I_leak at
  **2 µA at 8 V** (`cdsod323_t08lc.id_max_ua_vwm`; less at 5 V, not given). The module's series
  resistance has no value in its plan (Task M7 step 3: "House convention"); at this repository's
  house panel value, 100 Ω (`design.barcode_series_ohm`; ASSUMED to be the module's), the error
  is ≤ 0.2 mV at the BNC, 0.004 % of its 5 V; at 1 kΩ it would be ≤ 2 mV.

**R41 follow-up.** The 20 mA receiver load is ASSUMED (`adafruit_breakbeam.receiver_ma_5v_assumed`).
`firmware/README.md` now has bench row 13, which measures the `FM_5V` current with the lick module
connected, beam made and broken, against `design.fm_5v_load_ma` (40 mA) and the fuse's 0.12 A
hold at 40 °C.

## 17. Fibre parts (R77, R79, R81, R82)

*(This is the plan's "§16"; §16 above is already the Task 11 section, so the next free number is
used.)* Every number is in `datasheet-params.toml` under the key named, and `tests/test_fibre_budget.py`
recomputes each derivation below from the TOML. The contract is wl-xreward's
`docs/fiber-interface-draft.md` at `9e935a2` (§2.1, §2.2, §4, §12). Design:
`docs/superpowers/specs/2026-12-19-carrier-fibre-revision-design.md`.

### 17.1 Parts and sources

| Use | Part | Source (copy read, sha256 in the TOML) |
|---|---|---|
| Reward and status transmitter side | HFBR-1414TZ | Broadcom AV02-0176EN, `[hfbr_1414tz]` |
| Witness and status receivers | HFBR-2412TZ (two) | AV02-0176EN, `[hfbr_2412tz]` |
| Status USB bridge | MCP2221A-I/SL; **a CP2105 since board revision 2, §18** | Microchip DS20005565C, `[mcp2221a]` |
| `+5V_FIB` | TPS7B8150QDRVRQ1 | TI SBVS370F, `[tps7b8150]` |
| LED resistor | YAGEO RC2512FK-0743RL | YAGEO RC_L series V.14, `[rc2512]` |
| Port nut | C&K 472706201 | C&K hardware catalogue p. L-22, `[ck_472706201]` |
| Pull-ups | 680 Ω and 1.8 kΩ, 1 %, 0603 | YAGEO RC0603FR-07680RL, -071K8L |
| Gate switch | AO3400A (existing) | `[ao3400a]` |
| Status USB-C and its ESD | USB4105-GF-A, TPD2E2U06DRLR (existing rows, a second of each) | `[usb4105]`, `[tpd2e2u06]` |

Only the reward link has a transmitter on this board (the status and witness transmitters are
wl-xreward's). Both receivers are HFBR-2412TZ; the status one feeds the MCP2221A.

### 17.2 The LED current (contract §2.1)

`+5V_FIB` is the TPS7B8150's 5.0 V ±1.5 % (not the contract's ±5 %). The 43 Ω resistor is 1 %.
- Low corner: (5.0 × 0.985 − 2.09 V) / (43 × 1.01 + 0.048 Ω) = **65.2 mA**, at or above the 60 mA the
  contract's optical budget rests on. VF max is 2.09 V at 60 mA; the AO3400A's RDS(on) is at most
  48 mΩ at VGS 2.5 V, and the gate has at least 3.8 V (AHCT VOH).
- High corner: (5.0 × 1.015 − 1.48 V) / (43 × 0.99) = **84.4 mA**, under the contract's 89 mA and the
  100 mA absolute maximum.
- The resistor dissipates 0.084² × 43.43 = 0.31 W lit continuously, under half the part's 1 W
  (standard power, 70 °C).

### 17.3 The witness pull-up (contract §2.2)

The receiver's DATA leaks up to 250 µA dark, and the LVC1G17 adds Ioff 10 µA. At the rail's low end
(3.3 V × 0.985 = 3.2505 V), with the LVC1G17's VT+ ≤ 2.74 V (the same bound the contract uses):
R ≤ (3.2505 − 2.74 − 0.15) / 260 µA = **1.386 kΩ**. Lit, VOL is stated at 8 mA, so
R ≥ 3.3 × 1.015 / 8 mA = **419 Ω**. 680 Ω ±1 % (673 to 687 Ω) meets both.

### 17.4 The status pull-up (board revision 1; §18.3 has revision 2's)

URx is a Schmitt input, VIH = 0.8 VDD and VIL = 0.2 VDD (DS20005565C p.58, D041, D031; leakage
D060 ±100 nA). The pull-up and VDD share +3V3, so at 3.2505 V:
R ≤ (0.2 × 3.2505 − 0.15) / (250 µA + 0.1 µA) = **1.99 kΩ**, and R ≥ 419 Ω. 1.8 kΩ ±1 % (1.782 to
1.818 kΩ) meets both. Lit, VOL ≤ 0.5 V is under VIL less the guard (0.5 V). That margin is thin,
as wl-sync found for the same part: a bench item.

### 17.5 The gate pull-down (R81; **4.7 kΩ since R126**, §18.4)

The gate node carries the AHCT buffer's Hi-Z leakage (2.5 µA), the LVC1G17 tap's input (5 µA) and the
FET's IGSS (0.1 µA): 7.6 µA. Into R32 = 47 kΩ that is 0.36 V, under the AO3400A's VGS(th) minimum
of 0.65 V by 0.29 V (0.25 V kept) and under the tap's VT− of 0.89 V less the guard. Into the
design's first figure, 100 kΩ, it was 0.76 V, over the threshold. R32 keeps its reference and its
value and moves from `DOSE_BNC` to the gate node (`DOSE_5V`).

### 17.6 `+5V_FIB` (R82)

The TPS7B8150QDRVRQ1 (DRV, WSON-6): VIN 3–40 V (45 V for 200 ms), 150 mA, ±1.5 % over line, load and
temperature, RθJA 72.8 °C/W (JEDEC), TJ ≤ 150 °C, COUT 1–200 µF with ESR 1 mΩ–5 Ω, CIN 10–22 µF
recommended. Pins: IN 1, EN 2 (tie to IN), GND 3 and 4, DNC 5, OUT 6, thermal pad to GND.
- Load: 84.4 mA (LED) + 2 × 10 mA (receivers, ICCL max) = 104.4 mA.
- The ambient, 66 °C (`design.fib_thermal_ambient_max_c`), is a conservative bound: wl-xreward's box
  interior limit (`wl_juicer.interior_max_c`), above this carrier's R38(c) 40 °C. It is not a
  characterised kiosk temperature.
- Both receivers' VCC, 5.0 V ± 1.5 % (4.925 to 5.075 V), sits inside their 4.75–5.25 V range, which
  the contract's pull-up rule requires.
- Dissipation at 12.6 V in: (12.6 − 4.925) × 0.1044 = **0.80 W**. TJ = 66 + 0.80 × 72.8 = **124 °C**, under
  150 °C, before any benefit from the pad's copper (Fig. 7-1).
- The input PTC at 66 °C: ihold = 0.37 + (0.25 − 0.37) × 6/25 = **0.341 A**. The light draws
  2.2 W / 12 V = 0.183 A, the regulator 0.104 A: 0.287 A.
- A 24 V supply (the PTC's rating) would put 2 W in the part: the design's 12 V input is the case.

### 17.7 The panel nut

C&K 472706201: 3/8-32 UNEF-2B, 2.29 mm thick (.090), 12.37 mm across flats, zinc and nickel. With the
port's 5.1 mm of thread (Broadcom AV02-3593EN, as the contract §12 cites it), a wall of up to
5.1 − 2.29 = 2.81 mm takes it with no washer.

## 18. Board revision 2: the kiosk PC's USB port and the stop light (R123 to R134)

Every number is in `datasheet-params.toml`; `tests/test_stop_budget.py` recomputes §18.2 and §18.3, `tests/test_spice_gate_film.py` §18.4.

### 18.1 Parts (DigiKey, 2026-12-25)

| Use | Part | Status, stock, price for one |
|---|---|---|
| USB to two serial ports, U19 | Silicon Labs **CP2105-F01-GM**, QFN-24, data sheet Rev. 1.2, `[cp2105]` | Active, 2 198, $5.70 |
| The stop light's gate, U21 | TI **SN74LVC1G97DBVR**, SOT-23-6, `[sn74lvc1g97]` (R132) | Active, 57 925, $0.31 |
| Before U19's 5 V pins, R75 | RC0603FR-0715RL, 15 Ω (R133) | Active, 128 000 |
| Status buffer, U23 | SN74LVC1G17DBVR, as U5 to U7 | |
| Stop light, U22, with R72 and Q5 | HFBR-1414TZ, RC2512FK-0743RL, AO3400A, as the reward sender | Active, 3 020, $31.91 |
| Fuse, F3, and clamp, D16 | MF-MSMF050/24X-2 as F1; CDSOD323-T08LC as D14 | Active, 866 |
| Bulk at the light, C39 | Samsung CL21B475KAFNNNE, 4.7 µF 25 V X7R, 0805 | Active, 307 000 |

**Why the CP2105.** The stop is light held for 3 s, a line break of any length. Its Enhanced port holds a break as long as asked (§6), through Linux's own
driver; the MCP2221A has one port, and it was in use. The CP2102N has one port, and the CP2108 four in a larger package.

**Its footprint** is KiCad's `QFN-24-1EP_4x4mm_P0.5mm_EP2.7x2.7mm`. The centre pad is the data sheet's (Table 9); each lead's pad covers the drawn one and is
0.05 mm longer outside and 0.075 mm inside (`test_kicads_qfn24_covers_the_cp2105s_land_pattern`).

### 18.2 The stop light

- **Current:** (4.4 − 2.09 − 0.1 V) / 43.43 Ω = **50.9 mA** to (5.5 − 1.48 V) / 42.57 Ω = **94.4 mA**, under the part's 100. The 0.1 V is for the fuse at its R1max
  1.3 Ω and the FET: 93 mV. R72 takes 0.39 W of its 1 W.
- **Lit only with TXD LOW and SUSPEND HIGH** (R132; U21's Table 7-1: C LOW gives B, C HIGH gives A, and A is GND).
- **Dark asleep and before the PC has set the chip up:** SUSPEND is LOW.
- **Dark in reset, twice:** TXD floats and 6 µA through 10 kΩ leave C at 3.24 V, over its VT+ (2.74 V at most). SUSPEND floats with 55 µA into 10 kΩ at 0.56 V, under VT− (0.84 at least).
- **Dark with the chip dead or missing:** U21 has no supply and lets go: 10.1 µA into 4.7 kΩ is **47 mV**, against 650 mV at the FET.
- **At plug-in:** 4.7 + 0.1 (light), 1 (REGIN), 2 + 0.1 (chip), 0.1 + 0.1 (buffers) = **8.1 µF**; 8.9 with +10 %. USB 2.0 allows 10.
- **Ringing at plug-in (R133):** 6.6 V at the light's capacitor, 5.25 V at U19's pins behind 15 Ω, 5.42 at worst; 5.8 allowed. REGIN keeps 3.95 V at a port of 4.4.
- **Load:** 94.4 + 18.7 (chip) + 4 (resistors) = **117 mA** at most, with the light held. USB allows 500. **The chip tells the PC 100 mA,** as delivered.
  A port that enforces what was declared could cut it off: bench step 12c holds the light for 4 s and would show it. The chip's memory can be written once to say more.

### 18.3 The status receiver into U23

At U19's lowest 3.3 V: R ≤ (3.3 − 2.74 − 0.15) / 260 µA = **1.58 kΩ**, R ≥ 3.6 V / 8 mA = 450 Ω. 1.5 kΩ ±1 % meets both. Dark 2.91 V or more, VT+ 2.74 at most (a row for
4.5 V, so on the safe side). Lit at most 0.5 V, VT− 0.89 at least. U23 gives U19 a LOW of 0.1 V, where U19 needs 0.6 or less.

### 18.4 The dose gate, WITNESS and the lick sensor's flicker

- **R32, 4.7 kΩ:** released, 7.6 µA leave 36 mV. A film from 5.25 V must fall to 35 kΩ to open the FET; with 47 kΩ it was 742 kΩ. U4 gives 1.2 mA more.
- **`WITNESS`, 47 kΩ up to the module's 3.3 V (R134):** with U6 off 3.15 V, with +3V3 dead 2.68 V (HIGH from 2.0). With one reader's pull-down on (36 kΩ, 37 kΩ) about 1.5 V, so both must be off.
- **`LICK_MOD`:** 330 Ω in series (a short to 5 V gives 16 mA), 100 kΩ down (3 µA leave 0.3 V).
