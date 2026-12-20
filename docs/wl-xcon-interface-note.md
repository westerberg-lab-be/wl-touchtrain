# wl-touchtrain → wl-xcon interface note: the USB bridge, protocol version 1

**Written 2026-12-06. Protocol version 1. Note revision 6** (2026-12-19: the carrier's links to
wl-juicer are fibre, not copper (rulings R77, R79). §9 is new: **the juicer status port**, the
carrier's second USB-C, an MCP2221A CDC port at 115200 8N1, no inversion, whose line format is
wl-juicer's. §8's `rwd_dlvr` row now says the witness is a fibre receiver, and Status is brought up
to date. No byte or behaviour of the bridge changed, so the protocol version stays 1. Revision 5,
2026-12-14: wl-juicer's Step 9n
pump changes its drain rate, so §4 quotes the new rate and §5 the new reason for 1.45 s, which
is unchanged; §8 names the recorder as a CM5 (ruling R65); Status says the carrier is routed.
No byte or behaviour changed, so the protocol version stays 1. Revision 4, 2026-12-07: restart recovery. A
newly opened port can find the bridge's session open, even armed with a previous process's
pulses running, so after `HelloAck` the host closes before its first open (§1, §4, ruling R62);
§3's `BAD_ARG` row says so; Status gains the known gaps that are candidates for protocol 2. The
bridge's behaviour is unchanged and was already this: the note now tells the host about it. No
byte changed, so the protocol version stays 1. Revision 3, 2026-12-07: Status brought up to
date; the contract's scale row points to §7 for the index rule; §5's strobe row gives minimums and
the built values; §8 names the lines from wl-sync's merged `kiosk` profile. No byte or behaviour
changed, so the protocol version stays 1. Revision 2, 2026-12-06: §7's scale row filled
from part selection; §3's deadline split into the bridge's guarantee and the host's threshold;
dose counts only; automatic re-arm; the first heartbeat after reset; a started pulse always
completes (ruling R24); `State.armed` defined (R27); Status. No byte changed. R24 changes only when
the dose line falls after a loss or a close; the wire and the host-visible counts are unchanged,
so the protocol version stays 1). The kiosk's carrier board has a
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

The note does not cover the touch input device or the identity-sample format. Those are other items
on spec §14's list. The juicer status reader is §9: a second port that is not the bridge. The derivation and the alternatives live in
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
| Answer deadline | the bridge answers every host frame within **20 ms** of the host's `write()`. The host's fault threshold is a wl-xcon setting, larger, and unmeasured (§3). Answers are matched by `seq` |
| Heartbeat | host sends every **250 ms**. At **≥ 1 s** without one the MCU disarms and clears its queue; a pulse already started completes (§4) |
| Dose pulse | **10 ms HIGH, then ≥ 50 ms LOW**, one per dose. The bridge carries **dose counts only**; volume comes from wl-juicer's calibration (§4) |
| Dose queue | **15** pulses, the same depth as wl-juicer's own queue |
| Re-arm after heartbeat loss | heartbeats resumed, then `Session(open=False)`, then `Session(open=True)`. wl-xcon may do it automatically (§4) |
| Newly opened port | `Hello`, then `Session(open=False)` before the first `Session(open=True)`: the port can find a session left open, even armed (§1, §4) |
| Host clock | `CLOCK_MONOTONIC` for code send instants and touch stamps. `t_mcu_us` is diagnostic only |
| Scale samples | raw ADC codes, numbered by `index`: §7 says what it counts, where each run's 0 is, and how it pairs with `scale_drdy` edges. The scale factors are in §7's table, keyed by `HelloAck.board_rev`. On board revision 1, ch0 and ch1 come from two ADCs (§7) |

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
- no `HelloAck` arrives within the host's answer threshold (§3).

**An unknown `board_rev` is not a refusal.** If `board_rev` has no row in §7's table, the host
runs, logs the raw scale codes, and does not convert them.

`HelloAck` takes the place of an `Ack` for `Hello`. It carries no `seq` field, so the host has at
most one `Hello` outstanding. The MCU does not require `Hello` before other commands: the
handshake is the host's obligation, and it is the only way the host learns `board_rev`.

**Close before the first open (ruling R62).** After `HelloAck`, and before its first
`Session(open=True)` on a newly opened port, the host sends `Session(open=False)`. A close is
always `Ack`ed, open or not (§3), so this costs one round trip and cannot fault. It is needed
because **a newly opened port can find the bridge's session open**. Opening or closing the port
does not reach the bridge's policy: when the host raises DTR, the firmware only empties its USB
buffers and its frame splitter (`firmware/target/usb.c`, `usb_poll`). Nothing but a
`Session(open=False)` or an MCU reset closes the session (§3). So a wl-xcon that restarts
without a reset finds whatever the last process left:

