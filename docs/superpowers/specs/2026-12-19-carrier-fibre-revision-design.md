# Carrier revision: wl-juicer's links on fibre (design)

**Status: APPROVED by the owner on 2026-12-19, with `+5V_FIB` from the 12 V input (§2.4).** It carries out rulings R77 (fibre parts on
the carrier) and R79 (wl-juicer's status through an MCP2221A on the carrier). The contract it meets
is wl-juicer's `docs/fiber-interface-draft.md` at `9e935a2`, cited below as "the contract". Calls
marked **[call]** are this repository's engineering judgment, with reasons, for the owner to
correct.

## 1. Intent

wl-juicer has no electrical interface any more. The carrier must send the reward command as
light, read the witness and the status as light, and keep every fail-safe that the copper lines
had: a dark, cut or unpowered link reads as a fault, never as "armed, idle", and never as a dose.
Protocol 2 (`2026-12-16-protocol-2-witness-pacing-design.md`, approved, R80) reads the witness at
the same MCU pin with the same sense (LOW = lit = armed and idle), so the firmware sees no
difference.

## 2. What changes on the board

### 2.1 Reward transmitter (replaces J6, its 100 Ω and its ESD part)

- **The parts.** An HFBR-1414TZ. Its anode goes through **43 Ω 1 % ≥ 1 W** (the contract's
  RC2512FK-0743RL) from **`+5V_FIB`** (§2.4). Its cathode goes to an **AO3400A** drain, with the
  source to GND. 10 µF + 100 nF sit at the resistor (contract §2.1).
- **The gate drive.** The gate is driven by the existing dose buffer, U-AHCT1G126 at 5 V, with
  **47 kΩ to GND at the gate** (the existing R32, re-netted from `DOSE_BNC` to `DOSE_5V`; ruling
  R81). The buffer's OE pull-down (R30, on `DOSE_OE`) leaves its output high-impedance at power-up, while the MCU
  is unpowered and while the pad is undriven. The gate's pull-down then holds the LED dark, as the
  contract's §4 requires through our power edges. It is 47 kΩ, not the contract's "≤ 100 kΩ" ceiling,
  because the gate node carries 7.6 µA in all: the buffer's Hi-Z leakage (2.5 µA), the `RWD_CMD`
  tap's input (up to 5 µA) and the FET's gate leakage (0.1 µA). That total, not the tap alone, would
  raise a 100 kΩ gate to 0.76 V, above the AO3400A's VGS(th) minimum of 0.65 V. part-selection §5's
  caveat on switched-core power-down stands.
- **The recorder's copy of the command** (`RWD_CMD`, through the LVC1G17 to the recorder) taps the
  gate node, which carries the same 5 V logic the jack carried.
- **Lit is a command.** Our 10 ms pulses and 50 ms LOW meet the contract's 1 ms minimum and 5 ms
  gap (§5).

### 2.2 Witness receiver (replaces J7, its 100 Ω, BAT54S, ESD321 and R34)

- **The parts.** An HFBR-2412TZ, VCC from `+5V_FIB` with **100 nF to pin 3, leads ≤ 20 mm**.
  DATA has a pull-up of **680 Ω 1 % to +3V3**, then goes into the existing LVC1G17 and on to
  `WITNESS` (MCU GPIO19 and the recorder).
- **The pull-up rule** (contract §2.2), with our own leakage added: the receiver's 250 µA plus the
  LVC1G17's Ioff of 10 µA.
  - Upper bound: R ≤ (3.30 × 0.985 − 2.74 − 0.15) V / 260 µA = **1.38 kΩ**. +3V3 is the AP2112K,
    ±1.5 %; the LVC1G17's VT+ is ≤ 2.74 V.
  - Lower bound: R ≥ 3.35 V / 8 mA = 419 Ω.
  - 680 Ω meets both. Lit, DATA sinks ≤ 4.9 mA.
- **What retires.** The analysis that rested on wl-juicer's old opto: R34's 0.1 % part, rulings
  R36, R71 and R72, the leakage budget and the fallback receivers. It is superseded by this
  section, and the counterpart note is rewritten to cite the contract (§5).

### 2.3 Status receiver and USB (new, R79)

- **The receiver.** An HFBR-2412TZ, VCC from `+5V_FIB` with 100 nF at its pins. DATA has a
  pull-up to +3V3, then goes to an **MCP2221A**'s URx.
- **The pull-up.** URx is a Schmitt input with VIH = 0.8 × VDD (Microchip DS20005565C p.58, as
  wl-sync read it). The pull-up and VDD share +3V3, so at the rail's low end (3.25 V, AP2112K
  −1.5 %): R ≤ (3.25 − 0.8 × 3.25 − 0.15) V / 251 µA = **1.99 kΩ**, and R ≥ 3.35 V / 8 mA = 419 Ω.
  The 251 µA allows the receiver's 250 µA plus about 1 µA into URx; the plan reads URx's leakage
  from the data sheet. **1.8 kΩ 1 %**, wl-sync's value, meets both.
- **The MCP2221A's power.** It runs **self-powered at +3V3**, VDD and VUSB both on +3V3, with VBUS
  unconnected. That is wl-sync's arrangement and its reason (DS20005565B §1.6.2.3).
- **The USB-C.** It has its own USB-C receptacle with the device termination of part-selection
  §14.3 (5.1 kΩ on CC1 and CC2), and ESD on D+ and D− as on J2.
