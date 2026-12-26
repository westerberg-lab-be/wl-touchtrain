# wl-xarcade → wl-xcon interface note: the USB bridge, protocol version 4

**Written 2026-12-06. Protocol version 4. Note revision 21, 2026-12-26.** Protocol 4 is for wl-xreward's
fast pump, which gives a dose of about 0.065 mL in 60 ms and runs doses on without a stop
(design [`2026-12-24-protocol-4-fast-pump-design.md`](superpowers/specs/2026-12-24-protocol-4-fast-pump-design.md),
approved by the lab owner on 2026-12-24). What changed for a host:

- **A reward has a number, and one final result.** `Dose(reward, k)` asks for 1 to 137 doses at once. The
  bridge paces them, counts them by the pump's light, and sends one `Reward` when no more of them can
  come. No number is given twice (§4).
- **`Stop`** ends a reward and leaves the session open. **`ClearAnomaly`** is the only thing that lifts the
  refusal after a reward that stalled with the light on; an open no longer does (§4).
- **At most 275 doses in any 60 s.** A reward that doesn't fit is refused whole.
- `Session` has no `revs`. `HelloAck` tells the limits and a number of the board's start (§1).
- `QUEUE_FULL` and `REVS_UNKNOWN` are gone; `BUSY`, `MINUTE_LIMIT`, `REPEATED` and `WRONG_REWARD` are new (§3).

Revision 11, the same day, changes no byte and no behaviour. It answers wl-xcon's nine points on revision 10: when an unanswered `Dose` counts as never
accepted, no number used again, the minute that can be 61 s, `ready`, the latch, the port's lock and the firmware's number (all in §4, the lock in §1).

Revision 12, the same day, changes no byte either: `ch0` is not connected on the kiosk, since the drip tray has no scale (§7).
Revision 13 adds three scenarios that wl-xcon found missing (the 55 ms, and both ends of the minute) and says why the doubt about the motor's stand has none (§4).
Revision 14 changes no byte: protocol 4 supports the pump's preset `q250` only (§4, §9).
Revision 15 changes no byte: the fast pump's status line begins with `XREWARD` (§9).
Revision 16 changes no byte: what a host does after the pump has restarted (§4).
Revision 17 changes no byte: after a review, it corrects how a session is opened again (a heartbeat comes first: §1, §3), where missing doses show
(`confirmed` under `sent`, whatever `end` says: §3), what `REPEATED` doesn't say (§3, §4), and "never accepted" (§4), and says how long a `Reward` can take (§4).
It also has the lab owner's new decision: the host may send `ClearAnomaly` by itself (§4, R122).
Revision 18 changes no byte: the numbers for that, 60 s and three (§4). Nor does revision 19: the pump no longer locks after missing doses (§4).
Nor does revision 20: `fw` can't be set for a single build any more, and 0 is never a kiosk's (§1).
Revision 21 changes no layout and no time: the carrier board is at **revision 2**, so `HelloAck.board_rev` is **2** (§7 has its row, and so do the
policy vectors, where it is the only value that changed). **The pump's USB port is another chip with two ports, and one of them stops and unlocks the pump (§9).** It has no load cell's converter: `ch0` is always 0 and never clipped. For `ch1` nothing changes.

Protocol 3 was never run by a host, and wl-xcon goes straight to version 4. The framing, the codes, the
scale stream, the heartbeat, the closing of the port and the numbering of the bridge's messages
(R112–R114) are as in revision 9. The earlier revisions' own summaries are in this file's history
(`git log -p docs/wl-xcon-interface-note.md`; revision 9 at `b88a94b`).

**Every time of the pump's light in this note is from paper** (wl-xreward's page for this repository, fourth
version of 2026-12-24). No fast pump and no board exists. The lab owner's condition: the times are measured
on the first real board before any animal uses it (`docs/bench-day.md`, step 13a).

The kiosk's carrier board has a bridge MCU on USB. It strobes wl-xcon's event codes onto the recorder,
drives wl-xreward's dose line and counts its doses, streams the scale ADC and runs the room-facing status
light. wl-xcon owns the port: it implements this protocol as `dio.Card`'s first hardware form (the DIO
"Hardware" form) and never imports this repository (design spec §6.5). **This note, with its vector files,
is the whole of what this repository owes wl-xcon for the bridge.** It is written so the protocol can be
built from it alone.

The conformance test is
[`docs/bridge-vectors/protocol-v4.json`](bridge-vectors/protocol-v4.json). Every frame layout
below was read from this repository's codec (`wl_xarcade/bridge/protocol.py`), and the vector
file is generated from that codec (`python -m wl_xarcade.bridge.vectors --protocol`). A test
holds the file to the codec byte for byte. The bridge's behaviour is
[`docs/bridge-vectors/policy-v4.json`](bridge-vectors/policy-v4.json): 67 scenarios, tick by
tick, generated from the policy oracle (`wl_xarcade/bridge/policy.py`,
`python -m wl_xarcade.bridge.vectors --policy`). Where this note and the vectors disagree, the
vectors are right and this note has a bug. The files of versions 1 to 3 are frozen byte for byte.

**To try a host without hardware:** `make -C firmware/host sim`, then `firmware/host/build/board_sim PORT`.
It is the board's own C core with a simulated fast pump behind a pseudo-terminal, and it can lose the
pump's pulses, jam the pump, reset and unplug itself ([`docs/rehearsal.md`](rehearsal.md)).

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
| Product string | `wl-xarcade bridge` |
| Serial number string | the board's serial |
| Device node | `/dev/wl-xarcade-bridge`, by the udev rule in §1 |
| Protocol version | **4**, reported in `HelloAck.proto`. A host that does not know it refuses the device |
| Framing | COBS, each frame ended by one `0x00`; inner frame `[ver u8][type u8][seq u16][payload][crc16 u16]`, little-endian |
| Integrity | CRC-16/CCITT-FALSE over `ver` through the end of the payload |
| Largest frame on the wire | 39 bytes (`Reward`) |
| Answer deadline | the bridge answers every host frame within **20 ms** of the host's `write()`. The host's fault threshold is a wl-xcon setting, larger, and unmeasured (§3). Answers are matched by `seq` |
| Heartbeat | host sends every **250 ms**. At **≥ 1 s** without one the MCU disarms and drops the doses not sent; a pulse already started completes (§4) |
| Dose pulse | **10 ms HIGH, then ≥ 50 ms LOW**, one per dose. The bridge carries **dose counts only**; volume comes from wl-xreward's calibration (§4) |
| Reward | `Dose(reward, k)`: 1 to **137** doses under a number that only rises. One at a time, with one final `Reward` as its result (§4) |
| Doses outstanding | at most **2**: one runs, one waits. The next pulse goes when the pump's light confirms a dose (§4) |
| Accepted only | when armed, with the light on for more than **200 ms**, no reward running, no anomaly latched, and within **275 doses in 60 s**; otherwise a `Nack` says why (§4) |
| Anomaly | after a reward that stalled with the light on, every reward is refused until `ClearAnomaly` names it (§4) |
| Re-arm after heartbeat loss | heartbeats resumed, then `Session(open=False)`, then `Session(open=True)`. wl-xcon may do it automatically (§4) |
| Lost messages | the MCU's header `seq` counts every message it makes: a jump is a loss (§2) |
| Closed port | the session ends and the doses not sent are dropped at once; a pulse already HIGH completes (§1, §4) |
| Newly opened port | `Hello`, answered by `HelloAck`, the last `Reward` and one `State`; then a `Heartbeat`, `Session(open=False)`, the first `Session(open=True)`, and a `Heartbeat`, which arms (§1) |
| Host clock | `CLOCK_MONOTONIC` for code send instants and touch stamps. `t_mcu_us` is diagnostic only |
| Scale samples | raw ADC codes, numbered by `index`: §7 says what it counts, where each run's 0 is, and how it pairs with `scale_drdy` edges. The scale factors are in §7's table, keyed by `HelloAck.board_rev`. On board revision 2, ch0 is always 0 (§7) |

