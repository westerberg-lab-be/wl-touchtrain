# Phase 0: what to buy

The plan is [`2026-12-06-phase0-spike.md`](../../docs/superpowers/plans/2026-12-06-phase0-spike.md). Prices were
looked up on 2026-12-23. "Shop page" was read that day; "search" is a search engine's copy of a page and
may be old. **Check every price before ordering.**

## The two that matter

| Part | Price | Where | Source |
|---|---|---|---|
| Beetronics 19TS7M touchscreen | €569.00 ex VAT, €688.49 with | <https://www.beetronics.be/19-inch-touchscreen>: 100+ in stock, free delivery, 30-day returns | shop page |
| Minisforum UM890 Pro, 32 GB / 1 TB | €1,049 to €1,169; whether VAT is included was not seen | <https://minisforumpc.eu/products/minisforum-um890-pro-mini-pc> or <https://www.amazon.nl/dp/B0D9YM6R98> | search; **stock unclear** |

The touchscreen comes with its stand, power supply, and USB-C and USB-A cables. No HDMI or DisplayPort
cable is listed.

## The touch-timing rig

| Part | Price | Where | Source |
|---|---|---|---|
| Solenoid, 5 V, 10 mm stroke, spring return: Adafruit 3992 | $7.50 | DigiKey 3992 (235 in stock) | search; the specification is from Adafruit's page |
| Solenoid driver board: Adafruit 5648 | €3.41 ex VAT | DigiKey 5648 (353 in stock) | search; the specification is from Adafruit's page |
| Raspberry Pi Pico 2 with header | €5.39 ex VAT | Kiwi Electronics KW-3484 (130 in stock) | search |
| Piezo disc, 27 mm, with wires | about €1 | DigiKey CEB-2704-L100, or any 27 mm disc | search |
| 1 MΩ resistor; BAT54S on a breakout, or two BAT85 | not looked up | with the DigiKey order | |
| Conductive rubber stylus tip | not looked up | any capacitive stylus with a replaceable tip | |
| Toughened glass, 4 mm, about 450 × 280 mm, edges ground | not looked up | a local glazier | |

Probably in the lab already: a 5 V supply of 2 A or more for the solenoid (it draws 0.8 A, so not from the Pico's
USB), a DisplayPort or HDMI cable, a micro-USB data cable, a USB stick of 8 GB or more for Fedora 44,
a USB keyboard, a breadboard and wires.

## Changes from the plan's list

- **The driver board replaces** the separate MOSFET and flyback diode. It has the diode, and takes 3 V logic.
- **Added,** because the plan uses them without listing them: the glass pane (Task 4) and the solenoid's supply.
- **Fedora 44 ships Mesa 26.1.3 or later,** by its package index, so the plan's Mesa >= 26.1 should hold.
  `rpm -q mesa-vulkan-drivers` at bring-up decides.
