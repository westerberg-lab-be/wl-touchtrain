# Bench day: the carrier from first power to every bench row

This is one ordered checklist, done by hand at the bench. It takes a carrier that has passed
`hardware/carrier/bringup.md` and runs every bench row the board owns. *(Written 2026-12-07,
plan Task 14 Step 2, at `c22e087`. Updated 2026-12-24 for
protocol 4 and wl-xreward's fast pump: step 13a measures every time of the pump's light and weighs the dose.)*

The sources stay the authority. This file puts their steps in order and gives each step's
command and pass line. It changes none of them. Where a step here and its source differ, the
source is right, and this file is the one to fix. The sources are:

- **the plan's Task 14 rows**, `docs/superpowers/plans/2026-12-06-carrier-and-bridge.md:976-1001`
  ("plan row 1" to "plan row 8"). They are the rows of the design spec's §16 that this board
  owns (`docs/superpowers/specs/2026-12-06-wl-touchtrain-kiosk-design.md:707-717`);
- **the bench rows that were in `firmware/README.md`**, "Bench day (plan Task 14)",
  `:227-334` at `1349bd3` ("README row 1" to "README row 15"). They are **moved here**,
  rationale and all, so that one file holds the procedure. The README now points here and
  maps its old row numbers to the steps below;
- **the design rulings** each step names (R19, R24, R31, R32, R34, R37, R39, R40, R41, R44,
  R47, R49, R54, and protocol 4's R115 to R120). They are recorded in
  [`docs/rulings.md`](rulings.md);
- **the interface note**, [`docs/wl-xcon-interface-note.md`](wl-xcon-interface-note.md), at
  revision 19 (protocol 4), for what `bench` sends and what the bridge answers;
- the requests for bench checks in `hardware/part-selection.md` and `hardware/carrier/review.md`,
  where a step names them;
- **wl-sync at origin/main `72da929`**, for the recorder: `docs/boards.md`, `deploy/README.md`,
  `wl_sync/log.py`, `wl_sync/rp1/pio_capture.py`;
- **wl-xreward's fibre contract**, `docs/fiber-interface-draft.md` at `origin/wl-juicer-build`
  `d0b9144`, for the three links (§2.1 the transmitter, §2.2 the receivers and the cap rule, §4
  fail-safe, §10 and §11 the status line and its reader);
- **wl-xreward at origin/main `199ca6a`**, for the witness decoder and for arming:
  `wl_juicer/witness.py`, `wl_juicer/supervisor.py`, and
  `docs/superpowers/specs/2026-09-12-wl-juicer-design.md`. wl-xreward was called wl-juicer until
  2026-12-24. From its `3baeee8` on, the package is `wl_xreward`: import `wl_xreward.witness`
  there, and `wl_juicer.witness` at the older commits that this page cites.

**The board's jacks are SMA (ruling R76); the juicer's links are fibre (ruling R77).** J12 mass
and J8 barcode each have a cable to a BNC on the back box. In these steps "the mass BNC (J12)" and
the like mean that line: use the box's BNC, or put the SM-BF50+ adapter (SMA male to BNC female) on
the jack itself. With adapters, leave an empty jack between two BNC plugs: they are wider than the
12.6 mm pitch. J6 and J7, the dose and witness jacks, are gone. The links to wl-xreward are three
threaded-ST ports on the board's left edge (R84): **U16** the reward transmitter, **U17** the
witness receiver and **U18** the status receiver, whose USB-C is **J14**. The board calls them REWARD, READY LIGHT and STATUS, and J14 PUMP; **U22**, the stop light's
port, reads STOP and stands alone at the top of that edge. "The dose line" means the
reward LED's gate, **`DOSE_5V`** (Q4's gate, R32's pad), and "the witness" means `WITNESS_IN` (U6
pin 2), the node after U17's DATA and its 680 Ω pull-up (R61). The contract for the links is
wl-xreward's `docs/fiber-interface-draft.md`, read at `origin/wl-juicer-build` `d0b9144`.

**How to read a step.**
- **Cite.** Every step cites its source, either as file:line or as a ruling.
- **Pass.** A pass line in quotation marks is quoted from its source, never paraphrased.
- **Composed.** **[composed]** means *composed, not from a source*: no source gives that
  command or that number, so it was written from the code and the tools that exist. The form
  is wl-sync's (`wl-sync/docs/bench-day.md:18-20`).
- **Where.**
  - **The host:** the PC with the carrier's USB-C cable (J2). `bench` runs here, from a
    checkout of this repository: `.venv/bin/python -m wl_xarcade.bench ...`, written
    `bench ...` below.
  - **The recorder:** the CM5 on the CM5 IO Board under the carrier (ruling R65; a Pi 5 until
    R65). wl-sync runs here.
  - **The scope:** a 4-channel oscilloscope, a logic analyser and a DMM, on the carrier.

**What `bench dose K` does.** It asks for one reward of K doses, numbered one above the last the bridge
knows of, waits for the reward's result and prints it. It passes only if every dose was confirmed by the pump's light.
Before it asks, it waits up to **1.5 s** for `State.juicer_ready`: the light on for more than 200 ms, no reward
running, no anomaly (note §4). More than 275 doses in 60 s are refused.

**After an anomaly** (`WARN witness_anomaly=1`, a dose missing with the light on) the bridge refuses every reward,
also after `bench` is started again. Read the pump's totals on its status line first, write down what they say, then
`bench clear N` with the reward's number (note §4).

**The fast pump's present figures are wl-xreward's calculation** (`wl_xarcade/bridge/witness.py` and `policy.py` hold ours). Part C needs that
pump: with wl-xreward's present box the doses take 0.3 s and more, and every reward ends as `WENT_DARK`.

**The recorder's name.** The command today is **`wl-sync record --board kiosk`**. wl-sync's
`kiosk` board profile is merged on wl-sync's origin/main at `72da929` (`wl_sync/pins.py:213-221`;
`docs/boards.md:82-84`). The design spec and the plan call the recorder **wl-xsync**. That is
a rename still to come, so this file writes the command that runs today.

**Naming the recorder's lines.** Every edge is named from its own segment header's
`gpio_map`, as wl-sync requires: "A reader names an edge from its own segment's
`header.gpio_map`, never from `wl_sync.pins.GPIO_MAP`" (`docs/boards.md:76-77`). On the kiosk
those names are:

| Name | Pi GPIO | Header pin | Carrier net |
|---|---|---|---|
| `barcode_out` | 17 | 11 | `BARCODE` |
| `pd1_comp` | 20 | 38 | `PD_COMP` |
| `rwd_cmd` | 22 | 15 | `RWD_CMD` |
| `rwd_dlvr` | 23 | 16 | `WITNESS` |
| `lick` | 24 | 18 | `LICK` |
| `scale_drdy` | 25 | 22 | `ADC_DRDY` |
| `cam_frame_beh` | 27 | 13 | `CAM_FRAME` |

The names come from `wl_sync/pins.py:213-221`. The header pins and nets come from the carrier
netlist (`hardware/carrier/carrier.net`, J1), and the pin numbering from part-selection §14.2.
The code bus is GPIO0-15 (`evt_d0`-`evt_d15`), and the strobe is GPIO16, header pin 36.

**Not on this day.** The spec's §16 also has rows for direct display timing, touch latency,
the clock map and the identity gate (`spec:709-712`, `:717`). They test the host and wl-xcon,
not this board, so the plan does not give them to Task 14.

**Where results go.** Each result goes into `docs/next-session.md`, in its step's row, with
the date and the measured values. Do not edit the pass lines here to match a result.

## The order, and what it needs

| Part | Steps | wl-xreward | Board rework |
|---|---|---|---|
| A. Before the day, and the recorder | 1-3 | no | no |
| B. The board alone: power, the fibre rail, USB, codes, scales, light, reset | 4-11 (4a, 4b) | no | no |
| C. With wl-xreward: witness, status port, dose, heartbeat loss, boot safety | 12-15 (12a-12c) | **armed** (12a: only a fibre cord to pull) | no |
| D. The front module and the camera | 16-17 | no | no |
| E. The recorder's boot, and its heat | 18, 18a | no | no |
| F. The negative controls that rework the board | 19-21 | **disconnected** | resistors R30 and R61 lifted, then refitted |
| G. Afterwards | 22 | — | — |

**Part C needs a wl-xreward box that exists and arms. Today there is none.** wl-xreward's
manifest at `199ca6a` says "No PCB layout yet, nothing ordered, nothing built" (wl-xreward
`wl.yaml`, `status.phase`). Its battery threshold has no value either, and until it has one
"the battery is NOT ok" (wl-xreward `wl_juicer/supervisor.py:116-121`), so a box built from
today's policy would never arm. Steps 12-15 wait for both. Step 10 runs the scope-only part of
boot safety meanwhile.

---

## A. Before the day, and the recorder

### 1. Bring, and what must be true first

- **The carrier has passed `hardware/carrier/bringup.md`** through its last step (USB
  enumeration). Its flashing step leaves a Release build on the board.
- **Two firmware builds,** made as `firmware/README.md` "Build" says: the Release UF2, and a
  Debug build in `firmware/target/build-debug`. The Debug build keeps `tt_tick_max_us`
  (step 7).
- **A debug probe on J3** for reading the bench counters over SWD (`firmware/README.md`
  "Counters for the bench"). J3 is pin 1 `SWCLK`, pin 2 `GND` and pin 3 `SWDIO`
  (`hardware/gen/gen_carrier_pi_mcu.py:224`). The commands **[composed]**, for a CMSIS-DAP
  probe:

      openocd -f interface/cmsis-dap.cfg -f target/rp2350.cfg -c "adapter speed 5000"
      arm-none-eabi-gdb firmware/target/build/xarcade_bridge.elf \
          -ex "target extended-remote :3333" -ex "print tt_code_refusals"

  A halted core stops the tick, and then `bench` sees silence, which is a fault. So read the
  counters after a run, with `bench` stopped **[composed]**.
- **The recorder,** with wl-sync installed at origin/main `72da929` or later as
  `deploy/README.md` "Installing wl-sync and its hardware backend" says (wl-sync
  `deploy/README.md:618`), and configured as in step 2.
- **The instruments:** a 4-channel scope, a logic analyser (step 18), a DMM, a bench supply
  that goes to 0.1 V for the mass input (step 8), a 12 V supply for J4, and a balance for step 13a.
- **The front module and the camera** for Part D: the lick module on its M12 cable, the
  photodiode on its shielded cable, and the face camera on J11.
- **wl-xreward, built, calibrated and able to arm,** for Part C (above), and **the fibre cords**
  (50/125 µm multimode, ST-ST; the length is assumed to be 3 m until the owner fixes it).