---

## 1. Device and versioning

**The device.** The MCU enumerates as a USB CDC-ACM device:

- VID:PID `1209:0001`. This is pid.codes' test PID. It is for the prototype only, and other
  people's test devices may share it. A fleet needs a PID of its own, and that is a protocol
  note revision, not a new protocol version;
- product string `wl-xarcade bridge`;
- serial number string = the board's serial. wl-xcon logs it in the session record, so a
  record says which carrier it came from.

**The udev rule.** It matches the product string as well as VID:PID, because the test PID is
shared:

```
# /etc/udev/rules.d/70-wl-xarcade-bridge.rules
SUBSYSTEM=="tty", ATTRS{idVendor}=="1209", ATTRS{idProduct}=="0001", \
  ATTRS{product}=="wl-xarcade bridge", SYMLINK+="wl-xarcade-bridge"
```

Which user or group may open the node is a host deployment decision (wl-stack), not this note's.

**One process.** Only wl-xcon opens the port. This repository's bench client
(`wl_xarcade.bench`) must never run while wl-xcon does (spec §6.5).

**The version handshake.** The host sends `Hello` as its first frame after opening the port.
The MCU answers with `HelloAck` within 20 ms:

- `proto` is the protocol version, **4**;
- `fw` is the firmware's number. It belongs to the code that counts and paces the doses, and a weighing is kept under it (§4). No protocol
  meaning. **0 is never a kiosk's:** a simulated board, or a build that hangs on purpose for the bench;
- `board_rev` is the carrier's revision. It selects the scale-factor row in §7;
- `most_doses` and `most_a_minute` are this board's limits (§4);
- `boot` is a random number drawn at each start of the board. A new one means that it has started again
  and knows nothing of the rewards before.

**A host that does not know `proto` must refuse the device**: it does not send another frame,
and it reports the device as down. It must also refuse in each of these cases:

- the answer decodes with error kind `bad_version`. The MCU speaks a different frame header. A
  bridge of an earlier version is refused this way: its `HelloAck` is a frame of its own version;
- no `HelloAck` arrives within the host's answer threshold (§3).

**One version at a time.** There is one prototype kiosk, and its bridge is flashed with the
firmware that matches the wl-xcon it runs with (design §4.6). This bridge speaks only version 4:
it decodes an older frame as `bad_version` and answers `Nack(BAD_VERSION)` (§3). wl-xcon
speaks only version 4 and refuses an older bridge.

**An unknown `board_rev` is not a refusal.** If `board_rev` has no row in §7's table, the host
runs, logs the raw scale codes, and does not convert them.

`HelloAck` takes the place of an `Ack` for `Hello`. It carries no `seq` field, so the host has at
most one `Hello` outstanding. The MCU does not require `Hello` before other commands: the
handshake is the host's obligation, and it is the only way the host learns `board_rev`.

**What comes before the `HelloAck` is not for this host.** One USB packet of up to 64 bytes that was
meant for the program before can still be in the bridge's endpoint, and the next program to open the
port gets it. It may hold frames of any type, an `Ack` to the old program's `seq` among them, and it
may end in the middle of a frame, which would spoil the first frame after it. So the host:

1. opens the port, waits 100 ms and throws away its input (`tcflush(TCIFLUSH)`), as
   `open_port` in `wl_xarcade/bench.py` does;
2. sends `Hello`;
3. throws away everything before the `HelloAck`, also what does not decode, except a frame of kind
   `bad_version` (above);
4. counts the MCU's header `seq` (§2) from the `HelloAck` on.

**The last `Reward` and one `State` follow every `HelloAck` directly** (R112), changed or not. A host that has just
opened the port reads there how the last reward ended (`reward` 0 if there was none since the board started)
and what state the bridge is in.

**A closed port ends the session (ruling R112).** When the host closes the port, dies, or the cable
is pulled, the bridge does at once what `Session(open=False)` does, without an `Ack`: it disarms and
drops the doses not yet sent, and a pulse already HIGH completes. A running reward ends as `PORT_CLOSED`.
The counts, the last result and the anomaly are kept. The bridge sees a closing as DTR falling,
the bus going idle or VBUS going (`firmware/target/usb.c`, `usb_poll`), also when the port is opened
again right after it. Frames that the closed program had sent and the bridge had not yet taken are
thrown away, and the answer to a `Code` still in hand is not sent. A host's computer that sleeps
closes the port in this sense, though the host's program still holds it open. When it wakes, its
session is gone, frames it had sent may never be answered, and the header `seq` may have jumped
without a loss that matters. Its program then starts again from `Hello`, as after an opening.

This needs the host's serial driver to drop DTR when the port is closed, which is Linux's default
(the `HUPCL` flag), and it happens only when the last file descriptor for the port is closed. **A
host must not clear `HUPCL`, and opens the port close-on-exec** (`O_CLOEXEC`), so that no child
process keeps it open. If DTR did not fall, the 1 s heartbeat limit (§4) would still end the pulses.

**Close before the first open (ruling R62).** After `HelloAck`, and before its first
`Session(open=True)` on a newly opened port, the host still sends `Session(open=False)`. It is
always `Ack`ed, open or not (§3), so it costs one round trip and cannot fault, and it keeps the
host's sequence the same whatever the driver did with DTR.

**A heartbeat before the open.** The whole sequence is `Hello`, `Heartbeat`, `Session(open=False)`, `Session(open=True)`, `Heartbeat`. If the
board didn't restart, it still counts the silence from the last process's heartbeat. After 1 s of it an open without a new one is
`Ack`ed and lost again on the next tick, and later heartbeats don't arm it (§4, "Host silence").

The reference host is this repository's bench client: `_open_session` in
`wl_xarcade/bench.py` sends the close before every open. The tests are the restart tests in
`tests/test_policy.py` and, for the bench client,
`test_open_on_a_port_a_previous_process_left_open_closes_first` in `tests/test_bench.py`.