- **a session left open and disarmed**, if heartbeats stopped for 1 s or more (§4). An open
  sent straight after `HelloAck` is `Nack(BAD_ARG)`, which §3 makes a fault, and wl-xcon would
  stay faulted;
- **a session left open and armed**, with up to 15 of the previous process's pulses in its
  queue, counting one that may be HIGH, if heartbeats resumed within 1 s (a fast restart, or
  a second process). A host that then heartbeats and doses without an open inherits that
  session and its queue: its own `Dose` is `Ack`ed on top of pulses it never sent.

The close discards the pulses not yet started; a pulse already HIGH completes and is
witnessed (§4). `HelloAck` cannot say which case the host is in, and the rule does not ask
it to: the host closes unconditionally. `State`, which arrives on change and at 1 Hz, reports
`session` and `armed` for the log. The reference host is this repository's bench client:
`_open_session` in `wl_touchtrain/bench.py` sends the close before every open. The tests are
the restart tests in `tests/test_policy.py` and, for the bench client,
`test_open_on_a_port_a_previous_process_left_open_closes_first` in `tests/test_bench.py`.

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
| 0 | `armed` | the bridge is **accepting `Dose`** (§4). This is not the `DOSE_OE` line: for up to 10 ms after a heartbeat loss or a close, `armed` is 0 while `DOSE_OE` stays up to finish a pulse already started |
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

**Every host frame is answered.** The MCU answers each frame the host sends, with an `Ack` or a
`Nack` that carries that frame's `seq`. The one exception is `Hello`, answered by `HelloAck`
(§1).

**20 ms is the bridge's guarantee, not the host's threshold.** The bridge's answer arrives within
**20 ms**, measured from the host's `write()` of the frame. That budget covers the USB path both
ways as well as the MCU, and no one has measured the USB path on the kiosk's host (§6). So the
time after which wl-xcon declares a missing answer a fault is **a wl-xcon setting**, with a
default larger than 20 ms. It is **unmeasured** until a host round-trip script measures the real
path (spec §6.5), and the setting should say so where it is defined. A late answer that the host
has already declared missing stays a fault.

**Answers are matched by `seq`, not by order.** Several frames may be outstanding, and the
contract does not promise that answers arrive in the order the frames were sent: a `Heartbeat`'s
`Ack` may overtake a `Code`'s, whose `Ack` waits for its strobe to fall. The host matches each
`Ack` or `Nack` to its frame by `seq`. (The policy oracle, `policy.py`, happens to answer in
frame order today: it sends a `Code`'s `Ack` at the start of the next tick, before that tick's
frame is answered. A host that relies on the order is relying on that accident.)

**No answer is a fault, and so is every `Nack`.** wl-xcon treats a fault the same way every
time: trials pause and `/health` answers `down`. A fault is:

- the host's answer threshold passing with no answer;
- any `Nack`, whatever its reason. wl-xcon never sends a frame the bridge should refuse, so a
  `Nack` always means wl-xcon's state, its pacing or its encoder has gone wrong.

Neither is retried silently. A retried `Dose` can double a reward, and a retried `Code` puts a
duplicate on the record.

| Host sends | `Ack` means | `Nack` reasons | wl-xcon's response to a `Nack` |
|---|---|---|---|
| `Session(open=True)` | the session is open, and the MCU has started the scale ADC sequence: the ch0 ADC now, the ch1 ADC after the ch0 ADC's first conversion (§5, §7) | `BAD_ARG`: **a session is already open; close first.** The ADC is **not** restarted, so sample indices never silently restart. A session can be open when the port is newly opened (§1), so a host that follows §1's close-before-open rule never sees this | fault: host bug (the open was sent without the close §1 requires) |
| `Session(open=False)` | the session is closed and disarmed. Pulses not yet started are discarded, a pulse in progress runs to its full 10 ms and `DOSE_OE` drops when it falls (§4), and the ADCs are stopped. Also `Ack`ed when already closed | — | — |
| `Heartbeat` | the 1 s heartbeat deadline is renewed, and an open session not yet armed is armed, unless its heartbeat loss has latched (§4) | — | — |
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

**An MCU reset** leaves it closed and disarmed, with the dose line LOW from the reset on. A
pulse HIGH at the reset is cut by the hardware pull-down, and that one dose is ambiguous (§4).
USB
re-enumerates, so the port closes under wl-xcon. That is a fault. Recovery is a new `Hello`, the
close §1 requires, and a new `Session(open=True)`, after which the scale index restarts at 0
(§7).

