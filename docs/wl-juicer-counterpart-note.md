# wl-xarcade → wl-xreward counterpart note: the fibre links

**Note revision 5, 2026-12-26: the board's revision 2. A fourth fibre stops and unlocks your pump (§3a), the status
receiver feeds another chip (§3), and the gate pull-down is 4.7 kΩ (§1).** Revision 4 was written 2026-12-19. Revision 3 (2026-12-07, git `d5fcab4`, sha256
`a9c7a583…ed2`) described the dose and witness **BNCs**. They are gone: the carrier's links to your
box are fibre (our ruling R77), so r4 retires r3's §1 to §4, the copper analysis, and says
in two pages what we send and receive. It is written against your
`docs/fiber-interface-draft.md` at `origin/wl-juicer-build` **`d0b9144`** (the earlier text we
checked was `9e935a2`). Every § below is that draft's, and every figure is cited to it or to our
`hardware/part-selection.md` §17, which `tests/test_fibre_budget.py` recomputes from
`hardware/datasheet-params.toml`.

## 1. What we send: the reward (your §2.1, §4, §5)

- **Transmitter: HFBR-1414TZ** (U16), threaded ST, plastic. Anode through **43 Ω 1 % 1 W**
  (R60, RC2512FK-0743RL) from **`+5V_FIB`**; cathode to an **AO3400A** drain (Q4), source to GND.
  10 µF + 100 nF at the resistor (§2.1).
- **LED current: 65.2 to 84.4 mA** over `+5V_FIB` 5.0 V ±1.5 %, VF and the resistor's 1 %: at or
  above your 60 mA, under your 89 mA and the part's 100 mA (our R82; part-selection §17.2).
