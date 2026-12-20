# Protocol 2: the bridge paces wl-juicer by its witness (design draft)

**Status: APPROVED by the owner on 2026-12-19 (ruling R80), with §4.2 strict and §4.4 (a)
(ruling R78).** Written 2026-12-16
against wl-juicer's fibre interface draft at `9e935a2` (origin/wl-juicer-build, Step 9o's merge; itself a draft
awaiting the PI's welfare review) and wl-juicer's queue answers of 2026-12-14, as corrected on
2026-12-16. Sections marked
**[owner]** are welfare choices only the owner makes. Sections marked **[proposal]** are this
repository's calls, with reasons, for the owner to correct.

*Updated 2026-12-20, when protocol 2 was built:* §4.1 and §4.7 follow R77 and R79 (the carrier's
fibre receivers and its MCP2221A, not a fibre board at the box wall), and §4.4 follows wl-juicer's
Step 9p, read in its draft at `d0b9144` (a latched stall holds the queue). What was built is in
the interface note, revision 7, and in rulings R89–R105.

*Updated 2026-12-21, after the final review:* strict acceptance as first built did not deliver
what §4.2 and §4.4 promised, since the line reads ready with doses still owed. Ruling R106 makes
it true by requiring nothing owed and nothing queued; §4.2 and §4.4 carry notes. What was built
is in the interface note, revision 8.

## 1. Why

wl-juicer's queue holds 15 requests and drops any past that with no trace on the witness (its
spec §3.1; fibre draft §6). Under protocol 1 the bridge `Ack`s every `Dose` it pulses, so a request
that wl-juicer drops is recorded by wl-xcon as given. wl-xcon paced by a timer, and wl-juicer's
Step 9n pump made that timer wrong. wl-juicer also queues requests while it is faulted, disarmed,
priming or purging, and delivers them when ARM returns, late and with no link to the trial that
earned them (its answers of 2026-12-14; fibre draft §6).

## 2. Decided (the PI's decisions, as wl-xcon relayed them on 2026-12-14)

- The kiosk paces wl-juicer by witnesses, not by a timer. The bridge keeps the count of requests
  sent but not yet witnessed, and refuses with `Nack(QUEUE_FULL)` a `Dose(k)` that would take it
  past 15.
- The kiosk sends no `Dose` while `State.witness_fault` is set. It warns and records the reward as
  not given. That lands with the switch to protocol 2.
- wl-xcon asks, and the PI concurs, that the bridge also refuse whenever wl-juicer is not ready,
  if the witness can say so. It can: fibre draft §9, option A.

## 3. What wl-juicer's witness gives a reader (fibre draft §3.1, §6, §9 at 9e935a2)

- **Lit is armed and idle; dark is a dose, a fault, disarmed, off, or a cut fibre.** At the
  bridge's input, as today, LOW is lit.
- **A completed dose** is dark for at least `min_dose` and less than `T_fault`, after more than
  35 ms lit. Lit pulses of 35 ms or less inside dark (the configuration announcement) never end a
  dark interval.
- `min_dose` and `T_fault` depend on the box's revolutions per dose: 152.6 / 448.9 / 745.2 /
  1041.5 ms and 500 / 800 / 1100 / 1400 ms at 1–4 (wl-juicer spec, Step 9n table).
- **Ready:** lit for more than 60 ms. It is not proof that the queue is empty.
- **Queue empty (resync):** lit for more than 350 ms since the later of the last dark and the last
  request sent.
- **The queue is cleared only by wl-juicer's power-on reset.** A fault, a disarm, PRIME and PURGE
  hold it. Requests sent while the line is dark are queued, not refused.

## 4. The design

### 4.1 The count [proposal]

The bridge keeps three numbers:

