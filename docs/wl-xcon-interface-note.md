# wl-touchtrain → wl-xcon interface note: the USB bridge, protocol version 1

**Written 2026-12-06. Protocol version 1. Note revision 1.** The kiosk's carrier board has a
bridge MCU on USB. It strobes wl-xcon's event codes onto the recorder, drives wl-juicer's dose
line, streams the scale ADC and runs the room-facing status light. wl-xcon owns the port: it
implements this protocol as `dio.Card`'s first hardware form (the DIO "Hardware" form) and never
imports this repository (design spec §6.5). **This note, with its vector file, is the whole of
what this repository owes wl-xcon for the bridge.** It is written so the protocol can be built
from it alone.

The conformance test is
[`docs/bridge-vectors/protocol-v1.json`](bridge-vectors/protocol-v1.json). Every frame layout
below was read from this repository's codec (`wl_touchtrain/bridge/protocol.py`), and the vector
file is generated from that codec (`python -m wl_touchtrain.bridge.vectors --protocol`). A test
holds the file to the codec byte for byte. Where this note and the vectors disagree, the vectors
are right and this note has a bug.

The note does not cover the touch input device, the identity-sample format, or the juicer status
reader. Those are other items on spec §14's list. The derivation and the alternatives live in
[`docs/superpowers/specs/2026-12-06-wl-touchtrain-kiosk-design.md`](superpowers/specs/2026-12-06-wl-touchtrain-kiosk-design.md)
§6. This note gives only the settled contract.

Sections 1–7 answer the six conditions wl-xcon set when it accepted the bridge (spec §6.5):

| wl-xcon's condition (spec §6.5) | Answered in |
|---|---|
| 1. Versioned | §1 |
| 2. One host clock | §6 |
| 3. Dose is welfare-listed | §4 |
| 4. Failures: ack, nack, write timeout, heartbeat loss | §3, §4 |
| 5. Heartbeat period and timeout | §5 |
| 6. Scale-sample stream format | §7 |

---

## The contract

| Property | Value |
|---|---|
| Transport | USB CDC-ACM, full speed. Line coding (baud rate etc.) is ignored |
| VID:PID | `1209:0001` (pid.codes test PID, **prototype only**) |
| Product string | `wl-touchtrain bridge` |
| Serial number string | the board's serial |
| Device node | `/dev/wl-touchtrain-bridge`, by the udev rule in §1 |
| Protocol version | **1**, reported in `HelloAck.proto`. A host that does not know it refuses the device |
| Framing | COBS, each frame ended by one `0x00`; inner frame `[ver u8][type u8][seq u16][payload][crc16 u16]`, little-endian |
| Integrity | CRC-16/CCITT-FALSE over `ver` through the end of the payload |
| Largest frame on the wire | 21 bytes (`Scale`) |
| Answer deadline | every host frame is answered within **20 ms**. No answer is a fault |
| Heartbeat | host sends every **250 ms**. At **1 s** without one the MCU drops the dose enable |
| Dose pulse | **10 ms HIGH, then ≥ 50 ms LOW**, one per dose |
| Dose queue | **15** pulses, the same depth as wl-juicer's own queue |
| Re-arm after heartbeat loss | `Session(open=False)`, then `Session(open=True)` |
| Host clock | `CLOCK_MONOTONIC` for code send instants and touch stamps. `t_mcu_us` is diagnostic only |
| Scale samples | raw ADC codes, `index` counting `ADC_DRDY` edges from 0 at session open. The scale factors are in §7's table, keyed by `HelloAck.board_rev` |

---

## 1. Device and versioning

**The device.** The MCU enumerates as a USB CDC-ACM device:

- VID:PID `1209:0001`. This is pid.codes' test PID. It is for the prototype only, and other
  people's test devices may share it. A fleet needs a PID of its own, and that is a protocol
  note revision, not a new protocol version;
- product string `wl-touchtrain bridge`;
- serial number string = the board's serial. wl-xcon logs it in the session record, so a
  record says which carrier it came from.