- **The dust caps, checked on arrival.** The ports' caps are DSTCP-ST (L-com). The contract
  wants the receivers' caps opaque, "metal or black, **never clear**" (§2.2): the guaranteed dark
  is below 0.1 µW and room light into an open port exceeds it. Look at each cap against a lamp.
  **Pass:** black or metal, and no light through it. A clear or translucent DSTCP-ST fails;
  FOC-STMSC (metal) is the fallback (procurement-check §7). Put a cap on U17 and U18 whenever a
  fibre is not in them (step 12a's rule).

### 2. The recorder's configuration

**Cite.** README "Recorder configuration (CM5 on the CM5 IO Board)"
(`firmware/README.md:215-236`), rulings R47, R54 and R65.

Before the carrier goes on, look at the IO Board: J6 (the IO Board's own, between its J8 and the
carrier's row of SMA jacks) shows four bare pins, and BT1 holds a CR2032 (`:233`, `:235`). Then, on the recorder,
set up as `deploy/recorder/README.md` says: **`deploy/recorder/check.sh` has to end with "Ready."** It covers every pass line below but J6 and BT1. By hand:

    grep -E "^(force_eeprom_read|dtparam=i2c_arm|dtparam=i2c_vc|gpio=16|gpio=23|camera_auto_detect|display_auto_detect)" /boot/firmware/config.txt
    sudo rpi-eeprom-update
    rpi-eeprom-config | grep BOOT_ORDER
    findmnt -n -o SOURCE /
    pinctrl get 16
    pinctrl get 23

The `findmnt` line is wl-sync's own check (wl-sync `deploy/README.md:572`); the
`rpi-eeprom-config` line is **[composed]**.

**Pass:**
- `force_eeprom_read=0`, and no `i2c_arm` or `i2c_vc` line turning a bus on
  (`firmware/README.md:229`, `:231`).
- `camera_auto_detect=0` and `display_auto_detect=0`, and no `=1` line for either (`:234`).
- J6 open, BT1 fitted (`:233`, `:235`).
- The bootloader is dated "**2025-08-20 or later**" (`:230`).
- `BOOT_ORDER=0xf2461`, and `/` is `/dev/nvme0n1p2` (`:236`).
- "`pinctrl get 16` must report `ip`, `pd` and `lo` with the MCU idle" (`:232`, R54).
- `pinctrl get 23` reports `ip` and `pn` (R127): with a pull-down there, a witness buffer that came
  loose would read as "armed and idle".

**A fail** is a configuration change, not a board fault. Fix `config.txt` and reboot before
anything else: with I²C on, a kernel driver owns two code lines (`:231`). A fitted J6 jumper
is taken off with the carrier lifted.

### 3. Start the recorder, and check its map

**Cite.** wl-sync `docs/boards.md:52-56` (the kiosk check) and `:82-84` (the command); wl-sync
`deploy/README.md:679-680` (the GPIO chip).

On the recorder, in its own terminal, kept running for the day:

    gpiodetect
    wl-sync record --out /tmp/wl-bench/kiosk --board kiosk 2>&1 | tee /tmp/wl-bench/kiosk.err

`--out /tmp/wl-bench/kiosk` is a bench directory **[composed]**: give the bench recorder its own
`--out`, as wl-sync's own bench day does (wl-sync `deploy/README.md:34`).

**The segment summary.** Steps 6 to 17 read the segment with wl-sync's own reader
(`wl_sync/log.py:729`, `read_log`, used the same way at wl-sync `docs/bench-day.md:265`).
Save this once on the recorder as `/tmp/wl-bench/segsum.py` **[composed]**. It names every
edge from the segment's own `gpio_map`:

    import collections, pathlib, sys
    from wl_sync.log import CodeWord, Edge, read_log
    root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/wl-bench/kiosk")
    seg = max(root.rglob("seg-*.log"), key=lambda p: p.stat().st_mtime)
    header, records = read_log(seg)
    name = {gpio: n for n, gpio in header.gpio_map.items()}
    print(seg)
    print("gpio_map", header.gpio_map)
    edges = collections.Counter((name.get(r.gpio, f"GPIO{r.gpio}"), r.level)
                                for r in records if isinstance(r, Edge))
    for (line, level), n in sorted(edges.items()):
        print(f"{line:14s} {'rising' if level else 'falling':8s} {n}")
    words = collections.Counter(r.word for r in records if isinstance(r, CodeWord))
    print("code words:", sum(words.values()), dict(words.most_common(8)))

Run it with the venv wl-sync is installed in: `<wl-sync venv>/bin/python /tmp/wl-bench/segsum.py`.
It reads an `Edge`'s `level` as the level after the edge **[composed]**. A segment covers a
stretch of time, so to count one run's edges, start a run, note the time, and read the
segment that holds it. When a count matters, stop the recorder, read the segment, then start
it again.

**Pass:**
- `gpiodetect` lists "`gpiochip0 [pinctrl-rp1] (54 lines)`, which is `--gpiochip`'s
  default" (wl-sync `deploy/README.md:679-680`).
- The summary's `gpio_map` has `lick` on 24 and `scale_drdy` on 25 (wl-sync
  `docs/boards.md:29-37`).
- **The kiosk check.** "With the kiosk idle and nothing driving the carrier, record a minute
  and count the edges on 21 and 26: `grep -cE '^E,[0-9]+,(21|26),' <segment>`. It should be
  zero" (wl-sync `docs/boards.md:52-56`).

---

## B. The board alone: power, USB, codes, scales, light, reset

wl-xreward stays disconnected through Part B. The recorder keeps running.

### 4. Power-on: rails, the light, the dose line

**Cite.** Plan row 1 (`plan:976`); review.md O2 (`hardware/carrier/review.md:220-230`);
part-selection §14.4 (`hardware/part-selection.md:937-940`).

Scope `+5V` (U3 pin 1), the carrier's `+3V3` (U3 pin 5) and the module's own 3.3 V (U1 pad B4)
on three channels, triggered on `+5V` rising. Put the fourth channel on the dose line, `DOSE_5V` (Q4's gate). Power
the Pi, so the carrier comes up with it. Then, on the host:

    bench hello --hold 5

**Pass:**
- "rails are in range, the light shows amber idle, and the dose BNC is LOW" (plan:976); the dose
  line now being the reward LED's gate, `DOSE_5V` stays LOW (and step 4b's LED current stays 0).
  "In range" is **[composed]** from the sources' figures: `+5V` at least 4.5 V (step 13 needs
  that much at the dose buffer); the two 3.3 V rails within about ±1.5 % of 3.3 V, "so the
  two differ by at most about 0.1 V" (review.md O2, `:222-223`).
- The rails at power-up: review.md O2 asks for this capture ("scope both rails at power-up",
  `:230`) and gives no pass line. Record the two ramps and the largest difference between
  them during the ramp.
- `bench` prints `light=AMBER_IDLE` once it has sent heartbeats and the recorder's barcode
  has been seen (note §5, the light's table). Before the first
  heartbeat, the light is red: "the host has never been heard, and the light is `RED_FAST`"
  (note §5).
- `DOSE_5V` stays LOW through the power-up and after.

### 4a. `+5V_FIB` and its regulator, with the reward LED lit (R82)

**Cite.** Ruling R82; `hardware/part-selection.md` §17.2 and §17.6; wl-xreward's contract §2.1
(the transmitter's 60 mA at the far end's own rail corners).

Without a juicer and without a fibre in U16. Scope `+5V_FIB` (U15 pin 6, at its 10 µF output
capacitor). Before clipping, **release U4**: the bridge idle, the session closed, no `bench dose` running,
and `DOSE_OE` (U4 pin 1) **LOW on the scope**. Only then light the reward LED **continuously** with a
clip lead from `+5V` to `DOSE_5V` (Q4's gate, R32's pad), which U4's output would otherwise fight
**[composed]**. **Take the clip lead off before any command is sent to the bridge.** A lit LED is the heaviest load `+5V_FIB` has: about 65 to 84 mA
(§17.2) plus the two receivers' 10 mA each. Use J4's 12 V supply at 12 V. Read the DMM on
`+5V_FIB`, and put a thermocouple on U15's body **[composed]**. After 10 min lit:

**Pass:**
- `+5V_FIB` is **4.90 to 5.10 V**, lit and during the first second after the lead goes on.
  (The design says 5.0 V ±1.5 %, 4.925 to 5.075 V, R82; the pass line is wider by the meter.)
- The LED current, the scope across R60 (43 Ω, two probes and A minus B, or a differential
  probe), is **about 65 to 84 mA, 2.8 to 3.6 V** across it **[composed]**.
- The regulator's case, after 10 min: record the rise over ambient. R82's whole-path bound is
  58 °C over ambient (0.80 W at 12.6 V and 104.4 mA, 72.8 °C/W), so the case at 12 V must read
  **no more than 58 °C over ambient** **[composed]**: the case is cooler than the junction.

Remove the lead. The LED goes dark, and `+5V_FIB` returns within the same limits.

### 4b. The reward LED stays dark through every power state (R81)

**Cite.** Wl-juicer's contract §4 ("the LED must stay dark through the kiosk's own power-up and
power-down"); ruling R81; the design's §2.1.

A lit LED is the reward command, one dose. The gate pull-down R32 (4.7 kΩ, R126) and the dose buffer's
released output hold it dark. Scope the current as in step 4a: the voltage across R60, 43 Ω,
single-shot on any rise, normal mode **[composed]**. Run each of these and watch for any
voltage:

1. power-up of the board, and power-down of it (12 V on and off, five times each);
2. an MCU reset: SW2 (RUN) held low and released, 10 times;
3. an unflashed MCU: hold SW1 (BOOTSEL) while the carrier powers up, so the RP2350 is in its boot
   loader with no firmware, and leave it there for a minute;
4. **12 V present with the CM5 off:** J4 on, the recorder's 5 V off. `+5V_FIB` is up and `+5V` is
   down, so the buffer has no supply.

**Pass:** the current in R60 stays **0**, with no voltage across it above the scope's noise (10 mV
at most, 0.23 mA) **[composed]**, in all four. Any pulse is a dose on the juicer's input: it is
a fail, and the case of the trace says which gate-drive condition caused it.

### 5. USB

**Cite.** README row 4 (moved here; `firmware/README.md:239-248` at `1349bd3`), ruling R34;
the interface note's 20 ms answer deadline (note §3).

