# The kiosk's camera, 2026-12-23

**Chosen by the user on 2026-12-23; not bought.** The spec asks for a USB3 global-shutter camera with an exposure output (D15, §8.2)
that holds the face and the spout tip in one view (R73). No mock-up is built (its drawings are `mechanical/mockup/`), so the distances here are assumptions.

**The camera: Teledyne FLIR Blackfly S BFS-U3-16S2M-CS,** monochrome, 1440 × 1080, global shutter, lit at 940 nm.
It is the bigger sibling of the eye tracker's camera, BFS-U3-04S2M-CS (wl-xeyes `docs/decisions.md`, 2026-12-19), so one driver
serves both, but **not one spare**. *(Corrected 2026-12-23: this said the same body, from wl-xcon's older EYE-26.)*

## Parts

Prices in euro without VAT, 2026-12-23.

| Part | Model | € | Seller, stock | When |
|---|---|---|---|---|
| Camera | BFS-U3-16S2M-CS | 340.91 | DigiKey, 35 | can be bought now |
| Signal cable, 1 m | ACC-01-3009 (4.5 m: ACC-01-3010) | 34.46 | DigiKey, 3,047 | can be bought now |
| USB cable, 3 m, locking | ACC-01-2300 | 21.10 (VAT not stated) | Teledyne, not shown | can be bought now |
| Bench lens, 6 mm, CS-mount | Leopard CS-6IR(5MP)-L | 35.84 | DigiKey, 4 | can be bought now |
| Final lens | 6 mm Edmund #33-301 (260) or an 8 mm, with a C-to-CS ring | | | after the mock-up |
| 940 nm filter | Edmund #28-788 | 197.00 | Edmund, 1 | after the mock-up |
| 940 nm light | e.g. 4 × LST1-01G01-IR03-00 | 62.68 | DigiKey, 173 | after the mock-up and the lick-sensor test |

Bought now: €432. All of it: about €920, before the light's driver and housing. The spec's §17 allows about €600.

## Why

- **Geometry assumed:** the camera 150 mm above eye height at the screen; eyes 280 mm out; spout 240 mm out, 75 mm below
  the eyes. That is about 320 mm to the eyes, and a view about 175 mm high.
- **Lens:** 3.73 mm of sensor × 330 / 175 ≈ 7 mm, so 6 or 8 mm.
- **The camera sits higher than assumed (2026-12-23).** The screen's body reaches 147 mm above the middle of its picture (maker's
  drawing), so with a plate under the camera its lens is at about 184 mm, not 150. It then looks 33° down at the eyes and
  47° down at the spout, from 335 and 353 mm. Forehead to spout needs about 22° of view: an 8 mm lens gives 26°, a 6 mm
  35°. **So 6 mm leaves room for the head to move, and 8 mm little.** The steeper view also makes a hidden spout likelier.
- **Detail:** with a 6 mm lens, a face 90 mm wide covers 571, 483 and 352 pixels at 280, 330 and 450 mm. Published
  macaque face recognition used about 80 (PMC6877703, grey), 224 (arXiv 1811.00743) and 300 (10.3389/fpsyg.2022.1047242, grey).
- **Grey is enough** for two of those three, and lets the light be invisible.
- **940 nm, not 850:** the sensor sees about 6% against 17%, but 850 nm may glow faintly red to the animals.
- **Frame rate:** 30 a second is 47 MB/s, about an eighth of USB3.

## The exposure signal into the carrier (J11)

The camera's Line 1 is an opto-isolated output, and its firmware offers `ExposureActive` as a line source (maker's pages).

- **It needs 5 V from the camera's side,** such as the PC: +5 V to CAM_IN_P; CAM_IN_N to the white wire (pin 4); the blue
  wire (pin 5) to the 5 V return. About 2.4 mA at worst, and J11 needs 1 mA.
- **The camera's own 3.3 V is not enough** (0.14 mA at worst). Taking 5 V from the carrier would defeat the isolation.
- `CAM_FRAME` is then low during the exposure.

Computed, not measured.

## Open

- **The spout may be hidden** from above by the snout or the spout's mount. If so, R73's one camera goes back to the user.
- **The 940 nm light may blind the lick sensor,** an infrared beam at the spout. Test before buying the light.
- **The driver is shared work:** wl-xeyes plans an Aravis back end for its camera interface (its XY-002), not built yet.
- **Fedora is not on the maker's list:** Spinnaker names Ubuntu only. Aravis, the open library, is the way in, probably
  built from source. Prove it first when the camera arrives.
- **Not checked:** the bench lens's fit and sharpness at 940 nm (it focuses no nearer than 300 mm); eye safety of the
  light; polycarbonate at 940 nm; which of the computer's USB ports share a controller.

## Others considered

- **BFS-U3-04S2M-CS** (€331.72): half the pixels each way, 176 across the face at 450 mm.
- **Basler ace 2 a2A1920-160umBAS** (€265.56): none in stock.
- **Basler dart daA1440-220um** (€235.24): the same sensor, none in stock, and its output (2 mA at most) is too weak for J11.