- **`queued`:** pulses it has accepted and not yet started (protocol 1's queue);
- **`owed`:** pulses whose lit edge has gone out, less completed doses witnessed (fibre draft §9
  rule 1). "Sent" is the pulse's leading edge, which is what wl-juicer's timing bounds count from.
  This repository has asked wl-juicer to say so in its §9 (finding m-1);
- **`witnessed`:** a running total of completed doses this session, which `State` reports so
  that wl-xcon can log it.

**The cap.** `Dose(k)` is `Nack(QUEUE_FULL)` when `queued + owed + k > 15`. The bridge's own
queue is then bounded by the same 15.

**Revolutions.** The decoder needs `min_dose` and `T_fault`, so it needs the box's revolutions per
dose. wl-xcon already has them from wl-juicer's calibration in the session snapshot (interface
note §4). **Proposal:** `Session(open=True)` carries `revs` (1–4). The bridge refuses an open
without a valid one, and the decoder uses it for that session.

- **Whether `revs` matches the box is wl-xcon's check, not the bridge's.** With a wrong `revs`
  the decoder runs on the wrong windows: at 1 against a box set to 4, every dose reads as a fault,
  and the reverse counts faulted doses as completed. The bridge cannot see the box's setting.
  wl-xcon compares its calibration against the status line's `cfg=<N>rev` at open and refuses a
  mismatch (wl-xcon's review of 2026-12-16). At the kiosk the status fibre ends at an
  HFBR-2412TZ on the carrier, which feeds the carrier's own MCP2221A USB-serial chip on its
  second USB-C to the kiosk PC; wl-xcon reads it as a serial port (rulings R77, R79; interface
  note §9). *(Written against option A of `docs/fiber-options.md`, a fibre board at the box
  wall; R77 chose the carrier instead.)*
- *Not chosen:* decoding the configuration frame on the bridge. The frame runs only while
  disarmed, so a bridge reset mid-session would not see it until the next disarm.
- *Not chosen:* using the widest window (152.6 ms to 1450 ms) for every preset. At one revolution
  that would count a 600 ms faulted dose as a completed one.

### 4.2 Not ready [proposal]

`Dose` is answered with a new **`Nack(JUICER_NOT_READY)`** whenever any of these holds:

1. **the witness is dark and `owed` is 0, with no pulse of ours in flight.** Darkness that we did
   not ask for cannot be a dose (fibre draft §3, §6), so it is a disarm, a fault, PRIME or PURGE,
   or the box being off. This reads at once, not after 1.45 s;
2. **the witness has been dark for `T_fault` or more**, timed across lit pulses of 35 ms or less
   (fibre draft §9 rule 3) (`witness_fault`, at the session's preset
   rather than the fixed 1.45 s);
3. **since a dark interval that was not a completed dose, the line has not yet been lit for more
   than 60 ms** (draft §9: ready).

While doses we asked for are being delivered (dark with `owed > 0`, shorter than `T_fault`), the
bridge keeps accepting up to the cap. Each such request is held by wl-juicer and starts within its
re-trigger gap.

**Decided: strict** (the owner, 2026-12-19, ruling R78). The bridge accepts a `Dose` only while
the witness has been lit for more than 60 ms, so rule 3 above becomes "unless the line has been
lit for more than 60 ms". The rest of this paragraph is the choice as it was put.

*Note (2026-12-21, ruling R106):* lit for more than 60 ms did not mean "no dose under way". The
line stays lit for up to about 195 ms after a request during a stalled start, and reads ready in
the configuration frame's lit terminator while the box still holds earlier requests (fibre draft
§6, §9 rule 2 at `d0b9144`). As first built, the bridge accepted a `Dose` in both, with doses
owed. R106 adds two conditions, nothing owed and nothing queued, so the bridge accepts a `Dose`
only while the line reads ready **and** every pulse it sent has been witnessed or written off:
one reward at a time, which is what the owner chose strict for. The cap of §4.1 stays, and is
never reached.

**[owner] Strict or lenient.** Option 4.2 above is lenient. A strict bridge would accept a `Dose`
only while the line is lit for more than 60 ms, so a request is never added while a dose is under
way. Strict means fewer requests are left in the box when a dose ends in a fault (§4.4), at the
cost of bursts: a burst must be sent at once, while the box is idle.

### 4.3 Resync, and when the count disagrees [proposal: fibre draft §9 rule 4 at 9e935a2]

