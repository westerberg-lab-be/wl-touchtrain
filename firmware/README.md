# firmware

The bridge MCU's firmware: a Pimoroni PGA2350 (RP2350B) on the kiosk carrier, between the
kiosk host (USB) and the recorder, wl-juicer's dose input and the scale ADCs. The contract it
implements is [`docs/wl-xcon-interface-note.md`](../docs/wl-xcon-interface-note.md).

| Directory | What |
|---|---|
| `core/` | `bridge_core.{h,c}`: the frame codec and the policy tick, held to the Python oracle (`wl_touchtrain/bridge/`) by the vector files (`tests/test_c_core.py`) |
| `host/` | `Makefile`: the core, and the target's pure platform C, built for the host and tested |
| `target/` | the pico-sdk project: the platform layer around the core |

## The boundary

**No policy in `target/`. No `if` in `target/` decides whether a dose or a code may happen; that
lives in `core/bridge_core.c`, where it is held to the oracle on every vector. If you find yourself
writing an `if` in `target/` that decides whether a reward may happen, it belongs in the core, and
in the oracle first.** (wl-juicer's rule for its own platform layer, `wl-juicer/firmware/README.md`
"The boundary", carried over.)

Every rising edge on `DOSE_MCU` while `DOSE_OE` is up is a real water delivery. The target samples
the inputs, calls `bc_tick` every 100 µs, and applies what it returns:

- `dose_mcu` and `dose_oe` go to the pins in one register write, unconditionally (`dose.c`);
- a code word goes to the PIO only when the core sets `has_code_word`, and only from the tick;
- the light shows the core's pattern (or `RED_FAST` while a platform fault is latched, below);
- the core's messages are framed with the MCU's own header seq and sent.

`tests/test_target_boundary.py` checks this statically: none of the core's policy names
(`armed`, `hb_lost`, `queued`, `DOSE_HIGH`, `DOSE_LOW`, `NackReason`, `HEARTBEAT_TIMEOUT`,
`QUEUE`, `k_range`) appear in `target/`; `now_us` is only ever assigned from `time_us_64()`, with
no arithmetic on it; no condition mentions the dose; the code word is only handed to the PIO
under the core's flag; there is no blocking PIO put; and nothing sleeps, goes dormant or touches
POWMAN. It is a tripwire, not a proof.

## Build

Needs pico-sdk 2.x (2.3.1 here) at `PICO_SDK_PATH`, the Arm GNU Toolchain
(`arm-none-eabi-gcc`, 15.3 here), and cmake and ninja, installed into the repository's venv
(`.venv/bin/pip install cmake ninja`), not system-wide. The first configure downloads and builds
picotool, which makes the UF2, unless one is installed; pioasm is built from the SDK's own tree.

```
export PICO_SDK_PATH=~/pico-sdk PATH=$PWD/.venv/bin:$PATH
cmake -S firmware/target -B firmware/target/build -G Ninja -DPICO_BOARD=pimoroni_pga2350
cmake --build firmware/target/build
arm-none-eabi-size firmware/target/build/touchtrain_bridge.elf
```

Output: `firmware/target/build/touchtrain_bridge.uf2`. The Release build (the default) on
2026-12-06, pico-sdk 2.3.1, arm-none-eabi-gcc 15.3.1:

```
   text	   data	    bss	    dec	    hex	filename
  34800	      0	   5776	  40576	   9e80	firmware/target/build/touchtrain_bridge.elf
```

A Debug build (`-DCMAKE_BUILD_TYPE=Debug`, into `firmware/target/build-debug`) also keeps the
longest tick in `tt_tick_max_us` (bench day, below).

Flash: hold BOOTSEL on the PGA2350 while it powers up and copy the UF2 to the drive that
appears, or `picotool load -x firmware/target/build/touchtrain_bridge.uf2`.

## Tests on the host

Everything that does not touch the hardware is pure C in `target/plat_*.c` and is tested on the
host by `tests/test_plat.py` (`make -C firmware/host plat`, plain and under ASan and UBSan):

