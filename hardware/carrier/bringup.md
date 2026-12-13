# Carrier bring-up: the first time a board is powered

This is the order to follow the first time an assembled carrier comes back from PCBWay. It ends
where [`docs/bench-day.md`](../../docs/bench-day.md) begins: with a flashed board that
enumerates on USB. *(Written 2026-12-07, plan Task 14, at `c22e087`.)*

It uses wl-sync's bench-day conventions (wl-sync `docs/bench-day.md:15-20`). Each step cites
its source. A pass in quotation marks is quoted from its source. **[composed]** marks a step or
number that no source gives, written from the design files.

## 0. What was not verified before the order

These items were still open when Task 13 finished (`procurement-check.md` §1; the controller's
Task 13 closing note: "pre-order blockers B1 (TLP291 SE p.4), B4/B5 measurements, R60 storage
decision, Pi PCB thickness measured not printed"); B8 was added after the final review
(ruling R63) and closed at counterpart note r2 (wl-juicer R-L71). Ruling R65 then replaced the recorder: a CM5 on the CM5 IO Board, with the NVMe
SSD in the IO Board's M.2 socket, not a Pi 5 on a PIM699 base. It closed R60 (B7) and the Pi
PCB row, and added the R65 rows below. If the board was ordered before they were cleared, assume each one is still
open, check it here, and write what you found in `docs/next-session.md`.

| # | What was not verified | Source | What to check at bring-up |
|---|---|---|---|
| **B1** | U11, TLP291 (part number `TLP291(GB-TP,SE`). **Closed 2026-12-07** from Toshiba's TLP291(SE Rev.3.0, 2026-09-30, p.3 §8: rank GB exists (marking "GB"); IC/IF(sat) ≥ 30 % and VCE(sat) ≤ 0.3 V at IF 1 mA for GB. GB's CTR ceiling is now 600 %, which no check uses | `procurement-check.md` B1 | Read the marking on U11 ("GB"), and the reel label if there is one. The camera input test (bench-day step 16) is the functional check |
| **B4** | J1, ESQ-120-23-G-D, on the CM5 IO Board's J8. **Closed 2026-12-07** from published drawings: J8 is a Toby THD-20-R (RP-008099-DD-1), insulator 2.50 ± 0.20 mm (Toby/Valcon THD-xx-R data sheet); ESQ −23's body is 13.59 ± 0.25 mm (Samtec ESQ print, Table 1). The stack is 16.09 mm (15.64–16.54). The KiCad file names the part, but the board as built could carry another maker's header | `procurement-check.md` B4; `floorplan.md` §2, "Height" | Step 2: measure J8's plastic before the carrier goes on (expect 2.50 mm), then the board-to-board gap with the carrier fully seated on J8 and the 16 mm standoffs in, and check that every J1 contact mates |
| **B5** | U1, the PGA2350 on its four HTSW headers: the underside parts must clear the 2.54 mm insulator. **Bounded 2026-12-07, not closed:** Pimoroni's "approx … 3.6mm" overall height, less the top-side QFN-80's 0.90 mm max, leaves under 2.54 mm for any PCB over 0.16 mm. The named PSRAM (0.50 mm max) and LDO (0.63 mm max) are known. The flash, crystal and passives have no published part number, so "≤ 1 mm" stays ASSUMED for them | `procurement-check.md` B5 | Before pre-pinning: calipers on the underside's tallest part. Step 1: look under the module, between it and the carrier, for any part touching the insulators or the carrier |
| **B6** | The stackup. **Read 2026-12-07:** PCBWay's published 1.6 mm four-layer build is 1 oz inner (0.035), 7628 prepreg 0.1855 mm laminated, core 1.03 mm. The board file has had the same figures since Task 13, and the order states inner copper 1 oz (`procurement-check.md` B6) | `procurement-check.md` B6; `floorplan.md` §7 | Compare PCBWay's build sheet with the board file. Nothing is impedance-controlled, so a difference is a record, not a fault |
| **Storage (B7)** | **Closed: decided by the user, R65.** The recorder is a CM5 (CM5004000) on the CM5 IO Board, with the NVMe SSD in the IO Board's own M.2 socket, as wl-sync's rig box (wl-sync breakout spec, `docs/superpowers/specs/2026-08-13-syncbox-breakout-pcb-design.md:35`, `:222-225` at `72da929`: the M.2 slot removes the flex R60 was about). No SD card in the boot or log path | ruling R65; `procurement-check.md` B7; `floorplan.md` §2 | That it boots from the NVMe: `firmware/README.md` "Recorder configuration", the last row (`findmnt` reads `/dev/nvme0n1p2`) |
| **B8** | **Closed (wl-juicer ruling R-L71, its Step 9i, merge a7c1132, pushed: on `origin/wl-juicer-build` at 134ff0a, a branch, not its `main`).** R34, the witness pull-up, 10 kΩ ±0.1 % since ruling R71 (9.99–10.01 kΩ), meets wl-juicer's floor, "10 kΩ nominal with ±1 % allowed, so ≥ 9.90 kΩ actual" (its spec §2.3 at a7c1132). Its promise, ≤ 43 µA released leakage at 66 °C per board, fits our 44.00 µA at 10.01 kΩ with about 0.95 µA left: a hard ceiling (part-selection §15.4) | `procurement-check.md` B8; `docs/wl-juicer-counterpart-note.md` §3 | Check that R34 as fitted is the BOM's RT0603BRB0710KL (10 kΩ 0.1 % thin film), not a 1 % 10k from the next reel. Collect wl-juicer's raw hot-soak readings for the box this carrier will run with (fixture supply and J5 voltage, unrounded to 1 mV, and the meter; its §12 sends them per board), recompute the leakage at 10.01 kΩ and apply wl-juicer's ruling R-L72 pass rule (its spec §12 at 134ff0a): leakage at 66 °C plus the fixture's stated uncertainty must be ≤ 43 µA (±0.45 µA for a ±2 mV meter soaked at ≥ 66 °C, so a measured ≤ 42.55 µA), and a board that misses on a cooler soak is re-soaked at 66 °C, never accepted on the carried figure. Our own ceiling is 43.95 µA (part-selection §15.4). If it does not fit, a receiver with a lower guaranteed VIH is needed, and none is verified yet (ruling R72: the SN74AUP1G17 is the candidate, with open items; part-selection §15.4), decided before or at bring-up. Bench-day step 12 checks the witness levels on the board |
| **Pi PCB** | **Closed by R65:** there is no Pi 5 in the stack. The IO Board's PCB is 1.6 mm, from its own KiCad file (`floorplan.md` §2) | — | — |
| **R66: jack row support** | The jack row's right end has no post: H5 stands in the IO Board's H7, at the row's left end. Ruling R66 adds a compression-only nylon support at the carrier's H7 (161.5, 91), bearing on bare IO Board PCB; J8 is 9.9 mm from it | `floorplan.md` §3, "H5" and "The compression support" | Step 2, item 7: corner deflection ≤ 0.2 mm |
| **R65: tails over IO Board parts** | Every carrier tail keeps 1 mm in plan from the IO Board's parts (tightest 1.21 mm, J11 to HDMI1). Vertically, the SMA jacks' tails are 3.94 mm (the maker's drawing), but the IO Board's part heights were not opened | `floorplan.md` §2, "No tail on an IO Board part" | Step 2, item 6 |
| **R76: the BNC bulkheads' isolation** | The board's jacks are SMA, with a cable each to a BNC bulkhead in the box's wall. The shells are the board's DGND and the box may be earthed, so no shell may touch the panel. Neutrik calls the NBB75FI "Isolated panel mount" and gives > 5 GΩ and 1.5 kV DC, without saying between which parts | `docs/rulings.md` R76; part-selection §11 | Step 2, item 8 |
| **R65: HDMI plugs** | Full-size HDMI plugs under the bottom extension: no receptacle or plug drawing opened. HDMI is unused in service | `floorplan.md` §2, "Tails over the IO Board's plugs" | Only if a bench HDMI cable is used: plug it in with the carrier on, and look |

Two more checks belong here because the order relied on them:

- **J1 is fitted on the bottom side**, as a through-hole part opposite every other part, and
  may have been hand-soldered after reflow (`procurement-check.md:51`).
- **U1 was consigned pre-pinned**, and PCBWay was told to insert its pins from the top and
  hand- or selective-solder them on the bottom, with no reflow (`procurement-check.md:49`).

## 1. Visual inspection, unpowered

**[composed]**, from the BOM and the floorplan.

- **U1's corner, before anything else.** The module fits four ways round, and three of them put
  +5V on a GPIO and destroy it. The module's corner next to **GP0, GP1 and GP2** (pad A1) must be
  at U1's **square pad** and the corner mark on the silkscreen, the corner nearest J13. **If it is
  not, do not power the board.**
- **U1 (PGA2350):** seated square on its four headers, with the insulators on the carrier and
  every one of its 64 pins soldered on the bottom. Nothing on the module's underside touches
  an insulator or the carrier (B5).
- **J1:** on the bottom side, square to the board, with all 40 pins soldered and no bridges
  between neighbours. The pin-1 pad is the square one, "on the inner row at the microSD end"
  (`floorplan.md:45-46`).
- **Polarised and pin-1 parts** match the silkscreen: D1 (MBRS140, SMB, the band is the
  cathode), the TVS and ESD clamps, U2-U14, and X1. The ESD321s (D3, D5-D7) have pad 1 on GND
  (`review.md:257`).
- **Pin 1 of the terminal blocks J4, J5 and J13** is at the small triangle on the silkscreen, the
  end nearest U1. The pin key on the board ("12V IN: 1 +12V, 2 GND" and so on) counts from there.
- **U11** is a TLP291 of rank GB (B1).
- **No solder bridges** on U13 and U14 (TSSOP, 0.65 mm pitch), U4-U10 and U12 (SOT-23-5), or
  the USB-C receptacle J2.
- **The SMA jacks (J6, J7, J8, J12), J3, SW1 and SW2** are fitted and square.

## 2. Continuity, unpowered

**Cite.** part-selection §14.1 (`hardware/part-selection.md:877-888`); `floorplan.md:21`,
`:41-46`; the carrier netlist (`hardware/carrier/carrier.net`).

With a DMM, everything unpowered and the recorder not fitted:

1. **The six PGA2350 GND pads.** U1's pads **A1, B2, A10, B9, J1 and J10** each to GND, for
   example to J1 pin 6. Pass: "continuity from each of the six pads to the module's GND
   before first power" (part-selection §14.1, `:887-888`). The six were read from Pimoroni's
   pinout diagram, and the schematic draws them as one pin (`:879-886`), so this is the only
   check that all six are connected.
2. **The rails are not shorted.** `+5V` (U3 pin 1), `+3V3` (U3 pin 5) and `+12V` (C1's
   positive end) each to GND, and `+5V` to `+3V3`. Pass **[composed]**: none reads below
   100 Ω once the capacitors have charged from the meter.
3. **`VBUS_HOST` is not `+5V`.** J2's VBUS (A4, B4, A9, B9) to U3 pin 1: open. "The module
   runs from the Pi's +5V, never from VBUS_HOST" (part-selection §14.3,
   `hardware/part-selection.md:910`; under R65 the Pi is the CM5 IO Board).
4. **J1's pin 1 against the IO Board's J8.** First on the carrier alone: J1 pins 2 and 4 read
   `+5V` (U3 pin 1); pins 6, 9, 14, 20, 25, 30, 34 and 39 read GND; pins 1 and 17 (the
   header's 3V3) are connected to nothing on the carrier (the netlist). Then, on the
   **unpowered** CM5 IO Board (no supply on its USB-C): look at J6, which must show four bare
   pins, and fit the CR2032 in BT1 (`firmware/README.md` "Recorder configuration"; both are
   under the carrier once it is on). Fit the 16 mm standoffs: metal at the four HAT holes (nuts below),
   H5's nylon one on the IO Board's H7, held from below by the stud of the nylon male-female
   floor standoff (971100155) up through H7 (ruling R68; no screw head under the IO Board);
   then the carrier, with the R66 support screwed to it. J8's pin 1 is its square pad, at the end nearer the IO Board's left edge
   and the battery (RP-008099-DD-1; `floorplan.md` §2), and J1's pin 1 "must meet pin 1"
   (`floorplan.md` §2). Measure from a GND point on the IO Board to U3 pin 1, and to J1 pin
   6's pad. Pass **[composed]**: IO Board GND to J1 pin 6 is a short, and IO Board GND to U3
   pin 1 is open. A carrier turned 180° puts the header's pin 39 (GND) on J1 pin 2 (`+5V`),
   and then IO Board GND to U3 pin 1 reads a short.
5. **B4.** Before the carrier goes on, measure J8's plastic height above the IO Board
   (Toby's THD-xx-R drawing: 2.50 ± 0.20 mm). With the carrier seated, measure the gap
   between the two boards and compare it with `floorplan.md` §2's 16.09 mm (15.64–16.54).
   Check that the carrier sits on its standoffs, not on J1.
6. **R65: tails over the IO Board's parts.** With the carrier seated, look between the boards
   from each side, with a light. Pass **[composed]**: no carrier tail touches an IO Board
   part; the tightest are J11 over HDMI1, U1's right column over the CAM/DISP0 connector J5,
   and J8's shell legs over R8 (`floorplan.md` §2, the table). The SMA jacks' tails should
   reach about 2.3 mm below the carrier (3.94 mm by the maker's drawing).
7. **R66, R69, R70: the jack row's support.** With the carrier on its four HAT standoffs and H5's
   nylon standoff, all screwed down:
   - **Shim the support first (R69, R70).** Slide a 0.05 mm feeler under the R66 support's
     lower face. If it passes, measure the gap with feelers. Take the carrier off and build the
     shim between the support's standoff and the carrier's underside: a nylon washer (MFW020A,
     0.51 mm, OD 5.99 mm) only for each whole 0.51 mm of gap, then rings of 3M 5413 polyimide
     tape (about 0.07 mm each), cut with a 2.7 mm hole and an OD of at most 6 mm, stacked one
     at a time. Refit and retry after each, until the 0.05 mm feeler just fails to pass.
     **No preload:** a 0.05 mm feeler must still fail to pass under the carrier at each HAT
     standoff, so the shim has not lifted the carrier off them; if one has, take the last
     ring off. Record the washers and rings fitted.
   - **Then the deflection (R66).** Set a dial indicator (or a feeler gauge under a straight
     edge) on the carrier's top-right corner, x 161–165, y 70–76, which carries only SMD
     parts. Push down by hand, firmly, on J8 (barcode), then let go; then on J7. Pass (ruling R66): the corner deflects **≤ 0.2 mm** under each push and
     returns. Record the largest reading for each.

8. **R76: the BNC bulkheads, when the box is built.** Fit the four insulated feedthroughs
   (NBB75FI) in the box's wall: their thread is plastic, so tighten by feel. Join each to its jack
   with a 415-0028-012 cable, J12, J6, J7 and J8 in order along the row, finger-tight and then
   0.57 N·m (5 in-lb), the jack maker's recommended torque, with a 5/16 in wrench from the board's
   front or back (with the Pasternack PE3W01634-12 instead, 0.34 N·m, its maker's figure).
   Keep the wrench off the screws on H5 and H7. With the box unpowered and nothing plugged
   into the panel, measure from each BNC's
   shell to the bare metal of the panel, and to the IEC inlet's earth pin. **Pass [composed]:**
   open circuit on the meter's highest range, for all four. A reading means a shell touches the
   panel: the board's DGND would be tied to mains earth. Do not power the box until it is gone.

Take the carrier off the IO Board again for step 3.

## 3. First power, without the recorder

**[composed]** from the netlist: `+5V` reaches the carrier only through J1 pins 2 and 4, and
the module and the LDO run from it (part-selection §14.3, `:910`). The 12 V input J4
(pin 1 `+12V` in, pin 2 GND) feeds only the light, through F1 and D1 (the netlist;
part-selection §14.4).

0. Look at U1 again: its GP0/GP1/GP2 corner is at the square pad and the silkscreen's corner mark
   (step 1). If not, stop: do not power the board.
1. Set a bench supply to **5.0 V with a 150 mA current limit** **[composed]**. Wire it to J1
   pin 2 (`+5V`) and pin 6 (GND) with jumper wires into the socket. No USB cable, no 12 V, no
   cables on the SMA jacks.
2. Turn it on and watch the current. **Pass [composed]:** it settles well under the limit and
   does not sit in current limit. A board that limits has a short: turn it off and go back to
   step 2.
3. Measure the rails (step 4 below).
4. Scope the dose jack (J6; a BNC lead fits it through the SM-BF50+ adapter), `DOSE_OE` (U4 pin 1) and `DOSE_MCU` (U4 pin 2) through a second
   power-up. **Pass:** all three stay LOW. "Through any reset, `DOSE_OE`'s pull-down on the
   carrier and the RP2350's own pad pull-downs (datasheet §9.3) hold the buffer disabled and
   the line LOW" (`firmware/README.md:90-92`). With no firmware, nothing else drives them.
5. Then add **12 V on J4**, current-limited to 0.5 A **[composed]**, with the light on J5.
   **Pass:** `+12V` at C1 is the supply less the drops of F1 and D1, "11.2–11.6 V from
   12.0 V" (part-selection §14.4, `hardware/part-selection.md:937-939`). The light stays dark:
   its three gates have 10 kΩ pull-downs (part-selection §14.4, the gate network row), and with
   no firmware nothing drives them.

## 4. Rails

**Cite.** review.md O2 (`hardware/carrier/review.md:220-230`); part-selection §14.4.

| Rail | Where | Expect |
|---|---|---|
| `+5V` | U3 pin 1 | the supply, 5.0 V |
| `+3V3`, the carrier's (AP2112K) | U3 pin 5 | 3.3 V, "about ±1.5 %" (review.md O2, `:222`) |
| the module's 3.3 V (its own regulator) | U1 pad B4 | 3.3 V, within about 0.1 V of `+3V3`: "the two differ by at most about 0.1 V" (`:222-223`) |
| `+12V` | C1, positive end | 11.2-11.6 V from 12.0 V (part-selection §14.4, `:937-939`) |

O2 also asks for a capture of the rails' power-up: "Bench row worth adding (Task 14): scope
both rails at power-up" (`:230`). It is bench-day step 4, on the recorder's own `+5V` (on the CM5 IO Board, its USB-C
input, `floorplan.md` §5).

## 5. Build the firmware

**Cite.** `firmware/README.md` "Build" (`:36-62`).

    export PICO_SDK_PATH=~/pico-sdk PATH=$PWD/.venv/bin:$PATH
    cmake -S firmware/target -B firmware/target/build -G Ninja -DPICO_BOARD=pimoroni_pga2350
    cmake --build firmware/target/build

The Debug build, which bench-day step 7 needs, goes into `firmware/target/build-debug` with
`-DCMAKE_BUILD_TYPE=Debug` (`firmware/README.md:58-59`).

Give a build that goes on a board its own version number with `-DBC_FW_VERSION=<n>` on the
first `cmake` line; it defaults to 1, and `HelloAck` reports it (`firmware/README.md`, "The
firmware version"). Write the number in `docs/next-session.md`.

## 6. Flash: BOOTSEL or SWD

**Cite.** `firmware/README.md:61-62`; the BOOTSEL and RUN buttons and the SWD header
(`hardware/gen/gen_carrier_pi_mcu.py:53-56`, `:218-224`).

The carrier stays on the bench supply. Connect J2 (USB-C) to the host.

**By BOOTSEL.** "hold BOOTSEL on the PGA2350 while it powers up and copy the UF2 to the drive
that appears, or `picotool load -x firmware/target/build/touchtrain_bridge.uf2`"
(`firmware/README.md:61-62`). The module has no button of its own; the carrier's **SW1 is
BOOTSEL** and **SW2 is RUN** (the BOM; `gen_carrier_pi_mcu.py:54`). Without cycling the
supply: hold SW1, press and release SW2, then release SW1 **[composed]**.

**By SWD.** J3 is pin 1 `SWCLK`, pin 2 GND, pin 3 `SWDIO` (`gen_carrier_pi_mcu.py:224`).
With a CMSIS-DAP probe **[composed]**:

    openocd -f interface/cmsis-dap.cfg -f target/rp2350.cfg -c "adapter speed 5000" \
        -c "program firmware/target/build/touchtrain_bridge.elf verify reset exit"

**Pass:** the copy or the `program ... verify` completes, and after the reset the light
shows the firmware's pattern. With no host sending heartbeats it is red: "Before any
heartbeat has arrived since the bridge's power-up or reset, the host has never been heard, and
the light is `RED_FAST`" (`docs/wl-xcon-interface-note.md:404-405`). The firmware's
`RED_FAST` is "red 125 ms on, 125 ms off" (`firmware/README.md:171-172`).

## 7. USB enumeration, and the udev rule

**Cite.** `firmware/target/usb.c:36-37` (VID, PID) and `:78-81` (the strings);
`docs/wl-xcon-interface-note.md` §1 (`:67-90`); `firmware/README.md:100-103`.

The device's identity comes from the firmware's own descriptor:

- VID `0x1209`, PID `0x0001` (`usb.c:36-37`). This is pid.codes' test PID, "for the prototype
  only, and other people's test devices may share it" (note §1, `:71-73`);
- the product string, string index 2: `"wl-touchtrain bridge",     /* 2: product: the note's,
  exactly */` (`usb.c:81`). The manufacturer string is `"Westerberg Lab"` (`usb.c:80`);
- the serial number is "the RP2350's unique chip ID" (`firmware/README.md:100-101`), read by
  `pico_get_unique_board_id_string` (`usb.c:125`).

**The udev rule** (Linux). It matches the product string as well as VID:PID, "because the test
PID is shared" (note §1, `:78-79`). This is the note's rule (`:81-85`), unchanged:

    # /etc/udev/rules.d/70-wl-touchtrain-bridge.rules
    SUBSYSTEM=="tty", ATTRS{idVendor}=="1209", ATTRS{idProduct}=="0001", \
      ATTRS{product}=="wl-touchtrain bridge", SYMLINK+="wl-touchtrain-bridge"

Install it, then reload the rules and replug the cable:

    sudo udevadm control --reload-rules && sudo udevadm trigger

**ModemManager** **[composed]**. On a desktop Linux that runs ModemManager, it may probe a new
CDC-ACM port by writing to it. That traffic would reach the bridge as a frame, and would not
take the lock (below). For the bench, add `ENV{ID_MM_DEVICE_IGNORE}="1"` to the rule, or stop
ModemManager. The note's rule does not have it, so on the kiosk host this is wl-stack's
decision, as the rest of the device's deployment is (note §1, `:87`).

Who may open the node is "a host deployment decision (wl-stack), not this note's" (note §1,
`:84`). On the bench, put yourself in the group that owns `/dev/ttyACM*` (often `dialout`).

**Check it:**

    lsusb -v -d 1209:0001 | grep -E "idVendor|idProduct|iManufacturer|iProduct|iSerial"
    ls -l /dev/wl-touchtrain-bridge
    .venv/bin/python -m wl_touchtrain.bench hello --hold 3

On macOS there is no udev: the port is `/dev/cu.usbmodem<serial>`, so pass it with `--port`
**[composed]**:

    .venv/bin/python -m wl_touchtrain.bench --port /dev/cu.usbmodem* hello --hold 3

**Pass:**
- `idVendor 0x1209`, `idProduct 0x0001`, `iProduct ... wl-touchtrain bridge`, and a serial
  (`usb.c`; note §1).
- `/dev/wl-touchtrain-bridge` exists and links to a `ttyACM` node.
- `bench` prints `HelloAck proto=1 fw=... board_rev=1`, then `PASS hello`. Note §1: "`proto`
  is the protocol version, **1**", and `board_rev` "is the carrier's revision" (`:92-94`);
  the firmware reports `BOARD_REV = 1` (`wl_touchtrain/bridge/policy.py:48`).
- With the recorder not running yet, the `State` lines show `recorder_ok=0` and the light
  stays `RED_FAST` (note §5, `:429`). That is expected until bench-day step 3.

## 8. The device lock

**Cite.** plan Task 14 Step 1 (`docs/superpowers/plans/2026-12-06-carrier-and-bridge.md:968`):
"It refuses to start if `/dev/wl-touchtrain-bridge` is held by another process." Note §1:
"Only wl-xcon opens the port. This repository's bench client (`wl_touchtrain.bench`) must
never run while wl-xcon does" (`:86-87`).

**What `bench` does.** It opens the port, then takes an advisory lock on it,
`flock(fd, LOCK_EX | LOCK_NB)`, **before** it changes the line settings or reads or writes a
byte (`wl_touchtrain/bench.py`, `open_port`). If the lock is held, it prints `REFUSED to
start: ... is held by another process` and exits with status 3, having sent nothing. It holds
the lock until it exits. `tests/test_bench.py` checks both: the refusal, and the lock held
while it runs.

**What wl-xcon must do to honour it.** Take the same lock on the same device, and hold it for
as long as it has the port open:

- open the port, and before anything else call `flock(fd, LOCK_EX | LOCK_NB)`;
- if that fails, refuse to start, and say that another process (perhaps `bench`) holds the
  bridge;
- with pyserial, `serial.Serial(port, exclusive=True)` should do exactly this. pyserial 3.5's
  `serialposix.py:381-389` takes `fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)` "before
  we modify anything else", and raises `SerialException` if the port is locked
  **[unverified here]**: pyserial is not installed in this repository's environment, so that
  passage was not re-read for this file. Check it in wl-xcon's own environment.

`/dev/wl-touchtrain-bridge` is a symlink, so both processes lock the same `ttyACM` node.

**What it does not do.** The lock is advisory. It keeps out only processes that take it. A
process that opens the port without taking it is not detected: `screen`, `cat`,
`minicom` without its lock, ModemManager, or a wl-xcon that does not take the lock. `bench`
does not claim otherwise. It does not detect another opener in any other way.

## 9. Hand-off

The board is flashed and enumerates. Go on to [`docs/bench-day.md`](../../docs/bench-day.md),
step 1, and write this bring-up's results (step 0's open items, the rails, and the USB
identity, with the serial) at the top of `docs/next-session.md`.
