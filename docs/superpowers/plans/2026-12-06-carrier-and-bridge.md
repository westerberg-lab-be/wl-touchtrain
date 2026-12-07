# Touchtrain carrier, bridge firmware and interface note Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The reduced sync module's carrier board for a Raspberry Pi 5, its USB bridge MCU's
firmware, and the versioned interface note wl-xcon builds its DIO "Hardware" form against.
Everything is designed and host-tested; the board is fabricated and brought up on the bench.

**Architecture:** One KiCad board, generated from Python as wl-juicer's and wl-sync's are. It
carries:
- the Pi 5's GPIO map from spec §6.2;
- an RP2350B module acting as the host's USB bridge (16-bit codes + strobe, dose drive with a
  default-off output enable, scale ADC, status light);
- wl-juicer's dose and witness front ends;
- the sensor inputs.

Bridge policy is a pure Python tick (`wl_touchtrain.bridge`), which is the oracle. A portable C
core mirrors it and is tested on the host through ctypes. A policy-free platform layer on the
RP2350B calls the core.

**Tech Stack:**
- KiCad 10.0.5 + `kicad-cli`, with generators vendored from wl-juicer, and the kicad-happy skills;
- ngspice for front-end testbenches;
- Python ≥ 3.11 with pytest (oracle, codec, contract tests, ctypes harness);
- C11 with the Raspberry Pi pico-sdk 2.x and TinyUSB (CDC-ACM), `arm-none-eabi-gcc`, CMake,
  `picotool`, and a Raspberry Pi Debug Probe (SWD).

**Spec:** [`../specs/2026-12-06-wl-touchtrain-kiosk-design.md`](../specs/2026-12-06-wl-touchtrain-kiosk-design.md)
§3.2, §3.5, §6, §9.2–9.3, §10, §14 and §16. Sections are written `§n`.

## Global Constraints

Copied from the spec or its sources. Every task's requirements implicitly include this section.

**The recorder (wl-xsync, unforked).**
- **Event codes are 16 data bits on Pi GPIO0–15 with the strobe on GPIO16.** wl-xsync's PIO
  program hard-codes `in pins, 16` (§3.2).
- **Strobe contract** (wl-sync `wl_sync/rp1/backend.py:1017-1024`):
  - the code is stable before the strobe rises and is held **≥ 2.5 µs after**;
  - the strobe is **high ≥ 1 µs and low ≥ 1 µs**;
  - successive rises are **≥ 6 µs** apart.
  
  This plan's values: setup 1 µs, high 3 µs, hold 4 µs, minimum period 10 µs.
- **Kiosk Pi GPIO map** (§6.2): `barcode_out` 17, `pd1_comp` 20, `rwd_cmd` 22, `rwd_dlvr` 23,
  `lick` 24, `scale_drdy` 25, `cam_frame_beh` 27. Spares are 18, 19, 21 and 26.

**The Pi 5 header.**
- **GPIO2/3 carry 1.8 kΩ pull-ups on the Pi.** The MCU must actively drive every code line in
  both states; nothing may rely on a pull.
- **No HAT ID EEPROM** on the carrier. GPIO0/1 are code bits.
- **The Pi's serial console is disabled** (`enable_uart=0`), because GPIO14/15 are code bits.

**wl-juicer's dose input** (§3.5):
- 5 V logic through **100 Ω**, active-HIGH, idle LOW;
- one rising edge per 50 µL dose;
- this plan's pulse: **10 ms HIGH, then ≥ 50 ms LOW**;
- **the line is LOW from power-up through every boot**, because a glitch is a real dose.