wl-juicer's rule 4 was rewritten after this repository's finding I-1. The bridge implements it as
written:

On **lit for more than 350 ms since the later of the end of the last dark and the leading lit
edge of the last pulse sent** (the timer restarts at every pulse), the box's queue is empty:

- **`owed` is 0:** nothing to do.
- **`owed` is above 0, and no higher than the lowest it has been since the end of the last dark
  interval that was not a dose and lasted at least `min_dose`:** that dark explains the difference.
  Such a dark is a fault, a disarm (an MCU reset, the IWDG or the boot loader included), a
  power-up, a bridged run, or the dark the session began in (draft §6). `owed` is set to 0 and
  added to `State`'s `unwitnessed` counter: delivered or not, never doses and never "lost".
- **Otherwise** (no such dark since the last resync, or `owed` above that lowest value): the
  witness has lost doses silently, for example a stuck-lit witness, a far end that reads lit, a
  dead reward link, or a drop at the full queue. The bridge **latches `witness_anomaly`, refuses
  every `Dose` (`Nack(JUICER_NOT_READY)`) until the session is closed and reopened**, and shows it
  on the light.

**Why 350 ms:** a re-arm with doses held can stay lit for up to about 320 ms before its first dose
goes dark (draft §6). **What it guarantees** (draft §4): a stuck-on witness stops the bridge within
15 pulses of the failure, or after the first if pulses are more than 350 ms apart.

### 4.4 A witness that never comes [owner]

Under 4.1–4.3, a dose that is owed and never witnessed is not forgotten. It stays in `owed` until
a resync or the session ends. What happens to it in the box depends on why the line is dark
(wl-juicer's corrected queue answers of 2026-12-16, read from its sequencer's gate equations, at
3edcce1 and 1274040):

- **A disarm** (the DIP switch, the float switch, low battery, PRIME, PURGE, the park) **holds**
  the queue, and the box delivers it on re-arm, possibly minutes later. Only a power cycle clears
  it.
