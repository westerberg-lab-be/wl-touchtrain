# wl-touchtrain → wl-juicer counterpart note: the dose and witness BNCs

**Note revision 3, written 2026-12-07** (revision 2: 2026-12-07, sha256 `de15d916…c90693`, at
our `main` 3e11dcf, against wl-juicer a7c1132; revision 1: 2026-12-06, sha256
`013eb661…61ee2e`, against wl-juicer efd5a27). wl-juicer's spec records
wl-sync's driver (its §2.1) and asks wl-sync's receiver for a front end and a pull-up (its
§2.3). This note says how the kiosk's
carrier drives the same input and receives the same line, with the numbers and the test that
proves each one.

It is written against **wl-juicer-build at 134ff0a**: Step 9f (merge efd5a27; rulings R-L60,
the BNC loops' isolation boundary and shell returns, R-L61, the TLP291(GB,E), and R-L62, the
shell-referenced TVSs; and R-L64, the 4.7 kΩ witness floor that R-L65 has since
replaced and R-L71 refined), Step 9h (merge a500ce9, follow-up 5e0947f; rulings R-L65, R-L66, R-L68 to R-L70a),
Step 9i (merge a7c1132; ruling R-L71) and Step 9k (merge 134ff0a; ruling R-L72). R-L63 is not a
BNC ruling: it is Step 9g's, the battery power path (your plan,
`docs/superpowers/plans/2026-09-12-wl-juicer.md` line 3392: "Step 9g: the battery power path
hardened (rulings R-L63, R-L67)"; your spec §5.4 and §7.3); Step 9g enters this note only
through its renumbering (§6). Every wl-juicer passage cited below was read at 134ff0a with `git show 134ff0a:<path>`,
and every line number is 134ff0a's:

| Short name | Path in wl-juicer |
|---|---|
| your spec | `docs/superpowers/specs/2026-09-12-wl-juicer-design.md` |
| your interface note | `docs/wl-sync-interface-note.md` |
| your part selection | `hardware/part-selection.md` |
| your designator map | `hardware/gen/bnc_designators.py` |
| your schematic | `hardware/juicer/sheets/interface.kicad_sch` and `power.kicad_sch` |
| your bench | `hardware/spice/bnc_loops.py` |

**134ff0a is pushed: it is `origin/wl-juicer-build`, which is not your `main`** (checked
2026-12-07: `git ls-remote origin` gives `refs/heads/wl-juicer-build` at 134ff0a and
`refs/heads/main` at 199ca6a, which does not contain it; efd5a27, a500ce9, 5e0947f and a7c1132
are all ancestors of 134ff0a). r2's caveat, that a7c1132 was on a local branch only, is closed.

On our side, everything named here is in this repository:

| What | Where |
|---|---|
| The sheet | `hardware/gen/gen_carrier_reward.py` → `hardware/carrier/sheets/reward.kicad_sch` |
| Netlist tests | `tests/test_sheet_reward.py` |
| SPICE benches | `hardware/spice/dose_out.cir`, `hardware/spice/witness_in.cir` |
| SPICE tests | `tests/test_spice_reward.py` (ngspice, batch mode) |
| Part values and their sources | `hardware/part-selection.md` §5, §6, §7 and §15; `hardware/datasheet-params.toml` |
| The rulings cited as R*n* | `docs/rulings.md` |

Both benches model your side as `bnc_loops.py` does: the same diode models (BAT54, IRED, TVS),
the same U9 sink model, the same 2.75 MΩ shunt for each TVS's worst-case leakage, and the
ferrite as 0 Ω DC. **Node 0 is the BNC shell, which is our DGND.** Your loops return to your
own shells and through the braid to that node, so every level below is against it.
Designators are yours at 134ff0a, from your designator map (unchanged since a7c1132); §6 maps
them to r1's.

---

## 0. What changed since revision 2

| # | Change | Where |
|---|---|---|
| 1 | **Pinned to 134ff0a, which is pushed** (`origin/wl-juicer-build`, not `main`). Every cited passage was re-read there; the line numbers that moved are your §11.2 (3005–3010 → 3020–3025), your §12 rows (3098 → 3113, 3100 → 3115), your §14 (3382–3389 → 3403–3410; 3390–3410 → 3411–3443), your interface note (131–133 → 132–134) and your part selection §13.2 (1377 → 1378). Your designator map and both sheets are byte-identical to a7c1132's | header, §1–§3, §6 |
| 2 | **Our r2 ask is answered** (your Step 9k): your §12 hot-soak row now lists each board's record, at the hot soak and at lab ambient, as we asked and more | §3 |
| 3 | Your fixture's own uncertainty, from the same row: ±0.45 µA soaked at ≥ 66 °C with a ±2 mV meter, ±0.25 µA with ±1 mV; a 10 MΩ meter input adds +0.46 µA, on the safe side | §3 |
| 4 | Your pass rule (ruling R-L72): leakage at 66 °C plus that uncertainty ≤ 43 µA; a cooler soak that misses is re-soaked at 66 °C, never passed on the carried figure alone | §3 |
| 5 | **Correction.** r2 quoted as yours that the ceilings "are computed against wl-sync's receiver, its LVC541's V_IH of 2.0 V plus the same 0.15 V guard". No passage of yours reads so. r3 quotes your §2.3 exactly | §3 |
| 6 | **Correction.** r2 gave the 10–47 kΩ and 10–18 kΩ ranges to R-L71 (§0 row 7 and §3). They are R-L70 and R-L70a; the floor is R-L65's, and R-L71 made it nominal with ±1 % allowed | §3; r2's row 7 below |
| 7 | **Correction.** r2 said your §2.3 calls the IC–Ta ×0.75 "the steeper of its curves". Your §2.3 says "the steeper of its two curves" of the VCE(sat)–Ta curve, ×1.20; the IF = 1 mA for ×0.75 is your part selection §13.2; that it is the steepest IC–Ta curve is our own reading | §3; r2's row 9 below |
| 8 | **Correction.** r2 called Step 9f's topology "R-L60 to R-L64". R-L63 is Step 9g's power path; Step 9f's BNC rulings are R-L60, R-L61 and R-L62, with R-L64 its (since replaced) witness floor | header |
| 9 | Your §2.3 now says R34 is 10 kΩ 0.1 %, as r2 suggested, and your §14 records our R72: no verified fallback receiver yet | §3 |
| 10 | Four quotes made exact: your §3.1's "~15–50 µs at 0.613 mA" (r2 dropped "at 0.613 mA") and its "Minimum LOW between **commands** at `J4`" (r2 dropped the emphasis), your §2.3's "**A receiver with a higher threshold computes its own ceiling:**" (r2 lowercased it), and your §14's "`U9` 7.5, `D5` 8.3, `TVS2` 2 assumed" | §1, §2, §3 |

