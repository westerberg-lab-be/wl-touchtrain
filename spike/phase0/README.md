# Phase 0: what to buy

The plan is [`2026-12-06-phase0-spike.md`](../../docs/superpowers/plans/2026-12-06-phase0-spike.md). Prices were
looked up on 2026-12-23. In the first table, "shop page" was read that day; "search" is a search engine's copy of a page and
may be old. **Check every price before ordering.**

## The two that matter

| Part | Price | Where | Source |
|---|---|---|---|
| Beetronics 19TS7M touchscreen | €569.00 ex VAT, €688.49 with | <https://www.beetronics.be/19-inch-touchscreen>: 100+ in stock, free delivery, 30-day returns | shop page |
| Minisforum UM890 Pro, 32 GB / 1 TB | €1,049 to €1,169; whether VAT is included was not seen | <https://minisforumpc.eu/products/minisforum-um890-pro-mini-pc> or <https://www.amazon.nl/dp/B0D9YM6R98> | search; **stock unclear** |

The touchscreen comes with its stand, power supply, and USB-C and USB-A cables. No HDMI or DisplayPort
cable is listed.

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
- **Fedora 44 ships Mesa 26.1.3 or later,** by its package index, so the plan's Mesa >= 26.1 should hold.
  `rpm -q mesa-vulkan-drivers` at bring-up decides.