- **A dose fault** (a stall latched by a jammed head or a dead encoder) **holds it too**, since
  wl-juicer's Step 9p. The draft at `d0b9144` (§0, Step 9p): "`ARM_GATE_X = RUN_PERMIT · PARK_N ·
  STALL_N`, so **a latched stall holds the queue** until `PRIME`, the status line reads `armed=0`,
  and the witness reads disarmed", and "**a stalled dose's remainder is abandoned, never
  resumed**". The requests queued at the stall run after the `PRIME`'s re-arm, as after any
  disarm (its §6). The abandoned remainder is never witnessed, so a resync writes it off as
  unwitnessed. *(Written at 3edcce1 and 1274040, this bullet said a dose fault did not hold the
  queue: the start gate had no stall term, so queued doses kept starting into the jam, or were
  delivered unwitnessed with a dead encoder. The draft says of fix round 5's C-1 that it "was
  true until this step, and is corrected throughout".)*
- **The bridge sends nothing more in either case** once the line has been dark for `T_fault`
  (§4.2 rule 2). So what reaches the box after a fault is at most what was already owed: up to
  15, less what was witnessed. *(Since R106, at most the last accepted `Dose`'s `k`.)*
- **wl-juicer's hardware hold is built** (its BL-45, Step 9p, at `d0b9144`): the stall latch
  closes the ARM gate, so a dose fault holds the queue like a disarm, and a dose part-given at the
  stall is ended there, its remainder abandoned (above). The bridge's behaviour does not depend on
  it: the send-stop at `witness_fault` (R99) and the resync (§4.3) work either way.

**Decided: (a)** (the owner, 2026-12-19, ruling R78), with strict acceptance (§4.2), so what a
fault can leave in the box is at most the last reward's `k`. *(Note, 2026-12-21: that premise was
false of strict acceptance as first built, which could accept a `Dose` with doses still owed
(§4.2's note); the true bound was then what was owed plus `k`, up to 15. Ruling R106 makes the
premise true: a `Dose` is accepted only with nothing owed or queued.)* The choice as it was put:

- **(a)** accept it as it is: record the doses owed at a fault as **unwitnessed, delivered or
  not**, and each witnessed dose after a disarm as **late** (wl-xcon's records);
- **(b)** require staff to power-cycle wl-juicer after any fault or disarm with doses owed, so the
  queue is cleared before re-arming. The bridge refuses `Dose` until it sees the power-up pattern;
- **(c)** use the strict mode of §4.2. Requests are then added only while the box is idle, so the
  number owed at a fault is at most the last reward's `k`.

These combine with wl-juicer's proposed hold, which would turn every dose fault into the disarm
case.

### 4.5 Restarts [proposal]

- **Bridge reset:** `owed` is unknown, so the bridge refuses `Dose` (`JUICER_NOT_READY`) until a
  resync: lit for more than 350 ms with nothing sent since the reset. Requests a previous
  firmware run left in the box will have drained by then, or the line stays dark.
- **wl-juicer power cycle:** the queue is cleared, and the line is dark for longer than `T_fault`
  and then shows the boot-time frame. 4.3's second case zeroes `owed` and reports it as `unwitnessed`.
- **Session close:** protocol 1 clears the bridge's own `queued`. `owed` is not cleared, because
  those requests are in wl-juicer. The next session's first `Dose` is still bounded by the cap and
  the ready rule.

### 4.6 What goes over the link [proposal]

Protocol 2 changes bytes, so it is a new protocol version (interface note §1).

- `HelloAck.proto` is 2.
- `Session(open=True)` gains `revs` u8.
- `Nack` gains the reasons `JUICER_NOT_READY` and `REVS_UNKNOWN`.
- `State` becomes `<BBBIHQ`, 17 bytes, in this order: `flags` u8, `light` u8, `owed` u8,
  `witnessed` u32, `unwitnessed` u16, `last_witness_us` u64. `last_witness_us` is the bridge's time of the
  last completed dose's end (its light returning), on the same clock as `Ack`'s u64, so wl-xcon's
  record does not rest on when the frame arrived. It is 0 before the first. `flags` keeps bits 0–4
  and adds `juicer_ready` at bit 5 and `witness_anomaly` at bit 6. (Proposed; the interface note
  fixes it.)
- **`Ack` still means queued** (note §4: "An `Ack` means queued, not delivered"). The k pulses are
  in the bridge's queue, and a close or a heartbeat loss can still clear them before they go out.
  Delivery is shown only by `witnessed` rising.
- **One version at a time.** There is one prototype kiosk, and its bridge is flashed with the
  firmware that matches the wl-xcon it runs with. wl-xcon speaks only version 2 and refuses a
  version 1 bridge.
- `State` is sent on any change, as today, so each witnessed dose produces a `State` within a
  tick.

New vector files (`protocol-v2.json`, `policy-v2.json`) are generated from the oracle, as for
version 1. The C core is held to them by the same tests.

### 4.7 Hardware

Nothing changes for the count. The bridge already reads the witness at GPIO19 through its Schmitt
buffer (`firmware/target/pins.h`). Since R77 the witness fibre ends on the carrier, at an
HFBR-2412TZ with a 680 Ω pull-up, whose SN74LVC1G17 output fans to the MCU's GPIO19 and to the
recorder's `rwd_dlvr` (Pi GPIO23). The bridge's input keeps its present levels: LOW is lit. The
status fibre ends at a second HFBR-2412TZ feeding the carrier's MCP2221A, on its own USB-C
(R79). *(Written against option A of `docs/fiber-options.md`, a fibre board at the box wall,
which R77 did not choose.)*

## 5. Not in this design

- Status serial `why` and `armed` (fibre draft §9 option B) are read by wl-xcon, not the bridge.
- wl-xcon's own pacing code, and its welfare-listed changes, are wl-xcon's to make and the PI's to
  approve.

## 6. Open, for the owner

1. ~~§4.2: lenient or strict~~ Strict (R78).
2. ~~§4.4: late delivery after a fault~~ (a), accept and mark (R78).
3. ~~Approve the design~~ Approved (R80). A plan follows.

wl-xcon also reviews §4.6, the bytes it must implement.