**A port closed and reopened without an MCU reset** changes nothing on the bridge: its session,
its arming and its queue are as the last process left them (§1). The host's recovery is the
same sequence: `Hello`, `Session(open=False)`, `Session(open=True)`.

---

## 4. Dose

**Welfare.** `Dose(k)` is sent **only after `Welfare.deliver` has charged it** (wl-xcon's condition
3). This dose path is the kiosk's Pump form, and it needs the PI's welfare review before it
merges in wl-xcon.

**What the line does.** Each queued pulse drives wl-juicer's dose input HIGH for **10 ms**, then
LOW for **at least 50 ms** before the next one. **One rising edge is one dose to wl-juicer**:
nominal 50 µL ("One rising edge → one dose of 50 µL", wl-juicer design spec §3).
**10 ms HIGH and ≥ 50 ms LOW are the bridge's own choice, not a wl-juicer requirement.**
wl-juicer's input is edge-triggered, and "pulse width carries no information" to it (wl-juicer
design spec §2.1, §3). Edges that arrive faster than the pump can run are queued and delivered at
the pump's rate (its §3.1). wl-juicer's own 50 ms minimum LOW (§3.1) is a property of its
*output*: a re-trigger inhibit counted from dose completion. It does not constrain this input.
`rwd_cmd` (Pi GPIO22) is a copy of the line taken after the dose buffer, so the recorder sees the
pulse that left the board. A disabled buffer shows nothing.

**The bridge carries dose counts only.** Nothing in this note or on the bridge fixes the volume
a dose delivers. wl-juicer's dose size "is a calibration constant (§9), set by DIP switches,
recorded in the session snapshot" (wl-juicer design spec §3), and its §9 opens: "Volume = dose
count × µL/dose". Revolutions per dose are field 2 of wl-juicer's configuration announcement
(its §2.2.1), on the witness line. So wl-xcon takes **µL per dose and revolutions per dose from
wl-juicer's calibration in the session snapshot**, and counts doses here and witnessed pulses on
the record.