Nothing changes on either board.

### Revision 2's changes from revision 1

Kept as r2 listed them, except rows 7 and 9, corrected in r3 (rows 6 and 7 above). Line
numbers in this table are a7c1132's.

| # | Change | Where |
|---|---|---|
| 1 | Your designators at a7c1132 (R14→R17, R15→R18, R16→R19, R19→R22, R20→R23, D2→D4, D3→D5, …), each checked against your designator map and an exported netlist of your schematic | §6 |
| 2 | Your R17/R18 at 1 % is now cited from your spec §4.1 and schematic Values, not assumed | §1 |
| 3 | Your §2.1 records wl-sync's driver and asks nothing of us. "LOW through boot" is our own requirement; your ask of us is ≥ 5 ms LOW between commands (your §3.1, §4.1, §11.2) | §1, §2 |
| 4 | The ≥ 1 ms HIGH is cited from your §3.1 (Step 9h, R-L66), not correspondence; turn-on ~15–50 µs is your estimate, measured by your §12 per-board row | §2 |
| 5 | The +5V minimum: the recorder is now a CM5 on the CM5 IO Board (our ruling R65); the buffer's VCC rests on the CM5 datasheet §3.1, not on an unstated Pi 5 figure | §1 |
| 6 | Your §4.1 now quotes our bounded 0.613 mA (CTR 8.2 %, 1.23× over your 0.5 mA screen): the r1 wording ask is done | §1 |
| 7 | The witness pull-up is your requirement: the floor 10 kΩ (R-L65), nominal with ±1 % allowed (R-L71), and the ranges 10–47 kΩ to +5V or 10–18 kΩ to +3V3 (R-L70, R-L70a), not "≥ 4.7 kΩ, 10 kΩ recommended"; your floor now binds, not our 8.24 kΩ. *(Corrected in r3: r2 gave all of it to R-L71)* | §3 |
| 8 | Ageing: Toshiba's AKX00788 gives Dt = 0.5 over ten years, so our × 0.25 is our own extra conservatism | §3 |
| 9 | The 66 °C factors: × 0.75 is the IC–Ta curve at IF = 1 mA (your part selection §13.2), the steepest IC–Ta curve in our own reading of p.7. *(Corrected in r3: r2 attributed "the steeper" to your §2.3, which says it of the VCE(sat)–Ta curve)* Nexperia gives only a 2 µA maximum, so the BAT54 scaling is Fig 2's typical times (maximum / Fig 2's typical); the cold end is cited from your §2.3 | §1, §3 |
| 10 | **Our released-HIGH budget was computed at nominal 10 kΩ (51 µA in all, 44 µA yours). At R34's +1 % end, 10.1 kΩ, it was 50.5 µA and 43.5 µA**: our error (R34 is 0.1 % now, row 13). Your R-L71 promise, ≤ 43 µA at 66 °C on every board, fits; your Step 9h 44 µA would not have | §3 |
| 11 | U9's dark current at 66 °C is an estimate (≈ 7.5 µA), TVS2's 66 °C leakage an assumption, and your §12 hot-soak row measures their sum per board; your ≈ 18 µA estimate is not a datasheet guarantee | §3, §4 |
| 12 | r1 said "We fit no TVS on our side". Since our ruling R46 each of our BNCs has its own ESD part, and the benches whose figures this note quotes include them | §4 |
| 13 | **R34 is now 0.1 % (our ruling R71): YAGEO RT0603BRB0710KL, 9.99–10.01 kΩ.** The budget at its +0.1 % end is **51.00 µA in all, 44.00 µA yours**. Your §2.3 describes R34 as "10 kΩ ±1 % (at most 10.1 kΩ)"; at most 10.01 kΩ now, and the 10.2 kΩ ceiling is still met | §3 |
| 14 | **Your 43 µA is a hard ceiling**, with about 0.95 µA (about 9.5 mV) left; why it is that tight, and that the hot case rests on your measurement alone | §3 |
| 15 | **An ask: send each board's raw readings**, not only pass or fail | §3 |
| 16 | Our fallback receiver: **none is verified yet** (our ruling R72). The SN74LVC1G34 is unusable on this line (a 10 ns/V input edge limit against U9's ~150 µs release), the SN74LVC1G14 gains nothing, and the SN74AUP1G17 is the candidate, with open items | §3 |

In r2 one part changed on our carrier: R34 went from 1 % to 0.1 % (row 13). Nothing changed
on yours. Rows 13 and 15 are now answered at 134ff0a (r3 rows 9 and 2).

---

## 1. What we drive (our spec §3.5; your §2.1, §3.1, §4.1)

Your §2.1 records wl-sync's driver ("Read from `wl-sync/hardware/gen/gen_breakout_taskpc_digital.py`",
your spec lines 50–71). It asks nothing of us; we match it, so your input sees the same drive:

| wl-sync's driver as your §2.1 records it | Ours |
|---|---|
| +5 V logic (a 74HCT32) | TI **SN74AHCT1G126** on our +5V. Its guaranteed VOH is 3.8 V at IOH −8 mA, VCC 4.5 V, −40 to 125 °C (SCLS380L §5.5); that row covers this load |
| 100 Ω (`R203`) between the gate and the BNC centre | **100 Ω**, gate output → resistor → BNC centre |
| Active HIGH, idle LOW | Active HIGH. One rising edge per dose: a 10 ms HIGH (`DOSE_HIGH_US`), then at least 50 ms LOW (`DOSE_LOW_MIN_US`, `wl_touchtrain/bridge/policy.py`) |
| Shell on the sender's digital ground | The BNC shell is our GND |

**What you ask of us** is timing: **≥ 5 ms LOW between commands** (your §3.1 table, "Minimum
LOW between **commands** at `J4`", line 715; your §4.1 "Propagation", lines 870–876; your §11.2,
lines 3020–3025, "The kiosk (`wl-touchtrain`), which drives the same input, is owed the same
figure"), and you accept a ≥ 1 ms HIGH (§2 below).

**LOW from power-up through every boot is our own requirement** (our spec §3.5: "A boot
glitch is a real dose"), not yours. How we meet it: the buffer's output enable is active HIGH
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

**The SPICE numbers** (`dose_out.cir`, your input as in your §4.1 drawing, lines 775–787: J4 →
FB1 → R17 100 Ω → R18 3.6 kΩ → U6 LED → `RWD_RTN`, with D4 and TVS1 across it):

| Case | Your U6 LED current | Test |
|---|---|---|
| **`DOSE_OE` floating** (MCU in reset or unflashed), `DOSE_MCU` driven HIGH, every leakage sourced into the line (RP2350 IIN 1 µA + buffer II 1 µA into OE; buffer IOZ 2.5 µA + our tap's II 5 µA into the line), your TVS1 leakage included | **0.27 nA** (limit 10 µA). `DOSE_OE` sits at 20 mV against VIL 0.8 V; the line at 0.34 V | `test_dose_low_with_oe_released` |
| Same, with your box unplugged | the line at 0.35 V, under our tap's 0.89 V threshold | `test_dose_line_reads_low_with_the_juicer_unplugged` |
| **ON, bounded worst case** (ruling R37): VOH 3.8 V (the guaranteed row above, VCC 4.5 V); the LED at **1.4285 V**, TLP291 VF max 1.4 V (p.3, at IF 10 mA, 25 °C, which bounds VF at 0.6 mA since VF rises with IF) plus 15 K × 1.9 mV/K for the cold end, the lab's 25 ± 15 °C (your §2.3, line 603, citing your §6.4; p.5 ΔVF/ΔTa reference curve); our 100 Ω and your R17 and R18 at +1 %; our 47 kΩ at −1 % | **0.613 mA**: 23 % over your §12's 0.5 mA | `test_dose_on_current_bounded_worst_case` |
| ON, nominal VF: VOH 3.8 V, the LED at 1.2 V | 0.682 mA (our R25's 0.68 mA) | `test_dose_on_current` |
| ON, nominal: VOH 5.0 V, your IRED model | 1.02 mA | `test_dose_on_current` |
| ON, the most it can be: VOH = VCC max 5.5 V | 1.15 mA (IF max 50 mA, TLP291 p.3) | `test_dose_on_current` |
| 100 µs after the command falls | 0 (−8 nA) | `test_dose_line_falls_within_microseconds_and_the_low_meets_5_ms` |

**Your R17 and R18 at 1 %** are now in your documents: "`R17` and `R18` are 1 % parts (ruling
R-L66): their Value says so (`100 1%`, `3.6k 1%`)" (your §4.1, lines 834–838), and your
schematic's Values at 134ff0a (as at a7c1132) are `100 1%` and `3.6k 1%`. Your §4.1 gives the cost of looser
parts: "at 5 % it would fall to ~0.59 mA".

**One assumption remains under the bounded case: the buffer's VCC is ≥ 4.5 V under load.** The
buffer runs from the recorder header's +5V. Since our ruling R65 the recorder is a Raspberry Pi
CM5 on the CM5 IO Board, so that rail is the CM5's own 5 V input, and the CM5 datasheet §3.1
(power-up sequencing) says "The 5 V rail should rise monotonically to at least 4.75 V
and remain above this level during operation." That leaves 0.25 V for the IO Board's J8, our
J1 and the carrier's trace, which is assumed, and measured under load on the bench
(`docs/bench-day.md` step 13; `hardware/part-selection.md` §5).

**What our drive asks of U6.** Your R19 (100 kΩ to +5 V) needs 50 µA: **CTR ≥ 8.2 %** at the
bounded 0.613 mA, and 7.3 % at the nominal-VF 0.682 mA. Rank GB guarantees IC/IF(sat) ≥ 30 % at
IF = 1 mA, VCE 0.4 V (TLP291 2014-09-22, p.4, Coupled Electrical Characteristics, Rank GB row).
**Both currents lie below that 1 mA guarantee point, so the guarantee does not reach them.**
Your §12 per-board input row is the proof: each board must switch at ≤ 0.5 mA, at ambient and at
the hot soak (your §12, line 3113). Our bounded worst case is above 0.5 mA, so a board that
passes your row switches on it (`test_dose_ctr_needed_against_the_gb_guarantee`).

**The r1 wording ask is done.** Your §4.1 (lines 841–860) now gives "CTR ≥ 8.2 % at 0.613 mA —
the kiosk's bounded worst-case drive" with "0.613 mA is a **1.23×** margin over that screen",
and says the 0.68 mA it quoted until Step 9h "was the same drive with the LED at its nominal
1.2 V, not a worst case". Your §14 (lines 3403–3410) and §12 (line 3113) say the same.

## 2. Timing: your 5 ms and 1 ms against our 50 ms and 10 ms

**LOW.** Your §3.1 asks for **≥ 5 ms LOW between commands** at J4: "`U6` turns off in ~2 ms
into `R19`'s 100 kΩ (§4.1), so two commands closer than that reach the sequencer as one edge"
(line 715). The bridge holds the line LOW for **at least 50 ms** after every pulse
(`DOSE_LOW_MIN_US = 50_000`): ten times the rule. Our own falling edge takes the LED current out
within microseconds (table above), so the LOW you see is the LOW we drive. Your §12 input row
requires each board's toff ≤ 2.5 ms (line 3113).

**HIGH.** Your §3.1 now records the minimum: "**≥ 1 ms — an accepted minimum** (added
2026-12-07, Step 9h; ruling R-L66)" (line 716). It gives U6's turn-on at our drive as
"~15–50 µs at 0.613 mA — an estimate, not a data-sheet figure, which §12's per-board input row
checks with a 1 ms command", and 1 ms as "about 20× the estimate". Your §12 row (line 3113) sends
single 1 ms pulses at ambient and at the hot soak and requires each to raise `REWARD_IN`. Our
pulses are **10 ms HIGH** (`DOSE_HIGH_US`), ten times your minimum. A pulse already HIGH always
completes, even on disarm (ruling R24), so we never cut a pulse short.

## 3. What we receive (what your §2.3 asks of wl-sync's receiver)

Your §2.3 asks wl-sync for two things (lines 567–587). Ours meets the same two.

**1, the inbound front end.** Witness BNC → **100 Ω** → node → **BAT54S** (Diodes
BAT54S-7-F: lower diode to GND, upper diode to +3V3) → **SN74LVC1G17** Schmitt buffer at 3.3 V →
`WITNESS`, which goes to the recorder (header GPIO23, `rwd_dlvr`) and to the MCU (GPIO19). It is the lab's
front end, 100 Ω → BAT54S → buffer, as your §2.3 asks of wl-sync.

**2, the pull-up.** Your requirement (your §2.3, lines 579–584; your §2.2, lines 122–124;
your interface note, lines 101–104): "**2. A bias pull-up on that channel, of 10–47 kΩ to +5V
or 10–18 kΩ to +3V3 — a requirement**" (§2.3, line 579). Its rulings are as your §2.3 assigns
them (lines 580–581): the floor is R-L65's, "10 kΩ nominal with ±1 % allowed, so ≥ 9.90 kΩ
actual" since R-L71, and the ranges, 10–47 kΩ to +5V and 10–18 kΩ to +3V3, are R-L70's and
R-L70a's: "R-L70 and R-L70a for the ceiling, which depends on the rail" (your §2.3, line 581;
your §2.2, line 124, "R-L70/R-L70a, the rail-specific ceiling"). It was "4.7 kΩ or more,
10 kΩ recommended" under R-L64, which r1 cited. **Ours: R34, 10 kΩ to +3V3**, since our ruling
R71 a YAGEO **RT0603BRB0710KL** (thin film, 0.1 %: 9.99–10.01 kΩ, 10 ppm/°C; it was a 1 % RC0603FR-0710KL), at the node: on
our side of our 100 Ω, so both 100 Ω resistors (ours and your R23) lie between U9 and our
buffer pin. It meets the floor: nominal against nominal, and 9.99 kΩ against 9.90 kΩ.
Unplugged, the node reads HIGH: a fault.

**The ceilings are not ours.** Your §2.3 (line 584): "The ceiling is computed against
`wl-sync`'s receiver, its LVC541's V_IH of 2.0 V plus the same 0.15 V guard, with the rail 5 %
low", and, in the same line, "**A receiver with a higher threshold computes its own
ceiling:**". Your interface note says the first to wl-sync at line 132: "These ceilings are
computed against **your** receiver." Ours is the LVC1G17 at VT+ max 2.74 V: your §2.3 computes
(3.2505 − 2.74) V / 50 µA = 10.2 kΩ for it, "which its pull-up, `R34`, meets: since its ruling
R71 a 10 kΩ 0.1 % thin-film part, YAGEO RT0603BRB0710KL, 9.99–10.01 kΩ", and "The +3V3
ceiling above is not its ceiling." The sentence r2 asked you to bring to 0.1 % now says so.
Our own budget, below, is the same arithmetic.

**Our LOW.** `witness_in.cir` models U9 as `bnc_loops.py` does. Our rail is at most 3.3495 V
(AP2112K-3.3, ±1.5 %), not 5.25 V. Our threshold is the LVC1G17's VT− minimum of 0.89 V
(SCES351Y §5.5), less the same 0.15 V guard you use: a requirement of **≤ 0.74 V**. U9's sink is
derated as below. Leakage into our node is sourced in its worst direction.

| Pull-up | U9 ageing | 25 °C (VCE(sat) 0.30 V) | 66 °C (0.36 V) | Yours, at 5.25 V (your §2.3 table, line 632) |
|---|---|---|---|---|
| **10 kΩ, fitted** | **CTR × 0.25 (our design case)** | **0.365 V** | **0.425 V** | 0.399 / 0.458 V |
| 9.99 kΩ, R34's −0.1 % end | × 0.25 | 0.365 V | 0.425 V | |
| 10 kΩ | × 0.5 (reported) | 0.363 V | 0.4225 V | |
| 4.7 kΩ, your floor under R-L64 (retired) | × 0.5 (reported) | 0.430 V | 0.4885 V | 0.505 / 0.564 V |

The fitted 10 kΩ keeps 0.31 V under 0.74 V at 66 °C at the design ageing, and so does 9.99 kΩ
(`test_witness_reads_low_when_sunk`, `test_witness_low_numbers_for_the_record`). Our LOW is
below yours because our rail is lower. At × 0.25, 4.7 kΩ would ask U9 for more than it can give
inside the VCE(sat) guarantee (0.61 mA against 0.354 mA at 66 °C), so we claim no LOW for 4.7 kΩ
at that ageing (`test_witness_4k7_leaves_saturation_at_the_design_ageing`).

**Our derived floor.** U9's sink, from the GB CTR floor at its weakest drive, derated:
100 % (p.2, at IF 5 mA; no credit for the rise to 6.3 mA) × 6.3 mA (your `bnc_loops.py`
ISINK_WORST) × **0.75** × **0.25** = **1.18 mA**.

- **× 0.75** is TLP291 p.7's IC–Ta reference curve from 25 to 66 °C **at IF = 1 mA**. The
  IF is from your part selection §13.2 (line 1378), whose row "IC–Ta, IF 1 mA (curve), 25 →
  66 °C" reads "≈ ×0.75"; your §2.3 (lines 605–606) scales "the sink by its IC–Ta curve
  (×0.75)" without naming the IF. **"The steeper of its two curves" is not said of this
  curve:** your §2.3 (line 605) says it of the VCE(sat)–Ta curve, ×1.20. That the 1 mA IC–Ta
  curve is the steepest is our own reading: U9 runs at 6.3–8.1 mA, and p.7's IF = 5 mA and
  10 mA curves fall less than the 1 mA one between 25 and 66 °C (our reading of the figure),
  so × 0.75 is the conservative choice. It is a reference curve, not a guarantee.
- **× 0.25** is LED ageing, **our own extra conservatism**. The TLP291 data sheet gives no
  CTR-against-hours figure. Toshiba's one published ageing figure is generic: application note
  AKX00788 Rev 3.0, p.12, "consider the degradation of CTR to be 50% (Dt =0.5)" over ten years,
  from a life test at IF = 20 mA, 25 °C (your §2.3, lines 607–613, which designs to Dt = 0.5,
  ruling R-L65). We design to half of that, × 0.25 (our ruling R38(b)), and report × 0.5 beside
  it.

The floor is the largest of three constraints at 66 °C:

| Constraint | Floor at × 0.25 (design) | At × 0.5 (reported) |
|---|---|---|
| U9 can sink what the pull-up asks (1.18 mA) | 2.33 kΩ | 1.07 kΩ |
| **U9 stays inside the VCE(sat) guarantee's forced ratio** (IC/IF ≤ 0.3, the 2.4 mA at 8 mA test point, scaled by the same 0.75 and ageing factor: 0.354 mA) | **8.24 kΩ** | 4.02 kΩ |
| The LOW stays ≤ 0.74 V | 1.37 kΩ | 1.37 kΩ |

**The fitted pull-up must clear max(our derived floor, yours) = max(8.24 kΩ, 10 kΩ nominal
±1 %). Yours binds now, and R34 meets it** (`test_witness_pullup_floor_is_derived_and_10k_clears_it`).
At 10 kΩ and 66 °C the loop asks 0.299 mA, against the 0.354 mA limit (0.300 mA at 9.99 kΩ).

**Our HIGH.**
- Unplugged, at the low rail of 3.2505 V and with every leakage drawn out of the node, the node
  is at **3.18 V**, above the buffer's VT+ maximum of 2.74 V (`test_witness_reads_fault_when_unplugged`).
- Your box powered with U9 off (a dose, or a fault), at 25 °C, drawing IC(off) 10 µA (p.4) plus
  D5's 2 µA (Nexperia BAT54 Table 7) and TVS2's 2 µA: **3.03 V**, at 10 kΩ and at 10.01 kΩ
  (`test_witness_reads_high_when_the_juicer_releases_it`).
- **Our budget for your side, at 66 °C (corrected in r2, then at our ruling R71).** The node
  must stay above VT+ max 2.74 V at the +3V3 rail's low end, 3.2505 V. The larger the pull-up,
  the less may leak, so the budget belongs at R34's tolerance end. R34 is 0.1 % since R71, so
  that is **10.01 kΩ: 51.00 µA in all, 44.00 µA yours** once our own 7 µA (LVC1G17 II 5 µA,
  BAT54S 2 µA) is out; our ESD321 at J7 (ruling R46) adds ≤ 50 nA, which leaves 43.95 µA
  (`hardware/part-selection.md` §15.4). **r1 and our §15.4 used nominal 10 kΩ (51 µA in all,
  44 µA yours): our error.** Your Step 9h took that 44 µA as its promise (R-L69); at the 1 %
  part's 10.1 kΩ a 44 µA leak put our node at 2.735 V, under VT+ max. r2 as first written took
  the 1 % part's end, 50.5 µA and 43.5 µA, which left your 43 µA only 0.45 µA; R71 made R34
  0.1 % to widen that.
- **Your promise (ruling R-L71):** "≤ 43 µA at 66 °C, i.e. ≥ 4.57 V on this fixture", the
  fixture being 5.00 V through 10 kΩ, a 0.1 % part, measured **on every board** at your §12
  hot soak and at lab ambient, and "Send every board's measured leakage and its soak
  temperature to `wl-touchtrain`, passing or failing" (your §12, "Released witness leakage at
  `J5`, hot", line 3115; your §14, lines 3411–3443; your part selection §13.3). 43 µA fits
  inside our 43.95 µA. With exactly 43 µA drawn at 10.01 kΩ and the low rail, SPICE puts our
  node at **2.7495 V, 9.5 mV over VT+ max**, and 44 µA puts it under; the bench's own
  juicer-side shunt and diode model are switched off for this case, because your promise is
  the measured total (`test_released_high_budget_is_taken_at_the_pullups_tolerance_end`).
  Measuring at 5 V is conservative for our 3.3 V node, as your §12 says, since the leakages
  rise with voltage.
- **43 µA is a hard ceiling** (our ruling R71). Under it there is about **0.95 µA, about
  9.5 mV** at our node. The bound it is held against is tight on purpose: VT+ max 2.74 V is
  SCES351Y §5.5's **VCC 4.5 V row**. The table has no 3.3 V row, and its 3 V row's maximum is
  1.92 V, so 2.74 V is conservative at our rail, but it is the only bound the datasheet
  guarantees there. **The hot case rests entirely on your per-board measurement:** our own
  commissioning row (bench row 11) checks the released HIGH at lab ambient, so nothing on our
  side tests it at 66 °C.
- **Our r2 ask is answered** (your Step 9k, merge 134ff0a; your §12 hot-soak row, line 3115).
  r2 asked, under our ruling R71, for the raw readings rather than pass or fail: for each
  board, at the hot soak and at lab ambient, the fixture supply as measured and the reading at
  J5, both unrounded and resolving 1 mV or better, the soak temperature, and the meter's model
  and resolution. Your row now reads: "**Each board's record carries, at the hot soak and at
  lab ambient** (their ask, […]): the supply and `J5` readings as the meter shows them,
  **unrounded**; the meter's **model**, the range used and its input-resistance setting; its
  **resolution, which must be 1 mV or finer** on that range (1 mV is 0.1 µA on 10 kΩ); its
  stated accuracy on that range; the interior temperature; and the leakage computed from them,
  carried to 66 °C where it applies." That is everything r2 asked for, plus the range, the
  input-resistance setting and the accuracy. With it we can recompute each board's leakage
  ourselves and see how close the board sits to 43 µA, not only which side it is on.
- **Your fixture's own uncertainty** (the same row, "*The fixture's own uncertainty (Step
  9k)*"). The leakage is the difference of two readings over 10 kΩ, 0.1 µA per mV: (a) the
  0.1 % resistor, "±0.043 µA at 43 µA"; (b) the meter, whose two readings carry "up to 2e",
  "**±0.40 µA** for a meter good to ±2 mV at 5 V […] and ±0.20 µA at ±1 mV"; (c) the
  meter's input resistance, "+0.46 µA at 10 MΩ and 4.57 V, one-sided and conservative, nil on
  a > 10 GΩ setting". Together: "**Soaked at or above 66 °C, (a) + (b) is ±0.45 µA** with a
  ±2 mV meter (±0.25 µA at ±1 mV)". We checked the arithmetic: 0.043 + 4 mV × 0.1 µA/mV = 0.443 µA,
  0.043 + 0.20 = 0.243 µA, and 4.57 V / 10 MΩ = 0.457 µA. Term (c) is on the safe side for
  us: the formula counts the meter's own current as leakage, so a 10 MΩ input makes a board
  read up to 0.46 µA leakier than it is, never less. Below 66 °C your (d) adds about 10 % of
  the carried figure per kelvin of temperature error, "**±4.3 µA at 43 µA for ±1 K**".
- **Your pass rule (ruling R-L72)**, the same row: "a board passes only when its leakage at
  66 °C *plus* the fixture's stated uncertainty is ≤ 43 µA — ±0.45 µA when soaked at 66 °C or
  above (±2 mV meter), and the carried uncertainty, temperature term included, when soaked
  below; a board that misses this on a cooler soak is re-soaked at 66 °C before it is failed,
  never passed on the carried figure alone." For us this means a passing board leaks at most
  43 µA at 66 °C with the fixture's error already counted (with a ±2 mV meter, a measured
  hot-soak leakage of at most 42.55 µA). The 0.95 µA between your 43 µA and our 43.95 µA is
  therefore not spent on your fixture, and a cooler soak passes a board only with the carry's
  larger uncertainty counted. This is stricter than the 43.45 µA worst case for a 43 µA
  reading that your row also states, and it is the rule under which your boards reach us. Our
  bring-up check (`hardware/carrier/bringup.md` B8) recomputes the leakage from these raw
  readings.