**wl-juicer's witness** (§3.5):
- **10 kΩ pull-up to +3V3 on this board** (its floor is computed in Task 10 from wl-juicer's witness opto, ruling R21), then 100 Ω + BAT54S + buffer;
- decoded by `wl_juicer/witness.py`, never by counting edges.

**Dose enable is off by default** (§6.5). A pull resistor holds the dose buffer's output enable
inactive independently of the MCU. The buffer input has a pull-down. The MCU enables it only:
- after `SESSION open`, with
- heartbeats inside **1 s** (period **250 ms**).

On heartbeat loss it drops the enable and refuses doses until a fresh `SESSION open` (§6.5
condition 4).

**`rwd_cmd` is tapped after the dose buffer**, so the recorder sees the line as driven. A
disabled enable shows nothing.

**Every inbound panel line** uses the house front end: 100 Ω → BAT54S → buffer.

**PCB-mount BNCs only:** `Connector_Coaxial:BNC_TEConnectivity_1478204_Vertical`, orderable as
**Amphenol RF 112404** (wl-shook `docs/wl-sync-bnc-warning.md`).

**Protocol version 1** (Task 2) is the only one this firmware speaks. The MCU reports it in
`HELLO_ACK`.

**Clocks:** host times are on `CLOCK_MONOTONIC` (§6.5 condition 2). The MCU's own µs counter is
diagnostic only, never a record time.

**Scale ADC.** Two channels, simultaneous:
- **ch0, drip-catch load cell:** one 50 mg dose must be resolvable;
- **ch1, mass module:** ±5 V, ≥ 100 kΩ input, ~0.49 mV per dose.

The ADC's own DRDY drives Pi GPIO25 directly. Sample *n* after `SESSION open` is the *n*-th
DRDY edge after the ADC is started, because the MCU starts it on open.

**≤ 12 V** on every conductor that leaves the carrier toward the front module (§5.2).

## Review Focus

1. **The host process crashes mid-burst.** Queued pulses already on the wire complete, the next
   heartbeat deadline drops the enable, and no pulse after the deadline reaches the BNC. Pinned
   in Task 3 (`test_burst_truncated_at_heartbeat_loss`) and Task 6.
2. **A malformed or truncated USB frame** (CRC error, bad COBS, unknown type, wrong version) is
   NACKed or dropped without a dose or a code. Pinned in Task 1 (`test_fuzzed_frames_never_decode_to_dose`).
3. **Two code writes closer than the strobe period.** The second waits; neither is merged.
   Pinned in Task 3 (`test_back_to_back_codes_respect_min_period`) and in Task 7's PIO check.
4. **The MCU resets while the Pi and host keep running.** The dose line stays LOW through reset,
   and the state after reset is closed and disarmed. Pinned in Task 3
   (`test_reset_state_is_disarmed`) and in the Task 14 bench row.
5. **The ADC is restarted without a session change.** Sample indices must never silently restart.
   A restart is refused while a session is open. Pinned in Task 3
   (`test_adc_restart_refused_while_open`).

## Who executes what

- **[agent]**: oracle, codec, note, C core, firmware, generators, contract tests, SPICE,
  placement, BOM files.
- **[human]**: ordering, routing (no headless Specctra path; see wl-juicer's plan), flashing on
  hardware, bench measurements.
- **[human-led]**: the agent prepares the constraint set and checks; a person drives the tool.

## File structure

| Path | Responsibility |
|---|---|
| `pyproject.toml`, `wl_touchtrain/__init__.py` | Package scaffold; `dev` extra with pytest |
| `wl_touchtrain/bridge/protocol.py` | Frame codec: COBS, CRC-16, message types (the wire format) |
| `wl_touchtrain/bridge/policy.py` | Pure tick: session, heartbeat, dose enable and pulses, code queue, ADC gating |
| `wl_touchtrain/bridge/light.py` | Pure function: status inputs → light pattern |
| `wl_touchtrain/bridge/vectors.py` | Generates the protocol and policy vector files |
| `wl_touchtrain/bench.py` | Bench-only CDC client (never run alongside wl-xcon) |
| `docs/wl-xcon-interface-note.md` | The note: versioned protocol, failure semantics, clocks, GPIO map, scale stream |
| `docs/bridge-vectors/protocol-v1.json`, `policy-v1.json` | Vectors wl-xcon and the C core test against |
| `docs/wl-juicer-counterpart-note.md` | How this carrier meets wl-juicer §2.1 and §2.3 |
| `firmware/core/bridge_core.{h,c}` | Portable C mirror of `policy.py` and `protocol.py` |
| `firmware/host/Makefile` | Builds `libbridge_core.so` for the host |
| `firmware/target/` | pico-sdk CMake project: `main.c`, `pins.h`, `code_out.pio`, `usb.c`, `adc.c`, `light.c` |
| `firmware/README.md` | Boundary rule (no policy in `target/`), build and flash |
| `hardware/gen/kicad_sch.py`, `kicad_pcb.py` | Vendored from wl-juicer, unchanged |
| `hardware/gen/gen_touchtrain_lib.py` | Custom symbols (PGA2350 module, Pi 5 header if absent) |
| `hardware/gen/gen_carrier.py` | Root sheet and hierarchy |
| `hardware/gen/gen_carrier_{pi_mcu,reward,sensors,scales,power_light}.py` | One generator per sheet |
| `hardware/gen/gen_carrier_pcb.py` | Placed, unrouted board from the netlist |
| `hardware/gen/check_carrier_netlist.py` | Netlist parser for tests and the PCB generator |
| `hardware/carrier/` | Generated `.kicad_sch`/`.kicad_pcb`, ERC/DRC reports, `fab/`, BOM files |
| `hardware/part-selection.md`, `hardware/datasheet-params.toml` | Primary-source part decisions |
| `hardware/spice/*.cir`, `tests/test_spice_*.py` | Front-end testbenches |
| `hardware/carrier/bringup.md`, `docs/bench-day.md` | Bring-up and bench rows from spec §16 |
| `tests/` | Codec, policy, vectors, C core, netlist contract, pin-map agreement, geometry |

## Net names (contract)

Each sheet generator asserts its own `CONTRACT_NETS`. Task 12 asserts that the union is exactly
this table.

| Class | Names |
|---|---|
| Power | `+12V`, `+5V`, `+3V3`, `GND` |
| Code bus | `CODE0`…`CODE15`, `STROBE` |
| Reward | `DOSE_MCU`, `DOSE_OE`, `DOSE_5V`, `RWD_CMD`, `WITNESS`, `BARCODE` |
| Sensors | `PD_COMP`, `LICK`, `CAM_FRAME` |
| Scales | `ADC_DRDY`, `ADC_SCLK`, `ADC_MOSI`, `ADC_MISO`, `ADC_CS_N`, `ADC_SYNC_RST_N`, `LC_CS_N`, `LC_DRDY` (ADS1220 for ch0, ruling R18) |
| Light | `LIGHT_R`, `LIGHT_G`, `LIGHT_A` |
| USB | `USB_DP`, `USB_DM`, `VBUS_HOST`, `VBUS_SENSE` |

## Pin maps (contract)

| MCU (RP2350B) GPIO | Net | Pi GPIO | Net |
|---|---|---|---|
| 0–15 | `CODE0`–`CODE15` | 0–15 | `CODE0`–`CODE15` |
| 16 | `STROBE` | 16 | `STROBE` |
| 17 | `DOSE_MCU` | 17 | `BARCODE` |
| 18 | `DOSE_OE` | 20 | `PD_COMP` |
| 19 | `WITNESS` (buffered copy) | 22 | `RWD_CMD` |
| 20 | `BARCODE` (input) | 23 | `WITNESS` |
| 21 | `ADC_DRDY` | 24 | `LICK` |
| 22 | `ADC_SYNC_RST_N` | 25 | `ADC_DRDY` |
| 23 | `LC_CS_N` (ADS1220, ruling R18) | | |
| 24 | `LC_DRDY` (ADS1220, ruling R18) | | |
| 25 | `VBUS_SENSE` (divided `VBUS_HOST`, gates the USB D+ pull-up, ruling R34) | | |
| 32–35 | `ADC_MISO`, `ADC_CS_N`, `ADC_SCLK`, `ADC_MOSI` (SPI0) | 27 | `CAM_FRAME` |
| 36, 37, 38 | `LIGHT_R`, `LIGHT_G`, `LIGHT_A` | | |

`firmware/target/pins.h` and `gen_carrier_pi_mcu.py` both carry this table. Task 12 parses both
and asserts that they agree with the netlist.

## Asks sent alongside this plan

These are messages, not tasks. Each answer is recorded in `docs/next-session.md`.

- **wl-xsync:** per-board `GPIO_MAP` with `lick` on 24 and `scale_drdy` on 25 (§6.2). Task 14's
  scale and lick rows need it on the recorder. Until then, the bench verifies those lines with a
  scope.
- **wl-juicer:** is a hot-water flush acceptable through the pump tube and head (§9.4)?

---

### Task 1: Package scaffold, manifest, and the frame codec [agent]

**Files:**
- Create: `pyproject.toml`, `wl_touchtrain/__init__.py`, `wl_touchtrain/bridge/__init__.py`, `wl_touchtrain/bridge/protocol.py`, `tests/test_protocol.py`
- Modify: `wl.yaml`

**Interfaces:**
- Produces:
  - `PROTOCOL_VERSION = 1`;
  - `encode(msg: Msg, seq: int) -> bytes` and `decode(frame: bytes) -> Msg | DecodeError`; `DecodeError.kind` is one of `cobs`, `crc`, `short`, `bad_version`, `unknown_type`, `bad_length`, where a frame
    is COBS-encoded and `0x00`-terminated;
  - inner layout `[ver u8][type u8][seq u16 LE][payload][crc16 LE]`, with CRC-16/CCITT-FALSE over
    `ver..payload`;
  - `Msg` dataclasses:
    - host → MCU: `Hello()`, `Session(open: bool)`, `Heartbeat()`, `Code(word: int)`,
      `Dose(k: int)`;
    - MCU → host: `HelloAck(proto: int, fw: int, board_rev: int)`,
      `Ack(seq: int, t_mcu_us: int)`, `Nack(seq: int, reason: NackReason)`,
      `Scale(index: int, ch0: int, ch1: int, status: int)`,
      `State(armed, session, hb_ok, recorder_ok, witness_fault: bool, light: LightPattern)`;
  - `NackReason` IntEnum: `BAD_VERSION=1, NOT_OPEN=2, NOT_ARMED=3, K_RANGE=4, QUEUE_FULL=5, BAD_ARG=6`;
  - type codes `Hello=0x01, Session=0x02, Heartbeat=0x03, Code=0x04, Dose=0x05,
    HelloAck=0x81, Ack=0x80, Nack=0x8F, Scale=0x82, State=0x83`.

- [ ] **Step 1: Write the scaffold**

  Mirror wl-juicer's `pyproject.toml`: `requires-python >=3.11`, no runtime deps, a `dev` extra
  with `pytest>=8`, and the `slow` marker excluded by default.

- [ ] **Step 2: Write failing tests**

```python
def test_roundtrip_every_type():
    for m in [Hello(), Session(True), Heartbeat(), Code(0x8001), Dose(3),
              HelloAck(1, 0x00010000, 1), Ack(7, 123456), Nack(7, NackReason.NOT_ARMED),
              Scale(42, -1_000_000, 2_000_000, 0), State(True, True, True, True, False, LightPattern.GREEN_SLOW)]:
        assert decode(encode(m, seq=7)) == m

def test_frame_has_no_interior_zero_and_ends_with_zero():
    f = encode(Code(0x0000), seq=0)
    assert f[-1] == 0 and 0 not in f[:-1]

def test_crc_error_is_decode_error():
    f = bytearray(encode(Dose(1), seq=1)); f[3] ^= 0x01
    assert isinstance(decode(bytes(f)), DecodeError)

def test_wrong_version_is_decode_error_bad_version():
    assert decode(raw_frame(ver=2, typ=0x05, seq=1, payload=b"\x01")).kind == "bad_version"

def test_dose_k_outside_1_15_rejected_at_encode():
    with pytest.raises(ValueError): encode(Dose(0), seq=0)
    with pytest.raises(ValueError): encode(Dose(16), seq=0)

def test_fuzzed_frames_never_decode_to_dose():
    rng = random.Random(0)
    for _ in range(200_000):
        junk = bytes(rng.randrange(256) for _ in range(rng.randrange(1, 24))) + b"\x00"
        assert not isinstance(decode(junk), Dose)
```

  The last test is Review Focus 2. Its odds of a false Dose are bounded by the CRC, and it
  pins that decode never skips the check.

- [ ] **Step 3: Run the tests to make sure they fail**

  Run: `pytest tests/test_protocol.py -v`
  Expected: FAIL (ImportError).

- [ ] **Step 4: Implement `protocol.py`**

  Use the struct layouts above. Integers are little-endian. `Scale` is `u32, i32, i32, u8`.
  `State` packs its five flags into one byte (bit order as listed, bit 0 first) plus a
  `light u8`.

- [ ] **Step 5: Run the tests to make sure they pass**

  Run: `pytest tests/test_protocol.py -v`
  Expected: PASS.

- [ ] **Step 6: Update `wl.yaml`, then run `pip install git+https://github.com/jakewesterberg/wl-manifest.git && wl-check`**

  Set:
  - `lifecycle` to the manifest schema's next value after `scaffolded` (read wl-manifest's
    schema for the exact word);
  - `runs_on: [kiosk/host, kiosk/sync]`, `builds_on: [dws]`;
  - `third_party`, each with `where: dws`: KiCad `>=10`, ngspice, `arm-none-eabi-gcc`,
    pico-sdk `2.x`, CMake. A pinned version carries a `why`.
  - `requires: wl-sync`, because the recorder runs it.
  
  **Also reconcile `remote:`.** It reads `github.com/jakewesterberg/wl-touchtrain`, but
  wl-orchestrator's registry says `westerberg-lab-be`, and wl-xcon's history records the move.
  Run `git remote -v` and use what it says.
  
  Expected: `wl-check` passes.

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml wl_touchtrain tests/test_protocol.py wl.yaml
git commit -m "Bridge frame codec, protocol version 1; manifest declares the kiosk roles"
```

### Task 2: The interface note and the vector files for wl-xcon [agent]

**Files:**
- Create: `docs/wl-xcon-interface-note.md`, `wl_touchtrain/bridge/vectors.py`, `docs/bridge-vectors/protocol-v1.json`, `tests/test_vectors_protocol.py`

**Interfaces:**
- Consumes: Task 1's codec.
- Produces: `protocol-v1.json`, a list of `{"msg": {...}, "seq": n, "frame_hex": "..."}` that
  covers every type, the boundary values (`Code` 0 and 0xFFFF, `Dose` 1 and 15, `Scale` with
  `i32` extremes) and 20 invalid frames, each with its expected `DecodeError` kind.

- [ ] **Step 1: Write the failing test**

```python
def test_vector_file_matches_codec():
    data = json.loads(Path("docs/bridge-vectors/protocol-v1.json").read_text())
    for v in data["valid"]:
        assert encode(msg_from_json(v["msg"]), seq=v["seq"]).hex() == v["frame_hex"]
    for v in data["invalid"]:
        assert decode(bytes.fromhex(v["frame_hex"])).kind == v["kind"]
```

- [ ] **Step 2: Run it to make sure it fails**

  Run: `pytest tests/test_vectors_protocol.py -v`
  Expected: FAIL (file missing).

- [ ] **Step 3: Implement `vectors.py`**

  `python -m wl_touchtrain.bridge.vectors --protocol` writes the file, deterministically
  (sorted keys, fixed seeds).

- [ ] **Step 4: Run it to make sure it passes**

  Run: `pytest tests/test_vectors_protocol.py -v`
  Expected: PASS.

- [ ] **Step 5: Write `docs/wl-xcon-interface-note.md`**

  Model it on `wl-shook/docs/interface-note.md`: a dated header, "the whole of what this
  repository owes" for the bridge, a contract table, rationale, and a Status section. Sections,
  each answering one of wl-xcon's six conditions (spec §6.5):

  1. **Device and versioning:**
     - USB CDC-ACM; VID:PID `1209:0001` (the pid.codes test PID, prototype only);
     - product string `wl-touchtrain bridge`, with the serial number = the board serial;
     - a `udev` rule naming the device `/dev/wl-touchtrain-bridge`;
     - the host sends `Hello` first, and the MCU answers `HelloAck(proto=1, …)`. A host that
       doesn't know `proto` must refuse.
  2. **Frames:** the layout from Task 1, and the vector files as the conformance test.
  3. **Commands and their acks:**
     - every host frame is answered by `Ack` or `Nack` with its `seq` within **20 ms**;
     - no answer is a fault: trials pause and `/health` answers `down`;
     - `Ack` for `Code` is sent after the strobe has fallen;
     - `Ack` for `Dose(k)` means k pulses are queued.
  4. **Dose:**
     - sent only after `Welfare.deliver` has charged it;
     - pulses are 10 ms HIGH and ≥ 50 ms LOW;
     - `Nack(NOT_OPEN | NOT_ARMED | K_RANGE | QUEUE_FULL)` and when each happens;
     - the queue holds 15 pulses, matching wl-juicer's;
     - **host silence:** the enable drops at 1 s without a heartbeat; queued pulses not yet
       started are discarded; nothing more until `Session(open=True)`.
  5. **Heartbeat and session:**
     - 250 ms period, 1 s timeout;
     - sent from wl-xcon's service outside the trial loop;
     - `Session(open)` starts the ADC (sample 0 = first `ADC_DRDY` edge after it), and must be
       sent after the recorder's session is open.
  6. **Clocks:**
     - both sides use `CLOCK_MONOTONIC`, with `EVIOCSCLOCKID` on the touch device;
     - each `Code` frame's monotonic send instant is logged beside its wall stamp;
     - `t_mcu_us` is diagnostic only.
  7. **Scale stream:**
     - `Scale(index, ch0, ch1, status)` at the ADC rate set in Task 8;
     - raw ADC codes. The scale factors (ADC gain, reference, ch1 divider ratio) are **not** on the
       wire: the note holds a table of them keyed by `HelloAck.board_rev`, and a new board revision
       adds a row;
     - status bits: overrun, clipped ch0, clipped ch1;
     - the host decodes ch1 with the mass module's band table (mass spec §3.3), not a linear map;
     - index gaps are fatal for alignment.
  8. **GPIO map:** the Pi table above, and the `lick`/`scale_drdy` naming ask of wl-xsync.
  9. **Status:** what is designed, and what has never been measured (all of it, until Task 14).

- [ ] **Step 6: Commit, and send the note's path and commit hash to the `xcon` session**

```bash
git add docs/wl-xcon-interface-note.md docs/bridge-vectors wl_touchtrain/bridge/vectors.py tests/test_vectors_protocol.py
git commit -m "The wl-xcon interface note, protocol v1, with conformance vectors"
```

### Task 3: The bridge policy tick, and the light [agent]

**Files:**
- Create: `wl_touchtrain/bridge/policy.py`, `wl_touchtrain/bridge/light.py`, `tests/test_policy.py`, `tests/test_light.py`
- Modify: `wl_touchtrain/bridge/vectors.py` (add `--policy`), `docs/bridge-vectors/policy-v1.json`

**Interfaces:**
- Consumes: Task 1's `Msg` types and `NackReason`.
- Produces:
  - `BridgeState`, a frozen dataclass. Its initial value `BridgeState.reset()` is closed,
    disarmed, with empty queues and the ADC stopped.
  - `Inputs(now_us: int, rx: Msg | None, witness_high: bool, barcode_edge: bool, adc_drdy: bool)`.
  - `Outputs(tx: list[Msg], code_word: int | None, strobe: bool, dose_mcu: bool, dose_oe: bool, adc_run: bool, light: LightPattern)`.
  - `tick(state: BridgeState, inp: Inputs) -> tuple[BridgeState, Outputs]`, called every
    **100 µs**. Code and strobe timing finer than that belongs to the PIO (Task 7); `tick` only
    hands a word to it.
  - `LightPattern` IntEnum: `OFF=0, GREEN_SLOW=1, AMBER_IDLE=2, RED_FAST=3`.
  - `light_for(session: bool, hb_ok: bool, recorder_ok: bool, witness_fault: bool) -> LightPattern`.
  - Constants:
    `HEARTBEAT_TIMEOUT_US = 1_000_000`, `DOSE_HIGH_US = 10_000`, `DOSE_LOW_MIN_US = 50_000`,
    `DOSE_QUEUE = 15`, `RECORDER_TIMEOUT_US = 2_500_000`, `WITNESS_FAULT_US = 1_450_000`.
    The last is wl-juicer's own bound on its largest legal T_fault plus 50 ms (wl-juicer spec §2.2.1), which covers 4 revolutions at its 300 ms fallback (ruling R13).

- [ ] **Step 1: Write the failing tests**

```python
def test_reset_state_is_disarmed():                       # Review Focus 4
    s, o = tick(BridgeState.reset(), Inputs(0, None, False, False, False))
    assert o.dose_oe is False and o.dose_mcu is False and o.adc_run is False

def test_dose_refused_when_closed():
    _, o = run([Dose(1)])
    assert o.tx[-1] == Nack(seq=..., reason=NackReason.NOT_OPEN)

def test_open_with_heartbeat_arms_and_emits_k_pulses_10ms_high_50ms_low():
    trace = run([Session(True), Heartbeat(), Dose(3)], heartbeats_every_us=250_000, until_us=400_000)
    assert pulse_widths_us(trace.dose_mcu) == [10_000]*3
    assert min(low_gaps_us(trace.dose_mcu)) >= 50_000
    assert all(trace.dose_oe[t] for t in rising_edges(trace.dose_mcu))

def test_burst_truncated_at_heartbeat_loss():             # Review Focus 1
    trace = run([Session(True), Heartbeat(), Dose(15)], heartbeats_every_us=None, until_us=2_000_000)
    t_loss = 1_000_000
    assert all(t < t_loss for t in rising_edges(trace.dose_mcu))
    assert not any(trace.dose_oe[t] for t in range(t_loss, 2_000_000, 100))

def test_fresh_open_required_after_loss():
    trace = run([Session(True), Heartbeat(), ("wait", 1_100_000), Heartbeat(), Dose(1)])
    assert trace.last_tx == Nack(..., NackReason.NOT_ARMED)

def test_queue_full_nacks_without_dropping_queued():
    trace = run([Session(True), Heartbeat(), Dose(15), Dose(1)], heartbeats_every_us=250_000, until_us=1_200_000)
    assert trace.tx_nacks == [NackReason.QUEUE_FULL]
    assert len(rising_edges(trace.dose_mcu)) == 15

def test_back_to_back_codes_respect_min_period():         # Review Focus 3
    trace = run([Session(True), Code(1), Code(2)])
    assert trace.code_words_handed == [1, 2]
    assert rising_edges(trace.strobe)[1] - rising_edges(trace.strobe)[0] >= 10

def test_adc_starts_on_open_and_stops_on_close():
    trace = run([Session(True), ("wait", 10_000), Session(False)])
    assert trace.adc_run_rises == 1 and trace.adc_run[-1] is False

def test_adc_restart_refused_while_open():                # Review Focus 5
    trace = run([Session(True), Session(True)])
    assert trace.last_tx == Nack(..., NackReason.BAD_ARG) and trace.adc_run_rises == 1

def test_light_table():
    assert light_for(False, True, True, False) == LightPattern.AMBER_IDLE
    assert light_for(True,  True, True, False) == LightPattern.GREEN_SLOW
    assert light_for(True,  False, True, False) == LightPattern.RED_FAST
    assert light_for(False, False, True, False) == LightPattern.RED_FAST   # host silent is a fault even idle
    assert light_for(False, True, False, False) == LightPattern.RED_FAST   # recorder silent
    assert light_for(True,  True, True, True)  == LightPattern.RED_FAST
    assert light_for(False, True, True, True)  == LightPattern.AMBER_IDLE  # pump off while idle is not a fault
```

  `run(...)` is a test helper in `tests/test_policy.py`. It feeds messages at 100 µs ticks and
  records outputs. The light rule (host silent is red even while idle; a witness fault is red
  only during a session) is this plan's reading of spec §10's table, and the note states it.

- [ ] **Step 2: Run the tests to make sure they fail**

  Run: `pytest tests/test_policy.py tests/test_light.py -v`
  Expected: FAIL.

- [ ] **Step 3: Implement `tick` and `light_for`**

  `recorder_ok` means a `barcode_edge` within `RECORDER_TIMEOUT_US`. `witness_fault` means
  `witness_high` held ≥ `WITNESS_FAULT_US`. A `State` message is sent on change and at 1 Hz.

- [ ] **Step 4: Run the tests to make sure they pass**

  Run: `pytest tests/test_policy.py tests/test_light.py -v`
  Expected: PASS.

- [ ] **Step 5: Add `--policy` to `vectors.py`**

  It writes `policy-v1.json`: 40 scenarios, each with its input sequence and per-tick outputs.
  Cover every test above, plus 20 seeded random scenarios.

- [ ] **Step 6: Commit**

```bash
git add wl_touchtrain/bridge tests/test_policy.py tests/test_light.py docs/bridge-vectors/policy-v1.json
git commit -m "Bridge policy tick and status light, with scenario vectors"
```

### Task 4: Part selection from primary sources [agent]

**Files:**
- Create: `hardware/part-selection.md`, `hardware/datasheet-params.toml`

Use `kicad-happy:datasheets`, `kicad-happy:digikey` and `kicad-happy:lcsc`. Every value comes
from a datasheet that was opened, cited by document and table.

- [ ] **Step 1: Record, for each part, the choice, alternatives, and why**

  1. **MCU module:** Pimoroni PGA2350 (RP2350B, 48 GPIO, onboard flash and regulator). The
     fallback is RP2350B chip-down. Confirm that GPIO0–38 are on its pins, the 5 V-tolerance of
     inputs, and USB and SWD pins.
  2. **Scale ADC:** candidate TI ADS131M02.
     - Confirm that the load-cell bridge's common-mode fits ch0's input range at the chosen
       gain, and the noise at the chosen data rate against 50 mg on the chosen cell.
     - Confirm ±5 V → ÷5 divider → ch1 within range, with ≥ 100 kΩ input.
     - Pick the data rate. If ch0 fails, record the replacement (ADS1220 class for ch0) and
       change Task 9's sheet accordingly.
     - ADC clock: 8.192 MHz oscillator part.
  3. **Load cell** for the drip catch: capacity and rated output, against one dose (spec §9.3).
  4. **Dose buffer:** `74AHCT1G125` (or `1G126`, polarity chosen to suit the default-off pull),
     5 V supply, 3.3 V-input VIH margin, OE behaviour at power-up.
  5. **Input buffers:** Schmitt, 5 V-tolerant inputs, 3.3 V outputs (`74LVC1G17` class).
  6. **Witness and front ends:** BAT54S, 100 Ω, 10 kΩ pull-up.
  7. **Photodiode chain:** photodiode (on the front module) plus a transimpedance stage and a
     comparator with hysteresis (`TLV3201` class), with a trimmer threshold.
  8. **Lick sensor:** an IR break-beam pair with open-collector output at 5 V. **Camera:** an
     opto for the exposure output (PC817 / TLP291 class), with the input current from the
     camera's I/O spec (Basler ace 2 opto-out).
  9. **Light:** a 12 V three-colour signal light (R/A/G) and three logic-level N-MOSFETs.
  10. **Connectors:**
      - 3× Amphenol RF 112404 BNC (dose out, witness in, barcode out) plus one for the mass
        module in;
      - a front-module cable connector carrying ≥ 8 cores plus shield, ≤ 12 V
        (M12 A-coded 8-pin class);
      - a camera I/O connector to suit the camera;
      - a 12 V input;
      - USB-C to the host;
      - a 2×20 header to the Pi.

- [ ] **Step 2: Write `datasheet-params.toml`**

  It holds only the values that Tasks 8–11 compute with, each with its source.

- [ ] **Step 3: Commit**

```bash
git add hardware/part-selection.md hardware/datasheet-params.toml
git commit -m "Carrier part selection from primary sources"
```

### Task 5: The C core, host-built, against the vectors [agent]

**Files:**
- Create: `firmware/core/bridge_core.h`, `firmware/core/bridge_core.c`, `firmware/host/Makefile`, `tests/test_c_core.py`

**Interfaces:**
- Consumes: `docs/bridge-vectors/protocol-v1.json` and `policy-v1.json`.
- Produces:
  - `int bc_decode(const uint8_t *frame, size_t n, bc_msg_t *out)`, returning 0 on success or a
    negative `BC_E_*` error;
  - `size_t bc_encode(const bc_msg_t *m, uint16_t seq, uint8_t *out, size_t cap)`;
  - `void bc_tick(bc_state_t *s, const bc_inputs_t *in, bc_outputs_t *out)`;
  - `void bc_reset(bc_state_t *s)`.
  
  The structs mirror Task 3's fields one for one. No malloc, no floats.

- [ ] **Step 1: Write the failing test**

```python
lib = ctypes.CDLL(build_host_lib())   # make -C firmware/host
def test_c_matches_protocol_vectors():
    for v in vectors("protocol")["valid"]:
        assert c_encode(v["msg"], v["seq"]).hex() == v["frame_hex"]
    for v in vectors("protocol")["invalid"]:
        assert c_decode_kind(bytes.fromhex(v["frame_hex"])) == v["kind"]

def test_c_matches_policy_vectors():
    for sc in vectors("policy")["scenarios"]:
        assert c_run(sc["inputs"]) == sc["outputs"]      # every tick, every output field
```

- [ ] **Step 2: Run it to make sure it fails**

  Run: `pytest tests/test_c_core.py -v`
  Expected: FAIL (no library).

- [ ] **Step 3: Implement `bridge_core.c`**

  C11, `-Wall -Wextra -Werror`. COBS and CRC-16/CCITT-FALSE are written here, not vendored.

- [ ] **Step 4: Run it to make sure it passes**

  Run: `pytest tests/test_c_core.py -v`
  Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add firmware/core firmware/host tests/test_c_core.py
git commit -m "C bridge core, identical to the Python oracle on every vector"
```

### Task 6: The target firmware: platform layer on the RP2350B [agent]

**Files:**
- Create: `firmware/target/CMakeLists.txt`, `main.c`, `pins.h`, `usb.c`, `adc.c`, `light.c`, `dose.c`, `firmware/README.md`

**Interfaces:**
- Consumes: `bridge_core.h`; Task 7's `code_out.pio` (`code_out_program`, `code_out_try_put(uint16_t)`, non-blocking, ruling R29).
- Produces: `firmware/target/build/touchtrain_bridge.uf2`.

- [ ] **Step 1: Write `firmware/README.md`**

  State the boundary rule (wl-juicer's, verbatim in spirit): **no `if` in `target/` decides
  whether a dose or a code may happen; that lives in `bridge_core.c`.**

- [ ] **Step 2: Write the platform files**

  - `pins.h`: the MCU pin table above.
  - `main.c`: a 100 µs repeating timer calls `bc_tick`. It applies the outputs to GPIO, hands
    `code_word` to the PIO, drives the light patterns, and runs the TinyUSB task in the main loop.
  - Hardware watchdog at 50 ms. **On watchdog reset, the first code to run sets `DOSE_OE`
    inactive and `DOSE_MCU` low before anything else**, so the hardware pull and the firmware
    agree.
  - `adc.c`: SPI0 at the ADS131M02's maximum; a `ADC_DRDY` falling-edge IRQ reads one frame
    and queues a `Scale`.
  - `usb.c`: CDC-ACM with the descriptors from the note.

- [ ] **Step 3: Build**

  Run: `cmake -S firmware/target -B firmware/target/build -DPICO_BOARD=pimoroni_pga2350 && cmake --build firmware/target/build`
  (if the installed pico-sdk lacks a `pimoroni_pga2350` board header, add one under `firmware/target/boards/` from the module's datasheet and set `PICO_BOARD_HEADER_DIRS`)
  Expected: `touchtrain_bridge.uf2` is produced. Then
  `arm-none-eabi-size firmware/target/build/touchtrain_bridge.elf` is recorded in the README.

- [ ] **Step 4: Write the policy-free check, and run it**

```python
def test_target_has_no_policy():
    src = "\n".join(Path(p).read_text() for p in glob("firmware/target/*.c"))
    for word in ["NackReason", "HEARTBEAT_TIMEOUT", "QUEUE", "k_range"]:
        assert word not in src
```

  Run: `pytest tests/test_target_boundary.py -v`
  Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add firmware/target firmware/README.md tests/test_target_boundary.py
git commit -m "RP2350B platform layer: USB, ADC, light, dose drive, watchdog-safe reset"
```

### Task 7: The code-output PIO program, checked against wl-xsync's strobe contract [agent]

**Files:**
- Create: `firmware/target/code_out.pio`, `tests/piosim.py` (vendored from wl-sync, unchanged, with its source commit in the header), `tests/test_code_out_pio.py`

**Interfaces:**
- Produces: `code_out_program`; `void code_out_init(PIO, uint sm, uint base_pin)`;
  `bool code_out_try_put(uint16_t word)` (non-blocking; added in Task 6, ruling R29). Data goes on base..base+15, the strobe on base+16, at a
  clock divider that gives the timing below.

- [ ] **Step 1: Write the failing test**

  Simulate the assembled program in `piosim` at the chosen clock, with two words pushed
  back-to-back.

```python
def test_strobe_contract():
    t = simulate(code_out_words, sys_hz=150_000_000, div=CLKDIV, pushes=[0xA5A5, 0x5A5A])
    for edge in t.strobe_rises:
        assert t.data_stable(edge - us(1), edge + us(2.5))   # setup 1 µs, hold ≥ 2.5 µs
        assert t.high_for(edge) >= us(1) and t.low_after(edge) >= us(1)
    assert t.strobe_rises[1] - t.strobe_rises[0] >= us(6)
    assert t.words_at_rises == [0xA5A5, 0x5A5A]
```

- [ ] **Step 2: Run it to make sure it fails**

  Run: `pytest tests/test_code_out_pio.py -v`
  Expected: FAIL.

- [ ] **Step 3: Write `code_out.pio` with the plan's values**

  Setup 1 µs, high 3 µs, hold 4 µs, minimum period 10 µs. Assemble it with `pioasm`, then
  load the hex words in the test.

- [ ] **Step 4: Run it to make sure it passes**

  Run: `pytest tests/test_code_out_pio.py -v`
  Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add firmware/target/code_out.pio tests/piosim.py tests/test_code_out_pio.py
git commit -m "Code-output PIO program, simulated against wl-xsync's strobe contract"
```

### Task 8: Generator framework, symbols and the root sheet [agent]

**Files:**
- Create: `hardware/gen/kicad_sch.py`, `hardware/gen/kicad_pcb.py` (vendored from wl-juicer at a named commit, unchanged), `hardware/gen/gen_touchtrain_lib.py`, `hardware/gen/gen_carrier.py`, `hardware/lib/`, `tests/test_vendored.py`, `tests/test_custom_lib.py`

- [ ] **Step 1: Copy the framework**

  Write a test asserting that the vendored files' sha256 equal the named commit's (wl-juicer's
  `tests/test_vendored.py` pattern).

- [ ] **Step 2: Generate the custom symbols, and test them**

  Generate the PGA2350 symbol from its pinout in part-selection.md, plus any other part missing
  from KiCad 10's libraries. Test that pin names and numbers match `datasheet-params.toml`.

- [ ] **Step 3: Generate the root sheet**

  `gen_carrier.py` generates the root sheet with five hierarchical sheets: `pi_mcu`, `reward`,
  `sensors`, `scales`, `power_light`.

- [ ] **Step 4: Run the tests**

  Run: `pytest tests/test_vendored.py tests/test_custom_lib.py -v && kicad-cli sch erc hardware/carrier/carrier.kicad_sch`
  Expected: PASS. ERC shows only "unconnected" items on the empty sheets.

- [ ] **Step 5: Commit**

```bash
git add hardware/gen hardware/lib hardware/carrier tests/test_vendored.py tests/test_custom_lib.py
git commit -m "Carrier generator framework, symbols and root sheet"
```

### Task 9: Sheets: `pi_mcu` and `power_light` [agent]

**Files:**
- Create: `hardware/gen/gen_carrier_pi_mcu.py`, `hardware/gen/gen_carrier_power_light.py`, `tests/test_sheet_pi_mcu.py`, `tests/test_sheet_power_light.py`

House idiom: global labels at every pin, no wires, `find_max_refs` seeding (see wl-juicer's
`gen_juicer_interface.py` docstring).

- [ ] **Step 1: Write the failing contract tests**

  - Every `CODEn` and `STROBE` joins MCU pin *n* to Pi pin *n* through a **33 Ω** series resistor.
  - Nothing else is on those nets except the resistors, and one 10 kΩ pull-down on `STROBE` at the
    Pi side of its 33 Ω, so a resetting or unflashed MCU cannot strobe a code into the record
    (ruling R30).
  - `power_light`:
    - `+12V` input passes a fuse and reverse-polarity protection;
    - `+3V3` comes from `+5V` (Pi header) through an LDO;
    - each light colour is a low-side N-MOSFET with a gate pull-down;
    - each `CONTRACT_NETS` set matches the table.

- [ ] **Step 2: Run the tests to make sure they fail, implement both generators, then run the tests to make sure they pass, with ERC 0 errors on both sheets**

  Run: `pytest tests/test_sheet_pi_mcu.py tests/test_sheet_power_light.py -v && kicad-cli sch erc hardware/carrier/carrier.kicad_sch`
  Expected: PASS; ERC 0 errors.

- [ ] **Step 3: Commit**

```bash
git add hardware/gen/gen_carrier_pi_mcu.py hardware/gen/gen_carrier_power_light.py hardware/carrier tests/test_sheet_pi_mcu.py tests/test_sheet_power_light.py
git commit -m "Carrier sheets: Pi/MCU code bus, power and status light"
```

### Task 10: Sheet: `reward` (dose out, witness in, barcode out) [agent]

**Files:**
- Create: `hardware/gen/gen_carrier_reward.py`, `tests/test_sheet_reward.py`, `hardware/spice/dose_out.cir`, `hardware/spice/witness_in.cir`, `tests/test_spice_reward.py`, `docs/wl-juicer-counterpart-note.md`

- [ ] **Step 1: Write the failing tests**

  **Netlist:**
  - `DOSE_MCU` → buffer input with a pull-down; `DOSE_OE` has a pull resistor to the
    disabled level;
  - the buffer output → 100 Ω → BNC centre;
  - a weak pull-down sits at the BNC side;
  - `RWD_CMD` is tapped from the buffer output through a 5 V-tolerant Schmitt buffer to Pi
    GPIO22;
  - `WITNESS`: BNC → 100 Ω → BAT54S → 10 kΩ pull-up to `+3V3` → Schmitt buffer, fanned to Pi
    GPIO23 and MCU GPIO19;
  - `BARCODE`: Pi GPIO17 → buffer → 100 Ω → BNC, and also → MCU GPIO20.

  **SPICE**, against wl-juicer's own input model (`wl-juicer` spec §4.1: 100 Ω → BAT54S →
  3.6 kΩ → TLP291(Y,E) LED; its collector has 100 kΩ to +5 V into a 74HCT14, per wl-juicer's generator `gen_juicer_interface.py`, ruling R20):
  - `test_dose_low_with_oe_released`: with `DOSE_OE` floating at the MCU (reset), the LED
    current is < 10 µA.
  - `test_dose_on_current`: with OE enabled and the input HIGH, the LED current is
    ≥ 0.68 mA at the worst-case rail and the buffer's guaranteed VOH (3.8 V at −8 mA,
    SCLS380L §5.5, the guaranteed row covering this load; ruling R25), and ≤ the opto's absolute
    maximum (≈ 1.03 mA nominal at 5.0 V). The TLP291 guarantees no CTR near 1 mA (datasheet
    2014-09-22 p.2 guarantees rank Y at 5 mA only), so the test also records the CTR the
    juicer's 100 kΩ collector load needs at that current (≈ 7.4 % at 0.68 mA) against the p.6
    reference curve, marked typical. wl-juicer verifies the switching current per board in its
    own §12 bench row (ruling R20).
  - `test_witness_reads_fault_when_unplugged`: with no source on the BNC, the buffer output is
    HIGH.
  - `test_witness_reads_low_when_sunk`: wl-juicer's witness opto is TLP291(Y,E), LED ≈ 8.1 mA
    (5 V − 1.2 V over 470 Ω), output through 100 Ω and a ferrite, clamped by a BAT54S. Take its
    sink capability from the rank-Y 50 % CTR floor (≈ 4 mA at 25 °C), derated for temperature
    and for LED ageing under hours of on-time (state each factor and its source). Compute the
    pull-up floor from the derated sink, and assert that 10 kΩ to +3V3 clears it and that
    VCE(sat) plus the 100 Ω drop sits below the buffer's VIL with margin (ruling R21).
    wl-juicer's floor is now ≥ 4.7 kΩ, with 10 kΩ recommended (ruling R36; wl-juicer R-L64 at
    efd5a27). The derived floor must not be below it. After
    wl-juicer's Step 9f fix, both couplers' cable sides return to their own BNC shells (our
    DGND): reference every level here to the shell.

  **Ruling R35 (supersedes the part ranks and the input chain above, where they differ).**
  wl-juicer's final BNC topology was sent by `wl-juicer-c1` on 2026-12-06. It is now committed on wl-juicer-build at
  efd5a27 (merged locally, not pushed) (since pushed: wl-juicer-build 134ff0a): read it there. It is:
  - **Dose input:** our driver → our 100 Ω → coax → ferrite → 100 Ω → 3.6 kΩ → TLP291(GB,E)
    LED → J4 shell (our DGND). Rank GB is guaranteed at IF = 1 mA, saturated CTR ≥ 30 %, per
    Toshiba's TLP291 datasheet. `test_dose_on_current` asserts ≥ 0.68 mA. It records the needed
    CTR against the GB guarantee (cite the table row). It states that 0.68 mA lies below the
    1 mA guarantee point, so wl-juicer's §12 per-board row remains the proof.
  - **Witness:** U9 is TLP291(GB,E), with its emitter to the J5 shell, through 100 Ω and a
    ferrite. Derive the sink from the GB CTR floor at the witness LED current, derated as
    above. Include both 100 Ω resistors and VCE(sat) = 0.3 V. The derived pull-up floor must
    not be below 4.7 kΩ (R36). wl-juicer reports a worst-case LOW at 10 kΩ to a 5.25 V rail of
    0.399 V at 25 °C and 0.458 V at 66 °C, with VCE(sat) scaled by Toshiba's p.7 curve. Model both
    temperatures. Ours pulls
    up to +3V3.
  - **Both lines:** a Bourns CDSOD323-T08L TVS from the line to its own shell (8 V standoff,
    ≤ 2 µA leakage, ≈ 1 pF). Include the leakage in `test_dose_low_with_oe_released` and the
    witness tests.
  - **New timing rule:** each dose command must stay LOW for at least 5 ms between pulses (the
    input turns off in about 2 ms). The bridge delivers a LOW of at least 50 ms
    (`DOSE_LOW_MIN`). The counterpart note states both.

  Model this final topology. Where wl-juicer's committed generator differs, cite the
  message for that value, mark it "pending wl-juicer commit", and list it in the note. The
  controller re-checks it against wl-juicer's commit before the final review.

- [ ] **Step 2: Run the tests to make sure they fail, implement the generator and the `.cir` files, then run the tests to make sure they pass**

  Run: `pytest tests/test_sheet_reward.py tests/test_spice_reward.py -v`
  Expected: PASS; ERC 0 errors.

- [ ] **Step 3: Write `docs/wl-juicer-counterpart-note.md`**

  It states:
  - how §2.1's drive is met (5 V, 100 Ω, LOW through boot, with the SPICE result);
  - how §2.3's asks are met (inbound front end, 10 kΩ pull-up);
  - which tests prove each.
  
  Send its path to the `wl-juicer-c1` session.

- [ ] **Step 4: Commit**

```bash
git add hardware/gen/gen_carrier_reward.py hardware/spice tests/test_sheet_reward.py tests/test_spice_reward.py docs/wl-juicer-counterpart-note.md hardware/carrier
git commit -m "Carrier reward sheet: default-off dose drive, pulled-up witness, barcode out"
```

### Task 11: Sheets: `sensors` and `scales` [agent]

**Files:**
- Create: `hardware/gen/gen_carrier_sensors.py`, `hardware/gen/gen_carrier_scales.py`, `tests/test_sheet_sensors.py`, `tests/test_sheet_scales.py`, `hardware/spice/pd_comp.cir`, `tests/test_spice_pd.py`

- [ ] **Step 1: Write the failing tests**

  **`sensors`:**
  - photodiode (via the front-module connector) → transimpedance → comparator with hysteresis →
    `PD_COMP` → Pi GPIO20;
  - lick sensor output → front end → `LICK` → Pi GPIO24;
  - camera exposure output → opto → `CAM_FRAME` → Pi GPIO27;
  - every conductor on the front-module connector is ≤ 12 V.
  
  **`scales`:**
  - ADC with its oscillator;
  - `ADC_DRDY` to both MCU GPIO21 and Pi GPIO25;
  - SPI to MCU GPIO32–35;
  - ch0 to the load-cell connector with its excitation;
  - ch1 from the mass-module BNC through 100 Ω + clamp and a ÷5 divider of ≥ 100 kΩ total.
  
  **SPICE `pd_comp.cir`:** a 0 → full-white step on the photodiode model gives one clean
  `PD_COMP` edge, with no chatter, across the hysteresis band.

- [ ] **Step 2: Run the tests to make sure they fail, implement both generators, then run the tests to make sure they pass, with ERC 0 errors**

  Run: `pytest tests/test_sheet_sensors.py tests/test_sheet_scales.py tests/test_spice_pd.py -v && kicad-cli sch erc hardware/carrier/carrier.kicad_sch`
  Expected: PASS; ERC 0 errors.

- [ ] **Step 3: Commit**

```bash
git add hardware/gen/gen_carrier_sensors.py hardware/gen/gen_carrier_scales.py hardware/spice/pd_comp.cir tests/test_sheet_sensors.py tests/test_sheet_scales.py tests/test_spice_pd.py hardware/carrier
git commit -m "Carrier sensor and scale sheets"
```

### Task 12: Whole-board contract, and the pin maps agree everywhere [agent]

**Files:**
- Create: `hardware/gen/check_carrier_netlist.py`, `tests/test_netlist.py`, `tests/test_pin_maps_agree.py`

- [ ] **Step 1: Write the failing tests**

```python
def test_contract_union_is_exactly_the_table(): ...
def test_pi_gpio_map_matches_spec_6_2():         # parse the exported netlist; Pi header pin → net
    assert pi_map() == {**{i: f"CODE{i}" for i in range(16)}, 16: "STROBE", 17: "BARCODE",
                        20: "PD_COMP", 22: "RWD_CMD", 23: "WITNESS", 24: "LICK", 25: "ADC_DRDY", 27: "CAM_FRAME"}
def test_mcu_map_matches_pins_h(): ...           # parse firmware/target/pins.h
def test_no_path_from_mcu_to_dose_bnc_bypassing_buffer(): ...   # reachability walk, as wl-juicer's test_netlist.py
```

- [ ] **Step 2: Run the tests to make sure they fail; implement the parser; run them to make sure they pass**

  Run: `kicad-cli sch export netlist hardware/carrier/carrier.kicad_sch -o hardware/carrier/carrier.net && pytest tests/test_netlist.py tests/test_pin_maps_agree.py -v`
  Expected: PASS.

- [ ] **Step 3: Run the analyzers**

  Run `kicad-happy:kicad` and `kicad-happy:emc` on the schematic. Fix or explain every finding
  in `hardware/carrier/review.md`.

- [ ] **Step 4: Commit**

```bash
git add hardware/gen/check_carrier_netlist.py tests/test_netlist.py tests/test_pin_maps_agree.py hardware/carrier
git commit -m "Carrier netlist contract; Pi, MCU and firmware pin maps agree"
```

### Task 13: Placement, routing, DRC, BOM and fab outputs [agent places; human routes]

**Files:**
- Create: `hardware/gen/gen_carrier_pcb.py`, `tests/test_placement.py`, `hardware/carrier/floorplan.md`, `hardware/carrier/carrier-bom.csv`, `carrier-bom-order.csv`, `procurement-check.md`, `tests/test_bom_matches_netlist.py`

- [ ] **Step 1: Write the failing geometry tests**

  - The board outline fits a Pi 5 HAT+ footprint, or a documented extension of it.
  - The 40-pin header is on the Pi's mounting-hole grid.
  - The BNCs are on one edge.
  - The front-module connector and USB-C are on the opposite edge from the BNCs.
  - BAT54S clamps are within 10 mm of their connector (house rule).

- [ ] **Step 2: Implement `gen_carrier_pcb.py`, run the tests and make sure they pass, and write `floorplan.md`**

- [ ] **Step 3: [human] Route in KiCad, then run DRC**

  Run: `kicad-cli pcb drc hardware/carrier/carrier.kicad_pcb`
  Expected: 0 errors.

- [ ] **Step 4: Prepare the BOM and fab outputs**

  - BOM files follow wl-sync's three-file practice: the export, the order file, and
    `procurement-check.md`.
  - `test_bom_matches_netlist.py` pins the rows.
  - Use `kicad-happy:bom`, then `kicad-happy:jlcpcb` for the fab and assembly outputs.

- [ ] **Step 5: [human] Order 5 boards, assembled**

- [ ] **Step 6: Commit**

```bash
git add hardware tests/test_placement.py tests/test_bom_matches_netlist.py
git commit -m "Carrier placed, routed, DRC-clean; BOM and fab outputs"
```

### Task 14: Bring-up and the bench rows [human-led]

**Files:**
- Create: `hardware/carrier/bringup.md`, `docs/bench-day.md`, `docs/next-session.md`
- Create: `wl_touchtrain/bench.py`

**Interfaces:**
- Consumes: the note's protocol (Task 2) and Task 1's codec.
- Produces: `python -m wl_touchtrain.bench {hello,open,close,code N,dose K,heartbeat-off,scale-dump}`.

- [ ] **Step 1: Write `bench.py`**

  It refuses to start if `/dev/wl-touchtrain-bridge` is held by another process.

- [ ] **Step 2: Write `bench-day.md`**

  Follow wl-sync's `docs/bench-day.md` form: ordered steps, each citing its source and giving
  a quoted pass line, with "[composed]" marked where a step has no source. Rows from spec §16
  that this board owns:

  1. **Power-on:** rails are in range, the light shows amber idle, and the dose BNC is LOW.
  2. **Boot safety:** 100 power cycles each of the Pi, the MCU (reset button) and the host USB,
     with wl-juicer armed and its witness recorded by the recorder. Pass: **zero** witnessed
     doses. Negative control, on the bench with the juicer **disconnected** and a scope on the
     BNC: lift the OE pull resistor, and show that a glitch path exists.
  3. **Codes:** `bench code` 0x0000, 0xFFFF, 0xA5A5 and 0x8001 are each captured by
     `wl-xsync record` with the right value. Then run wl-xsync's flood test with the host
     running display and face-ID load. Negative control: a starved drain logs "RX FIFO was full".
  4. **Dose and witness:** `bench dose 3` → three decoded Doses (`wl_juicer/witness.py`) and three
     `RWD_CMD` edges. Unplugging the witness BNC → Fault. Negative control: without the
     pull-up, the line floats.
  5. **Heartbeat loss:** `bench dose 15` then `heartbeat-off` → doses stop within 1 s, and
     `dose` is NACKed until `open`.
  6. **Scales:**
     - `ADC_DRDY` edge count = `Scale` count over 10 min;
     - one 50 µL water drop on the drip cell is resolved;
     - the mass-module input reads the band table's 0 g at +0.1 V from a bench supply.
     - Negative control: a dropped edge (lift `ADC_DRDY` at the Pi briefly) → the run is marked
       unalignable.
  7. **Light:**
     - each fault gives red within its timeout;
     - powering off gives dark;
     - killing `bench` while green → red within 1 s.
  8. **Lick and camera:** a finger in the beam gives `LICK` edges, and the camera at 30 fps gives
     30 `CAM_FRAME` edges/s. Recorded by the recorder if wl-xsync's per-board map has landed,
     otherwise by scope (say which).

- [ ] **Step 3: [human] Run the bench day, and record each row's result in `docs/next-session.md`**

- [ ] **Step 4: Commit**

```bash
git add hardware/carrier/bringup.md docs/bench-day.md docs/next-session.md wl_touchtrain/bench.py
git commit -m "Carrier bring-up: bench rows and results"
```