**The queue holds 15 pulses**, counting the one in progress. That matches wl-juicer's own dose
queue depth (wl-juicer design spec §3.1: "Dose queue depth 15. Saturates — never wraps"). The
bridge drains its queue at up to one pulse per 60 ms. wl-juicer drains at the pump's rate: one
dose per 346.7 ms at one revolution (2.88 doses/s), and 1.56, 1.06 and 0.81 doses/s at two,
three and four (the same §3.1, since wl-juicer's Step 9n, `3edcce1`). **The bridge cannot see wl-juicer's
queue.** Keeping wl-juicer from saturating is wl-xcon's pacing. Keep the doses `Ack`ed but not yet
witnessed at 15 or fewer.

**`Dose(k)` is answered as follows.** These checks run in order:

| Answer | When |
|---|---|
| `Nack(K_RANGE)` | `k` is outside 1–15 (§3, malformed frames). Nothing is queued |
| `Nack(NOT_OPEN)` | no session is open. Nothing is queued |
| `Nack(NOT_ARMED)` | a session is open but not armed: no heartbeat has arrived since the open, or the heartbeat deadline has passed (below). Nothing is queued. This holds even while a started pulse is still finishing |
| `Nack(QUEUE_FULL)` | pulses already queued + `k` > 15. **Nothing of this `Dose` is queued, and the pulses already queued are kept** |
| `Ack` | all k pulses are queued |

**An `Ack` means queued, not delivered.** The record of delivery is wl-juicer's witness on
`rwd_dlvr` (Pi GPIO23). A `Nack` means nothing of that `Dose` reached the line. With no answer, the
outcome is unknown: it is a fault, and the witness is the record. In every case where welfare
charged a dose that was not queued, reconciling the charge is wl-xcon's.

**Arming.** *Armed* means the bridge accepts `Dose` (and `State.armed` reports it). The bridge
is armed when both are true:

- a session is open, and
- a `Heartbeat` has arrived after the `Session(open=True)` was `Ack`ed.

It stays armed while heartbeats keep arriving within 1 s of each other. The dose buffer's enable,
`DOSE_OE`, follows *armed*, with one exception: when the bridge disarms while a pulse is HIGH,
`DOSE_OE` stays up until that pulse falls (below). The enable is held off in
hardware by a pull resistor, independent of the MCU, so power-up, MCU reset, Pi boot and host
boot all leave the line LOW (spec §6.5).

**Host silence** (wl-xcon's condition 4). At **1 s** without a heartbeat:

- the MCU disarms: `State.armed` goes to 0 and every `Dose` after that is answered
  `Nack(NOT_ARMED)`;
- the queue is cleared at once: pulses that have not started are discarded and never start;
- **a pulse already HIGH is not cut.** It runs its full 10 ms, and `DOSE_OE` drops on the tick
  that pulse falls. With no pulse HIGH, `DOSE_OE` drops at once.

**A started pulse always completes** (ruling R24). The same rule holds at `Session(open=False)`.
Every edge the bridge sends is a full 10 ms pulse, so wl-juicer's opto input sees each one
unambiguously, and **wl-juicer counts that dose and delivers it**. wl-xcon's reconciliation
should expect it: a dose `Ack`ed before the loss or the close whose pulse had started is
delivered and **will be witnessed**. The doses still queued on the bridge are not. The next
pulse after a re-arm still waits 50 ms LOW from that pulse's fall.

**Only an MCU reset can cut a pulse.** A power loss, a RUN-pin reset or a watchdog reset
releases the dose buffer's enable and input to their hardware pull-downs, so a pulse HIGH at
that instant ends early. **That one dose is ambiguous**: wl-juicer may or may not have counted
it, and its witness on `rwd_dlvr` decides. The record is the witness, as it is for every dose.

Doses already in wl-juicer's own queue may still complete. They are witnessed, so they are on the
record.

**Heartbeat loss leaves the session open.** The scale ADCs keep running, and sample indices
continue. A heartbeat that arrives later does **not** re-arm. **To re-arm after a heartbeat
loss, the host sends `Session(open=False)`, then `Session(open=True)`.** A second
`Session(open=True)` while the session is still open is `Nack(BAD_ARG)` (§3). That close and
reopen is deliberate: re-arming is an explicit act, and the scale index restarts at 0 only at an
explicit open (§7).

**The host may re-arm automatically.** No person is required. wl-xcon may close and reopen on
its own, and logs each re-arm with its reason (the heartbeat loss it recovers from). **It must
resume heartbeats first.** The loss deadline runs from the last heartbeat (§5), so an open sent
while heartbeats are still silent is lost again on the MCU's next tick, and stays disarmed. The
order is: heartbeats running again, then `Session(open=False)`, then `Session(open=True)`, then
the next `Heartbeat`, which arms.

**A newly opened port can find the bridge armed** (ruling R62). Neither closing the port nor
a host process ending disarms the bridge: only a heartbeat loss, a close or an MCU reset does.
A wl-xcon that restarts and resumes heartbeats within 1 s of the last process's last one finds
that process's session still armed, **with its pulses still running**: up to 15, counting one
that may be HIGH. So **the host follows §1: after `HelloAck`, and before its first
`Session(open=True)` on a newly opened port, it sends `Session(open=False)`**, which is always
`Ack`ed. That close discards the queued pulses, and the one HIGH completes (above). After a
loss it is the same close as the re-arm order above. For reconciliation, the doses the previous
process had `Ack`ed are its own: the new process never saw those `Ack`s, and the witness on
`rwd_dlvr` is the record of which were delivered.

---

## 5. Heartbeat, session, and the status light

**The heartbeat** (wl-xcon's condition 5):

- the host sends `Heartbeat` every **250 ms**;
- the MCU's timeout is **1 s**, four heartbeat periods;
- wl-xcon sends it from its service, **outside the trial loop**, so a heartbeat proves wl-xcon
  is alive and not some helper (spec §6.5);
- it is sent from the moment the port is open, whether or not a session is open. Heartbeat
  silence lights the status light red even while idle (below).

**The first heartbeat after reset.** Before any heartbeat has arrived since the bridge's power-up
or reset, the host has never been heard, and the light is `RED_FAST`. A `Session(open=True)` in
that state is accepted and gets **1 s from the open for its first heartbeat**. No contact has
been lost yet, so the open is not refused. Arming still needs a heartbeat after the open (§4).
**Once any heartbeat has been seen, the loss deadline runs from the last heartbeat alone**,
whenever the session was opened: while a session is open, a gap of **≥ 1 s** since the last
heartbeat latches the loss (§4). A heartbeat exactly 1 s after the last one is late.

**The session:**

- `Session(open=True)` starts the scale ADCs. **Sample 0 is the first conversion of the
  session's own ch1 run**, at least 49 ms after the open. §7 says how to find its edge on the
  recorder's `scale_drdy` line (Pi GPIO25);
- **send it after the recorder's session is open**, so the recorder sees every `scale_drdy`
  edge and every code of the bridge session;
- for the same reason, send `Session(open=False)` before the recorder's session closes. Close
  stops the ADCs, disarms and discards pulses not yet started. A pulse in progress completes
  its 10 ms first (§4).

**The status light** is driven by the MCU, independent of the host (spec §10). It is reported
in `State.light`. The rule, first match wins:

| Pattern | When |
|---|---|
| `RED_FAST` | host heartbeat silent (**≥ 1 s** since the last one, or none since the bridge's reset), **even while idle** |
| `RED_FAST` | recorder silent: no `barcode_out` edge (1 Hz, Pi GPIO17) within **2.5 s** |
| `RED_FAST` | witness fault: wl-juicer's witness HIGH **≥ 1.45 s**, **only while a session is open** |
| `RED_FAST` | session open but **disarmed**: the heartbeat was lost and the session has not been re-armed by a close and an open (§4) |
| `GREEN_SLOW` | session open and armed, everything above OK |
| `AMBER_IDLE` | otherwise: no session open; or a session open and waiting for its first heartbeat after the open (neither armed nor disarmed by a loss) |

- A witness held HIGH while idle is not a fault. wl-juicer's witness reads HIGH whenever the
  pump is powered off, priming or purging (wl-juicer design spec §2.2), and staff flush between
  sessions (spec §9.4).
- 1.45 s is wl-juicer's own bound on its largest legal `T_fault` plus 50 ms: "the largest
  legal `T_fault` plus 50 ms (1450 ms)" (wl-juicer design spec §2.2.1). `T_fault` is the
  nominal dose duration + 200 ms (its §2.2). The bound covers 4 revolutions at the published
  300 ms revolution (its §3.1, since its Step 9n): 4 × 300 + 200 = 1400 ms, plus 50 ms.
- A session left open but disarmed is red, not green. The bridge will refuse every `Dose` until
  wl-xcon closes and reopens the session, and the room should see that.
- The rows are in the order of `wl_touchtrain/bridge/light.py`, which is the rule's executable
  form.
- The window between an open and its first heartbeat is amber only if a heartbeat has been heard
  since reset. Before any heartbeat, the first row already makes it red.
- The rule never yields `OFF`. A dark light means the MCU is dead (spec §10).
- Blink timings belong to the firmware and are not part of this protocol.

**Timing constants, together:**

| Constant | Value |
|---|---|
| Heartbeat period (host) | 250 ms |
| Heartbeat timeout (MCU) | 1 s |
| Answer deadline (the bridge's guarantee, from the host's `write()`) | 20 ms |
| Dose pulse | 10 ms HIGH, ≥ 50 ms LOW |
| Dose queue | 15 pulses |
| Recorder-silent timeout | 2.5 s |
| Witness-fault threshold | 1.45 s |
| `State` sent | on change, and at 1 Hz |
| Code strobe, at the recorder | minimums: setup ≥ 1 µs, high ≥ 3 µs, hold ≥ 4 µs from the rise, ≥ 10 µs between rises. Built: setup 1.5 µs, high 3.5 µs, hold 9 µs, 10.5 µs between rises, at PIO clock divider 75 (0.5 µs a cycle at the RP2350's 150 MHz; `firmware/target/code_out.pio`, `tests/test_code_out_pio.py`). The hold is 9 µs at the minimum period; with no word queued the word stays on the pins until the next one |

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

**`Scale(index, ch0, ch1, status)`** arrives once per ch1-ADC conversion while a session is open,
at the sample rate in the table below.

- **`index`** counts the ch1 ADC's conversions in the session's own run, **from 0 at its
  first**. Each conversion's `ADC_DRDY` falling edge is wired directly to the recorder's
  `scale_drdy` (Pi GPIO25), so sample *n* has the recorder time of the run's *n*-th edge (the
  pairing rule below). Each open starts a new run at 0. A run reaching 2³² samples is outside
  this contract.
- **`ch0`**: the drip-catch load cell. **`ch1`**: the mass module's ±5 V output, through a
  divider. Both are **raw ADC codes**: the ADC's two's-complement conversion result,
  sign-extended to i32.
- **On board revision 1, the two channels come from two ADCs** (the table below). `ADC_DRDY`,
  and so `index` and `scale_drdy`, belong to the **ch1** ADC. **`ch0` in sample *n* is the ch0
  ADC's most recent completed conversion when the *n*-th edge arrives.** The ch0 ADC converts at
  20 SPS, so about twelve consecutive samples carry the same `ch0`. Its conversion ended up to
  about 50 ms before that sample's edge, and it has no recorder time of its own. The drip catch
  is read at a session's start and end (spec §9.3), so a held value is enough. At each open the
  bridge starts the ch0 ADC first and starts the ch1 ADC only after the ch0 ADC's first
  conversion, so sample 0 already carries a `ch0`.
- **`status`** bits:

| Bit | Meaning |
|---|---|
| 0 | overrun: at least one ch1-ADC conversion before this one was not read, so `index` has skipped |
| 1 | `ch0` clipped: the code is at the ADC's positive or negative full scale |
| 2 | `ch1` clipped |
| 3–7 | 0 in protocol 1 |

**Pairing `scale_drdy` edges with `index`, offline.** Count falling edges only. A session's
first ch1 edge is the first `scale_drdy` falling edge at least 30 ms after its
`Session(open=True)` send instant, mapped onto the recorder clock as in §6. wl-xcon logs that
instant as it does each `Code`'s. Pair index *i* with the *i*-th falling edge from there,
counting that edge as 0. Edges after the session's last index are strays: at most two per close
(or MCU reset), all within 1 ms after the bridge acts on it, and never between a session's index
0 and its last index. The 30 ms has margin both ways. The bridge starts the ch1 ADC only after
the ch0 ADC's first conversion, so index 0 comes at least 49 ms after it acts on the open. It
acts on a frame within the 20 ms answer deadline, so a previous close's strays end at most
21 ms after the open's send instant.

**Index gaps are fatal for alignment.** A skipped `index`, or a run whose edges from its first
through its last index's do not number that index + 1, marks the run **unalignable**. It is
never guessed (spec §9.3). The samples are kept as raw data, without recorder times.

**The scale factors are not on the wire.** They are properties of the board, so this table holds
them, keyed by `HelloAck.board_rev`. A new board revision adds a row and changes no frame:

| `board_rev` | ADC part | ch0 gain | reference | ch1 divider ratio | sample rate |
|---|---|---|---|---|---|
| 1 | ch0: TI **ADS1220**; ch1: TI **ADS131M02**. Both 24-bit two's complement | **128** (ch1 at gain 1) | ch0: the load cell's own excitation, **ratiometric** (+3.3 V nominal); ch1: the ADS131M02's internal **1.2 V** | **4.98** nominal, measured per board | **250 SPS** (ch1 ADC, sets `index`); ch0 updates at **20 SPS** |

Every value is from `hardware/datasheet-params.toml`: the parts' values from their datasheet
tables, and the divider (82.5 kΩ / 22.1 kΩ, ratio 4.98) from its `[design]` table. The reasons are in
`hardware/part-selection.md` §4. Sources:

- ADS1220: TI SBAS501D (revised May 2026). Gain and data rate: §6.5 and Table 7-1. Reference
  inputs: §6.3 and §9.1.3. Code format: §8.5.2, Equation 15 and Table 8-6.
- ADS131M02: TI SBAS853A (revised April 2021). Internal reference 1.2 V: §6.5. Rate: Table 8-2,
  OSR 16384 at 8.192 MHz. Code format: §8.5.1, Equation 10 and Table 8-10. Input impedance:
  §8.3.3, Equation 4.

**ch0 to grams.** The code is a fraction of the excitation, so the reference value cancels:

    bridge ratio (V/V) = code / (128 × 2^23)                  (ADS1220 Eq. 15, gain 128)
    volts at the ADC pin = code × V_exc / (128 × 2^23)        (V_exc ≈ 3.3 V, not needed)
    grams = (code − code_tare) × grams_per_code

`grams_per_code` and `code_tare` belong to the individual load cell: **calibrated per cell, and
recorded in the session snapshot**. This note sets no number for them. The clip codes are
7FFFFFh and 800000h (Table 8-6). Log the raw codes.

**ch1 to mass-module volts.**

    volts at the ADC pin = code × 1.2 / 2^23                  (ADS131M02 Eq. 10, gain 1)
    module volts = volts at the ADC pin × r

*r* is *module volts ÷ ADC-pin volts*. The divider is 82.5 kΩ over 22.1 kΩ, and the lower leg is
loaded by the ADC's input impedance. The datasheet gives that impedance as a typical only:
330 kΩ by Equation 4, 300 kΩ in §6.5. With it, *r* is 4.98 to 5.01. **The board's own *r* is
measured at bring-up** (plan Task 14) and recorded against the board's serial number, which
wl-xcon logs with the session (§1). Until a board is measured, use 4.98. ±5 V from the module
reaches the pin as about ±1.0 V, inside the ±1.2 V full scale. The clip codes are 7FFFFFh and
800000h (Table 8-10).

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

**ch0's grams are the cell's, not the board's.** They come from a tare and a reference mass on
that unit, recorded in the session snapshot, as above.

---

## 8. GPIO map (the recorder's side)

wl-xcon drives none of these lines. They are listed so that its records and the recorder's name
the same things. The recorder is wl-xsync, which runs **unforked** on the kiosk's CM5, on its IO
Board (spec §6.1–§6.2 and ruling R65):

| Pi GPIO | Role (recorder's name) | Source |
|---|---|---|
| 0–15 | `evt_d0`–`evt_d15` | bridge MCU: the `Code` word, all 16 bits |
| 16 | `evt_strobe` | bridge MCU |
| 17 | `barcode_out` | recorder → carrier connector; also the MCU's recorder-alive input (§5) |
| 20 | `pd1_comp` | photodiode comparator, screen-corner patch |
| 22 | `rwd_cmd` | the dose line, tapped after the dose buffer (§4) |
| 23 | `rwd_dlvr` | wl-juicer's witness: a fibre receiver (HFBR-2412TZ) with a 680 Ω pull-up to `+3V3`, then an SN74LVC1G17 (ruling R77) |
| 24 | `lick` | IR lick sensor |
| 25 | `scale_drdy` | the scale ADC's data-ready, wired directly (§7) |
| 27 | `cam_frame_beh` | face camera exposure output, opto-isolated |
| 18, 19, 21, 26 | spare | unwired |

**Naming the lines.** The names come from the recorder's **`kiosk` board profile**, merged on
wl-sync's origin/main (read at `72da929`: `wl_sync/pins.py:213-221`, `KIOSK`; `docs/boards.md`).
The profile names `barcode_out` 17, `pd1_comp` 20, `rwd_cmd` 22, `rwd_dlvr` 23, `lick` 24,
`scale_drdy` 25 and `cam_frame_beh` 27, beside the fixed `evt_d0`–`evt_d15` and `evt_strobe`.
It leaves 21 and 26 unnamed (`docs/boards.md:29-40`), and it is selected with
`wl-sync record --board kiosk` (`docs/boards.md:84`). The design spec calls the recorder
wl-xsync; the command that runs today is wl-sync's.

A kiosk log's header `gpio_map` says `lick` and `scale_drdy` where a breakout log says
`stim_trig` and `acc_trig`. The recorder still captures edges on 21 and 26, by GPIO number
with no name (`docs/boards.md:42-45`). A reader names an edge from its own segment's
`header.gpio_map`, never from `wl_sync.pins.GPIO_MAP` (`docs/boards.md:76-77`). The bench
checks every named line on the recorder: [`docs/bench-day.md`](bench-day.md) step 3 checks the
map, and its later steps count each line's edges by name.

---

## 9. The juicer status port

wl-juicer's status line does **not** come through the bridge. It has its own USB port on the
carrier, so it keeps flowing if the bridge firmware stops (ruling R79).

| Property | Value |
|---|---|
| Where | the carrier's **second USB-C**, J14, to the kiosk PC. The bridge's is J2 (§1) |
| Chip | a Microchip **MCP2221A** (U19), a USB-UART bridge with its own USB descriptor; the bridge firmware is not involved |
| Transport | a USB **CDC-ACM** port on the host (`cdc_acm`, a `/dev/ttyACM<n>`) |
| Line coding | **115200 baud, 8N1**, as wl-juicer's contract §10 item 5 states |
| Inversion | **none.** Mark (idle) is a dark fibre and space is lit, so the receiver's DATA is a normal UART: "No inversion is set" (contract §11) |
| Line format | **wl-juicer's**, the ASCII `JUICER seq=<u32> armed=<0\|1> why=... cfg=<text> *HH` line of wl-juicer's own `docs/wl-xcon-interface-note.md` §3, ended `\r\n`. The carrier forwards bytes and adds none |
| Config field | `cfg=<N>rev,<air\|noair>,<float\|nofloat>`, N from 1 to 4, or `bad:<steps>`. A host reads **`cfg=<N>rev`** to know the box's dose preset |
| Fail-safe | an unpowered or dark status receiver reads HIGH (mark), so the port is silent, not noisy (contract §2.2, §11) |
| Power | the receiver's `+5V_FIB` is the carrier's, from `+12V` (R82). The MCP2221A is self-powered at 3.3 V |

**What the port is not.** It is not `/dev/wl-touchtrain-bridge` (§1): it has no frames, no COBS and
no heartbeat. wl-xcon opens it as it opens a serial port on a rig. The carrier's own bridge ignores
it, and loses nothing when it is unplugged.

**Finding it.** The MCP2221A enumerates with Microchip's descriptors. Nothing in the carrier's design
programs them (`hardware/part-selection.md` §17), so a host that needs a stable name writes a udev rule on
the **USB port path**, not the serial number: two MCP2221A boards on one host would otherwise be
told apart only by their order.

**Timing.** A host that stamps each line on arrival keeps the ±250 ms alignment of §7 with the
witness record (contract §11). The line has no timestamp of its own.

**Checked where.** `docs/bench-day.md` steps 12b (enumeration, the lines, the CM5 USB power cycle)
and 12c (the receiver's LOW at the MCP2221A's input). None of this has been run on a board.

**Sources.** wl-juicer's `docs/fiber-interface-draft.md` and `docs/wl-xcon-interface-note.md`, both
read at `origin/wl-juicer-build` `d0b9144` (2026-12-20): contract §2.2, §10 item 5, §11; the line, §3
of its note. Rulings R77, R79 and R82 of this repository.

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

As of note revision 6 (2026-12-19).

**Built and tested** (this repository, under `pytest`):

- the frame codec, `wl_touchtrain/bridge/protocol.py`, and its vector file
  `docs/bridge-vectors/protocol-v1.json`. They agree byte for byte, and §2 was read from that
  code;
- the post-CRC `seq` on errors: a frame that passed its CRC and then failed is reported with its
  header's `seq` and type, so it is `Nack`ed with that `seq` (§3);
- the policy oracle, `wl_touchtrain/bridge/policy.py` with `light.py`: every rule of §3–§5 and
  §7's index counting, as one pure function of state and inputs;
- its scenario vectors, `docs/bridge-vectors/policy-v1.json`, generated from the oracle and held
  to it by a test;
- the C core, `firmware/core/bridge_core.c`: built for the host and held to both vector files, to
  a random differential run against the oracle, and to a decode fuzz, also under AddressSanitizer
  and UBSan (`tests/test_c_core.py`). Cross-compiled for the RP2350's Cortex-M33, it calls no
  float or allocator routine and has no recursion;
- the firmware, `firmware/target/`: it builds with pico-sdk 2.x to a UF2 (`firmware/README.md`,
  "Build"). It runs only in tests and simulation: its pure platform C (`plat_*.c`: the frame
  splitter, the rings, the header seq, the ADC start sequence, the sample pairing, the light) on
  the host, plain and under the sanitizers (`tests/test_plat.py`); the code-strobe PIO program in
  an instruction-level simulator, against §5's strobe row and wl-sync's capture
  (`tests/test_code_out_pio.py`); and the policy boundary as a static check
  (`tests/test_target_boundary.py`);
- the bench client, `wl_touchtrain/bench.py` (`python -m wl_touchtrain.bench`): a host of this
  note, tested against a fake bridge on a pty that answers as the oracle does
  (`tests/test_bench.py`). It closes before every open, so it meets §1's restart rule, and
  the restart cases are pinned against the oracle (`tests/test_policy.py`, ruling R62).

**Known gaps, candidates for protocol version 2.** Each would change the behaviour of §3–§5,
so each is a version 2 change, not a note revision (§1):

- **Disarm on DTR drop.** Today the bridge ignores the port closing (§1): only a heartbeat
  loss, a close or a reset disarms it, and a restart that resumes heartbeats within 1 s
  inherits an armed session. Disarming when DTR falls would end a dead process's session at
  once. The §1 close-before-open rule is needed either way.
- **A refused code word is invisible to the host** (ruling R64, deferred to protocol 2). If the
  code PIO ever refuses a word, the firmware latches `tt_code_fault` and shows `RED_FAST` on the
  light (`firmware/target/main.c:135`), but `State.light` reports the core's pattern, not the
  pattern shown, and the core still `Ack`s that `Code` (`firmware/README.md:178`, "Platform
  faults"). The record lacks a code that the host was told was strobed, and only the recorder
  shows it. The refusal is never expected (the PIO is done with a word 5 µs after the put, and
  the core hands at most one per 100 µs tick), so protocol 1 leaves it as a known gap.

**The valid frame vectors are codec-valid, not behaviour-valid.** A frame in
`protocol-v1.json` decodes, but it is not necessarily a frame the bridge would accept in every
state. Behaviour is in `policy-v1.json`.

**Designed and routed, not built:** the carrier board, in its fibre revision (R77: the reward,
witness and status links to wl-juicer are fibre, §9). Its parts are chosen (`hardware/part-selection.md`,
which filled §7's row, and §17 for the fibre parts), its schematic is drawn, and it is placed
(`hardware/carrier/floorplan.md`; 89 × 135.5 mm after R84). It is routed, with its fabrication files in
`hardware/carrier/fab/`, but not ordered or fabricated; a person orders it and brings it up
(`hardware/carrier/bringup.md`). Where the oracle, the C core and this
note disagree, one of them has a bug, and it is fixed before wl-xcon builds on it.

**Measured: nothing.** No carrier has been fabricated or brought up, and the firmware has not run
on an RP2350. The 20 ms answer guarantee, the pulse widths, the heartbeat timeout, the strobe
timing, the scale noise and the ch1 divider ratio are design values, and the built strobe values
above are simulated. The bench day measures them ([`docs/bench-day.md`](bench-day.md)). Read this
note as the designed contract, not as a measured one.
