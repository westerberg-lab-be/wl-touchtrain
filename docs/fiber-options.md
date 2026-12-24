# The carrier and wl-xreward's fibre: options (draft, 2026-12-16)

**Decided 2026-12-19: option B, fibre on the carrier (the owner; ruling R77).** The rest of this
file is the comparison as it was put.

**Status until then: a draft for the owner, not a decision.** The owner held the carrier's PCBWay order on
2026-12-14 until wl-xreward's fibre interface was drafted. This file sets out how the carrier can
meet it, and recommends one way. It is written against wl-xreward's
`docs/fiber-interface-draft.md` at `9e935a2` (origin/wl-juicer-build, Step 9o's merge; reviewed, and
a draft until the PI signs its welfare review). Re-check against the commit that lands before
anything is ordered.

## What wl-xreward's draft asks of a peer

Each statement below is the draft's.

- **Reward command (into the box):** an HFBR-1414TZ transmitter at 60–100 mA worst case, through
  43 Ω 1 % ≥ 1 W from 5 V and a low-side AO3400A. **Lit is a command;** minimum 1 ms lit, ≥ 5 ms
  dark between commands. The LED must stay dark through the peer's own power edges (§2.1, §4,
  §10.2).
- **Witness (out of the box):** an HFBR-2412TZ receiver, VCC 4.75–5.25 V with 100 nF at the pins.
  DATA is open collector, **LOW when lit, and lit is "armed and idle"**. Dark (dose, fault, box
  off, fibre cut) reads HIGH. Dark leakage is up to 250 µA, so the pull-up must satisfy
  R ≤ (V_pu,min − V_IH − 0.15 V) / 250 µA. **Our 10 kΩ to 3.3 V fails that rule** (§2.2, §10.1).
- **Status (out of the box):** an HFBR-2412TZ into a USB-serial adapter, 115200 8N1, dark = mark.
  The host powers its receiver (§10.5, §11).
- **Fibre:** 50/125 µm multimode (OM2–OM4), threaded ST ports through a wall, ≤ 100 m (§7).
- **Ready and resync** are read from the witness (lit > 60 ms; queue empty at lit > 200 ms). That
  belongs to protocol 2, which the owner has asked to be designed after this draft. It is not
  part of the hardware choice below.

## What the carrier has today

From `hardware/part-selection.md` §5–§7 and `hardware/carrier/carrier-bom-order.csv`:

- **Dose out, J6 (SMA):** SN74AHCT1G126 at 5 V → 100 Ω → J6. Its OE is pulled down, so the
  output is high-impedance at power-up, while the MCU is unpowered and while the pad is undriven
  (ruling R19, §5). §5's caveat stands: the firmware must not enter a switched-core power-down with
  `DOSE_OE` driven HIGH.
- **Witness in, J7 (SMA):** J7 → 100 Ω → BAT54S (to +3V3 and GND) → node with **R34, 10 kΩ 0.1 % to
  +3V3** → SN74LVC1G17 Schmitt (VT+ ≤ 2.74 V) → the MCU's GPIO19 and the recorder.
- **No status line.** wl-xcon reads wl-xreward's status through its own USB-UART (kiosk spec,
  line 508).
- **The ports must go through the back box's wall** (a threaded ST through the panel). The carrier
  sits on the CM5 IO Board, inside the box, not at its wall. R76 already runs short cables from the
  carrier's SMA jacks to the wall.

## Option A (recommended): a small fibre board at the box wall; the carrier unchanged

A two-layer panel board carries the three ST ports through the back box's wall. It replaces R76's
BNC feedthroughs for the juicer lines. Two short SMA cables join it to J6 and J7, and the carrier
is ordered as routed.

**Dose, J6 → transmitter.** J6's 5 V line goes to an AO3400A's gate, with ≤ 100 kΩ to GND on the
fibre board. The FET switches the HFBR-1414TZ's cathode; the anode goes through 43 Ω 1 % 1 W
(RC2512FK-0743RL) to the fibre board's 5 V, with 10 µF + 100 nF at the resistor. The carrier's
AHCT output gives the gate 5 V at a command and 0 V otherwise.

**Witness, receiver → J7.** HFBR-2412TZ DATA has 4.7 kΩ 1 % to the fibre board's 5 V, the draft's
value for an HCT input. It feeds a 74HCT1G04, which drives a small N-FET (2N7002-class, gate
pulled down) whose drain goes to J7. The carrier's own input chain stays as it is: its 10 kΩ pulls
the line HIGH, and the fibre board's FET pulls it LOW only when light arrives.

