# Carrier revision 2: the fourth fibre, and what four reviews found (design)

**Status: APPROVED by the owner on 2026-12-26 ("Approve and build").** Revision 1 was never ordered. On 2026-12-26 four fresh reviewers judged it: requirements, electronics, layout and manufacture, failures. None
found a blocker. The owner then decided, in the question dialog: fix it all now, in one revision; build the fourth fibre into the board; a red light and an alert after a dose nobody asked
for (rewards go on, no limit changes); a wire for a 38 kHz lick sensor.

Marked **[call]**: this repository's engineering judgment, for the owner to correct. Nothing here is measured.

## 1. The fourth fibre: stop and unlock

**What the pump wants** (wl-xreward `docs/fast-interface.md` §8.6, at `8c07a94`): 9600 baud 8N1, dark is idle, light is a 0 bit, and light held for at least 3 s is a stop. The status line comes back at 115200 baud.

**Approaches**

| | For | Against |
|---|---|---|
| **A. A USB chip with two serial ports, the sender fed from the kiosk PC's USB (chosen) [call]** | A stop works with the bridge, the recorder's supply and the 12 V all dead. No more load on U15. It mends the status port's fault too (§2). No more USB ports | A new chip |
| B. The bridge's microcontroller sends it | No new chip | The board's failure takes the stop with it; U15 (150 mA) is too small for two senders (189 mA) |
| C. A second USB chip and a third USB-C | Two simple chips | One more cable and 13 mm of the bottom edge, which is full |

**The circuit**
- **U19 becomes a Silicon Labs CP2105-F01-GM,** powered from J14's VBUS through its own regulator. Without the PC it is off, and so is its USB pull-up.
- **Its "enhanced" port sends to the pump, its "standard" port reads the status line.** Only the enhanced port can hold a break (steady light), by the Linux driver `cp210x`, which
  returns an error on the other. The enhanced port does 300 baud to 2 Mbaud, the standard one has 115200 in its list (data sheet Rev. 1.2, section 6).
- **The sender:** an HFBR-1414TZ, an AO3400A and 43 Ω 1 W as at the reward port, from J14's VBUS behind a resettable fuse. An inverter turns "0 bit" into "light". Its input is pulled up, so an idle, reset or
  missing chip is dark. Current: 51 to 94 mA over a VBUS of 4.4 to 5.5 V (43 Ω 1 %, VF 1.48 to 2.09 V, 0.1 V for the switch). Broadcom allows 100 mA. At the low end the light is about 0.7 dB under the
  value guaranteed at 60 mA; the reward link has 2.7 dB to spare on the same fibre.
- **The status receiver U18 stays on `+5V_FIB`:** it needs at least 4.75 V, which USB doesn't promise. Its output gets a Schmitt buffer as at U6, fed from U19's own 3.45 V, because U19 reads LOW only up to 0.6 V.

**The place [call].** The port takes the left edge between U1 and J4, where the load cell's connector J13 stands. **J13, U14 and their filter go.** They were for the drip tray scale, which the owner dropped (R121);
they stayed only because the reservoir's channel started after U14. The firmware then starts that channel by itself and sends 0 for the other, so no message changes. The reservoir's input (J12, U13) stays.
The box needs one more opening, and the port a post of its own.

**What a wrong plug does.** The sender and the reward port are both light grey, so each port gets its name on the board and on the box.

| Swapped | Effect |
|---|---|
| Reward ↔ stop | No juice from requests: a 10 ms pulse is no stop and no message, and a message's pulses (at most 0.94 ms) are too short to be a request (2.9 ms). **A stop would then give one dose and not stop the pump.** So wl-xcon gives no reward until the pump has counted the session's `HELLO` (`rx`) |
| Stop ↔ witness or status | Light meets light: no ready light or no status line, so no reward |

**This design gives the port only.** When the kiosk stops or unlocks the pump is the owner's decision, with wl-xcon.

## 2. The reviews' findings

| Finding | In revision 2 |
|---|---|
| Screws and standoffs press on live tracks (nearest: +12V, 1.65 mm from H3's centre) | No copper within 3.5 mm of the centres of H1 to H13, GND included. Where the 40-pin header's tracks can't leave H1 that far: nylon there, by name. The layout judge checks it |
| `USB_DP` and `USB_DM` run apart (201 and 136 mm; 11 and 6 vias) | Routed as a pair before all else, at most 4 vias and 5 mm of difference. The judge checks it; `review.md` §9 is written anew |
| The status port feeds a switched-off PC | §1: the chip has no power then |
| Moisture could light the reward LED between sessions (R32, 47 kΩ) | 4.7 kΩ, after repeating the reviewer's simulation (R81 superseded) |
| No part names; BOOTSEL and RUN look alike | Names on the silkscreen where they fit, and an assembly drawing for all; both buttons, all four fibre ports and all plugs' pins named |
| No test points or fiducials | Pads for DOSE_5V, +5V_FIB, WITNESS_IN, PD_TIA and GND; three fiducials |
| `MCU_RUN` floats over 72 mm | 10 kΩ and 100 nF at U1 |
| R42 is 72 mm from its comparator | Beside U9 |
| Small pads join GND solidly (tombstoning) | Thermal reliefs for 0603 parts |
| A dead buffer U6 can read "ready" | 100 kΩ from `WITNESS` to +3V3 on the board [call]: better than a setting in two programs. The two inputs' own pull-downs are switched off |
| Lick sensor at 38 kHz | One microcontroller pin through 330 Ω and a clamp to a free pin of J10. Off until the firmware uses it |

**Off the board, in documents and the parts list:** a 12 V supply that is named (safety-isolated, 12 V ±5 %, at most 2 A, never 24 V); J14's cable goes to the kiosk PC; the camera's 5 V source and cable adapter;
in the front module a sealed lick sensor and an infrared filter at the photodiode.

**The red light** is firmware, not board. It needs a new flag in `State`, which wl-xcon's present reader refuses, so it gets its own short design, agreed with wl-xcon.

## 3. Checks

- Tests first for every row above; each new layout check is proved by a planted fault.
- KiCad's rules at 0 errors, 0 unconnected, 0 differences between schematic and board; all board and simulation tests.
- A fresh reviewer for the circuit and one for the layout.
- On the bench: the sender dark through every order of power, reset and USB; a stop with 12 V and the recorder off; the light's level at the pump's end.

## 4. Not in it

No order. The board stays unordered until the first measurements with screen and computer have passed and the box is known.
`HelloAck.board_rev` becomes 2. Reward limits, times and the counting rule stay as they are.