- **Your design estimate is ≈ 18 µA, and it is not a data-sheet guarantee** (your part
  selection §13.3; your §14, line 3423: "`U9` 7.5, `D5` 8.3, `TVS2` 2 assumed"). Taken term by
  term:
  - **U9's dark current at 66 °C is an estimate, about 7.5 µA**, with no guarantee: your §13.3
    carries the 85 °C row (≤ 50 µA) down Fig. 11.9's slope to 7.4 µA and the 25 °C row
    (≤ 0.08 µA) up it to 4.9 µA, and takes the larger, 7.5 µA in your §14. r1 called it
    "TLP291 p.3's guaranteed 50 µA at 85 °C, carried down p.6's ICEO–Ta reference curve": the
    carrying is a reference curve, so the 7.5 µA is not guaranteed.
  - **D5, 8.3 µA:** Nexperia's Table 7 gives only a maximum, IR ≤ 2 µA at VR 25 V, 25 °C. We
    take Fig 2's typical curve at VR 3.3 V (0.42 µA at 25 °C, 24 µA at 85 °C), log-interpolate
    to 66 °C (6.7 µA) and scale by Table 7's 2 µA maximum over Fig 2's own 1.6 µA typical
    reading at 25 V (× 1.25). Your §13.3 reads it the same way.
  - **TVS2, 2 µA, is an assumption:** Bourns gives ID ≤ 2 µA at VWM 8 V and 25 °C only, and no
    temperature data.
  - With those three, our node is **2.99 V** at 66 °C (also at 10.01 kΩ), 0.25 V above VT+
    max (`test_witness_reads_high_when_released_at_66c`). **Your §12 hot-soak row measures
    their sum on every board, and that measurement, not this estimate, is what we rely on.**