| File | What | Tested |
|---|---|---|
| `plat_rx.c` | the CDC byte stream split on `0x00` into frames of ≤ 64 bytes for the tick; the frame ring | splitter, 64-byte bound, over-long verdicts, ring |
| `plat_tx.c` | the MCU's header seq (u16 from 0, wrapping); the message ring | seq over 70 000 frames, ring |
| `plat_adc.c` | the scale ADCs' start sequence (R18); pairing each sample with its core index | sequence, pairing, codes |
| `plat_light.c` | the core's light pattern as tier levels | every pattern's timing |

`tests/test_code_out_pio.py::test_pico_sdk_pioasm_assembles_the_same_words` compares
`code_out.pio.hex` with pico-sdk's pioasm when `PIOASM` names it; the CMake build makes one:
`PIOASM=firmware/target/build/pioasm/pioasm pytest tests/test_code_out_pio.py`.

## How it runs

**Two contexts.** The tick is a 100 µs repeating timer (the SDK's default alarm pool, fixed
rate), at interrupt priority 0x40, the most urgent used here. It alone calls `bc_tick`, drives the
dose pins and the light, and hands code words to the PIO. The main loop runs USB, the ADC start
sequence, the sample pairing and the watchdog. The GPIO bank interrupt (the ADC reads and the
barcode edges) runs at 0xC0, below the tick, so an SPI read never delays a tick; USB stays at the
SDK default between them. They share only single-producer, single-consumer rings, and words that
one side writes.

**Reset safety** (`dose.c`). Through any reset, `DOSE_OE`'s pull-down on the carrier and the
RP2350's own pad pull-downs (datasheet §9.3) hold the buffer disabled and the line LOW. The first
runtime step after crt0 (`PICO_RUNTIME_INIT_EARLIEST`), before clocks, USB or `main`, drives both
pins LOW as outputs, and again right after the SDK's early resets, which undo it. The firmware
never powers the core down or makes it dormant: the pads' isolation latches would hold a HIGH dose
line HIGH (§9.7).

**Watchdog.** 50 ms, fed only from the main loop and only after it has seen a new tick, so a hung
main loop and a hung or stopped tick both reset the MCU. It pauses while a debugger halts the core.

**USB** (`usb.c`). CDC-ACM, full speed, VID:PID `1209:0001`, product `wl-touchtrain bridge`, and
the RP2350's unique chip ID as the serial number. A host opening the port (DTR up) starts clean:
TX and RX are cleared, and so is any half frame. While no host has the port open, frames are
dropped and counted, not buffered.

*The D+ pull-up follows VBUS (ruling R34).* The bridge is self-powered, so USB 2.0 §7.1.5.1
forbids pulling D+ up while the host does not power VBUS. `VBUS_SENSE` (GPIO25: `VBUS_HOST`
through 47 kΩ / 68 kΩ) is an input with its pulls off. The pad's reset pull-down would drag a
4.40 V VBUS below VIH.

The main loop polls it, debounces it for 10 ms (`plat_vbus.c`), and calls `tud_connect` or
`tud_disconnect`. D+ stays released from boot until VBUS has held for 10 ms. `tud_init` pulls
D+ up itself, and `usb_init` releases it microseconds later.

The RP2350's own VBUS DET input (GPIO25 F10, datasheet Table 677) is not used. TinyUSB forces
the controller's VBUS detect on (`dcd_rp2040.c`, `FORCE_VBUS_DETECT 1`) and sets the pull-up in
`dcd_connect` whatever VBUS is. This is USB plumbing only. When VBUS goes, the heartbeat stops,
and the core latches the loss through its own 1 s timeout.

