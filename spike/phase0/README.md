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
| Graphics card | Gigabyte GV-N3050WF2OCV2-6GD, RTX 3050 6 GB | 319.00 | 1953341 |
| Processor, cooler included | AMD Ryzen 5 9600, 100-100000718BOX | 219.90 | 100107850 |
| Motherboard | ASUS Pro WS B850M-ACE SE, 90MB1MN0-M0EAY0 | 385.00 | 100181981 (alternate.de) |
| Memory, 2 × 8 GB DDR5-5600 | Corsair CMK16GX5M2B5600Z40 | 319.00 | 1946033 |
| Drive, 1 TB | WD SN7100, WDS100T4X0E | 199.90 | 100116698 |
| Power supply | Seasonic Core GC-650, SRP-CGC651-A5A32SF | 77.90 | 100143116 |
| Case for the bench | Fractal Design Core 1100, FD-CA-CORE-1100-BL | 44.99 | 1126512 |
| **Total,** without the €6.99 delivery | | **1,565.69** | |

- **ASUS, Seasonic and Fractal** are the user's choice of makes for the board, supply and case (2026-12-23).
- **Checked:** NVIDIA's 615.71.09 driver lists the card (PCI ID 2584). The board has two
  network ports, Realtek 10 Gb and Intel 2.5 Gb, a third for its remote-management chip only, and a spare x4 slot (ASUS's
  specification page). The supply (140 mm) and the card (191 mm) fit the case, which takes 185 mm and 350 mm.
- **Checked:** the 10 Gb port, if it is the RTL8127A as reported: Linux has its driver from 6.16.
- **Not checked:** whether the board's BIOS as shipped knows the processor.
- **The case is for the bench.** The kiosk's back box is not designed, and has to hold and cool this computer.
- **Optional:** an Intel I210-T1 (€59.90, 1152944) in the spare slot, if the host needs a third network.
- **At bring-up:** the board's management chip has its own VGA output, which Linux may see as another graphics card.
  Turn it off with the board's VGA switch, or check that `wlx-display list` names the RTX 3050. Give the management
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
| Resistor, 1 MΩ, 1/4 W | CF14JT1M00 | 1 | 0.09 |
| Supply, 5 V 2.5 A, European plug, 2.1 mm barrel | SWI12-5-E-P5 | 1 | 18.90 |
| Barrel jack to screw terminals | Adafruit 368 | 1 | 1.84 |
| Driver cable, JST PH 3-pin to female sockets | Adafruit 3894 | 1 | 1.15 |
| USB cable, A to micro-B, 0.9 m, for the Pico | SC-2AMK003F | 1 | 2.64 |
| Conductive fabric-over-foam gasket, 25 × 10 mm, 1 m: the tapper's tip | Würth 3022510 | 1 | 18.84 |
| **Total** | | | **62.00** |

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
