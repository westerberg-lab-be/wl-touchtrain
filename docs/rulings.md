# Design rulings, R1–R134

Other documents in this repository cite rulings by number ("ruling R37", "R65"). They were
made while the carrier and the bridge were built (plan
`docs/superpowers/plans/2026-12-06-carrier-and-bridge.md`, 2026-12-06 to 2026-12-07), and were
first written in that work's progress ledger, which is not committed. This file is their
committed record. *(Written 2026-12-07, at counterpart note r2; R71 to R73 added the same day, and
R74 to R76, made while the carrier was routed, by 2026-12-12.)*

Each entry gives what was decided, why, what it costs if it is wrong, and what superseded it.
The wording follows the ledger. Where the ledger gives no reason or no cost, the entry says
**(no reason recorded)** or **(no cost recorded)**; where the reason is the review finding the
ruling answers, it says so. Later facts that change a ruling are under **Since**.

"Controller" is the session that ran the plan and made these rulings; "the user" is the PI.
Rulings named R-L*n* or F-R*n* are wl-juicer's, and are recorded in wl-juicer's own spec, not here.

Index: [Tasks 1–3](#tasks-13-protocol-policy-and-the-interface-note) (R1–R17, Fix A) ·
[Task 4](#task-4-part-selection) (R18–R27) · [Tasks 5–7](#tasks-57-c-core-pio-firmware)
(R28–R33) · [Tasks 9–12](#tasks-912-the-schematic) (R34–R52) ·
[Tasks 13–14](#tasks-1314-placement-order-bench) (R53–R61) ·
[Final review](#final-review) (R62–R64) · [The CM5 change](#the-cm5-change) (R65–R70) ·
[Counterpart note r2](#counterpart-note-r2-review) (R71–R72) ·
[Other decisions](#other-recorded-decisions) (with R73) · [Carrier routing](#carrier-routing)
(R74–R76) · [wl-juicer's fibre](#wl-juicers-fibre) (R77–R88) ·
[Protocol 2](#protocol-2) (R89–R111) · [Protocol 3](#protocol-3) (R112–R114) ·
[Protocol 4](#protocol-4) (R115–R120) ·
[The drip tray](#the-drip-tray) (R121) ·
[Board revision 2](#board-revision-2) (R123–R134).

*The project was renamed from wl-touchtrain to wl-xarcade on 2026-12-23. The rulings keep the names
they were written with: `wl_touchtrain` is now `wl_xarcade`, and `gen_touchtrain_lib.py` is
`gen_xarcade_lib.py`.*

---

## Tasks 1–3: protocol, policy and the interface note

### R1 — `LightPattern` is a wire enum in the codec
- **Decided:** `LightPattern` is defined in `wl_touchtrain/bridge/protocol.py` in Task 1 (a
  wire enum: `OFF=0, GREEN_SLOW=1, AMBER_IDLE=2, RED_FAST=3`); Task 3's `light.py` imports it.
- **Why:** Task 1's roundtrip test needs it before Task 3 exists.
- **Cost if wrong:** a trivial move.
- **Superseded by:** —

### R2 — The scale stream is defined independent of rate
- **Decided:** Task 2's interface note defines the scale stream independent of rate and holds a
  per-`board_rev` table (gain, reference, divider, sample rate) whose values are marked "set by
  part selection"; Task 4 fills the row.
- **Why:** Task 2 precedes Task 4, and wl-xcon needs the note now.
- **Cost if wrong:** one note edit.
- **Superseded by:** — (Task 4 filled the row: R18.)

### R3 — Task 7 before Task 6
- **Decided:** execute Task 7 before Task 6.
- **Why:** Task 6 consumes Task 7's PIO program.
- **Cost if wrong:** nothing.
- **Superseded by:** —

### R4 — `requires: wl-sync`, and the remote
- **Decided:** Task 1 uses `requires: wl-sync` (the registry slug; wl-sync announced a rename
  is pending) and sets `remote:` to `https://github.com/westerberg-lab-be/wl-touchtrain.git`.
- **Why:** the registry slug is `wl-sync` today, and `git remote -v` and the registry agree on
  the remote.
- **Cost if wrong:** if the rename lands first, the slug changes in one line.
- **Superseded by:** —

### R5 — `Outputs.strobe` is the hand-off tick
- **Decided:** in Task 3, `Outputs.strobe` is True exactly on the tick a word is handed to the
  PIO (`code_word is not None`). At most one word per tick, so handed words are ≥ 1 tick
  (100 µs) apart; the test's "≥ 10" is read in µs. Sub-µs strobe timing is Task 7's.
- **Why:** one word per 100 µs tick already exceeds the 10 µs PIO period.
- **Cost if wrong:** a field rename.
- **Superseded by:** —

### R6 — Agents do not execute [human] steps
- **Decided:** the [human] steps (Task 13 routing and ordering, Task 14's bench run) are not
  executed by agents; agent portions are done and the human steps are listed as pending.
- **Why:** the plan says who executes what.
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** —

### R7 — The kiosk profile comes from wl-sync's `board-profiles` branch
- **Decided:** wl-sync's `board-profiles` branch (approved by the PI 2026-12-06) gives the kiosk
  profile; until it is merged, Task 14 verifies the lick and scale lines by scope, as the plan says.
- **Why:** (no reason recorded)
- **Cost if wrong:** (no cost recorded)
- **Since:** the kiosk profile merged on wl-sync's origin/main (72da929 → 1519c0c):
  `wl-sync record --board kiosk`.

### R8 — The codec exposes the received seq
- **Decided:** add `decode_frame(frame) -> tuple[int, Msg] | DecodeError` (seq, msg), keeping
  `decode` as `decode_frame` minus the seq. Task 3's `Inputs.rx` becomes `tuple[int, Msg] | None`,
  so the tick can Ack or Nack the host frame's own seq.
- **Why:** the MCU must answer with the seq it received (interface note §3).
- **Cost if wrong:** a signature change.
- **Superseded by:** —

### R9 — After heartbeat loss, re-arming needs close then open
- **Decided:** after heartbeat loss the session stays open but disarmed; re-arming requires
  `Session(open=False)` then `Session(open=True)` (a second open while open is `Nack(BAD_ARG)`).
- **Why:** it keeps sample indices from silently restarting and makes re-arm an explicit act.
- **Cost if wrong:** a note edit if wl-xcon prefers otherwise.
- **Since:** R15(c) lets the host do the close and open automatically; Fix A and R17 define when
  the loss latches; R62 adds a close on every newly opened port.

### R10 — Which frames get an answer
- **Decided:** frames failing COBS, length or CRC get no answer; frames passing CRC then failing
  get a Nack with the frame's seq (`BAD_VERSION`; `K_RANGE` for a Dose's k; `BAD_ARG`
  otherwise). `DecodeError` gains `seq` and `type`, set only when the CRC passed.
- **Why:** a reasoned Nack beats a timeout in wl-xcon's logs, at near-zero cost.
- **Cost if wrong:** one paragraph and a small codec revert.
- **Superseded by:** —

### R11 — The interface note's smaller rules bind Task 3
- **Decided:** HelloAck answers Hello (no Ack); Code is accepted regardless of session; closing a
  closed session is Acked; the dose enable rises only on the first Heartbeat after the open's
  Ack; the 15-pulse queue counts the pulse in progress; `QUEUE_FULL` queues none of that Dose;
  the ADC stops at close and each open restarts the sample index at 0.
- **Why:** (no reason recorded beyond the note being binding)
- **Cost if wrong:** (no cost recorded)
- **Since:** R32 defines how indices pair with `scale_drdy` edges.

### R12 — wl-xcon holds at most 15 unwitnessed doses
- **Decided:** wl-xcon keeps acknowledged-but-unwitnessed doses ≤ 15; accepted.
- **Why:** the bridge emits ~16 doses/s, wl-juicer runs ≤ 4/s and its queue saturates at 15;
  consistent with the spec's §8.1 one-at-a-time rule.
- **Cost if wrong:** (no cost recorded)
- **Since:** at R39's commit (32fb5a3) the ledger corrected the attribution: the 15 cap is
  wl-xcon's (interface note §4), while `DOSE_QUEUE` = 15 is the bridge's own queue.
  2026-12-14: wl-juicer's Step 9n (Boxer 9QX pump, 300 ms dose) lowered its rate to ≤ 2.88
  doses/s (wl-juicer design spec §3.1, at wl-juicer `3edcce1`). Its queue is still 15 deep and saturating, so the ruling stands; a slower
  drain means wl-xcon waits longer for witnesses, not a new limit on the bridge.

### R13 — `WITNESS_FAULT_US` is 1.45 s
- **Decided:** `WITNESS_FAULT_US = 1_450_000`, not 1_000_000.
- **Why:** wl-juicer §2.2.1 bounds its largest legal T_fault (+50 ms) at 1450 ms, covering
  4 revolutions at the 300 ms fallback; 1.0 s would show `RED_FAST` on a healthy 4-revolution dose.
- **Cost if wrong:** the light reports a dead pump ≤ 0.45 s later.
- **Superseded by:** —

### R14 — Open but disarmed shows red
- **Decided:** the light rule gains a row: session open but disarmed (heartbeat lost, not yet
  re-armed by close and open) → `RED_FAST`.
- **Why:** green while every Dose is `NOT_ARMED` misleads staff (Task 2 review minor 10, promoted).
- **Cost if wrong:** one table row.
- **Superseded by:** —

### R15 — wl-xcon's fit check: three additions to the note
- **Decided:** the next note revision adds: (a) §3, 20 ms is the bridge's guarantee; the host's
  fault threshold is a wl-xcon setting, unmeasured until a host round-trip script measures it;
  (b) the bridge carries dose counts only; µL per dose and revolutions per dose come from
  wl-juicer's calibration in the session snapshot (wl-juicer §9, §2.2.1), never from the note;
  (c) §4/§5, the host may re-arm automatically (close then open, logged); no human required.
  Then tell wl-xcon the commit.
- **Why:** wl-xcon's fit check of the note (2026-12-06).
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** —

### R16 — Task 3's concerns accepted
- **Decided:** `light_for` gains keyword-only `armed=` and `hb_lost=`; an open session awaiting
  its first heartbeat shows `AMBER_IDLE`; `Outputs.scale_index` is added (Task 5's C struct
  mirrors it); a pulse HIGH at heartbeat loss or close is cut; a heartbeat exactly 1 s late is
  lost; an open gets 1 s for its first heartbeat; an MCU reset counts as a fall (the first pulse
  after power-up waits 50 ms).
- **Why:** on the cut pulse, the note wins over the plan's Review Focus 1 wording; otherwise (no
  reason recorded).
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** **R24** for the cut pulse: a started pulse is never cut by policy.

### Fix A — Heartbeat loss latches (Task 3 review)
- **Decided** (controller's ruling on Task 3's review, round 0): once any heartbeat has been
  seen, an open session's heartbeat loss latches `hb_lost`; the `opened_us` grace applies only
  before the first heartbeat since reset. Pinned with a vector.
- **Why:** the review's Important finding: an open session whose host went > 1 s silent (light
  red) still armed on a later heartbeat with no close and open, which interface note §4 forbids.
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** — (R17 states its two edges.)

### R17 — Two edges of the heartbeat latch
- **Decided:** (a) the host must resume heartbeats before a close and open re-arms (a reopen
  during silence is lost on the next tick); the note §4 says so. (b) Before any heartbeat since
  reset, an open keeps the 1 s first-heartbeat grace even though the light is red.
- **Why:** (a) correct as the review read it; (b) no contact has been lost, and arming still needs
  a heartbeat after the open.
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** —

---

## Task 4: part selection

### R18 — Two ADCs
- **Decided:** ch0 (load cell) is an ADS1220, ratiometric, gain 128, 20 SPS, its latest
  conversion held between updates; ch1 (mass module) is an ADS131M02, gain 1, 250 SPS, through a
  ÷4.98 divider measured per board. `index` and `scale_drdy` stay on the ADS131M02, which starts
  only after the ADS1220's first conversion. The MCU gains `LC_CS_N` and `LC_DRDY`.
- **Why:** the ADS131M02 alone fails ch0 (1.77σ for 50 mg).
- **Cost if wrong:** a second SPI device.
- **Superseded by:** —

### R19 — The dose buffer's enable is active high, pulled down
- **Decided:** the dose buffer is a 74AHCT1G126 with active-high OE pulled down: net
  `DOSE_OE_N` becomes `DOSE_OE` everywhere.
- **Why:** default-off is preserved (pull-down = disabled).
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** —

### R20 — wl-juicer's input coupler, and the dose current band
- **Decided:** wl-juicer's dose-input opto is "TLP2361-class" (wl-juicer spec §4.1), not TLP291.
  Task 10's 0.9–1.2 mA band is replaced by "≥ 1.5 × wl-juicer's guaranteed input threshold at
  VCC 4.5 V and guaranteed VOH, ≤ the opto's absolute max; ≈ 1.03 mA nominal at 5.0 V"; the
  threshold was asked of wl-juicer.
- **Amended** when wl-juicer answered: its dose input and witness are both TLP291(Y,E), so there
  is no IFHL; switching rests on CTR (≈ 6 % needed at our 0.84 mA worst case then).
- **Why:** (no reason recorded on the ruling's line). The Task 4 review, round 0, item 3
  (ledger line 87), had found that wl-juicer §4.1 was misquoted as TLP291: "the spec says
  TLP2361-class; TLP291 is the generator's part".
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** R25 (0.68 mA floor), then **R37** (the requirement is wl-juicer §12's
  ≤ 0.5 mA, against the bounded 0.613 mA); wl-juicer's final parts are rank GB (R35).

### R21 — The witness pull-up floor is derived, not "never below 2.2 kΩ"
- **Decided:** "never below 2.2 kΩ" is unsourced (wl-juicer §2.3 says the value is the recorder
  side's); the floor is computed from wl-juicer's witness opto worst-case CTR in Task 10.
- **Amended:** from wl-juicer's answer (witness LED ≈ 8.1 mA, sink ≈ 4 mA at 25 °C on rank Y),
  Task 10 derives the floor with temperature and LED-ageing derating and checks VCE(sat) + the
  100 Ω drop < VIL.
- **Why:** the 2.2 kΩ figure had no source.
- **Cost if wrong:** (no cost recorded)
- **Since:** R36 and R38; wl-juicer's own floor is now 10 kΩ nominal ±1 % (its R-L71), which binds.

### R22 — The camera input takes any line output
- **Decided:** the camera exposure front end accepts any camera line output (opto LED, series R
  sized for 3.3–24 V, reverse-protected); a camera with a suitable output is chosen in the host plan.
- **Why:** the Basler ace 2 Basic has no opto output.
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** **R26** (isolated, driven from the camera side).

### R23 — The drip catch reads step differences
- **Decided:** the drip catch reads per-dose step differences over short windows, not absolute
  mass; the spec §9.3 says so at the final refresh; the ch1 divider ratio is measured per board
  at bring-up.
- **Why:** drift (cell 24 mg/°C, ADS1220 offset 16–61 mg/°C) exceeds noise.
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** **R121** (the drip tray has no scale).

### R24 — A started dose pulse is never cut by policy
- **Decided:** on heartbeat loss or close the queue clears and the enable drops only after the
  pulse in progress completes its 10 ms HIGH. Only a hardware or watchdog reset can cut a pulse
  (the pull-down), and the note says such a pulse is ambiguous and the witness decides.
- **Why:** every edge must be unambiguous at wl-juicer's slow phototransistor input; holding HIGH
  after a loss delivers nothing extra (the edge already counted).
- **Cost if wrong:** a policy change and a vector regeneration; protocol stays v1 (wire and
  host-visible counts unchanged).
- **Superseded by:** — (it supersedes R16's cut pulse.)

### R25 — The dose LED-current floor is 0.68 mA
- **Decided:** 0.68 mA, from VOH 3.8 V at −8 mA (SCLS380L §5.5, the guaranteed row covering the
  load); CTR needed ≈ 7.4 % at 0.05 mA collector.
- **Why:** the review's Important finding: the 0.84 mA floor used the 4.4 V row at −50 µA, which
  does not cover the load.
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** **R37**: 0.68 mA is the nominal-VF figure; the bounded worst case is 0.613 mA.

### R26 — The camera input is isolated and driven from the camera side
- **Decided:** the connector carries the LED's anode and cathode; the series R and reverse diode
  sized for 3.3–24 V camera outputs (or a constant-current input) sit on the camera side; the
  carrier side is the phototransistor only.
- **Why:** the review's Important finding: the camera opto did not isolate, and above ~8.3 V the
  LED is reverse-biased.
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** — (it supersedes R22.)

### R27 — `armed` means "accepting Doses"
- **Decided:** `State.armed` means accepting Doses (policy armed), not the `DOSE_OE` line; for
  ≤ 10 ms after a loss or close, `armed` is false while `DOSE_OE` is up finishing the pulse.
- **Why:** follows from R24. (no further reason recorded)
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** —

---

## Tasks 5–7: C core, PIO, firmware

### R28 — A local output-side PIO simulator
- **Decided:** vendor wl-sync's piosim (74fe837) unchanged for the capture side; add
  `tests/piosim_out.py` (output-side interpreter, same `Unmodelled` discipline, encodings pinned to
  the RP2350 datasheet table); assemble with adafruit_pioasm; commit `code_out.pio.hex` for Task 6
  to cross-check against pico-sdk's pioasm.
- **Why:** wl-sync's piosim is capture-only (it raises `Unmodelled` on delay and side-set; no PULL
  or OUT), so "vendored unchanged" cannot simulate `code_out.pio`.
- **Cost if wrong:** one small test module.
- **Superseded by:** —

### R29 — "Ack after the strobe falls" holds by construction
- **Decided:** the oracle hands ≤ 1 word per 100 µs tick, the PIO completes a word ≤ 5 µs after
  the put, and the Ack goes out on the next tick. Task 6 uses a non-blocking put, only from the
  tick, after checking the TX FIFO is empty; a non-empty FIFO is a fault. No PIO IRQ.
- **Why:** the timing above.
- **Cost if wrong:** nothing, if the one-word-per-tick invariant holds (pinned by R5 and the vectors).
- **Superseded by:** —

### R30 — STROBE is pulled down
- **Decided:** the carrier adds a 10 kΩ pull-down on STROBE (Pi side of the 33 Ω).
- **Why:** a floating or resetting MCU must not strobe a bogus code into the record.
- **Cost if wrong:** one resistor.
- **Superseded by:** —

### R31 — The ADS131M02's SPI clock keeps margin
- **Decided:** not its 25 MHz maximum; the fastest RP2350-reachable rate leaving ≥ 30 % of the
  datasheet setup/hold margin (12.5 MHz if it qualifies, else 9.375 MHz). Applied: 9.375 MHz.
- **Why:** 25 MHz leaves 0 ns setup margin, and the frame rate at 250 SPS needs < 1 MHz.
- **Cost if wrong:** nothing.
- **Superseded by:** —

### R32 — `scale_drdy` edges pair with indices from the record alone
- **Decided:** (a) index 0 of a session is the first edge of that session's ch1 run, never an edge
  of the previous run; (b) ch1 stops as close to the closing tick as the platform allows, without
  policy in `target/`; (c) remaining stray edges are bounded and lie outside the indexed span, and
  the note states the offline pairing rule. Reconfiguration races must not put wrong-rate edges on
  the recorder line.
- **Why:** the review's Important finding: a stray `ADC_DRDY` edge at close reached the recorder
  unindexed, and a close and open within one pass shifted the indices.
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** —

### R33 — `ADC_SYNC_RST_N` is pulled down
- **Decided:** a 10 kΩ pull-down on the carrier (not merely no pull-up); and tell wl-xcon to log
  each `Session(open)` send instant (CLOCK_MONOTONIC) for the note §7 pairing rule.
- **Why:** a resetting or unflashed MCU then holds the ADS131M02 in reset, so nothing free-runs at
  4 kSPS onto `scale_drdy`.
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** —

---

## Tasks 9–12: the schematic

### R34 — VBUS sense gates the D+ pull-up
- **Decided:** `VBUS_HOST` → divider (≤ 3.3 V at 5.25 V, ≥ VIH at 4.4 V, high impedance) → MCU
  GPIO25; firmware gates the D+ pull-up on it.
- **Why:** a self-powered USB device with no VBUS sense back-drives an unpowered host through its
  D+ pull-up (USB 2.0 §7.1.5.1), and TinyUSB forces VBUS detect.
- **Cost if wrong:** two resistors and one pin.
- **Superseded by:** —

### R35 — Task 10 models wl-juicer's final BNC topology from its message
- **Decided:** Task 10 models wl-juicer's final topology (rank GB, shell returns, TVS, 5 ms LOW)
  as wl-juicer-c1 described it on 2026-12-06; values cited to the message are marked "pending
  wl-juicer commit" and re-checked before the final review.
- **Why:** wl-juicer's committed generator (b59ee19) still showed (Y,E).
- **Cost if wrong:** SPICE and note numbers rerun.
- **Superseded by:** **R36** (Step 9f committed at efd5a27).

### R36 — wl-juicer's floor ≥ 4.7 kΩ; Step 9f is committed
- **Decided:** the witness pull-up floor is ≥ 4.7 kΩ (wl-juicer R-L64 at efd5a27; VCE(sat) at
  66 °C); our 10 kΩ is unaffected. Step 9f is committed at efd5a27 (local, unpushed)
  (since pushed: wl-juicer-build 134ff0a), so the "pending" items can cite it.
- **Why:** wl-juicer's commit.
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** wl-juicer's R-L65 and **R-L71**: the floor is 10 kΩ nominal with ±1 %
  allowed (a7c1132; counterpart note r2, B8 closed).

### R37 — The dose requirement is wl-juicer's ≤ 0.5 mA row
- **Decided:** the dose-drive requirement is wl-juicer §12 "switches at ≤ 0.5 mA"; our test
  asserts the datasheet-bounded worst case (TLP291 VF max, 1 % resistors, the 74AHCT VOH row at
  its VCC, the +5V minimum cited or stated as an assumption with a bench row) > 0.5 mA with its
  margin; 0.68 mA is relabelled the nominal-VF figure everywhere. Tell wl-juicer to correct §4.1.
- **Why:** R25's 0.68 mA was derived with nominal VF, and wl-juicer quoted it as our guarantee.
- **Cost if wrong:** wl-juicer's CTR need ~8 % instead of 7.4 %, still far under GB's 30 %.
- **Superseded by:** — (Result: 0.613 mA bounded, 23 % over 0.5 mA. wl-juicer's §4.1 now quotes it.)

### R38 — The witness floor, ageing and the released HIGH
- **Decided:** (a) the fitted pull-up must clear max(our derived floor, wl-juicer's 4.7 kΩ);
  (b) the design ageing case is × 0.25, with × 0.5 reported beside it; tests at 4.7 kΩ are
  informational about wl-juicer's floor; (c) the released HIGH must hold at 66 °C with the
  leakages at temperature (TLP291 ICEO, Nexperia BAT54 from its own datasheet).
- **Why:** a missed witness edge hides a dose; (b) there was no primary source for × 0.5.
- **Cost if wrong:** one more SPICE corner.
- **Since:** (a) wl-juicer's floor is now 10 kΩ nominal ±1 % (R-L71), not 4.7 kΩ, and binds,
  not ours (8.24 kΩ); the rule max(ours, theirs) stands. (b) Toshiba's AKX00788 gives a generic Dt = 0.5 over ten years, so × 0.25 is our own
  extra conservatism (counterpart note r2).

### R39 — The released HIGH is designed on scaled guaranteed rows
- **Decided:** the released-HIGH design case uses the guaranteed leakage rows scaled to 66 °C
  along the vendors' own reference curves (Toshiba p.6, Nexperia Fig 2 × 1.25); the unscaled
  85 °C stack with the × 0.25 ageing is reported, not designed to. A per-board commissioning row
  measures the witness LOW and released HIGH at our pin.
- **Why:** that stack combines two worst cases that have no source at this temperature, and a
  lost released HIGH is not silent: unwitnessed doses hit the R12 cap and stop dosing, and the
  recorder log shows Acks without witnesses.
- **Cost if wrong:** commissioning finds a board whose released HIGH is under VT+; the fallback
  is a receiver with a lower guaranteed VIH (e.g. a non-Schmitt LVC, VIH 2.0 V) at Task 13.
- **Since:** counterpart note r2 takes the budget at R34's +1 % end (43.5 µA, not 44 µA), and
  wl-juicer promises ≤ 43 µA at 66 °C, measured on every board (its R-L71). **R71** makes R34
  0.1 % (budget 44.00 µA) and moves the decision to wl-juicer's per-board figures, before or at
  bring-up. **R72**: no verified fallback receiver exists yet (the SN74LVC1G34 R71 named is
  unusable on this line; the SN74AUP1G17 is the candidate to evaluate).

### R40 — The photodiode must be immune to the lick edge (carrier-side means)
- **Decided:** prove immunity in SPICE with the core-to-core capacitance of a cited M12 cable at
  the longest run, plus a bench row (100 lick toggles, patch dark and white, 0 `PD_COMP` edges);
  carrier-side means only (pin assignment, larger Cf within budget, a slew limit on LICK); if none
  works, report and stop.
- **Why:** a false `PD_COMP` edge corrupts the display-timing record silently.
- **Cost if wrong:** a front-module PCB.
- **Superseded by:** **R44**, in its allowed means only (the photodiode leaves the shared cable).
  The immunity requirement and the 100-toggle bench row stand.

### R41 — The front-module +5V is fused
- **Decided:** a resettable fuse (MF-MSMF family) on the front module's +5V, sized to its own
  load, cited; hold ≥ 2× load, trip ≤ the M12's 2 A.
- **Why:** a cable short on a moving cart must not collapse the Pi's 5 V mid-session.
- **Cost if wrong:** one part.
- **Superseded by:** —

### R42 — ch1's fault claim states the range actually protected
- **Decided:** rewrite ch1's fault claim to the range actually protected (SBAS853A §6.1, §8.3.1,
  with ÷4.98 and the 100 Ω), name the intended source (wl-juicer's mass module, ±5 V), declare
  sustained faults beyond it out of scope, and put a bidirectional TVS on the panel BNC (or show
  the divider alone suffices).
- **Why:** the review's Important finding: the claimed fault range was false, and ESD on the panel
  BNC was unaddressed.
- **Cost if wrong:** one part.
- **Superseded by:** —

### R43 — The photodiode's fixed delay is accepted; cable ≤ 2 m
- **Decided:** the photodiode adds a fixed 0.51–0.77 ms delay, measured at commissioning and
  corrected offline; the front-module cable run is ≤ 2 m.
- **Why:** the spec gives no numeric photodiode budget and the delay is constant per kiosk; 3 m
  leaves 18 mV.
- **Cost if wrong:** a longer cable needs a shorter one, or the front-module TIA.
- **Superseded by:** **R44** (the delay and the 2 m limit lapse unless re-derived).

### R44 — The photodiode gets its own shielded cable
- **Decided** (supersedes R40's allowed means and R43): `PD_K`/`PD_BIAS` get their own
  individually shielded cable and panel connector (shield to carrier GND at the carrier end);
  LICK and FM_5V stay on the M12. Cf returns to the smallest value stable with the datasheet's
  Ro 150 Ω and the cable's capacitance, with a phase-margin check; a lick-coupling case stays.
- **Why:** R40's carrier-side means trade coupling immunity against TIA stability and leave mV
  margins; removing the aggressor from the cable removes the trade.
- **Cost if wrong:** one panel connector and one cable.
- **Superseded by:** —

### R45 — Cf = 22 pF; the 8-pole M12 stays
- **Decided:** Cf 22 pF accepted; the 8-pole M12 is kept with spare pins.
- **Why:** R44's "smallest stable" meant smallest meeting both PM ≥ 45° and the lick-coupling
  margin (6.8 pF leaves 34 mV); the M12 is a stock part with room for later sensors.
- **Cost if wrong:** none material.
- **Superseded by:** —

### R46 — ESD on every panel conductor, in the schematic
- **Decided:** every conductor that leaves the carrier on a panel connector, and USB D+/D−, get
  ESD protection in the schematic before layout, each part cited and sized so the SPICE claims
  still hold (re-run).
- **Why:** panel connectors on a cart in an animal room will see discharges, and layout cannot
  fix a missing part.
- **Cost if wrong:** ~6 parts.
- **Since:** R51 changes LICK_RAW's part.

### R47 — The recorder's HAT EEPROM probe and I²C stay off
- **Decided:** no circuit change. The recorder runs `force_eeprom_read=0` with a bootloader
  ≥ 2025-08-20, keeps `dtparam=i2c_arm`/`i2c_vc` off, and enables no pull-up on GPIO16. A bench
  row checks header pins 27/28 across a warm reboot with the MCU holding 0x0003.
- **Why:** RP1 driving I²C low against the MCU's push-pull through 33 Ω is 15–30 mA per line,
  outside both documents.
- **Cost if wrong:** a firmware rule returning data lines to 0 after each strobe (deferred; needs
  wl-xsync's strobe contract).
- **Since:** R54 adds the GPIO16 pull-down; under R65 the recorder is a CM5, whose datasheet
  §2.6.2 also requires `force_eeprom_read=0`.

### R48 — `carrier.net` is committed normalised
- **Decided:** no date, the source path relative to the repository; the tool line is kept and the
  freshness test compares it deliberately.
- **Why:** the repository must not carry a local absolute path.
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** —

### R49 — 1 kΩ before the OPA376's IN−
- **Decided:** 1 kΩ 0603 in series between the J9/ESD321 node and OPA376 IN− (Rf/Cf on the IN− side).
- **Why:** without it the residual strike current into IN− is ~0.6–1.5 A against a 10 mA absolute
  maximum; with it, ~2.8–5 mA, and the phase margin improves.
- **Cost if wrong:** one resistor; rerun the photodiode SPICE tests.
- **Superseded by:** —

### R50 — A spark gap for the floating camera input
- **Decided:** a PCB spark gap from `CAM_IN_N` and `CAM_IN_P` to carrier GND (~0.2 mm, 1–2 kV) at
  layout; until then `review.md` records it as a Task 13 requirement.
- **Why:** 8 kV common-mode across ~1–4 pF leaves ~7.8 kV on a 6 kV VTR barrier with an undefined
  breakdown point, landing on U12 and the Pi GPIO.
- **Cost if wrong:** a layout feature.
- **Superseded by:** — (R59 gives the footprint its necks.)

### R51 — LICK_RAW's clamp is the T08LC
- **Decided:** LICK_RAW's clamp is the 8 V-standoff bidirectional T08LC, as on FM_5V, not the
  ESD321; check that the lick front end tolerates 5 V and rerun the affected tests.
- **Why:** LICK_RAW shares the M12 with FM_5V, and a pin-3/pin-5 short would hold the ESD321
  (VBRF 4.5 V min) in breakdown at up to ~0.7 W through the polyfuse.
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** —

### R52 — LICK_RAW's series resistor is 1 kΩ
- **Decided:** 100 Ω → 1 kΩ before the BAT54S.
- **Why:** an FM_5V↔LICK_RAW short then back-feeds ≤ ~1.4 mA into +3V3 (the AP2112K cannot sink,
  and no +3V3 minimum load is cited); the lick edge is unaffected (1 kΩ × pF). As built: ≤ 2.2 mA,
  edge 28 ns.
- **Cost if wrong:** a value change.
- **Superseded by:** —

---

## Tasks 13–14: placement, order, bench

### R53 — PCBWay, 5 boards, 1 assembled (the user's standing rule)
- **Decided:** fab is PCBWay, 5 boards with 1 assembled. Task 13 uses the BOM tooling then
  PCBWay's, not JLCPCB's; the BOM carries MPNs for PCBWay assembly; the order itself stays [human].
- **Why:** the user's standing rule for PCB fab orders ("use PCBWay and order 5 boards with 1
  assembled, the current lab standard") overrides the plan's "JLCPCB … 5 boards, assembled".
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** —

### R54 — The recorder pulls GPIO16 down
- **Decided:** the kiosk recorder's `config.txt` adds `gpio=16=ip,pd`, with a bring-up check
  `pinctrl get 16`; cite wl-sync `deploy/README.md:551` for the HAT probe. It goes in
  `firmware/README.md`'s recorder block.
- **Why:** wl-sync sets no pad bias on GPIO 0–16 (`backend.py:1343`, AS_IS; PIO, PADS_BANK0
  untouched).
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** —

### R55 — The carrier may cover the MIPI connectors; NVMe under the Pi
- **Decided:** the carrier covering the Pi 5's MIPI connectors is accepted; the kiosk recorder's
  storage is an NVMe SSD on a bottom-mounted M.2 base under the Pi, an off-board order item, with
  the stack-up in `floorplan.md`.
- **Why:** wl-sync uses no MIPI on any board, and its design puts the record on NVMe.
- **Cost if wrong:** the stack height and standoffs change.
- **Superseded by:** **R65** (CM5 on the CM5 IO Board, NVMe in its M.2 slot; PIM699 off the order).

### R56 — C23 is two 0.47 µF C0G in parallel
- **Decided:** C23 = two Murata GRM31C5C1E474JE01L (0.47 µF C0G 25 V 1206) in parallel, 0.94 µF;
  keep 2 × 1 kΩ; corner ≈ 80 Hz; CDIF/CCM 9.4 accepted. Reject 0.47 µF + 2 kΩ.
- **Why:** the "no 1 µF C0G" blocker was false; the 0.47 µF part is in stock; SBAS501D §9.2.1.2
  asks for filter resistors "below 1kΩ".
- **Cost if wrong:** one extra 1206.
- **Superseded by:** —

### R57 — The PGA2350 stands on 64 header pins
- **Decided:** the PGA2350 mounts on 64 × 2.54 mm male header pins soldered to the module and the
  carrier; the pins are in the order file and PCBWay's assembly notes state the method; B5's drill
  is tied to the pin's datasheet; the "flush" claim is removed; the stack height includes the
  module's underside parts.
- **Why:** the review's Important finding: the module has parts on its underside, so it cannot
  sit flush, and the pins were in no BOM.
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** —

### R58 — J3 is Samtec HTSW
- **Decided:** J3 changes to Samtec HTSW-103-07-G-S.
- **Why:** TSW-103-07-G-S is "Lead Wave Only", and PCBWay assembles lead-free.
- **Cost if wrong:** none.
- **Superseded by:** —

### R59 — The spark gap carries its own necks
- **Decided:** the spark-gap footprint carries its own copper necks (≥ 2.5 mm from the opposite
  pad, inside the footprint) so outside tracks attach beyond the barrier; the DRU relaxes only
  within one gap; a test adds trial stub tracks to a scratch board and expects 0 DRC errors.
- **Why:** the camera_spark_gap rule was too narrow: any track to a gap pad violated the 2.5 mm
  barrier against the other pad (trial stubs: 0.825 mm).
- **Cost if wrong:** a footprint change.
- **Superseded by:** —

### R60 — Storage, provisional (for the user)
- **Decided (provisional):** keep the PIM699 NVMe base rigidly fixed under the Pi with its flex,
  boot from NVMe, no SD in the boot or log path; the alternative is a secured USB SSD. The user
  decides before ordering.
- **Why:** wl-sync's design keeps SD out of the boot and log paths and has no header-mounted
  storage HAT; the flex is a failure mode its rig designed out with CM5 + IO Board, which does not
  transfer to a Pi 5; USB SSD against a retained flex on a Pi 5 cart was not settled.
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** **R65** (the user's decision).

### R61 — Task 14 fix round scope
- **Decided:** fix all five Important findings and minors 6–10 in round 1; minor 11 marks the
  pyserial citation "[unverified here]" rather than installing pyserial.
- **Why:** (no reason recorded)
- **Cost if wrong:** none.
- **Superseded by:** —

---

## Final review

### R62 — Restart recovery (interface note r4)
- **Decided:** interface note r4 (no change to the wire bytes, same commit discipline): the host
  sends `Session(open=False)` after HelloAck, before its first open, on a newly opened port; the
  note states that a reopened port can find the bridge armed with a previous process's pulses
  running. Announce r4's sha, not r3's, to wl-xcon once.
- **Why:** the final review's Important finding: a reopened port found the session open, so
  `Session(open)` Nacked `BAD_ARG` and the host faulted; a restart within 1 s inherited an armed
  session and queue.
- **Cost if wrong:** one more pin update for wl-xcon.
- **Superseded by:** —

### R63 — Track wl-juicer's raised floor as blocker B8
- **Decided:** a procurement blocker B8 and a `wl.yaml` next line for wl-juicer's R-L65 (floor
  ≥ 10 kΩ, then on its local step9h only) (since pushed: wl-juicer-build 134ff0a); no part
  change until it is on `wl-juicer-build`.
- **Why:** our R34 (10 kΩ 1 %) can be 9.9 kΩ, under that floor read literally.
- **Cost if wrong:** none now.
- **Superseded by:** **closed** at counterpart note r2: wl-juicer's R-L71 (Step 9i, a7c1132, local
  and not yet pushed) (since pushed: wl-juicer-build 134ff0a) sets the floor at 10 kΩ nominal
  with ±1 % allowed, which R34 meets.

### R64 — Final review minors
- **Decided:** fix minors 1, 3, 4, 5 and 6 in the fix wave; defer minor 2 (a refused code word is
  invisible to the host) to protocol v2, recorded in the note's v2 list and known gaps.
- **Why:** (no reason recorded)
- **Cost if wrong:** the host learns of a refusal only from the recorder.
- **Superseded by:** R113, for minor 2.

---

## The CM5 change

### R65 — The recorder is a CM5 on the CM5 IO Board (the user's decision)
- **Decided:** the recorder is a CM5 (with eMMC, or Lite with NVMe boot as wl-sync's rig) on the
  official CM5 IO Board, the NVMe in its onboard M.2; the carrier keeps its J1 and hole geometry.
  Before routing: relocate or replace the H5 BNC-row support so it needs no IO Board hole, and add
  an IO Board keep-out on the carrier's top extension (including IO H7 against J12). The recorder
  config adds the J6 jumpers open, `camera_auto_detect=0`, `display_auto_detect=0` and a CR2032.
  PIM699 and its SSD leave the order. Work on branch `kiosk-cm5`.
- **Why:** the user's decision, after asking "can it use the CM5 with the expansion board which
  includes an m.2 slot?". The research behind it: the IO Board's J8 and HAT holes match the
  carrier's J1 and holes, with the same pinout; its M.2 slot removes the PCIe flex; NVMe boot is
  proven on wl-sync's rig.
- **Cost if wrong:** (no cost recorded)
- **Superseded by:** — (it supersedes R55 and R60.)
- **With it, the user's second decision:** the CM5 uses the **passive CM5 Cooler**, with a bench
  heat-soak check.

### R66 — A compression support at the BNC row's right end
- **Decided:** reserve a part-free, copper-free spot of Ø ≥ 5 mm (with an NPTH) at the BNC row's
  right end, where the IO Board below is also clear, for a compression-only nylon support bearing
  on the IO Board; bring-up step 2.7 gets a number (≤ 0.2 mm corner deflection under a hand mating
  push).
- **Why:** the review's Important finding: the BNC row's right end was a true cantilever (J8
  ~18.6 mm outside the support line), and the fallback was unbuildable.
- **Cost if wrong:** nudging R36/D5 before routing.
- **Since:** R69 and R70 add shims.

### R67 — H5 is nylon; J12 clears it
- **Decided:** the H5 standoff is nylon (an order line), and J12 moves so its GND pad (not its
  drill) clears a 5.5 mm hex plus washer by ≥ 1.5 mm; the test measures from the pad radius.
- **Why:** the review found J12's GND pad 0.87 mm from a 5 mm hex at H5 (the test had measured
  from the drill).
- **Cost if wrong:** a small move before routing.
- **Superseded by:** —

### R68 — H5 is clamped by the floor standoff's stud
- **Decided:** at IO H7 the floor standoff is an M2.5 male-female nylon whose male thread passes up
  through IO H7 into H5's female-female nylon standoff, clamping the IO Board between them, with
  no screw head.
- **Why:** the re-review found H5's screw from below collides with the back box's floor standoff
  at IO H7.
- **Cost if wrong:** one standoff type in the order.
- **Superseded by:** — (R70 fixes the top screw's length.)

### R69 — Shims for the support
- **Decided:** add nylon M2.5 shim washers (≈ 0.25 and 0.5 mm, cited) for the R66 support;
  bring-up 2.7 shims until a 0.05 mm feeler just fails to pass, with no preload lifting the
  carrier off its HAT standoffs, then the ≤ 0.2 mm deflection test.
- **Why:** the support may not touch (16.0 mm against ~16.1 mm), with no remedy.
- **Cost if wrong:** a few washers.
- **Superseded by:** **R70** for the fine step (no ~0.25 mm nylon washer was found; the 0.51 mm
  MFW020A stays as the coarse step).

### R70 — A polyimide fine shim; a 5 mm top screw
- **Decided:** the R66 support's fine shim is cited polyimide film or tape cut to a ring (Ø 2.7 mm
  hole, ≤ 6 mm outside), stacked to fit; MFW020A stays as the coarse step. H5's top screw becomes
  M2.5 × 5 mm nylon, so stud and screw cannot meet in a 16 mm female-female body whatever its
  thread depth.
- **Why:** the re-review found R69 weak (a 0.51 mm shim overshoots a ~0.1 mm gap) and R68's
  thread depth unread.
- **Cost if wrong:** a roll of film and a screw length.
- **Superseded by:** —

---

## Counterpart note r2 review

### R71 — R34 becomes 0.1 %; 43 µA is a hard ceiling; the fallback receiver is named
- **Decided** (by the controller, on the counterpart note r2 review): R34, the witness pull-up,
  becomes 10 kΩ 0.1 % (a cited, orderable 0603 part: YAGEO RT0603BRB0710KL), so its +0.1 % end
  is 10.01 kΩ and its −0.1 % end, 9.99 kΩ, still meets wl-juicer's R-L71 floor. The margin under
  wl-juicer's 43 µA promise (about 0.95 µA, about 9.5 mV) is stated in r2 and part-selection
  §15.4, with why it is tight: VT+ 2.74 V is the 4.5 V row's bound, and the hot case rests on
  wl-juicer's per-board measurement because bench row 11 runs at lab ambient. r2 asks wl-juicer
  for each board's raw supply and J5 readings and its meter's model and resolution (1 mV or
  better). A footprint-compatible receiver with a lower guaranteed V_IH is named as a BOM-only
  fallback (SN74LVC1G34, checked against its datasheet), with its no-hysteresis trade-off
  recorded. The decision point is "on wl-juicer's per-board figures, before or at bring-up".
- **Why:** the r2 review's Important finding: at the 1 % part's 10.1 kΩ the promise cleared
  VT+ by 5 mV, a margin stated without its context. A 0.1 % part doubles the headroom (the
  ledger: "to ~0.94 µA (~9 mV)"; 0.95 µA and 9.5 mV as computed in §15.4).
- **Cost if wrong:** a 0.1 % resistor.
- **Superseded by:** **R72**, in its fallback item only (the SN74LVC1G34 is withdrawn). The
  0.1 % R34, the stated margin, the raw-readings ask and the decision point stand.

### R72 — No verified fallback receiver yet; the SN74AUP1G17 is the candidate
- **Decided** (by the controller, on the fix-round-1 re-review): the docs say **no verified
  fallback receiver exists yet**. The SN74LVC1G34 is unusable on this line: SCES519O's 10 ns/V
  input edge limit against U9's release of about 150 µs (our reading of TLP291 p.7); its budget
  figures are dropped. The SN74LVC1G14 (SCES218AA) gives no guaranteed gain at 3.3 V (VT+ max
  1.87 V at 3 V, 2.74 V at 4.5 V, the 1G17's shape) and inverts. The candidate to evaluate is
  the SN74AUP1G17 (SCES579J): non-inverting Schmitt, the same DBV pinout, VT+ 1.88–2.29 V at
  VCC 3 V, VCC max 3.6 V. What SCES579J says is filled in (II ≤ 0.5 µA; ±4 mA at 3 V); its VT+
  at 3.3 V (no row), its input-edge requirement and its drive into `WITNESS`'s loads are open.
  The decision point stays: on wl-juicer's per-board figures, before or at bring-up.
- **Why:** the re-review found that fix round 1's own finding (the 10 ns/V limit) disqualifies
  the LVC1G34, yet the documents still presented it as the named fallback with a budget.
- **Cost if wrong:** none now (no part is fitted or ordered on this ruling).
- **Superseded by:** —

---

## Other recorded decisions

### Task 2: an unknown `board_rev` runs
- **Decided** (controller's ruling on Task 2's review, round 0, item 4; unnumbered in the ledger):
  an unknown `board_rev` runs; the host logs the raw codes and does not convert them.
- **Why:** the review found the note contradicted itself (refuse versus run). (no further reason
  recorded)
- **Cost if wrong:** (no cost recorded)

### R73 — The kiosk camera's view of the spout says who drank each dose
- **Decided** (by the user, 2026-12-07, in the question dialog): the per-dose "who drank it"
  answer that wl-xcon's design §5.5 leaves to this repository comes from the kiosk camera's
  view of the spout. Not chosen: the lick sensor with face ID (recommended: no new hardware); a
  separate spout camera; deciding after bench data.
- **Why:** (the user's choice; no reason given). It also keeps a frame of every dose's drinking,
  which wl.works' queued disputed-reward brainstorm would need (`xcon`, 2026-12-07).
- **Cost if wrong** (as stated in the option): it constrains camera placement and the face-ID
  field of view, and the drinking judgement has to be built and validated. If one camera
  cannot frame face and spout together (Phase 2 mock-up), this returns to the user.

---

## Carrier routing

### R74 — Four SPI nets may cross the code bus on In2
- **Decided** (by the controller, 2026-12-08; the user was asked in the question dialog and
  answered "What is best?"): ADC_SCLK, ADC_MOSI, LC_DRDY and ADC_MISO's leg from U1's I10 may
  run on In2, only to cross the code bus to U14, directly under unbroken In1. Their cuts stay
  off the +12V and +3V3 current paths and leave no In2 island. No other net may use In2, and
  none may use In1. A test pins the net list.
- **Why:** the code bus fans across the board's whole width on both outer layers between U14
  and U13/U1. Moving U14, Freerouting, the grid router and KiCadRoutingTools all left those
  nets open.
- **Cost if wrong:** small cuts in the +3V3 pour; noise on the load cell's SPI lines.
- **Superseded by:** **R74a**, which adds the length cap and its conditions.
  - **ADC_MOSI's U13-to-U14 leg** (Task 7 fix round 1): this leg is special F.Cu copper beside
    ADC_MISO's leg, which is routed the same way (K11, R31). Unlike MISO's, it is left in the
    DSN, so Freerouting may join U1's G9 to it anywhere. ADC_MOSI may then use In2 only on the
    G9 leg. Why: U13.16 sits between the ADC_CLK and ADC_MISO special tracks, and its only way
    out runs under U13's body. Five of eight Freerouting seeds left ADC_MOSI open, and wl-pcbr
    found it hard-blocked.

### R74a — An In2 run may be up to 30 mm, under three conditions
- **Decided** (by the controller, 2026-12-08): 30 mm replaces the router's own 20 mm limit, and
  holds only while the judge finds (1) no In2 island, (2) no In2 cut across the +12V or +3V3
  feeds, and (3) unbroken In1 above every run. A run's own via holes (0.5 mm radius) are
  exempt from (3), because In1 must clear the via.
- **Why:** R74 asked for small plane cuts, not a length. The 20 mm limit had refused complete
  routes of 24.82 and 26.69 mm.
- **Cost if wrong:** longer cuts in the +3V3 pour.
- **ADC_SCLK's In2 exit** (the final whole-branch review; the controller's ruling: a real
  fault, fixed in the copper, with the measure and its zero threshold unchanged). wl-pcbr's
  finish took ADC_SCLK down In2 for 7.043 mm, into its via at (120.0, 88.05) up x = 119.95.
  That via stands 0.84 mm from X1.1's +3V3 fanout via at (120.612, 88.625). In1 is not
  filled in the cusp between their two antipads, and the run's right edge clipped it by
  0.000361 mm^2, failing condition 3. `pcbr_finish.IN2_EXITS` now redraws the run's last
  two legs 0.15 mm left, through (119.8, 91.05) and (119.8, 88.25), rejoining x = 119.95 by
  y 88.1 inside the window. It keeps the same ends and the same length, and no other copper
  moves. The judge finds In1 whole over it. It is the same repair as ADC_MOSI's exit beside
  CODE6's via on the first board.
- **Superseded by:** **R74b**, in how condition 2 is measured.

### R74b — Condition 2 is measured by the width of the feed, not its length
- **Decided** (by the controller, 2026-12-12), **after the first complete board failed the old
  measure:** every +3V3 and +12V via and drilled pad on the In2 pours is reached from its
  source through copper at least 0.5 mm wide (the `power_width` floor), and no feed grows by
  more than 10 mm. The board without the runs must pass the same test.
- **Why:** the old test allowed a feed path to grow by 0.36 mm, and the first complete board
  grew one by 5.03 mm (R52, 11 %). Length does not show a cut: all 37 +3V3 items were still
  reached, and the longer feeds serve two 4.7 kΩ pull-ups and two bypass capacitors. The final
  board would also fail the old test (worst 5.81 mm, to C15).
- **Cost if wrong:** slightly more supply impedance at U13's bypass capacitors.
- **Superseded by:** —

### R75 — The USB power-sense divider moves to J2, with a clamp
- **Decided** (by the user, 2026-12-08, in the question dialog: "Both"): R21 moves beside J2
  and a clamp (D14) is added on VBUS_HOST there. UC-002 in `hardware/carrier/review.md`
  records it.
- **Why:** VBUS_HOST had run 130.8 mm across the board to R21, so a strike on the USB
  connector's power pins would have crossed most of the board before meeting 47 kΩ.
- **Cost if wrong:** one clamp per board.
- **Superseded by:** —

### R76 — SMA jacks on the board, BNC on the box
- **Decided** (by the user, 2026-12-12, in the question dialog: "SMA inside, BNC outside"): the
  four BNC jacks on the carrier (J12, J6, J7, J8) become vertical SMA jacks on the same centres.
  Four short cables, SMA male to a BNC female bulkhead, take them to the back box's wall, where
  people plug in. The bulkheads' shells are insulated from the panel.
- **Why:** the jacks stand 12.6 mm apart and a BNC plug is about 14.5 mm across, so neighbouring
  plugs could not both mate. The floorplan had checked only the courtyards. The shells must be
  insulated because they are the board's DGND, and the back box, which has mains in it, may be
  earthed metal: a joined shell would be a ground loop, or a path for a mains fault.
- **Not chosen:** staggering the BNCs; two BNCs on the board plus soldered pigtails. The user
  also asked whether SMA should replace BNC across the lab. The advice was no: BNC stays for
  anything people plug in, and SMA is used only inside tight boxes.
- **Parts** (the controller, 2026-12-13): first choice is an insulated BNC feedthrough in the panel,
  Neutrik NBB75FI, with a stock BNC-plug-to-SMA-plug RG-316 cable, Cinch 415-0028-012. The one-piece
  Pasternack PE3W01634-12 is the alternative. Nothing is bought until the box's depth and panel
  thickness are known.
- **Cost if wrong:** four feedthroughs and four cables a kiosk (about $163; $279 with the
  Pasternack), and two more joints in each line (one with the Pasternack).
- **Superseded by:** R77 for J6 and J7 (dose and witness). J8 (barcode) and J12 (mass) are
  unchanged.

## wl-juicer's fibre

### R77 — The juicer's links are fibre, with the fibre parts on the carrier
- **Decided** (by the user, 2026-12-19, in the question dialog: "Fibre on the carrier"): the
  carrier carries the fibre parts for wl-juicer's three links. That is an HFBR-1414TZ for the
  reward command, an HFBR-2412TZ for the witness, and the status receiver. J6 and J7 come off. The
  board is re-routed and re-reviewed before it is ordered.
- **Why:** wl-juicer went fibre-only on 2026-12-14 (its Step 9o; the user's decision in that
  session), with no electrical variant. Its contract is `docs/fiber-interface-draft.md` at
  wl-juicer `9e935a2`. The user chose one board over a separate fibre board at the box wall.
- **Not chosen:** option A of `docs/fiber-options.md`, a fibre board at the wall with the carrier
  unchanged, which this repository had recommended.
- **What it requires** (from the contract):
  - the witness receiver's pull-up must meet its §2.2 rule at our Schmitt input (680 Ω 1 % to
    3.3 V for a V_IH of 2.74 V), replacing R34's 10 kΩ, so rulings R36, R71 and R72, which rest on
    wl-juicer's old opto, are reopened;
  - the reward LED stays dark through our power edges;
  - the threaded ST ports reach the back box's wall, with the wall + nut ≤ 5.1 mm;
  - the status line needs a home.
- **Cost if wrong:** a second routing and review of the carrier, and the box built around the
  carrier's port edge.
- **Superseded by:** —

### R78 — Protocol 2 accepts a dose only while wl-juicer is ready; late or unwitnessed doses are recorded, not prevented
- **Decided** (by the user, 2026-12-19, in the question dialog: "Strict" and "Accept and mark"):
  under protocol 2 the bridge accepts a `Dose` only while the witness has been lit for more than
  60 ms (`docs/superpowers/specs/2026-12-16-protocol-2-witness-pacing-design.md` §4.2, strict).
  Doses still owed at a fault are recorded by wl-xcon as unwitnessed, delivered or not; doses
  witnessed after a disarm are recorded as late. No staff power cycle is required (§4.4 (a)).
- **Why:** each reward is one `Dose(k)` (wl-xcon), so strict refuses only a reward earned while
  the last is being delivered, and then visibly. It bounds what a fault can leave in wl-juicer's
  queue to the last reward's `k`.
- **Not chosen:** lenient acceptance, up to 15 owed; a staff power cycle of wl-juicer after any
  fault or disarm with doses owed.
- **Cost if wrong:** refused rewards during delivery; up to one reward's doses arriving late or
  unwitnessed after a fault.
- **Since:** as first built, strict acceptance did not deliver the bound in **Why**: the line
  reads lit for more than 60 ms with doses owed, during a stalled start and in the configuration
  frame's lit terminator, and the bridge accepted a `Dose` then (the final review's C-1).
- **Superseded by:** R106 (the premise made true: a `Dose` is accepted only with nothing owed or
  queued). Since protocol 4
  by R115 to R118: one reward at a time stands, and a missing dose is never given later.

### R79 — wl-juicer's status reaches the kiosk PC through its own USB-serial chip on the carrier
- **Decided** (by the user, 2026-12-19, in the question dialog: "Own USB chip"): the status fibre
  ends at an HFBR-2412TZ on the carrier, feeding a Microchip MCP2221A USB-serial bridge with its
  own USB-C receptacle to the kiosk PC. wl-xcon reads it as a serial port, as at the rig.
- **Why:** it needs no firmware, so wl-juicer's status keeps flowing if the bridge firmware
  crashes. It is the part wl-sync's rig board uses for the same line (wl-juicer's fibre draft
  §11, at `9e935a2`).
- **Not chosen:** the RP2350 passing the status through as a second CDC interface on the bridge's
  USB.
- **Cost if wrong:** one more USB-C, chip and cable.
- **Superseded by:** —

### R80 — The protocol 2 design is approved; the generators follow wl-pcbr
- **Decided** (by the user, 2026-12-19, in the question dialog):
  - `docs/superpowers/specs/2026-12-16-protocol-2-witness-pacing-design.md` is approved ("Approve"),
    with R78's choices.
  - `hardware/gen/kicad_sch.py` and `kicad_pcb.py` become copies of wl-pcbr's files, with wl-pcbr
    recorded as their origin and the library folder set by our scripts ("Copy wl-pcbr's files").
    Generated files stay byte-identical. wl-pcbr is not imported, because `route_carrier.py` runs
    under KiCad's own Python.
- **Not chosen:** importing wl-pcbr; leaving the copies pointing at wl-sync.
- **Superseded by:** —

### R81 — The reward LED's gate pull-down is 47 kΩ: the existing R32, re-netted
- **Decided** (by the controller, 2026-12-19, in the carrier-fibre plan's Task 1): the gate of the
  reward transmitter's AO3400A is held down by **47 kΩ to GND**. It is the existing R32, re-netted
  from `DOSE_BNC` to `DOSE_5V` (the gate node), keeping its reference and its value. The design's
  §2.1, which said 100 kΩ, is corrected to match.
- **Why:** the contract (`fiber-interface-draft.md` §2.1) asks for "≤ 100 kΩ". Our gate node also
  carries the `RWD_CMD` tap into the SN74LVC1G17 (II up to 5 µA), the buffer's Hi-Z leakage
  (IOZ 2.5 µA) and the FET's IGSS (0.1 µA): 7.6 µA. Into 100 kΩ that is 0.76 V, above the
  AO3400A's VGS(th) minimum of 0.65 V, so the LED could turn on while the buffer is released. Into
  47 kΩ it is 0.36 V, 0.29 V under the threshold (and under the 0.40 V the test keeps) and 0.38 V
  under the tap's LVC1G17 VT− minimum of 0.89 V less the 0.15 V guard, so the tap still reads LOW.
  `tests/test_fibre_budget.py::test_gate_stays_off_with_the_buffer_released`.
- **Key:** `design.fib_gate_pulldown_kohm` (47.0). `design.dose_bnc_pulldown_kohm` stayed until the
  copper analysis that read it retired (plan Task 3), and was removed there.
- **Not chosen:** 100 kΩ; a separate extra resistor.
- **Cost if wrong:** a leaky gate lights the LED at power edges, which the receiver reads as a
  command, a dose.
- **Superseded by:** —

### R82 — `+5V_FIB` is a TPS7B8150 from `+12V`; the thermal and PTC checks hold
- **Decided** (by the controller, 2026-12-19, carrying out the owner's approval of design §2.4):
  `+5V_FIB` comes from a **TI TPS7B8150QDRVRQ1** (5.0 V, 150 mA, 40 V in, ±1.5 %, WSON-6) fed from
  the carrier's `+12V` after J4's fuse and the reverse diode, with a 10 µF input capacitor, a 10 µF
  ceramic output capacitor (stable 1–200 µF, ESR 1 mΩ–5 Ω), EN tied to IN and the thermal pad on
  GND copper. The 12 V input is taken at up to 12.6 V (`design.v12_in_max_v`, a 12 V supply plus
  5 % [call]), and an ambient of 66 °C (`design.fib_thermal_ambient_max_c`), a conservative bound: wl-juicer's
  box interior limit (`wl_juicer.interior_max_c`), above this carrier's R38(c) 40 °C. No document
  gives the kiosk 66 °C.
- **The numbers** (all computed in `tests/test_fibre_budget.py` from the TOML):
  - the LED runs 65.2 to 84.4 mA (60 mA required, 89 mA the contract's figure, 100 mA the data
    sheet's maximum);
  - the load is at most 84.4 mA + 2 × 10 mA = 104.4 mA, against the regulator's 150 mA;
  - dissipation (12.6 − 4.925) V × 104.4 mA = 0.80 W; at the DRV package's JEDEC 72.8 °C/W that is
    58 °C over ambient, so TJ = 124 °C at 66 °C ambient, under the 150 °C operating limit;
  - dropout at 12.6 V in is not an issue (7.5 V of headroom against 0.585 V);
  - the input PTC (MF-MSMF050/24X) holds 0.341 A at 66 °C (linear between its 60 °C and 85 °C
    rows); the light's 0.183 A (2.2 W at 12 V) plus 0.104 A is 0.287 A.
- **The routed copper is not the JEDEC board** (the final review, 2026-12-20). The board has no
  vias in U15's exposed pad: rule `via_clear_of_smd_pads` keeps every via 0.2 mm off an SMD pad,
  and it has no exception. The pad sits in the room's F.Cu GND pour, which reaches In1 through
  10 GND vias 1.3–2.3 mm from the pad's centre (`floorplan.md` §8). The reviewer's estimate is
  10 to 20 °C/W more than 72.8 °C/W. At the worst case (12.6 V in, the LED lit continuously,
  66 °C ambient) that is 0.80 W × 82.8 to 92.8 °C/W = 66 to 74 °C over ambient, so TJ is about
  130 to 140 °C, still under the 150 °C operating limit. It is an estimate, not a measurement:
  bench step 4a's case-rise limit (no more than 58 °C over ambient at 12 V, lit) checks it.
- **Why:** design §2.4. A 12 V-fed linear stage costs 0.8 W and no inductor or switching noise on a
  board with a 10 µV load-cell front end.
- **Limit:** the regulator's own VIN rating of 40 V covers the PTC's 24 V rating, but dissipation
  at 24 V would be 2.0 W and TJ above 150 °C at 66 °C: a 24 V supply must not be used with the
  fibre links lit (the 12 V input is the design's). If the 12 V supply could be higher, the
  fallback is a small buck, a new ruling.
- **Not chosen:** the board's `+5V` (4.5 V at the buffer, below the receivers' 4.75 V); a buck.
- **Cost if wrong:** a hot regulator at the box's ceiling, or a PTC that trips with the light on.
- **Superseded by:** —

### R83 — The regulator is a local copy of KiCad's stock symbol with IN typed passive, so +12V needs no PWR_FLAG
- **Decided** (by the controller, 2026-12-19, in the carrier-fibre plan's Task 3): the `+5V_FIB`
  regulator (R82) is placed as `wl-touchtrain:TPS7B8150DRV`, which `gen_touchtrain_lib.py`
  writes from KiCad's stock `Regulator_Linear:TPS7B8150DRV` at generation time, with its parent
  TPS7B8133DRV resolved so it stands alone. The only change is that pin 1 (IN) is typed
  `passive`, not `power_in`. Pins, names, graphics and the default footprint
  (`Package_SON:WSON-6-1EP_2x2mm_P0.65mm_EP1x1.6mm`) are KiCad's.
  `tests/test_custom_lib.py::test_tps7b8150drv_is_the_stock_symbol_but_for_in_typed_passive`
  compares the two pin by pin, and the rest of the text as well, so the copy cannot drift.
- **Why:** +12V has no on-board driver. It enters through J4, the PTC and the Schottky, all
  passive, so a `power_in` pin on it is KiCad's `power_pin_not_driven` ERC error. The usual fix,
  a PWR_FLAG, is what the house rule forbids
  (`tests/test_netlist.py::test_no_power_flags_or_power_symbols_anywhere`: rails are driven by
  real pins, and no flag may hide a missing driver). That test is not loosened.
- **Reverses:** the controller's earlier Task 3 ruling (progress ledger) that the stock symbol
  be placed as it is.
- **Not chosen:**
  - a PWR_FLAG on +12V (it narrows the house test);
  - an ERC exclusion in `carrier.kicad_pro`, or downgrading the rule (both switch the checker
    off from the file it checks: `docs/learnings.md`).
- **Cost if wrong:** none electrically. KiCad no longer checks that something drives the
  regulator's input; `test_netlist.py` pins what is on +12V instead.
- **Superseded by:** —

### R84 — The carrier grows 37 mm down; the three fibre ports go on its left edge, below J5
- **Decided** (by the owner, 2026-12-19, on the controller's question after the Task 6 placement
  reported BLOCKED: "grow the outline down, and put the three ports on the left edge below J5"):
  - **The outline** grows from 89 × 98.5 to **89 × 135.5 mm, x 76–165, y 70–205.5**. That is
    37 mm, the least whole-millimetre growth that passes the placement tests with the board's
    0.15 mm courtyard gap. The reward port's courtyard starts 0.15 mm under J5's (the generator
    reads J5's courtyard), and the status port's ends 0.18 mm above J14's and J2's. At 36 mm the
    ports would overlap J5 by 0.8 mm.
  - **The ports.** The three HFBR ports' housing faces sit on the left edge (x 76.0), noses
    to −x through the back box's wall. Top to bottom: reward Tx U16, witness Rx U17, status
    Rx U18, at y 156.03, 173.32 and 190.61. The pitch is 17.29 mm: the C&K 472706201 nut's
    14.29 mm across its corners plus 3 mm.
  - **The wall's rebate.** The faces stay on the board's edge, so the board's edge, from its top
    surface down to its solder side, meets the wall in the same plane as the housings. The contract
    (R-L96) needs each housing seated on the wall "at every tolerance corner", and the board's
    edge would otherwise bear first. So the box wall has a rebate where the board meets it: ≥
    1.8 mm high (1.61 mm board at +10 %) and ≥ 0.6 mm deep (the outline's ±0.2 mm plus the
    housing's lead float of about ±0.3 mm). The ports are soldered with their faces against a
    straight-edge fixture along the edge (`floorplan.md` §8; PCBWay's notes).
  - **The order.** The transmitter, the heaviest `+5V_FIB` load, is nearest the 12 V entry and
    the regulator. The status receiver is nearest its MCP2221A and USB-C at the bottom-left.
  - **The bottom row** (J2, J10, J11, J9) moves down 37 mm with its front ends (U8–U12), clamps
    and spark gaps. It also shifts 3–8.8 mm right to make room for **J14, the status USB-C,
    at the left of J2**: J14's pads must stay nearer the bottom edge than the left.
  - **Posts.** Each port gets an M2.5 post to the box floor within 10 mm: H8 (92.3, 149.78,
    9.69 mm) and H9 (93.0, 170.32, 8.65 mm) are new. **H6 moves** from the old bottom-left
    corner (80, 164.5), where the reward port stands, to (92.3, 194.5): the status port's post
    (8.37 mm), and J14's and J2's (9.51 and 9.63 mm).
  - **The bottom row's posts** (fix round 1). The move left J14, J2, J10, J11 and J9 15–47 mm
    from any support. Three new M2.5 posts to the box floor bring each within 10 mm: H10
    (106.5, 191.0) for J10 (6.0 mm), H11 (135.5, 187.3) for J11 (9.18 mm) and H12 (158.0, 189.5)
    for J9 (9.01 mm). J14 and J2 share H6. All are off the IO Board and clear of every
    courtyard (`test_every_bottom_row_connector_is_near_a_support`).
  - **The transmitter's loop** (fix round 1). Q4's drain faces U16's cathode (5.57 mm), and
    R60's LED pad faces the anode (5.68 mm), so the loop C30 → R60 → U16 → Q4 → GND is small.
    R32's `DOSE_5V` pad is 1.84 mm from Q4's gate.
  - **J14's CC2 Rd** (Task 7 fix round 1, the controller's ruling): R67 moves from over J2 to
    (77.9, 204.5, 180°), the board's bottom-left corner under J14's STATUS label, so that J2's
    USB label has its room above J2 (beside R66, the spot first tried, a stitch via left STATUS
    no room); R19 and R20 then sit clear of that band by themselves.
  - **The USB-C pitch** (the final whole-branch review): J14 and J2 moved apart to a
    12.86 mm pitch, with a new post H13 for J2. See **R88**.
  - **The MCP2221A's capacitors** (the final review). C33 (470 nF) moves to VUSB (pin 11), and
    VDD (pin 1) gets its own 100 nF X7R, C34 (DS20005565C s1.6, p.16: "locally bypassed with
    a high-quality ceramic capacitor"). Each has its own track of at most 5 mm to its pin
    (`test_each_mcp2221a_capacitor_has_its_own_short_track_to_its_pin`).
  - **The regulator** U15 (R82) sits at (110, 163). It has a 10 × 10 mm copper room that holds
    only it and its two 10 µF capacitors, for the GND pour and thermal vias to In1 that its
    JEDEC 72.8 °C/W assumes. It is ≥ 41 mm from the scale ADCs and their filter.
  - `hardware/carrier/floorplan.md` §8 gives the wall the box must provide: the plane x = 76,
    the three cut-out centres 5.1 mm above the carrier's top surface, a wall ≤ 2.81 mm with the
    nut alone, and each cut-out labelled.
- **Why:** the edge budget. Three ports at that pitch need 48.3 mm of one edge.
  - **The top edge,** the brief's preference where J6 and J7 stood, offers 26.9 mm between
    H5's post and the IO Board's R8 under the ports' pin columns (the 1 mm tail rule). That is
    too little even with the bodies touching (27.4 mm). The kept jacks J12 and J8 and their
    wrench reach shrink it to 22 mm. No wall can stand at y 70, because the IO Board and its
    power button reach y 63–66.
  - **The right edge** is over the IO Board.
  - **The left and bottom edges** of the 98.5 mm board gave about 151 mm of usable edge, and
    their connectors plus the ports need 179 mm.
- **Replaces:** the Task 6 brief's top-edge preference.
- **Tests changed for it** (approved by the owner):
  `test_the_outline_is_the_hat_plus_footprint_extended_left_up_and_down` asserts 89 × 135.5,
  not 89 × 98.5. Its other assertions stand. Added: the port tests,
  `test_every_bottom_row_connector_is_near_a_support`.
  The final review's change to the J14–J2 pitch test is recorded under R88.
- **Not chosen:**
  - growing the board 50–60 mm left, with the ports on the bottom edge;
  - a stepped box wall at the top edge, with J12, J8 and H5 moved;
  - a separate fibre board at the wall (`docs/fiber-options.md` option A, which R77 declined);
  - fewer ports on the carrier.
- **Cost if wrong:** a 37 mm larger carrier (89 × 135.5 mm) and back box, seven box-floor posts
  (H6, H8–H13; six until R88 added H13) and a rebated wall. The bottom row's
  connections to the MCU and the recorder header run 37 mm further, through the board area
  the move cleared.
- **Superseded by:** —

### R85 — The fab export reads an unplaced part's type from its library footprint
- **Decided** (by the controller, 2026-12-19, in the carrier-fibre plan's Task 5): `export_fab.py`
  takes a BOM part's SMD or THT type from the footprint's own `(attr ...)` in the library when the
  board has not placed the part yet (`hardware/gen/export_fab.py`, `library_type`,
  called from `write_pcbway_bom`). The BOM half of `export_fab.py` is this repository's own, not
  wl-sync's, so no fork reconcile is owed.
- **Why:** Task 5 wrote the BOM for the fibre parts before Task 6 placed them, and the PCBWay BOM
  needs each part's type. Once Task 6 placed every part the fallback was not reached, and it stays
  as a few lines of defence.
- **Not chosen:** a hand-kept type map; holding the BOM until placement.
- **Cost if wrong:** a part whose library `attr` is wrong gets the wrong type in the PCBWay BOM
  (the assembly house's check would catch it).
- **Superseded by:** —

### R86 — The fibre bench rows: opaque caps, a cap-and-unplug rule, and the witness control re-made
- **Decided** (by the controller, 2026-12-19, in the carrier-fibre plan's Task 8, on wl-juicer's
  contract at `origin/wl-juicer-build` `d0b9144` §2.2 and its reply to the Task 5 BOM check):
  - **The receivers' dust caps are opaque,** metal or black, never clear. The DSTCP-ST caps are
    checked black and opaque on arrival; FOC-STMSC (metal) is the fallback
    (`docs/bench-day.md` step 1).
  - **Bring-up rule:** the witness port is capped whenever its fibre is out, and a fibre is
    unplugged at the juicer end first (step 12a).
  - **Step 20's copper control is retired.** A lifted pull-up leaves `WITNESS_IN` floating, so
    "an unplugged line floats" says nothing about the fibre. The new control lifts the 680 Ω (R61)
    and passes when `WITNESS` does **not** read HIGH: the dark receiver's leakage (up to 250 µA)
    sinks the node, the LVC1G17's 5 µA input leakage cannot hold it up, and contract §10 item 1
    puts it at about 0.6 to 0.8 V, which reads "armed, idle". The level is recorded, and refitting
    R61 must restore HIGH in all of step 12a's cases.
  - **The status pull-up's VIL case is a bench item** (step 12c): with the status receiver lit, URx
    must be at most 0.2 × VDD − 0.15 V. On paper the 0.5 V VOL passes by 0.1 mV.
  - **The MCP2221A's RST is tied to `+3V3` through 10 k, not VBUS,** so a check that the port
    re-enumerates after a CM5 USB power cycle is a bench row (step 12b). It stays as built (the
    final review, 2026-12-20). **This departs from USB 2.0 §7.1.5.1**, which allows a device's
    D+ pull-up only while VBUS is present: with RST on `+3V3`, the MCP2221A's internal D+
    pull-up is live whenever the carrier is powered, whether or not the host's port gives VBUS.
    **Why it stays:** the host is the same CM5 whose IO Board powers the carrier, so in normal
    use the port and the pull-up come and go together; the MCP2221A data sheet's own option of
    RST from the connector's VBUS (DS20005565C p.21, Fig. 1-8) would need J14's VBUS, which is
    on no net. **The cost:** if the IO Board's 5 V stays up while the CM5 has the USB port
    switched off, the pull-up drives about 2 mA into the unpowered host's D+. Step 12b checks
    that the port re-enumerates after a CM5 USB power cycle.
- **Why:** the contract's fail-safe case (an uncapped receiver reads room light as "armed, idle",
  §2.2, §4) and the margins above are thin enough that a calculation is not a check.
- **Not chosen:** clear caps (they pass light); leaving step 20 as it was (it would pass for the
  wrong reason on fibre).
- **Cost if wrong:** a bench day with no check on the line that turns a cut fibre into "healthy".
- **Superseded by:** —

### R87 — Counterpart note r4 is short, and the copper analysis is retired from it
- **Decided** (by the controller, 2026-12-19, in the carrier-fibre plan's Task 8): the
  counterpart note for wl-juicer is revision 4, two pages at most. It says what the carrier sends
  and receives by citing the contract's sections, and cites R77, R79 and R81. Revision 3's §1 to §4
  (the dose and witness BNCs, their SPICE benches, the leakage budget at R34's tolerance end and
  wl-juicer's TVSs) are retired with J6, J7 and R34. They stay in git at the commit of revision 3.
  The interface note is revision 6, with a section "The juicer status port".
- **Why:** the copper analysis describes parts that are no longer on the board; the contract is now
  wl-juicer's, and a second long statement of it would drift.
- **Not chosen:** keeping §1 to §4 under a "retired" banner (the numbers there are history in
  rulings R36, R46, R71 and R72).
- **Cost if wrong:** wl-juicer reads a thin note and asks for a number that r3 had; it is one git
  command away.
- **Superseded by:** —

### R88 — J14 and J2 stand at a 12.86 mm pitch, with a new post H13 for J2
- **Decided** (by the controller, 2026-12-20, at the final whole-branch review: option B).
  J14 and J2 stood 10.8 mm apart. Side-by-side USB-C receptacles need at least 12.85 mm (USB
  Type-C r2.0 §3.10.2, Figure 3-79, p.136). The plugs' overmolds are up to 12.35 mm wide
  (Figure 3-3 cont., p.47), so two plugs overlapped by 1.55 mm, although the courtyards were
  0.16 mm apart. The moves, to a 12.86 mm pitch:
  - **J14** moves 0.8 mm left, to x 86.2. It is 9.98 mm from H6, and its pads are still nearer
    the bottom edge (6.78 mm) than the left (7.0 mm). U20 moves 0.55 mm left with it
    (79.75, 199.2, 90°), and R66 goes into the corner strip beside it (79.2, 201.47). R67 stays.
  - **The row shift.** J2, J10, J11 and J9 move 1.26 mm right (J2 to x 99.06), with D11, SG1,
    SG2, U8–U12, H11, H12 and the CAMERA, PHOTODIODE and FRONT MODULE labels. J9's courtyard
    ends 0.02 mm inside the right edge. H10 stays, 6.13 mm from J10.
  - **A new post, H13**, at (100.4, 192.85), M2.5 NPTH like H8–H12, for J2 (9.64 mm). H6 can
    hold at most a 12.26 mm pitch, so one post can no longer serve both receptacles. H13 is off
    the IO Board. Its courtyard is 0.2 mm left of H10's and 0.19 mm above R19's and R20's.
  - **H13's room.** U2 turns a quarter into the 2.2 mm between H6 and H13 (96.35, 192.6, 90°).
    Its IO pads are 5.75 and 7.66 mm from J2's A6 and A7, and it is still first on the lines to
    U1. D14 (101.6, 188.8) and R21 (98.3, 188.8, 180°) go above H13, under U19. D14's pad 1 is
    9.96 mm from J2's A9, and R21's pad 1 is 1.42 mm from D14's. R19 and R20 move 1.62 and
    1.48 mm right in their row (99.43 and 102.54, y 196.72), with R19's pads straddling A6–A7
    for the data stubs.
  - **The labels.** H13 took the room above J2 where the USB label stood. USB moves to the left
    end of R19's row, at 0.8 mm (96.6, 196.72). STATUS moves to the corner's edge at 0.8 mm
    (76.95, 200.3, 90°), because U20 and R66 took its 1.0 mm room. Both were 1.0 mm. The label
    test's size rule is unchanged: it fails characters under 0.8 mm or a line under 0.15 mm
    (`_label_faults`, `size_mm < 0.8 or line_mm < 0.15`, as at ac6d967). 0.8 mm is PCBWay's
    smallest legend, and both labels pass it (the judge's `--labels` on the routed board).
  - **The plug test.** With a plug in every bottom-row connector, no two plug bodies overlap
    along the edge (`test_bottom_row_plugs_mate_side_by_side`). The envelopes are the USB-C
    overmold, 12.35 mm; the Phoenix MC 3.81 plug, (n − 1) · 3.81 + 4.6 mm; and the MSTB plug,
    10.16 mm (`datasheet-params.toml`). The old pitch is its negative control.
- **Why:** the courtyard check had passed a pair of receptacles that two plugs cannot use at
  once, the same mistake R76 corrected for the BNC jacks.
- **Tests changed for it** (the controller's ruling, a tightening): in
  `test_the_status_usb_c_is_on_the_bottom_edge_beside_j2`, `hi - lo <= 12.0` becomes
  `12.85 <= hi - lo <= 13.0`. Added: `test_bottom_row_plugs_mate_side_by_side` and its
  negative control, `test_the_plug_check_fails_at_the_old_usb_c_pitch`.
- **Test literals the same wave moved** (954acd6; each follows the board, and no bound was
  loosened):
  - the +3V3 items on the In2 pour, 43 to 42
    (`test_no_in2_run_cuts_a_feed_below_the_power_width`);
  - the footprints with no BOM note, 14 to 15, for H13
    (`test_the_stamp_leaves_out_what_the_bom_notes_say_and_nothing_else`);
  - J11's pins in the spark-gap test, 1.26 mm right with the row, to (141.76, 195.0) and
    (146.84, 195.0) (`test_the_spark_gap_stubs_are_as_floorplan_prescribes`);
  - the In2 negative controls' net, ADC_SCLK to ADC_MOSI at the same coordinates, because the
    final route gave ADC_SCLK an In2 run (`test_pieces_whose_copper_overlaps_are_one_in2_run`,
    `test_the_window_check_catches_a_run_whose_edge_leaves_it`);
  - the In1 clip control, ADC_MOSI's run past CODE15's via to CODE9's run from
    (97.2882, 99.7922) to (97.682, 101.549) past CODE12_MCU's via, at the same length, gap and
    side (`test_the_in1_measure_catches_a_run_that_clips_a_neighbours_antipad`).
- **Not chosen:** option A, which moved H10 to about (101.4, 194.5) to serve both J2 and J10.
  It would have displaced R20 as well as U2 and D14. B fitted, so A was not built.
- **Cost if wrong:** a seventh box-floor post, and two labels at the smallest legend PCBWay
  prints.
- **Superseded by:** —

## Protocol 2

Made by the controller while it ran the protocol 2 plan
(`docs/superpowers/plans/2026-12-19-protocol-2.md`, on the design approved as R80 with R78's
choices), 2026-12-19 to 2026-12-20. The ledger named them by letter, A to P; R89 to R104 are
those letters in order. R105 records the calls the plan itself made, which its Task 7 asks to be
written here. R106 to R111 were made after the final review of the branch (2026-12-20 to
2026-12-21); the review's findings are named as it named them (C-1, I-1, M-1 to M-8). "The
draft" is wl-juicer's `docs/fiber-interface-draft.md`, read at `origin/wl-juicer-build`
`d0b9144`; "the note" is `docs/wl-xcon-interface-note.md`.

### R89 — Task 1 keeps the oracle building with placeholder `State` fields (ledger: A)
- **Decided:** Task 1 kept `policy.py` constructing `State` with protocol-1-equivalent
  placeholders for the new fields (`juicer_ready` and `witness_anomaly` False, `owed`,
  `witnessed`, `unwitnessed` and `last_witness_us` 0), each marked "Task 3", and gave
  `Session(open, revs=0)` a default so callers compiled.
- **Why:** the tree must import between tasks.
- **Cost if wrong:** none (Task 3 replaced them).
- **Since:** Task 3 replaced every `State` placeholder, but not `Session`'s `revs=0` default
  (the final review's I-1); R107 keeps it.
- **Superseded by:** — (Task 3 replaced every `State` placeholder.)

### R90 — Between tasks, a later task's tests may be red (ledger: B)
- **Decided:** between tasks, tests owned by a later task could be red: `test_vectors_policy`
  until Task 4, `test_c_core` until Task 5, `test_bench`, `test_plat` and `test_target_boundary`
  until Task 6. Each report listed every red test outside its own files with the cause; nothing
  was skipped or loosened to hide it; the branch is fully green at Task 7.
- **Why:** the plan orders the codec before the C core.
- **Cost if wrong:** none.
- **Superseded by:** —

### R91 — A bridged dark is never a dose; it explains (ledger: C)
- **Decided:** the decoder follows the draft's bridged-run row (§6): `WitnessState` gains
  `glitched` (a lit run of 35 ms or less ended inside the current dark interval), and a glitched
  dark is never a `dose`. It is `dark_explains` if at least `min_dose`, else `dark_other`. Held by
  `test_a_dose_shaped_dark_with_a_short_lit_pulse_inside_is_not_a_dose` (`tests/test_witness.py`),
  the vector scenario `bridged-dose-shaped-dark-explains-not-a-dose`, and the C core's mirror
  field.
- **Why:** the design implements draft §9 "as written", and the draft names this case (a queued
  dose bridged onto a gate closure's dark, `BridgedHigh`, or two doses bridged by a late fall).
  Counting it as a dose would leave a delivered second dose with no explaining dark and latch a
  false anomaly.
- **Cost if wrong:** a real dose with a lit gap of 35 ms or less is written off as unwitnessed
  (the safe direction) instead of witnessed.
- **Superseded by:** R116 (protocol 4 has no such darks).

### R92 — Before any `revs`, no dark is a dose (ledger: D)
- **Decided:** with no `revs` known, no dark is a `dose`, and `dark_explains` uses the smallest
  `min_dose` (152.6 ms), as the plan says.
- **Why:** `revs` is unknown only before the first open, when the unknown count already refuses
  every `Dose`.
- **Cost if wrong:** none.
- **Superseded by:** R116.

### R93 — What an open resets, and what persists (ledger: E)
- **Decided:** "counters reset at open" means `witnessed`, `unwitnessed`, `last_witness_us` and the
  anomaly reset at a new open. `owed`, whether it is known, the lowest `owed` since the last
  explaining dark, the decoder's state and the last pulse's time persist across a close and an
  open.
- **Why:** the design's §4.5: those requests are in wl-juicer.
- **Cost if wrong:** none.
- **Superseded by:** R118, for the anomaly: an open no longer clears it. An open still sets the session's counts to 0.

### R94 — The guard promised to wl-juicer is on the dose line, not `DOSE_OE` (ledger: F)
- **Decided:** the controller's earlier words to wl-juicer, "OE high only in a commanded dose",
  were shorthand and wrong: `DOSE_OE` is armed or a pulse HIGH, by design (R24). What is guarded
  is that the reward line is driven HIGH only inside a pulse of an `Ack`ed `Dose`. Task 4 added
  the invariant and `test_the_dose_line_is_high_only_inside_an_acked_pulse`
  (`tests/test_vectors_policy.py`): on every tick the dose line implies `DOSE_OE`, and the rising
  edges never exceed the `k` `Ack`ed (per session, less pulses cleared from the queue), with a
  negative control. The C core inherits it through `policy-v2.json`. wl-juicer was told the
  corrected wording and the test name, and confirmed the test guards the right property.
- **Why:** (the corrected wording is the reason: the earlier words did not match R24.)
- **Cost if wrong:** one message.
- **Superseded by:** —

### R95 — Write-offs are counts; the note states the accounting identity and the candidate set (ledger: G)
- **Decided** (2026-12-20, on wl-xcon's ask that write-offs be reported per dose by id): the
  witness carries no identity, so that is not possible. The note's §4 states the identity, per
  session: pulses sent = Δ`witnessed` + Δ`unwitnessed` + (`owed` − `owed` at the open), and
  `Ack`ed − sent = cleared; that `unwitnessed` rises by exactly the write-off at the resync; and
  that which outstanding dose was uncertain is unknowable. Per-dose ids would be a bytes change
  needing the owner, and were offered to wl-xcon. **Amended** when wl-xcon accepted counts (no
  bytes change; on a multi-animal kiosk it marks every candidate uncertain when the set spans
  animals): the note also states the candidate set for a write-off, every dose sent since the
  last `State` with `owed == 0` (the clean slate; `State` goes out on every change), less those
  `Ack`ed but cleared, and **not** "the last `owed` in `Ack` order", which a held-queue fault
  makes wrong.
- **Why:** the witness has no identity to report.
- **Cost if wrong:** one note paragraph.
- **Superseded by:** R117: each reward has its own result.

### R96 — A witness fault is timed to the lit edge (ledger: H)
- **Decided:** `fault()` measures the dark to the pending lit edge (to `lit_start_us` while a lit
  run is pending, else to now). A dark that ends just under `T_fault` and is then classified a
  dose never shows `witness_fault` or `RED_FAST` during its 35 ms proving window. It still counts
  across lit pulses of 35 ms or less, and holds a fault through a pending lit run once `T_fault`
  was reached. `dark_for` stays as ruled. The brief's literal "fault = `dark_for` ≥ …" is
  superseded.
- **Why:** the draft defines a fault by the dark's length (to its lit edge), and `State`, the light
  and the vectors must agree with the event stream.
- **Cost if wrong:** one queued pulse after the draft says stop. *(Corrected 2026-12-21, the final
  review's M-1; it read "none (strict acceptance already refuses during the window)".)* The
  send-stop (R99) uses the same measure, so it can start one queued pulse that the draft's §9 rule
  3 forbids. A dark under `T_fault` at the leading edge of a lit glitch of 35 ms or less that
  straddles `T_fault` leaves `fault()` false for up to 35 ms, and a queued pulse can rise in it
  (probe: `Dose(15)` at revs 1, a stalled start, a 30 ms glitch across `T_fault`). Strict
  acceptance gates new `Dose`s, not the bridge's own queue. At most one extra pulse, within the
  cap and, since R106, within the last accepted `Dose`'s `k`. Not fixed in protocol 2.
- **Superseded by:** R116: a fault is 500 ms of dark.

### R97 — The cap counts a HIGH pulse once, in `owed` (ledger: I)
- **Decided:** the cap is exactly the design's §4.1: `Dose(k)` is `QUEUE_FULL` when `queued` (pulses
  accepted and not yet started) + `owed` + `k` > 15. The plan's Global Constraint "`queued` counts a
  pulse that is HIGH" double-counts the HIGH pulse, which is in `owed` from its leading edge, and is
  a plan error; the design wins. The invariant `queued + owed` ≤ 15 is on the same quantity.
- **Why:** wl-juicer's depth of 15 counts the dose in progress, which `owed` already holds.
- **Cost if wrong:** one extra dose of headroom for 10 ms; never more than 15 in the box.
- **Since:** R106 accepts a `Dose` only with `queued` and `owed` both 0, so the cap is never
  reached; the check stays as it is ruled here.
- **Superseded by:** R115: at most 2 doses are outstanding.

### R98 — Task 3's smaller calls (ledger: J)
- **Decided:** accepted as built in Task 3:
  - no separate "last dark's end" field: it equals the lit run's start whenever the line has been
    lit for more than 350 ms;
  - the resync check re-arms at every pulse and every new lit run (the draft's "restart the timer
    at every request"; "once per lit run", as the plan had it, would never re-check a stuck-lit
    line);
  - `REVS_UNKNOWN` is answered before the already-open `BAD_ARG`;
  - doses witnessed while closed still lower `owed` and raise `witnessed`;
  - the resync is not gated on a session;
  - `witnessed` saturates at 2³²−1.
- **Why:** (no reason recorded beyond each line's own.)
- **Cost if wrong:** none.
- **Superseded by:** R116 and R117, but for the counters, which still stop at their highest value.

### R99 — A witness fault discards the bridge's queue and sends nothing more (ledger: K)
- **Decided:** the draft's §9 rule 3 and the design's §4.4 bind the sender. While
  `fault(wit, now, revs)` is true, the bridge discards `queued` (a pulse already HIGH completes,
  R24) and starts no pulse. The session stays armed.
- **Why:** discarding, as a close or a heartbeat loss does, keeps late, unpaced doses out of a
  faulted or disarmed box. The host accounts for them as `Ack`ed but cleared, through R95's
  identity.
- **Cost if wrong:** `Ack`ed doses not delivered after a fault (the welfare-safe direction).
- **Superseded by:** R117: a stall ends the reward.

### R100 — The seeded scenarios' lost breadth is parked (ledger: L)
- **Decided:** after Task 4's fix round, the seeded scenarios are driven by a simulated wl-juicer
  and lost their random heartbeat losses, MCU resets and `NOT_OPEN` cases; the fixed scenarios
  still cover each. Parked, to be revisited only if the final review asks.
- **Why:** (no reason recorded beyond the fixed scenarios' cover.)
- **Cost if wrong:** random-timing coverage of the discard at a heartbeat loss comes only from the
  fixed scenarios.
- **Since:** the final review found it not a merge blocker, with one gap left, random heartbeat
  loss with live witness counting; R111 closes it outside the vector files.
- **Superseded by:** —

### R101 — The bench client waits for `juicer_ready` before a `Dose` (ledger: M)
- **Decided:** `wl_touchtrain/bench.py` waits up to 1.5 s for `State.juicer_ready`, pumping
  heartbeats, before the `Dose` of `dose` and `heartbeat-off --dose`, and fails with a message
  naming the witness, the count and the anomaly. It never retries a `Nack`. It prints a latched
  `witness_anomaly` as a `WARN` line, a fault only with `--strict-witness`. The fake bridge gains
  `witness_follows_dose` (a dose-shaped dark for each rise, at the session's `revs`), with one
  bench test: `dose 3` ends with `witness_anomaly` 0, `owed` 0 and `witnessed` 3. Its witness is
  lit by default.
- **Why:** the bench-day steps open and then dose; without the wait they fault right after
  power-up, while the count is still unknown.
- **Cost if wrong:** one small fix round.
- **Superseded by:** —

### R102 — An open's tick reports the closing session's counts before its `Ack` (ledger: N)
- **Decided:** the witness steps before a tick's frame is answered, and an open resets
  `witnessed`, `unwitnessed`, `last_witness_us` and the anomaly (R93). So an open first sends the
  `State` as it stands, then applies the open. **Amended:** that `State` goes only when one of the
  four fields the open resets differs from the last `State` sent. The tick then sends, in order:
  a `Code`'s `Ack`, that `State`, the open's `Ack`, and the new session's `State` (up to four
  frames; the C core's `BC_TX_MAX` is 4). The host banks a session's counts from the last `State`
  before the open's `Ack`. Held by the vector scenarios
  `open-on-the-proof-tick-reports-the-old-session-first`,
  `open-on-the-resync-tick-reports-the-write-off-first` and
  `open-on-the-resync-tick-reports-the-anomaly-first`, and their C counterparts.
- **Why:** the note promises a `State` on every change, and the candidate set (R95) relies on it.
  Without this, a dose witnessed or written off on the open's own tick lowered `owed` unseen and
  broke "every `Ack`ed dose ends in exactly one of" across an open (found while writing note
  revision 7). The amendment: those four fields are the only values the reset destroys; the rest
  survive into the tick's own `State`, and the literal rule changed 42 old vectors for no
  information.
- **Cost if wrong:** one extra `State` on rare ticks; the oracle, the C core and `policy-v2.json`
  changed (no bytes).
- **Superseded by:** —

### R103 — The lettered rulings get numbers here, before the note goes to wl-xcon (ledger: O)
- **Decided:** the ledger's lettered rulings get R-numbers in this file (R89 onward, in letter
  order), and the note cites the numbers. It was done before the note was sent to wl-xcon, so the
  hash sent is final.
- **Why:** the letters exist only in the ledger, which is not committed.
- **Cost if wrong:** none.
- **Superseded by:** —

### R104 — `JUICER_NOT_READY` from a race stays a `Nack` (ledger: P)
- **Decided:** a `Dose` that reaches the bridge after the line went dark, following a `State` that
  said ready, is still `Nack(JUICER_NOT_READY)`. The note's §3 says it can come from that race,
  not only from a host bug, and it was put to wl-xcon for objection.
- **Why:** strict acceptance (R78).
- **Cost if wrong:** wl-xcon may want it non-fatal; that is its policy, not the bridge's.
- **Superseded by:** —

### R105 — The protocol 2 plan's own calls
- **Decided** (in the plan's Global Constraints and Task 3, approved with the plan):
  - **one version at a time:** the bridge answers `HelloAck.proto = 2` and decodes only version 2;
    a version 1 frame is `bad_version`. `protocol-v1.json` (`e4c96e23…`) and `policy-v1.json`
    (`e279495b…`) stay byte-identical, pinned by `test_the_v1_vector_files_are_frozen`;
  - **the witness thresholds and comparisons:** a dark ends on a lit run longer than 35 ms;
    a dose is dark ≥ `min_dose` and < `T_fault`; ready is lit for more than 60 ms; resync is lit
    for more than 350 ms; 1.45 s is the fault threshold while no `revs` is known;
  - **`revs` is kept after a close** (None only from a reset to the first open), so between
    sessions the decoder and the fault use the last open's windows;
  - **a dose-shaped dark with nothing owed counts nothing and explains** (`owed_floor` is what was
    owed, 0);
  - **the `Dose` `Nack` precedence:** `K_RANGE`, `NOT_OPEN`, `NOT_ARMED`, `JUICER_NOT_READY`,
    `QUEUE_FULL`.
- **Why:** one prototype kiosk, flashed to match the wl-xcon it runs with (design §4.6); the
  thresholds are the draft's §3.1 and §9; a dark the bridge did not ask for cannot be one of its
  doses (design §4.2), but it is a disarm, a fault or a power-up, which explains; the precedence
  puts the argument check first and the count last, as the design's §4.2 lists them.
- **Cost if wrong:** (no cost recorded.)
- **Superseded by:** R116, but for the frozen vector files.

### R106 — A `Dose` is accepted only with nothing owed or queued: one reward at a time
- **Decided** (by the user, 2026-12-20, in the question dialog: "Make it true"): `juicer_ready`,
  and so the gate on `Dose`, is: the witness lit for more than 60 ms, the count known, `owed` 0,
  `queued` 0, and no anomaly. Otherwise `Nack(JUICER_NOT_READY)`. A reward earned while the last
  is still owed or queued is refused; after a fault nothing is accepted until a resync or a
  witnessed dose brings `owed` to 0 with no anomaly. The oracle, the C core and `policy-v2.json`
  changed (no bytes; 85 scenarios, three new: `stalled-start-refuses-a-dose-while-one-is-owed`,
  `frame-terminator-refuses-a-dose-while-two-are-owed`,
  `busy-session-with-a-juicer-that-starts-late`). The note becomes revision 8, not a second
  revision 7: wl-xcon reviewed revision 7's hash (`8bd1d64c…`), which is not reused. The cap
  check stays in both cores, though it cannot fire: it is wl-juicer's depth in the bridge's own
  terms, keeps `QUEUE_FULL`'s place in the precedence, and holds if the gate is ever loosened.
  Held by an invariant on every `Dose` `Ack` (nothing owed or queued just before it) and on every
  tick (`queued + owed` never above the last accepted `k`), in the oracle's fuzz, the vector
  audit and the C differential.
- **Why:** the final review's C-1. R78's premise, that strict acceptance refuses a reward earned
  while the last is being delivered and bounds a fault's leftovers to the last reward's `k`, was
  false as built: the line reads ready with doses owed during a stalled start (lit for up to
  about 195 ms with a dose commanded) and in the configuration frame's lit terminator before a
  re-arm (the draft's §6 and §9 rule 2). The user chose to make the premise true rather than
  correct the note's bound.
- **Cost if wrong:** a reward earned while the last is owed is refused (R78 already accepted
  that), and after a fault with doses owed, every reward is refused until the box shows a dark
  that explains them and a resync, or the bridge is reset. `QUEUE_FULL` is unreachable; wl-xcon
  re-reviews the note and `policy-v2.json`.
- **Superseded by:** R115 and R117. One reward at a time stands.

### R107 — `Session`'s `revs=0` default is kept; the bench-day snippet is fixed
- **Decided:** the final review's I-1 is fixed where it broke: `docs/bench-day.md` step 8's R32
  snippet opens with `Session(True, <revs>)`. `Session(open, revs=0)` keeps its default (R89).
- **Why:** removing it churns every close call site, and an open with `revs` 0 is answered
  `Nack(REVS_UNKNOWN)`, visibly.
- **Cost if wrong:** a careless caller gets a `Nack`, not a silent fault.
- **Superseded by:** R115: `Session` has no `revs`.

### R108 — `--strict-witness` faults only on an anomaly after the run's own open is `Ack`ed
- **Decided:** the final review's M-5. `bench --strict-witness` raises a fault on
  `witness_anomaly=1` only in a `State` received after this run's own `Session(open=True)` is
  `Ack`ed. An anomaly carried into the run from before its open is a `WARN` line that says so,
  since the open clears it. `docs/bench-day.md` gives the recovery when a kept `owed` re-latches
  it: reset the bridge (SW2), or disarm and re-arm wl-juicer so its dark explains the doses.
  Tested by `test_strict_witness_ignores_an_anomaly_carried_in_from_before_its_open`.
- **Why:** a close keeps the anomaly (R93), and R102's `State` before an open's `Ack` carries the
  closed session's anomaly by design, so every strict run after one that latched it failed
  before its own open could clear it.
- **Cost if wrong:** none.
- **Superseded by:** R118: `--strict-witness` is gone, and a missing dose always fails the run.

### R109 — A witness fault during a bench `dose` run fails it
- **Decided:** the final review's M-6. A `State` with `witness_fault=1` between a `dose` run's
  `Dose` and its close makes the run a `FAULT` (exit 1), not a `PASS`. Tested by
  `test_a_witness_fault_during_a_dose_run_is_a_fail`.
- **Why:** a witness fault discards the bridge's queue and keeps the session armed (R99), so the
  armed check alone printed `PASS` for pulses never sent.
- **Cost if wrong:** none.
- **Superseded by:** R117.

### R110 — A `State` dropped at the transmit ring stays invisible (parked)
- **Decided:** the final review's M-7 is parked, not fixed. `plat_txq_put` drops a frame when its
  32-slot ring is full and spends no header `seq` on it, so the host cannot see the loss. It is a
  protocol 1 property: the core puts at most four frames in the ring a tick, and the host drains
  it continuously. The note's Status lists it as a known gap.
- **Why:** making the loss visible changes no byte or frame layout, but it is more than this
  fix wave. The firmware would advance its header `seq` past each frame the ring drops
  (`firmware/target/plat_tx.c`, with `tests/test_plat.py` held to it); the note's §2, which
  today lets the host ignore the MCU's header `seq`, would say that a gap in it is a lost frame,
  and that a gap before an open's `Ack` makes the closing session's bank uncertain; and the
  host would check it. The transport predates protocol 2. *(Corrected 2026-12-21 after the
  re-review: this line first said it needed "a header `seq` change, a byte change"; it does
  not.)*
- **Cost if wrong:** a host link that overflows loses a `State` unseen. Cumulative counters
  repair at the next `State`, except across an open, whose closing counts (R102) are in one
  `State` only.
- **What a host may do meanwhile** (wl-xcon's rule, 2026-12-21, given while reviewing note r8):
  if the last `State` before an open showed `owed > 0`, and the new session's first `State`
  shows those doses resolved without a `State` that resolved them, the host counts every dose
  in the write-off candidate set (R95) as uncertain, in the same safe direction as R95. The
  header-`seq` fix stays on the backlog, so that a host can tell a real loss from a quiet tick.
- **Superseded by:** R114.

### R111 — A C/oracle differential with random heartbeat loss and a live witness
- **Decided:** the final review's M-8. `tests/test_c_core.py` gains
  `test_random_heartbeat_loss_with_a_live_witness_matches_the_oracle`: 400 000 ticks, one seed,
  heartbeats every 250 ms with silences of 1–1.5 s (each with a `Dose(15)` sent into it when the
  bridge is ready), random `Dose`s, codes and reopens, rare MCU resets, and a randomised wl-juicer
  whose witness follows the dose line. It asserts its own breadth (heartbeat losses, discards at
  a loss, resets, `Dose` `Ack`s, write-offs or anomalies) and is not in the vector files, so
  their hashes do not move for it.
- **Why:** it closes R100's last gap, which the 60 000-tick differential never reached (it never
  lost a heartbeat).
- **Cost if wrong:** test time (about 30 s).
- **Superseded by:** —

## Protocol 3

Made on 2026-12-24 (`docs/superpowers/specs/2026-12-24-protocol-3-link-gaps-design.md`). wl-xcon
asked for the three changes and agreed to their form; the user approved R112's effect on rewards.

### R112 — A closed port ends the session at once
- **Decided:** when the host's port closes, by DTR falling, the bus being suspended, an unmount or VBUS
  going, the bridge does what `Session(open=False)` does, without an `Ack`: it disarms and discards
  the pulses not started; a pulse already HIGH completes (R24); `owed`, `witnessed`, `unwitnessed`,
  `last_witness_us` and the anomaly stay. Frames not yet taken, and a `Code`'s answer in hand, are
  dropped. A `State` follows every `HelloAck`. The 1 s heartbeat limit and close-before-open (R62)
  stay.
- **Why:** a program that died left its pulses running for up to 1 s, and one that restarted within
  that second found them still running. **The user's decision** ("Yes, stop at once"), since it
  changes when rewards stop.
- **Cost if wrong:** if some host drops DTR without closing the port, its session ends and it must
  open again; no reward is given that was not asked for. If a host's driver does not drop DTR, the
  1 s limit works as before.
- **Superseded by:** —

### R113 — A code the output stage refuses is `Nack(CODE_REFUSED)`
- **Decided:** `NackReason` 9. The platform tells the core on the next tick that the last word was
  refused, and the core answers that `Code` with the `Nack` in place of the `Ack`. Codes behind it
  still go out. The latched `RED_FAST` light stays.
- **Why:** the host was told that a code was on the record when it was not (R64).
- **Cost if wrong:** none; the refusal is never expected (R29).
- **Superseded by:** — (it supersedes the deferral in R64.)

### R114 — The MCU's header `seq` counts every message made
- **Decided:** a message dropped at the transmit ring or at the USB buffer uses up its number, so a
  jump in the header `seq` within one opening of the port is a loss, and its size says how many. The
  ring keeps the number dropped before each message it holds, so the jump is in the right place.
  Scale samples lost before a frame was made show in `Scale.index` only.
- **Why:** a host could not tell a lost `State` from a quiet moment (R110).
- **Counted from the `HelloAck`** (the review's finding): one packet that the USB endpoint already
  held for the program before still reaches the next one, so what comes before the `HelloAck` is
  thrown away, whole or cut short.
- **Cost if wrong:** none; no byte layout changed, and answers are matched by the host's own `seq`.
- **Superseded by:** — (it supersedes R110.)

## Protocol 4

Made on 2026-12-24 for wl-juicer's fast pump
(`docs/superpowers/specs/2026-12-24-protocol-4-fast-pump-design.md`). The user decided R115's and R116's rules
and approved the design in the question dialog ("Approve and build"). It rests on wl-juicer's calculated times;
nothing is measured.

### R115 — The board paces a whole reward, with one dose waiting ahead
- **Decided** (by the user: "One waiting ahead"; "153 doses, about 10 mL"): `Dose(reward, k)` asks for up to 153
  doses. Never more than 2 are outstanding, and the next pulse goes when a dose is confirmed. **137 and not 153** until a
  dose has been weighed, since it may be 0.0725 mL and 10 mL must not be passed. At most 275 pulses in 60 s, wl-juicer's 20 mL,
  counted in whole seconds and rounded against the reward. Both are constants of the firmware.
- **Why:** after a stop only what is outstanding still comes, about 0.13 mL. Sending all at once would leave up to 15.
- **Not chosen:** the host paces dose by dose; all doses to the pump at once.
- **Cost if wrong:** a board that reacts later than 30 ms slows the pump; it never adds or loses a dose.
- **Looked into** (2026-12-24, by the controller), since wl-xreward's simulation lost rewards with late replies and ours did not: a pulse within 5 ms
  after a rise starts the motor while the 22.5 ms of light still run, so that dose is dark for only 50.3 to 55 ms, and the 55 ms refuse it. Too few
  are counted, never too many. **This board never sends one then:** in 60 simulated rewards of 137 its pulses came 18.0 to 49.9 ms after the last
  rise (over 30 only while another dose is outstanding). From 19 ms on the dark is 69.3 ms or more. Our pump model has 54.5 ms where wl-xreward's has 50.3.
  The limits stay; changing one goes to the lab owner.
- **Raising the limits to 153 and 306** after the weighing goes to the user first.
- **Superseded by:** — (it supersedes R97 and R106's queue.)

### R116 — A dose is counted when the light returns
- **Decided** (by the user: "Approve this rule", with the condition that the times are measured on the first real board
  before any animal uses it): a return is certain after 18 ms of light, and counts only while one of our pulses is outstanding and
  only if the dark lasted 30, 55, 60 or 70 to 300 ms, by what came before it. `witness_fault` is 500 ms of dark, without a latch.
- **Added while building** (by the controller): the dark must have begun after the oldest outstanding pulse was sent; and while it is in doubt whether the
  pump's 16 doses before its rest have begun again, both counts are kept, as a set of bits.
- **Why:** doses run on with 22.5 ms of light between them, which protocol 3 took for a glitch.
- **Never reached in simulation:** the doubt about the rest, and the 55 ms. Within a reward, when no dose is outstanding, the board sends the next pulse at most 30 ms after the return. They are guards. The 55 ms has two
  scenarios with a light drawn by hand; the doubt can't be reached at all with this pacing (note §4), and in C has no test of its own.
- **Cost if wrong:** in simulation too few doses are confirmed, and the reward ends early. Too many only with a false flash of
  18 ms or more during a dose that fails, or a false dark as long as a dose. wl-xcon's comparison with the pump's totals is for that.
- **Superseded by:** — (it supersedes R91, R92, R96 and R105.)

### R117 — One final result for each reward, repeated after `HelloAck`
- **Decided:** `Reward` is sent once, when no more doses of the reward can come, and again after each `HelloAck`. A missing dose ends
  the reward after 300 ms; its unsent doses are never given. What was sent and not confirmed is unknown. `boot` tells a host that the
  board has started again. Numbers only rise, and one that was accepted is never accepted again.
- **Why:** wl-xcon asked for it: a result that can still change is booked too early, and one sent once is lost with the port.
- **Cost if wrong:** a host that loses its last number can ask for nothing until it goes above it; it sees `REPEATED`.
- **Superseded by:** — (it supersedes R95, R99 and R109.)

### R118 — A stall with the light on refuses every reward until the host names it
- **Decided:** if a dose is missing and the light has not been off for at least 200 ms by then, the anomaly latches. Only `ClearAnomaly` with that
  reward's number lifts it; an open, a close and `Hello` do not. The host sends it after comparing the pump's totals, or when staff confirm.
- **Why:** the host's program opens a session by itself after a fault, so an open proves nothing. With a stuck light each
  further reward would give 2 doses unseen.
- **Cost if wrong:** the kiosk gives no reward until a person comes, as long as wl-xcon can't read the pump's totals (its XC-750).
- **Superseded by:** R122, for when the host sends `ClearAnomaly`. The latch itself stays. (It supersedes R93 for the anomaly, and R108.)

### R119 — `Stop` ends a reward and not the session
- **Decided:** a message of its own. The doses not sent are dropped at once, codes and scales go on.
- **Why:** staff must be able to end a long reward, and a close would restart the scale's numbering.
- **Cost if wrong:** none; a close still works.
- **Superseded by:** —

### R120 — After a reset the board waits 600 ms
- **Decided:** no reward until 600 ms after the start, with the light on for the last 200.
- **Why:** the up to 2 doses of the reward before the reset may still come. wl-juicer agrees that their last confirmation comes under 300 ms after the last pulse.
- **Cost if wrong:** a late dose would meet a new reward; its dark began before that reward's pulse, so it is not counted.
- **Superseded by:** — (it supersedes protocol 2's resync.)

### R122 — The host may lift the anomaly by itself
- **Decided** (by the user, 2026-12-24, in the question dialog: "Unlock by itself too"): after its wait wl-xcon may send `ClearAnomaly` without a person and
  without comparing the pump's totals. It alerts staff each time, and stops after several short rewards in a row. Unconfirmed doses count as given.
- **The numbers** (the user, 2026-12-25, as wl-xcon reports): 60 s of wait, and a stop after three short rewards in a row until a named person has checked the pump.
- **Not chosen:** the lock stays until the totals were compared or staff confirm (our advice, and what the user had approved that morning).
- **Why:** the kiosk keeps running when nobody is there.
- **On the board:** nothing changes. The latch stays, and an open still doesn't lift it, so going on is always the host's own step.
- **Cost if wrong:** with a stuck light each further reward gives up to 2 doses (about 0.13 mL) that nobody sees confirmed; with a broken fibre it gives none, and
  they are recorded as given, so the daily minimum can look met when it isn't. The alert and the stop after three bound both: with a stuck light
  about 6 unseen doses, 0.4 mL, before the stop.
- **Superseded by:** —

## The drip tray

### R121 — Undrunk water is not measured
- **Decided** (by the user, 2026-12-24: "i think a drip tray scale may be more elaborate than needed", then "Don't measure it" in the question dialog): the drip tray
  drains into a cup, and nothing weighs it. Water given counts as water received.
- **Not chosen:** a cup with marks that staff read when they empty it; the load cell under the cup, as designed.
- **Why:** it was extra evidence only. No reward limit uses it, and wl-xcon only logs its samples.
- **On the board:** nothing changes. Its converter stays fitted, because the reservoir's channel starts after it. A plug with two resistors on J13 holds it at 0 V
  (`docs/bench-day.md` step 8; our call), so that its clip flag stays clear.
- **Cost if wrong:** an animal that lets water run into the tray is recorded as having had it. The lick sensor and the camera are the only sign.
- **Superseded by:** — (it supersedes D14's weighed drip catch.)
- **Since:** board revision 2 takes the converter off (R123), so "on the board: nothing changes" and the plug with two resistors no longer hold.

## Board revision 2

Made while the circuit was changed for four reviewers' findings and for the fourth fibre, 2026-12-25 to 26
(design [`2026-12-26-carrier-revision-2-design.md`](superpowers/specs/2026-12-26-carrier-revision-2-design.md), approved by the lab owner).
The design's own decisions are not repeated here; these are what building it added. Every figure is on paper: no board exists.

### R123 — The load cell's converter leaves the board, and its channel reads 0
- **Decided:** J13, U14 and the 14 parts that served only them are gone, and their numbers are never used again
  (`carrier_sheet.BURNT_LAST`). `Scale` keeps its 13 bytes: `ch0` is always 0 and its clip flag clear. The reservoir's converter starts
  50 ms after a session opens, by itself.
- **Not chosen:** a new `Scale` without `ch0`, which wl-xcon would have to learn; starting at once, which would let the first sample
  overtake the session's opening.
- **Why:** R121: nothing weighs the drip tray. The 50 ms is the wait that revision 1's second converter gave.
- **Cost if wrong:** a drip tray scale would need a new board.
- **Superseded by:** — (it supersedes R18, R56, R121's "on the board: nothing changes" and the part of R40 to R42 on ch0.)

### R124 — U19 is a CP2105, powered by the kiosk PC alone; the Standard port reads the status
- **Decided:** the Enhanced port sends the stop light, the Standard port reads the pump's status. The chip, both its buffers and the
  status pull-up live on J14's 5 V. The pull-up becomes 1.5 kΩ (it was 1.8), and an SN74LVC1G17 (U23) stands before the chip.
- **Why:** only the Enhanced port can hold a break through Linux's driver. U19 reads LOW only up to 0.6 V, and the receiver's LOW may be 0.5 V.
  At 3.3 V, U19's lowest supply, the witness's rule allows at most 1.58 kΩ; 1.8 kΩ would fail it.
- **Cost if wrong:** with the ports taken for each other no status arrives and a stop can't be held. The test names both pins, and bring-up tries both.
- **Superseded by:** R133 in part (15 Ω before the chip's 5 V pins). It supersedes R79's chip and its supply; the port and its line stay.

### R125 — The stop light's sender: an inverter, 4.7 µF, and no soft start
- **Decided:** TXD, with 10 kΩ up to the chip's own supply, goes through an SN74LVC1G14 to the gate of an AO3400A, with 4.7 kΩ down. The LED
  gets 51 to 94 mA through 43 Ω. The capacitor at the resistor is **4.7 µF, where the plan had 10**. The fuse is J4's MF-MSMF050/24X.
- **Not chosen:** 10 µF behind a soft start, four more parts to lose the light by; a PTC of 0.14 A, whose 6.5 Ω would take 0.5 V from the LED
  and which holds only 0.12 A at 40 °C.
- **Why:** USB lets a device put 10 µF on VBUS when it is plugged in. All of it here is 8.1 µF, 8.9 at +10 %; with 10 µF it would be 13.4.
  The light changes at 9600 baud, so the USB port and 4.7 µF carry it easily.
- **Dark** in reset (the pull-up holds the inverter's input at 3.24 V or more), with the chip dead or missing (47 mV at the gate, which opens
  from 650) and without VBUS. **Not proved on paper:** what TXD does in USB suspend. The data sheet doesn't say (it is set in the chip's memory, AN721), so
  bring-up measures it.
- **Cost if wrong:** a light that comes on by itself for 3 s stops the pump: no dose is given that nobody asked for. Too little light, and the remote stop
  doesn't work, which the status line shows.
- **Superseded by:** R132: U21 is another gate, and the question of USB suspend is closed.

### R126 — R32 is 4.7 kΩ: the reward light stays dark behind a film of moisture
- **Decided:** 4.7 kΩ for 47. This is the one change in the dose path.
- **Why:** with the buffer released, a film of water from +5V to the gate lit the LED at 742 kΩ. Now it takes 35 kΩ, about 21 times as wet
  (`hardware/spice/gate_film.cir`, `tests/test_spice_gate_film.py`). The released gate sits at 36 mV instead of 0.36 V. U4 drives 1.2 mA into it, of the
  8 mA its output is specified for.
- **Cost if wrong:** none known. A film under 35 kΩ still lights it: the coating and the distances are the first defense.
- **Superseded by:** — (it supersedes R81's value; R32's place stays.)

### R127 — `WITNESS` has a pull-up of 100 kΩ, and both readers' own pulls are off
- **Decided:** 100 kΩ to +3V3; the MCU's pull was off already, the recorder's is switched off in `config.txt` (`gpio=23=ip,pn`).
- **Why:** U6's output with a cracked joint must read HIGH, a fault. Alone the pull-up gives 3.15 V; against either reader's own pull-down
  (about 36 kΩ) only 0.9 V, which reads LOW, "armed and idle". U6 sinks its 34 µA at 0.1 V.
- **Cost if wrong:** until the recorder has booted its pull-down is on, so the net protects a running kiosk only. `docs/bench-day.md` reads the pin back.
- **Superseded by:** R134 in part: 47 kΩ, to the module's supply.

### R128 — `MCU_RUN`: 10 kΩ to the module's own 3.3 V, 100 nF to GND
- **Decided:** as the design says; the supply is the module's pad B4, not the board's +3V3.
- **Why:** the pin must not be held up by a rail that rises at another moment. The RUN button and SWD still pull it low.
- **Cost if wrong:** a slow or missed start, seen at once.
- **Superseded by:** —

### R129 — GPIO23 offers the lick sensor's 38 kHz; the firmware leaves it alone
- **Decided:** GPIO23, 330 Ω, a clamp, J10 pin 4 (`LICK_MOD`), 100 kΩ to GND. The pin stays an input until the sensor is chosen.
- **Why:** the camera's infrared lamp may blind a plain sensor. The 330 Ω bounds a short to J10's 5 V to 16 mA.
- **Cost if wrong:** an unused wire.
- **Superseded by:** —

### R130 — Test pads have symbols; the fiducials are placed by the layout
- **Decided:** TP1 `DOSE_5V`, TP2 `+5V_FIB`, TP3 `WITNESS_IN`, TP4 GND, TP5 `PD_TIA`, 1.5 mm copper, not in any bill of materials. The three
  fiducials are board-only footprints, as the spark gaps are (R50), so the plan's item 9 is finished by the layout.
- **Why:** a pad carries a net and the netlist must show it. A fiducial carries none, and our schematic writer can't place a symbol without pins.
- **Cost if wrong:** TP1 is a bare spot on the reward gate. It must be covered by the coating after the bench, and TP2 kept well away from it.
- **Superseded by:** —

### R131 — A named 12 V supply, J14's cord, the camera's 5 V
- **Decided:** J4's supply is a MEAN WELL GST18E12-P1J: 12 V ±3 %, 1.5 A, double insulated, EU plug. The rule for any other: safety-isolated,
  12 V ±5 %, at most 2 A, **never 24 V**. J14's cord goes to a USB-A port of the kiosk PC. J11's 5 V comes from a USB-A plug with open wires at the
  camera's PC; the camera's own cord is bought with the camera.
- **Why:** "12 V" alone let someone fit a 24 V brick, which the fuse survives and U15 may not (2 W). J14's old line named the recorder. A USB-A end also
  keeps J14's 5 V within the 5.25 V that U19 takes; a Type-C port may give 5.5.
- **Cost if wrong:** another plug or country's version of the same supply.
- **Superseded by:** — (it corrects R79's order line.)

### R132 — The stop light needs the chip awake: U21 becomes an SN74LVC1G97
- **Decided:** lit only with TXD LOW **and** `SUSPEND_ECI` HIGH. U21: C = TXD, B = SUSPEND, A = GND. SUSPEND has 10 kΩ to GND, the data sheet's own advice.
- **Why:** nobody states what TXD does in USB suspend. SUSPEND is LOW then, and after a reset until the PC has set the chip up. While it floats in the reset itself
  it stays under 0.56 V, where U21 needs 0.84 to begin.
- **Cost if wrong:** a stop ends if the PC falls asleep during it; the pump is locked after 2 s, before that. An open SUSPEND joint means no stop and no unlock, which the
  session's `HELLO` shows. An open joint at U21's pin 3 or 6 leaves an input floating, as pin 2 of the old gate did. **The chip's one-time memory must stay as
  delivered:** it can turn SUSPEND round. A 1G98 in U21's place would light the stop light at rest.
- **Superseded by:** —

### R133 — 15 Ω between J14's 5 V and U19's supply pins
- **Decided:** R75, 15 Ω, from `+5V_USB` to `USBSER_5V`, which is REGIN, VBUS and C36 (1 µF). The light stays before it.
- **Why:** plugged into a live port, the cable and the light's 4.7 µF ring to 6.6 V at 0.3 Ω in the loop. U19's VBUS pin takes 5.8 V, and D16 clamps at 13.4. Behind 15 Ω the pins
  see 5.25 V, and at most 5.42 with twice the cable, a tired C36 and 0.15 Ω (`hardware/spice/usb_hotplug.cir`).
- **Not chosen:** 4.7 Ω (6.4 V in the bad corners at 0.3 Ω); 10 Ω (5.36, but 5.94 at 0.15 Ω); damping the bulk capacitor, which would need a part that carries the light's current.
- **Margins kept:** the light's current is unchanged. REGIN has 3.95 V at a port of 4.4. The capacitance at plug-in is still 8.1 µF.
- **Cost if wrong:** a dead U19 after a plug-in: no status and no remote stop, seen at once.
- **Superseded by:** —

### R134 — `WITNESS` is held up by the module's own 3.3 V, with 47 kΩ
- **Decided:** R71 goes from `WITNESS` to `MCU_3V3`, and is 47 kΩ.
- **Why:** on +3V3 it died with the rail: a shorted +3V3 read as "ready". Now, with the rail at 0 V, WITNESS stays at 2.68 V or more against U6's worst leakage (HIGH from 2.0). **47 kΩ is mine, not
  the reviewer's:** 100 kΩ would leave less than 0.1 V for the CM5's own leakage. U6 sinks the 73 µA at 0.1 V.
- **With one side unpowered** at most 74 µA flows, and no pin sees more than 3.4 V (the module's stand 3.63 without supply).
- **Not proved:** a +3V3 whose regulator is open but which other pins feed. Between about 1 and 2 V U6 may work and drive WITNESS to that level, which reads as nothing
  defined. Fed to 2 V or more it reads HIGH, drained to 0 V too.
- **Cost if wrong:** none beyond R127's.
- **Superseded by:** —

### R135 — The stop port stands above the 12 V plug, with its sender and U19 beside it
- **Decided:** U22 on the left edge at y 110.2, where J13 was; its post H14 7.4 mm to its right; Q5, R72, C39, C40 at its pins; U19 (CP2105) right of them, 88 mm up the board from J14,
  so that the status line and J14's pair run up the board and the stop's gate stays short.
- **Why:** `STOP_GATE` is the net a wet film or a glitch must not reach, and USB at full speed bears the longer pair. U23 drives the status line's run.
- **Cost if wrong:** a new layout. The box's wall needs a fourth cut-out for it (`hardware/carrier/floorplan.md` §8).
- **Superseded by:** —

### R136 — No copper within 3.5 mm of a screw, written into the hole's own footprint
- **Decided:** every one of the fourteen holes is `MountingHole_2.7mm_M2.5_Clear3.5mm`, which shuts the circle on all four layers. No nylon exception.
- **Why:** a rule area drawn on the board can be forgotten when a hole moves; one in the footprint can't. H1's nearest header pad is outside the circle.
- **Cost if wrong:** none known. H5 and H7 stay nylon for the IO Board under them (R66, R67).
- **Superseded by:** — (it widens R66's circle to every hole.)

### R137 — No track on In2
- **Decided:** `IN2_NETS` is empty. The +3V3 plane has no cut but the +12V pour.
- **Why:** R74 allowed four nets there because U14 could not be reached otherwise, and U14 is gone.
- **Cost if wrong:** none: the board routes without it.
- **Superseded by:** — (it retires R74, R74a and R74b; their measures stay in the judge.)

### R138 — Check E's limits, and what a dead short can draw
- **Decided:** in `hardware/power_limits.toml`, before the board was computed: 20 °C steady rise at 66 °C, least supplies from the data sheets, 260 °C for copper while a fuse opens. **Changed after a trial on
  revision 1's board:** a first figure of 25 A for the 12 V supply is gone; 8 A for 0.2 s stands, as F1's own table gives. For one review round the file
  allowed U15's enable pin 400 °C, a limit raised after the result; that is gone. The first limit stands for every place, and a place over it by Onderdonk's formula (copper that
  keeps all its heat) is computed in three dimensions, with the heat going into the pad, the pour and the laminate (`hardware/gen/neck_heat.py`). U15's enable pin is at 92 °C.
- **The fuse:** F1 is judged as warm as its place on the board, 82 °C in 66 °C air, where its sheet lets it hold 265 mA. The firmware lights one tier of the light at a time
  (`plat_light.c`) and a reset lights none, so the current is 170 mA.
- **Why:** R131 names the supply, and it can't give more than 2 A. 25 A was the figure of a supply R131 forbids.
- **Cost if wrong:** with a strong 12 V supply and a dead short beside the plug, a track could burn before F1 opens.
- **Superseded by:** —

### R139 — The labels, and the parts' names
- **Decided:** the ports read STOP, REWARD, READY LIGHT, STATUS; J14 reads **PUMP**, because "PUMP USB" has no room between J14 and the corner; J2 stays USB. A part's name is printed only where it is
  0.2 mm clear of everything and nearer to its own part than to another. All names are on the assembly drawings.
- **Why:** a name that seems to belong to the neighbor is worse than none.
- **Cost if wrong:** one looks at the drawing.
- **Superseded by:** —

### R140 — The solder mask's openings are drawn as they are to be made
- **Decided:** 0.05 mm wider than the pads on each side; 0.045 mm at J2, J14 and U15; 0.06 mm at U19, 0.038 mm at its centre pad; 0.024 mm at U2 and U20. Every web is 0.10 mm or more
  (0.102 mm at the narrowest). PCBWay is told not to widen them again, and to ask before it drops U2's or U20's web.
- **Why:** drawn 1:1, the maker's own program widens them by a rule we don't see, and a web can vanish unasked. PCBWay's table: openings 2 mil wider in normal quality, 1.5 in medium, 1 in
  high; webs of 4 mil. The CP2105's sheet asks 0.06 mm at least, the TPD2E2U06's 0.07 at most, the TPS7B81's 0.05 at most. U19's centre pad falls short of its sheet's 0.06 because it stands
  0.2 mm from the others, and U2's pads stand 0.15 mm apart, closer than PCBWay's table goes.
- **Cost if wrong:** a bridge under U2 or U20 (between the USB lines), found at the first USB test.
- **Superseded by:** —

### R141 — 1 mm round the reward's gate line, and two small ground repairs
- **Decided:** 1 mm between `DOSE_5V` and any copper that is or can be high (pours, tracks, vias, pads), and between `FIB_LED_K` and any that can be low. It is in `carrier.kicad_dru` and in the
  judge. `DOSE_5V` was laid again by hand after the search (`route_carrier.RELAID`), and `+5V`'s via at U4 moved. Less than 1 mm only where the line crosses the recorder's
  header: 0.32 mm between its pads, 0.5 mm or more beside them (floorplan §0). GND may stay near `DOSE_5V`. U19's centre pad has two ground vias; SG2's ground via is 2.4 mm from `PD_K`'s
  copper instead of 1.1.
- **Why:** at rest only 4.7 kΩ holds the line down, so one bridge to any driven line would light the reward's LED. GND holds it dark. `DOSE_MCU` or `DOSE_OE` alone lights nothing: U4 needs both.
- **Cost if wrong:** at the header, a bridge from LICK, CODE10 or the recorder's 3.3 V to the line gives a reward nobody asked for; the witness line reports it. Look there with a lens (`bringup.md` §1).
- **Superseded by:** —