**The port's lock.** One program at a time. The bench client takes `flock(LOCK_EX | LOCK_NB)` on the opened tty, before it touches the line's settings, and refuses to start if
another holds it (pyserial's `exclusive=True` is the same lock). wl-xcon takes it too and keeps it as long as the port is open; then `bench` can't start. When wl-xcon is not running, `bench dose` gives
water and `bench clear` lifts the anomaly outside wl-xcon's record: **`bench` is not for a kiosk in service.** wl-xcon's own latch is not lifted by it.

**What a version is.** Protocol version 4 is the frame layout, the type and enum values, and the
behaviour in §1–§5 and §7. Any change to those is version 5. Clarifying this note without changing the bytes
or the behaviour is a note revision. **The times and limits that may still move before a host or a board runs
version 4** are the two limits, which the host reads from `HelloAck`, and the pump's light times in §4, which
only the bridge uses.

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

- `ver` is `4`.
- `seq` is the sender's sequence number. The host numbers its own frames. The MCU answers with the
  host's `seq` inside the `Ack` or `Nack` payload, and that is what the host matches on. The
  header `seq` of a frame the MCU originates (`Scale`, `State`, `Reward`, and the header of `Ack`,
  `Nack` and `HelloAck`) is the MCU's own counter. **It counts every message the MCU makes, of
  all types together, in the order of sending, modulo 65536** (R114). A message that could not be
  sent, because a buffer was full, uses up its number. So within one opening of the port a jump of
  `n` means that `n` messages were lost just before that frame.
  - The host takes the `HelloAck` after each opening as the new start, whatever its number, and
    ignores what comes before it (§1): the counter runs on while no one listens. An MCU reset starts it at 0, but the USB device
    disappears too, so it always comes with a new opening.
  - A lost `State` is made good by the next one. A lost `Reward` is not sent again until the next `HelloAck`:
    a host that finds a reward over (`State.owed` and `unsent` 0) without its `Reward` sends
    `Hello` again, which is allowed at any time and changes nothing.
  - What else a jump means is the host's rule. The bench client calls it a fault.
  - `Scale.index` still detects lost samples, also those lost before a frame was made of them,
    which the header `seq` does not count.
- `crc16` is CRC-16/CCITT-FALSE: poly `0x1021`, init `0xFFFF`, no reflection, no final XOR,
  over bytes `0 .. 3+n`. Check value: `"123456789"` → `0x29B1`.

**Types and payloads.** The `struct` format is in Python notation and is little-endian:

| Type | Direction | Name | Payload | Bytes | Fields |
|---|---|---|---|---|---|
| `0x01` | host → MCU | `Hello` | — | 0 | |
| `0x02` | host → MCU | `Session` | `<B` | 1 | `open`: 0 closed, 1 open; any other value is `bad_arg` |
| `0x03` | host → MCU | `Heartbeat` | — | 0 | |
| `0x04` | host → MCU | `Code` | `<H` | 2 | `word`: u16, `0x0000`–`0xFFFF` |
| `0x05` | host → MCU | `Dose` | `<IB` | 5 | `reward` u32. 0 is a valid frame and never accepted (§4). `k` u8: 0 is `bad_arg` |
| `0x06` | host → MCU | `Stop` | — | 0 | |
| `0x07` | host → MCU | `ClearAnomaly` | `<I` | 4 | `reward` u32. 0 never matches (§4) |
| `0x80` | MCU → host | `Ack` | `<HQ` | 10 | `seq` u16 (the answered frame's), `t_mcu_us` u64 |
| `0x81` | MCU → host | `HelloAck` | `<BIBBHI` | 13 | `proto` u8, `fw` u32, `board_rev` u8, `most_doses` u8, `most_a_minute` u16, `boot` u32 |
| `0x82` | MCU → host | `Scale` | `<IiiB` | 13 | `index` u32, `ch0` i32, `ch1` i32, `status` u8 |
| `0x83` | MCU → host | `State` | `<BBBBIHQ` | 18 | `flags` u8, `light` u8, `owed` u8, `unsent` u8, `witnessed` u32, `unwitnessed` u16, `last_witness_us` u64 |
| `0x84` | MCU → host | `Reward` | `<IIBBBBBBBQQ` | 31 | `boot` u32, `reward` u32, `asked` u8, `sent` u8, `confirmed` u8, `end` u8, `odd_darks` u8, `odd_lights` u8, `ready` u8 (0 or 1), `first_sent_us` u64, `last_confirmed_us` u64 (§4) |
| `0x8F` | MCU → host | `Nack` | `<HB` | 3 | `seq` u16 (the answered frame's), `reason` u8 |

Every other type value is unassigned.

**`State`'s counts** (§4 defines each):

| Field | Meaning |
|---|---|
| `owed` | pulses sent and not yet confirmed: 0 to 2 |
| `unsent` | doses of the running reward not sent yet |
| `witnessed` | doses confirmed since the last open. Stops at 2³²−1 |
| `unwitnessed` | doses sent since the last open and never confirmed: given or not. Stops at 65535 |
| `last_witness_us` | the light's return of the last confirmed dose since the open, on the MCU's microsecond clock, the same as `Ack.t_mcu_us` (§6). 0 before the first |

**`State.flags`.** One bit per flag, bit 0 first:

| Bit | Flag | Meaning |
|---|---|---|
| 0 | `armed` | the bridge is **accepting `Dose`** (§4). This is not the `DOSE_OE` line: for up to 10 ms after a heartbeat loss or a close, `armed` is 0 while `DOSE_OE` stays up to finish a pulse already started |
| 1 | `session` | a session is open |
| 2 | `hb_ok` | a host heartbeat arrived within the last 1 s |
| 3 | `recorder_ok` | a `barcode_out` edge arrived within the last 2.5 s |
| 4 | `witness_fault` | the pump's light has been off for at least 500 ms, for as long as it lasts (§4) |
| 5 | `juicer_ready` | the pump can take a reward: the light on for more than 200 ms, at least 600 ms since the board started, no reward running, no anomaly (§4). `Dose` also needs a session, a heartbeat, a new number and room in the minute |
| 6 | `witness_anomaly` | a reward stalled with the light on; latched until `ClearAnomaly` (§4) |
| 7 | — | always 0. A set bit is `bad_arg` |

**Enums.** Any value not listed is `bad_arg`:

| `LightPattern` (`State.light`) | | `NackReason` (`Nack.reason`) | |
|---|---|---|---|
| `0` | `OFF` | `1` | `BAD_VERSION` |
| `1` | `GREEN_SLOW` | `2` | `NOT_OPEN` |
| `2` | `AMBER_IDLE` | `3` | `NOT_ARMED` |
| `3` | `RED_FAST` | `4` | `K_RANGE` |
| | | `6` | `BAD_ARG` |
| | | `7` | `JUICER_NOT_READY` |
| | | `9` | `CODE_REFUSED` |
| | | `10` | `BUSY` |
| | | `11` | `MINUTE_LIMIT` |
| | | `12` | `REPEATED` |
| | | `13` | `WRONG_REWARD` |

5 (`QUEUE_FULL`) and 8 (`REVS_UNKNOWN`) were earlier versions' and are never used again. `RewardEnd`
(`Reward.end`) is `NONE` 0, only with `reward` 0, and 1 to 7 as in §4's table.

**Worked examples.** `Dose(reward=1, k=3)` with `seq = 1`, and `Session(open=False)` with
`seq = 2`:

```
inner  04 05 01 00 01 00 00 00 03 70 ee     ver=4 type=0x05 seq=0x0001 reward=1 k=3 crc=0xEE70
wire   04 04 05 01 02 01 01 01 04 03 70 ee 00

inner  04 02 02 00 00 02 1b     ver=4 type=0x02 seq=0x0002 open=0 crc=0x1B02
wire   04 04 02 02 01 03 02 1b 00
```

A decoder that skips COBS breaks on exactly this kind of frame, whose zero bytes COBS removes.

**Decoding, in this order.** The first failure names the error, and nothing after the CRC is
trusted until the CRC has passed:

| Kind | The frame |
|---|---|
| `cobs` | has no terminator, has a `0x00` before the terminator, or has a COBS code byte that runs past the end |
| `short` | is the terminator alone, or its inner frame is under 6 bytes |
| `crc` | fails the CRC |
| `bad_version` | has `ver ≠ 4` |
| `unknown_type` | has an unassigned type |
| `bad_length` | has a payload whose length is wrong for its type |
| `bad_arg` | has a field value outside the tables above |

**Conformance.** `protocol-v4.json` holds two lists:

- `valid`: 74 entries of `{"msg", "seq", "frame_hex", "inner_hex"}`. They cover every type, `seq` 0 and
  `0xFFFF`, the extremes of every field, and every value of every enum and flag, plus seeded random messages.
  An encoder passes when it produces `frame_hex` from `msg` and `seq`. A decoder passes when it returns `msg` and
  `seq` from `frame_hex`. `inner_hex` is the frame before COBS, there to locate a failure.
- `invalid`: 31 entries of `{"frame_hex", "kind", "why"}`, at least two of every kind, among them frames of
  versions 1 to 3. A decoder passes when it rejects each frame with that `kind`.

`msg` is `{"type": <name>, <field>: <value>, ...}`. It uses the field names of the type table
and of `State`'s flags, JSON booleans for `open`, `ready` and the flags, JSON integers for the
counts, and enum member names (such as `"NOT_ARMED"`) for `reason`, `light` and `end`.

---

## 3. Commands and their answers

**Every host frame is answered.** The MCU answers each frame the host sends, with an `Ack` or a
`Nack` that carries that frame's `seq`. There are three exceptions: `Hello` is answered by
`HelloAck` (§1), a frame that arrives broken gets silence (below), and what was sent just before the
port closed gets no answer (§1).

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
  `Nack` means wl-xcon's state, its pacing or its encoder has gone wrong, with one exception:
  `JUICER_NOT_READY` can also mean that the pump changed between the `State` the host read and
  the tick its `Dose` reached the bridge. It is a fault all the same, and nothing was sent (R104).

**A `Reward` with `confirmed` less than `sent` has missing doses, whatever its `end`:** a fault of the pump or its light, not of the link. `end` 2 and 3 always
have them. 4 to 7 (closed, no heartbeat, port closed, stopped) can have them too, and then latch the anomaly just the same (§4). Test the two counts, and
`State.witness_anomaly` for the latch, not `end`. None is retried silently. A retried
`Code` puts a duplicate on the record. A `Dose` sent again under its own number can't give a reward twice, but it
is no way to ask what became of the first: that is the next `HelloAck`'s `Reward`.

| Host sends | `Ack` means | `Nack` reasons | wl-xcon's response to a `Nack` |
|---|---|---|---|
| `Session(open=True)` | the session is open, and the MCU has begun the scale ADC's start, which takes at least 49 ms (§5, §7). `witnessed`, `unwitnessed` and `last_witness_us` are 0. A reward still ending goes on to its result, and an anomaly stays (§4) | `BAD_ARG`: **a session is already open; close first.** The ADC is **not** restarted, so sample indices never silently restart. A session can be open when the port is newly opened (§1), so a host that follows §1's close-before-open rule never sees this | fault: host bug (the open was sent without the close §1 requires) |
| `Session(open=False)` | the session is closed and disarmed. The doses not sent are dropped, a pulse in progress runs to its full 10 ms and `DOSE_OE` drops when it falls (§4), and the ADCs are stopped. Also `Ack`ed when already closed | — | — |
| `Heartbeat` | the 1 s heartbeat deadline is renewed, and an open session not yet armed is armed, unless its heartbeat loss has latched (§4) | — | — |
| `Code(word)` | the word was put on GPIO0–15 and strobed, and **the strobe has fallen** | `CODE_REFUSED`: the output stage did not take the word (R113). It was not strobed and is **not on the record**. Never expected | fault. The code is missing from the record; not retried |
| `Dose(reward, k)` | **the reward is accepted.** Its `Reward` tells how it ended (§4) | `NOT_OPEN`, `NOT_ARMED`, `BUSY`, `MINUTE_LIMIT` | fault. No dose is given. The host knows all four beforehand |
| | | `REPEATED` | fault. This `Dose` gives nothing, but the number may have been taken before: settle it by its `Reward` (§4). The host lost count of its numbers |
| | | `JUICER_NOT_READY` | fault. No dose is given. `State.juicer_ready` is 0, and `State.witness_anomaly` is 1 if that is why |
| | | `K_RANGE` | fault: host bug |
| `Stop` | the doses not sent are dropped, and the session stays open. With no reward running it does nothing. The `Reward` follows (§4) | — | — |
| `ClearAnomaly(reward)` | the anomaly is lifted | `WRONG_REWARD`: none is latched, or another reward latched it | fault: the host's own record is wrong. Compare the totals again |
| any malformed frame (below) | — | `BAD_VERSION`, `BAD_ARG`, `K_RANGE` | fault: host bug or corrupted link |

The `Dose` reasons are checked in §4's order, and the first that applies is the answer.

**Codes.** A `Code` is not gated on the session. The bridge strobes any code it receives. Whether
the recorder keeps it depends on the recorder's own session (§5). Several `Code` frames may be
outstanding. They are strobed in arrival order, at least 10 µs apart, and never merged. Each one
is answered after its own strobe falls, on the tick after the one that handed it over: `Ack`, or
`Nack(CODE_REFUSED)` if the output stage refused it. Codes behind a refused one still go out, each
with its own answer. After a refusal the light stays `RED_FAST` until the bridge resets, while
`State.light` keeps reporting the core's pattern (`firmware/README.md`, "Platform faults").

**Malformed frames.** wl-xcon's encoder never produces these, so each one means a bug or a
corrupted link:

- `cobs`, `short` and `crc` failures are **dropped without an answer**. The `seq` of a frame that
  failed its CRC cannot be trusted, so the host sees silence, which is a fault.
- A frame that passed its CRC and then failed is answered with a `Nack` carrying the header's
  `seq`:
  - `bad_version` gets `Nack(BAD_VERSION)`;
  - `Dose` with `k` 0 gets `Nack(K_RANGE)`;
  - every other `unknown_type`, `bad_length` or `bad_arg` gets `Nack(BAD_ARG)`. A protocol 3
    `Session` (2 bytes) under version 4 is `bad_length`;
  - so does a well-formed MCU → host type received by the MCU.

**`t_mcu_us`.** The MCU's microsecond counter since its last reset, read when the `Ack` is sent.
It is **diagnostic only** (§6).

**Unsolicited frames.** The MCU sends a `State` whenever any of its fields changes, and at 1 Hz
otherwise, and after each `HelloAck` (§1). A change goes out on the tick it happens: each pulse sent and each dose confirmed
is a `State`. One tick can carry two: an open's (§4, R102). A `Reward` goes out when a reward ends (§4). During a session it sends `Scale` frames (§7). Both arrive
interleaved with answers, so the host reads the port continuously.

**An MCU reset** leaves it closed and disarmed, with the dose line LOW from the reset on. A
pulse HIGH at the reset is cut by the hardware pull-down, and that one dose is ambiguous (§4).
Every `Dose` is refused until a session is open and armed and the pump is ready (§4). USB
re-enumerates, so the port closes under wl-xcon. That is a fault. Recovery is §1's sequence: `Hello`,
`Heartbeat`, `Session(open=False)`, `Session(open=True)`, `Heartbeat`. The scale index then restarts at 0 (§7).

**A port closed and reopened without an MCU reset** finds no session: the closing ended it (§1,
R112). The last result, the counts and the anomaly are as the last process left them. The host's recovery is the same sequence, with the
heartbeat before the open: here the board still remembers the last process's silence.

---

## 4. Rewards

**Welfare.** `Dose` is sent **only after `Welfare.deliver` has charged it** (wl-xcon's condition
3). This dose path is the kiosk's Pump form, and it needs the PI's welfare review before it
merges in wl-xcon.

**The bridge carries dose counts only.** A dose is about 0.065 mL on paper, 0.0725 mL with another tube.
wl-xcon weighs a fixed part per reward and a part per dose, **through this board**, and turns volumes into
counts. **Weigh again if one of these changes:** the pulse and its gap (10 and 50 ms), how many doses wait
ahead (one), the 18 ms of light before the next pulse, or the pump's preset. `HelloAck.fw` is raised with
every change of the code that counts and paces the doses (a test in this repository holds the number to that code);
the preset is `cfg` on the pump's status line (§9). **The bridge can't see the preset:** checking it is
wl-xcon's part.

**Only the preset `q250` (250 rpm) is supported.** The counting rule below is for it alone. At `q200` the pump rests after its 14th dose, not
its 16th (wl-xreward, 2026-12-24): the bridge would then ask for 70 ms of dark at the wrong dose, refuse a real one and end the reward as
`NOT_CONFIRMED`. wl-xreward has simulated it (`hardware/fast/sim/kiosk_presets.py` at 76456e3): false stalls. So a host opens no session unless `cfg` begins
with `q250,`. Another preset needs its own table of light times first, and then a new firmware number.

**After a restart of the pump, go by its `limit`** (wl-xreward `docs/fast-interface.md` §3, at 76456e3). The pump is ready about 5 s after its
power returns, and counts the last minute's doses as if given then, so it may allow fewer than the bridge does. The bridge can't see that.
A host asks for no more doses than the status line's `limit`. If more are asked for, the pump refuses, goes dark with `why=history` for at most
about 65 s, and the reward ends as `WENT_DARK`. The bridge gives the pump the second of quiet that it needs by itself: of the reward that
was running at most two more pulses go out, within 120 ms of the light's going out. After that, while it is dark, no pulse does, and every `Dose` is refused
(`BUSY` until that reward's result, then `JUICER_NOT_READY`), however often the host asks.

### Asking for a reward

`Dose(reward, k)` asks for `k` doses under the host's own number. **The numbers only rise, also across the
host's restarts,** so the host keeps the last one on disk, and 0 is never used (it is always `REPEATED`). **Give every
`Dose` a new number, also after a refusal,** so that each number has one entry in the host's record. The bridge would take a refused number again. The checks run in this order, and the first that applies is the answer:

| Answer | When |
|---|---|
| `Nack(K_RANGE)` | `k` is not 1 to `HelloAck.most_doses`, 137 |
| `Nack(NOT_OPEN)` | no session is open |
| `Nack(NOT_ARMED)` | no heartbeat has arrived since the open, or the heartbeat was lost (below) |
| `Nack(REPEATED)` | the number is not above the highest one accepted since the board started |
| `Nack(BUSY)` | a reward is running |
| `Nack(JUICER_NOT_READY)` | `State.juicer_ready` is 0: the light has not been on for more than 200 ms, less than 600 ms have passed since the board started, or an anomaly is latched (below) |
| `Nack(MINUTE_LIMIT)` | `k` and the pulses sent in the last 60 s come to more than `HelloAck.most_a_minute`, 275. Counted in whole seconds, both ends included, so a pulse can count for up to 61 s. A host that counts for itself takes 62 s |
| `Ack` | the reward is accepted, and its first pulse rises at once |

**A `Nack` means that no pulse was sent for this `Dose`, and that no `Reward` will come for it, with one exception: `REPEATED`.** That one says nothing about
what became of the number. If the `Ack` of `Dose(5, 3)` was lost and the host asks again, the answer is `Nack(REPEATED)`, and the 3 doses are given all
the same. So never book such a number as nothing given: its `Reward`, or the next `Hello`, settles it. An `Ack` means
accepted, not given. **With no answer the host doesn't know,** and never asks again under a new number: the
last `Reward`, after the next `HelloAck`, says what became of it (below). A `REPEATED` for a number says
only that this number or a higher one was accepted before.

Both limits are constants of the firmware, no command changes them. After the dose has been weighed they
may become 153 and 306, if the lab owner agrees; the host reads them from `HelloAck` and compiles neither in.
The bridge forgets the minute at a reset. The pump keeps its own limit of 20 mL, which no reset of the bridge
clears and which locks it until a person comes, so the host counts the minute too.

### What the board does

Each dose is one pulse: **10 ms HIGH, then at least 50 ms LOW**. Pulse 2 follows pulse 1 after 60 ms. From
then on each confirmed dose lets one more pulse go, so that one dose runs and one waits: **never more than 2
are outstanding**. In simulation 15 doses take 0.93 s and 137 doses 8.8 s. A reward
ends once 300 ms pass without a confirmation, so its result comes after 42 s at the very latest: if none has by then, ask with a `Hello`. Heartbeats go on all that time.

`rwd_cmd` (Pi GPIO22) is a copy of the line taken after the dose buffer, so the recorder sees the
pulse that left the board. The volume and the pump's own totals are wl-xreward's.

**A dose is confirmed by the light's return.** The light goes dark while the pump turns and comes back
when the shaft has made its quarter turn. The bridge looks every 0.1 ms. A return is certain after **18 ms**
of light; shorter light belongs to the dark it is in. It counts as a dose only if

- a pulse of ours is outstanding, and the dark began after the oldest of them was sent;
- the dark lasted at most **300 ms**, and at least:

| Dark at least | When (the highest that applies) |
|---|---|
| 70 ms | the first dose after the pump's rest, which comes after 16 doses since its motor last stood still for 45 ms |
| 60 ms | the light before this dark lasted more than 30 ms |
| 55 ms | the pulse was sent after the light's last return |
| 30 ms | otherwise |

If a pulse came 35 to 50 ms after a return, the bridge can't know whether the motor stood still long enough
for the 16 to begin again. It then asks for the 70 ms only once it is sure (`rest_counts` in `policy.py`).
**With this board that never happens, so no scenario has it, and a stand-in may leave it out.** Within a reward, when nothing is outstanding, the last pulse came at least 30 ms before
the return, and the next goes out 60 ms after that pulse or 18 ms after the return: at most 30 ms after the return. A new reward's first
pulse comes after more than 200 ms of light (`juicer_ready`), which is surely long enough.

Light and dark of any other length during a reward are counted in `odd_lights` and `odd_darks`: a healthy
reward has neither.

**What this can't see.** In simulation with planted flickers of the light, the bridge confirmed fewer doses
than were given, and more in two kinds of case only: a false flash of 18 ms or longer during a dose that then
fails, or a false dark as long as a dose while a pulse is outstanding, can't be told from a dose. A pulse
that the pump takes for two gives one dose too many, and the light shows one. **So wl-xcon compares the
pump's own totals after every reward** (wl-xreward's page for wl-xcon, "Settling").

### The result

**Every accepted reward has exactly one end, and `Reward` says how.** It is sent once, when nothing of the
reward can come any more, and **once more after every `HelloAck`** for the last reward, so a result isn't lost with the
port. Only a board that starts again forgets it: `Reward.reward` is then 0 and `boot` is new.

| `end` | | The unsent doses |
|---|---|---|
| `DONE` 1 | every dose was confirmed. Also if a stop came after the last pulse was sent | none |
| `NOT_CONFIRMED` 2 | **stalled with the light on:** 300 ms without a confirmation. Latches the anomaly (below) | dropped |
| `WENT_DARK` 3 | stalled, and dark for at least 200 ms: the pump gave up. After a missing dose it gets ready again by itself, after about 5 s, then 10, 20, 40 and from the fifth on 60 s (`why=retry`; wl-xreward `docs/fast-interface.md` §5, at 8f733bb). For a few other reasons it locks until a person clears it (`lock` is not 0); its status line tells which | dropped |
| `CLOSED` 4 | the host closed the session | dropped |
| `NO_HEARTBEAT` 5 | 1 s without a heartbeat | dropped |
| `PORT_CLOSED` 6 | the port closed | dropped |
| `STOPPED` 7 | the host sent `Stop` | dropped |

- **Dropped doses are never sent,** also not when the light returns or a new session opens. The missing dose isn't given later either.
- `sent` less `confirmed` is **unknown**: between none and all of them were given. It is never "not given" by
  the light alone.
- After `Stop`, a close, a lost heartbeat or a closed port the doses not sent are dropped at once, and the
  bridge goes on counting the at most 2 that are outstanding, so **about 0.13 mL may still come** (a false flash of the light just then can make it 3 doses, 0.2 mL; never more than was asked for). Its result follows
  when they are confirmed, or after 300 ms without a confirmation. If a dose is missing then, `end` still names
  the stop, and the anomaly latches as after any stall with the light on.
- The 300 ms run from the later of the last confirmed return and the oldest outstanding pulse.
- `ready` 1 means that the light was on and no anomaly was latched when the result was made. **It doesn't mean that the next
  `Dose` would be taken:** the light must have been on for 200 ms, which `State.juicer_ready` tells, about 0.2 s later. **Wait for `State.juicer_ready`, not for this.**
- `first_sent_us` and `last_confirmed_us` are on the clock of `Ack.t_mcu_us` (§6), 0 if there was none.

**After a crash of the host** the first `Reward` after `HelloAck` settles the reward that was running, if
`boot` and `reward` are those the host had written down before it asked. A `boot` that differs means that the board
started again: whatever was sent and not settled is unknown, to be settled by the pump's totals. If the reward was still ending, `Reward`
comes twice: first the one before, then its own. 

**When a `Dose` was never accepted.** Send `Hello` after the `Dose`, on the same port or a new one, and judge only by what follows that `HelloAck`: if every
`Reward` between it and the next `State` has an older number (there can be two, when a reward ends just then), the `State` directly after it has `owed` and `unsent` 0, and `boot` is the same, the board never accepted the `Dose` and sent no pulse of it.
**Never judge by a `State` without that `Hello`:** one that was already on its way shows 0 and 0 too, while the reward is running.

**Another host's numbers count too.** The bench client takes the last number plus one. If it was used on a board that has not restarted since,
wl-xcon's next number may be `REPEATED`; it then goes on above `Reward.reward`, or the board is restarted.

### The anomaly

A reward that stalls while the light is on, or was dark for under 200 ms, has no explanation: our pulse
never arrived, a flicker hid a dose that was given, or the light is stuck on. With a stuck light every
further reward would give 2 doses unseen. So **the bridge refuses every reward from then on** (`JUICER_NOT_READY`,
`State.witness_anomaly` 1), and the room light is red while a session is open.

**Only `ClearAnomaly(reward)`, naming the reward that stalled, lifts it.** That is `Reward.reward` of the last
result. Opening or closing the session or the port, and `Hello`, leave it.

**The host may send it by itself, after a wait** (the lab owner, 2026-12-24, in the evening; ruling R122). It doesn't need a person or a comparison of the pump's
totals for that, as it did under revision 16. Three things go with it: **it alerts staff each time, it stops after several short rewards in a row,**
and the unconfirmed doses count as given toward every limit. **The numbers are wl-xcon's,
approved by the owner on 2026-12-25 as wl-xcon reports:** it waits 60 s, and until the pump is ready, after every short reward, `WENT_DARK` included. After three
short rewards in a row, all animals and hand rewards together, it gives nothing until a named person confirms that the pump was checked; one fully confirmed
reward sets that count back to 0. It sends `ClearAnomaly` at most three times per lock, and never at three in a row. After it, wait for `State.juicer_ready` before the next `Dose`. A reset of the board forgets the
latch, so the host keeps it too, and treats it as it would the latch itself.

**`WENT_DARK` does not latch,** although doses are missing there too: the pump itself was dark and says why on its status line. A host that wants a comparison before the next
reward after every missing dose keeps its own latch for both.

A dark of 500 ms or more is never a dose. `State.witness_fault` shows it for as long as it lasts and latches
nothing: the pump arming, PRIME, PURGE and its own recovery look like that, and so do a pump without power
and a pulled fibre.

### Arming, host silence and the session

**Arming.** *Armed* means the bridge accepts `Dose` (and `State.armed` reports it). The bridge
is armed when a session is open and a `Heartbeat` has arrived after the `Session(open=True)` was `Ack`ed.
It stays armed while heartbeats keep arriving within 1 s of each other. The dose buffer's enable,
`DOSE_OE`, follows *armed*, with one exception: when the bridge disarms while a pulse is HIGH,
`DOSE_OE` stays up until that pulse falls. The enable is held off in
hardware by a pull resistor, independent of the MCU, so power-up, MCU reset, Pi boot and host
boot all leave the line LOW (spec §6.5).

**Host silence** (wl-xcon's condition 4). At **1 s** without a heartbeat the bridge disarms, drops the
doses not sent, and answers every `Dose` with `Nack(NOT_ARMED)`.

**A started pulse always completes** (ruling R24): at a stop, a close, a lost heartbeat and a closed port
alike it runs its full 10 ms, so wl-xreward's input sees each pulse unambiguously.

**Heartbeat loss leaves the session open.** The scale ADCs keep running, and sample indices
continue. A heartbeat that arrives later does **not** re-arm. **To re-arm after a heartbeat
loss, the host sends `Session(open=False)`, then `Session(open=True)`.** A second
`Session(open=True)` while the session is still open is `Nack(BAD_ARG)` (§3). That close and
reopen is deliberate: re-arming is an explicit act, and the scale index restarts at 0 only at an
explicit open (§7).

**The host may re-arm automatically.** No person is required. wl-xcon may close and reopen on
its own, and logs each re-arm with its reason. **It must resume heartbeats first.** The loss deadline runs
from the last heartbeat (§5), so an open sent while heartbeats are still silent is lost again on the MCU's
next tick, and stays disarmed. The order is: heartbeats running again, then `Session(open=False)`, then
`Session(open=True)`, then the next `Heartbeat`, which arms.

**A reset of the board** ends everything: no session, no reward, no latch, no result. It cuts a pulse that is
HIGH, by the hardware pull-downs, and that one dose is ambiguous. Up to 2 doses of the reward before may still come. Nothing is accepted
until the light has been on for more than 200 ms and 600 ms have passed, when they are over.

### `State`'s counts

`owed` and `unsent` describe the running reward. `witnessed` and `unwitnessed` add up the session's confirmed doses
and those sent and never confirmed; an open sets them to 0. If one of them, or `last_witness_us`, changed on the open's own tick, a `State` with
the closing session's counts goes out just before the open's `Ack` (R102). They are a check: **the record
of each reward is its `Reward`.**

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

- `Session(open=True)` starts the scale ADC. **Sample 0 is the first conversion of the
  session's own ch1 run**, at least 49 ms after the open. §7 says how to find its edge on the
  recorder's `scale_drdy` line (Pi GPIO25);
- **send it after the recorder's session is open**, so the recorder sees every `scale_drdy`
  edge and every code of the bridge session;
- for the same reason, send `Session(open=False)` before the recorder's session closes. Close
  stops the ADC, disarms and drops the doses not sent. A pulse in progress completes
  its 10 ms first (§4). To end a reward and keep the session, send `Stop`.

**The status light** is driven by the MCU, independent of the host (spec §10). It is reported
in `State.light`. The rule, first match wins:

| Pattern | When |
|---|---|
| `RED_FAST` | host heartbeat silent (**≥ 1 s** since the last one, or none since the bridge's reset), **even while idle** |
| `RED_FAST` | recorder silent: no `barcode_out` edge (1 Hz, Pi GPIO17) within **2.5 s** |
| `RED_FAST` | witness fault: the pump's light off (HIGH at the bridge) for **500 ms** (§4), **only while a session is open** |
| `RED_FAST` | witness anomaly: a reward stalled with the light on (§4), **only while a session is open**. Until `ClearAnomaly` |
| `RED_FAST` | session open but **disarmed**: the heartbeat was lost and the session has not been re-armed by a close and an open (§4) |
| `GREEN_SLOW` | session open and armed, everything above OK |
| `AMBER_IDLE` | otherwise: no session open; or a session open and waiting for its first heartbeat after the open (neither armed nor disarmed by a loss) |

- A dark pump while idle is not a fault on the light. It is dark whenever it is powered off, arming,
  priming or purging, and staff
  flush between sessions (spec §9.4). `State.witness_fault` still reports it, session or not.
- A latched anomaly is red, not green: the bridge refuses every `Dose` until the host clears it.
- A session left open but disarmed is red, not green. The bridge will refuse every `Dose` until
  wl-xcon closes and reopens the session, and the room should see that.
- The rows are in the order of `wl_xarcade/bridge/light.py`, which is the rule's executable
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
| Most doses in a reward; in 60 s | 137; 275 (`HelloAck`) |
| Doses outstanding | at most 2 |
| Ready for a reward | light on for more than 200 ms, at least 600 ms since the board started, no reward running, no anomaly |
| A light's return is certain after | 18 ms |
| A dose's dark | at most 300 ms, at least 30, 55, 60 or 70 ms (§4) |
| Stall | 300 ms without a confirmation; `WENT_DARK` if dark for at least 200 ms of it, else the anomaly |
| Recorder-silent timeout | 2.5 s |
| Witness fault | dark for at least 500 ms |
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
- **`State.last_witness_us` and `Reward`'s two times are on the same counter.** They compare directly with the
  `t_mcu_us` of the `Ack`s since the same start of the board (`boot`). They are not on the recorder clock: a
  dose's time on the record is its `rwd_dlvr` edge (§8).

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
- **`ch0`**: a load cell's channel, **always 0 from board revision 2 on** (R121, R123: the drip tray has no scale, so the board has no converter for one).
  It means nothing: keep or drop it, and judge nothing by it. What follows about a cell holds for board revision 1 only, which was never built. **`ch1`**: the mass module's ±5 V output, through a
  divider. Both are **raw ADC codes**: the ADC's two's-complement conversion result,
  sign-extended to i32.
- **On board revision 2, one ADC, `ch1`'s.** `ADC_DRDY`, and so `index` and `scale_drdy`, are its own. The bridge starts it 50 ms after the open
  (R123), so that the pairing rule below holds as it did on revision 1.
- **On board revision 1, the two channels come from two ADCs** (the table below). `ADC_DRDY`,
  and so `index` and `scale_drdy`, belong to the **ch1** ADC. **`ch0` in sample *n* is the ch0
  ADC's most recent completed conversion when the *n*-th edge arrives.** The ch0 ADC converts at
  20 SPS, so about twelve consecutive samples carry the same `ch0`. Its conversion ended up to
  about 50 ms before that sample's edge, and it has no recorder time of its own. At each open the
  bridge starts the ch0 ADC first and starts the ch1 ADC only after the ch0 ADC's first
  conversion, so sample 0 already carries a `ch0`.
- **`status`** bits:

| Bit | Meaning |
|---|---|
| 0 | overrun: at least one ch1-ADC conversion before this one was not read, so `index` has skipped |
| 1 | `ch0` clipped: the code is at the ADC's positive or negative full scale. From board revision 2 on it is always clear |
| 2 | `ch1` clipped |
| 3–7 | 0 in protocol 4 |

**Pairing `scale_drdy` edges with `index`, offline.** Count falling edges only. A session's
first ch1 edge is the first `scale_drdy` falling edge at least 30 ms after its
`Session(open=True)` send instant, mapped onto the recorder clock as in §6. wl-xcon logs that
instant as it does each `Code`'s. Pair index *i* with the *i*-th falling edge from there,
counting that edge as 0. Edges after the session's last index are strays: at most two per close
(or MCU reset), all within 1 ms after the bridge acts on it, and never between a session's index
0 and its last index. The 30 ms has margin both ways. The bridge starts the ch1 ADC 50 ms after it
acts on the open (on board revision 1, after the ch0 ADC's first conversion), so index 0 comes at least 49 ms after it. It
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
| 2 | ch1: TI **ADS131M02**, 24-bit two's complement. No ch0 ADC: `ch0` is 0 | none (ch1 at gain 1) | ch1: the ADS131M02's internal **1.2 V** | **4.98** nominal, measured per board | **250 SPS** (sets `index`) |

Every value is from `hardware/datasheet-params.toml`: the parts' values from their datasheet
tables, and the divider (82.5 kΩ / 22.1 kΩ, ratio 4.98) from its `[design]` table. The reasons are in
`hardware/part-selection.md` §4. Sources:

- ADS1220 (board revision 1): TI SBAS501D (revised May 2026). Gain and data rate: §6.5 and Table 7-1. Reference
  inputs: §6.3 and §9.1.3. Code format: §8.5.2, Equation 15 and Table 8-6.
- ADS131M02: TI SBAS853A (revised April 2021). Internal reference 1.2 V: §6.5. Rate: Table 8-2,
  OSR 16384 at 8.192 MHz. Code format: §8.5.1, Equation 10 and Table 8-10. Input impedance:
  §8.3.3, Equation 4.

**ch0 to grams (board revision 1).** The code is a fraction of the excitation, so the reference value cancels:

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
measurement. Decode it with the mass module's band table, wl-xreward's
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

**ch0's grams are the cell's, not the board's** (board revision 1). They come from a tare and a reference mass on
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
| 23 | `rwd_dlvr` | wl-xreward's witness: a fibre receiver (HFBR-2412TZ) with a 680 Ω pull-up to `+3V3`, then an SN74LVC1G17 (ruling R77). The same buffered line is the bridge MCU's witness input (§4). LOW is lit |
| 24 | `lick` | IR lick sensor |
| 25 | `scale_drdy` | the scale ADC's data-ready, wired directly (§7) |
| 27 | `cam_frame_beh` | face camera exposure output, opto-isolated |
| 18, 19, 21, 26 | spare | unwired |

**The witness's path.** wl-xreward's witness fibre ends at the carrier's HFBR-2412TZ (R77); its
status fibre ends at a second one, which feeds §9's port (R79). The witness receiver's output
goes through one SN74LVC1G17, whose output fans to Pi GPIO23 (`rwd_dlvr`) and to the bridge
MCU's GPIO19 (`hardware/gen/gen_carrier_fibre.py`, `gen_carrier_reward.py`). So the recorder and
the bridge read the same line at the same levels: **LOW is lit**, and dark, an unpowered
receiver or a pulled fibre reads HIGH.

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

## 9. The juicer's USB port: its status, and the stop light

wl-xreward's status line does **not** come through the bridge. It has its own USB port on the
carrier, so it keeps flowing if the bridge firmware stops (ruling R79). Since board revision 2 the same
USB port also sends light **to** the pump: a stop and an unlock that work without the bridge and without
the recorder (R124, R125).

| Property | Value |
|---|---|
| Where | the carrier's **second USB-C**, J14, to the kiosk PC. The bridge's is J2 (§1) |
| Chip | a Silicon Labs **CP2105** (U19), one USB device with **two serial ports**; the bridge firmware is not involved. (Board revision 1 had an MCP2221A, with the status alone) |
| Transport | two ports of Linux's own `cp210x` driver, `/dev/ttyUSB<n>`. **USB interface 0, "Enhanced COM Port": the stop light. Interface 1, "Standard COM Port": the status** |
| The stop light | 9600 baud, 8N1. Dark at rest; light is a 0 bit. **A stop is a line break held for at least 3 s** (`TIOCSBRK`, then `TIOCCBRK`): the pump stops after 50 ms and is locked after 2 s. The messages that unlock it and change its limits are wl-xreward's (`docs/fast-interface.md` §8.6). Nothing comes back on this port: the answer is in the status line |
| Line coding, status | **115200 baud, 8N1**, as wl-xreward's contract §10 item 5 states |
| Inversion | **none.** Mark (idle) is a dark fibre and space is lit, so the receiver's DATA is a normal UART: "No inversion is set" (contract §11) |
| Line format | **The fast pump's line begins with `XREWARD`** (wl-xreward, 2026-12-24); what follows here is the parked slow design's. **wl-xreward's**, the ASCII `JUICER seq=<u32> armed=<0\|1> why=... cfg=<text> *HH` line of wl-xreward's own `docs/wl-xcon-interface-note.md` §3, ended `\r\n`. The carrier forwards bytes and adds none |
| Config field | `cfg` begins with the fast pump's preset (`q250`, `q250s50` or `q200`, wl-xreward's page for wl-xcon, sixth version of 2026-12-24; a draft). Only `q250` is supported (§4). A host reads it to know which weighing applies. The pump's totals, which wl-xcon compares after each reward (§4), are on the same line |
| Fail-safe | an unpowered or dark status receiver reads HIGH (mark), so the port is silent, not noisy (contract §2.2, §11) |
| Power | the receiver's `+5V_FIB` is the carrier's, from `+12V` (R82). The CP2105, its buffers and the stop light run from the kiosk PC's USB alone: they work with the board off, and are dark and dead with the PC off. About 117 mA at most |

**What the port is not.** It is not `/dev/wl-xarcade-bridge` (§1): it has no frames, no COBS and
no heartbeat. wl-xcon opens it as it opens a serial port on a rig. The carrier's own bridge ignores
it, and loses nothing when it is unplugged.

**Finding it.** The CP2105 comes as 10c4:ea70, and nothing in the carrier's design programs it
(`hardware/part-selection.md` §18). Each chip has its own serial number from the factory. On the kiosk's PC
`deploy/host` installs a udev rule that names both ports by their interface: **`/dev/wl-xarcade-pump-stop`** (00) and
**`/dev/wl-xarcade-pump-status`** (01). Never go by the order of `ttyUSB<n>`. The rule also keeps ModemManager off both: it writes to new
ports, and on the stop port every byte is light. It fits every CP2105, so connect no other one to this PC.
**The two taken for each other: no status arrives, and a stop is not held,** since the driver refuses a break on the Standard port.

**End a break whenever you open the stop port** (`TIOCCBRK`, before anything else). Linux's `cp210x` driver sends no end of a break when the port
is closed, so a program that dies during a stop may leave the light on. That holds the pump stopped, which is the safe side, but no message gets
through until the break ends.

**The light needs the PC awake (R132).** While the PC sleeps, or before it has set the chip up, the board holds the light dark. So a stop
ends if the PC falls asleep during it; the pump is locked after 2 s, before that. **Send wl-xreward's `HELLO` at the start of each session** and look for
`rx` changing in the status line because of it: a broken joint on the board would show only there. How stops are repeated, and when they end, is
wl-xreward's to say (§8.6 of its page): since 2026-12-26 a `HELLO` in the dark comes between two stops that leave no `why=stop`. The board only carries the bytes.

**Timing.** A host that stamps each line on arrival keeps the ±250 ms alignment of §7 with the
witness record (contract §11). The line has no timestamp of its own.

**Checked where.** `docs/bench-day.md` steps 12b (enumeration, the lines, the power cycle of the PC's USB)
and 12c (the receiver's LOW at the status buffer, and the stop light). None of this has been run on a board.

**Sources.** wl-xreward's `docs/fiber-interface-draft.md` and `docs/wl-xcon-interface-note.md`, both
read at `origin/wl-juicer-build` `d0b9144` (2026-12-20): contract §2.2, §10 item 5, §11; the line, §3
of its note. Rulings R77, R79, R82, R124, R125 and R132 of this repository.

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
- **The board knows the whole reward.** The next pulse must go within 30 ms of a dose's end for the pump to
  run at full speed, and a host behind USB and an operating system can't promise that. With one number and one result, the
  host also never has to add up what became of single doses.
- **One dose waits ahead, not more.** More waiting would gain nothing, and all that waits still comes
  after a stop. The lab owner chose this.
- **The result is final and repeated after `HelloAck`.** A result that could still change would be booked too
  early; one that is sent once and never again would be lost with the port.
- **An open doesn't clear the anomaly.** The host's program reconnects by itself, so an open proves nothing about the pump.

---

## Status

As of note revision 21 (2026-12-26).

**Built and tested** (this repository, under `pytest`):

- the frame codec, `wl_xarcade/bridge/protocol.py`, and `protocol-v4.json`, which agree byte for byte;
- the model of the bridge, `wl_xarcade/bridge/policy.py` with `witness.py` and `light.py`: every rule of §3–§5 and
  §7's index counting, as one pure function of state and inputs, and `policy-v4.json`, generated from it: 47 named scenarios and 20
  seeded ones;
- the C core, `firmware/core/bridge_core.c`: held to both vector files, to the model tick by tick in random runs
  with a simulated fast pump, planted flashes and flickers, pulses that the pump takes for two, a stuck light and closings of
  the port, and to a decode fuzz, also under AddressSanitizer and UBSan (`tests/test_c_core.py`,
  `tests/test_c_fast_reward.py`). Cross-compiled for the RP2350's Cortex-M33, it calls no float or
  allocator routine and has no recursion;
- the firmware, `firmware/target/`: it builds with pico-sdk 2.x to a UF2 (`firmware/README.md`,
  "Build"). It runs only in tests and simulation: its platform C (`plat_*.c`) on
  the host, plain and under the sanitizers (`tests/test_plat.py`); the code-strobe PIO program in
  an instruction-level simulator, against §5's strobe row and wl-sync's capture
  (`tests/test_code_out_pio.py`); and the policy boundary as a static check
  (`tests/test_target_boundary.py`);
- the bench client, `wl_xarcade/bench.py` (`python -m wl_xarcade.bench`): a host of this
  note, tested against a fake bridge on a pty (`tests/test_bench.py`). It takes every `Nack`, a jump in the header `seq`
  and a missing dose for a fault, and never retries;
- the rehearsal, `wl_xarcade/rehearse.py`: this C core and a host for hours, with cables pulled, resets, a jammed pump and lost
  pulses, each result held against what the simulated pump did.

**The valid frame vectors are codec-valid, not behaviour-valid.** A frame in
`protocol-v4.json` decodes, but it is not necessarily a frame the bridge would accept in every
state: a `Dose` of 255 decodes and is refused. Behaviour is in `policy-v4.json`.

**Designed and routed, not built:** the carrier board, in its fibre revision (R77: the reward,
witness and status links to wl-xreward are fibre, §9). Its parts are chosen (`hardware/part-selection.md`,
which filled §7's row, and §17 for the fibre parts), its schematic is drawn, and it is placed
(`hardware/carrier/floorplan.md`; 89 × 135.5 mm after R84). It is routed, with its fabrication files in
`hardware/carrier/fab/`, but not ordered or fabricated; a person orders it and brings it up
(`hardware/carrier/bringup.md`). Where the oracle, the C core and this
note disagree, one of them has a bug, and it is fixed before wl-xcon builds on it.

**Measured: nothing.** No carrier has been fabricated or brought up, and the firmware has not run
on an RP2350, and no fast pump exists. **Every light time in §4 is wl-xreward's calculation.** Unmeasured too is how a closing shows on real USB: DTR when a program ends or is killed,
and VBUS when the cable is pulled. The 20 ms answer guarantee, the pulse widths, the heartbeat timeout, the strobe
timing, the scale noise and the ch1 divider ratio are design values, and the built strobe values
above are simulated. The bench day measures them ([`docs/bench-day.md`](bench-day.md)). Read this
note as the designed contract, not as a measured one.