> 4. **USB.** `lsusb` shows `1209:0001` and the product string; the serial is the chip ID; the
>    udev rule makes `/dev/wl-xarcade-bridge`. Then the host round-trip script for the note's
>    20 ms answer deadline.
>    - **D+ with the host off (R34).** Power the carrier with the host PC off, or its USB cable
>      unplugged at the host end. Pass: D+ measures at or near 0 V, not pulled up to 3.3 V, and
>      `VBUS_SENSE` reads LOW.
>    - Then power the host. Pass: `VBUS_SENSE` is 2.6–3.1 V, D+ rises at least 10 ms later, and
>      the device enumerates.
>    - Then power the host off. Pass: D+ is released within ~10 ms, and
>      `tt_usb_vbus_changes` has counted both changes.

On the host (Linux):

    lsusb -v -d 1209:0001 | grep -E "idVendor|idProduct|iProduct|iSerial"
    ls -l /dev/wl-xarcade-bridge
    bench hello --hold 60

The udev rule is in `hardware/carrier/bringup.md` step 7. **The round-trip script is `bench`:**
every command ends with `answers: N, round trip min ... ms, median ... ms, max ... ms, over 20 ms: K`,
timed from just before each frame's `write()` to the answer's arrival. `hello --hold 60`
gives about 240 heartbeat answers.

**Pass:**
- `1209:0001`, product `wl-xarcade bridge`, a serial, and the link present (README row 4).
- **[composed]** `over 20 ms: 0`. The note's guarantee is that the answer "arrives within
  **20 ms**, measured from the host's `write()` of the frame" (note §3). Record
  the median and the maximum: they are the first measurement of the USB path the note calls
  unmeasured.

**D+ and VBUS (ruling R34).** The three passes are README row 4's sub-items, quoted above:
D+ at or near 0 V with the host off and `VBUS_SENSE` LOW; `VBUS_SENSE` 2.6–3.1 V and D+ up at
least 10 ms later at host power-up; D+ released within ~10 ms at power-down, with both changes
counted in `tt_usb_vbus_changes`. Why: the bridge is self-powered, so "USB 2.0 §7.1.5.1
forbids pulling D+ up while the host does not power VBUS" (`firmware/README.md:105-106`).

### 6. Codes

**Cite.** Plan row 3, first half (`plan:981-982`); README row 5 (`firmware/README.md:249` at
`1349bd3`).

Moved from `firmware/README.md`, unchanged:

> 5. **Codes.** The plan's code row (wl-xsync capture, flood test); `tt_code_refusals` stays 0.

    bench code 0x0000 0xFFFF 0xA5A5 0x8001

Then run the segment summary (step 3).

**Pass:**
- "`bench code` 0x0000, 0xFFFF, 0xA5A5 and 0x8001 are each captured by `wl-xsync record`
  with the right value" (plan:981-982). In the segment, the code words are written in
  decimal (`W,<tick>,<word>`, wl-sync `wl_sync/log.py:655`): **0, 65535, 42405 and 32769**,
  once each.
- "`tt_code_refusals` stays 0" (README row 5). Read it over SWD after the run.

### 7. The flood, and the tick's duration

**Cite.** Plan row 3, second half (`plan:982-983`), which is spec §16's event-code row
(`spec:711`); README row 1 (`firmware/README.md:232-233` at `1349bd3`).

> 1. **Tick duration.** Debug build; run 10 min with a session open, the scale streaming and the
>    code flood test; read `tt_tick_max_us`. Pass: well under 100 µs. It is not measured yet.

Flash the Debug build (bringup.md step 6). One `bench` process holds the port, so the flood
and the open session run as one command. `--session` opens and arms a session, sends the
codes inside it, and checks the session's scale stream as `scale-dump` does:

    bench code 0xA5A5 0x5A5A 0x0001 0x8000 --repeat 60000 --session

That is 240 000 codes. At one Ack per code it takes several minutes. Make it at least 10 min
by raising `--repeat` once you know the rate **[composed]**. Meanwhile, on the host, run the
display and face-ID load the spec names (spec:711) (below). Afterwards, run the segment
summary, and on the recorder:

    grep -c "full when drained" /tmp/wl-bench/kiosk.err

**Pass:**
- "flood test: every code captured under display + face-ID load" (spec:711). In the summary,
  `code words:` counts exactly what `bench` reports as strobed and Acked, with each of the
  four values 60 000 times.
- `grep -c` prints 0. wl-sync's line is "the PIO RX FIFO was full when drained: event codes
  may have been lost" (wl-sync `wl_sync/rp1/pio_capture.py:502-505`). The spec quotes it as
  "RX FIFO was full".
- `bench` ends with `PASS code: ... inside a session; N samples, index 0..N-1 with no gap`.
- "`tt_tick_max_us` ... Pass: well under 100 µs" (README row 1).

**The display and face-ID load is not built yet.** It is wl-xcon's kiosk software (spec
§6.5). Until it exists, load the host with something that stands in for it, and write down
what was used: two full-screen video players and a CPU load, for example **[composed]**. The
row's pass needs the real load and must be run again when the real load exists.

**Negative control.** The spec's: "deliberately starved drain logs 'RX FIFO was full'"
(spec:711). The way to starve it **[composed]**: during a flood, stop the recorder process for
2 s and let it go on again:

    kill -STOP $(pgrep -f "wl-sync record"); sleep 2; kill -CONT $(pgrep -f "wl-sync record")

**Pass of the control:** `grep -c "full when drained" /tmp/wl-bench/kiosk.err` is at least 1,
and the summary's count of code words is less than what `bench` reports. If the count still
matches, the drain was not starved, and the flood proves nothing. Raise the stop time or the
code rate.

### 7a. The send delay (for wl-xsavefile's clock fit)

*(Added 2026-12-23.)* Offline, wl-xsavefile fits the PC's clock to the recorder's from each code's send time and its strobe.
Jitter averages out of that fit; a constant delay does not, and moves every touch alike. Every strobe lies between the
send and its `Ack`'s arrival, so the round trip bounds the delay. On the kiosk's own PC, display running:

    bench code 0xA5A5 0x5A5A --repeat 500

**Record** the round-trip line the client prints at the end. No pass line: the delay from send to strobe is taken as half
the smallest round trip, give or take that half.

**Repeat it with wl-xcon as the sender** once it drives the bridge, since its own path is the one that counts. For each code
record the time before the emit, the `Ack`'s arrival, and wl-xcon's `mono`. `mono` is read after the emit returns, so the
strobe may come before it, and the correction may then have the other sign. Keep every value, not only the summary: the fit
needs the spread.

### 8. Scales

**Cite.** Plan row 6 (`plan:989-994`); README row 7 (`firmware/README.md:252-276` at
`1349bd3`), rulings R31 and R32; the interface note §7.

Moved from `firmware/README.md`, unchanged:

> 7. **Scale ADCs.**
>    - `tt_adc_clock_readback` reads `0x031E` after an open.
>    - `tt_adc_crc_errors` stays 0 over 10 min at the ADS131M02's 9.375 MHz SCLK (ruling R31:
>      ≥ 30 % margin on every term of §6.6/6.7, assuming a MISO path ≤ 10 ns; the arithmetic is
>      at `M02_SPI_HZ` in `target/adc.c`). If it counts, the path assumption is wrong: measure it.
>    - The GPIO interrupt fires on `ADC_DRDY` while the pin's function is PWM (the edge counter).
>      If no `Scale` arrives, this is the first thing to check.
>    - `ADC_DRDY` edge count = `Scale` count over 10 min (the plan's row); `tt_adc_double_reads`
>      and `tt_drdy_multi` stay 0.
>    - Scope `ADC_DRDY` and `ADC_SYNC_RST_N` through MCU reset, boot, open and close, and
>      close-then-open on consecutive ticks (R32).
>      - Pass: no falling edge between an open and the run's first conversion.
>      - Pass: at most two falling edges after a close, all within 1 ms of `ADC_SYNC_RST_N`
>        falling.
>      - Pass: `tt_adc_drdy_low_at_start` stays 0. This checks that DRDY is high, and stays
>        high, from the release through standby until the wake-up. The datasheet does not say.
>      - Pass: `tt_adc_uncounted` ≤ 2 per close.
>    - ch1 starts about 50 ms after the open (`PLAT_ADC_START_WAIT_US`, R123).
>    - **The ch1 divider ratio, per board.** Apply a known voltage (about 4 V) at the mass BNC and
>      read ch1. The ratio is about 4.98 (`design.ch1_divider_ratio_nominal`; it depends on the
>      ADS131M02's input impedance, which is not guaranteed). Record the measured ratio for the
>      board; the host divides by it.

`ch0` is 0 in every sample and its clip flag is clear: board revision 2 has no load cell's converter (R123). Put a bench supply on the mass BNC (J12). Then:

    bench scale-dump --seconds 600 --out /tmp/scale-600.csv

Then run the segment summary for the `scale_drdy` count.

**Pass:**
- "`ADC_DRDY` edge count = `Scale` count over 10 min" (plan:990). `bench` prints the `Scale`
  count, `N samples, index 0..N-1`. The edge count is the segment's `scale_drdy falling`.
  A close may add strays: "at most two per close (or MCU reset), all within 1 ms after the
  bridge acts on it" (note §7). So the falling-edge count is N, N + 1 or N + 2.
- `bench` ends `PASS scale-dump: N samples, index 0..N-1 with no gap`. Any index gap ends it
  with `FAULT UNALIGNABLE`, which is note §7's rule: "A skipped `index` ... marks the run
  **unalignable**".
- "the mass-module input reads the band table's 0 g at +0.1 V from a bench supply"
  (plan:992). ch1 code × 1.2 / 2^23 × r is the module voltage (note §7). At
  +0.1 V it is in the band "+0.1 V | valid, zero delivered".
- Every pass of README row 7, quoted above: the SWD counters (`tt_adc_clock_readback`
  `0x031E`; `tt_adc_crc_errors`, `tt_adc_double_reads`, `tt_drdy_multi` and
  `tt_adc_drdy_low_at_start` 0; `tt_adc_uncounted` ≤ 2 per close), ch1 starting about 50 ms
  after the open, and the ch1 divider ratio, recorded against the
  board's serial (note §7).
- **R32's close-then-open on consecutive ticks.** `bench` waits for each Ack, and its opens
  wait 50 ms after their close, so it never does this. To put a close and an open on
  consecutive ticks, write both frames before reading either answer, with `bench`'s own
  `Link` **[composed]**:

      .venv/bin/python -c "import sys; from wl_xarcade.bench import *
      with Link.open(DEFAULT_PORT, sys.stdout) as l:
          try:
              l.hello(); l.start_heartbeats()
              l.request(Session(False)); l.request(Session(True)); l.pump(1.0)
              a = l.send(Session(False)); b = l.send(Session(True))
              l.wait_answer(a); l.wait_answer(b); l.pump(1.0)
          finally:
              l.abandon_outstanding(); l.request(Session(False)); l.report()"

  The `finally` closes the session whatever ends the snippet, Ctrl-C included, as `bench`
  itself does. The MCU takes one frame per tick (`firmware/README.md:119-120`), so the two land on
  consecutive ticks. Scope `ADC_DRDY` and `ADC_SYNC_RST_N` through it, and through an MCU reset
  (SW2) and a boot, for README row 7's four R32 passes.
- **The noise.** part-selection §4 says of its noise figures: "Low-frequency (1/f) noise
  would make it optimistic. The bench (plan Task 14) measures it"
  (`hardware/part-selection.md:58-60`). From the 600 s CSV, record the standard deviation of
  ch1 with nothing changing **[composed]**.

The negative control (a dropped edge) is step 21: it needs the stack opened.

### 9. Light

**Cite.** Plan row 7 (`plan:995-998`); spec §16's status-light row (`spec:717`); README row 9
(`firmware/README.md:279` at `1349bd3`); the note's light rule (§5);
part-selection §14.4 (`:937-940`).

Moved from `firmware/README.md`, unchanged:

> 9. **Light.** Each pattern's timing by eye or scope; dark when the MCU is held in reset.

**A stand-in for the armed juicer.** With wl-xreward disconnected, the witness reads HIGH,
because the carrier's side reads a dark or missing fibre as a fault (3.07 V or more,
`hardware/part-selection.md` §17.3). With a session open, that turns the light red after
500 ms (note §5). So for this step, light U17 continuously, which is what an armed, idle juicer does
is "armed, idle", contract §3): a spare HFBR-1414TZ on 5 V through 43 Ω, with a fibre cord to
U17 **[composed]**. Then:

    bench open