- **The gate** is driven by our dose buffer, an SN74AHCT1G126 at 5 V, with **4.7 kΩ to GND at the
  gate** (R32; our rulings **R81** and **R126**, where §2.1 allows "≤ 100 kΩ": the gate node also carries the
  `RWD_CMD` tap's 5 µA and the buffer's Hi-Z leakage, 7.6 µA in all: 36 mV, against the FET's 0.65 V threshold). The LED therefore stays **dark through our power-up,
  power-down, reset and an unflashed MCU** (§4; our bench rows 4b).
- **Pulses: 10 ms lit, then at least 50 ms dark**, one per dose, at most 2 not yet
  confirmed by your light (protocol 4, for the fast pump). They meet your
  1 ms minimum command and 5 ms gap (§5, §10 item 2).
- **The longest gap between two pulses of one reward, request to request:** 121.5 ms in healthy simulated rewards, right after your rest. After a
  disturbed light up to 188 ms was seen, and about 0.32 s is the limit by the code; you accepted that (2026-12-26).
- **Regulator:** `+5V_FIB` is a TPS7B8150QDRVRQ1 from `+12V` (R82), inside the receivers' 4.75 to
  5.25 V. At 66 °C ambient it reaches TJ 124 °C (R82).

## 2. What we receive: the witness (your §2.2, §3, §10 item 1)

- **Receiver: HFBR-2412TZ** (U17), 100 nF from pin 2 to pin 3 at the pins, VCC from `+5V_FIB`.
  Pin 6 (DATA) feeds an **SN74LVC1G17** at 3.3 V, then `WITNESS` (the recorder's `rwd_dlvr`, GPIO23,
  and the bridge MCU).
- **Pull-up: 680 Ω 1 % to +3V3** (R61): your §2.2 table's row "3.3 V ±5 %, an input whose V_IH is
  2.74 V: 433 Ω to 980 Ω, 680 Ω 1 %". Our figure, from the LVC1G17's VT+ max 2.74 V and 260 µA
  (the receiver's 250 µA and the buffer's Ioff 10 µA), is 1.386 kΩ at most and 419 Ω at least
  (part-selection §17.3). 10 kΩ, the old pull-up, would fail your rule, as your §10 item 1 says.
- **A dark, missing or powerless receiver reads HIGH**, never "armed, idle": the dark level is
  3.07 V or more at `WITNESS_IN` at the 3.3 V rail's low end. Bench rows 12a and 20 check it
  three ways and with the pull-up lifted.
- **Caps (your §2.2): opaque, metal or black, never clear,** on the witness port and on the status
  port whenever a fibre is out. The carrier's ports take **L-com DSTCP-ST** caps, checked black and
  opaque on arrival; **FOC-STMSC (metal) is the fallback**. Our bring-up rule: **cap the port, and
  unplug at your end first.**
- **Reading it:** `WITNESS` is read while a session is open; a witness HIGH for 500 ms is a
  fault (our interface note §5). The board paces and counts the doses itself (its §4).

## 3. What we receive: the status line (your §10 item 5, §11; our ruling R79)

- **Receiver: HFBR-2412TZ** (U18) through an **SN74LVC1G17** (U23) into the Standard port of a Silicon
  Labs **CP2105** (U19), which has its **own USB-C** (J14) to the kiosk PC. **115200 baud, 8N1, no inversion** (mark is dark, space is lit). The line
  is yours (your `docs/wl-xcon-interface-note.md` §3); our interface note §9 says only where it comes
  out. It includes `cfg`: `q250,…` from the fast pump, `<N>rev` from the parked slow one.
- **Pull-up: 1.5 kΩ 1 % to the chip's own 3.45 V** (R62), your §2.2's rule for an input whose V_IH is 2.74 V, at the chip's lowest
  3.3 V: 1.58 kΩ at most, 450 Ω at least. The lit LOW leaves 0.34 V under the buffer's V_T−, so the bench item of r4 is gone.
- The chip runs from the kiosk PC's USB. The receiver still needs our `+5V_FIB`, so with our 12 V off the line is silent.

## 3a. What we send: the stop light (R124, R125)

- **Transmitter: a second HFBR-1414TZ** (U22) with the reward sender's 43 Ω, AO3400A and 4.7 kΩ, but powered by the **kiosk PC's
  USB**: it works with our board off or our bridge hung. A simplex cord of its own.
- **LED current: 51 to 94 mA** over VBUS 4.4 to 5.5 V. The low end is about 0.7 dB under your 60 mA: by your calculation
  -20.5 dBm at the worst, 2.0 dB above your install pass of -22.5 dBm, and the cord and its joints have to fit into that. With your figures (0.75 dB a
  mated pair, 3.5 dB/km): one unbroken cord of 3 m leaves 2.0 dB, one coupling 1.2, two 0.5; three don't fit. **So one unbroken cord for the stop;** if a wall
  makes a coupling necessary, one, and never more than two.
- **9600 baud, 8N1, dark at rest, light is a 0 bit; light for 3 s or more is the stop.** Your messages (your `docs/fast-interface.md` §8.6) go out on the same port.
- **The cord is marked at both ends** with a sleeve in the lab's magenta, `#C9187B`, and the word STOP (the owner, 2026-12-26).
- **Dark** in reset, with the PC asleep (R132: the light needs the chip awake), with the chip dead or missing, and without USB.

## 4. The mechanics we rely on (your §7, §12)

- **Ports:** four threaded ST (the fourth, the stop light, stands apart, above the 12 V plug), three of them on the carrier's left edge at **17.29 mm pitch**, each nut a **C&K
  472706201, no washer** (your R-L96), flush with the box wall (our ruling **R84**: the board grew
  37 mm). The box wall must be **no thicker than 2.81 mm** with the nut alone, or HFBR-4411Z hardware
  is bought; it has a rebate where the board's edge meets it (floorplan §8). The owner measures
  the wall before ordering.
- **Cords:** 50/125 µm multimode ST-ST. We **assume 3 m**, inside your 100 m and 2-mating
  corner (§7); the length is not fixed, and the install pass is **≥ −22.5 dBm** at each link.
  The owner has still to confirm the cord lengths.

## 5. What we ask

1. Tell us of any change to **`cfg=`** or to the status line's reasons (we read the line, we do not
   parse it): your planned `why=stall` (R-L106; §6, §12 item 8) needs nothing from the carrier.
2. A reply on **§1 to §3 only**: they are what we changed. Nothing here is open on your side.

## 6. Which test proves each point

| Point | Test or bench row |
|---|---|
| LED current 65.2 to 84.4 mA, the gate stays off with the buffer released | `tests/test_fibre_budget.py` (`test_gate_stays_off_with_the_buffer_released` and the LED tests) |
| The witness pull-up window | `tests/test_fibre_budget.py`; bench rows 12a, 20 |
| The stop light's current and its dark states; the status pull-up | `tests/test_stop_budget.py`; bench row 12c |
| The fibre sheet's netlist | `tests/test_sheet_fibre.py` |
| The `+5V_FIB` thermal and PTC checks (R82) | `tests/test_fibre_budget.py`; bench row 4a |
| The LED dark in every power state | bench row 4b |
| Both USB ports appear, `cfg=q250,` | bench row 12b |

Rulings: **R77** (the links are fibre), **R79** (the status port), **R81** and **R126** (the 4.7 kΩ gate
pull-down), **R124** and **R125** (the CP2105 and the stop light), **R82** (`+5V_FIB`), **R84** (the ports on the left edge), all in `docs/rulings.md`.