- **Not proven on the unscaled hot rows.** Taking ICEO at its 85 °C guarantee (50 µA) and D5
  on Fig 2's 85 °C curve × 1.25 (30 µA), the node falls to **2.35 V, below VT+ max 2.74 V**
  (`test_witness_released_66c_headroom_for_the_record`). Your §13.3 reports the same 82 µA.

**How we treat that (our ruling R39).** We design to the guaranteed rows scaled to 66 °C along
each vendor's own reference curve (2.99 V), and only report the unscaled 85 °C stack, because it
combines worst cases that no source gives at this temperature. What closes the gap is your
per-board measurement against 43 µA. A lost released HIGH would not be silent: no witness
arrives, the Acked-but-unwitnessed doses reach the 15 our interface note §4 lets wl-xcon hold
(ruling R12, the same 15 as the bridge's `DOSE_QUEUE`), dosing stops, and the recorder log shows
Acks with no witnesses. Each carrier is measured at commissioning with your box connected: LOW
≤ 0.89 V and released HIGH ≥ 2.74 V at our pin. **If boards leak more than expected, our
fallback is a receiver with a lower guaranteed V_IH**, decided on your per-board figures,
before or at bring-up. Your §14 (lines 3431–3440) names it as our action and now records our
R72: "`wl-touchtrain`'s is a receiver with a lower guaranteed V_IH, but **it has no verified
fallback receiver yet** (its ruling R72; […])". **No verified fallback
receiver exists yet** (our ruling R72). Three parts with the same SOT-23-5 pinout were read:
- **TI SN74LVC1G34 is unusable on this line.** Its V_IH is 2.0 V, guaranteed at VCC 3–3.6 V,
  but it has no hysteresis, and SCES519O §5.3 limits the input edge to 10 ns/V at 3.3 V. Your
  U9's release through 10 kΩ takes about 150 µs (TLP291 p.7, our reading of the figure).
  Outside that limit the input can oscillate, and one release could reach the MCU and the
  recorder as several edges.
- **TI SN74LVC1G14 gives nothing.** SCES218AA §5.5 bounds VT+ at 1.87 V (VCC 3 V) and 2.74 V
  (4.5 V): the same shape as our LVC1G17, so 2.74 V is still the only bound at our rail. It
  also inverts.
- **TI SN74AUP1G17 is the candidate to evaluate.** It is a non-inverting Schmitt buffer with
  the same pinout. SCES579J gives VT+ 1.88–2.29 V at VCC 3 V, VCC ≤ 3.6 V and II ≤ 0.5 µA.
  Three things are open: it has **no 3.3 V row**, so its VT+ at our rail is not bounded; its
  input-edge requirement, if any, is unresolved; and its ±4 mA drive into what our `WITNESS`
  feeds has not been analysed (`hardware/part-selection.md` §15.4).

The decision point is unchanged: on your per-board figures, before or at bring-up. Nothing
changes on your side.

## 4. Your TVSs

Both of your lines carry a Bourns **CDSOD323-T08L** to their own shell (ruling R-L62; your
§4.1 table, lines 812–818): VWM 8.0 V, VBR ≥ 8.5 V, ≤ 2 µA leakage at VWM, 1.0 pF typical
(Bourns CDSOD323-TxxLC data sheet REV. 04/25/23, p.1, which we hold as `[cdsod323_t08l]`). Both
benches include them, with your 2.75 MΩ leakage shunt:
- **Dose line.** The released case above includes TVS1, and the LED stays at 0.27 nA. In the ON
  case its leakage costs under 0.2 %.
- **Witness line.** TVS2's 2 µA is in the released-HIGH cases (3.03 V at 25 °C, 2.99 V at
  66 °C). **At 66 °C that 2 µA is an assumption**: Bourns publishes no temperature data. Your
  §12 hot-soak row measures it, inside the sum. It does nothing measurable to the LOW.