It opens, arms and holds until Ctrl-C, printing every `State` change. While it holds with the
light green, do each of these, then undo it and let the light go green again. Watch the light
and `bench`'s `State` lines:

| Fault | Do | Its timeout (note §5) |
|---|---|---|
| Recorder silent | stop `wl-sync record` | no `barcode_out` edge "within **2.5 s**" |
| Witness fault | unlight the stand-in, then cap U17 | dark for **500 ms**, "**only while a session is open**" |
| Host silent | `kill -KILL $(pgrep -f wl_xarcade.bench)` | "**≥ 1 s** since the last one" |

**Pass:**
- "each fault gives red within its timeout" (plan:996), with the timeouts above.
- README row 8's second half: "`BARCODE` edges keep `recorder_ok` true". `bench` shows
  `recorder_ok=1` while the recorder runs, and `recorder_ok=0` within 2.5 s of stopping it.
- "powering off gives dark" (plan:997). Power the Pi off.
- "killing `bench` while green → red within 1 s" (plan:998). Use `kill -KILL`: Ctrl-C and
  `kill -TERM` make `bench` close the session first, which is a clean exit, not a crash
  **[composed]**. The killed `bench` sent no close, but the closing port ends the session at once (R112): the light goes
  amber, and red 1 s after the last heartbeat. **Start `bench open` again** before the next fault in the table, or
  before step 10.
- README row 9: "Each pattern's timing by eye or scope; dark when the MCU is held in reset."
  Hold SW2 (RUN) for the second part. The timings are the firmware's:
  "`GREEN_SLOW`: green 1 s on, 1 s off. `AMBER_IDLE`: amber, dark for 100 ms every 2 s.
  `RED_FAST`: red 125 ms on, 125 ms off" (`firmware/README.md:170-172`).
- part-selection §14.4: "whether 11.2 V lights it fully is **UNVERIFIED** (a bench row)"
  (`:940`). Measure the voltage at J5 pin 1 with the light on, and check that each tier is
  fully lit at it **[composed]**.

### 10. Reset safety, with a scope and no wl-xreward

**Cite.** README row 2 (`firmware/README.md:234-236` at `1349bd3`); plan row 2's boot cycles
(`plan:977-978`); the plan's failure mode 4 (`plan:103-105`).

> 2. **Reset safety.** Scope `DOSE_MCU`, `DOSE_OE` and the dose BNC through power-on, the RUN
>    button and a watchdog reset (a Debug build that stops feeding it): no edge on the BNC. Part of
>    the plan's boot-safety row (100 cycles each).

Scope `DOSE_MCU` (U4 pin 2), `DOSE_OE` (U4 pin 1) and the dose line `DOSE_5V` (Q4's gate; the
BNC of README row 2 is gone, R77). Trigger on any edge of it, in normal mode, so a single edge is held on screen. Then do the plan's cycles
**[composed: the count is the plan row's, the scope in place of wl-xreward is this step's]**:

- 100 power cycles of the Pi;
- 100 presses of SW2 (RUN);
- 100 unplug-and-replug cycles of the host's USB cable.

Meanwhile the recorder records `rwd_cmd`, the dose line after the buffer (note §4),
for the MCU and USB cycles. While the Pi is off, the recorder is off too.

**Pass:**
- "no edge on the BNC" (README row 2), through all 300 cycles, read now as no edge on `DOSE_5V`
  and no voltage across R60 (step 4b).
- In the segment, `rwd_cmd rising` is 0 for the MCU and USB cycles **[composed]**.
- The watchdog reset is step 11's.

This is not plan row 2's pass, which counts witnessed doses with wl-xreward armed (step 15).
It shows the line stays LOW without the juicer's input load. It runs now because step 15
cannot.

### 11. Watchdog

**Cite.** README row 3 (`firmware/README.md:237-238` at `1349bd3`).

> 3. **Watchdog.** A hung main loop and a stopped tick each reset the MCU within 50 ms (needs a
>    fault-injection build; none is committed).

*(Written 2026-12-26; until then no such build existed.)* Three builds stop a part of the program at the first dose pulse after a start, with the
line HIGH: the main loop (`loop`), the tick that never returns (`tick_hangs`), and the tick that isn't called again (`tick_stops`). In the last
one only the check for a new tick can notice. For each `H` of the three **[composed]**:

    cmake -S firmware/target -B firmware/target/build-$H -G Ninja -DPICO_BOARD=pimoroni_pga2350 -DTT_HANG=$H
    cmake --build firmware/target/build-$H

1. **wl-xreward disconnected,** the stand-in of step 9 lit on U17. Flash `xarcade_bridge_HANGS_$H.uf2`. `bench hello` shows `fw=0` and a `boot` number.
2. Scope `DOSE_MCU` (U4 pin 2), `DOSE_OE` (U4 pin 1) and `DOSE_5V`. Trigger once on the rise of `DOSE_MCU`.
3. `bench dose 1`. The board restarts, so `bench` loses the port and ends with an error.
4. `bench hello` again. Do steps 2 to 4 ten times.

**Pass,** each time:
- `DOSE_OE` and `DOSE_5V` are LOW at most **51 ms** after the rise (the watchdog's 50 ms, and 1 ms for reading the scope), and no
  second edge follows. With `loop`, `DOSE_MCU` falls after its usual 10 ms, and `DOSE_OE` at the restart. With the other two, the restart is what ends the pulse.
- `boot` is another number than before.

**Then flash the normal build again,** and see `fw=1` (or the number of that day), before anything else is done with the board. The builds that hang restart
at every dose.

---

## C. With wl-xreward: witness, dose, heartbeat loss, boot safety

**One reward at a time.** `bench` waits for each reward's result, so the next command can follow at once. After a
missing dose the pump is dark for about 5 s and then gets ready again by itself. After the second, third and fourth it takes 10, 20 and 40 s,
and from the fifth on 60 s, until 100 doses in a row were confirmed or somebody holds CLEAR (wl-xreward `docs/fast-interface.md` §5, at
8f733bb). Its missing doses never come later.

**Arming and the decoder below are the present box's.** wl-xreward replaces both with the fast pump. Read its own documents
again before this part. Its decoder for the fast pump does not exist yet; wl-xreward plans to deliver it with the fast firmware, before the bench day.

**Arming wl-xreward, from its own documents.** It "powers up in FAULT and stays there until it
is explicitly armed — witness HIGH, `ARM` de-asserted, no dose possible. Arming requires the
supervisor to have seen a liquid line, a reservoir above the float switch, a valid dose preset
(§4.2) and a healthy battery" (wl-xreward design spec §6.2.1,
`docs/superpowers/specs/2026-09-12-wl-juicer-design.md:1587-1590`). The policy is
`should_arm` (`wl_juicer/supervisor.py:85-90`): not priming or purging, the battery OK, the
reservoir above the float switch, a legal DIP preset (1-4 whole revolutions), and liquid in
the line or the air sensor's bypass link fitted. On arming, the box sends its configuration
announcement, and then "the line then settles LOW = armed" (design spec §2.2.1, `:331-334`).
**So the check that it is armed is the witness reading LOW.** Prime the line, fill the
reservoir, set the DIP preset, and fit a charged battery.

**Decoding the witness, from wl-xreward's own decoder.** The decoder is
`wl_juicer/witness.py` in wl-xreward (it is not in this repository). It has
`decode(transitions, config, record_end_ms)` (`witness.py:483-486` at `199ca6a`), with
`Transition(t_ms, level)` (`:138-141`), "the level the line takes AT t_ms", and a
`JuicerConfig(revolutions_per_dose, revolution_period_ms, ul_per_dose, air_sensor_fitted,
float_switch_fitted)` (`:106-111`) from the box's calibration. Its doses are the `Dose`
events (`:144`). It expects "the recording ... to begin with the line LOW (armed, idle)", so
start the recorder before the juicer arms. The call, on a machine with wl-sync and wl-xreward
installed in one venv **[composed]**:

    import pathlib, sys
    from wl_sync.log import Edge, read_log
    from wl_juicer.witness import Dose, JuicerConfig, Transition, decode
    header, records = read_log(pathlib.Path(sys.argv[1]))
    gpio = header.gpio_map["rwd_dlvr"]
    edges = [r for r in records if isinstance(r, Edge) and r.gpio == gpio]
    tr = [Transition(r.tick_us / 1000, r.level) for r in edges]
    config = JuicerConfig(revolutions_per_dose=1, revolution_period_ms=200.0, ul_per_dose=50.0,
                          air_sensor_fitted=True, float_switch_fitted=True)  # the box's own
    events = decode(tr, config, record_end_ms=tr[-1].t_ms + 2000)
    print(sum(isinstance(e, Dose) for e in events), "Doses")
    for e in events:
        print(e)

The `config` values above are placeholders: use the box's calibration and its announcement,
which `decode` also reports as a `ConfigAnnouncement`. `rwd_dlvr` carries the juicer's level
unchanged only if step 12's polarity check passes.

