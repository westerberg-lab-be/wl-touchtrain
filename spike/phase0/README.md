# Phase 0: what to buy

The plan is [`2026-12-06-phase0-spike.md`](../../docs/superpowers/plans/2026-12-06-phase0-spike.md). Prices were
read from the shops' pages on 2026-12-23. **Check every price before ordering.**

## The touchscreen

Beetronics 19TS7M: €569.00 ex VAT, €688.49 with, from <https://www.beetronics.be/19-inch-touchscreen> (100+ in stock,
free delivery, 30-day returns). It comes with its stand, power supply, and USB-C and USB-A cables. No HDMI or
DisplayPort cable is listed.

## The computer: from Alternate

The lab builds it (spec D13, changed 2026-12-23; it was a Minisforum UM890 Pro). Read from alternate.be's pages that day,
**with VAT**; all in stock. The board is the exception: Alternate's Belgian shop does not list it, its German one
does at €385.00 (90MB1MN0-M0EAY0) and its Dutch one at €479.00, both in stock. Confirm delivery to Belgium.

| Part | Model | € with VAT | Product number |
|---|---|---|---|
| Graphics card | ASUS PRIME-RTX5050-O8G, RTX 5050 8 GB | 499.00 | 100141236 |
| Processor, cooler included | AMD Ryzen 5 9600, 100-100000718BOX | 219.90 | 100107850 |
| Motherboard | ASUS Pro WS B850M-ACE SE, 90MB1MN0-M0EAY0 | 385.00 | 100181981 (alternate.de) |
| Memory, 2 × 8 GB DDR5-5600 | Corsair CMK16GX5M2B5600Z40 | 319.00 | 1946033 |
| Drive, 1 TB | WD SN7100, WDS100T4X0E | 199.90 | 100116698 |
| Power supply | Seasonic Core GC-650, SRP-CGC651-A5A32SF | 77.90 | 100143116 |
| Case for the bench | Fractal Design Core 1100, FD-CA-CORE-1100-BL | 44.99 | 1126512 |
| **Total,** without the €6.99 delivery | | **1,745.69** | |

- **ASUS, Seasonic and Fractal** are the user's choice of makes for the board, supply and case (2026-12-23).
- **Checked:** NVIDIA's 615.71.09 driver lists the card (PCI ID 2D83). The board has two
  network ports, Realtek 10 Gb and Intel 2.5 Gb, a third for its remote-management chip only, and a spare x4 slot (ASUS's
  specification page). The supply (140 mm) and the card (268 mm) fit the case, which takes 185 mm and 350 mm.
  The card needs one 8-pin plug and ASUS advises a 550 W supply; ours gives 650 W.
- **Checked:** the 10 Gb port, if it is the RTL8127A as reported: Linux has its driver from 6.16.
- **Not checked:** whether the board's BIOS as shipped knows the processor; whether the card, 2.5 slots thick, leaves the
  spare slot free.
- **Buy one card only** until phase 0 has shown direct display and `VK_EXT_present_timing` on it. *(Chosen by the user
  2026-12-23, who asked for more than the RTX 3050 first listed; no RTX 40 card is sold new at Alternate.)*
- **The case is for the bench.** The kiosk's back box is not designed, and has to hold and cool this computer.
- **Optional:** an Intel I210-T1 (€59.90, 1152944) in the spare slot, if the host needs a third network.
- **At bring-up:** the board's management chip has its own VGA output, which Linux may see as another graphics card.
  Turn it off with the board's VGA switch, or check that `wlx-display list` names the RTX 5050. Give the management
  port a password of our own before it is ever cabled. ASUS lists only Windows as supported.

## The touch-timing rig: one DigiKey order

Read from digikey.nl's pages on 2026-12-23, ex VAT; all in stock that day.

