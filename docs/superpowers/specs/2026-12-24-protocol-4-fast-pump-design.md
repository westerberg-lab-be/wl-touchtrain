# Bridge protocol 4: the fast pump, counted by its light and paced by the board

2026-12-24. **Approved by the lab owner on 2026-12-24, in the question dialog: "Approve and build".** Comments of wl-juicer and wl-xcon are in it. All of it is on paper:
no fast pump and no board exists.

## Why

wl-juicer's new pump gives a dose of about 0.065 mL in 60 ms, and doses run on without a stop. Protocol 3 would misread it: 22.5 ms of light
between two doses counts there as a glitch, and a dark under 152.6 ms as nothing. A reward of 1 mL would look like one long fault.

Source for every figure of the pump: wl-juicer's page for us, `step10b/peer-xarcade.md`, fourth version of 2026-12-24.

## Decided by the lab owner (2026-12-24, in the question dialog)

1. **Counting:** a dose counts when the light returns, only while one of ours is outstanding, and only if the dark and light times fit.
   Doses run on without a stop. The times are measured on the first real board before any animal uses it.
2. **Pacing:** the board keeps one dose waiting ahead. After a stop at most 2 more doses come, about 0.13 mL.
3. **Most doses in one command:** 153, about 10 mL. Until the dose has been weighed it may be 0.0725 mL, so the board takes 137 at most.

## Approaches

- **A. The board knows the whole reward: number, doses asked for, sent and confirmed.** The host asks once and gets one result. Chosen.
- **B. The host paces, dose by dose.** The bridge stays simpler, but each step crosses USB and an operating system, and must react within
  30 ms. A late host would slow each reward.
- **C. Send all doses to the pump at once, as now.** Up to 15 could come after a stop. The owner decided against it.

## A reward, on the board

1. **Accepted** only if: `k` is 1 to 137, a session is open and armed, no reward is running, nothing is outstanding, the light has been on
   for more than 200 ms, no anomaly is latched, and `k` fits into the minute limit.
2. Pulse 1 at once, pulse 2 after 60 ms (10 ms high, at least 50 ms low). Then one pulse for each confirmation. **Never more than 2
   outstanding.** The confirmation is certain after 18 ms of light. The pause between pulses can hold a pulse back to about 45 ms after the light's
   return, past the 30 ms at which the pump runs fastest. That only slows the pump: it never loses or adds a dose.
3. **It ends** in one of three ways, and only once nothing is outstanding or 300 ms have passed without a confirmation:
   - **Done:** all were confirmed.
   - **Stalled:** 300 ms without a confirmation, counted from the later of the last confirmed rise and the sending of the oldest outstanding
     pulse. The unsent doses are dropped and never sent later, also when the light returns.
   - **Stopped:** by `Stop`, which leaves the session open so that codes and scales go on; or the session or the port was closed; or the
     heartbeat stopped for 1 s. The unsent doses are dropped at once, and the board
     goes on counting. A stop works at any moment of a reward: 137 doses take about 9 s, and heartbeats go on all that time.
4. What was sent and not confirmed is **unknown**: it is added to `unwitnessed`, never called given or not given.
5. **A stall that is not at least 200 ms dark is unexplained, and latches:** every reward is refused until `ClearAnomaly` names the stalled reward. The pump
   goes dark for at least 3.4 s after a missing dose, so light at that moment has another cause: our pulse never arrived, a flicker hid a dose
   that was given, or the light is stuck on. With a stuck light every further reward would give 2 doses unseen. **Opening or closing a
   session or the port does not clear it,** since the host's program reconnects by itself. It sends `ClearAnomaly` only after comparing the
   pump's own totals, or when staff confirm. *(Changed the same evening by the owner: it may do so by itself, R122.)* A reset of the board forgets the latch, so the host keeps it too.
6. **No reward is given twice.** Numbers only rise, also across the host's restarts. A number that is not above the last one seen since the
   board started gets `Nack(REPEATED)`. 0 is never used.

## Counting

The line is read every 0.1 ms. A dark ends at a rise once the light has lasted **18 ms**; a shorter light belongs to the dark. The rise
counts as a dose if a pulse of ours is outstanding, the dark began after the oldest of them was sent, and the dark lasted at most **300 ms** and at least:

| Dark at least | When |
|---|---|
| 70 ms | the first dose after the pump's rest: 16 doses since the motor last stood still for 45 ms |
| 60 ms | the light before this dark lasted more than 30 ms |
| 55 ms | the pulse was sent after the last rise |
| 30 ms | otherwise |

The highest that applies holds.

**When the rest is due may be in doubt.** If our pulse comes 35 to 50 ms after a rise, the board can't know whether the motor stood still for
45 ms and the count of 16 began again. It then keeps both counts, and asks for the 70 ms only where they agree, until the motor has surely
stood still again. Otherwise it would refuse a real dose and report a false stall. With the usual reaction, under 30 ms, this doesn't happen.

**What doesn't fit is told, not hidden.** During a reward the board counts the darks and the lights of a wrong length. The host then knows to
distrust the count.

A dark of 500 ms or more is never a dose, and `witness_fault` shows it for as long as it lasts. It doesn't latch: PRIME, PURGE, arming and the
pump's own recovery look like that too.