### 12. Witness levels and polarity, per board

**Cite.** README row 11 (`firmware/README.md:286-292` at `1349bd3`), ruling R39; README row 8,
first half (`:277-278`).

Moved from `firmware/README.md`, unchanged but for one phrase in row 11, re-timed by ruling
R71 (it said "decided at plan Task 13"; the fallback is named in `hardware/part-selection.md`
§15.4):

> 8. **Inputs.** `WITNESS` reads HIGH when wl-xreward's witness line is HIGH (polarity through the
>    buffer); `BARCODE` edges keep `recorder_ok` true.

> 11. **Witness levels at our pin, per board, at commissioning (ruling R39).** With wl-xreward
>     connected and powered, measure `WITNESS_IN` (the SN74LVC1G17's input, after our 100 Ω) in
>     both states: wl-xreward sinking (armed, idle) and released (during a dose). Pass: the LOW is
>     ≤ VT− min **0.89 V** (`sn74lvc1g17.vt_neg_min_v_3v`) and the released HIGH is ≥ VT+ max
>     **2.74 V** (`sn74lvc1g17.vt_pos_max_v_4v5`). The design predicts 0.365–0.425 V and 2.99 V at
>     66 °C (`hardware/part-selection.md` §7, §15.4). If the HIGH fails, the fallback is a receiver
>     with a lower guaranteed VIH, decided on wl-xreward's per-board figures, before or at
>     bring-up. No circuit change before then.

`WITNESS_IN` is U6 pin 2. The released HIGH is held for a dose's length, so catch it on the
scope during `bench dose 1` **[composed]**.

**Pass:** README row 11's, above. And README row 8's first half: "`WITNESS` reads HIGH when
wl-xreward's witness line is HIGH (polarity through the buffer)". `WITNESS` is U6 pin 4 and
header pin 16.

**On the fibre carrier** the quoted README row 11 is read at the receiver: the LOW is U17's lit
DATA, VOL ≤ 0.5 V at 8 mA, through the 680 Ω pull-up to `WITNESS_IN` (R61, §17.3), and the HIGH is
dark, 3.07 V or more. The pass lines (≤ 0.89 V and ≥ 2.74 V) are unchanged. The old figure,
wl-xreward's opto sinking through 100 Ω and a BAT54S, is retired with J7. Send the two levels and
`WITNESS_IN`'s dark level to wl-xreward: its counterpart note (r4) asks for them with the board's
serial.

### 12a. `WITNESS` reads HIGH whenever there is no lit fibre

**Cite.** Wl-juicer's contract §2.2 (the pull-up rule and the failure it prevents), §4; part-
selection §17.3; ruling R77.

This is the safe default: a dark, missing or powerless receiver must never read as "armed, idle".
Watch `WITNESS` (U6 pin 4, header pin 16) and `WITNESS_IN` (U6 pin 2) with a session **closed**
(a dark witness in an open session is a fault, step 13) and no juicer lighting the fibre:

1. **The receiver unpowered:** the carrier with 12 V off (J4 unplugged), the CM5 powered, so `+3V3`
   is up and `+5V_FIB` is down.
2. **The port capped:** 12 V on, U17 with its opaque cap and no fibre in it.
3. **The fibre pulled:** a fibre cord in U17 and the far end **unplugged at the juicer first**,
   then the carrier end out, then the cap on. (A cord left in U17 with its far end open can read LOW
   from room light. A LOW there is a finding to record, not a carrier fault: it is why the cap goes
   on and the juicer end comes out first, per the cap rule below.)

**Pass:**
- `WITNESS` reads **HIGH** in all three, and `WITNESS_IN` is **at least 2.74 V**
  (`sn74lvc1g17.vt_pos_max_v_4v5`; the design predicts 3.07 V or more at the rail's low end)
  **[composed]**.
- The recorder's `rwd_dlvr` shows no edge in any of them.

**The bring-up rule.** Cap the witness port (U17), and the status port (U18), **whenever its fibre
is out**, with an opaque (metal or black, never clear) cap, and **unplug at the juicer end first**,
so a lit fibre is not left shining at an open receiver. An uncapped receiver can read room light as
"armed, idle" (contract §2.2).

### 12b. The pump's USB port: two serial ports on the kiosk's PC, and wl-xreward's lines

**Cite.** Ruling R79; wl-xreward's contract §10 (item 5) and §11; `docs/wl-xcon-interface-note.md`
"The juicer status port".

The status port is J14, the carrier's second USB-C, to the kiosk's PC, as the bridge's J2 (R79). U18's DATA goes through
U23 to the Standard port of a CP2105 (U19); its Enhanced port sends the stop light (R124). With wl-xreward powered and its status fibre in U18,
and a terminal on the PC:

    sudo dmesg | tail
    grep . /sys/class/tty/ttyUSB*/../../../bInterfaceNumber     # 01 is the status, 00 the stop light
    stty -F /dev/ttyUSB<n> 115200 cs8 -cstopb -parenb raw -echo
    cat /dev/ttyUSB<n>

`<n>` is the node of interface 01. The CP2105 comes as 10c4:ea70, two ports of the `cp210x` driver **[composed]**. Then, with the cable and the juicer left in place, power-cycle the PC's USB
(restart the PC, then once switch it off at the wall and on) **[composed]**.

**Pass:**
- Two ports appear (`cp210x`, `/dev/ttyUSB<n>`), with `deploy/host`'s names `/dev/wl-xarcade-pump-stop` and `-status`, and `cat` on interface 01 shows
  wl-xreward's status lines at **115200 8N1, no inversion** (contract §10 item 5): lines that start
  `XREWARD`, end `*HH`, and include **`cfg=q250,`**. That is the fast pump; the parked slow one's start `JUICER seq=` and
  include `cfg=<N>rev`. With any other `cfg` stop: the board's rule fits no other preset (note §4).
- **After the power cycle of the PC's USB both ports appear again** with no one touching the carrier.

### 12c. The status LOW, and the stop light

**Cite.** Part-selection §18; rulings R124, R125.

**The status LOW.** With the status fibre lit (the juicer sending a space, or a spare HFBR-1414TZ on 5 V through 43 Ω, lit
continuously, through a cord to U18 **[composed]**), measure `STATUS_RX` at U23 pin 2. **Pass:** at most 0.5 V. Dark: at least 2.9 V.

**First measure VBUS** at the PC port that J14 will use, with a load of 100 mA. **Pass:** 4.4 to 5.25 V. U19's regulator is specified to 5.25 V, so
above that take another port. No unpowered hub, on the bench or in the kiosk: it may give 4.4 V or less and shares one port's current.

**The stop light is dark in every order of power, reset and USB (R125, R132).** wl-xcon opens the status port only, and on the board neither port's RTS or CTS
leads anywhere; what the chip does while it starts is measured here. No cord in U22. Scope the voltage across R72, 43 Ω,
single-shot on any rise **[composed]**, and do each of these five times:

1. plug J14 in with the board's 12 V off, then on; pull it out again in both states;
2. 12 V on and off with J14 plugged in;
3. restart the PC; shut it down and start it again, with its standby 5 V on (the BIOS setting for USB power when off) and without;
4. put the PC to sleep and wake it, for real: the kiosk's setup forbids sleep, so allow it for this step (or use another Linux PC). Look at `SUSPEND` at U21 pin 1:
   LOW while it sleeps;
5. let the PC suspend the port alone: `echo auto` to the device's `power/control`, wait until `power/runtime_status` says `suspended`, wake it;
6. open and close each of the two ports, and pull the plug while a program has them open;
   restart the driver, with a port open and without: unbind and bind the device (`/sys/bus/usb/drivers/usb`), then unload and load `cp210x`;
7. restart the recorder, and press RUN on the board.

**Pass:** no light longer than 1 ms, ever. **Any light over 1 ms is a fail** (the pump stops at 50 ms, and is locked after 2 s). Write down shorter blips.

**The stop light works.** Hold a break for 4 s (`python3 -c "import serial,sys; serial.Serial(sys.argv[1],9600).send_break(4)" /dev/wl-xarcade-pump-stop`).
**Pass:** R72 shows 2.2 to 4.1 V (51 to 94 mA) for the whole 4 s without a gap, and the light falls when it ends.
With the pump connected, its status line says `why=stop`. On `/dev/wl-xarcade-pump-status` the driver refuses the break, and nothing lights.

**The sending program dies during a break.** Start a break of 60 s and `kill -9` the program after 5 s. Write down whether the light goes out or stays: Linux's driver sends
no end of the break. Then open the port and send only the end of a break (`TIOCCBRK`). **Pass:** dark at once. Again, putting the PC to sleep during the
break: dark while it sleeps; write down what the light does when it wakes, **and before the port is opened again**.

### 13. Dose and witness

**Cite.** Plan row 4 (`plan:984-986`); spec §16's witness row (`spec:714`); README row 6
(`firmware/README.md:250-251` at `1349bd3`), ruling R24; README row 10 (`:280-285`), ruling
R37.

Moved from `firmware/README.md`, unchanged but for one bracketed R65 note:

> 6. **Dose.** Scope a `Dose(3)`: three 10 ms pulses ≥ 50 ms apart on `DOSE_MCU`, `DOSE_OE` up
>    around them, and `DOSE_OE` falling with the pulse after a close mid-pulse (R24).

> 10. **+5V at the dose buffer, under load (ruling R37).** Scope `+5V` at the SN74AHCT1G126's VCC
>     pin while a `Dose(3)` drives wl-xreward's input, with the Pi 5 under its usual load. Pass:
>     ≥ 4.5 V throughout, including the pulse edges. The bounded dose current (0.613 mA against
>     wl-xreward's 0.5 mA) uses the buffer's VOH 3.8 V row, which holds only at VCC ≥ 4.5 V, and no
>     Raspberry Pi document found states a minimum for the Pi 5's +5V [R65: for the CM5 one does,
>     "at least 4.75 V and remain above this level during operation", CM5 datasheet §3.1; below]
>     (`design.dose_vcc_min_v`; `hardware/part-selection.md` §5).

**R65.** The recorder is now a CM5 on the CM5 IO Board. Its header's +5V (J8 pins 2 and 4) is
the IO Board's USB-C input, unswitched (RP-008099-DD-1's netlist: `hardware/carrier/floorplan.md`
§2). The CM5 datasheet, §3.1, does state a floor for the module: "The 5 V rail should rise
monotonically to at least 4.75 V and remain above this level during operation." The row's
pass, ≥ 4.5 V at the buffer, is unchanged; read the IO Board's 5 V as well, at the same time.

Scope `DOSE_MCU` (U4 pin 2), `DOSE_OE` (U4 pin 1), `DOSE_5V` (Q4's gate), and `+5V` at the
buffer's VCC (U4 pin 5). With the Pi under its usual load and wl-xreward armed:

    bench dose 3

Then decode the witness (above), and run the segment summary.

**Pass:**
- "`bench dose 3` → three decoded Doses (`wl_juicer/witness.py`) and three `RWD_CMD` edges"
  (plan:984-985). In the summary, `rwd_cmd rising 3`. The decoder prints `3 Doses`.
- README row 6, quoted above: "three 10 ms pulses ≥ 50 ms apart on `DOSE_MCU`, `DOSE_OE` up
  around them".
- README row 10's pass (R37), quoted above: "≥ 4.5 V throughout, including the pulse edges."

**A close mid-pulse (R24).** README row 6 asks for "`DOSE_OE` falling with the pulse after a
close mid-pulse". Run
`bench dose 15` and press Ctrl-C while the pulses run: `bench` closes the
session at once **[composed]**. **Pass:** the pulse that was HIGH at the close runs its full
10 ms, `DOSE_OE` falls on the same tick it does, and no pulse starts after it. "A started
pulse always completes (ruling R24)" (note §4).

**Unplugged.** With a session open (`bench open`), pull the witness fibre out of U17. **Unplug at
the juicer end first**, so the carrier's receiver is not left looking into a lit fibre, and **put
the opaque cap on U17** straight after (step 12a's rule) **[composed]**. **Pass:**
"Unplugging the witness BNC → Fault" (plan:985), read as the fibre. The decoder reports a `Fault` from the
unplugging on, and after 500 ms `bench` shows `witness_fault=1` and `light=RED_FAST`. The
carrier's side is designed to read HIGH, unplugged, at 3.07 V or more
(`hardware/part-selection.md` §17.3: 3.2505 V less 260 µA through 687 Ω).

The negative control (the pull-up lifted) is step 20.

### 13a. The fast pump's times, count and dose (protocol 4)

**This step comes before any animal uses the kiosk.** It is the lab owner's condition for the counting rule (2026-12-24, R116).

**Cite.** The approved design, `docs/superpowers/specs/2026-12-24-protocol-4-fast-pump-design.md`; note §4; wl-xreward's page for
this repository, fourth version. How to do each is **[composed]**.

Record `rwd_cmd` and `rwd_dlvr` on the recorder and `WITNESS` on the scope. Drink goes into a cup on a balance. Use the liquid, tube,
preset and battery that the kiosk will have. **The preset has to be `q250`:** the board's rule fits no other (note §4).

**The programs.** `bench series` gives the rewards of 1 below, waits by itself so that they fit in the minute, and writes every result to a file. `pump_check` then takes
all times from the recorder's file by the board's own rule, checks 1 and 2, and fits 6:

    bench series 1x20 2x20 3x20 15x20 17x20 40x20 137x5 --out /tmp/series.jsonl
    .venv/bin/python -m wl_xarcade.pump_check /tmp/series.jsonl SEGMENT... --preset q250 --pump-given N --weighings w.csv --out pump.md

- **The recorder runs for this series alone.** Stop step 3's, start one with its own folder (`--out /tmp/wl-bench/series`), and stop it after the last reward. Any other pulse or
  movement of the pump in its files counts as a problem.
- **It refuses** another preset than `q250`, a series file that is not of the same run as the recording, and a density that is no drink's (0.95 to 1.1).
- Its files are on the recorder and the series file is on the kiosk's computer: copy the `seg-*.log`, all of them, over before `pump_check`.
- N is how much the pump's `given` rose from just before the series to just after. Leave the option out and it stays open.
- `w.csv` has the columns `doses,rewards,grams`, a line for each weighing: so many rewards of so many doses weighed **so much together**. The 137s one reward at a time, at least three.
- `bench series` waits 62 s first, and takes about 10 minutes for this plan.

It lists what it did not see, and never says that the whole step has passed. It does not judge the light before the first pulse. *(2026-12-24; tried only on the simulated pump.)*

**1. Every time of the light.** Or by hand: run `bench dose` with 1, 2, 3, 15, 17 and 40 doses, twenty times each, and with 137 five times. **At most
275 doses fit in 60 s,** and `bench` fails when one is refused: wait 62 s after every six rewards of 40, every sixteen of 17, every eighteen of 15 and every two of 137. Take each dark and each light from the recorder's edges and write down the shortest and the longest:

| What | Expected, from paper | The bridge's limit |
|---|---|---|
| Dark, a single dose or the first after more than 30 ms of light | 79–84 ms | at least 60 ms |
| Dark, the first of a run | 69–72 ms | at least 60 ms |
| Dark, a middle dose | 36–39 ms; now and then up to 51, when a pulse comes just after the pump has decided to stop | at least 30 ms |
| Dark, the last of a run | 46–51 ms | at least 30 ms |
| Dark, the first after the rest, with more to come (`40`) | 94–99 ms | at least 70 ms |
| Dark, the first after the rest that is also the last (`17`) | 105–109 ms, up to 117 if the pump's safety net acts (wl-xreward's simulation, 2026-12-24) | at least 70 ms |
| The longest dark of a healthy dose | 120 ms, wl-xreward's specification: the 117 with a margin | at most 300 ms |
| Light between two doses of a run | 22.4–22.6 ms | at least 18 ms, and at most 30 ms: after more, a dark under 60 ms is no dose |
| From the pulse to the dark, motor at rest | 3–5 ms | — |

**1b. The times that `bench` can't cause.** The board always has the next pulse waiting, so a late one does not happen with it, and the limit of 55 ms and the
pump's standstill are only guards. Measure them with a signal generator in the board's place: a second fibre transmitter, driven with pulses of 10 ms, on the
juicer's request fibre. Watch the pump's light on the scope.

Precautions, from wl-xreward's session (2026-12-24; nothing is built yet, so they come from its design):
- Water in the tube and the spout in a cup. **Never with an animal connected.**
- Pulses of 10 ms with at least 50 ms low between them, in short bursts. The generator's output is low when it is off or being set: a line held high gives one
  dose, and then the pump stays dark until the line has been low for 1 s. The third time within 10 minutes it locks (`why=stuck`): find the cause, then hold CLEAR for 2 s.
- **At most 275 doses in 60 s, those from `bench` included.** Beyond that the pump locks until CLEAR is held for 2 s. The first row needs 510 doses and the
  second 620: give at most 270, then wait 62 s.
- Drive the fibre transmitter within its rated current, as the carrier does (R60).

| What | How | Expected, from paper | The bridge's limit |
|---|---|---|---|
| Dark, a second dose whose command came late | two pulses, the second 60 to 160 ms after the first in steps of 2 ms, five times each | 46–84 ms; about 60–63 if the pulse came just after the light's return (50–57 if a third pulse followed 60 ms later, which this step doesn't send) | at least 55 ms if the pulse came 18 ms or more after the light's return, 30 ms if it came before it. From 0 to 18 ms after it no limit applies: the board never sends then (R115). Write those down all the same |
| How long the motor must stand for its 16 doses before a rest to begin again | 10 doses, a pause after the last return of 30 to 60 ms in steps of 1 ms, 10 doses: is there a rest after the 16th? | 45 ms | in doubt from 35 to 50 ms |
| Dark after a missing dose | five jams, at least 100 good doses between them, or CLEAR held: otherwise each wait is longer | at least 3.4 s, about 5 s in all | `WENT_DARK` from 200 ms, looked at 300 ms after the last return |

**Pass, 1 and 1b:** every reward `DONE`, `odd_darks` and `odd_lights` 0, **every measured time at least 3 ms inside its limit**, and **no dark of a dose over 120 ms**: the board
would take up to 300, but a healthy pump never makes one, so look at the fibre and the receiver. Times unlike the ones on paper are listed as open, and wl-xreward explains them
before the step passes. If a limit is not kept is not, the
constants in `witness.py` and `bridge_core.c` change, the vectors are made again, and the counting rule goes back to the lab owner.

**2. The count.** `pump_check` compares `confirmed` with the recorder's doses for each reward, and with the pump's `given` over the whole series. Over a series one `given` too many and
one too few would cancel out, so also give ten rewards by hand, `bench dose` with 1, 2, 3, 15 and 40 twice each, and read `given` on the status line before and after each.
**Pass:** `confirmed` and the rise of `given` are the same, every time.

**3. A missing dose.** During `bench dose 40` jam the pump the way wl-xreward's own bench steps do it. **Pass:** `WENT_DARK`, no pulse after it, also not when the light
returns, and `sent` less `confirmed` is 1 or 2.

**4. Lost pulses.** Pull the reward fibre at the juicer's end, **put the opaque metal cap on the juicer's port at once** (room light in it can ask for a dose, or stop the pump), and run `bench dose 5`. **Pass:** `NOT_CONFIRMED` with 2 sent and 0 confirmed. Every
further `bench dose` fails as not ready, also after `bench close`, until `bench clear` names the reward.

**5. Stops.** `bench dose 60 --stop-after 1`, ten times. **Pass:** `STOPPED`, `sent` equal to `confirmed`, and no rise of `rwd_cmd` after the stop.

**6. The weighing.** wl-xreward's list: rewards of 1, 2, 3, 15 and 137 doses through this board, each several times, on the balance. `bench series 1x20 --out w1.jsonl` gives twenty of one dose for one
weighing, and `bench dose 137` one large one; these are not part of the recorded series. Fit a fixed
part per reward and a part per dose. The largest dose that the fit allows, times 137, must stay under 10 mL, and times 275 under 20 mL. Store it with the preset's
name and this firmware's number. **Raising 137 and 275 is the lab owner's decision.** A raise is a new
firmware number, which voids the record of 1 and the weighing. So weigh once first, let the owner decide the limits, build with them, and only then do the recorded 1 to 7 and the
weighing that counts, on that build.

**7. The request line through a reset.** Step 10 again with the fast pump armed, since 3 ms of light can count as a dose for it. **Pass:** `given` does not rise.

### 13b. A closed port stops the rewards at once (protocol 3)

**Cite.** Interface note §1 and §4; ruling R112. Simulated until now: this is the
first look at how a closing shows on real USB. **[composed]**

Each row needs **the fast pump armed, its spout in a cup**, and the scope or the recorder on the dose line. Without its light `bench` never sends a dose, and with a
light that just stays on the reward ends after two pulses. Start a long reward, `bench dose 60 --hold 30` (about 4 s), and within the first two seconds:

1. end `bench` with `kill -9 <its process id>`;
2. pull the USB cable;
3. put the host to sleep, if it can (the kiosk's never does).

**Pass:** at most one more pulse rises after the event, no pulse is shorter than 10 ms, and none
follows. Then `bench hello` (after plugging the cable in) shows a `State` with `session=0 armed=0`
right after the `HelloAck`. For row 1, repeat at once, within 1 s of the kill: the same.

**If the pulses go on for up to 1 s**, the board did not see the closing: the heartbeat limit
stopped it. Check `stty -F /dev/wl-xarcade-bridge -a` for `-hupcl`.

### 13c. The pump is ready, but its light can't be seen

**This step comes before any animal uses the kiosk.** It is in wl-xreward's welfare text for the fast pump (`docs/animal-welfare-review-fast.md`
at `8c07a94`, unsigned on 2026-12-26), for every place where the pump is used. It needs wl-xcon on the kiosk's computer, with its alert for this and
the pump's status line read (its XC-750). `bench` has no alerts, so it can't stand in.

1. A session is open, the pump is ready, nobody is at the spout, and a cup is under it. Give one reward by hand: it is confirmed.
2. **Pull the light fibre out of U17** and cap U17. Leave the reward and the status fibre in.
3. Ask for a reward by hand.
4. Put the fibre back.

**Pass:**
- The alert "ready but dark" comes, and names the light fibre, its plugs and the receiver, not only the pump. It comes after 3 s of dark, while the status
  line says `armed=1` (wl-xreward `docs/fast-interface.md` §8.5).
- The board refuses the reward of step 3 (`JUICER_NOT_READY`), and the pump's totals on its status line don't move. *(So it is until the board can
  give rewards without the light; that design goes to the lab owner first.)*
- With the fibre back, a reward is given and confirmed again.

Write down the place, the date and the name, as the welfare text asks.

### 14. Heartbeat loss

**Cite.** Plan row 5 (`plan:987-988`); the note §4, "Arming, host silence and the session".

    bench heartbeat-off --dose 15

It opens and arms a session, waits up to 1.5 s for `juicer_ready` (R101), then stops the
heartbeats. **0.5 s into the silence**, while the
bridge is still armed, it asks for a reward of 15. Its first pulse rises at once and each next one at least 60 ms later, so
the 15 need at least 0.84 s, and the loss at 1 s comes while some are not sent. The bridge must drop those (note §4). `bench` prints
`at most 9 of its pulses fit before the 1 s timeout`: rises at 0.50, 0.56, ... 0.98 s at the earliest, and none at or after 1 s
(`--dose-after` changes the 0.5 s; it must be under 1 s; the count is
`_pulses_before` in `bench.py`). It then waits for `State.armed=0` and times it from the last
heartbeat's `write()`, and for the reward's result. It sends a `Dose` of 1, declared beforehand to expect `Nack(NOT_ARMED)`,
while silent and again after heartbeats resume. Then it re-arms by close and open, and closes.

**Why not `Dose(15)` before the silence.** Sent just after a heartbeat, the 15 pulses can all
rise within 0.84 s, before the 1 s loss, and the row passes whether or not the loss clears the
queue. Sent 0.5 s in, at most 9 can **[composed]**.

**Pass:**
- "`bench dose 15` then `heartbeat-off` → doses stop within 1 s, and `dose` is NACKed until
  `open`" (plan:987-988), in the form above **[composed]**. `bench` prints `disarmed: State
  armed=0 arrived <t> ms after the last heartbeat's write`, then the result `NO_HEARTBEAT` with
  `sent` equal to `confirmed`, two `Dose(...) ...:
  Nack(NOT_ARMED), as probed` lines, `re-armed by close, open and a heartbeat`, and
  `PASS heartbeat-off`.
- In the segment: **at most 9 `rwd_cmd` rising edges** from this run, and **all of them within
  1 s of the last heartbeat**. The recorder does not see the heartbeat, but the first rise
  comes about 0.50 s after it, so the check is that the last rise is at most about 0.5 s after
  the first (nominally 8 × 60 ms = 0.48 s) **[composed]**. Ten or more rises, or a span
  clearly over 0.5 s, fails the row: the loss did not clear the queue.
- A pulse HIGH at the loss runs its full 10 ms (R24, note §4).

If the probe's `Dose` is ever Acked, `bench` stops with a FAULT. That would be a dose the
bridge should have refused, and the juicer delivers it.

### 15. Boot safety

**Cite.** Plan row 2 (`plan:977-980`); spec §16's boot-safety row (`spec:713`); README row 2.

With wl-xreward armed and its witness recorded:

- 100 power cycles of the Pi;
- 100 presses of SW2 (RUN, the MCU's reset);
- 100 unplug-and-replug cycles of the host's USB.

**Pass:** "**zero** witnessed doses" (plan:978-979).

**The Pi's cycles take the recorder down with them.** The recorder is that Pi, so the witness
is not on the record from power-off until `wl-sync record` runs again. That is exactly the
window this row tests. For the Pi's 100 cycles, also record the witness (`WITNESS`, header pin 16) with a logic
analyser or a scope that triggers on any rising edge and holds it **[composed]**. The pass
counts both. Before the first cycle, check that the analyser catches a `bench dose 1`.

The negative control (the OE pull resistor lifted) is step 19.

---

## D. The front module and the camera

### 16. Lick and camera

**Cite.** Plan row 8 (`plan:999-1001`); spec §16's lick row (`spec:715`); README row 13
(`firmware/README.md:318-324` at `1349bd3`), ruling R41; README row 14 (`:325-327`);
part-selection §9.1 and §9.2 (`hardware/part-selection.md:634-637`, `:718-728`).

Moved from `firmware/README.md`, unchanged:

> 13. **Front-module +5V current (ruling R41).** With the lick module connected through the M12,
>     measure the current in `FM_5V` (across the MF-MSMF014, or in series at the header) with the
>     beam made and with it broken. Pass: ≤ 60 mA in both states. The design takes 40 mA
>     (`design.fm_5v_load_ma`: the emitter's 20 mA, `adafruit_breakbeam.emitter_ma_5v`, plus the
>     receiver ASSUMED at 20 mA, `receiver_ma_5v_assumed`), and the fuse holds 0.12 A at 40 °C,
>     so 60 mA keeps the 2× hold margin. Record the receiver's share so the assumption can be
>     replaced.

> 14. **Lick and camera polarity.** Break the lick beam: record whether `LICK` goes LOW or HIGH
>     (Adafruit gives no polarity; `hardware/part-selection.md` §9.1). Drive the camera input
>     from the camera's output: `CAM_FRAME` goes LOW while the output is active (§9.2).

Connect the lick module through the M12 (J10) and the camera's exposure output to J11. Run the
camera at 30 fps for 60 s, with the recorder running.

**Pass:**
- "a finger in the beam gives `LICK` edges, and the camera at 30 fps gives 30 `CAM_FRAME`
  edges/s" (plan:999-1000). In the summary, `lick` has edges for each finger, and
  `cam_frame_beh` has about 30 rising and 30 falling edges per second.
- **Recorded by the recorder.** The plan row says to use the recorder "if wl-xsync's
  per-board map has landed, otherwise by scope (say which)" (plan:1000-1001). **The map has
  landed** (wl-sync `72da929`, `wl_sync/pins.py:213-221`), so this step uses the recorder.
  Write "recorder" in the results.
- README row 14, quoted above: record which way `LICK` goes when the beam breaks, and check
  that "`CAM_FRAME` goes LOW while the output is active".
- **The camera's output, if it is a Basler ace 2 Basic.** part-selection §9.2 says its use
  with this input "is **UNVERIFIED until the bench checks it**, with V_ext ≤ that rail or the
  GPIO used in its sourcing sense" (`:718-722`). Check that `CAM_FRAME` stays HIGH with the
  camera's output off. part-selection §9.2 also leaves the opto's timing **UNVERIFIED**
  ("A logic-output opto is the alternative if the bench shows jitter", `:725-728`). Record
  the spread of the `cam_frame_beh` intervals.
- README row 13's pass (R41), quoted above: "≤ 60 mA in both states", beam made and broken.
  Record the receiver's share.

**Negative control.** A dose with no animal gives no lick edges. With wl-xreward armed, the spout over a cup, and nothing in the beam: `bench dose 1 --hold 5`.

**Pass:** the dose is confirmed, water is in the cup, and `lick` has no edge from the command's start to its end. This needs wl-xreward (Part C).

### 16a. How fast the face networks are

*(Added 2026-12-23. It needs the kiosk's computer and the camera program, not the carrier.)* The design asks for at least 5 pictures a
second, each within 300 ms of its arrival. That leaves 200 ms a picture. With wl-xcon drawing on the screen, and `faces.txt` holding the
names of at least 100 pictures with one face each, from the camera's own size:

    for n in 1 2 3 4; do kiosk-faces /etc/wl-kiosk/model $n < faces.txt > speed-$n.jsonl; done

- **Pass:** for some number of threads, `faces + landmarks + vectors` is below 200 ms in 95 of 100 pictures, and wl-xcon's log shows no
  more late frames than without it. Put the smallest such number in `recognition.threads`.
- **Fail:** the networks need the graphics card, or smaller ones, and that is a decision to make, not a setting to change.

### 17. The photodiode

**Cite.** README row 12 (`firmware/README.md:293-317` at `1349bd3`), rulings R40, R44 and R49;
part-selection §16 (`hardware/part-selection.md:1095`, `:1243-1266`).

Moved from the README, unchanged:

> 12. **Photodiode threshold, per rig, at commissioning (plan Task 11).** With the front module
>     on the screen's patch, measure `PD_TIA` (the OPA376 output) with the patch dark and full
>     white. Set the trimmer so `PD_VTH` = ((V_dark + V_white)/2 + 0.075 V) / (1 + 10/220): the
>     150 mV hysteresis band is then centred between the two levels. Pass: `PD_COMP` gives one
>     edge each way on a full-screen dark/white toggle (scope, 100 toggles), and V_white −
>     V_dark ≥ 0.35 V. The full-white photocurrent is ASSUMED to be 2–50 µA
>     (`design.pd_iph_white_min_ua`, `pd_iph_white_max_ua`; `hardware/part-selection.md` §16):
>     record the measured `PD_TIA` levels so the assumption can be replaced. If `PD_TIA` sits at
>     the rail when white, the TIA is saturated: the design accepts that (`tests/test_spice_pd.py`).
>     - **Lick immunity (rulings R40, R44).** With both front-module cables connected (the M12
>       for the lick module, the shielded XLR for the photodiode), break and restore the lick
>       beam 100 times with the patch dark and 100 times with it white. Pass: 0 `PD_COMP` edges
>       in either set, recorded on the recorder (`pd1_comp`). The design assumes 1 pF of
>       residual coupling and predicts a move of at most 0.15 V at `PD_TIA` per lick edge
>       (`hardware/part-selection.md` §16.4); scope `PD_TIA` during a few toggles and record
>       the peak.
>     - **Latency (ruling R44).** Scope `PD_COMP` against a full-screen toggle: the delay is
>       about 4.3–5.7 µs on both edges at the 2.3 m run (Rf·Cf = 4.4 µs plus the 1 kΩ × `PD_K`
>       pole of ruling R49, 0.42 µs; about 11.6 µs on the 25 m limit), and the
>       two should match within 0.5 µs. Record both per rig. If the white saturates the TIA
>       (`PD_TIA` at the rail), the fall comes about 12 µs after the rise's delay: expected, and
>       constant for that rig. If the fall is much later still, the threshold is set for a
>       dimmer screen than the one fitted: recommission.
>     - **Cable.** The photodiode run (Belden 8761, panel pigtail included) is at most 25 m
>       (`design.pd_cable_len_max_m`); the shield's drain is bonded at the carrier only.

`PD_TIA` is U8 pin 1, `PD_VTH` is RV1's wiper (U9 pin 4), and `PD_COMP` is U9 pin 1 and
header pin 38 (the netlist). The dark/white toggle needs a full-screen flip on the host; any
program that alternates black and white frames serves **[composed]**.

**Pass:** README row 12's, quoted above: one `PD_COMP` edge each way per toggle over 100
toggles, V_white − V_dark ≥ 0.35 V, 0 `pd1_comp` edges over the 100 + 100 lick toggles, and
the two delays within 0.5 µs of each other.

**Also record the backlight ripple** on `PD_TIA` at the display's operating PWM duty
(review.md K9, `hardware/carrier/review.md:192`: "The bench measures PD_TIA ripple with the
backlight at its operating PWM duty").

---

## E. The recorder's boot

### 18. No I²C on the code bus at boot

**Cite.** README row 15 (`firmware/README.md:328-334` at `1349bd3`), ruling R47.

> 15. **No I²C on the code bus at boot (ruling R47).** With the recorder Pi configured as in
>     "Recorder Pi configuration", send `Code(0x0003)`: the PIO keeps the last word on the
>     pins, so CODE0 and CODE1 are driven HIGH. Put a logic analyser on header pins 27 (GPIO0,
>     ID_SD) and 28 (GPIO1, ID_SC) and run `sudo reboot` on the Pi (a warm reboot: the
>     carrier and the MCU stay powered and keep the word). Pass: no I²C activity on either pin
>     from the reboot until the OS is up; both stay HIGH throughout. Record the bootloader
>     date (`rpi-eeprom-update`).

    bench code 0x0003

**Pass:** README row 15's, above: "no I²C activity on either pin from the reboot until the OS
is up; both stay HIGH throughout."

**R65: also on the CM5 IO Board.** The CM5's camera/display I²C on the IO Board is the same
pair, GPIO0/GPIO1, "routed through J6" (Raspberry Pi documentation, Compute Module hardware),
so a firmware camera or display probe would show here as well. Before this step, confirm
README rows `:233` (J6 open) and `:234` (`camera_auto_detect=0`, `display_auto_detect=0`) as
step 2 does. **A fail** with them both right is the R47 fault itself; with either wrong, fix
it and repeat.

### 18a. The CM5's temperature in the closed box (R65)

**Cite.** The cooler is Raspberry Pi's passive CM5 Cooler, by the user's decision on
2026-12-07 (`hardware/carrier/carrier-bom-order.csv`). Raspberry Pi documentation, "Frequency
management and thermal control": "When the core temperature is between 80°C and 85°C, the
Arm cores will be progressively throttled back"; `vcgencmd measure_temp` gives "an accurate
and instantaneous reading of the current SoC temperature". The `get_throttled` bits
(Raspberry Pi documentation, `vcgencmd`): bit 2 "Currently throttled", bit 3 "Soft
temperature limit active", bit 18 "Throttling has occurred", bit 19 "Soft temperature limit
has occurred". wl-sync's own boxes read `0x0` (wl-sync `deploy/README.md:573`).

With the back box closed and its lid on, the recorder running `wl-sync record` as in step 3
and the bench's flood (step 7's codes) or a training session driving it, for **one hour**
**[composed]**, on the recorder every 5 minutes:

    vcgencmd measure_temp; vcgencmd get_throttled

**Pass:** every `get_throttled` reads `0x0`, so neither throttling nor the soft limit ever
occurred, and every temperature is below 80 °C, the documented start of throttling. Record
the peak and the ambient. **Flag [composed]:** a peak above 65 °C at the lab's 25 °C leaves
less than the 15 °C the box may still gain at a 40 °C ambient (`design.carrier_ambient_max_c`),
so report it as a concern even on a pass. **A fail** is
a thermal change (a fan on the IO Board's fan header, vents), not a board fault.

---

## F. The negative controls that rework the board

Each control here takes a part off the board or opens the stack, and shows that the check it
belongs to can fail. Do them last, one at a time, and **refit the part before the next one**.

### 19. The OE pull resistor lifted: a glitch path exists

**Cite.** Plan row 2's control (`plan:979-980`); spec §16 (`spec:713`); ruling R19 (the
dose buffer's active-high OE, pulled down); part-selection §15.1 (`hardware/part-selection.md:957`,
"`DOSE_OE` pull-down | 10 kΩ").

**wl-xreward disconnected.** The plan: "on the bench with the juicer **disconnected** and a
scope on the BNC: lift the OE pull resistor, and show that a glitch path exists"
(plan:979-980). The spec allows "the juicer disarmed or a scope only" (spec:713). This file
follows the plan, which is the stricter of the two.

The OE pull resistor is the resistor **R30** (a reference designator, not ruling R30), 10 kΩ
from `DOSE_OE` to GND (the netlist). Lift one end of it.
Scope `DOSE_OE` and `DOSE_5V` as in step 10, and repeat step 10's power cycles and RUN
presses until an edge shows, or 100 of each.

**Pass of the control:** an edge on `DOSE_5V` (a pulse in R60), or `DOSE_OE` floating up while the MCU is in
reset, which "show[s] that a glitch path exists" (plan:980). If nothing shows in 100 of each,
record that: the control did not reproduce its defect, and step 10 proves less than it seems.

Refit R30. Run 10 RUN presses of step 10 again: no edge **[composed]**.

### 20. The witness pull-up lifted: the failure the pull-up prevents (fibre)

**Cite.** Plan row 4's control (`plan:985-986`) and spec §16 (`spec:714`), re-made for fibre by
ruling R86; wl-xreward's contract §2.2, "the failure the pull-up rule prevents".

**The copper control is retired.** It lifted R34 and watched an unplugged BNC float, which is how
the line stood with a jack. On the fibre carrier a lifted 680 Ω leaves `WITNESS_IN` floating,
with only U17's dark leakage (up to 250 µA) and the SN74LVC1G17's input leakage on the node, and
a floating line proves nothing about the fibre. The copper wording, "an unplugged line floats (not
Fault)", does not apply.

Lift one end of **R61**, the 680 Ω from `+3V3` to `WITNESS_IN`. Cap U17, no fibre in it. Watch
`WITNESS` (U6 pin 4) with a session closed for a minute, and with the cord and the cap each.

**Pass of the control:** with R61 lifted, `WITNESS` does **not** read HIGH. Nothing holds
`WITNESS_IN` up: the dark receiver's output leaks up to 250 µA to ground, and the LVC1G17's input
leakage (at most 5 µA) cannot pull the node up against it. Contract §10 item 1 puts the line at
about 0.6 to 0.8 V, which reads "armed, idle": the false reading the pull-up prevents. Expect LOW
or a drifting level, and **record that level**. If `WITNESS` reads HIGH with R61 lifted, the
control did not reproduce its defect (a stray path holds the node up), and step 12a proves less
than it seems.

Refit R61 and repeat step 12a: `WITNESS` must read HIGH in all three cases, and step 13's pulled
fibre gives `witness_fault=1` after 500 ms **[composed]**.

### 21. A dropped `ADC_DRDY` edge: the run is unalignable

**Cite.** Plan row 6's control (`plan:993-994`); spec §16 (`spec:716`); note §7.

"lift `ADC_DRDY` at the Pi briefly" (plan:993). J1 is a socket on the Pi's header, so to lift
one pin, fit a 2×20 stacking header between them with pin 22 (GPIO25) bent out, and bridge pin
22 with a jumper wire **[composed]**. Run:

    bench scale-dump --seconds 60

and pull the jumper for about 100 ms in the middle, then put it back.

**Pass of the control:** "a dropped edge ... → the run is marked unalignable" (plan:993-994).
The MCU's sample count is unchanged, but the segment's `scale_drdy falling` count is short by
the edges missed (about 25 at 250 SPS for 100 ms). So the counts of step 8 differ, and by note
§7 the run is unalignable: "a run whose edges from its first through its last index's do not
number that index + 1, marks the run **unalignable**". `bench`'s own `PASS` here
is expected: it sees the MCU's indices, which are whole. The recorder's edge count is what
fails.

Remove the stacking header before the board goes back into its enclosure.

---

## G. Afterwards

### 22. Afterwards

- **Results.** Fill each step's row in `docs/next-session.md`, with the date, who ran it, the
  measured values, and "recorder" or "scope" where the step asks which.
- **Per-board values** go with the board's serial (the USB serial, step 5). They are the ch1
  divider ratio (step 8) and the witness LOW and HIGH (step 12). wl-xcon logs the serial with
  each session (note §1).
- **Per-rig values:** the photodiode threshold and the two delays (step 17).
- **What replaces an assumption:** the `PD_TIA` levels (`design.pd_iph_white_*`), the lick
  receiver's current (`receiver_ma_5v_assumed`), the `+5V` minimum under load
  (`design.dose_vcc_min_v`), and the measured answer round trip (note §3, §6). Each goes back
  into `hardware/datasheet-params.toml` or the note, marked as measured, with the date.
- **Cover the bare test spots before the board goes near water (R130).** When nothing is left to measure, clean the board and coat it (which coating: the enclosure's decision, not made
  here); at the least cover TP1, `DOSE_5V`, at (124.3, 96.3), just left of U5. A wet film from a supply to it could open the valve. Mask the connectors, the buttons,
  RV1 and the fibre ports first **[composed]**.
- **`wl.yaml`.** Update `status` and `next`, and run `wl-check` (CLAUDE.md).
- **The interface note's Status** says "Measured: nothing" (its last section).
  Revise it with what this day measured.