| Part | Search for | Qty | € each |
|---|---|---|---|
| Solenoid, 5 V, 10 mm stroke, spring return | Adafruit 3992 | 1 | 6.89 |
| Solenoid driver board, with flyback diode | Adafruit 5648 | 1 | 3.63 |
| Raspberry Pi Pico 2 with header | SC1632 | 1 | 5.51 |
| Piezo disc, 27 mm, with wires | CEB-2704-L100 | 1 | 1.59 |
| Schottky diode, clamps the piezo to 3.3 V | BAT85S-TAP | 2 | 0.46 |
| Resistor, 1 MΩ, 1/4 W | CF14JT1M00 | 2 | 0.09 |
| Supply, 5 V 2.5 A, European plug, 2.1 mm barrel | SWI12-5-E-P5 | 1 | 18.90 |
| Barrel jack to screw terminals | Adafruit 368 | 1 | 1.84 |
| Driver cable, JST PH 3-pin to female sockets | Adafruit 3894 | 1 | 1.15 |
| USB cable, A to micro-B, 0.9 m, for the Pico | SC-2AMK003F | 1 | 2.64 |
| Conductive fabric-over-foam gasket, 25 × 10 mm, 1 m: the tapper's tip | Würth 3022510 | 1 | 18.84 |
| **Total** | | | **62.09** |

DigiKey's Belgian site says delivery is free from €50 and €18 below it (from a search result), so the gasket costs
almost nothing: without it the order is €43.16 and pays for delivery.

**The gasket is a stand-in** for the plan's conductive stylus tip, which DigiKey was not seen to sell. Its adhesive does
not conduct, so clamp the ground wire against the fabric. Before mounting it, touch the glass with a grounded piece
by hand and see that it registers. A capacitive stylus's rubber tip does the same job.

**Not from DigiKey:** a pane of 4 mm toughened glass, about 450 × 280 mm, edges ground, from a glazier.

Probably in the lab already: a DisplayPort or HDMI cable, a USB stick of 8 GB or more for Fedora 44,
a USB keyboard, a breadboard and wires.

## Changes from the plan's list

