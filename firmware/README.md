# firmware

The bridge MCU's firmware: a Pimoroni PGA2350 (RP2350B) on the kiosk carrier, between the
kiosk host (USB) and the recorder, wl-xreward's dose input and the scale ADCs. The contract it
implements is [`docs/wl-xcon-interface-note.md`](../docs/wl-xcon-interface-note.md).

| Directory | What |
|---|---|
| `core/` | `bridge_core.{h,c}`: the frame codec and the policy tick, held to the Python oracle (`wl_xarcade/bridge/`) by the vector files (`tests/test_c_core.py`) |
| `host/` | `Makefile`: the core, and the target's pure platform C, built for the host and tested; `board_sim`, the core in real time for [the rehearsal](../docs/rehearsal.md) |
| `target/` | the pico-sdk project: the platform layer around the core |

## The boundary

**No policy in `target/`. No `if` in `target/` decides whether a dose or a code may happen; that
lives in `core/bridge_core.c`, where it is held to the oracle on every vector. If you find yourself
writing an `if` in `target/` that decides whether a reward may happen, it belongs in the core, and
in the oracle first.** (wl-xreward's rule for its own platform layer, `wl-juicer/firmware/README.md`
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
arm-none-eabi-size firmware/target/build/xarcade_bridge.elf
```

Output: `firmware/target/build/xarcade_bridge.uf2`. The Release build (the default) on
2026-12-07, pico-sdk 2.3.1, arm-none-eabi-gcc 15.3.1, `BC_FW_VERSION` 1:

```
   text	   data	    bss	    dec	    hex	filename
  35512	      0	   5800	  41312	   a160	firmware/target/build/xarcade_bridge.elf
```

A Debug build (`-DCMAKE_BUILD_TYPE=Debug`, into `firmware/target/build-debug`) also keeps the
longest tick in `tt_tick_max_us` (`docs/bench-day.md` step 7).

**The firmware's number.** `HelloAck.fw` is `BC_FW_VERSION` in `target/CMakeLists.txt`, now **1**. wl-xcon keeps its weighing of the doses under
it (interface note §4), so it stands for the code that counts and paces them: `tests/test_protocol_4.py` fails when that code changes, until
the number is raised. **No build can have a number of its own;** `-D` is refused, and so is a build folder from before 2026-12-26, which
kept one (run its first `cmake` again with `-U BC_FW_VERSION`). To know exactly which build is on a board, write the git commit into the
bench log. 0 is what the host build and the policy oracle report, and the builds that hang (below). The bench client prints the number
(`python -m wl_xarcade.bench hello`: `HelloAck proto=4 fw=1 board_rev=2`).

**Builds that hang on purpose,** for the bench's watchdog step (`docs/bench-day.md` step 11) and **never for a kiosk**:
`-DTT_HANG=loop`, `tick_hangs` or `tick_stops` on the first `cmake` line, in a build folder of its own. At the first dose pulse after each
start, that part of the program stops. They report `fw=0`, and their files are named `xarcade_bridge_HANGS_…` (`target/hang.h`).

Flash: hold BOOTSEL on the PGA2350 while it powers up and copy the UF2 to the drive that
appears, or `picotool load -x firmware/target/build/xarcade_bridge.uf2`.

## Tests on the host

Everything that does not touch the hardware is pure C in `target/plat_*.c` and is tested on the
host by `tests/test_plat.py` (`make -C firmware/host plat`, plain and under ASan and UBSan):

| File | What | Tested |
|---|---|---|
| `plat_rx.c` | the CDC byte stream split on `0x00` into frames of ≤ 64 bytes for the tick; the frame ring | splitter, 64-byte bound, over-long verdicts, ring, a closing of the port |
| `plat_tx.c` | the MCU's header seq (u16 from 0, wrapping; a lost message uses up its number, R114); the message ring | seq over 70 000 frames, ring, drops |
| `plat_adc.c` | the scale ADC's start sequence (R18, R123); pairing each sample with its core index | sequence, pairing, codes |
| `plat_port.c` | the host's openings and closings of the port, also between two polls (R112) | each order |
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

**USB** (`usb.c`). CDC-ACM, full speed, VID:PID `1209:0001`, product `wl-xarcade bridge`, and
the RP2350's unique chip ID as the serial number. A host opening the port (DTR up) starts clean:
TX and RX are cleared, and so is any half frame. While no host has the port open, frames are
dropped and counted, not buffered. A closing of the port (DTR down, also for a moment between two
polls; the bus suspended or unmounted; VBUS gone) goes to the core through the frame ring, which
throws away the frames from before it, and the core ends the session (R112).

*The D+ pull-up follows VBUS (ruling R34).* The bridge is self-powered, so USB 2.0 §7.1.5.1
forbids pulling D+ up while the host does not power VBUS. `VBUS_SENSE` (GPIO25: `VBUS_HOST`
through 47 kΩ / 68 kΩ) is an input with its pulls off. The pad's reset pull-down would drag a
4.40 V VBUS below VIH.

The main loop polls it, debounces it for 10 ms (`plat_vbus.c`), and calls `tud_connect` or
`tud_disconnect`. D+ stays released from boot until VBUS has held for 10 ms. `tud_init` pulls
D+ up itself, and `usb_init` releases it microseconds later.

The RP2350's own VBUS DET input (GPIO25 F10, datasheet Table 677) is not used. TinyUSB forces
the controller's VBUS detect on (`dcd_rp2040.c`, `FORCE_VBUS_DETECT 1`) and sets the pull-up in
`dcd_connect` whatever VBUS is. This is USB plumbing only. When VBUS goes, the core
hears it as a closing of the port, 10 ms later.

**Host frames** (`plat_rx.c`). The stream is split on `0x00`, one frame to each tick at most, up
to 8 waiting in a ring. The main loop reads from USB only while the ring has room, so the host is
held off by USB flow control rather than dropped; the ring still counts any frame it refuses. A
frame longer than 64 bytes (the longest valid one is 39 bytes, 37 inside the COBS) is never stored: its bytes run through a
streaming copy of the core's COBS and CRC checks, and the tick is handed a short stand-in frame
that `bc_decode_frame` gives the same verdict, with the same header seq and type. So it is
answered as the oracle answers the whole frame, silence or the same `Nack`, and the core's decode
cost per tick stays bounded.

**Codes** (`code_out.c`, ruling R29). `code_out_try_put` is called only from the tick and never
waits: it refuses a word if the PIO's TX FIFO is not empty, or before `code_out_init`.

**Scale ADCs** (`adc.c`, `plat_adc.c`; note §7; part-selection §4). At each open, as the core's
`adc_run` says, the ADS131M02 (ch1, gain 1, OSR 16384, 250 SPS) starts 50 ms later
(`PLAT_ADC_START_WAIT_US`: the note's offline rule counts on index 0 coming at least 49 ms after the open,
which revision 1's second converter saw to; R123). Each `ADC_DRDY` falling edge is counted in hardware (PWM slice 2, channel B, as an
edge counter): the tick hands the core one edge per tick, and that count is the edge's tag. The
GPIO interrupt reads the conversion and tags it; the tick records the tag of each index the core
assigns; the main loop pairs them by tag and sends `Scale(index, ch0, ch1, status)`. ch0 is
always 0: the load cell's converter left with revision 2. A read that finds an edge missed reads twice to empty the ADS131M02's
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
| `code_out_try_put` refuses a word (PIO TX FIFO not empty) | **Never expected.** The core hands at most one word per 100 µs tick and the PIO is done with a word 5 µs after the put (R29) | latched in `tt_code_fault`, counted in `tt_code_refusals`; the light shows `RED_FAST` until reset. The core answers that `Code` with `Nack(CODE_REFUSED)` on the next tick (R113) |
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

## Recorder configuration (CM5 on the CM5 IO Board)

**[`deploy/recorder`](../deploy/recorder/README.md) sets these and checks them** (2026-12-24, tried in containers only). This is why each is needed.

The recorder is a Compute Module 5 (CM5004000) on the official CM5 IO Board, booting from an
NVMe SSD in the IO Board's M.2 socket (ruling R65; it was a Pi 5 on an NVMe base until R65).
The carrier drives the IO Board's 40-pin header J8 with the code bus, and two of those pins
are ones the CM5's own firmware wants at boot. Every recorder needs these settings (ruling
R47; `hardware/carrier/review.md` O1). The image that ships to a rig carries the
`config.txt` and EEPROM rows; the jumper and the battery are fitted by hand before the
carrier goes on. J8 has the Pi 5's pinout: CM5-DS §2.9, the GPIO pins "correspond to the GPIO
pins on the Raspberry Pi 5 40-pin header", and in the IO Board's own KiCad netlist
(RP-008099-DD-1) J8 pins 27 and 28 are ID_SD and ID_SC.

| Setting | Why |
|---|---|
| `force_eeprom_read=0` in `config.txt` (wl-sync's own boxes, CM5s on this IO Board, set it the same way: wl-sync `deploy/README.md:551-553` at `72da929`, "Setting up the OS", step 4) | The CM5 datasheet, §2.6.2 "HAT EEPROM identification I2C bus (ID_SD and ID_SC)": "If the firmware isn't using this I2C bus (for example, MIPI1 isn't being used), then these pins can be repurposed as GPIO0 and GPIO1 if needed. When using these pins as GPIO pins, add force_eeprom_read=0 to the config.txt file. This prevents the firmware from checking whether there's a HAT EEPROM available." CODE0 and CODE1 are GPIO0 and GPIO1, header pins 27 and 28: ID_SD and ID_SC. The HAT+ specification reserves them for the ID EEPROM and its 3.9 kΩ pull-ups only (§2.3, the IMPORTANT box), and its chapter 3 says the firmware probes them for an EEPROM at boot. The carrier has no EEPROM; the MCU drives both pins push-pull through 33 Ω. The `config.txt` documentation: "Set this option to `0` to prevent the firmware from trying to read an I2C HAT EEPROM (connected to pins ID_SD & ID_SC) at power up." |
| CM5 bootloader dated **2025-08-20 or later** (`rpi-eeprom`, firmware-2712, which "contains the images for BCM2712-based products (Pi 5, Pi 500, CM5)", the `rpi-eeprom` README) | Its release notes, 2025-08-20: "Although setting force_eeprom_read=0 has always prevented the HAT EEPROM from being read, with the recent changes to support Power HAT+s it does not prevent an early scan to see if such an EEPROM exists. This can be problematic for applications where the I2C0 pins have been repurposed. Change the inhibit logic to cut all HAT I2C probing off at the knees". Before that release the setting above is not enough. Check with `rpi-eeprom-update`. |
| `dtparam=i2c_arm=off` and `dtparam=i2c_vc=off` (that is, neither turned on) | The configuration reference (Device Trees, board-specific parameters): `i2c_arm` is the CPU's bus, `i2c1`, whose pins are GPIO2/3 (SDA/SCL in "GPIO on Raspberry Pi"); `i2c_vc` is `i2c0`, "used to control the camera and read the HAT EEPROM", on ID_SD/ID_SC. Both pairs carry code bits (CODE0-3). With either on, a kernel driver owns two code lines. |
| `gpio=16=ip,pd` in `config.txt` (ruling R54), and no pull-up on GPIO16 (STROBE) from any overlay or other `gpio=` line | STROBE is held LOW through boot by the carrier's 10 kΩ pull-down (ruling R30). RP1's pad pull-up is 37 kΩ minimum and its VIL is 0.8 V maximum (Raspberry Pi documentation, "GPIO on Raspberry Pi", voltage specifications, RP1 products). Against 10 kΩ a pull-up puts STROBE at 3.3 V × 10 / (10 + 37) = 0.70 V: 0.1 V from an undefined level. wl-sync sets no pad bias on GPIO 0–16: its edge request (wl-sync `wl_sync/rp1/backend.py:1343`, `gpiod.LineSettings(direction=INPUT, edge_detection=BOTH, event_clock=MONOTONIC)`) names no `bias`, so libgpiod leaves the pad AS_IS, and whatever the firmware set at boot stays. `gpio=16=ip,pd` sets it: an input with RP1's pull-down, in parallel with the carrier's 10 kΩ. **Bring-up check:** `pinctrl get 16` must report `ip`, `pd` and `lo` with the MCU idle. |
| **J6 on the IO Board: both jumpers off** (it is under the carrier, Pi frame 139.6–145.8 × 94.8–101.0: check before the carrier goes on) | J6 joins ID_SC and ID_SD (J8 pins 28 and 27) to the CAM/DISP1 connector's I²C pair, which carries 2.2 kΩ pull-ups (R7, R6) to the module's GPIO supply (RP-008099-DD-1's netlist: J6 pins 1/3 on ID_SC/ID_SD, pins 2/4 on SCL1/SDA1 with R7/R6). IO-DS §5.3: "When using CAM/DISP 1, both jumpers must be fitted"; the kiosk uses neither MIPI port, so neither is. Fitted, they hang two 2.2 kΩ pull-ups and the CAM/DISP1 connector's lines on CODE0 and CODE1. **Check:** J6 shows four bare pins, looked at before the carrier goes on (bring-up B-step "Recorder", `hardware/carrier/bringup.md`). |
| `camera_auto_detect=0` and `display_auto_detect=0` in `config.txt` (Raspberry Pi OS ships both as `=1`) | The `config.txt` documentation: "When enabled, the firmware will automatically load overlays for recognised CSI cameras" and "… for recognised DSI displays"; "To disable, set `camera_auto_detect=0` (or remove `camera_auto_detect=1`)", and the same for `display_auto_detect`. The Compute Module documentation: on the CM5IO, CAM1 uses "GPIOs 0 and 1 (i2c-0), routed through J6", the code bus's CODE0/CODE1; it tells CM users to remove `camera_auto_detect=1` when configuring cameras by hand. A probe is a firmware-driven I²C transaction on those pins. The DSI line is the same bus (CAM/DISP1 share J16). Not in wl-sync's setup, whose breakout board drives no GPIO 0/1 at boot: added here because the carrier does. |
| **A CR2032 in the IO Board's BT1** | IO-DS §2.4: "The CM5IO provides a battery socket for a CR2032 battery to maintain the board's real-time clock (RTC) when the main power is off"; wl-sync `deploy/README.md:758`, "Fit the CR2032 to the CM5 IO Board. Nothing on the board can detect its absence." Without it the clock starts wrong at every cold boot until NTP sets it. BT1 is under the carrier (Pi frame 100.5–121.5 × 106.8–131.6): fit it first. |
| **Boot from the NVMe:** `BOOT_ORDER=0xf2461` in the bootloader EEPROM, the SD slot empty, the OS cloned to `nvme0n1` | As wl-sync's box `wl-rig0-sync` (then called `wl-rig-sync0`; renamed 2026-12-19, wl-stack `docs/naming.md`), set up the same way (wl-sync `deploy/README.md:533-576` at `72da929`): "`BOOT_ORDER=0xf2461`, read right to left, tries SD, then NVMe, then USB, then network"; boot once from a USB drive "with the SD slot empty", then `sudo rpi-clone -U nvme0n1`. The Compute Module documentation's own value for NVMe alone is `BOOT_ORDER=0xf6`; wl-sync's keeps USB as a fallback. **Check** (wl-sync's step 6): `findmnt -n -o SOURCE /` reads `/dev/nvme0n1p2`; `vcgencmd get_throttled` reads `0x0`; `od -An -tu4 --endian=big /proc/device-tree/chosen/power/max_current` reads `5000`. IO-DS §4.1: "By default, the M.2 M key connector runs at PCIe Gen 2 ×1"; Gen 3 "is possible, but experimental and therefore unsupported": leave `dtparam=pciex1_gen` unset. |
| `gpio=23=ip,pn` in `config.txt` (ruling R127), and no pull on GPIO23 (WITNESS) from any overlay or other `gpio=` line | The carrier holds WITNESS up with 100 kΩ, so that a buffer whose output came loose reads HIGH, dark, a fault. RP1 starts GPIO9–27 with their pull-downs on, and 37 kΩ (its minimum) against 100 kΩ would make that HIGH 0.9 V: LOW, "armed and idle". wl-sync names no `bias` (the `gpio=16` row), so what the firmware set at boot stays. The MCU takes its own pull off in `main.c` (`input_init`). **Bring-up check:** `pinctrl get 23` must report `ip` and `pn`. |

Sources, opened on 2026-12-06, and for the CM5 rows on 2026-12-07:
- Raspberry Pi Compute Module 5 datasheet (CM5-DS), §2.6.2 and §2.9; Raspberry Pi CM5 IO
  Board datasheet (IO-DS), §2.4, §4.1, §5.3; RP-008099-DD-1, the IO Board's KiCad files
  (`hardware/carrier/floorplan.md` §1 has the hashes).
- Raspberry Pi documentation, Compute Module hardware, "CM5IO" camera and NVMe sections
  (<https://www.raspberrypi.com/documentation/computers/compute-module.html>); `config.txt`,
  `camera_auto_detect` and `display_auto_detect`.
- `rpi-eeprom` README (<https://github.com/raspberrypi/rpi-eeprom>), the firmware-2712 line.
- wl-sync at `72da929`, `deploy/README.md:531-576` and `:758`.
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

These paths run only on hardware and are not tested here. **The procedure is
[`docs/bench-day.md`](../docs/bench-day.md).** The fifteen bench rows this section held until
`1349bd3` were moved there, each with its rationale and its pass line word for word, and
merged in order with the plan's Task 14 rows. Other documents still cite them as "bench row
N", so this is where each one went:

| Row | What | Step in `docs/bench-day.md` |
|---|---|---|
| 1 | Tick duration (Debug build, `tt_tick_max_us`) | 7 |
| 2 | Reset safety (scope through power-on, RUN, watchdog reset) | 10, and 15 with wl-xreward |
| 3 | Watchdog (three builds that hang on purpose) | 11 |
| 4 | USB, the 20 ms answer round trip, and D+ with VBUS (R34) | 5 |
| 5 | Codes, `tt_code_refusals` | 6, 7 |
| 6 | Dose: the pulses, and a close mid-pulse (R24) | 13 |
| 7 | Scale ADCs (R31, R32), and the ch1 divider ratio per board | 8 |
| 8 | Inputs: `WITNESS` polarity, `BARCODE` and `recorder_ok` | 12, 9 |
| 9 | Light | 9 |
| 10 | +5V at the dose buffer, under load (R37) | 13 |
| 11 | Witness levels at our pin, per board (R39) | 12 |
| 12 | Photodiode threshold, lick immunity, latency (R40, R44, R49) | 17 |
| 13 | Front-module +5V current (R41) | 16 |
| 14 | Lick and camera polarity | 16 |
| 15 | No I²C on the code bus at boot (R47) | 18 |

The bench client is `python -m wl_xarcade.bench` (`wl_xarcade/bench.py`). It must
never run while wl-xcon does (interface note §1); it refuses to start if another process holds
the port's lock (`hardware/carrier/bringup.md`, "The device lock").
