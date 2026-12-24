# wl-xarcade → wl-xcon interface note: the USB bridge, protocol version 3

**Written 2026-12-06. Protocol version 3. Note revision 9** (2026-12-24: **protocol 3 closes the
three known gaps of protocol 2** (design
[`2026-12-24-protocol-3-link-gaps-design.md`](superpowers/specs/2026-12-24-protocol-3-link-gaps-design.md)).
A closed port ends the session and discards the pulses not started, at once, and one `State`
follows every `HelloAck` (R112; §1, §4). A code whose word the output stage refuses is
`Nack(CODE_REFUSED)`, not `Ack`ed (R113; §3). The MCU's header `seq` counts every message made, so
a jump in it is a lost message (R114; §2). No frame layout changed; the version byte did, and
`Nack.reason` 9 is new, so a version 2 host refuses this bridge. The vectors are
`protocol-v3.json` and `policy-v3.json`; version 2's files are frozen. Not implemented by any host
yet, and wl-xcon goes straight to version 3. Revision 8, 2026-12-21: **strict acceptance is
one reward at a time** (ruling R106). `juicer_ready`, and so the gate on `Dose`, now also needs
nothing owed and nothing queued: a `Dose` while an earlier one's pulses are queued or owed is
`Nack(JUICER_NOT_READY)`. Revision 7 said strict acceptance bounded what a fault can leave in
wl-juicer to the last reward's `k`; it did not, since the line reads ready with doses owed
during a stalled start and in the configuration frame's lit terminator. R106 makes the bound
true (§4, "Ready"). The contract's acceptance and cap rows, §1's restart case, §2's
`juicer_ready` bit, §3's `JUICER_NOT_READY` and `QUEUE_FULL` rows, §4's Ready, cap, anomaly,
restarts and accounting, §5's constants, "Why it is built this way" and Status change to match;
`QUEUE_FULL` can no longer occur. Wording fixes: §2 says `owed` reads 0 while the count is
unknown; §3 and §4 that after a reset a `Dose` meets `NOT_OPEN` and `NOT_ARMED` before
`JUICER_NOT_READY`; §1 and §4 that a pulse HIGH at a close is owed until witnessed or written
off. Status gains a known gap, a `State` lost unseen when the bridge's transmit ring is full
(R110). `policy-v2.json` changed (85 scenarios); `protocol-v2.json` and every byte did not. The
new rulings are R106–R111 in `docs/rulings.md`. Revision 7 was reviewed by wl-xcon (sha256
`8bd1d64c…`) and not merged, and no bridge or host has run protocol 2, so this behaviour change
is still protocol 2, not version 3 (§1). Revision 7, 2026-12-20: **protocol 2, the
bridge paces wl-juicer by its witness** (design
[`2026-12-16-protocol-2-witness-pacing-design.md`](superpowers/specs/2026-12-16-protocol-2-witness-pacing-design.md),
approved as ruling R80, strict as R78). Bytes changed, so the protocol version is 2, and a
version 1 host refuses this bridge (§1). `Session(open=True)` carries `revs`; `State` is 17 bytes
and reports `owed`, `witnessed`, `unwitnessed`, `last_witness_us`, `juicer_ready` and
`witness_anomaly`; `Nack` gains `JUICER_NOT_READY` and `REVS_UNKNOWN` (§2, §3). §4 is rewritten:
the count, the witness decoder, strict readiness, the cap, resync and the anomaly, the send-stop
at a witness fault, restarts (an open's own tick sends the closing session's `State` before its
`Ack`), and the accounting a host can do from `State`. The note cites protocol 2's rulings by
their numbers in `docs/rulings.md`, R89–R105. §5 gains the anomaly's
row and the per-`revs` fault threshold; §6 places `last_witness_us`; §8 says the same witness
receiver feeds the bridge; "Why it is built this way" and Status are brought up to date. The
vectors are `protocol-v2.json` and `policy-v2.json`; the version 1 files are frozen. Revision 6,
2026-12-19: the carrier's links to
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
line and paces it by wl-juicer's witness, streams the scale ADC and runs the room-facing status
light. wl-xcon owns the port: it
implements this protocol as `dio.Card`'s first hardware form (the DIO "Hardware" form) and never
imports this repository (design spec §6.5). **This note, with its vector file, is the whole of
what this repository owes wl-xcon for the bridge.** It is written so the protocol can be built
from it alone.

The conformance test is
[`docs/bridge-vectors/protocol-v3.json`](bridge-vectors/protocol-v3.json). Every frame layout
below was read from this repository's codec (`wl_xarcade/bridge/protocol.py`), and the vector
file is generated from that codec (`python -m wl_xarcade.bridge.vectors --protocol`). A test
holds the file to the codec byte for byte. The bridge's behaviour is
[`docs/bridge-vectors/policy-v3.json`](bridge-vectors/policy-v3.json): 94 scenarios, tick by
tick, generated from the policy oracle (`wl_xarcade/bridge/policy.py`,
`python -m wl_xarcade.bridge.vectors --policy`). Where this note and the vectors disagree, the
vectors are right and this note has a bug. `protocol-v1.json` and `policy-v1.json` are protocol
1's, and `protocol-v2.json` and `policy-v2.json` protocol 2's, all frozen byte for byte; nothing
generates them now (R105).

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
| Protocol version | **3**, reported in `HelloAck.proto`. A host that does not know it refuses the device |
| Framing | COBS, each frame ended by one `0x00`; inner frame `[ver u8][type u8][seq u16][payload][crc16 u16]`, little-endian |
| Integrity | CRC-16/CCITT-FALSE over `ver` through the end of the payload |
| Largest frame on the wire | 25 bytes (`State`) |
| Answer deadline | the bridge answers every host frame within **20 ms** of the host's `write()`. The host's fault threshold is a wl-xcon setting, larger, and unmeasured (§3). Answers are matched by `seq` |
| Heartbeat | host sends every **250 ms**. At **≥ 1 s** without one the MCU disarms and clears its queue; a pulse already started completes (§4) |
| Dose pulse | **10 ms HIGH, then ≥ 50 ms LOW**, one per dose. The bridge carries **dose counts only**; volume comes from wl-juicer's calibration (§4) |
| Dose cap | `Dose(k)` is refused when the pulses queued and not yet started, plus `owed`, plus `k`, would pass **15**, wl-juicer's own queue depth. `owed` is the pulses sent less the doses wl-juicer's witness has shown. Since R106 acceptance needs both at 0, so the cap is never reached (§4) |
| Dose acceptance | **strict, one reward at a time** (rulings R78, R106): only while the witness has been lit for more than **60 ms**, the count is known, **nothing is owed or queued**, and no anomaly is latched; otherwise `Nack(JUICER_NOT_READY)` (§4) |
| Revolutions per dose | `Session(open=True)` carries `revs`, 1–4, from wl-juicer's calibration; any other value is `Nack(REVS_UNKNOWN)` (§3, §4) |
| Re-arm after heartbeat loss | heartbeats resumed, then `Session(open=False)`, then `Session(open=True)`. wl-xcon may do it automatically (§4) |
| Lost messages | the MCU's header `seq` counts every message it makes: a jump is a loss (§2) |
| Closed port | the session ends and the pulses not started are discarded at once; one already HIGH completes (§1, §4) |
| Newly opened port | `Hello`, answered by `HelloAck` and one `State`; then `Session(open=False)` before the first `Session(open=True)` (§1) |
| Host clock | `CLOCK_MONOTONIC` for code send instants and touch stamps. `t_mcu_us` is diagnostic only |
| Scale samples | raw ADC codes, numbered by `index`: §7 says what it counts, where each run's 0 is, and how it pairs with `scale_drdy` edges. The scale factors are in §7's table, keyed by `HelloAck.board_rev`. On board revision 1, ch0 and ch1 come from two ADCs (§7) |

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
The MCU answers with `HelloAck(proto, fw, board_rev)` within 20 ms:

- `proto` is the protocol version, **3**;
- `fw` is the firmware build's version number. It is logged and carries no protocol meaning;
- `board_rev` is the carrier's revision. It selects the scale-factor row in §7.

**A host that does not know `proto` must refuse the device**: it does not send another frame,
and it reports the device as down. It must also refuse in each of these cases:

- the answer decodes with error kind `bad_version`. The MCU speaks a different frame header. A
  protocol 1 or 2 bridge is refused this way: its `HelloAck` is a frame of its own version;
- no `HelloAck` arrives within the host's answer threshold (§3).

**One version at a time.** There is one prototype kiosk, and its bridge is flashed with the
firmware that matches the wl-xcon it runs with (design §4.6). This bridge speaks only version 3:
it decodes an older frame as `bad_version` and answers `Nack(BAD_VERSION)` (§3). wl-xcon
speaks only version 3 and refuses an older bridge.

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

**One `State` follows every `HelloAck` directly** (R112), changed or not. A host that has just
opened the port reads there what the last one left: `owed`, `witnessed` and `unwitnessed`.

**A closed port ends the session (ruling R112).** When the host closes the port, dies, or the cable
is pulled, the bridge does at once what `Session(open=False)` does, without an `Ack`: it disarms and
discards the pulses not yet started, and a pulse already HIGH completes. `owed`, `witnessed`,
`unwitnessed`, `last_witness_us` and the anomaly are kept. The bridge sees a closing as DTR falling,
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
`Session(open=True, revs)` on a newly opened port, the host still sends `Session(open=False)`. It is
always `Ack`ed, open or not (§3), so it costs one round trip and cannot fault, and it keeps the
host's sequence the same whatever the driver did with DTR.

The close discards the pulses not yet started; a pulse already HIGH completes and is in
`owed` until witnessed or written off (§4). The close does not clear `owed`: the pulses
already sent are in wl-juicer, and the bridge keeps counting them (§4).
`State`, which arrives on change and at 1 Hz, reports `session`, `armed` and `owed` for the
log. The reference host is this repository's bench client: `_open_session` in
`wl_xarcade/bench.py` sends the close before every open, and every open carries the
`--revs` it was given. The tests are the restart tests in `tests/test_policy.py` and, for the
bench client, `test_open_on_a_port_a_previous_process_left_open_closes_first` in
`tests/test_bench.py`.

**What a version is.** Protocol version 3 is the frame layout, the type and enum values, and the
behaviour in §1–§5 and §7. Any change to those is version 4. Clarifying this note without changing the bytes
or the behaviour is a note revision. One exception is recorded: version 2 had been reviewed but
not merged, and no bridge or host had run it, when revision 8 changed its §4 acceptance (R106).
Once a bridge or host runs version 3, the rule holds without exception.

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

- `ver` is `3`.
- `seq` is the sender's sequence number. The host numbers its own frames. The MCU answers with the
  host's `seq` inside the `Ack` or `Nack` payload, and that is what the host matches on. The
  header `seq` of a frame the MCU originates (`Scale`, `State`, and the header of `Ack`,
  `Nack` and `HelloAck`) is the MCU's own counter. **It counts every message the MCU makes, of
  all types together, in the order of sending, modulo 65536** (R114). A message that could not be
  sent, because a buffer was full, uses up its number. So within one opening of the port a jump of
  `n` means that `n` messages were lost just before that frame.
  - The host takes the `HelloAck` after each opening as the new start, whatever its number, and
    ignores what comes before it (§1): the counter runs on while no one listens. An MCU reset starts it at 0, but the USB device
    disappears too, so it always comes with a new opening.
  - A lost `State` is made good by the next one, since its counters are cumulative, except across
    an open: if a jump comes before an open's `Ack`, or that `Ack` itself is lost, the closing
    session's last counts may be lost (§4, R102). The host then holds the doses of that session
    that no `State` showed as witnessed to be uncertain (§4, "Accounting").
  - What else a jump means is the host's rule. The bench client calls it a fault.
  - `Scale.index` still detects lost samples, also those lost before a frame was made of them,
    which the header `seq` does not count.
- `crc16` is CRC-16/CCITT-FALSE: poly `0x1021`, init `0xFFFF`, no reflection, no final XOR,
  over bytes `0 .. 3+n`. Check value: `"123456789"` → `0x29B1`.

**Types and payloads.** The `struct` format is in Python notation and is little-endian:

| Type | Direction | Name | Payload | Bytes | Fields |
|---|---|---|---|---|---|
| `0x01` | host → MCU | `Hello` | — | 0 | |
| `0x02` | host → MCU | `Session` | `<BB` | 2 | `open`: 0 closed, 1 open; any other value is `bad_arg`. `revs` u8: wl-juicer's revolutions per dose (§4) |
| `0x03` | host → MCU | `Heartbeat` | — | 0 | |
| `0x04` | host → MCU | `Code` | `<H` | 2 | `word`: u16, `0x0000`–`0xFFFF` |
| `0x05` | host → MCU | `Dose` | `<B` | 1 | `k`: 1–15; anything else is `bad_arg` |
| `0x80` | MCU → host | `Ack` | `<HQ` | 10 | `seq` u16 (the answered frame's), `t_mcu_us` u64 |
| `0x81` | MCU → host | `HelloAck` | `<BIB` | 6 | `proto` u8, `fw` u32, `board_rev` u8 |
| `0x82` | MCU → host | `Scale` | `<IiiB` | 13 | `index` u32, `ch0` i32, `ch1` i32, `status` u8 |
| `0x83` | MCU → host | `State` | `<BBBIHQ` | 17 | `flags` u8, `light` u8, `owed` u8, `witnessed` u32, `unwitnessed` u16, `last_witness_us` u64 |
| `0x8F` | MCU → host | `Nack` | `<HB` | 3 | `seq` u16 (the answered frame's), `reason` u8 |

Every other type value is unassigned.

**`Session.revs`.** Every `revs` byte decodes: the codec does not check it. At an open, the
bridge accepts 1–4 and answers any other value `Nack(REVS_UNKNOWN)` (§3). At a close, `revs` is
carried and ignored; the bench client sends 0.

**`State`'s counts** (§4 defines each):

| Field | Meaning |
|---|---|
| `owed` | pulses sent (from each pulse's leading edge) less the doses witnessed. 0–15. It is kept across a close and an open. After a bridge reset it reads 0, and is not meaningful, while the count is unknown (until the first resync, §4; `juicer_ready` is 0 meanwhile) |
| `witnessed` | doses wl-juicer's witness showed, while something was owed, since the last open. Saturates at 2³²−1 |
| `unwitnessed` | doses written off by resyncs since the last open: "delivered or not". Saturates at 65535 |
| `last_witness_us` | the lit edge of the last dose counted in `witnessed`, on the MCU's microsecond clock, the same as `Ack.t_mcu_us` (§6). 0 before the first since the open |

**`State.flags`.** One bit per flag, bit 0 first:

| Bit | Flag | Meaning |
|---|---|---|
| 0 | `armed` | the bridge is **accepting `Dose`** (§4). This is not the `DOSE_OE` line: for up to 10 ms after a heartbeat loss or a close, `armed` is 0 while `DOSE_OE` stays up to finish a pulse already started |
| 1 | `session` | a session is open |
| 2 | `hb_ok` | a host heartbeat arrived within the last 1 s |
| 3 | `recorder_ok` | a `barcode_out` edge arrived within the last 2.5 s |
| 4 | `witness_fault` | wl-juicer's witness has been dark for at least `T_fault` at the current `revs`, or 1.45 s before any open since the bridge's reset (§4) |
| 5 | `juicer_ready` | a `Dose` would pass the readiness check now: the witness lit for more than 60 ms, the count known, `owed` 0, no pulse queued, no anomaly (§4, R106). So it is 0 from the tick a `Dose` is `Ack`ed until none of its pulses is queued and every one of them that was sent has been witnessed or written off (the rest were cleared unsent, by a close, a heartbeat loss or a witness fault) |
| 6 | `witness_anomaly` | a resync found doses owed that no dark explains; latched until the next open (§4) |
| 7 | — | always 0. A set bit is `bad_arg` |

**Enums.** Any value not listed is `bad_arg`:

| `LightPattern` (`State.light`) | | `NackReason` (`Nack.reason`) | |
|---|---|---|---|
| `0` | `OFF` | `1` | `BAD_VERSION` |
| `1` | `GREEN_SLOW` | `2` | `NOT_OPEN` |
| `2` | `AMBER_IDLE` | `3` | `NOT_ARMED` |
| `3` | `RED_FAST` | `4` | `K_RANGE` |
| | | `5` | `QUEUE_FULL` |
| | | `6` | `BAD_ARG` |
| | | `7` | `JUICER_NOT_READY` |
| | | `8` | `REVS_UNKNOWN` |
| | | `9` | `CODE_REFUSED` |

**Worked examples.** `Dose(k=3)` with `seq = 1`, and `Session(open=False, revs=0)` with
`seq = 2`:

```
inner  03 05 01 00 03 c8 44        ver=3 type=0x05 seq=0x0001 k=3 crc=0x44C8
wire   04 03 05 01 04 03 c8 44 00

inner  03 02 02 00 00 00 1b 69     ver=3 type=0x02 seq=0x0002 open=0 revs=0 crc=0x691B
wire   04 03 02 02 01 01 03 1b 69 00
```

The seq's high byte, and in the close both payload bytes, are zero, so COBS removes them. A
decoder that skips COBS breaks on exactly this kind of frame.

**Decoding, in this order.** The first failure names the error, and nothing after the CRC is
trusted until the CRC has passed:

| Kind | The frame |
|---|---|
| `cobs` | has no terminator, has a `0x00` before the terminator, or has a COBS code byte that runs past the end |
| `short` | is the terminator alone, or its inner frame is under 6 bytes |
| `crc` | fails the CRC |
| `bad_version` | has `ver ≠ 3` |
| `unknown_type` | has an unassigned type |
| `bad_length` | has a payload whose length is wrong for its type |
| `bad_arg` | has a field value outside the tables above |

**Conformance.** `protocol-v3.json` holds two lists:

- `valid`: 62 entries of `{"msg", "seq", "frame_hex", "inner_hex"}`. They cover every type,
  `seq` 0 and `0xFFFF`, `Code` 0 and `0xFFFF`, `Dose` 1 and 15, opens at `revs` 1 and 4 and at
  `revs` 5 and 255 (which decode; the bridge refuses them, §3), closes carrying `revs` 0 and 3,
  `Scale` at the i32 and u32 extremes, every `NackReason`, every `LightPattern`, and `State` at
  every flag and at its counters' extremes, plus 20 seeded random messages. An encoder passes
  when it produces `frame_hex` from `msg` and `seq`. A decoder passes when it returns `msg` and
  `seq` from `frame_hex`. `inner_hex` is the frame before COBS, there to locate a failure.
- `invalid`: 23 entries of `{"frame_hex", "kind", "why"}`, at least two of every kind. Among
  them are a version 1 and a version 2 frame (`bad_version`) and protocol 1's 1-byte `Session` and 2-byte
  `State` payloads (`bad_length`). A decoder passes when it rejects each frame with that `kind`.

`msg` is `{"type": <name>, <field>: <value>, ...}`. It uses the field names of the type table
and of `State`'s flags, JSON booleans for `open` and the flags, JSON integers for `revs` and the
counts, and enum member names (such as `"NOT_ARMED"`) for `reason` and `light`.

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
  `JUICER_NOT_READY` can also mean that wl-juicer changed between the `State` the host read and
  the tick its `Dose` reached the bridge (the line went dark in between). It is a fault all the
  same, and nothing of that `Dose` was queued (R104).

Neither is retried silently. A retried `Dose` can double a reward, and a retried `Code` puts a
duplicate on the record.

| Host sends | `Ack` means | `Nack` reasons | wl-xcon's response to a `Nack` |
|---|---|---|---|
| `Session(open=True, revs)` | the session is open at `revs`, and the MCU has started the scale ADC sequence: the ch0 ADC now, the ch1 ADC after the ch0 ADC's first conversion (§5, §7). The session's `witnessed`, `unwitnessed` and `last_witness_us` are zeroed and the anomaly is cleared; `owed` is kept (§4, R93). If the closing session's counts changed on this tick and no `State` has shown them, a `State` with them goes out just before this `Ack` (§4, R102) | `REVS_UNKNOWN`: **`revs` is outside 1–4.** Checked first, before the session check below, as `K_RANGE` is for `Dose` (R98). Nothing opens, and an open session is left as it was | fault: host bug (the open carried no valid `revs`) |
| | | `BAD_ARG`: **a session is already open; close first.** The ADC is **not** restarted, so sample indices never silently restart. A session can be open when the port is newly opened (§1), so a host that follows §1's close-before-open rule never sees this | fault: host bug (the open was sent without the close §1 requires) |
| `Session(open=False)` | the session is closed and disarmed. Pulses not yet started are discarded, a pulse in progress runs to its full 10 ms and `DOSE_OE` drops when it falls (§4), and the ADCs are stopped. `owed` is kept (§4). The `revs` byte is ignored. Also `Ack`ed when already closed | — | — |
| `Heartbeat` | the 1 s heartbeat deadline is renewed, and an open session not yet armed is armed, unless its heartbeat loss has latched (§4) | — | — |
| `Code(word)` | the word was put on GPIO0–15 and strobed, and **the strobe has fallen** | `CODE_REFUSED`: the output stage did not take the word (R113). It was not strobed and is **not on the record**. Never expected | fault. The code is missing from the record; not retried |
| `Dose(k)` | **k pulses are queued.** This is not delivery: see §4 | `NOT_OPEN`, `NOT_ARMED` | fault. No dose is issued. wl-xcon should never send a `Dose` the bridge cannot take |
| | | `JUICER_NOT_READY` | fault. No dose is issued. The witness was not lit for more than 60 ms, the count was unknown, an earlier `Dose`'s pulses were still owed or queued (R106), or the anomaly was latched (§4). `State.juicer_ready` is 0 in each case, and `State.witness_anomaly` is 1 in the last |
| | | `QUEUE_FULL` | cannot occur since R106: a `Dose` is accepted only with nothing queued or owed (§4). If it ever came, fault: the bridge's count has broken |
| | | `K_RANGE` | fault: host bug |
| any malformed frame (below) | — | `BAD_VERSION`, `BAD_ARG`, `K_RANGE` | fault: host bug or corrupted link |

The `Dose` reasons are checked in the order `K_RANGE`, `NOT_OPEN`, `NOT_ARMED`,
`JUICER_NOT_READY`, `QUEUE_FULL`, and the first that applies is the answer (§4, R105).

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
  - `Dose` with `k` outside 1–15 gets `Nack(K_RANGE)`;
  - every other `unknown_type`, `bad_length` or `bad_arg` gets `Nack(BAD_ARG)`. A protocol 1
    `Session` (1 byte) is `bad_length`;
  - so does a well-formed MCU → host type received by the MCU.

An open whose `revs` is outside 1–4 is not malformed: it decodes, and the bridge answers it
`Nack(REVS_UNKNOWN)` (above).

**`t_mcu_us`.** The MCU's microsecond counter since its last reset, read when the `Ack` is sent.
It is **diagnostic only** (§6).

**Unsolicited frames.** The MCU sends a `State` whenever any of its fields changes, and at 1 Hz
otherwise, and after each `HelloAck` (§1). A change goes out on the tick it happens: each pulse sent, each dose witnessed and
each write-off is a `State`. One tick can carry two: an open's (§4, R102). During a session it sends `Scale` frames (§7). Both arrive
interleaved with answers, so the host reads the port continuously.

**An MCU reset** leaves it closed and disarmed, with the dose line LOW from the reset on. A
pulse HIGH at the reset is cut by the hardware pull-down, and that one dose is ambiguous (§4).
The count is unknown after a reset, so every `Dose` that passes the session checks
(`NOT_OPEN`, then `NOT_ARMED`: the reset closed the session) is `Nack(JUICER_NOT_READY)` until
the first resync (§4). USB
re-enumerates, so the port closes under wl-xcon. That is a fault. Recovery is a new `Hello`, the
close §1 requires, and a new `Session(open=True)`, after which the scale index restarts at 0
(§7).

**A port closed and reopened without an MCU reset** finds no session: the closing ended it (§1,
R112). The counts are as the last process left them. The host's recovery is the same sequence: `Hello`, `Session(open=False)`, `Session(open=True)`.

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

**Revolutions go on the open.** `Session(open=True, revs)` carries the box's revolutions per dose,
1–4, and the bridge's witness decoder uses them for that session's windows (below). The bridge
cannot see the box's setting, so **whether `revs` matches the box is wl-xcon's check**: the status
line's `cfg=<N>rev` (§9) says what the box is set to (design §4.1). With a wrong `revs` the
decoder runs on the wrong windows: at 1 against a box set to 4, every dose reads as a fault, and
the reverse counts faulted doses as completed.

**What wl-juicer's witness says** (wl-juicer's `docs/fiber-interface-draft.md` §3.1, §6 and §9,
read at `origin/wl-juicer-build` `d0b9144`). The bridge reads the witness on the same receiver as
`rwd_dlvr` (§8). **Lit is armed and idle; dark is a dose, a fault, disarmed, off or a cut fibre.**
At the bridge's input, as on `rwd_dlvr`, LOW is lit. wl-juicer queues up to 15 requests; a fault,
a disarm, `PRIME` and `PURGE` hold its queue, and only its power-on reset clears it (draft §6).
Requests past 15 are dropped with no trace on the witness. So the bridge cannot see wl-juicer's
queue, but it can count against it.

### The count

The bridge keeps these numbers. `State` reports the last four (§2):

- **`queued`:** pulses it has `Ack`ed and not yet started. A close, a heartbeat loss and a
  witness fault clear it (below).
- **`owed`:** pulses sent, less doses witnessed. A pulse counts as sent from its **leading
  edge**, the edge wl-juicer times from (draft §9 rule 4). A pulse that is HIGH is already in
  `owed`, and nowhere else.
- **`witnessed`:** doses witnessed while something was owed, since the last open.
- **`unwitnessed`:** doses written off by a resync since the last open (below): "unwitnessed:
  delivered or not", never doses and never "lost" (draft §9 rule 4).
- **`last_witness_us`:** the lit edge of the last dose counted in `witnessed`, on the `Ack`
  clock (§6). It is the time the light returned, not the time the bridge proved it, 35.1 ms
  later.

`witnessed` saturates at 2³²−1 and `unwitnessed` at 65535: neither wraps (R98).

**The cap.** `Dose(k)` is `Nack(QUEUE_FULL)` when `queued + owed + k > 15`. A pulse in progress
counts once, in `owed` (R97). The bridge's own queue is bounded by the same 15, which is wl-juicer's
queue depth (wl-juicer design spec §3.1: "Dose queue depth 15. Saturates — never wraps"). The
bridge drains its queue at up to one pulse per 60 ms. wl-juicer drains at the pump's rate: one
dose per 346.7 ms at one revolution (2.88 doses/s), and 1.56, 1.06 and 0.81 doses/s at two,
three and four (the same §3.1, since wl-juicer's Step 9n, `3edcce1`). **Since R106 the cap is
never reached:** a `Dose` is accepted only with `queued` and `owed` both 0 (Ready, below), and
`k` is at most 15, so `queued + owed` never passes the last accepted `k`. The check stays in
the bridge, last in the order below, as a backstop: wl-juicer's depth in the bridge's own terms.
`QUEUE_FULL` cannot occur as built; a host still handles it, and if it ever comes it is a fault
(§3).

### How the bridge reads the witness

The decoder turns the witness into dark intervals and classifies each one when it ends. It
steps every 100 µs tick (`wl_xarcade/bridge/witness.py`).

- **A dark interval ends only on a lit run longer than 35 ms.** The bridge proves it on the tick
  the run passes 35 ms, and the interval's end is the run's **lit edge**. A lit pulse of 35 ms
  or less inside a dark (wl-juicer's configuration fields, or a bridged dose) does not end it.
- **A dose** is a dark of at least `min_dose` and less than `T_fault` at the session's `revs`,
  after a lit run longer than 35 ms, with no lit pulse inside it.
- **A bridged run is not a dose.** A dark of a dose's length that contains a lit pulse of 35 ms or
  less is a queued dose bridged onto a gate closure's dark (`BridgedHigh`), or two doses bridged
  by a late fall (draft §6). It is not counted, but it explains (below; R91).
- **An explaining dark** is any dark of at least `min_dose` that is not a dose: a fault, a
  disarm, a power-up, a bridged run. A dark that is dose-shaped while nothing of the bridge's was
  owed explains too: the box did not dose for the bridge (R105).
- **A shorter dark** explains nothing and counts nothing.
- **Before any `revs` is known** (from a reset to the first open), no dark is a dose, and a dark
  of at least 152.6 ms (the smallest `min_dose`) explains (R92).
- A dark is classified with the `revs` in force on the tick it is proven. A new open's `revs`
  applies from the tick after its `Ack`.

| `revs` | `min_dose` | `T_fault` |
|---|---|---|
| 1 | 152.6 ms | 500 ms |
| 2 | 448.9 ms | 800 ms |
| 3 | 745.2 ms | 1100 ms |
| 4 | 1041.5 ms | 1400 ms |
| none yet | — | 1450 ms |

The windows are wl-juicer's (design §3; wl-juicer spec, Step 9n table). `revs` is kept after a
close, so between sessions the decoder and the fault use the last open's (R105).

**Counting.** A dose proven while something is owed lowers `owed` by 1, raises `witnessed` and
sets `last_witness_us`. It does so whether or not a session is open: doses witnessed after a close
still lower `owed` and raise `witnessed`, until the next open zeroes the counters (R98).

**`witness_fault`** is the witness dark for at least `T_fault` at the current `revs`, or
**1.45 s** before any `revs` is known. It is timed across lit pulses of 35 ms or less and
measured to the lit edge, so a dose that ends just under `T_fault` never shows a fault, and a dark
that reached `T_fault` stays a fault until its lit run is proven (R96). On an open's own tick the
fault is computed with the previous `revs`; the new `revs` applies from the next tick.

### Ready: strict acceptance, one reward at a time (rulings R78, R106)

A `Dose` is accepted only while all of these hold, and `State.juicer_ready` reports them
together:

- the witness has been **lit for more than 60 ms** (draft §9 rule 2: armed and idle now);
- the count is **known**: after a bridge reset it is unknown until the first resync (below);
- **nothing is owed**: `owed` is 0, so every pulse sent has been witnessed or written off;
- **nothing is queued**: no pulse of an earlier `Dose` is waiting to start;
- **no anomaly** is latched (below).

Otherwise the answer is `Nack(JUICER_NOT_READY)`, and nothing is queued. **So a `Dose` is
accepted only while the box reads armed and idle and nothing the bridge sent is outstanding:
one reward at a time.** The line alone is not enough. It reads lit for more than 60 ms with
doses still owed during a stalled start (lit for up to about 195 ms with a dose commanded), and
in the configuration frame's lit terminator before a re-arm, while the box still holds earlier
requests (draft §9 rule 2). The `owed` and `queued` conditions refuse a `Dose` then.

**What a fault can leave in the box is at most the last accepted `Dose`'s `k`** (R78's premise,
made true by R106). From that `Dose`'s `Ack`, `queued + owed` is `k`, it only falls, and no
other `Dose` is accepted until both are 0. `State.juicer_ready` is 0 from the tick a `Dose` is
`Ack`ed (its first pulse is owed on that tick, or it is queued) until none of its pulses is
queued, every one of them that was sent has been witnessed or written off (the rest were cleared
unsent, by a close, a heartbeat loss or a witness fault), and the line has been lit for more
than 60 ms. "Ready" is still not proof that wl-juicer's own queue is empty (draft §9 rule 2):
what a run before a bridge reset left there is the unknown count's to cover (Restarts, below).

**`Dose(k)` is answered as follows.** These checks run in order, and the first that applies is
the answer:

| Answer | When |
|---|---|
| `Nack(K_RANGE)` | `k` is outside 1–15 (§3, malformed frames). Nothing is queued |
| `Nack(NOT_OPEN)` | no session is open. Nothing is queued |
| `Nack(NOT_ARMED)` | a session is open but not armed: no heartbeat has arrived since the open, or the heartbeat deadline has passed (below). Nothing is queued. This holds even while a started pulse is still finishing |
| `Nack(JUICER_NOT_READY)` | the session is armed but the bridge is not ready (above), including while an earlier `Dose`'s pulses are queued or owed. Nothing of this `Dose` is queued, and the pulses already queued are kept |
| `Nack(QUEUE_FULL)` | `queued + owed + k > 15`. Cannot occur since R106 (above). Nothing of this `Dose` would be queued, and the pulses already queued kept |
| `Ack` | all k pulses are queued |

**An `Ack` means queued, not delivered.** The `k` pulses are in the bridge's queue, and a close,
a heartbeat loss or a witness fault can still clear them before they go out. Delivery shows only
as `witnessed` rising, and the record of delivery is wl-juicer's witness on `rwd_dlvr` (Pi
GPIO23). A `Nack` means nothing of that `Dose` reached the line. With no answer, the outcome is
unknown: it is a fault, and the witness is the record. In every case where welfare charged a
dose that was not queued, reconciling the charge is wl-xcon's.

### Resync, and the anomaly (draft §9 rule 4)

**When it fires.** The bridge resyncs once the witness has been **lit for more than 350 ms since
the later of the end of the last dark and the leading edge of the last pulse sent.** The timer
restarts at every pulse and at every new lit run, and the resync runs once each time the condition
becomes true. A resync means wl-juicer is armed with its queue empty. It runs whether or not a
session is open (R98).

**The lowest `owed` since the last explaining dark.** At each explaining dark the bridge notes
what was owed when the dark ended, and from there it follows `owed` down as doses are witnessed.
**Only requests sent before the dark ended count toward it.** A pulse whose rising edge is at or
after the dark's lit edge is not explained by that dark, even though the bridge proves the dark's
end 35.1 ms later. Each resync forgets it.

**What it does,** in this order:

- **the count is unknown** (after a bridge reset): `owed` becomes 0, known. Nothing is added to
  `unwitnessed`;
- **`owed` is 0:** nothing;
- **`owed` is no higher than the lowest it has been since the last explaining dark:** that dark
  explains it. `owed` is written off: `unwitnessed` rises by `owed`, and `owed` becomes 0;
- **otherwise** (no explaining dark since the last resync, or `owed` above that lowest): the
  witness has lost doses silently, for example a stuck-lit witness, a far end that reads lit, a
  dead reward link or a drop at a full queue (draft §6). The bridge **latches
  `witness_anomaly`**: it refuses every `Dose` with `Nack(JUICER_NOT_READY)` until a new open,
  and the light shows `RED_FAST` while a session is open (§5). `owed` is left as it is.

The anomaly does not disarm. A close keeps it; the next `Session(open=True)` clears it (R93).
The `owed` it found unexplained is kept across that open, so a later resync with no explaining
dark latches it again. **Since R106 that `owed` also refuses every `Dose` after the open**
(`JUICER_NOT_READY`) until those doses are witnessed or written off: a dark that explains them
(the box disarmed and re-armed, or power-cycled) and the resync after it, or a bridge reset,
whose first resync sets the count to 0.

**Why 350 ms:** a re-arm with doses held can stay lit for up to about 320 ms before its first dose
goes dark (draft §6, §9). **What it guarantees** (draft §9 rule 4): a stuck-lit witness stops the
bridge within 15 pulses of the failure, or after the first if pulses are more than 350 ms apart.
Since R106 it stops sooner: within the one reward whose pulses are never witnessed, since no
`Dose` is accepted while they are owed.

### A witness fault stops sending (draft §9 rule 3; R99)

**While `witness_fault` holds, the bridge discards its queued pulses**, exactly as a close does,
**and starts no pulse.** A pulse already HIGH completes (ruling R24, below). The session stays open
and armed, and every `Dose` meanwhile is `Nack(JUICER_NOT_READY)`, because the line is dark. The
discarded pulses were `Ack`ed but never sent: in the accounting below they are cleared.

Rule 3 binds the sender: a request into a dark box is held there and delivered after the re-arm,
unpaced (draft §6, §9 rule 3). So a fault can leave in the box only what was owed when
`witness_fault` turned true.

### Arming, host silence and the session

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

**A started pulse always completes** (ruling R24). The same rule holds at `Session(open=False)`,
at a closing of the port and at a witness fault. Every edge the bridge sends is a full 10 ms pulse, so wl-juicer's input
sees each one unambiguously, and **wl-juicer counts that dose**. The pulse is in `owed` from its
leading edge. wl-xcon's reconciliation should expect it: a dose `Ack`ed before the loss or the
close whose pulse had started is sent, and is in `owed` until it is witnessed when wl-juicer
delivers it, or written off. The doses
still queued on the bridge are not sent. The next pulse after a re-arm still waits 50 ms LOW
from that pulse's fall.

**Only an MCU reset can cut a pulse.** A power loss, a RUN-pin reset or a watchdog reset
releases the dose buffer's enable and input to their hardware pull-downs, so a pulse HIGH at
that instant ends early. **That one dose is ambiguous**: wl-juicer may or may not have counted
it, and its witness on `rwd_dlvr` decides. The record is the witness, as it is for every dose.

**Doses already in wl-juicer's own queue may still complete** after a close, a heartbeat loss or
a fault: wl-juicer holds its queue through a disarm or a fault and delivers it at the re-arm (draft
§6). The bridge keeps counting them: each one witnessed lowers `owed` and raises `witnessed`, with
or without a session. It does not mark a dose as late; R78 makes that wl-xcon's record.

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

**A closed port disarms at once** (R112), without waiting for the 1 s: the same as a
`Session(open=False)`, and no `Ack` (§1). For reconciliation, the doses the previous process had
`Ack`ed are its own: the new process never saw those `Ack`s, and the witness on `rwd_dlvr` is the
record of which were delivered. The previous process's pulses that were sent are still in `owed`,
which the new process reads from the `State` after its `HelloAck`. Which of the `Ack`ed doses were
discarded unsent is not reported apart: `State` counts what was sent, not what was asked.

### Restarts

- **A bridge reset.** wl-juicer may still hold requests the previous run sent, so the count is
  **unknown**, and every `Dose` that passes the session checks (`NOT_OPEN`, `NOT_ARMED`: the
  reset closed the session) is `Nack(JUICER_NOT_READY)` until the first resync: lit for more
  than 350 ms with nothing sent since the reset (design §4.5). `State.owed` reads 0 meanwhile,
  and means nothing until that resync. Requests a previous run left in the
  box have drained by then, or the line stays dark. That resync sets `owed` to 0 and adds nothing
  to `unwitnessed`. Doses witnessed before it are not counted. So the bridge does not report
  what became of the doses owed before a reset: the host's last `State` before it says how many
  were owed, and the witness on `rwd_dlvr` is the record.
- **A wl-juicer power cycle** clears its queue. The line is dark for longer than `T_fault` and
  then shows the boot-time frame. That dark explains what was owed, and the resync writes it off
  to `unwitnessed`.
- **A close**, by `Session(open=False)` or by the port closing, clears `queued`. It keeps `owed`, whether the count is known, the lowest `owed`
  since the last explaining dark, and the anomaly: those requests are in wl-juicer. It keeps
  `revs` for the decoder.
- **A new open** zeroes `witnessed`, `unwitnessed` and `last_witness_us` and clears the anomaly
  (R93). It keeps `owed`, whether the count is known, and that lowest `owed`. Its first `Dose` is
  still refused until it is ready: with `owed` kept, until those doses are witnessed or written
  off (R106).
- **The open's own tick** (R102). Within a tick the bridge steps the witness before it answers
  the tick's frame (`wl_xarcade/bridge/policy.py`, its docstring's step order). So a dose
  proven, a write-off or an anomaly latched on the tick a valid open arrives belongs to the
  closing session. Before the open resets the counters, the bridge sends a `State` with the
  closing session's values, if `witnessed`, `unwitnessed`, `last_witness_us` or the anomaly
  differ from the last `State` it sent. Then comes the open's `Ack`, then the new session's
  `State`. That tick can carry up to four frames, in this order: a `Code`'s `Ack` (§3), the
  closing session's `State`, the open's `Ack`, and the new session's `State`. The closing
  `State` shows `session` 0, and it may carry the closed session's `witness_anomaly` 1 just
  before the `Ack` that clears it.

### Accounting: where every `Ack`ed dose goes (R95)

The bridge reports counts, not doses: **the witness carries no identity**, so no frame can say
which request a witnessed or written-off dose was. What a host can derive from `State` and its
own `Ack`s is this.

**The identity, per session.** From an open's `Ack` until the next open:

    pulses sent this session = Δwitnessed + Δunwitnessed + (owed − owed at the open)
    doses Acked this session − pulses sent this session = doses cleared

- `owed at the open` is the `owed` of the `State` the bridge sends on the open's own tick, right
  after its `Ack`; that `State` also shows `witnessed` and `unwitnessed` at 0. The Δ are counted
  from it.
- **Cleared** doses were `Ack`ed and discarded before their pulse started: at a close, at a
  heartbeat loss, or at a witness fault. An MCU reset discards them too, and ends the count
  (Restarts, above).
- The counters keep counting after a close, until the next open zeroes them: doses witnessed while
  closed, and a resync while closed, still move them. **The host banks a session's `witnessed`
  and `unwitnessed` from the last `State` it receives before the next open's `Ack`.** That
  `State` includes anything the open's own tick resolved (Restarts, above; R102).
- So **every `Ack`ed dose ends in exactly one of: cleared, witnessed, unwitnessed, or still
  owed**, and this holds across an open: a dose resolved on the open's own tick is in the
  closing session's last `State`, and is not in the new session's `owed`.
- **`unwitnessed` rises by exactly the number written off, at the resync**, in the `State` of that
  tick, and `owed` falls to 0 in the same `State`.
- **Which outstanding dose was uncertain is unknowable.** The witness carries no identity.

**The candidate set for a write-off** is every dose sent since the last `State` that showed
`owed == 0` with the count known, the clean slate, excluding those `Ack`ed but cleared (after a
reset `owed` reads 0 before the count is known, §2; that is not a clean slate). `State` goes out
on every change, so the host sees each `owed == 0` moment. Since R106 one `Dose` at most is
accepted between two such moments, so the set is the pulses of that `Dose` that were sent. It is
**not** "the last `owed` doses in `Ack` order": a fault that holds wl-juicer's queue breaks
first-in-first-out. The dose in progress at a stall is ended and abandoned, and is never
witnessed, while the requests queued behind it are delivered after the re-arm and witnessed
(draft §6, Step 9p). The bridge's own queue is first in, first out: it sends pulses in the order
it `Ack`ed them, and a clearing discards the ones not yet started, the latest `Ack`ed.

What wl-xcon does with that set is wl-xcon's rule, not this note's. This note gives what is
needed to apply one.

**The open's own tick.** A dose proven, a write-off or an anomaly latched on the tick a valid
open arrives is reported in a `State` sent just before that open's `Ack`, with the closing
session's counts (Restarts, above; R102). So the closing session's last `State` before the
`Ack` and the new session's first `State` after it agree on `owed`, and the identity holds for
both sessions with nothing lost between them. An anomaly latched on that tick shows in that
`State`, and the open then clears it; the `owed` it found is kept, and a later resync with no
explaining dark latches it again (above).

**Saturation.** `witnessed` saturates at 2³²−1 and `unwitnessed` at 65535. The identity holds
until a counter saturates.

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
| `RED_FAST` | witness fault: wl-juicer's witness dark (HIGH at the bridge) for **`T_fault`** at the current `revs`, or **1.45 s** before any open since reset (§4), **only while a session is open** |
| `RED_FAST` | witness anomaly: a resync found doses owed that no dark explains (§4), **only while a session is open**. Latched until the next open |
| `RED_FAST` | session open but **disarmed**: the heartbeat was lost and the session has not been re-armed by a close and an open (§4) |
| `GREEN_SLOW` | session open and armed, everything above OK |
| `AMBER_IDLE` | otherwise: no session open; or a session open and waiting for its first heartbeat after the open (neither armed nor disarmed by a loss) |

- A witness held HIGH while idle is not a fault on the light. wl-juicer's witness reads HIGH
  whenever the pump is powered off, priming or purging (wl-juicer design spec §2.2), and staff
  flush between sessions (spec §9.4). `State.witness_fault` still reports it, session or not.
- `T_fault` is the nominal dose duration + 200 ms (wl-juicer design spec §2.2): 500, 800, 1100
  and 1400 ms at 1–4 revolutions, at the published 300 ms revolution (its §3.1, since its
  Step 9n). Before any open since reset no `revs` is known, and the threshold is 1.45 s,
  wl-juicer's own bound on its largest legal `T_fault` plus 50 ms: "the largest legal `T_fault`
  plus 50 ms (1450 ms)" (its §2.2.1): 4 × 300 + 200 = 1400 ms, plus 50 ms.
- On an open's own tick the fault row uses the previous `revs` (or 1.45 s); the open's `revs`
  applies from the next tick (§4).
- A latched anomaly is red, not green, for the same reason as the next bullet: the bridge
  refuses every `Dose` until wl-xcon closes and reopens the session.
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
| Dose cap | `queued + owed + k` ≤ 15; never reached since R106 |
| Dose acceptance | witness lit for more than 60 ms, count known, nothing owed or queued, no anomaly (R106) |
| Recorder-silent timeout | 2.5 s |
| Witness: longest lit pulse that does not end a dark | 35 ms (a dark ends on a lit run longer than 35 ms) |
| Witness: ready | lit for more than 60 ms |
| Witness: resync | lit for more than 350 ms since the later of the dark's end and the last pulse's leading edge |
| Witness: dose window | `min_dose` ≤ dark < `T_fault`, by `revs` (§4's table) |
| Witness-fault threshold | `T_fault` at the current `revs`; 1.45 s before any open since reset |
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
- **`State.last_witness_us` is on the same counter.** It is the lit edge of the last witnessed
  dose as the bridge saw it, so wl-xcon's log of a dose need not rest on when the `State` frame
  arrived, and it compares directly with the `t_mcu_us` of the `Ack`s since the same reset. It is
  not on the recorder clock: the witnessed dose's time on the record is its `rwd_dlvr` edge (§8).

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
| 3–7 | 0 in protocol 3 |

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
| 23 | `rwd_dlvr` | wl-juicer's witness: a fibre receiver (HFBR-2412TZ) with a 680 Ω pull-up to `+3V3`, then an SN74LVC1G17 (ruling R77). The same buffered line is the bridge MCU's witness input (§4). LOW is lit |
| 24 | `lick` | IR lick sensor |
| 25 | `scale_drdy` | the scale ADC's data-ready, wired directly (§7) |
| 27 | `cam_frame_beh` | face camera exposure output, opto-isolated |
| 18, 19, 21, 26 | spare | unwired |

**The witness's path.** wl-juicer's witness fibre ends at the carrier's HFBR-2412TZ (R77); its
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

**What the port is not.** It is not `/dev/wl-xarcade-bridge` (§1): it has no frames, no COBS and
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
- **The cap counts what wl-juicer may hold** (R97). wl-juicer drops requests past 15 with no trace on
  the witness. Counting `owed` from each pulse's leading edge until its dose is witnessed keeps
  the bridge from ever sending a 16th (design §1, §4.1). Since R106 one reward at a time keeps
  it well below that, and the cap is never reached.
- **Strict acceptance, one reward at a time** (R78, R106). Each reward is one `Dose(k)`, and a
  `Dose` is accepted only when the line reads armed and idle and nothing the bridge sent is owed
  or queued. So it refuses only a reward earned while the last is still being delivered or not
  yet accounted for, and then visibly, and what a fault can leave in wl-juicer's queue is at
  most the last reward's `k`. A lit line alone would not do it: it also reads ready during a
  stalled start and a configuration frame's terminator, with doses owed (R106).
- **A write-off is a count, not a list** (R95). The witness carries no identity, so no byte could say
  which request was uncertain. The bridge reports how many, and when; §4's accounting is
  everything a host can know.
- **A witness fault clears the queue** (R99). A request into a dark box is held there and delivered
  after the re-arm, late and unpaced. Discarding at the fault, as a close does, keeps those out
  of the box, and the host sees them as cleared.

---

## Status

As of note revision 9 (2026-12-24).

**Built and tested** (this repository, under `pytest`):

- the frame codec, `wl_xarcade/bridge/protocol.py`, and its vector file
  `docs/bridge-vectors/protocol-v3.json`. They agree byte for byte, and §2 was read from that
  code;
- the post-CRC `seq` on errors: a frame that passed its CRC and then failed is reported with its
  header's `seq` and type, so it is `Nack`ed with that `seq` (§3);
- the witness decoder, `wl_xarcade/bridge/witness.py`: §4's classifications, the 35 ms
  boundary on both sides, and the dose window at both edges for every `revs`
  (`tests/test_witness.py`);
- the policy oracle, `wl_xarcade/bridge/policy.py` with `light.py`: every rule of §3–§5 and
  §7's index counting, as one pure function of state and inputs;
- its scenario vectors, `docs/bridge-vectors/policy-v3.json`, generated from the oracle and held
  to it by a test: 74 named scenarios and 20 seeded ones, each seeded one against a simulated
  wl-juicer driven by the dose line (`tests/test_vectors_policy.py`). The invariants checked on
  every tick include `queued + owed` ≤ 15, the dose line HIGH only inside a pulse of an
  `Ack`ed `Dose` (R94), and, since R106, nothing owed or queued at each `Dose`'s `Ack` and
  never more than the last accepted `k` between them;
- the vector files of protocols 1 and 2, frozen: a test pins their hashes;
- the C core, `firmware/core/bridge_core.c`: built for the host and held to both version 3 vector
  files, to random differential runs against the oracle (one with heartbeat losses and a
  witness that follows the dose line, R111; one with closings of the port and refused codes) and one of its witness decoder against
  `witness.py`, and to a decode fuzz, also under AddressSanitizer and UBSan
  (`tests/test_c_core.py`). Cross-compiled for the RP2350's Cortex-M33, it calls no float or
  allocator routine and has no recursion;
- the firmware, `firmware/target/`: it builds with pico-sdk 2.x to a UF2 (`firmware/README.md`,
  "Build"). It runs only in tests and simulation: its pure platform C (`plat_*.c`: the frame
  splitter, the rings, the header seq, the ADC start sequence, the sample pairing, the light) on
  the host, plain and under the sanitizers (`tests/test_plat.py`); the code-strobe PIO program in
  an instruction-level simulator, against §5's strobe row and wl-sync's capture
  (`tests/test_code_out_pio.py`); and the policy boundary as a static check
  (`tests/test_target_boundary.py`);
- the bench client, `wl_xarcade/bench.py` (`python -m wl_xarcade.bench`): a host of this
  note, tested against a fake bridge on a pty that answers as the oracle does
  (`tests/test_bench.py`). It closes before every open, takes a jump in the header `seq` for a fault, and
  the restart cases are pinned against the oracle (`tests/test_policy.py`, ruling R62). Every
  open carries `--revs N` (1–4, no default). Before a `Dose` it waits up to 1.5 s for
  `State.juicer_ready` (R101), and never retries a `Nack`. It prints a latched `witness_anomaly` as a
  `WARN` line, and `--strict-witness` makes it a fault once the run's own open is `Ack`ed; one
  carried in from before that open, which clears it, stays a `WARN` (R108). A `State` showing
  `witness_fault` during a `dose` run fails it, since the fault discarded the queue (R99, R109).
  One test runs `dose 3` against a fake
  wl-juicer whose witness follows the dose line, and ends with `owed` 0, `witnessed` 3 and no
  anomaly.

**Known gaps of protocol 2, closed in protocol 3:** disarm on DTR drop (R112), a refused code word
(R113), a `State` dropped at the bridge's transmit ring (R64 and R110, now R113 and R114). None is known in
protocol 3's design. What only real USB can show is listed under "Measured" below.

**The valid frame vectors are codec-valid, not behaviour-valid.** A frame in
`protocol-v3.json` decodes, but it is not necessarily a frame the bridge would accept in every
state: an open at `revs` 5 decodes and is refused. Behaviour is in `policy-v3.json`.

**Designed and routed, not built:** the carrier board, in its fibre revision (R77: the reward,
witness and status links to wl-juicer are fibre, §9). Its parts are chosen (`hardware/part-selection.md`,
which filled §7's row, and §17 for the fibre parts), its schematic is drawn, and it is placed
(`hardware/carrier/floorplan.md`; 89 × 135.5 mm after R84). It is routed, with its fabrication files in
`hardware/carrier/fab/`, but not ordered or fabricated; a person orders it and brings it up
(`hardware/carrier/bringup.md`). Where the oracle, the C core and this
note disagree, one of them has a bug, and it is fixed before wl-xcon builds on it.

**Measured: nothing.** No carrier has been fabricated or brought up, and the firmware has not run
on an RP2350. That includes how a closing shows on real USB: DTR when a program ends or is killed,
and VBUS when the cable is pulled. The 20 ms answer guarantee, the pulse widths, the heartbeat timeout, the strobe
timing, the scale noise and the ch1 divider ratio are design values, and the built strobe values
above are simulated. The bench day measures them ([`docs/bench-day.md`](bench-day.md)). Read this
note as the designed contract, not as a measured one.