**The udev rule.** It matches the product string as well as VID:PID, because the test PID is
shared:

```
# /etc/udev/rules.d/70-wl-touchtrain-bridge.rules
SUBSYSTEM=="tty", ATTRS{idVendor}=="1209", ATTRS{idProduct}=="0001", \
  ATTRS{product}=="wl-touchtrain bridge", SYMLINK+="wl-touchtrain-bridge"
```

Which user or group may open the node is a host deployment decision (wl-stack), not this note's.

**One process.** Only wl-xcon opens the port. This repository's bench client
(`wl_touchtrain.bench`) must never run while wl-xcon does (spec §6.5).

**The version handshake.** The host sends `Hello` as its first frame after opening the port.
The MCU answers with `HelloAck(proto, fw, board_rev)` within 20 ms:

- `proto` is the protocol version, **1**;
- `fw` is the firmware build's version number. It is logged and carries no protocol meaning;
- `board_rev` is the carrier's revision. It selects the scale-factor row in §7.

**A host that does not know `proto` must refuse the device**: it does not send another frame,
and it reports the device as down. It must also refuse in each of these cases:

- the answer decodes with error kind `bad_version`. The MCU speaks a different frame header;
- no `HelloAck` arrives within 20 ms.

**An unknown `board_rev` is not a refusal.** If `board_rev` has no row in §7's table, the host
runs, logs the raw scale codes, and does not convert them.

`HelloAck` takes the place of an `Ack` for `Hello`. It carries no `seq` field, so the host has at
most one `Hello` outstanding. The MCU does not require `Hello` before other commands: the
handshake is the host's obligation, and it is the only way the host learns `board_rev`.

**What a version is.** Protocol version 1 is the frame layout, the type and enum values, and the
behaviour in §3–§5 and §7. Any change to those is version 2. A version 2 firmware reports
`proto=2`, and a version-1 host refuses it. Clarifying this note without changing the bytes or
the behaviour is a note revision.

---

## 2. Frames

**On the wire.** A frame is `COBS(inner)` followed by one `0x00`. COBS removes every zero from
`inner`, so `0x00` appears only as the terminator. To resynchronise, a receiver discards bytes up
to and including the next `0x00`. Frames arrive back to back, and a USB read may hold part of a
frame or several frames.

**Inner frame.** All integers are little-endian:

```
offset  0      1       2..3      4..4+n-1   4+n..5+n
        ver u8 type u8 seq u16   payload    crc16 u16
```

- `ver` is `1`.
- `seq` is the sender's sequence number. The host numbers its own frames. The MCU answers with the
  host's `seq` inside the `Ack` or `Nack` payload, and that is what the host matches on. The
  header `seq` of a frame the MCU originates (`Scale`, `State`, and the header of `Ack`,
  `Nack` and `HelloAck`) is the MCU's own counter, and the host may ignore it. `Scale.index`,
  not the header `seq`, is what detects lost samples.
- `crc16` is CRC-16/CCITT-FALSE: poly `0x1021`, init `0xFFFF`, no reflection, no final XOR,
  over bytes `0 .. 3+n`. Check value: `"123456789"` → `0x29B1`.

**Types and payloads.** The `struct` format is in Python notation and is little-endian:

| Type | Direction | Name | Payload | Bytes | Fields |
|---|---|---|---|---|---|
| `0x01` | host → MCU | `Hello` | — | 0 | |
| `0x02` | host → MCU | `Session` | `<B` | 1 | `open`: 0 closed, 1 open; any other value is `bad_arg` |
| `0x03` | host → MCU | `Heartbeat` | — | 0 | |
| `0x04` | host → MCU | `Code` | `<H` | 2 | `word`: u16, `0x0000`–`0xFFFF` |
| `0x05` | host → MCU | `Dose` | `<B` | 1 | `k`: 1–15; anything else is `bad_arg` |
| `0x80` | MCU → host | `Ack` | `<HQ` | 10 | `seq` u16 (the answered frame's), `t_mcu_us` u64 |
| `0x81` | MCU → host | `HelloAck` | `<BIB` | 6 | `proto` u8, `fw` u32, `board_rev` u8 |
| `0x82` | MCU → host | `Scale` | `<IiiB` | 13 | `index` u32, `ch0` i32, `ch1` i32, `status` u8 |
| `0x83` | MCU → host | `State` | `<BB` | 2 | `flags` u8, `light` u8 |
| `0x8F` | MCU → host | `Nack` | `<HB` | 3 | `seq` u16 (the answered frame's), `reason` u8 |

Every other type value is unassigned.

**`State.flags`.** One bit per flag, bit 0 first:

| Bit | Flag | Meaning |
|---|---|---|
| 0 | `armed` | the dose enable is up |
| 1 | `session` | a session is open |
| 2 | `hb_ok` | a host heartbeat arrived within the last 1 s |
| 3 | `recorder_ok` | a `barcode_out` edge arrived within the last 2.5 s |
| 4 | `witness_fault` | wl-juicer's witness has been HIGH ≥ 1.45 s |
| 5–7 | — | always 0. A set bit is `bad_arg` |

**Enums.** Any value not listed is `bad_arg`:

| `LightPattern` (`State.light`) | | `NackReason` (`Nack.reason`) | |
|---|---|---|---|
| `0` | `OFF` | `1` | `BAD_VERSION` |
| `1` | `GREEN_SLOW` | `2` | `NOT_OPEN` |
| `2` | `AMBER_IDLE` | `3` | `NOT_ARMED` |
| `3` | `RED_FAST` | `4` | `K_RANGE` |
| | | `5` | `QUEUE_FULL` |
| | | `6` | `BAD_ARG` |

**Worked example.** `Dose(k=3)` with `seq = 1`:

```
inner  01 05 01 00 03 4b 00        ver=1 type=0x05 seq=0x0001 k=3 crc=0x004B
wire   04 01 05 01 03 03 4b 01 00
```

The CRC's high byte is zero, so COBS removes it. A decoder that skips COBS breaks on exactly
this kind of frame.

**Decoding, in this order.** The first failure names the error, and nothing after the CRC is
trusted until the CRC has passed:

| Kind | The frame |
|---|---|
| `cobs` | has no terminator, has a `0x00` before the terminator, or has a COBS code byte that runs past the end |
| `short` | is the terminator alone, or its inner frame is under 6 bytes |
| `crc` | fails the CRC |
| `bad_version` | has `ver ≠ 1` |
| `unknown_type` | has an unassigned type |
| `bad_length` | has a payload whose length is wrong for its type |
| `bad_arg` | has a field value outside the tables above |

**Conformance.** `protocol-v1.json` holds two lists:

- `valid`: 54 entries of `{"msg", "seq", "frame_hex", "inner_hex"}`. They cover every type,
  `seq` 0 and `0xFFFF`, `Code` 0 and `0xFFFF`, `Dose` 1 and 15, `Scale` at the i32 and u32
  extremes, every `NackReason` and every `LightPattern`, plus 20 seeded random messages. An
  encoder passes when it produces `frame_hex` from `msg` and `seq`. A decoder passes when it
  returns `msg` and `seq` from `frame_hex`. `inner_hex` is the frame before COBS, there to
  locate a failure.
- `invalid`: 20 entries of `{"frame_hex", "kind", "why"}`, at least two of every kind. A
  decoder passes when it rejects each frame with that `kind`.

`msg` is `{"type": <name>, <field>: <value>, ...}`. It uses the field names of the type table,
JSON booleans for `open` and the flags, and enum member names (such as `"NOT_ARMED"`) for
`reason` and `light`.

---

## 3. Commands and their answers

**Every host frame is answered within 20 ms.** The MCU answers each frame the host sends, with an
`Ack` or a `Nack` that carries that frame's `seq`. The one exception is `Hello`, answered by
`HelloAck` (§1). An answer arrives within **20 ms** of the frame.

**No answer is a fault, and so is every `Nack`.** wl-xcon treats a fault the same way every
time: trials pause and `/health` answers `down`. A fault is:

- 20 ms passing with no answer;
- any `Nack`, whatever its reason. wl-xcon never sends a frame the bridge should refuse, so a
  `Nack` always means wl-xcon's state, its pacing or its encoder has gone wrong.

Neither is retried silently. A retried `Dose` can double a reward, and a retried `Code` puts a
duplicate on the record.

| Host sends | `Ack` means | `Nack` reasons | wl-xcon's response to a `Nack` |
|---|---|---|---|
| `Session(open=True)` | the session is open, and the MCU has started the scale ADC (§5, §7) | `BAD_ARG`: a session is already open. The ADC is **not** restarted, so sample indices never silently restart | fault: host bug |
| `Session(open=False)` | the session is closed. Dose enable down, pulses not yet started discarded, ADC stopped. Also `Ack`ed when already closed | — | — |
| `Heartbeat` | the 1 s heartbeat deadline is renewed | — | — |
| `Code(word)` | the word was put on GPIO0–15 and strobed, and **the strobe has fallen** | — | — |
| `Dose(k)` | **k pulses are queued.** This is not delivery: see §4 | `NOT_OPEN`, `NOT_ARMED` | fault. No dose is issued. wl-xcon should never send a `Dose` the bridge cannot take |
| | | `QUEUE_FULL` | fault: wl-xcon's pacing (§4) has broken |
| | | `K_RANGE` | fault: host bug |
| any malformed frame (below) | — | `BAD_VERSION`, `BAD_ARG`, `K_RANGE` | fault: host bug or corrupted link |

**Codes.** A `Code` is not gated on the session. The bridge strobes any code it receives. Whether
the recorder keeps it depends on the recorder's own session (§5). Several `Code` frames may be
outstanding. They are strobed in arrival order, at least 10 µs apart, and never merged. Each one
is `Ack`ed after its own strobe falls.

**Malformed frames.** wl-xcon's encoder never produces these, so each one means a bug or a
corrupted link:

- `cobs`, `short` and `crc` failures are **dropped without an answer**. The `seq` of a frame that
  failed its CRC cannot be trusted, so the host sees silence, which is a fault.
- A frame that passed its CRC and then failed is answered with a `Nack` carrying the header's
  `seq`:
  - `bad_version` gets `Nack(BAD_VERSION)`;
  - `Dose` with `k` outside 1–15 gets `Nack(K_RANGE)`;
  - every other `unknown_type`, `bad_length` or `bad_arg` gets `Nack(BAD_ARG)`;
  - so does a well-formed MCU → host type received by the MCU.

**`t_mcu_us`.** The MCU's microsecond counter since its last reset, read when the `Ack` is sent.
It is **diagnostic only** (§6).

**Unsolicited frames.** The MCU sends a `State` whenever any of its fields changes, and at 1 Hz
otherwise. During a session it sends `Scale` frames (§7). Both arrive interleaved with answers,
so the host reads the port continuously.

**An MCU reset** leaves it closed and disarmed, with the dose line LOW throughout. USB
re-enumerates, so the port closes under wl-xcon. That is a fault. Recovery is a new `Hello` and a
new `Session(open=True)`, after which the scale index restarts at 0 (§7).

---

## 4. Dose

**Welfare.** `Dose(k)` is sent **only after `Welfare.deliver` has charged it** (wl-xcon's condition
3). This dose path is the kiosk's Pump form, and it needs the PI's welfare review before it
merges in wl-xcon.

**What the line does.** Each queued pulse drives wl-juicer's dose input HIGH for **10 ms**, then
LOW for **at least 50 ms** before the next one. One rising edge is one 50 µL dose to wl-juicer.
**10 ms HIGH and ≥ 50 ms LOW are the bridge's own choice, not a wl-juicer requirement.**
wl-juicer's input is edge-triggered, and "pulse width carries no information" to it (wl-juicer
design spec §2.1, §3). Edges that arrive faster than the pump can run are queued and delivered at
the pump's rate (its §3.1). wl-juicer's own 50 ms minimum LOW (§3.1) is a property of its
*output*: a re-trigger inhibit counted from dose completion. It does not constrain this input.
`rwd_cmd` (Pi GPIO22) is a copy of the line taken after the dose buffer, so the recorder sees the
pulse that left the board. A disabled buffer shows nothing.

**The queue holds 15 pulses**, counting the one in progress. That matches wl-juicer's own dose
queue depth (wl-juicer design spec §3.1: "Dose queue depth 15. Saturates — never wraps"). The
bridge drains its queue at up to one pulse per 60 ms. wl-juicer drains at the pump's rate: 250 ms
per dose at one revolution and 850 ms at four (the same §3.1). **The bridge cannot see wl-juicer's
queue.** Keeping wl-juicer from saturating is wl-xcon's pacing. Keep the doses `Ack`ed but not yet
witnessed at 15 or fewer.

**`Dose(k)` is answered as follows.** These checks run in order:

| Answer | When |
|---|---|
| `Nack(K_RANGE)` | `k` is outside 1–15 (§3, malformed frames). Nothing is queued |
| `Nack(NOT_OPEN)` | no session is open. Nothing is queued |
| `Nack(NOT_ARMED)` | a session is open but the dose enable is down: no heartbeat has arrived since the open, or the heartbeat deadline has passed (below). Nothing is queued |
| `Nack(QUEUE_FULL)` | pulses already queued + `k` > 15. **Nothing of this `Dose` is queued, and the pulses already queued are kept** |
| `Ack` | all k pulses are queued |

**An `Ack` means queued, not delivered.** The record of delivery is wl-juicer's witness on
`rwd_dlvr` (Pi GPIO23). A `Nack` means nothing of that `Dose` reached the line. With no answer, the
outcome is unknown: it is a fault, and the witness is the record. In every case where welfare
charged a dose that was not queued, reconciling the charge is wl-xcon's.

**Arming.** The dose enable comes up when both are true:

- a session is open, and
- a `Heartbeat` has arrived after the `Session(open=True)` was `Ack`ed.

It stays up while heartbeats keep arriving within 1 s of each other. The enable is held off in
hardware by a pull resistor, independent of the MCU, so power-up, MCU reset, Pi boot and host
boot all leave the line LOW (spec §6.5).

**Host silence** (wl-xcon's condition 4). At **1 s** without a heartbeat:

- the MCU drops the dose enable, so the line stays LOW;
- queued pulses that have not started are discarded;
- a pulse already HIGH at that instant is cut short. Whether wl-juicer counts a cut pulse is
  wl-juicer's, and its witness records what was delivered;
- every `Dose` after that is answered `Nack(NOT_ARMED)`.

Doses already in wl-juicer's own queue may still complete. They are witnessed, so they are on the
record.

**Heartbeat loss leaves the session open.** The scale ADC keeps running, and sample indices
continue. A heartbeat that arrives later does **not** re-arm. **To re-arm after a heartbeat
loss, the host sends `Session(open=False)`, then `Session(open=True)`.** A second
`Session(open=True)` while the session is still open is `Nack(BAD_ARG)` (§3). That close and
reopen is deliberate: re-arming is an explicit act, and the scale index restarts at 0 only at an
explicit open (§7).

---

## 5. Heartbeat, session, and the status light

**The heartbeat** (wl-xcon's condition 5):

- the host sends `Heartbeat` every **250 ms**;
- the MCU's timeout is **1 s**, four heartbeat periods;
- wl-xcon sends it from its service, **outside the trial loop**, so a heartbeat proves wl-xcon
  is alive and not some helper (spec §6.5);
- it is sent from the moment the port is open, whether or not a session is open. Heartbeat
  silence lights the status light red even while idle (below).

**The session:**

- `Session(open=True)` starts the scale ADC. **Sample 0 is the first `ADC_DRDY` edge after
  it.** That edge is also the first edge on the recorder's `scale_drdy` line (Pi GPIO25) after
  the open (§7);
- **send it after the recorder's session is open**, so the recorder sees every `scale_drdy`
  edge and every code of the bridge session;
- for the same reason, send `Session(open=False)` before the recorder's session closes. Close
  stops the ADC, drops the dose enable and discards pulses not yet started.

**The status light** is driven by the MCU, independent of the host (spec §10). It is reported
in `State.light`. The rule, first match wins:

| Pattern | When |
|---|---|
| `RED_FAST` | host heartbeat silent (> 1 s), **even while idle** |
| `RED_FAST` | recorder silent: no `barcode_out` edge (1 Hz, Pi GPIO17) within **2.5 s** |
| `RED_FAST` | witness fault: wl-juicer's witness HIGH **≥ 1.45 s**, **only while a session is open** |
| `RED_FAST` | session open but **disarmed**: the heartbeat was lost and the session has not been re-armed by a close and an open (§4) |
| `GREEN_SLOW` | session open and armed, everything above OK |
| `AMBER_IDLE` | otherwise: idle, no session open |

- A witness held HIGH while idle is not a fault. wl-juicer's witness reads HIGH whenever the
  pump is powered off, priming or purging (wl-juicer design spec §2.2), and staff flush between
  sessions (spec §9.4).
- 1.45 s is wl-juicer's own bound on its largest legal `T_fault` plus 50 ms: "the largest
  legal `T_fault` plus 50 ms (1450 ms)" (wl-juicer design spec §2.2.1). `T_fault` is the
  nominal dose duration + 200 ms (its §2.2). The bound covers 4 revolutions at the 300 ms per
  revolution fallback of its §5.1: 4 × 300 + 200 = 1400 ms, plus 50 ms.
- A session left open but disarmed is red, not green. The bridge will refuse every `Dose` until
  wl-xcon closes and reopens the session, and the room should see that.
- The rule never yields `OFF`. A dark light means the MCU is dead (spec §10).
- Blink timings belong to the firmware and are not part of this protocol.

**Timing constants, together:**

| Constant | Value |
|---|---|
| Heartbeat period (host) | 250 ms |
| Heartbeat timeout (MCU) | 1 s |
| Answer deadline | 20 ms |
| Dose pulse | 10 ms HIGH, ≥ 50 ms LOW |
| Dose queue | 15 pulses |
| Recorder-silent timeout | 2.5 s |
| Witness-fault threshold | 1.45 s |
| `State` sent | on change, and at 1 Hz |
| Code strobe, at the recorder | setup 1 µs, high 3 µs, hold 4 µs, ≥ 10 µs between rises |

---

## 6. Clocks

This answers wl-xcon's condition 2. The recorder's PIO count is **the** clock. Host times are
mapped onto it (spec §6.4).

- **One host clock.** Code send instants and touch stamps are both on `CLOCK_MONOTONIC`.
  wl-xcon sets the touch device's evdev clock with `EVIOCSCLOCKID(CLOCK_MONOTONIC)`, because
  evdev's default realtime clock steps under NTP.
- **Each `Code` frame's monotonic send instant** is logged beside the word's existing anchored
  wall-clock stamp, in wl-xcon's own record. wl-xcon writes the port, so only wl-xcon can take
  this stamp. Take it on the same side of the `write()` for every frame: a fit absorbs a
  constant offset, but not one that varies.
- **The clock map.** Offline, a linear fit of the recorder's strobe stamp against the host's
  send instant, over every strobe in a session, maps host monotonic time onto the recorder
  clock. Its residual is the USB jitter, and averaging over hundreds of codes removes most of
  it. Touches are then placed on the recorder clock **from their evdev kernel stamps**, not from
  the arrival of their `RESPONSE_TOUCH` code. That code stays as wl-xcon wants it, and also
  checks the fit.
- **`t_mcu_us` is diagnostic only.** It is the MCU's own counter. It restarts at an MCU reset,
  and nothing on the record is timed by it.

Neither side claims a latency figure until a `tools/` script measures the USB path on the real
host (spec §6.5).

---

## 7. Scale stream

This answers wl-xcon's condition 6. wl-xcon logs the stream per lab day as evidence of water
received.

**`Scale(index, ch0, ch1, status)`** arrives once per ADC conversion while a session is open,
at the sample rate in the table below.

- **`index`** counts `ADC_DRDY` edges from **0 at the first edge after `Session(open=True)`**.
  The same edge is wired directly to the recorder's `scale_drdy` (Pi GPIO25), so sample *n*
  has the *n*-th `scale_drdy` edge's recorder time. Each open starts a new run at 0. The ADC is
  stopped between a close and the next open, so the recorder's edges split into the same runs.
  A run reaching 2³² samples is outside this contract.
- **`ch0`**: the drip-catch load cell. **`ch1`**: the mass module's ±5 V output, through a
  divider. Both are **raw ADC codes**: the ADC's two's-complement conversion result,
  sign-extended to i32.
- **`status`** bits:

| Bit | Meaning |
|---|---|
| 0 | overrun: at least one conversion before this one was not read, so `index` has skipped |
| 1 | `ch0` clipped: the code is at the ADC's positive or negative full scale |
| 2 | `ch1` clipped |
| 3–7 | 0 in protocol 1 |

**Index gaps are fatal for alignment.** A skipped `index`, or a `Scale` count that disagrees
with the recorder's `scale_drdy` edge count for the run, marks the run **unalignable**. It is
never guessed (spec §9.3). The samples are kept as raw data, without recorder times.

**The scale factors are not on the wire.** They are properties of the board, so this table holds
them, keyed by `HelloAck.board_rev`. A new board revision adds a row and changes no frame:

| `board_rev` | ADC part | ch0 gain | reference | ch1 divider ratio | sample rate |
|---|---|---|---|---|---|
| 1 | set by part selection (plan Task 4) | set by part selection (plan Task 4) | set by part selection (plan Task 4) | set by part selection (plan Task 4) | set by part selection (plan Task 4) |

The ADC part fixes the code width *N* and the full-scale formula. Plan Task 4 states the
code-to-volts conversion with the row. For a part whose full scale is ±Vref/gain, it is
`volts at the ADC pin = code × (Vref / gain) / 2^(N−1)`. The ch1 divider ratio is
*module volts ÷ ADC-pin volts*.

**Decoding ch1 is not a linear map.** The mass module puts its validity on the same wire as its
measurement. Decode it with the mass module's band table, wl-juicer's
`docs/superpowers/specs/2026-09-19-wl-juicer-mass-module-design.md` §3.3, which governs. As
read on 2026-12-06:

| Module output | Meaning |
|---|---|
| \|v\| ≤ 0.05 V, or nothing connected | module dead, unpowered, or never fitted |
| −5.0 to −0.5 V | alive but not valid (warming up, taring, fault, mid-refill, button held) |
| −0.5 to +0.0804 V, outside the row above | guard band |
| +0.0804 to +0.1 V | valid, below zero delivered: −2 g to 0 g |
| +0.1 V | valid, zero delivered |
| +0.1 to +5.0 V | valid, 0 → 500 g delivered (~9.8 mV/g; one dose ≈ 0.49 mV) |

**ch0 converts to volts with the table, and no further.** Grams on the drip catch depend on the
individual load cell, so they come from a tare and a reference mass on that unit, not from the
board. This note supplies no grams factor for ch0. Log the raw codes.

---

## 8. GPIO map (the recorder's side)

wl-xcon drives none of these lines. They are listed so that its records and the recorder's name
the same things. The recorder is wl-xsync, which runs **unforked** on the kiosk's Pi 5 (spec
§6.1–§6.2):

| Pi GPIO | Role (recorder's name) | Source |
|---|---|---|
| 0–15 | `evt_d0`–`evt_d15` | bridge MCU: the `Code` word, all 16 bits |
| 16 | `evt_strobe` | bridge MCU |
| 17 | `barcode_out` | recorder → carrier connector; also the MCU's recorder-alive input (§5) |
| 20 | `pd1_comp` | photodiode comparator, screen-corner patch |
| 22 | `rwd_cmd` | the dose line, tapped after the dose buffer (§4) |
| 23 | `rwd_dlvr` | wl-juicer's witness, through the front end, 10 kΩ pull-up |
| 24 | `lick` | IR lick sensor |
| 25 | `scale_drdy` | the scale ADC's data-ready, wired directly (§7) |
| 27 | `cam_frame_beh` | face camera exposure output, opto-isolated |
| 18, 19, 21, 26 | spare | unwired |

**Naming `lick` and `scale_drdy`.** The names on 24 and 25 come from wl-xsync's **`kiosk` board
profile**. It is being built now on wl-sync's `board-profiles` branch, approved by the PI
2026-12-06. As read on that branch (`wl_sync/pins.py`, `KIOSK`; `docs/boards.md`), the profile:

- names `lick` on GPIO24 and `scale_drdy` on GPIO25;
- drops `pd2_comp` (21) and `cam_frame_eye` (26);
- is selected with `wl-sync record --board kiosk`.

A kiosk log's header `gpio_map` then says `lick` and `scale_drdy` where a breakout log says
`stim_trig` and `acc_trig`. The profile still captures edges on 21 and 26, recorded by GPIO
number with no name. Until that branch merges, the bench checks 24 and 25 with a scope (plan
Task 14).

---

## Why it is built this way

- **The scale factors are a table, not fields.** A gain or a reference on the wire would be
  repeated in every sample and still say nothing about the divider or the cell. Keyed by
  `board_rev`, they are written once and reviewed once. A new board adds a row without a new
  protocol version.
- **Silence is a fault, not a retry.** The commands that matter, `Dose` and `Code`, are not
  idempotent. A retry after a lost answer can double a reward or duplicate a code on the record.
  Pausing trials costs a trial; a doubled dose or a corrupted record costs more.
- **Re-arming takes a close and an open.** Heartbeat loss means wl-xcon's service stopped, or
  the link did. A service that comes back has to say so explicitly before the dose line can move
  again. Requiring a close before the open means the ADC, and so the sample index, never
  restarts without a session change.
- **`Ack` for `Code` waits for the strobe to fall.** The `Ack` then says the word is on the
  recorder's pins and the bus is free, not only that the bytes arrived.
- **The bridge's queue is wl-juicer's depth.** A full bridge queue, flushed at once into an empty
  wl-juicer queue, fits. More than that is wl-xcon's pacing (§4), because only the witness says
  what wl-juicer has done.

---

## Status

**What exists.** The frame codec (`wl_touchtrain/bridge/protocol.py`) and the vector file. They
agree byte for byte, under test, and §2 was read from that code.

**What is designed but not yet built.** Everything in §3–§5 and §7 that describes the MCU's
behaviour. The executable form will be the bridge policy (`wl_touchtrain/bridge/policy.py`, plan
Task 3) and its scenario vectors (`docs/bridge-vectors/policy-v1.json`). Where those and this
note disagree, one of them has a bug, and it is fixed before wl-xcon is told the note is final:

- the `Nack` answers to malformed frames (§3) need the codec to report the header `seq` of a
  frame that passed its CRC and then failed;
- the session and arming rules in §4 have not yet been run;
- §7's table has no values until part selection (plan Task 4).

**What has never been measured: all of it.** No carrier has been fabricated or brought up. The
20 ms answer deadline, the pulse widths, the heartbeat timeout, the strobe timing and the scale
stream are design values. The bench rows of plan Task 14 measure them. Read this note as the
designed contract, not as a measured one.