- **Why the carrier's 10 kΩ is then right.** The receiver's 250 µA dark leakage stays on the fibre
  board, behind its own correctly sized pull-up. The carrier sees only the off-FET's leakage
  (≤ 1 µA), plus its own BAT54S (2 µA) and Schmitt Ioff (10 µA). Dark, the node therefore sits at
  ≥ 3.3 − 10 kΩ × 13 µA ≈ 3.17 V, above VT+ 2.74 V.
- **Lit:** the FET pulls the node to about 3.3 V × 100 Ω / 10.1 kΩ ≈ 0.03 V, below VT− 0.89 V.

| Case | Dose fibre | Witness at the carrier |
|---|---|---|
| Normal | lit only while J6 is HIGH | LOW when lit (armed, idle), HIGH when dark |
| Carrier off or booting | J6 high-impedance (R30's OE pull-down, on `DOSE_OE`); the gate's pull-down holds it dark | — |
| SMA cable unplugged | gate pulled down, so dark | carrier's 10 kΩ, so HIGH: a fault |
| Fibre board unpowered | no LED supply, so dark | gate pulled down, FET off, so HIGH: a fault |
| Fibre pulled or cut | — | dark, so HIGH: a fault |
| Juicer off | — | dark, so HIGH: a fault |

Every loss reads as a fault, and nothing reads as "armed, idle" unless light arrives. That is the
draft's fail-safe rule (§2.2, §4). Its §10.1 allows exactly this adapter (fix round 4, after this
repository's finding m-2): the receiver meets §2.2 at its own DATA node, and the output reads HIGH
when the adapter is unpowered, unplugged or dark. **Each of those three is a bench row** the
builder shows: unpowered, pulled and dark must each read "not ready" at the carrier.

**Status.** A third HFBR-2412TZ with 2.2 kΩ to 3.3 V I/O feeds a USB-UART on the fibre board
(wl-sync's rig board uses an MCP2221A for the same job, per the draft's §11), to the
kiosk host by USB. That is the receiver the draft's §11 asks wl-xcon to provide; at the kiosk this
board would provide it. wl-sync's rev B breakout does the same on its own board (its fibre design
amendment 2, §2 item 6).

**Power.** The receivers are characterised only at 4.75–5.25 V, and the transmitter's current
assumes 5 V ±5 %. Two candidates:

- **12 V from the kiosk's supply** (the carrier's J4 feed, split in the back box), regulated to 5 V
  on the fibre board. The LDO dissipates about 0.7 W at 100 mA (SOT-223). **Preferred,** because it
  holds the range whatever the cable.
- USB VBUS from the host. It may sag below 4.75 V at the board after the cable under ~100 mA load,
  the draft's §11 warning.

**Cost and effort.** One small two-layer board: three ST parts, two FETs, one inverter, one
USB-UART, one LDO, and passives. Plus two SMA-to-SMA cables and a 12 V lead. R76's four BNC
feedthroughs and cables drop to two (barcode J8 and mass J12), whose consumers are unchanged.

**What it costs if wrong:** one more board and two more joints in each line. The carrier is
untouched, so a later carrier revision could still absorb the fibre parts.

## Option B: fibre parts on the carrier; re-route before ordering

- **Where the ports would go.** The three threaded ST ports would have to stand at a carrier edge
  flush with the back box's wall, but the carrier's position is set by the CM5 IO Board's stack
  (`floorplan.md` §2–§3). Either the box is designed around the carrier's edge, or the ports go
  through on flying leads, which is option A without a board.
- **Rework.** J6 and J7 come off, the parts go on, and the witness pull-up is resized (R34 and its
  tests: rulings R36, R71 and R72 all rest on the old opto). The board is re-routed through
  `route_carrier.py` and re-reviewed. The routing cost recorded in `docs/learnings.md` would be
  paid again.
- **Status.** A USB-UART would be added, or a protocol change made to carry status over the
  bridge.
- **Gain:** one board instead of two, and no SMA cables for these lines.

## Recommendation

**Option A.** It keeps the reviewed carrier as it is. It puts the ST ports where they have to be,
in the wall. Every fault fails safe at the carrier's existing input. And it gives the kiosk its
status receiver.

## Open, for the owner

1. Option A or B.
2. The fibre board's power: 12 V via an LDO (preferred) or USB VBUS.
3. The panel: the wall's thickness against Broadcom's wall + nut + washer ≤ 5.1 mm
   (AV02-3593EN, as wl-xreward relays it). The back box's panel thickness is still unknown, the
   same open item as R76.
4. If the carrier is ordered as routed, whether the four BNC feedthroughs on the order file drop to
   two. The order file already says to buy nothing until the box is known.