**After a reset of the board** a previous reward's 2 doses may still come. Nothing is accepted until the light has been on for 200 ms, and at
least 600 ms have passed. That is enough: the last confirmation comes under 300 ms after the last pulse. The request output stays low through a
reset and the start, by its hardware pull-down, since 3 ms of light on it can count as a dose; a bench-day step checks it.

## The minute limit

At most **275 doses in any 60 s**, 20 mL at 0.0725 mL a dose. A reward that doesn't fit is refused whole. The board counts pulses sent, in
seconds, and rounds against the reward. It forgets them at a reset; the pump keeps its own limit, which no reset of ours clears.

Both limits, 137 and 275, are constants of the firmware. A command can't change them. After the weighing they become 153 and 306 in a new
build, and that change goes to the owner first.

## Frames (version 4)

| Type | Change |
|---|---|
| `Session` | `open` u8 only. Turns per dose are gone: the pump's preset is wl-xcon's to check on the status line |
| `Dose` | `reward` u32, the host's own number, and `k` u8 |
| `HelloAck` | adds `most_doses` u8 and `most_a_minute` u16, so that the host knows them, and `boot` u32: a random number drawn at each start of the board |
| `Stop` (new, `0x06`) | no payload. Ends the running reward; with none running it does nothing. `Ack` either way |
| `ClearAnomaly` (new, `0x07`) | `reward` u32. Refused with `WRONG_REWARD` unless it names the reward that latched it |
| `State` | adds `unsent` u8. `owed` is 0 to 2 |
| `Reward` (new, `0x84`, board to host) | the result of an accepted reward, below |
| `Nack` | new: `BUSY` 10 (a reward is running), `MINUTE_LIMIT` 11, `REPEATED` 12, `WRONG_REWARD` 13. Gone, and never used again: `QUEUE_FULL` 5, `REVS_UNKNOWN` 8 |

`Dose` is checked in this order: `K_RANGE`, `NOT_OPEN`, `NOT_ARMED`, `REPEATED`, `BUSY`, `JUICER_NOT_READY`, `MINUTE_LIMIT`.

**`Reward`** is final: it is sent once, when no more doses of that reward can come. The last one is sent again after each `HelloAck`, so a
result isn't lost with the port; with `reward` 0 if there was none since the board started. A refused reward has no result: its `Nack` is the whole answer.

| Field | |
|---|---|
| `boot` u32, `reward` u32 | which reward, of which start of the board |
| `asked`, `sent`, `confirmed` u8 | `sent` less `confirmed` is unknown |
| `end` u8 | `DONE` 1, `NOT_CONFIRMED` 2 (stalled with the light on), `WENT_DARK` 3 (stalled in the dark), `CLOSED` 4 (by the host), `NO_HEARTBEAT` 5, `PORT_CLOSED` 6, `STOPPED` 7 (by `Stop`) |
| `odd_darks`, `odd_lights` u8 | of a wrong length during the reward; they stop at 255 |
| `ready` u8 | whether the light was on and no anomaly latched when the result was made (the 200 ms before a next reward are not over then) |
| `first_sent_us`, `last_confirmed_us` u64 | on the board's clock; 0 if there was none |

Unchanged: the framing, codes, scales, heartbeat, lights, the opening of the port and the lost-message numbers (R112 to R114). The vectors of
versions 1 to 3 stay frozen. Version 4 replaces 3 on the board; no board will speak both.

**Calibration.** wl-xcon weighs a fixed part per reward and a part per dose, through this board. A new weighing is needed if one of these
changes: the pulse and its gap (10 and 50 ms), how many doses wait ahead (one), the 18 ms of light before the next pulse, or the pump's
preset. The note will list them, and the firmware's version number changes with each.

**All times and limits are named constants in one place.** The pump's real starting force may still lengthen some darks by 10 to 20 ms, or
call for its slower preset.

## What goes

The dose windows and fault times by turns, the 35, 60 and 350 ms rules, the resync, and the explaining darks (R78, R91, R92, R96, R105, R106
and parts of R95 to R102). The rulings stay on the record, marked as replaced.

## Parts, and how each is shown to be right

1. **The model** (`witness.py`, `policy.py`) and new vectors: each rule above has a named case, and random runs.
2. **The C core,** held to the model tick by tick, as now.
3. **The pump in `board_sim.c`** follows wl-juicer's table: run-on, late commands, the rest, the 3.4 s and one retry. *(The lock is not simulated.)*
4. **Planted faults:** false flashes and dark flickers of every length at every moment of a dose, lost and doubled pulses, a stuck light, and late pulses that leave the rest in doubt. The
   board may confirm fewer doses than were given, **never more**, and never have more than 2 outstanding. *(Corrected the same day: with a false flash of 18 ms or more, late in a dark, 3 can be at the pump for some ms. Never more than was asked for.)*
5. **The bench client, the rehearsal, the interface note (revision 10) and the bench-day steps.** The bench day measures every time in the
   table with the real pump and weighs the dose.

## Not in it

wl-xcon's totals, welfare charges and largest reward; what a screen shows staff; the recorder.

## Comments, both of 2026-12-24

- **wl-juicer:** two counts while the rest is in doubt, no latch on a long dark, 600 ms after a reset are enough.
- **wl-xcon:** the result's fields, one final result, never a second time, `Stop`, and `ClearAnomaly` in place of an open. Its check of the
  pump's totals needs the status line at the kiosk (its XC-750, not built): until then a person has to clear the latch.