- **Our drive.** Its 8.0 V standoff sits above everything we put on the line: the buffer's VCC
  maximum is 5.5 V, and our witness pull-up rail is 3.35 V.

On our side, each of our BNCs now has its own ESD part (ruling R46): a CDSOD323-T08LC on the dose
BNC and an ESD321 on the witness BNC. Both are in the benches: the T08LC costs the bounded dose
current under 1 µA (`test_our_dose_tvs_costs_the_led_almost_nothing`), and the ESD321's ≤ 50 nA
is in every released-HIGH case. Our witness input also has its BAT54S, and our dose output its
100 Ω.

## 5. Which test proves each point

| Point | Test (`tests/`) |
|---|---|
| 5 V buffer, 100 Ω to the BNC centre, shell on GND | `test_sheet_reward.py::test_dose_buffer_is_the_ahct1g126_on_5v`, `::test_buffer_output_goes_through_100_ohm_to_the_bnc_centre` |
| OE pulled to its disabled level, input pulled down, BNC-side pull-down | `::test_dose_oe_is_pulled_to_its_disabled_level`, `::test_dose_mcu_is_the_mcu_pad_the_buffer_input_and_a_pulldown`, `::test_a_weak_pulldown_sits_at_the_bnc_side` |
| No path from the MCU to the BNC around the buffer | `::test_no_path_from_the_mcu_to_the_dose_bnc_bypasses_the_buffer` |
| LOW through reset and boot (< 10 µA in your LED) | `test_spice_reward.py::test_dose_low_with_oe_released`, `::test_dose_line_reads_low_with_the_juicer_unplugged` |
| ON: bounded worst case > 0.5 mA (your R17/R18 at +1 %), nominal VF ≥ 0.68 mA; CTR needed against the GB row | `::test_dose_on_current_bounded_worst_case`, `::test_dose_on_current`, `::test_dose_ctr_needed_against_the_gb_guarantee` |
| ≥ 5 ms LOW between commands; 10 ms HIGH ≥ your 1 ms | `::test_dose_line_falls_within_microseconds_and_the_low_meets_5_ms` |
| The front end: 100 Ω, BAT54S, 10 kΩ to +3V3, Schmitt buffer | `test_sheet_reward.py::test_witness_front_end_bnc_100_ohm_bat54s_pullup_schmitt` |
| The pull-up against max(ours 8.24 kΩ, your 10 kΩ nominal ±1 %), at 10 kΩ and 9.99 kΩ | `test_spice_reward.py::test_witness_pullup_floor_is_derived_and_10k_clears_it` |
| The LOW at 25 °C and 66 °C, 10 kΩ and 9.99 kΩ at × 0.25, 10 kΩ and 4.7 kΩ at × 0.5 | `::test_witness_reads_low_when_sunk`, `::test_witness_4k7_leaves_saturation_at_the_design_ageing`, `::test_witness_low_numbers_for_the_record` |
| Unplugged reads Fault; released reads HIGH at 25 °C and 66 °C, at 10 kΩ and 10.01 kΩ | `::test_witness_reads_fault_when_unplugged`, `::test_witness_reads_high_when_the_juicer_releases_it`, `::test_witness_reads_high_when_released_at_66c`, `::test_witness_released_66c_headroom_for_the_record` |
| The released-HIGH budget at R34's +0.1 % end (51.00 / 44.00 µA), your 43 µA inside it with about 0.95 µA left, 43 µA at 10.01 kΩ reading HIGH in SPICE and 44 µA not | `::test_released_high_budget_is_taken_at_the_pullups_tolerance_end` |
| No fallback receiver is verified yet: the LVC1G34's edge limit, the LVC1G14's bound, the AUP1G17's pinout and its missing 3.3 V row | `::test_no_fallback_receiver_is_verified_yet` |

