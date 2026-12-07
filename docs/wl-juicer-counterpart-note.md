# wl-touchtrain → wl-juicer counterpart note: the dose and witness BNCs

**Written 2026-12-06. Note revision 1.** wl-juicer's spec asks the board on the far end of its
two BNCs for a drive (its §2.1) and for an input (its §2.3). This note says how the kiosk's
carrier meets each ask, with the numbers and the test that proves each one. It is written
against wl-juicer's final Step 9f topology, **committed on `wl-juicer-build` at efd5a27**
(R-L60 to R-L64; read in `docs/superpowers/specs/2026-09-12-wl-juicer-design.md` §2.1, §2.3,
§3.1, §4.1 and §12, `hardware/spice/bnc_loops.py` and `hardware/gen/gen_juicer_interface.py`
at that commit).

On our side, everything named here is in this repository:

| What | Where |
|---|---|
| The sheet | `hardware/gen/gen_carrier_reward.py` → `hardware/carrier/sheets/reward.kicad_sch` |
| Netlist tests | `tests/test_sheet_reward.py` |
| SPICE benches | `hardware/spice/dose_out.cir`, `hardware/spice/witness_in.cir` |
| SPICE tests | `tests/test_spice_reward.py` (ngspice, batch mode) |
| Part values and their sources | `hardware/part-selection.md` §5, §6, §7 and §15; `hardware/datasheet-params.toml` |

Both benches model your side as `bnc_loops.py` does: the same diode models (BAT54, IRED, TVS),
the same U9 sink model, the same 2.75 MΩ shunt for each TVS's worst-case leakage, and the
ferrite as 0 Ω DC. **Node 0 is the BNC shell, which is our DGND.** Your loops return to your
own shells and through the braid to that node, so every level below is against it.

---

## 1. What we drive (your §2.1; our spec §3.5)

| Your ask | Ours |
|---|---|
| +5 V logic | TI **SN74AHCT1G126** on our +5V (the Pi's 5 V). Its guaranteed VOH is 3.8 V at IOH −8 mA, VCC 4.5 V, −40 to 125 °C (SCLS380L §5.5); that row covers this load |
| 100 Ω between the gate and the BNC centre | **100 Ω**, gate output → resistor → BNC centre |
| Active HIGH, idle LOW | Active HIGH. One rising edge per dose: a 10 ms HIGH (`DOSE_HIGH_US`), then at least 50 ms LOW (`DOSE_LOW_MIN_US`, `wl_touchtrain/bridge/policy.py`) |
| Shell on the sender's digital ground | The BNC shell is our GND |
| LOW from power-up through every boot | Below |

**Why the line is LOW through reset and boot.** The buffer's output enable is active HIGH
(ruling R19). TI's own power-up rule for the 1G126 is "OE should be tied to GND through a
pulldown resistor" (SCLS380L §7.1), and we fit 10 kΩ from `DOSE_OE` to GND. The buffer's input
`DOSE_MCU` has its own 10 kΩ to GND. Nothing pulls either up. The output is therefore
high-impedance whenever the MCU is not actively driving `DOSE_OE` HIGH: at power-up, in reset,
unflashed, or with its pads floating. A 47 kΩ pull-down at the BNC side holds the line itself.
The firmware drives both pins LOW (latch first, then the output enable, then the pad function)
at the first runtime step after crt0 and again after the SDK's early resets. It never enters a
core power-down, whose pad isolation latches would hold a HIGH (`firmware/target/dose.c`). The
MCU enables the output only after `SESSION open` with heartbeats arriving, and drops it on
heartbeat loss.

**The SPICE numbers** (`dose_out.cir`, your input as in your §4.1: J4 → FB1 → R14 100 Ω →
R15 3.6 kΩ → U6 LED → `RWD_RTN`, with D2 and TVS1 across it):

| Case | Your U6 LED current | Test |
|---|---|---|
| **`DOSE_OE` floating** (MCU in reset or unflashed), `DOSE_MCU` driven HIGH, every leakage sourced into the line (RP2350 IIN 1 µA + buffer II 1 µA into OE; buffer IOZ 2.5 µA + our tap's II 5 µA into the line), your TVS1 leakage included | **0.27 nA** (limit 10 µA). `DOSE_OE` sits at 20 mV against VIL 0.8 V; the line at 0.34 V | `test_dose_low_with_oe_released` |
| Same, with your box unplugged | the line at 0.35 V, under our tap's 0.89 V threshold | `test_dose_line_reads_low_with_the_juicer_unplugged` |
| **ON, bounded worst case** (ruling R37): VOH 3.8 V (the guaranteed row above, VCC 4.5 V); the LED at **1.4285 V**, TLP291 VF max 1.4 V (p.3, at IF 10 mA, 25 °C, which bounds VF at 0.6 mA since VF rises with IF) plus 15 K × 1.9 mV/K for your §6.4's 10 °C cold end (p.5 ΔVF/ΔTa reference curve); our 100 Ω and your R14 and R15 at +1 %; our 47 kΩ at −1 % | **0.613 mA**: 23 % over your §12's 0.5 mA | `test_dose_on_current_bounded_worst_case` |
| ON, nominal VF (your §4.1 arithmetic): VOH 3.8 V, the LED at your §4.1's 1.2 V | 0.682 mA (R25's 0.68 mA) | `test_dose_on_current` |
| ON, nominal: VOH 5.0 V, your IRED model | 1.02 mA | `test_dose_on_current` |
| ON, the most it can be: VOH = VCC max 5.5 V | 1.15 mA (IF max 50 mA, TLP291 p.3) | `test_dose_on_current` |
| 100 µs after the command falls | 0 (−8 nA) | `test_dose_line_falls_within_microseconds_and_the_low_meets_5_ms` |

Two assumptions sit under the bounded case, because no source gives them: the buffer's VCC (the
Pi 5's +5V) is ≥ 4.5 V under load (no Raspberry Pi document we found states a minimum; we
measure it on the bench), and your R14 and R15 are 1 % parts (your generator names values, not
a tolerance).