- **The driver board replaces** the separate MOSFET and flyback diode. It has the diode, and takes 3 V logic.
- **Added,** because the plan uses them without listing them: the glass pane (Task 4) and the solenoid's supply
  (it draws 0.8 A, too much for the Pico's USB).
- **A second 1 MΩ resistor.** The two hold the piezo at half of 3.3 V, so an impact is seen whichever way it first swings.
- **The piezo goes to an analogue pin,** not the plan's digital one. The RP2350's erratum E9 can hold a digital input
  high against a weak pull-down (raspberrypi/pico-feedback issue 401).
- **The firmware is C,** not the plan's MicroPython: timing code here is compiled.

# Setting up and measuring

**Nothing below has been run on hardware.** The software has only run against a made-up Pico and screen.

| File | What |
|---|---|
| `pico/` | the Pico 2's firmware: fires the solenoid, times the impact |
| `touch_latency.py` | runs the taps and records the touches (on the kiosk computer) |
| `analyse.py` | turns a run into `summary.json`, and says whether it is valid |
| `test_*.py` | run with `pytest spike/phase0` |

## 1. Load the Pico (on the Mac, once)

```
export PICO_SDK_PATH=~/pico-sdk PATH=$PWD/.venv/bin:$PATH
cmake -S spike/phase0/pico -B spike/phase0/pico/build -G Ninja && cmake --build spike/phase0/pico/build
```

Hold BOOTSEL on the Pico while plugging it in, and copy `spike/phase0/pico/build/phase0_rig.uf2` to the drive that
appears. The drive disappears by itself: that is success.

## 2. Wire the rig (everything unplugged)

| From | To |
|---|---|
| 5 V supply, by the barrel-jack adapter: **+** | driver board **V+** |
| 5 V supply: **−** | driver board **GND** |
| Pico **GP15** (pin 20) | driver board **In** |
| Pico **GND** (pin 18) | driver board **GND** |
| Solenoid's two wires, either way round | driver board's two screw terminals |
| Piezo's red wire | Pico **GP26** (pin 31) |
| Piezo's black wire | Pico **AGND** (pin 33) |
| 1 MΩ resistor | between GP26 and **3V3(OUT)** (pin 36) |
| 1 MΩ resistor | between GP26 and AGND |
| Schottky diode, **striped end to 3V3(OUT)** | other end to GP26 |
| Schottky diode, **striped end to GP26** | other end to AGND |
| The tip's fabric, by a clamped wire | Pico **GND** (pin 38) |

- Read the driver cable's three wires off the board's own labels, not by colour.
- **Never join the 5 V supply to a Pico pin.** The Pico is powered by its USB cable.
- The solenoid must push the tip **out** when powered. If it pulls, tap with its other end.

**Mounting.** Hold the solenoid on its own stand, not on the screen, so its shake does not reach the piezo. Its tip
rests 3 mm above the middle of the glass. Tape or glue the piezo flat to the glass or the bezel, near the tip.

## 3. Install the computer

1. Fit the graphics card and plug the screen **into the card**, not the motherboard. Connect the screen's USB cable.
2. In the BIOS, set the computer to turn on when power returns ("Restore AC Power Loss: Power On").
3. Install Fedora 44 Workstation. Then `sudo systemctl set-default multi-user.target` and restart: a text login, no desktop.
4. Install NVIDIA's driver as wl-stack's `catalog/nvidia-driver.md` says, with its Secure Boot step.
5. `sudo dnf install python3-pyserial evtest vulkan-tools git cargo`
6. `sudo usermod -aG dialout,input $USER`, then log out and in.

Check each, and paste the output into `results/bringup.txt`:

| Command | Expect |
|---|---|
| `nvidia-smi` | names the RTX 5050; note the driver version |
| the `vulkaninfo` line below | all four names |
| `loginctl show-seat seat0 -p ActiveSession` then `loginctl show-session <that number> -p Type` | `Type=tty`, or no session |
| `sudo evtest` | lists the Beetronics. Choose it: is `ABS_MT_POSITION_X` there? `ABS_MT_TOUCH_MAJOR`? With what ranges? Touch with a fingertip, then a thumb |
| Pull the plug for 30 s, put it back | it starts by itself |

```
vulkaninfo 2>/dev/null | grep -E "VK_KHR_display|VK_EXT_display_control|VK_EXT_present_timing|VK_EXT_acquire_drm_display"
```

wl-xcon is waiting for the `evtest` answers: the axes, and whether the screen reports contact size.

## 4. Measure the display

Follow the first-light part of wl-xcon's `display/RUN-ME.txt`, at the commit its session names. Differences here:

- Its clock lock is for another card. List this one's with `nvidia-smi -q -d SUPPORTED_CLOCKS`, lock one it can hold
  under load (`sudo nvidia-smi -lgc <MHz>,<MHz>`), and write it down. `sudo nvidia-smi -rgc` undoes it.
- Its script expects wl-xcon at `~/wl-build-e/wl-xcon` and a Python environment at `~/wl-build-e/venv`. Clone it there,
  then `python3 -m venv ~/wl-build-e/venv`, `~/wl-build-e/venv/bin/pip install -e ~/wl-build-e/wl-xcon`, and
  `cargo build --release` in its `display/`.
- Run `wlx-display list` first and keep its output as `list.txt`. It must name the RTX 5050.

Copy the results folder to `results/first-light/` and run `sha256sum -c SHA256SUMS` in it. **Stop and report** if
`on_time_not_shown_next_count` or `shown_at_another_refresh` is above 0. Do not try other settings.

## 5. Measure the touch

On the kiosk computer, in `spike/phase0`:

| | Command | Takes |
|---|---|---|
| Does the rig talk and tap? | `python3 touch_latency.py --kind dry` | 10 s |
| Tip lifted 10 mm clear of the glass at full stroke | `python3 touch_latency.py --kind lifted` | 3 min |
| Bare screen | `python3 touch_latency.py --kind bare` | 13 min |
| Through the 4 mm pane, laid on the screen | `python3 touch_latency.py --kind pane4mm` | 13 min |

Each prints the `analyse.py` command to run next. **Do the lifted run first:** it must hear no impacts. If it does, the
piezo is hearing the solenoid. Look at `waves.csv` (the piezo's swing every 0.1 ms), then move the solenoid's stand off
the table the screen is on, or raise `--threshold` or `--blank-us`. Use the same settings for all three runs.

If the pane gives no touches at all, that is the answer: "no touch-through". Do not try other thicknesses.

**What the number means.** It runs from the tip's impact, as the piezo hears it, to the kernel's stamp on the touch. It
does not include the time a program takes to read the event. The tip is soft, so the screen can sense it slightly
before the piezo does.
