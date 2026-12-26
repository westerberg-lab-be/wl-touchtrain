# Next session: the carrier's bring-up and bench-day results

Plan Task 14 Step 3 is run by a person at the bench. Its results go here, one row per check,
in the order of [`hardware/carrier/bringup.md`](../hardware/carrier/bringup.md) and
[`docs/bench-day.md`](bench-day.md). The pass lines are in those files. Do not copy them here,
and do not change them there to fit a result.

**Nothing below has been run.** Every result cell is empty. *(Skeleton written 2026-12-07, plan
Task 14.)*

How to fill a row:
- **Result:** `PASS`, `FAIL`, or `not run: <why>`.
- **Measured:** the numbers the step asks you to record, with units.
- **Date, who:** the date, and who ran it.
- **Notes:** anything else, including "recorder" or "scope" where the step asks which, and the
  commit of the firmware that ran.

**The board:** serial (USB `iSerial`): ______ · firmware commit: ______ · PCBWay order: ______

## Bring-up (`hardware/carrier/bringup.md`)

| Step | Check | Result | Measured | Date, who | Notes |
|---|---|---|---|---|---|
| 0 | B1: U11 marking, TLP291 rank GB | | | | |
| 0 | B4: board-to-board gap, every J1 contact mates | | | | |
| 0 | B5: nothing under the PGA2350 touches the insulators or the carrier | | | | |
| 0 | B6: PCBWay's build sheet against the board file's stackup | | | | |
| 0 | Storage (R60, closed by R65): the CM5 boots from the NVMe in the IO Board's M.2 (`findmnt`) | | | | |
| 0 | R65: J6 open; CR2032 fitted | | | | |
| 1 | Visual inspection; **U1's GP0/GP1/GP2 corner at the square pad (lower left, nearest the STOP port), or do not power** | | | | |
| 2.1 | The six PGA2350 GND pads (A1, B2, A10, B9, J1, J10) to GND | | | | |
| 2.2 | The rails are not shorted: `+5V`, `+3V3`, `+12V` and `+5V_FIB` to GND; `+5V` to `+3V3`; `+5V_FIB` to `+5V` | | | | |
| 2.3 | `VBUS_HOST` is not `+5V` | | | | |
| 2.3 | J14's VBUS (A4, B4, A9, B9) to `+5V` and to `+3V3`: open, both | | | | |
| 2.4 | J1 pin 1 meets the IO Board J8's pin 1 | | | | |
| 2.5 | J8's plastic height, and the stack gap (B4) | | | | |
| 2.6 | R65: no carrier tail touches an IO Board part | | | | |
| 2.7 | R69/R70: support shim (washers, polyimide rings), the feeler checks at the support and the HAT standoffs; R66: the carrier's top-right corner deflection under a firm hand push on J8 (pass ≤ 0.2 mm) | | | | |
| 2.8 | R76: each BNC bulkhead's shell to the box's panel and to mains earth (pass: open circuit, both) | | | | |
| 3 | First power from a bench supply: the current | | | | |
| 3 | `DOSE_5V` (the reward LED's gate), `DOSE_OE` and `DOSE_MCU` LOW with no firmware | | | | |
| 3 | 12 V on J4: `+12V` at C1, `+5V_FIB` at U15 pin 6, the light dark | | | | |
| 4 | The rails: `+5V`, `+3V3`, the module's 3.3 V, `+12V`, `+5V_FIB` (with 12 V on J4) | | | | |
| 6 | Flashed (BOOTSEL or SWD), and the light red with no host | | | | |
| 7 | USB: `1209:0001`, product string, serial; `/dev/wl-xarcade-bridge`; `bench hello` | | | | |

## Bench day (`docs/bench-day.md`)

| Step | Check | Result | Measured | Date, who | Notes |
|---|---|---|---|---|---|
| 1 | Preconditions, instruments, builds | | | | |
| 1 | The DSTCP-ST dust caps are black and opaque on arrival (else FOC-STMSC, metal) | | | | |
| 2 | The recorder's configuration (`force_eeprom_read`, I²C off, `camera_auto_detect=0` and `display_auto_detect=0`, bootloader date, `BOOT_ORDER`, `/` on the NVMe, J6 open, the CR2032, `pinctrl get 16`) | | | | |
| 3 | The recorder: `gpiochip0`, the kiosk `gpio_map`, no edges on 21 and 26 | | | | |
| 4 | Power-on: rails in range, amber idle, `DOSE_5V` LOW | | | | |
| 4a | `+5V_FIB` 4.90 to 5.10 V with the LED lit continuously; the LED current; the regulator's case rise after 10 min | | | | |
| 4b | The reward LED current stays 0: power-up, power-down, MCU reset (RUN), unflashed MCU (BOOTSEL), 12 V with the CM5 off | | | | |
| 4 | The two 3.3 V rails' power-up ramps (review.md O2) | | | | |
| 5 | USB identity and the udev link | | | | |
| 5 | Answer round trip: median, max, over 20 ms | | | | |
| 5 | D+ with the host off (R34) | | | | |
| 5 | `VBUS_SENSE` and D+ at host power-up | | | | |
| 5 | D+ released at host power-down; `tt_usb_vbus_changes` | | | | |
| 6 | Codes 0x0000, 0xFFFF, 0xA5A5, 0x8001 captured; `tt_code_refusals` | | | | |
| 7 | The flood under display and face-ID load: every code captured, no FIFO-full line | | | | |
| 7 | `tt_tick_max_us` (Debug build) | | | | |
| 7 | Negative control: a starved drain logs the FIFO-full line | | | | |
| 7a | The send delay: the codes' round trip on the kiosk's PC, smallest and spread | | | | |
| 8 | `ADC_DRDY` falling edges against `Scale` count, 10 min | | | | |
| 8 | Mass input at +0.1 V reads 0 g | | | | |
| 8 | SWD counters: `tt_adc_clock_readback`, `crc_errors`, `double_reads`, `drdy_multi`, `drdy_low_at_start`, `uncounted` | | | | |
| 8 | R32: `ADC_DRDY` and `ADC_SYNC_RST_N` through reset, boot, open, close, close-then-open | | | | |
| 8 | ch1 starts about 50 ms after the open | | | | |
| 8 | The ch1 divider ratio, this board | | | | |
| 8 | ch1 noise, 600 s | | | | |
| 9 | Recorder silent → red within 2.5 s; `recorder_ok` | | | | |
| 9 | Witness fault → red after 500 ms | | | | |
| 9 | `bench` killed while green → red within 1 s | | | | |
| 9 | Power off → dark; MCU held in reset → dark | | | | |
| 9 | Pattern timings | | | | |
| 9 | The light at its supply voltage (11.2 V?) fully lit | | | | |
| 10 | Reset safety, scope, no wl-xreward: Pi ×100, RUN ×100, USB ×100 | | | | |
| 11 | Watchdog, `loop` ×10: time from the rise to `DOSE_OE` LOW | | | | |
| 11 | Watchdog, `tick_hangs` ×10: the pulse's length | | | | |
| 11 | Watchdog, `tick_stops` ×10: the pulse's length | | | | |
| 11 | The normal build is back: `fw` | | | | |
| 12 | `WITNESS_IN` LOW, wl-xreward armed and idle | | | | |
| 12 | `WITNESS_IN` released HIGH, during a dose | | | | |
| 12 | `WITNESS` polarity through the buffer | | | | |
| 12a | `WITNESS` HIGH with the receiver unpowered, the port capped, the fibre pulled; the cap-and-unplug rule | | | | |
| 12b | The status port enumerates as CDC; wl-xreward's lines at 115200 8N1 with `cfg=`; re-enumerates after a CM5 USB power cycle | | | | |
| 12c | The status receiver lit: URx ≤ 0.2 VDD − 0.15 V | | | | |
| 13 | `bench dose 3`: three decoded Doses and three `rwd_cmd` edges | | | | |
| 13 | Scope: three 10 ms pulses ≥ 50 ms apart, `DOSE_OE` around them | | | | |
| 13 | `+5V` at U4 VCC ≥ 4.5 V under load (R37) | | | | |
| 13 | A close mid-pulse: the pulse completes, `DOSE_OE` falls with it (R24) | | | | |
| 13 | The witness fibre pulled (juicer end first, then capped) → Fault | | | | |
| 13a | The fast pump: shortest and longest of every dark and light time, each at least 3 ms inside its limit | | | | |
| 13a | `confirmed`, `rwd_cmd` rises and the pump's `given` agree after every reward | | | | |
| 13a | A missing dose: `WENT_DARK`, nothing sent after it | | | | |
| 13a | Lost pulses: `NOT_CONFIRMED`; refused until `bench clear` | | | | |
| 13a | Ten stops: nothing sent after a stop | | | | |
| 13a | The weighing: fixed part, part per dose; 137 under 10 mL, 275 under 20 mL | | | | |
| 13a | Resets with the fast pump armed: `given` does not rise | | | | |
| 13c | **Before any animal:** pump ready, light fibre out: the alert, no juice, and back to normal | | | | |
| 14 | Heartbeat loss: disarm time; `rwd_cmd` rises (at most 9, first to last ≤ about 0.5 s); `Dose` Nacked until open; re-arm | | | | |
| 15 | Boot safety, wl-xreward armed: Pi ×100, MCU ×100, USB ×100, zero witnessed doses | | | | |
| 16 | Finger in the beam → `lick` edges (recorder or scope) | | | | |
| 16 | Camera at 30 fps → 30 `cam_frame_beh` edges/s; interval spread | | | | |
| 16 | `LICK` polarity; `CAM_FRAME` LOW while the output is active | | | | |
| 16 | Camera output off: `CAM_FRAME` stays HIGH | | | | |
| 16 | `FM_5V` current, beam made and broken (R41) | | | | |
| 16 | Negative control: a dose with no animal, confirmed, no lick edges | | | | |
| 17 | `PD_TIA` dark and white; `PD_VTH` set | | | | |
| 17 | 100 dark/white toggles: one `PD_COMP` edge each way | | | | |
| 17 | Lick immunity: 100 + 100 toggles, 0 `pd1_comp` edges; `PD_TIA` peak | | | | |
| 17 | Latency, both edges | | | | |
| 17 | Backlight ripple on `PD_TIA` | | | | |
| 18 | No I²C on header pins 27 and 28 across a warm reboot | | | | |
| 18a | The CM5 in the closed box, 1 h under recording load: peak `measure_temp`, ambient, every `get_throttled` | | | | |
| 19 | Negative control: R30 lifted, a glitch path shows | | | | |
| 20 | Negative control: R61 (680 Ω) lifted: `WITNESS` HIGH within the LVC1G17's leakage, or the known failure the pull-up prevents | | | | |
| 21 | Negative control: a dropped `ADC_DRDY` edge, the run unalignable | | | | |