**What our drive asks of U6.** Your R16 (100 kΩ to +5 V) needs 50 µA: **CTR ≥ 8.2 %** at the
bounded 0.613 mA, and 7.3 % at the nominal-VF 0.682 mA. Rank GB guarantees IC/IF(sat) ≥ 30 % at
IF = 1 mA, VCE 0.4 V (TLP291 2014-09-22, p.4, Coupled Electrical Characteristics, Rank GB row).
**Both currents lie below that 1 mA guarantee point, so the guarantee does not reach them.**
Your §12 per-board input row is the proof: each board must switch at ≤ 0.5 mA, at ambient and at
the hot soak. Our bounded worst case is above 0.5 mA, so a board that passes your row switches
on it (`test_dose_ctr_needed_against_the_gb_guarantee`).

**One wording change we ask for.** Your §4.1 calls 0.68 mA "the kiosk's guaranteed worst-case
drive". It is the nominal-VF figure (your 1.2 V LED); the datasheet-bounded worst case is
**0.613 mA, CTR ≥ 8.2 %**, as above. Please change that line to the bounded figure.

## 2. Timing: your 5 ms rule against our 50 ms

Your §3.1 (Step 9f review M-2) asks for **≥ 5 ms LOW between commands**: U6 turns off in about
2 ms into R16's 100 kΩ (your §4.1). The bridge holds the line LOW for **at least 50 ms** after
every pulse (`DOSE_LOW_MIN_US = 50_000`): ten times the rule. Our own falling edge takes the LED
current out within microseconds (table above), so the LOW you see is the LOW we drive. Our pulses
are 10 ms HIGH, above the 1 ms minimum our spec §3.5 records from your reply. A pulse already HIGH always completes, even
on disarm (ruling R24), so we never cut a pulse short.

## 3. What we receive (your §2.3 asks)

**Ask 1, the inbound front end.** Witness BNC → **100 Ω** → node → **BAT54S** (Diodes
BAT54S-7-F: lower diode to GND, upper diode to +3V3) → **SN74LVC1G17** Schmitt buffer at 3.3 V →
`WITNESS`, which goes to the recorder (Pi GPIO23, `rwd_dlvr`) and to the MCU (GPIO19). It is
the lab's front end, 100 Ω → BAT54S → buffer, as your §2.3 asks for wl-sync.

**Ask 2, the pull-up.** **10 kΩ to +3V3** at the node: on our side of our 100 Ω, so both
100 Ω resistors (ours and your R20) lie between U9 and our buffer pin. Your bound is ≥ 4.7 kΩ,
10 kΩ recommended (ruling R-L64). Unplugged, the node reads HIGH: a fault.

**Our LOW.** `witness_in.cir` models U9 as `bnc_loops.py` does. Our rail is at most 3.3495 V
(AP2112K-3.3, ±1.5 %), not 5.25 V. Our threshold is the LVC1G17's VT− minimum of 0.89 V
(SCES351Y §5.5), less the same 0.15 V guard you use: a requirement of **≤ 0.74 V**. U9's sink is
derated as below. Leakage into our node is sourced in its worst direction.