**Host frames** (`plat_rx.c`). The stream is split on `0x00`, one frame to each tick at most, up
to 8 waiting in a ring. The main loop reads from USB only while the ring has room, so the host is
held off by USB flow control rather than dropped; the ring still counts any frame it refuses. A
frame longer than 64 bytes (the longest valid one is 21) is never stored: its bytes run through a
streaming copy of the core's COBS and CRC checks, and the tick is handed a short stand-in frame
that `bc_decode_frame` gives the same verdict, with the same header seq and type. So it is
answered as the oracle answers the whole frame, silence or the same `Nack`, and the core's decode
cost per tick stays bounded.

**Codes** (`code_out.c`, ruling R29). `code_out_try_put` is called only from the tick and never
waits: it refuses a word if the PIO's TX FIFO is not empty, or before `code_out_init`.

**Scale ADCs** (`adc.c`, `plat_adc.c`; note §7; part-selection §4). At each open, as the core's
`adc_run` says: the ADS1220 (ch0, gain 128, 20 SPS, ratiometric on REFP0/REFN0) starts first;
the ADS131M02 (ch1, gain 1, OSR 16384, 250 SPS) starts only after the ADS1220's first
conversion. Each `ADC_DRDY` falling edge is counted in hardware (PWM slice 2, channel B, as an
edge counter): the tick hands the core one edge per tick, and that count is the edge's tag. The
GPIO interrupt reads the conversion and tags it; the tick records the tag of each index the core
assigns; the main loop pairs them by tag and sends `Scale(index, ch0, ch1, status)`. ch0 is the
ADS1220's latest conversion. A read that finds an edge missed reads twice to empty the ADS131M02's
two-sample FIFO, and the pairing sets status bit 0 (overrun) on the next `Scale`; the index
always comes from the core.

*Runs (ruling R32).* The ADS131M02 is held in reset (`ADC_SYNC_RST_N` low) whenever no run is
going: from boot, and from the tick of each close. On every tick whose `adc_run` is false, the
tick turns the edge counter off and pulls `ADC_SYNC_RST_N` low, within microseconds of the
core's close. At each start the main loop:

1. holds the reset for 1 ms;
2. releases it and sends STANDBY inside the 0.323 ms before the part's first default-rate
   conversion (interrupts masked);
3. writes MODE, CLOCK and GAIN;
4. turns the counter on and sends WAKEUP (interrupts masked).

Steps 2 and 4 go ahead only if the tick's run word is still the one the start began from. A
close mid-start leaves the part in reset, and the start is abandoned (`tt_adc_start_aborts`).
So the counter counts only the session's own ch1 conversions, and the core's index 0 is the
first of them. An edge the counter did not count is not read (`tt_adc_uncounted`). Tags run on
across runs, so nothing is flushed at an open: a run's last `Scale`s are still sent.

*Strays.* The recorder still sees up to two falling edges after a close, all within 1 ms:

- a conversion between the closing tick's counter read and its hold. The tick lasts well under
  100 µs and conversions are 4 ms apart, so there is at most one;
- `ADC_DRDY` falling as the part enters reset. The datasheet implies DRDY is low in reset
  (§8.4.1: it rises when the part is ready again). DRDY can fall only once, since nothing reads
  it in reset, and only within 250 µs of the hold (tw(RSL)).

Each lies after the session's last indexed edge. Note §7 gives the offline rule.

**Light** (`plat_light.c`, `light.c`). The note leaves blink timings to the firmware; spec §10 asks
for a slow green blink, steady amber with a heartbeat blink, and fast red. `GREEN_SLOW`: green
1 s on, 1 s off. `AMBER_IDLE`: amber, dark for 100 ms every 2 s. `RED_FAST`: red 125 ms on,
125 ms off. A new pattern starts at its on phase.

## Platform faults