- **Its job.** wl-xcon reads it as a serial port. Mark (idle) is dark, so no inversion is set
  (contract §10.5).

### 2.4 `+5V_FIB`: a regulated 5 V for the fibre parts [call]

- **Why the board's +5V is not enough.** +5V at the carrier is the CM5 IO Board's input rail, at
  least 4.75 V at the CM5 and 4.5 V at our buffer after J8/J1 and the trace (part-selection §5,
  `design.dose_vcc_min_v`).
  - The receivers are characterised only at 4.75–5.25 V (contract §2.2).
  - At 4.5 V the transmitter's worst-case current falls under the 60 mA the contract's optical
    budget rests on (§2.1).
- **The fix.** A **5.0 V linear regulator from the carrier's 12 V input** (after J4's fuse), at
  ±2 % or better.
  - The load is about 110 mA: up to 89 mA for the LED and ≤ 10 mA for each receiver.
  - The regulator dissipates about 0.8 W from 12 V. The plan sizes its package and copper, or
    picks a small buck if the heat does not fit.
- **What it costs.** The fibre links depend on the 12 V supply, and the kiosk light already
  does. Without 12 V the LED is dark, which is no command, and the receivers are unpowered, which
  reads HIGH, a fault. Both are fail-safe; §3's bench rows check them.

### 2.5 What stays

- J8 (barcode out) and J12 (mass in) stay SMA, with R76's insulated BNC feedthroughs: **two per
  kiosk now, not four**.
- The bridge firmware, the policy oracle and the vectors are unchanged for protocol 1. Protocol 2
  is its own plan.

## 3. Fail-safe, at the carrier (contract §4, §10)

| Case | Reward link | Witness at `WITNESS` | Status |
|---|---|---|---|
| Carrier off or booting | dark (buffer Hi-Z, gate pull-down) | — | — |
| No 12 V (`+5V_FIB` absent) | dark (no LED supply) | HIGH: the receiver is off, so DATA is pulled up; a fault | the MCP2221A reads idle |
| Fibre pulled, cut or port empty | dark: no command | HIGH: a fault at `T_fault` | idle, then wl-xcon's 2500 ms rule |
| wl-juicer off | — | HIGH: a fault | silence |

**Bench rows for `bringup.md`:**
- unpowered, pulled and dark must each read HIGH at `WITNESS` (the contract's §10.1 asks for
  these rows);
- the reward LED must stay dark through the carrier's power-up, power-down and an MCU reset (scope
  on the LED current);
- `+5V_FIB` under the LED's load.

## 4. Mechanical [call, with the box]

- **The ports must reach the box's wall.** The three HFBR parts are horizontal, through-hole and
  threaded-ST. Each threaded nose must pass through the back box's wall in Broadcom's keyed
  cut-out (Ø 9.80 mm with flats 8.0 mm apart), with each housing seated on the wall. The wall must
  be ≤ 2.81 mm for the C&K 472706201 nut with no washer, or ≤ 5.1 mm with wall + nut + washer
  (AV02-3593EN; contract §12).
- **So they go on one carrier edge,** which becomes a wall face of the back box. The USB-C for the
  status sits on the same edge, or one a cable can reach.
- **The plan's placement task chooses that edge** against the IO Board's stack (`floorplan.md`
  §2–§3) and states the box constraints it creates: wall position, the cut-out centres and the
  wall-thickness limit.
- **The back box is not yet chosen.** This design fixes what the box must provide; R76's "buy
  nothing until the box is known" carries over.

## 5. Documents and peers

- **wl-juicer.** It checks this circuit against the contract before routing, as promised on
  2026-12-19. The counterpart note (r3) is replaced by a short note r4 that cites the contract and
  this design, and retires the copper analysis.
- **wl-xcon.**
  - Interface note §8: the recorder's `rwd_dlvr` copy is unchanged.
  - A new short section says where the status port is (the MCP2221A's USB-C) for its
    `cfg=<N>rev` check.
- **Rulings.** Each [call] above becomes a ruling when the plan carries it out.
- **The order files** (`carrier-bom-order.csv`, `procurement-check.md`):
  - the HFBR parts, the AO3400A, the MCP2221A, the USB-C and the regulator;
  - L-com caps for the receiver ports when empty (contract §4: an open receiver port reads room
    light as "armed, idle");
  - two BNC feedthroughs, not four;
  - the fibre cords: 50/125 µm OM2–OM4, ST–ST, duplex for reward and witness, simplex for status.

## 6. How it is built and checked

The same pipeline and gates as the first carrier:
1. the schematic generators (the reward sheet; a new status/USB block; the regulator on
   power_light);
2. ERC and the netlist tests;
3. placement with the ST edge;
4. re-routing through `route_carrier.py` (`special` for any clamped or prescribed nets, then
   Freerouting, then wl-pcbr's finish);
5. kicad-cli DRC with parity, and the judge's routing rules;
6. an independent hardware review and a code review;
7. the fab set for PCBWay.

The existing tests are added to, never loosened, except where a test pins the parts this design
removes (J6, J7, R34 and their analysis). Each such change is listed in the review package, as was
done for R76.

## 7. Open, for the owner

1. ~~Approve this design~~ Approved, 2026-12-19.
2. ~~`+5V_FIB` from 12 V~~ Accepted, 2026-12-19: the fibre links need the 12 V supply.