| Pull-up | U9 ageing | 25 °C (VCE(sat) 0.30 V) | 66 °C (0.36 V) | Yours, at 5.25 V (your §2.3) |
|---|---|---|---|---|
| **10 kΩ, fitted** | **CTR × 0.25 (our design case)** | **0.365 V** | **0.425 V** | 0.399 / 0.458 V |
| 10 kΩ | × 0.5 (reported) | 0.363 V | 0.4225 V | |
| 4.7 kΩ, your floor | × 0.5 (reported) | 0.430 V | 0.4885 V | 0.505 / 0.564 V |

The fitted 10 kΩ keeps 0.31 V under 0.74 V at 66 °C at the design ageing
(`test_witness_reads_low_when_sunk`, `test_witness_low_numbers_for_the_record`). Our LOW is below
yours because our rail is lower. At × 0.25, 4.7 kΩ would ask U9 for more than it can give inside
the VCE(sat) guarantee (0.61 mA against 0.354 mA at 66 °C), so we claim no LOW for 4.7 kΩ at
that ageing (`test_witness_4k7_leaves_saturation_at_the_design_ageing`).

**Our derived floor.** U9's sink, from the GB CTR floor at its weakest drive, derated:
100 % (p.2, at IF 5 mA; no credit for the rise to 6.3 mA) × 6.3 mA (your `bnc_loops.py`
ISINK_WORST) × 0.75 (p.7 IC–Ta, 25 → 66 °C, as your §2.3 reads it) × **0.25** (LED ageing, our
design case; Toshiba publishes no CTR-against-hours figure for the TLP291) = **1.18 mA**. The
floor is the largest of three constraints at 66 °C:

| Constraint | Floor at × 0.25 (design) | At × 0.5 (reported) |
|---|---|---|
| U9 can sink what the pull-up asks (1.18 mA) | 2.33 kΩ | 1.07 kΩ |
| **U9 stays inside the VCE(sat) guarantee's forced ratio** (IC/IF ≤ 0.3, the 2.4 mA at 8 mA test point, scaled by the same 0.75 and ageing factor: 0.354 mA) | **8.24 kΩ** | 4.02 kΩ |
| The LOW stays ≤ 0.74 V | 1.37 kΩ | 1.37 kΩ |

**The fitted pull-up must clear max(our derived floor, your 4.7 kΩ) = max(8.24 kΩ, 4.7 kΩ).
Our derived floor binds, and our 10 kΩ clears it**
(`test_witness_pullup_floor_is_derived_and_10k_clears_it`). At 10 kΩ and 66 °C the loop asks
0.299 mA, against the 0.354 mA limit.

**Our HIGH.**
- Unplugged, at the low rail of 3.2505 V and with every leakage drawn out of the node, the node
  is at **3.18 V**, above the buffer's VT+ maximum of 2.74 V (`test_witness_reads_fault_when_unplugged`).
- Your box powered with U9 off (a dose, or a fault), at 25 °C, drawing IC(off) 10 µA (p.4) plus
  D3's 2 µA (Nexperia BAT54 Table 7) and TVS2's 2 µA: **3.03 V**
  (`test_witness_reads_high_when_the_juicer_releases_it`).
- The same at your 66 °C interior: U9's ICEO 7.5 µA (TLP291 p.3's guaranteed 50 µA at 85 °C,
  carried down p.6's ICEO–Ta reference curve), D3 8.3 µA (Nexperia Fig 2 typical, interpolated
  to 66 °C and scaled by Table 7's max/typical), TVS2 2 µA (assumed: Bourns gives no temperature
  data): **2.99 V**, 0.25 V above VT+ max (`test_witness_reads_high_when_released_at_66c`).
- **Not proven on the unscaled hot rows.** Taking ICEO at its 85 °C guarantee (50 µA) and D3 on
  Fig 2's 85 °C curve × 1.25 (30 µA), the node falls to **2.35 V, below VT+ max 2.74 V**
  (`test_witness_released_66c_headroom_for_the_record`). Your side may draw at most about 44 µA
  in all at 66 °C. If you hold a guaranteed hot leakage for U9, D3 or TVS2, or can measure them
  at the hot soak, that would settle it.