| Fault | Expected | What happens |
|---|---|---|
| `code_out_try_put` refuses a word (PIO TX FIFO not empty) | **Never expected.** The core hands at most one word per 100 µs tick and the PIO is done with a word 5 µs after the put (R29) | latched in `tt_code_fault`, counted in `tt_code_refusals`; the light shows `RED_FAST` until reset. The core still `Ack`s that `Code` on the next tick, so the record lacks a code the host thinks was strobed |
| `add_repeating_timer_us` fails at boot (no alarm free) | **Never expected.** One timer is added, to an empty pool | latched in `tt_tick_fault` and in watchdog `scratch[0]` (`0x7474F001`); the light is steady red; nothing feeds the watchdog, so it reboots the MCU within 50 ms. The dose line stays LOW (`dose.c`'s hooks), since nothing else drives it |

## Counters for the bench

Globals, read over SWD (`arm-none-eabi-gdb` or `openocd`, `print <name>`):

| Symbol | Meaning | Expected |
|---|---|---|
| `tt_tick_max_us` | longest tick, µs (Debug builds only) | well under 100 |
| `tt_code_fault`, `tt_code_refusals` | code words the PIO refused | 0 |
| `tt_drdy_multi` | ticks that saw more than one `ADC_DRDY` edge | 0 |
| `tt_adc_crc_errors` | ADS131M02 frames whose output CRC failed | 0 |
| `tt_adc_double_reads` | ADS131M02 reads that found an edge missed | 0 |
| `tt_adc_clock_readback` | the ADS131M02 CLOCK register at the last ch1 start | `0x031E` |
| `tt_adc_uncounted` | `ADC_DRDY` falls the counter did not count (strays): not read | ≤ 2 per close |
| `tt_adc_start_aborts` | ch1 starts abandoned because a close came mid-start | as many as such closes |
| `tt_adc_drdy_low_at_start` | ch1 starts that found `ADC_DRDY` low as the counter went on | 0 |
| `tt_tick_fault` | the tick's timer could not be added | false |
| `tt_usb_tx_drops` | frames not sent: port closed, VBUS absent, or TX full | 0 while the host has the port open |
| `tt_usb_vbus_changes` | debounced `VBUS_SENSE` changes (each a connect or a disconnect) | one per host power-up or power-down |

## Recorder Pi configuration

The carrier drives the recorder Pi's header pins with the code bus, and two of those pins
are ones the Pi's own firmware wants at boot. Every recorder Pi 5 needs these settings
(ruling R47; `hardware/carrier/review.md` O1). The image that ships to a rig carries them.

| Setting | Why |
|---|---|
| `force_eeprom_read=0` in `config.txt` (wl-sync's own boxes set it the same way: wl-sync `deploy/README.md:551`, "Setting up the OS", step 4) | CODE0 and CODE1 are GPIO0 and GPIO1, header pins 27 and 28: ID_SD and ID_SC. The HAT+ specification reserves them for the ID EEPROM and its 3.9 kΩ pull-ups only (§2.3, the IMPORTANT box), and its chapter 3 says the firmware probes them for an EEPROM at boot. The carrier has no EEPROM; the MCU drives both pins push-pull through 33 Ω. The `config.txt` documentation: "Set this option to `0` to prevent the firmware from trying to read an I2C HAT EEPROM (connected to pins ID_SD & ID_SC) at power up." |
| Pi 5 bootloader dated **2025-08-20 or later** (`rpi-eeprom`, firmware-2712) | Its release notes, 2025-08-20: "Although setting force_eeprom_read=0 has always prevented the HAT EEPROM from being read, with the recent changes to support Power HAT+s it does not prevent an early scan to see if such an EEPROM exists. This can be problematic for applications where the I2C0 pins have been repurposed. Change the inhibit logic to cut all HAT I2C probing off at the knees". Before that release the setting above is not enough. Check with `rpi-eeprom-update`. |
| `dtparam=i2c_arm=off` and `dtparam=i2c_vc=off` (that is, neither turned on) | The configuration reference (Device Trees, board-specific parameters): `i2c_arm` is the CPU's bus, `i2c1`, whose pins are GPIO2/3 (SDA/SCL in "GPIO on Raspberry Pi"); `i2c_vc` is `i2c0`, "used to control the camera and read the HAT EEPROM", on ID_SD/ID_SC. Both pairs carry code bits (CODE0-3). With either on, a kernel driver owns two code lines. |
| `gpio=16=ip,pd` in `config.txt` (ruling R54), and no pull-up on GPIO16 (STROBE) from any overlay or other `gpio=` line | STROBE is held LOW through boot by the carrier's 10 kΩ pull-down (ruling R30). RP1's pad pull-up is 37 kΩ minimum and its VIL is 0.8 V maximum (Raspberry Pi documentation, "GPIO on Raspberry Pi", voltage specifications, RP1 products). Against 10 kΩ a pull-up puts STROBE at 3.3 V × 10 / (10 + 37) = 0.70 V: 0.1 V from an undefined level. wl-sync sets no pad bias on GPIO 0–16: its edge request (wl-sync `wl_sync/rp1/backend.py:1343`, `gpiod.LineSettings(direction=INPUT, edge_detection=BOTH, event_clock=MONOTONIC)`) names no `bias`, so libgpiod leaves the pad AS_IS, and whatever the firmware set at boot stays. `gpio=16=ip,pd` sets it: an input with RP1's pull-down, in parallel with the carrier's 10 kΩ. **Bring-up check:** `pinctrl get 16` must report `ip`, `pd` and `lo` with the MCU idle. |

Sources, opened on 2026-12-06:
- Raspberry Pi HAT+ Specification, build 2024-12-05 (build-version 6df06cc), §2.3 "GPIO
  Power-on State" (with its IMPORTANT box on ID_SC/ID_SD) and Chapter 3 "HAT+ ID EEPROM".
  <https://datasheets.raspberrypi.com/hat/hat-plus-specification.pdf>. The ruling cites it as
  RP-008281-DS; the copy opened prints no document number.
- Raspberry Pi documentation, `config.txt`, Boot options, `force_eeprom_read`; and
  Configuration, Device Trees, the `i2c_arm` and `i2c_vc` parameters
  (<https://www.raspberrypi.com/documentation/computers/config_txt.html>,
  <https://www.raspberrypi.com/documentation/computers/configuration.html>).
- `rpi-eeprom`, `firmware-2712/release-notes.md`, entry "2025-08-20: force_eeprom_read=0
  disables HAT I2C" (<https://github.com/raspberrypi/rpi-eeprom>).
- Raspberry Pi documentation, "GPIO on Raspberry Pi", voltage specifications for RP1 products
  (<https://www.raspberrypi.com/documentation/computers/raspberry-pi.html>).

## Bench day (plan Task 14)

These paths run only on hardware and are not tested here. Each needs a row in
`docs/bench-day.md`.

1. **Tick duration.** Debug build; run 10 min with a session open, the scale streaming and the
   code flood test; read `tt_tick_max_us`. Pass: well under 100 µs. It is not measured yet.
2. **Reset safety.** Scope `DOSE_MCU`, `DOSE_OE` and the dose BNC through power-on, the RUN
   button and a watchdog reset (a Debug build that stops feeding it): no edge on the BNC. Part of
   the plan's boot-safety row (100 cycles each).
3. **Watchdog.** A hung main loop and a stopped tick each reset the MCU within 50 ms (needs a
   fault-injection build; none is committed).
4. **USB.** `lsusb` shows `1209:0001` and the product string; the serial is the chip ID; the
   udev rule makes `/dev/wl-touchtrain-bridge`. Then the host round-trip script for the note's
   20 ms answer deadline.
   - **D+ with the host off (R34).** Power the carrier with the host PC off, or its USB cable
     unplugged at the host end. Pass: D+ measures at or near 0 V, not pulled up to 3.3 V, and
     `VBUS_SENSE` reads LOW.
   - Then power the host. Pass: `VBUS_SENSE` is 2.6–3.1 V, D+ rises at least 10 ms later, and
     the device enumerates.
   - Then power the host off. Pass: D+ is released within ~10 ms, and
     `tt_usb_vbus_changes` has counted both changes.
5. **Codes.** The plan's code row (wl-xsync capture, flood test); `tt_code_refusals` stays 0.
6. **Dose.** Scope a `Dose(3)`: three 10 ms pulses ≥ 50 ms apart on `DOSE_MCU`, `DOSE_OE` up
   around them, and `DOSE_OE` falling with the pulse after a close mid-pulse (R24).
7. **Scale ADCs.**
   - `tt_adc_clock_readback` reads `0x031E` after an open.
   - `tt_adc_crc_errors` stays 0 over 10 min at the ADS131M02's 9.375 MHz SCLK (ruling R31:
     ≥ 30 % margin on every term of §6.6/6.7, assuming a MISO path ≤ 10 ns; the arithmetic is
     at `M02_SPI_HZ` in `target/adc.c`). If it counts, the path assumption is wrong: measure it.
   - The GPIO interrupt fires on `ADC_DRDY` while the pin's function is PWM (the edge counter).
     If no `Scale` arrives, this is the first thing to check.
   - `ADC_DRDY` edge count = `Scale` count over 10 min (the plan's row); `tt_adc_double_reads`
     and `tt_drdy_multi` stay 0.
   - Scope `ADC_DRDY` and `ADC_SYNC_RST_N` through MCU reset, boot, open and close, and
     close-then-open on consecutive ticks (R32).
     - Pass: no falling edge between an open and the run's first conversion.
     - Pass: at most two falling edges after a close, all within 1 ms of `ADC_SYNC_RST_N`
       falling.
     - Pass: `tt_adc_drdy_low_at_start` stays 0. This checks that DRDY is high, and stays
       high, from the release through standby until the wake-up. The datasheet does not say.
     - Pass: `tt_adc_uncounted` ≤ 2 per close.
   - ch1 starts about 50 ms after the open (the ADS1220's first conversion, Table 8-4).
   - The load cell is wired to the ADS1220's AIN1 (+) and AIN2 (−), as `LC_REG0` assumes (the
     scales sheet, plan Task 11, draws it so: `tests/test_sheet_scales.py`). Check the sign
     with a weight on the cell.
   - **The ch1 divider ratio, per board.** Apply a known voltage (about 4 V) at the mass BNC and
     read ch1. The ratio is about 4.98 (`design.ch1_divider_ratio_nominal`; it depends on the
     ADS131M02's input impedance, which is not guaranteed). Record the measured ratio for the
     board; the host divides by it.
8. **Inputs.** `WITNESS` reads HIGH when wl-juicer's witness line is HIGH (polarity through the
   buffer); `BARCODE` edges keep `recorder_ok` true.
9. **Light.** Each pattern's timing by eye or scope; dark when the MCU is held in reset.
10. **+5V at the dose buffer, under load (ruling R37).** Scope `+5V` at the SN74AHCT1G126's VCC
    pin while a `Dose(3)` drives wl-juicer's input, with the Pi 5 under its usual load. Pass:
    ≥ 4.5 V throughout, including the pulse edges. The bounded dose current (0.613 mA against
    wl-juicer's 0.5 mA) uses the buffer's VOH 3.8 V row, which holds only at VCC ≥ 4.5 V, and no
    Raspberry Pi document found states a minimum for the Pi 5's +5V
    (`design.dose_vcc_min_v`; `hardware/part-selection.md` §5).
11. **Witness levels at our pin, per board, at commissioning (ruling R39).** With wl-juicer
    connected and powered, measure `WITNESS_IN` (the SN74LVC1G17's input, after our 100 Ω) in
    both states: wl-juicer sinking (armed, idle) and released (during a dose). Pass: the LOW is
    ≤ VT− min **0.89 V** (`sn74lvc1g17.vt_neg_min_v_3v`) and the released HIGH is ≥ VT+ max
    **2.74 V** (`sn74lvc1g17.vt_pos_max_v_4v5`). The design predicts 0.365–0.425 V and 2.99 V at
    66 °C (`hardware/part-selection.md` §7, §15.4). If the HIGH fails, the fallback is a receiver
    with a lower guaranteed VIH, decided at plan Task 13. No circuit change before then.
12. **Photodiode threshold, per rig, at commissioning (plan Task 11).** With the front module
    on the screen's patch, measure `PD_TIA` (the OPA376 output) with the patch dark and full
    white. Set the trimmer so `PD_VTH` = ((V_dark + V_white)/2 + 0.075 V) / (1 + 10/220): the
    150 mV hysteresis band is then centred between the two levels. Pass: `PD_COMP` gives one
    edge each way on a full-screen dark/white toggle (scope, 100 toggles), and V_white −
    V_dark ≥ 0.35 V. The full-white photocurrent is ASSUMED to be 2–50 µA
    (`design.pd_iph_white_min_ua`, `pd_iph_white_max_ua`; `hardware/part-selection.md` §16):
    record the measured `PD_TIA` levels so the assumption can be replaced. If `PD_TIA` sits at
    the rail when white, the TIA is saturated: the design accepts that (`tests/test_spice_pd.py`).
    - **Lick immunity (rulings R40, R44).** With both front-module cables connected (the M12
      for the lick module, the shielded XLR for the photodiode), break and restore the lick
      beam 100 times with the patch dark and 100 times with it white. Pass: 0 `PD_COMP` edges
      in either set, recorded on the recorder (`pd1_comp`). The design assumes 1 pF of
      residual coupling and predicts a move of at most 0.15 V at `PD_TIA` per lick edge
      (`hardware/part-selection.md` §16.4); scope `PD_TIA` during a few toggles and record
      the peak.
    - **Latency (ruling R44).** Scope `PD_COMP` against a full-screen toggle: the delay is
      about 4.3–5.7 µs on both edges at the 2.3 m run (Rf·Cf = 4.4 µs plus the 1 kΩ × `PD_K`
      pole of ruling R49, 0.42 µs; about 11.6 µs on the 25 m limit), and the
      two should match within 0.5 µs. Record both per rig. If the white saturates the TIA
      (`PD_TIA` at the rail), the fall comes about 12 µs after the rise's delay: expected, and
      constant for that rig. If the fall is much later still, the threshold is set for a
      dimmer screen than the one fitted: recommission.
    - **Cable.** The photodiode run (Belden 8761, panel pigtail included) is at most 25 m
      (`design.pd_cable_len_max_m`); the shield's drain is bonded at the carrier only.
13. **Front-module +5V current (ruling R41).** With the lick module connected through the M12,
    measure the current in `FM_5V` (across the MF-MSMF014, or in series at the header) with the
    beam made and with it broken. Pass: ≤ 60 mA in both states. The design takes 40 mA
    (`design.fm_5v_load_ma`: the emitter's 20 mA, `adafruit_breakbeam.emitter_ma_5v`, plus the
    receiver ASSUMED at 20 mA, `receiver_ma_5v_assumed`), and the fuse holds 0.12 A at 40 °C,
    so 60 mA keeps the 2× hold margin. Record the receiver's share so the assumption can be
    replaced.
14. **Lick and camera polarity.** Break the lick beam: record whether `LICK` goes LOW or HIGH
    (Adafruit gives no polarity; `hardware/part-selection.md` §9.1). Drive the camera input
    from the camera's output: `CAM_FRAME` goes LOW while the output is active (§9.2).
15. **No I²C on the code bus at boot (ruling R47).** With the recorder Pi configured as in
    "Recorder Pi configuration", send `Code(0x0003)`: the PIO keeps the last word on the
    pins, so CODE0 and CODE1 are driven HIGH. Put a logic analyser on header pins 27 (GPIO0,
    ID_SD) and 28 (GPIO1, ID_SC) and run `sudo reboot` on the Pi (a warm reboot: the
    carrier and the MCU stay powered and keep the word). Pass: no I²C activity on either pin
    from the reboot until the OS is up; both stay HIGH throughout. Record the bootloader
    date (`rpi-eeprom-update`).