## 6. Your designators, efd5a27 → a7c1132

Your Step 9g's two surge Schottkys on the power sheet renumbered every later sheet; your
designator map (Step 9h, ruling R-L66) now publishes the BNC loops' designators and fails any
regeneration that moves them. r1 used the efd5a27 designators. Each row below was checked
three ways at both commits: your designator map (a7c1132 only), the schematic's Reference and
Value fields, and the nets each part sits on in a netlist exported from your schematic with
`kicad-cli sch export netlist` (10.0.5). At 134ff0a, your designator map
(`hardware/gen/bnc_designators.py`) and both sheets (`interface.kicad_sch`, `power.kicad_sch`)
are byte-identical to a7c1132's (`git diff --quiet a7c1132 134ff0a` on the three paths), so
every row below holds there.

| r1 (efd5a27) | r2 (a7c1132) | Value at a7c1132 | Nets | Role (your designator map) |
|---|---|---|---|---|
| R14 | **R17** | `100 1%` (was `100`) | RWD_IN_L, RWD_IN_PROT | `input_series_r` |
| R15 | **R18** | `3.6k 1%` (was `3.6k`) | RWD_IN_PROT, RWD_LED_A | `input_led_r` |
| R16 | **R19** | `100k` | +5V, REWARD_IN_RAW | `input_pullup_r` |
| R17 | **R20** | `100k` | DOSE_PULSE, GND | (the `DOSE_PULSE` pull-down; not in the map) |
| R18 | **R21** | `100k` | +5V, CFG_PULSE | (the `CFG_PULSE` pull-up; not in the map) |
| R19 | **R22** | `470` | +5V, WITNESS_LED_A | `output_led_r` |
| R20 | **R23** | `100` | WITNESS_DRV, WITNESS_L | `output_series_r` |
| D2 | **D4** | `BAT54,215` | RWD_IN_PROT, RWD_RTN | `input_clamp_d` |
| D3 | **D5** | `BAT54,215` | WITNESS_DRV, WIT_RTN | `output_clamp_d` |
| C29, C30 | **C31, C32** | `100nF` | +5V, GND | (decoupling; not in the map) |

Unchanged, same nets and values at both commits: **J4, J5, U6, U9** (`TLP291(GB,E)`), **TVS1,
TVS2** (`CDSOD323-T08L`), **FB1, FB2, NT1, NT2**, and on the power sheet **R13** (1M) and **C22**
(10nF), the internal 0 V's one bond to CHASSIS. At a7c1132, R14–R16, D2, D3, C29 and C30 are
power-sheet parts (gate resistors, pack Schottkys, gate capacitors): a citation by an r1
designator now names a different part. Your generator's own variable names (U1, U4, R1, R2, …)
are local to `gen_juicer_interface.py`; the map ties its roles to the published designators.