**How we treat that (our ruling R39).** We design to the guaranteed rows scaled to 66 °C along
each vendor's own reference curve (2.99 V), and only report the unscaled 85 °C stack, because it
combines worst cases that no source gives at this temperature. A lost released HIGH would not be
silent: no witness arrives, the Acked-but-unwitnessed doses reach the 15 our interface note §4
lets wl-xcon hold (ruling R12, the same 15 as the bridge's `DOSE_QUEUE`), dosing stops, and the
recorder log shows Acks with no witnesses. Each carrier is measured at commissioning with your
box connected: LOW ≤ 0.89 V and released HIGH ≥ 2.74 V at our pin. If one fails, our fallback is
a receiver with a lower guaranteed VIH; nothing changes on your side.

## 4. Your TVSs

Both of your lines carry a Bourns **CDSOD323-T08L** to their own shell (ruling R-L62): VWM
8.0 V, VBR ≥ 8.5 V, ≤ 2 µA leakage at VWM, 1.0 pF typical (Bourns CDSOD323-TxxLC data sheet
REV. 04/25/23, p.1, which we hold as `[cdsod323_t08l]`). Both benches include them, with your
2.75 MΩ leakage shunt:
- **Dose line.** The released case above includes TVS1, and the LED stays at 0.27 nA. In the ON
  case its leakage costs under 0.2 %.
- **Witness line.** TVS2's 2 µA is in the released-HIGH cases (3.03 V at 25 °C, 2.99 V at
  66 °C, where its 2 µA is our assumption). It does nothing measurable to the LOW.
- **Our drive.** Its 8.0 V standoff sits above everything we put on the line: the buffer's VCC
  maximum is 5.5 V, and our witness pull-up rail is 3.35 V.

We fit no TVS on our side. Our witness input has its BAT54S, and our dose output has its
100 Ω.

## 5. Which test proves each point

| Point | Test (`tests/`) |
|---|---|
| 5 V buffer, 100 Ω to the BNC centre, shell on GND | `test_sheet_reward.py::test_dose_buffer_is_the_ahct1g126_on_5v`, `::test_buffer_output_goes_through_100_ohm_to_the_bnc_centre` |
| OE pulled to its disabled level, input pulled down, BNC-side pull-down | `::test_dose_oe_is_pulled_to_its_disabled_level`, `::test_dose_mcu_is_the_mcu_pad_the_buffer_input_and_a_pulldown`, `::test_a_weak_pulldown_sits_at_the_bnc_side` |
| No path from the MCU to the BNC around the buffer | `::test_no_path_from_the_mcu_to_the_dose_bnc_bypasses_the_buffer` |
| LOW through reset and boot (< 10 µA in your LED) | `test_spice_reward.py::test_dose_low_with_oe_released`, `::test_dose_line_reads_low_with_the_juicer_unplugged` |
| ON: bounded worst case > 0.5 mA, nominal VF ≥ 0.68 mA; CTR needed against the GB row | `::test_dose_on_current_bounded_worst_case`, `::test_dose_on_current`, `::test_dose_ctr_needed_against_the_gb_guarantee` |
| ≥ 5 ms LOW between commands | `::test_dose_line_falls_within_microseconds_and_the_low_meets_5_ms` |
| The front end: 100 Ω, BAT54S, 10 kΩ to +3V3, Schmitt buffer | `test_sheet_reward.py::test_witness_front_end_bnc_100_ohm_bat54s_pullup_schmitt` |
| The pull-up floor, max(ours 8.24 kΩ, your 4.7 kΩ), and our 10 kΩ | `test_spice_reward.py::test_witness_pullup_floor_is_derived_and_10k_clears_it` |
| The LOW at 25 °C and 66 °C, 10 kΩ at × 0.25 and × 0.5, 4.7 kΩ at × 0.5 | `::test_witness_reads_low_when_sunk`, `::test_witness_4k7_leaves_saturation_at_the_design_ageing`, `::test_witness_low_numbers_for_the_record` |
| Unplugged reads Fault; released reads HIGH at 25 °C and 66 °C | `::test_witness_reads_fault_when_unplugged`, `::test_witness_reads_high_when_the_juicer_releases_it`, `::test_witness_reads_high_when_released_at_66c`, `::test_witness_released_66c_headroom_for_the_record` |

## 6. Pending wl-juicer commit

**Nothing in this note rests on a value we could not find in a wl-juicer commit.** Every
wl-juicer value used here was read at efd5a27: rank GB for U6 and U9, the shell returns, D2/D3
as single BAT54s, both TVSs, R14/R15/R16/R19/R20, the 6.3 mA weakest drive, the 66 °C factors,
the ≥ 4.7 kΩ floor with its LOW table, the 5 ms rule and the §12 per-board row.

Two caveats:
- **efd5a27 is on your local `wl-juicer-build` and not yet on a remote branch** (checked
  2026-12-06: `git branch -a --contains efd5a27` lists only the local branch). If the commit
  that reaches the remote differs, the values above should be checked against it.
- **Your generator's docstrings still use the old designators** (U1, U4, R1, R2, R8), while
  your spec and `bnc_loops.py` use U6, U9, R14, R15, R20. This note uses the spec's.
