# The kiosk's camera, 2026-12-23

> **On hold since the evening of 2026-12-23.** The user tentatively chose another camera, the Basler a2A2464-77umBAS (next section).
> Nothing below is to be bought meanwhile; the Blackfly stays as the fallback.

## The tentative choice: Basler a2A2464-77umBAS

From Basler's page (docs.baslerweb.com/a2a2464-77umbas), read on 2026-12-23. Its source holds the words "not in series
production yet", but hidden, and so do the pages of Basler's old models: they say nothing about this one.

| | Basler a2A2464-77umBAS | Blackfly BFS-U3-16S2M-CS |
|---|---|---|
| Sensor | OG05C, global shutter, 2448 × 2048, 3.45 µm | 1440 × 1080, 3.45 µm |
| Pictures a second | about 72 to 78 | 30 needed |
| Mount | C | CS |
| Exposure signal | GPIO, open collector, not isolated | opto-isolated output |
| Signal connector | M8, 6 pins | the maker's cable |

**Why:** it catches about 35% of the light at 940 nm against 6 to 7%, so it needs about a fifth to a quarter of it. That may also help
with the lick sensor. *Computed from two of Basler's figures, not stated by Basler:* the peak is 85% (its EMVA overview, OG05C), and its
curve for this sensor stands at 0.41 of the peak at 940 nm.

- **Lens: about 8 to 8.5 mm,** such as Edmund #27-553 (C-mount, about €440, an estimate), at about f/5.6. From wl-xcon's session's lens
  plan of 2026-12-23, its views and blur recomputed here; all from the assumed distances below, nothing measured. The bench lens below
  does not fit: a CS lens does not focus on a C-mount.

  | Lens | View, high | 90 mm face at 335 / 450 mm | Holds face and spout |
  |---|---|---|---|
  | 6 mm | 61° | 476 / 353 pixels, as the Blackfly | always |
  | **8.5 mm** | 45° | 679 / 502 pixels | always, with about 10° to spare |
  | 12 mm | 33° | 969 / 715 pixels | only a still head, nearer than about 380 mm |

  At f/5.6 and 300 to 490 mm the 8.5 mm blurs by 2.5 pixels at worst, the 12 mm by 5; stopping the 12 mm down to f/14 costs much light.
- **Light:** the plan needs about 6 W/m² at the face for 5 ms exposures. The level is the user's decision, with eye safety checked.
- **Lick sensor:** the plan expects the lamp to blind a plain infrared beam, and suggests a receiver for light flickering at 38 kHz
  (Vishay TSSP58038), shaded. Test it before buying a lamp.
- **Data:** the full picture at 30 a second is 150 MB/s, three times as much. Tried with simulated pictures on 2026-12-24: the camera
  program takes it as it is, with 690 MB of memory and no slower recognition, so nothing needs to be cropped. Kept pictures are larger;
  `pictures.reward_half` in its settings keeps a reward's at half width and height.
- **Into J11, with no change to the board:** 5 V from the PC's side to CAM_IN_P; the camera's pin 4 (Line 2) to CAM_IN_N; its pin 6 to
  that 5 V's return. No output of this camera is isolated, so J11's own optocoupler does it. Basler's drawing shows how it switches
  (docs.baslerweb.com, "Circuit Diagrams", ace 2, GPIO output):
  - **Line on:** about 2.6 mA at worst in J11's LED, which needs 1 mA. The camera's own 3.3 V would not be enough.
  - **Line off:** nothing flows. The pull-up inside (3.3 V, about 650 Ω) sits behind a diode that blocks the 5 V.
  - **Set Line 2 as output, its source to Exposure Active, and `LineInverter` on.** `CAM_FRAME` is then low during the exposure, as with
    the Blackfly. Without the inverter it is low between exposures.

  Computed, not measured. Check both levels and the direction on the bench.

**Before it is decided:**

1. Stock, a delivery date and a price from a seller. wl-xcon's session saw about €509 in a search result, and 18 in stock at a US dealer.
2. Whether an infrared filter is fitted: none is listed for the mono model, and the color model's page does list one.
3. Which software reads it. Two ways, neither tried with this camera:
   - **Aravis,** the open library. No report either way was found. By wl-xcon's session's reading, 0.9 has an open bug that stops a Basler
     USB camera after one picture, and 0.8 is reported to work.
   - **pylon, the maker's own.** Tried on 2026-12-23 in Fedora 44 containers (x86_64 and ARM), though Basler names only Ubuntu and
     CentOS: its Python package, pypylon 26.11, installs, finds its USB part with no library missing, and took 300 pictures of 2448 ×
     2048 from pylon's own simulated camera at the 30 a second asked for, none lost or out of order, with about a quarter of one
     processor core. That proves nothing about USB, the exposure signal or the real camera. A real one also needs Basler's udev rules.
     The license is free of charge for running Basler's cameras, on any number of computers, but forbids passing pylon on, and sets terms
     for programs built with it. **Code that calls pylon stays in a private lab repository** (the
     user, 2026-12-23, as wl-xcon's session reports it); this repository keeps only the camera interface.
     The C++ kit (pylon 26.11, tar.gz, from Basler's website) was tried the same day: a throwaway reader behind our camera interface
     compiled in Fedora 44 for x86_64 and fed the program's own picture thread. All 183 numbered pictures arrived, and five that were
     made to fail were each logged as not whole. That was on an emulated processor, at 28 of the 30 a second asked for, so it says
     nothing about speed. The simulated camera gives no time stamps and cannot be unplugged; both wait for the real one. Basler's manual
     lists for this model a time stamp at the exposure's start. The plan is one shared, optional reader for the kiosk's and the behavior cameras.
4. That the lens covers 2/3 inch and is sharp at 940 nm, and that the filter does not darken the edges of so wide a view.

## The fallback, as chosen earlier on 2026-12-23

The spec asks for a USB3 global-shutter camera with an exposure output (D15, §8.2)
that holds the face and the spout tip in one view (R73). No mock-up is built (its drawings are `mechanical/mockup/`), so the distances here are assumptions.

**The camera: Teledyne FLIR Blackfly S BFS-U3-16S2M-CS,** monochrome, 1440 × 1080, global shutter, lit at 940 nm.
It is the bigger sibling of the eye tracker's camera, BFS-U3-04S2M-CS (wl-xgaze `docs/decisions.md`, 2026-12-19), so one driver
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
- **The driver is shared work:** wl-xgaze plans an Aravis back end for its camera interface (its XY-002), not built yet.
- **Fedora is not on the maker's list:** Spinnaker names Ubuntu only. Aravis, the open library, is the way in, probably
  built from source. Prove it first when the camera arrives.
- **Not checked:** the bench lens's fit and sharpness at 940 nm (it focuses no nearer than 300 mm); eye safety of the
  light; polycarbonate at 940 nm; which of the computer's USB ports share a controller.

## Others considered

- **BFS-U3-04S2M-CS** (€331.72): half the pixels each way, 176 across the face at 450 mm.
- **Basler ace 2 a2A1920-160umBAS** (€265.56): none in stock.
- **Basler dart daA1440-220um** (€235.24): the same sensor, none in stock, and its output (2 mA at most) is too weak for J11.
