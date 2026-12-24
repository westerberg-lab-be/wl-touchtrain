# wl-touchtrain — cage-side touchscreen kiosk, design spec

**Written 2026-12-06.** The kiosk's hardware, and the software that makes that hardware a
`kiosk`-class member of the wlx stack. This answers wl-xcon S13 §6 item 2
(`wl-xcon/docs/superpowers/specs/2026-08-31-S13-kiosk-design.md`) and backlog XC-107.

Every claim below about another repository was checked by opening that repository's own files
and reading the passage relied on, or was given today by that repository's own working session
in reply to a question from this one, and says so. Nothing here has been bought, built or
measured: see §15.

**Marking.** **(PI)** is a decision the PI made on 2026-12-06 in this design's brainstorm.
**[call]** is a choice this design makes on the PI's behalf, open to correction. A question
for another repository is an **ask**. An ask is not a ruling until that repository makes it.

---

## 1. What this is

It is a touchscreen station that bolts onto a standard rhesus quad cage. While staff have a
session open, any member of the group living there can walk up and do wl-xtasks tasks run by
wl-xcon, answering by touch instead of gaze. A camera identifies each animal by face. A trial
starts only once one animal is confirmed, so every trial and every dose belongs to a named
animal. Reward comes from wl-juicer, and every timed line lands on one hardware clock.

It serves four purposes at once **(PI)**, and the design must not trade one away for another:

- **Pre-rig training**: animals learn task structure at home before chair and rig work.
- **Data in its own right**: kiosk behaviour is analysed, so timing and records must reach
  rig standards rather than enrichment standards.
- **Enrichment and welfare.**
- **Fluid earning**: animals are on fluid control, and kiosk fluid counts toward the same
  daily floor as rig work (S13 §4, REW-08).

### 1.1 What makes it unlike the published systems

The XBI and its successors, Mymou, the Vanderbilt KS-1 and the Yerkes stations (survey in §4.1)
each do some of this. None does it with:

- a **hardware clock**: touch, display, reward command, reward delivery, lick and camera
  frames are all on one recorder's timebase;
- **per-animal fluid accounting in a social group**, with evidence for *received* rather than
  *commanded* water. wl-works' water spec requires this (§3.3).

That second requirement is what drives the spout design (§9).

---

## 2. Decisions taken in the brainstorm (PI, 2026-12-06)

| # | Decision | Alternatives heard |
|---|---|---|
| D1 | Purpose: pre-rig training, standalone data, enrichment **and** fluid earning | any subset |
| D2 | Animals are **socially housed** (a group in a standard rhesus quad cage) | single, pair |
| D3 | Identity by **camera face-ID**, starting from a published/external macaque model and fine-tuned | RFID implants, both, gated compartment |
| D4 | Sessions are **staff-started** | scheduled windows, always-on |
| D5 | Animals are **on fluid control**; each dose is credited to the identified animal | ad lib |
| D6 | **One cage session** holds several animals. wl-xcon leads the welfare/session redesign this needs, in parallel and outside this repo (§3.4) | interleaved per-animal sessions; defer |
| D7 | **No trial until identified**: the screen waits until face-ID confirms one animal | run and label unknown; generic task for unknowns |
| D8 | **One prototype** first | 2–4, fleet |
| D9 | Hardware budget **$2–6k**, wl-juicer excluded | <$2k, >$6k |
| D10 | Mount: an **adapter plate replaces one removable quad-cage panel**, and the kiosk body bolts to it from outside (KS-1 style) | hang-on front, docking cart |
| D11 | Touch panel: **Beetronics 19TS7M**, 19.5″ PCAP, sealed IP65/IK08 metal monitor, chosen over the Elo 2094L open frame after cost research | Elo 2094L + front pane, IR frame, SAW |
| D12 | Compute: an **x86 mini-PC host plus a separate Raspberry Pi recorder**, the reduced sync module running wl-xsync unforked | single Pi 5; PC + new USB timer |
| D13 | Host: **a PC the lab builds** (Ryzen 5 9600, NVIDIA RTX 5050 8 GB, micro-ATX; parts in `spike/phase0/README.md`) running **Fedora 44**, to be proven first in a throwaway spike (§13, Phase 0). *Changed 2026-12-23 by the user; it was the Minisforum UM890 Pro (Radeon 780M), and the card an RTX 3050 6 GB until later that day* | Minisforum UM890 Pro; Ubuntu 26.04; DeskMini X600 |
| D14 | Reservoir measured by **wl-juicer's mass module** (designed, not built). *The kiosk's weighed drip catch was dropped on 2026-12-24 by the user (R121): the tray only drains* | the kiosk's own load cells; reservoir only |
| D15 | Face camera: **machine-vision camera with a hardware exposure output** wired to the recorder | Pi Global Shutter camera; USB webcam |
| D16 | **Local status light** as proposed in §10 | add a buzzer; two states |
| D17 | **Enrollment runs under staff-asserted identity**: while staff watch, a person asserts from the tablet console who is at the kiosk, and that assertion gates trials and credits doses, recorded as *staff-asserted*, not *camera* | unattributed reward; no reward during enrollment |
| D18 | **No cage sessions with animals until wl-xcon's multi-animal session redesign is built.** Bench work (Phases 0–3) proceeds meanwhile | one animal per session as an interim; a local-only cage session |
| D19 | **The kiosk moves between cages**: one adapter plate per cage, quick-disconnect cabling and fluid, re-calibration at each install, face-ID enrollment per group | fixed to one cage |
| D20 | The lab's existing **ECD approval covers** automated fluid earning under fluid control, in a social group, with a home-cage camera | amendment needed |

---

## 3. Constraints from the rest of the lab

### 3.1 wl-xcon (S13; and the `xcon` session's reply of 2026-12-06)

- **Wired touch, not a tablet.** The response path must not cross a network (S13 §3; TSK-46).
- **Touch reaches the record as the `RESPONSE_TOUCH` event code** (S2 §5.1), strobed to the
  session's sync clock. The `xcon` session confirmed today that it also wants raw evdev events
  with kernel timestamps kept as the touch's own record. A touch input device does not exist
  yet. Its form (Hardware/Simulated/Absent, sample type, record fields) is a wl-xcon design.
- **Display.** `wlx-display` is Rust on Vulkan (`ash`).
  - It is timing-valid only in `direct` mode, which uses `VK_KHR_display` with no compositor.
  - Pacing uses `VK_EXT_present_timing`, falling back to the vblank counter via
    `VK_EXT_display_control`, then to the clock.
  - It has been proven only on an NVIDIA RTX 4080 SUPER (Fedora). On anything else, run
    `wlx-display list` and first-light; "I wouldn't buy on a spec sheet" (`xcon`).
  - 60 Hz is fine.
- **Sync.** wl-xcon asks for its session number over wl-sync's routes: `GET /session`,
  `POST /session/open` and `POST /session/close`, with a bearer token and
  `--sync-box HOST:PORT` (XC-460, merged). If the kiosk's recorder serves the same routes,
  wl-xcon needs no change.
- **Absent is a first-class device state** (S6 §6). A task needing gaze or stimulation is
  refused on a kiosk.
- **Python.** wl-xcon pins Python `>=3.11,<3.13` (`wl-xcon/wl.yaml`). Fedora 44's system
  Python is newer, so the kiosk host runs a pinned 3.12 interpreter. **[call]**

### 3.2 wl-xsync, formerly wl-sync (the `wl-sync-1d` session's reply, read at its main 9a5fc30)

- **Hardware.** A Raspberry Pi (CM5 on the rig) with RP1 PIO capture, and no MCU.
- **Fixed pin allocation.**
  - Event codes are 16 data bits on GPIO0–15 with the strobe on GPIO16. The PIO program
    hard-codes `in pins, 16` (`wl_sync/pins.py`; `wl_sync/rp1/program.py`).
  - **Reuse without forking:** wire 8 code bits to GPIO0–7, tie GPIO8–15 low, and put the
    strobe on 16. *That was how to reuse the recorder with fewer bits, not a requirement for
    fewer bits. This design drives all 16, because wl-xcon's vocabulary needs them (§6.2).*
  - `GPIO_MAP` names the roles: `barcode_out` 17, `pd1_comp` 20, `pd2_comp` 21, `rwd_cmd` 22,
    `rwd_dlvr` 23, `stim_trig` 24, `acc_trig` 25, `cam_frame_eye` 26, `cam_frame_beh` 27.
  - Edge capture covers 20–27 only. 18 and 19 are spare and uncaptured (`wl_sync/pins.py`,
    `EDGE_PINS`).
- **Separate the recorder from a busy host.** PIO timestamps are hardware, but the 16-word RX
  FIFO holds about 8 strobes before the drain must run. A host doing display and face-ID can
  lose codes. If the two share a machine, run the bench-day flood test under real load.
- **Session identity.**
  - The id is `YYYY-MM-DD_NN`, with no subject in it.
  - The session-identity spec defines a session as one animal's visit and lists "a session
    folder holding two animals' records" as an anti-goal
    (`wl-sync/docs/superpowers/specs/2026-10-18-session-identity-design.md` §2).
  - The routes hold one open session at a time.
- **The barcode** is unnecessary while a single recorder captures everything. Keep
  `barcode_out` on a connector as insurance.

### 3.3 wl-works (lab-host spec §5; the `wl-works-e1` session's reply)

- **Polling, never pushing.** The kiosk is a lab host: it cannot initiate a connection to
  wl.works, which polls `GET /health` and `GET /sessions?since=<cursor>`
  (`wl-works/docs/superpowers/specs/2026-10-11-what-wl-works-gives-a-lab-host-and-a-workstation-design.md`
  §5.1).
- **Each listed session carries** a subject (rig name), a session name, start, end, fluid
  commanded, the reservoir at start and end, and a verdict.
- **A dead kiosk alerts nobody.** "Only a light at the cage can report that" (same spec §5).
- **Water is water *received*.** A commanded figure must never reach a water entry, and a
  group's reservoir drop is no single animal's.
- **Settled 2026-12-07: one kiosk session, several animals.** wl-works' design of that name
  (`wl-works/docs/superpowers/specs/2026-12-07-one-kiosk-session-several-animals-design.md`,
  on wl-works' `origin/main` at `211e86a9`, first read at `0b4e6060`; approved by the
  PI as written) answers the brainstorm this section used to call open. It is designed, not
  built: "Nothing on any side touching wl.works is built" (its header).
  - **The record.** One ELN session per (kiosk session, animal, lab day), siblings found by the
    kiosk session (its §3, approach A, chosen; its R1, relayed from wl-xcon).
  - **The water.** A dose counts as received by the animal the camera sees drink it
    (`seen_drinking`); if no confirmed animal is seen drinking it, it is credited to the animal
    that earned it (`credited_to_earner`). Both reach wl.works as received, marked (its R2), and
    both count toward the daily water: the PI chose that over the recommendation (its answer 2).
  - **The reservoir** is reconciled per kiosk session per lab day, never per animal (its R5). A
    verdict that disagrees, or is missing, is shown beside each animal's water, not held (its
    answer 3).
  - **Filing** is as the animal drinks: at most one change every 15 minutes (its answer 4),
    applied per (animal session, mark), with a final entry when the listing closes the
    animal's day (its §5.1).
  - **Who judges.** wl-works makes face recognition, the per-dose drinking judgement and the
    reservoir reconciliation non-goals of its own, "wl-touchtrain's and wl-xcon's" (its §2,
    citing our §9.2), and consumes one mark per figure through wl-xcon's listing. wl-xcon's
    design (*One kiosk session, several animals*, its §5.5, on wl-xcon's branch `kiosk-design`
    at `4de1b603`, not merged when read) puts the per-dose answer on us: "Whether that comes
    from the kiosk camera's view of the spout, a separate spout camera, or a lick sensor with
    face ID is `wl-touchtrain`'s to say. wl-xcon consumes one answer per dose." **So this
    kiosk owes one "who drank it" answer per dose, not only the signals** (§9.2 is updated to
    match). **The user chose, 2026-12-07 (R73): the kiosk camera's view of the spout** (§8.2).
  - **What wl-works asks** (its §9, addressed to wl-xcon and wl-touchtrain, its fields
    wl-xcon's): the per-animal-day and per-session-day listing fields; that a session is listed
    again when any figure changes; which mark a person-assigned unattributed dose carries;
    whether a reported running total can fall; and the lab-host protocol's Appendix C text.
    **wl-xcon answered on 2026-12-07** (recorded at `211e86a9`): an unattributed dose carries a
    third mark, `unattributed`, in no animal's figures, and **attributions are final**: no dose
    is assigned afterwards, and a person who knows who drank one types kiosk water for that
    animal. A received total never falls by design. The PI's idea of sending a disputed
    reward's camera frame to wl.works for a person to assign is queued there as a brainstorm,
    not designed; if built, the frame would come from this kiosk's camera.
  - **Our reading, not theirs:** the measurement this kiosk is built to make, how often a
    delivered dose is not drunk (§9), now bounds how often a `credited_to_earner` dose is
    water the animal never received.

### 3.4 The multi-animal session is not designed here

D6 changes wl-xcon's welfare model, wl-xsync's session identity, wl-preproc's one-animal
assumption and wl-works' record. That project is led from wl-xcon with the PI; the `xcon`
session holds the brief, sent 2026-12-06, and wl-xcon's design of it is on its branch
`kiosk-design` at `4de1b603`, not merged when read (§3.3). **Since 2026-12-07 wl-works' side is designed**
(§3.3); the session's shape (one kiosk session, several animals, its R1) and the meaning of a
kiosk dose (its R2) were ruled by the PI on 2026-12-06 in wl-xcon's session.

**This hardware is designed to serve any outcome.** It delivers per-trial identity, and
per-dose evidence of who was at the spout, all on the recorder's clock. Nothing in §§5–12
depends on whether a session holds one animal or many.

### 3.5 wl-juicer (its spec; the `wl-juicer-c1` session's reply)

**Dose input.**
- One rising edge is one 50 µL dose; pulse width carries nothing.
- The input stage is BNC → 100 Ω → BAT54S → 3.6 kΩ → TLP291(Y,E) LED (phototransistor, 100 kΩ collector load into a 74HCT14; wl-juicer's generator), about 1.03 mA at 5 V
  (`wl-juicer/docs/superpowers/specs/2026-09-12-wl-juicer-design.md` §2.1, §4.1).
- **Drive:** 5 V logic through 100 Ω, never straight from 3.3 V. Pulses ≥ 1 ms.
- **Rates:** at least 50 ms LOW after each dose completes. The queue holds 15 and saturates.
- **A boot glitch is a real dose.** The line must be LOW from power-up through every
  host/recorder boot.

**Witness.**
- An opto that sinks the line: LOW means armed and idle. A HIGH of about 300 ms (296.3 ms on wl-juicer's clock, since its Step 9n) is one dose,
  with the rise at rotor onset and the fall at completion. A HIGH ≥ T_fault means fault, off
  or unplugged.
- **The pull-up is ours and it is required**: 10 kΩ recommended (wl-juicer §2.3 leaves the value to the recorder side; the floor is computed from its witness opto), to 3.3 V
  or 5 V (§2.2–2.3).
- Decode with `wl_juicer/witness.py`, not an edge counter.

**Status UART.**
- One-way, 115200 baud, through an isolator whose host side we power (`STATUS_VCC_ISO`). It
  accepts 3.3 or 5 V. The connector is not yet chosen.
- **It is never evidence of delivery.**

**Mass module.**
- Twin bottles on load cells, battery powered. It reports **mass delivered since tare** on
  one ±5 V analog line: +0.1 V means 0 g, +5.0 V means 500 g, and negative volts carry status
  (`2026-09-19-wl-juicer-mass-module-design.md` §3.3).
- One dose is about 0.49 mV.
- It is **designed, not built**.

**Fluid path.**
- PE delivery line, 1.6 mm ID; a vented reservoir.
- **The spout must be plastic (PEEK/PP), not stainless.** A metal spout on a metal cage would
  bypass the stainless union that is the fluid column's only drain (juicer §8.1).
- Calibrate gravimetrically in the installed tubing (§9).

**Attribution.** Credit a dose to whoever is at the spout at its **witness** edge, not its
request edge. Do not issue a new dose while earlier ones are unwitnessed.

### 3.6 wl-stack and wl-orchestrator

- **Machine class `kiosk`**, roles "`host`, `sync` expected; wl-touchtrain decides"
  (`wl-stack/docs/naming.md`). **This design confirms both roles:** `wl-kiosk0-host` and
  `wl-kiosk0-sync`. *(Changed 2026-12-23 to the lab's naming of 2026-12-19, in the same file. They were `wl-kiosk-host0` and
  `wl-kiosk-sync0`.)*
- Hosts are entries in `wl-stack/hosts.yaml`. `tag:wl-kiosk` is PI-owned (`catalog/tailscale.md`).
- **Time:** the kiosk host takes time by NTP from Yosemite, `198.18.77.1`, the lab's clock on the isolated lab
  network, and serves the recorder (§7). *(Changed 2026-12-23: this said `time.wl.works`, which is now the
  rented internet server and world time only; wl-time, lab time build-out design §4.1 and §4.7.)*

### 3.7 Place

- KU Leuven, Belgium: ethics approval is the **ECD's**, not an IACUC's.
- The central facility's caretakers clean cages; the lab does training and fluid control
  (`wl-handbook/src/09-animal-care-and-welfare.md`).
- The quad cage's maker, panel dimensions and wash process are **not documented anywhere in
  the lab's repositories** (§15).

---

## 4. Approaches considered

### 4.1 Prior art (literature survey, 2026-12-06)

| System | Screen / touch | Mount | Compute | Reward | ID |
|---|---|---|---|---|---|
| DPZ XBI (Calapai 2017, PMC5352800) | Elo 1537L 15″ SAW | Replaces a cage side panel; 26 cm funnel | Mac mini, MWorks | Verderflex peristaltic; spout 24 cm from screen | video (offline) |
| XBI 2022–23 (Hansmeyer 2023; Calapai 2023) | Elo 1537L SecureTouch | Front of a test compartment | MacBook Air + Teensy | 2 peristaltic pumps | photo per trial |
| LXBI (Cabrera-Moreno 2022, PMC9745322) | Elo 1537L | Custom frame | 2× Pi 3B+ | 2 peristaltic pumps | CNN on face, 98.7% |
| KS-1 (Womelsdorf 2021, PMC8426617) | Elo 2094L 19.5″ | Replaces an apartment-cage panel via a ring | 2× NUC + SynchBox | metering pump + pellets | none (animals separated) |
| Mymou (Butler & Kennerley 2019, PMC6877703) | 10″ tablet | Holder outside the bars | Android + Arduino | Ismatec peristaltic | face-ID 98.9%, 285 ms |
| Yerkes (Gazes 2013) | 3M 15″, 15 cm behind a panel | In the enclosure wall | PC | pellets | RFID ring round a 5 cm arm hole |
| IISc (Jacob 2021, PMC8676323) | Elo 15″ PCAP | Flush in a wall | PC, MonkeyLogic | peristaltic + **drain pipe** + chin rest | animals isolated |

**Lessons adopted:**
- a funnel fixing distance and admitting one head at a time;
- the spout at a fixed place;
- a drain so spilled juice cannot be licked;
- flushing lines with hot water after every session (DPZ);
- an aperture no larger than the screen (Kar lab, arXiv:2401.03727);
- ≤ 12 V anywhere an animal can reach (XBI);
- timestamp the touch, and check stimulus onset with a photodiode.

**No paper reports its own touch latency, so we measure ours.**

### 4.2 The choices, and why the rest were dropped

- **Mount (D10).**
  - Hang-on units rattle and leave the geometry loose.
  - A docking cart varies its alignment at every docking.
  - The panel adapter is rigid and repeatable, and it keeps electronics out of the cage.
- **Touch (D11).**
  - SAW is **end-of-life at Elo** (last order 30 Jan 2026, PMB 809), poor when wet, and its
    Linux driver injects through uinput, so its timestamps are not kernel time.
  - An IR frame senses in the air above the glass, where juice, drips and hair sit.
  - Between the two PCAP candidates, the PI chose the sealed Beetronics over the Elo open
    frame. It costs control: glass thickness, touch report rate and touch-through are
    unpublished and must be measured (Phase 0). It buys a sealed, impact-rated front
    without our own sealing work.
  - Zytronic (thick-glass PCAP) is being wound down (Feb 2025) and is excluded.
- **Compute (D12, D13).**
  - A single Pi 5 risks lost codes (§3.2), and its Vulkan direct-display timing is untested.
  - A PC with a new USB timer abandons wl-xsync.
  - **The host is a built PC with an NVIDIA card (D13, 2026-12-23),** the make `wlx-display` is proven on (an RTX
    4080 SUPER, driver 615.71.09). That driver lists the RTX 5050 (PCI ID 2D83), but the engine has not
    run on one: Phase 0 measures. Its board, an ASUS Pro WS B850M-ACE SE, has a 10 Gb
    and a 2.5 Gb port, remote management on a third, and a spare x4 slot for one more; and it is larger and warmer than the mini PC.
  - On the UM890 Pro, the earlier choice: RADV supports `VK_KHR_display`, `VK_EXT_display_control` and (from
    Mesa 26.1) `VK_EXT_present_timing` on the 780M (docs.mesa3d.org `features.txt`;
    relnotes 26.1.0). Fedora 44 ships Mesa 26.2.8; Ubuntu 24.04 HWE stops at 25.2.8.
    **These are driver claims, not measurements**: Phase 0 measures.
- **Session (D6):** see §3.4. The interleaved per-animal alternative is recorded for the
  wl-xcon design.
- **Weighing (D14).** Using wl-juicer's mass module keeps one lab mechanism, at the cost of
  waiting on its build. The kiosk's own reservoir load cell was the cheaper alternative and
  is the fallback if the module slips (§15).
- **Camera (D15).** A webcam is timed only by the host, which is the weakest evidence for "who
  was at the spout at the witness edge". The Pi Global Shutter camera would put frames on the
  wrong machine for inference.

### 4.3 How the host's events reach the recorder [call]

The mini-PC has no digital outputs, and wl-xsync captures codes from wires. Three ways were
considered:

1. **A USB microcontroller bridge on the recorder's carrier board** (chosen).
   - An RP2040-class MCU enumerates as a USB device on the host.
   - It drives the 16 code bits, the strobe and `rwd_cmd` straight onto the recorder Pi's GPIO
     on the same board.
   - USB full-speed adds about 1 ms of transfer latency and jitter. §6.4 removes most of it
     offline.
2. **A commercial USB DIO (LabJack T4 class, about €300).** No firmware to write, but similar
   USB latency, an extra box, and no home for the scale and light duties below.
3. **Network time only (PTP between host and recorder), no strobes.** This contradicts S2
   §5.1's code-as-route-to-the-clock, and the UM890's Realtek NICs do not do hardware PTP
   (written for the earlier host, D13).

The same MCU also takes three jobs the recorder Pi cannot, because unforked capture spends
GPIO0–16, which on a Pi 5 header includes its I²C, SPI and UART pins:

- it reads the scales (§9.3);
- it drives the status light (§10);
- it supervises the dose line at boot (§8.1).

---

## 5. The station

### 5.1 Physical layout (side section, cage wall at left)

```
 inside cage │ adapter plate (stainless, stays with cage)
             │┌──────── front module (stainless, ≤12 V) ────────┐   ┌──── back box (outside reach) ────┐
  animal ──▶ ││ funnel, aperture ≤ screen    camera ▣ (window)   │   │ PC host     │ CM5 IO + carrier   │
             ││  ~28 cm eye→screen      ┌────────────┐           │   │ PSUs        │ (recorder + MCU)   │
             ││ PEEK spout ═╗ IR lick ⟂ │ Beetronics │           │──▶│ wl-juicer   │ BNC/status panel   │
             ││ drip tray ▼ ║           │ 19TS7M     │           │   │ mass module (2 bottles)          │
             ││ drain → cup             └────────────┘ ◉photodiode│   └──────────────────────────────────┘
             │└ (outside reach)                                   ┘    status light ● on top, room-facing
```

### 5.2 Units

- **Adapter plate.** It replaces one removable quad-cage panel and carries the aperture, the
  bolt pattern and nothing powered. **One per cage the kiosk visits (D19).** It stays with its
  cage, so the cage can go through its wash process without the kiosk. [call]
- **Moving (D19).** The front module and back box travel together on a wheeled cart with a lift
  (the KS-1 used a scissor-lift cart), and mate to any plate by one standard interface. Cabling
  between them is permanent. The fluid line's spout end uses a quick-disconnect fitting. Each
  install repeats gravimetric calibration (§9.1). [call]
- **Front module.** The funnel, screen, spout, lick sensor, drip tray, camera window and
  photodiode. Stainless 304/316 sheet. **Nothing above 12 V** (the XBI lesson). *The screen's own supply gives 19 V;
  it also takes 10 to 36 V (maker's datasheet, 2026-12-23), so it is fed 12 V instead.* The aperture
  is no larger than the screen's active area, and is shaped so one head fits at a time.
- **Back box.** Everything mains-fed or valuable: host, recorder, PSUs, wl-juicer, the mass
  module's bottles, BNC and status panel. It is outside the animal's reach. It is a commercial
  IP-rated enclosure that rides on the transport cart (D19). The carrier's dose, witness,
  barcode and mass jacks are SMA; four short cables take them to BNC bulkheads in the box's
  wall, which are what people plug into (ruling R76). **Each bulkhead's shell is insulated from
  the panel**: it is the carrier's DGND, and a metal box is earthed.
- **Status light.** On top, facing the room (§10).

### 5.3 Geometry

- **Eye to screen about 28 cm**, set by the funnel (XBI 28–32 cm; Sacchetti about 28 cm).
- The 19.5″ 16:9 panel then spans about **75° × 46°**. wl-xcon tasks are in degrees (S4), so
  the kiosk's geometry is declared, not assumed.
- **The spout sits on the funnel's centreline below the screen, at the drinking position**, so
  a drinking animal faces both the camera and the screen. Its exact place is set on the
  mock-up (Phase 2), not on paper.

---

## 6. The reduced sync module (role `sync`, host `wl-kiosk0-sync`)

### 6.1 What it is

A **Raspberry Pi 5** with NVMe storage, plus **one custom carrier board**, the "touchtrain
carrier". It is designed in KiCad 10 from Python generators, as wl-juicer and wl-sync are, and
follows the lab board order of operations (`wl-shook/docs/lessons-for-future-projects.md`):
spec → part selection → footprint checks → schematic, ERC and netlist contract tests →
placement → routing → DRC → procurement check → bring-up.

It runs `wl-xsync record`, **unforked**, with its session endpoint. Pi 5 rather than CM5 is a
[call]: it is one prototype, and a CM5 carrier is a later step if a fleet follows.

**Ruling R65 (2026-12-07) supersedes the platform above:** the recorder is a CM5 (`CM5004000`)
on the official CM5 IO Board, its NVMe SSD in the IO Board's M.2 socket, as wl-sync's rig box;
the carrier stays a HAT+ on the IO Board's 40-pin header (`hardware/carrier/floorplan.md` §2).

### 6.2 Kiosk GPIO map

| GPIO | Role (wl-xsync name) | Source | Note |
|---|---|---|---|
| 0–15 | `evt_d0`–`evt_d15` | bridge MCU | **full 16-bit codes**: wl-xcon's vocabulary needs them (`TaskEvent` 256–4095, `TRIAL_NUMBER` escapes from 0x8001; S2 §3) |
| 16 | `evt_strobe` | bridge MCU | |
| 17 | `barcode_out` | recorder → carrier connector | insurance only (§3.2); also the MCU's "recorder alive" input (§10) |
| 20 | `pd1_comp` | photodiode comparator | screen-corner patch |
| 22 | `rwd_cmd` | bridge MCU (copy of the dose drive) | reward commanded |
| 23 | `rwd_dlvr` | wl-juicer witness, through the front end | reward delivered; 10 kΩ pull-up to 3.3 V |
| 24 | **`lick`** (needs naming; slot today named `stim_trig`) | IR lick sensor, conditioned | |
| 25 | **`scale_drdy`** (needs naming; slot today named `acc_trig`) | ADC data-ready, wired directly (also to the MCU) | one edge per scale sample (§9.3) |
| 27 | `cam_frame_beh` | face camera exposure output, opto-isolated | |
| 18, 19, 21, 26 | spare | | |

**Ask of wl-xsync:** make `GPIO_MAP` per-board configuration rather than a constant, with a
kiosk board defining `lick` on 24 and `scale_drdy` on 25. The `wl-sync-1d` session called this
"a small change, but it is wl-sync's to make", and offered to take it to the PI. Without it,
the log header's `gpio_map` would misname both lines; that is the "right about the model,
wrong about the board" failure its `pins.py` names. **Fallback** if the ask is refused: leave
both lines uncaptured and lose lick and scale timing on the clock. That is a real loss for
§9, so the ask is worth making.

### 6.3 Front ends

- **Every inbound line** uses the lab's front end: 100 Ω → BAT54S clamp → buffer.
- **Witness:** as above, plus the required 10 kΩ pull-up (§3.5).
- **Camera exposure output:** through an opto, as wl-sync's frame-time inputs do.
- **Photodiode:** a comparator with hysteresis and an adjustable threshold, because the GPIO
  reads a digital edge. *As built (2026-12-07):* simulated, both `PD_COMP` edges follow the
  light by **4.3–5.7 µs** at the 2.3 m cable (5.7 µs at 2 µA, 4.3 µs at 10 µA), equal each
  way, and about 11.6 µs at the 25 m limit. That is a fixed per-rig delay, not a budget
  (`hardware/part-selection.md` §16.4; `hardware/spice/pd_comp.cir`, `tests/test_spice_pd.py`).
  The bench measures it (`docs/bench-day.md` step 17).

### 6.4 Clocks, and putting host events on the recorder's clock

The recorder's PIO count is **the** clock. Host-side times (evdev touch stamps, Vulkan present
times, face-ID frame metadata) live on the host's `CLOCK_MONOTONIC`.

**Every strobe the bridge emits is also logged on the host with its host send time.** Offline,
a linear fit of recorder stamp against host send time over all strobes in a session gives a
host→recorder clock map. Its residual is the USB jitter, and averaging over hundreds of codes
removes most of it. Touches are then placed on the recorder clock **from their evdev kernel
stamps**, not from the arrival time of their code. The `RESPONSE_TOUCH` code stays as wl-xcon
wants it, and also serves as a check on the fit. [call; the record fields are wl-xcon's to
design, §14]

**Who writes the fit (2026-12-23): wl-xpreproc. Planned there, not built yet**, so this repository has no
`clockmap.py`. Until it exists, `RESPONSE_TOUCH`'s strobe is a touch's only time on the recorder's clock. Averaging
removes the jitter but not a constant send delay, which would shift every touch alike, so the bench measures it
(`docs/bench-day.md`).

### 6.5 The bridge MCU (on the carrier)

- **Part:** RP2040 or RP2350 class, with USB device to the host. Count the pins before choosing:
  16 code bits + strobe + `rwd_cmd` + dose enable + ADC bus + light + witness copy +
  barcode-in may push past an RP2040's 30 GPIO toward an RP2350B (48). [call; builder picks the part]
- **To the recorder:** 16 code bits, strobe, and `rwd_cmd`, all 3.3 V straight to the recorder
  GPIO on the same board.
- **Dose output to wl-juicer:**
  - A 74AHCT/74HCT buffer to 5 V through 100 Ω to the dose line's SMA jack, and by its cable
    to the dose BNC on the box (§3.5; ruling R76).
  - **The buffer's output enable is held off by a pull-resistor** until the MCU, running
    validated firmware, enables it.
  - The buffer input has a pull-down.
  - Result: power-up, MCU reset, Pi boot and host boot all leave the line LOW (§8.1).
- **Host protocol:** a small framed command set with sequence numbers: `code(n)`,
  `dose(k)`, `heartbeat`, `session(open|closed)`, plus a scale-sample stream. **Published by this
  repo as an interface note** (§14).
- **Who owns the USB device on the host [call]: wl-xcon.** Only one process can open the port,
  and the clock map (§6.4) needs the send time stamped by whoever writes to USB. So wl-xcon
  implements the published protocol as its DIO "Hardware" form, stamps and logs each strobe's
  host send time in its own record, and sends the heartbeat and session state. A heartbeat
  therefore proves wl-xcon is alive, not some helper. wl-xcon does **not** import this repo:
  it builds against the interface note, so no `requires` edge points at wl-touchtrain. This repo
  ships the firmware, the note, and a bench-only client (`wl_touchtrain.bench`) that must not run
  while wl-xcon does.
- **wl-xcon accepted this (the `xcon` session, 2026-12-06), subject to the PI approving this
  spec.** The port becomes `dio.Card`'s first hardware form. The interface note must meet its
  conditions:
  1. **Versioned.** The MCU reports a protocol version at connect, and wl-xcon refuses an
     unknown one.
  2. **One host clock [call].** Code send times and touch stamps are both on
     `CLOCK_MONOTONIC`. wl-xcon sets the touch device's evdev clock with
     `EVIOCSCLOCKID(CLOCK_MONOTONIC)`, since evdev's default realtime clock steps under NTP, and
     logs each word's monotonic send instant beside its existing anchored wall-clock stamp.
  3. **Dose is welfare-listed.** `dose(k)` is sent only after `Welfare.deliver` has charged it.
     The bridge's dose path is the kiosk's Pump form and needs the PI's welfare review before it
     merges in wl-xcon.
  4. **Failures.** The note defines the ack and nack frames and the write timeout. A failed or
     unacknowledged write is a fault on wl-xcon's side: trials pause and `/health` answers
     `down`. **If host heartbeats stop for the timeout, the MCU drops the dose enable, so the
     line stays LOW, and issues no further doses until a fresh session-open.** Doses already in
     wl-juicer's own queue may still complete. They are witnessed, so they are on the record.
  5. **Heartbeat** comes from wl-xcon's service, outside the trial loop. The note states the
     period and timeout. Proposed: 250 ms and 1 s; the firmware plan confirms them.
  6. **The scale-sample stream's format** is in the note. wl-xcon logs it per lab day as
     evidence of water received.

  No latency figure is claimed by either side until a `tools/` script measures the USB path on
  the real host.
- **Firmware** follows wl-juicer's practice: C11, no HAL, a policy-free platform layer, and a
  host-built core driven by pytest through ctypes against a Python oracle.

### 6.6 Power

The carrier takes 5 V from the Pi header, or a separate 5 V input sized for the Pi 5 (builder).
(R65: the header is the CM5 IO Board's, whose 5 V is its USB-C input.)
It also powers the wl-juicer status isolator's host side if that cable lands on the carrier.

---

## 7. The host (role `host`, host `wl-kiosk0-host`)

- **Box and OS:** the built PC of D13 running **Fedora 44** with NVIDIA's driver, **no display manager**.
  The back box must hold and cool it: a micro-ATX board and a two-slot card, not a mini PC. How it is
  mounted is settled with the back box.
  `wlx-display direct` owns `/dev/dri/card*` as DRM master (D13; §3.1).
- **Runs:** wl-xcon (taskd, `wlx serve` for the experimenter's tablet window per ADR-0008),
  wl-xtasks, the face-ID service (§8.2), and the bridge client.
- **Touch:** the Beetronics' USB HID controller, read through evdev with kernel timestamps
  (§3.1).
- **wl-juicer's status UART:** read by wl-xcon, its designated reader, through a USB-UART
  adapter whose 3.3 V powers the isolator's host side. [call; the connector is wl-juicer's
  Task 10]
- **Networking:**
  - NIC 1 to the lab network and tailnet, where wl.works polls.
  - NIC 2 as a **private point-to-point link to the recorder**: session routes, ssh, data pull.
    [call]
  - The host takes time from Yosemite, `198.18.77.1` (never the name `time.wl.works`: §3.6), and serves
    it (chrony) on the private link, so the recorder, which has no other route, follows the same
    source. [call]
  - The private link's addresses lie outside `198.18.77.0/24`, the isolated lab network's range.
  - **Open (2026-12-23):** the isolated lab network has no route out, so NIC 1 cannot be on it and reach
    the tailnet through it. The host may need a third connection, or no tailnet; see §15. wl-works (2026-12-23, its reading, not decided)
    could poll the host over the isolated network from its server's port there; the host could start nothing towards
    wl.works on it, and updates would still need another way out. The cage room's survey comes first.
- **Sound:** a small sealed transducer behind the funnel wall (XBI practice), driven from host
  audio, for feedback tones. Its onset is not on the clock. Tasks needing timed sound are
  refused on the kiosk until it is (S6 Absent).

---

## 8. Identity

### 8.1 Rules

- **No trial until identified (D7).** Before a trial may start, the face-ID service must
  report exactly one known animal at the funnel, with confidence above a threshold,
  within a recent window.
  - Two faces, no face, or an unknown face: no trial; the screen stays in its waiting state.
  - Threshold and window are task-model parameters, settled with wl-xcon.
- **Each dose belongs to the animal at the spout at its witness edge** (§3.5). The record keeps
  identity at both the request and the witness edge. Disagreement between them is data, not
  an error.
- **One dose at a time while identity is changing.** If identity at the spout is not the
  trial's animal, the kiosk issues no further dose until the queue is witnessed empty.

### 8.2 Camera and face-ID service

- *(The model was chosen on 2026-12-23: [`docs/camera-choice.md`](../../camera-choice.md).)*
- **Camera (D15):** a USB3 global-shutter machine-vision camera (Basler ace 2 or FLIR
  Blackfly S class), behind a polycarbonate window above the screen, looking out down the
  funnel at the spout position. **Its exposure output goes to `cam_frame_beh`**, so every
  frame has a recorder-clock time (§6.2). Lens and IR illumination are the builder's, from
  the Phase 2 mock-up.
- **Model (D3):** start from a published macaque face pipeline (detector plus individual
  classifier; LXBI 98.7%, Mymou 98.9%) and fine-tune. Any face-ID needs labelled images of
  *these* animals. **Phase 4 opens with supervised enrollment (D17)**: while staff watch, a person
  asserts from the tablet console who is at the kiosk. That assertion gates trials and credits
  doses, recorded as *staff-asserted* rather than *camera*. The camera records the labelled
  images the model is fine-tuned on. Camera-gated training begins only after held-out accuracy
  meets a threshold the PI sets. Because the kiosk moves (D19), each new group gets its own
  enrollment.
- **Compute:** onnxruntime on the host CPU is enough for a small CNN at several Hz. ROCm on
  the 780M was optional on the earlier host; on the built PC the NVIDIA card could run it instead, if
  that does not disturb the display's timing (not measured).
- **Mymou's 285 ms per identification** suggests running identification continuously rather
  than per touch.
- **The service lives in this repo** (§12) and publishes identity samples (animal,
  confidence, frame recorder-time) to wl-xcon's identity input device. That device's design
  is wl-xcon's (§14).
- **Who drank each dose (R73, the user's choice, 2026-12-07):** the same camera judges it,
  from its view of the spout during and after the dose. The service publishes **one answer per
  dose** to wl-xcon (its design §5.5): the confirmed animal seen drinking, or nobody, with the
  frame's recorder time. So the frame of every dose's drinking exists on the kiosk, which is
  what wl.works' queued disputed-reward brainstorm would need (§3.3).
  - **The field of view must hold the face and the spout tip together**, at the funnel's
    depth. The Phase 2 mock-up confirms it before lens and mount are fixed (§15).
  - **The drinking judgement is a second vision task**, beside face ID: built, then validated
    against staff observation and the lick signal (§9.2) before it credits any dose.
    Until then, under D17, staff assertion credits doses.

---

## 9. Reward, and evidence that it was received

### 9.1 Fluid path

wl-juicer in the back box → its specified PE line (1.6 mm ID) of about 0.5–1 m → a **PEEK or
PP spout** (§3.5) on the funnel centreline. The reservoir sits on the mass module.
Gravimetric calibration happens in the installed tubing, per fluid.

### 9.2 Lick sensor

- **An IR beam across the spout tip** (emitter/receiver pair, sealed behind the stainless).
  It is optical, so it adds no electrical path to the fluid column, and it works with a
  plastic spout where a capacitive sensor would need metal.
- Conditioned on the carrier → `lick` (GPIO24) on the recorder clock.
- A drinking bout is a run of breaks. "Received" evidence for a dose is lick activity after
  its witness rise by the identified animal. **The rule is set:** the PI ruled on 2026-12-06
  that a dose counts as received by the animal the camera sees drink it, else it is credited
  to its earner (our §3.3). **This kiosk owes wl-xcon one "who drank it" answer per dose**
  (wl-xcon's design §5.5; our §3.3). **It comes from the kiosk camera's view of the spout**
  (the user's choice, 2026-12-07, R73; §8.2). The lick signal stays: it corroborates the
  camera's answer and remains evidence of receipt (*our call*).

### 9.3 Drip tray, and the reservoir's scale

*Changed 2026-12-24 by the user (R121): undrunk water is not measured. The tray had a catch cup on a load cell.*

- **The drip tray** sits under the spout and **drains** (IISc practice) to a cup outside the animal's
  reach, so that undrunk fluid isn't licked later. **Nothing measures it: water given counts as
  water received,** and the lick sensor and the camera are the only sign of drinking.
- **The scale ADC** is on the carrier, read by the bridge MCU. It has two channels:
  - one for a load cell, **not used** (R121). The board keeps it, since the other channel starts after it;
  - **the mass module's ±5 V output**, as a high-impedance input that accepts ±5 V with ~0.5 mV
    resolution (one dose ≈ 0.49 mV), decoding its status bands (mass spec §3.3). The module
    is battery-powered and bonds through its coax shield (mass spec §3.1).
- **Timing:** each conversion's data-ready edge goes to `scale_drdy` (GPIO25). Samples stream
  to the host with sequence numbers, so sample *n* has the *n*-th edge's recorder time. If a
  count mismatches, the run is marked unalignable, not guessed.
- **Readings for wl-works:**
  - session reservoir drop, from mass delivered at start and end, set against witnessed doses.
  
  This is the measurement wl-works' brainstorm asked for (§3.3).

### 9.4 Hygiene

- After every session **staff** flush the line using wl-juicer's own PRIME/PURGE buttons (DPZ
  practice of a hot-water flush), so the buttons must be reachable at the back box. The host
  does **not** flush by sending dose pulses: those would be witnessed doses on the record.
  **Flush water ≤ 45 °C** (wl-juicer, 2026-12-06): the PharMed tube is rated to 135 °C, but the
  pump head is not yet chosen, the PE line has no documented rating, and the ABD05 air sensor,
  when fitted, is rated +5 to +45 °C. Hotter flushing waits on wl-juicer choosing a head and line
  with documented ratings, which it now carries as a requirement. A flush reads as "not armed"
  on the witness, never as doses. Tubes are replaced on wl-juicer's revolution count (`revs=`),
  not on a calendar. wl-juicer's own 5–10 mL PRIME before each session also applies. [call]
- The drip tray and its cup are removable without tools.

---

## 10. The local status light

**Driven by the bridge MCU, independent of the host** (D16). Its inputs:

- host heartbeat (USB `heartbeat`);
- recorder alive (the 1 Hz `barcode_out` frame on GPIO17);
- pump state (a buffered copy of the witness line: HIGH ≥ T_fault is a fault);
- whether a session is open (from the host).

| Light | Meaning |
|---|---|
| slow green blink | session running, host and recorder heartbeats OK |
| steady amber (with heartbeat blink) | idle, no session open |
| fast red | fault: pump witness in fault, host silent > N s, recorder silent > N s |
| dark | **dead**; the heartbeat blink means dark is never an "OK" state |

- **Hardware:** a sealed, room-facing LED signal light at ≤ 24 V, on top of the kiosk.
- N and the blink timings belong to the firmware plan.

This closes S13 §4.1's residual: a dead kiosk or broken network is now visible at the cage. It
does not reach a person who isn't in the room; nothing local can.

---

## 11. Mechanical, safety and cleaning

- **Materials.**
  - Animal-facing parts are stainless 304/316 sheet.
  - Windows (camera, lick sensor) are polycarbonate.
  - No exposed fasteners or edges on the cage side. All fasteners are tamper-proof.
- **The touch surface is the Beetronics' own glass** (IK08). Whether a sacrificial front pane
  is possible depends on its touch-through behaviour, measured in Phase 0. If it isn't, the
  monitor is the wear part and a spare is budgeted.
- **Power.** Mains enters only the back box, through IEC inlet, fuse and RCD-protected supply.
  ≤ 12 V in the front module.
- **Cleaning.**
  - The adapter plate stays with the cage through its wash process. The kiosk body detaches
    (four captive bolts or a latch) and is wiped down in place or on a cart, not washed.
  - Screen and front: agents the vendor approves. Beetronics' list is **unknown**; Elo's
    excludes acids, so peracetic acid is suspect (§15).
  - Facility caretakers' procedures and agents must be confirmed before the design freezes
    (§15).
- **Design tooling:** the enclosure is generated from code (CadQuery), matching the lab's
  generator-not-GUI practice for boards. Drawings go to a local sheet-metal shop. [call]

---

## 12. What this repository contains

```
hardware/
  gen/              KiCad generators for the touchtrain carrier
  carrier/          generated schematic/PCB, ERC/DRC reports, fab outputs
  spice/            hand-written testbenches (comparators, front ends)
  part-selection.md, datasheet-params.toml, BOM files per wl-sync's three-file practice
mechanical/         CadQuery models: adapter plate, front module, funnel, spout mount, back box
firmware/           bridge-MCU firmware (codes, dose enable, scales, status light)
wl_touchtrain/
  bench.py          bench-only bridge client for bring-up and tests (wl-xcon owns the port in service, §6.5)
  faceid/           camera capture, inference, enrollment tools; publishes identity samples
  readings.py       kiosk-specific readings for wl-works (reservoir; not written)
deploy/             systemd units and setup notes for wl-kiosk0-host (Fedora 44) and wl-kiosk0-sync
docs/               this spec; interface notes (§14); bench-day; next-session
tests/              pytest: generator contract tests, firmware core via ctypes, decoders
```

**wl-xcon's kiosk code stays in wl-xcon:** the touch and identity input devices, the bridge as
its DIO "Hardware" form (which owns the USB port and logs send times), and Appendix C.
**wl-xsync's recorder stays in wl-xsync.**

---

## 13. Phases

| Phase | What | Gate to the next |
|---|---|---|
| **0 — spike (throwaway)** | Buy the host's parts (D13) and the Beetronics 19TS7M. Fedora 44 with no display manager: `vulkaninfo` shows `VK_KHR_display` and present timing; `wlx-display list` + first-light at 60 Hz in `direct`. Touch latency: photodiode on the panel corner plus a solenoid "finger" or conductive probe, scope or a borrowed recorder. Touch through a 4–6 mm pane: yes or no. Power-loss restart. | Timing-valid direct display measured; touch works and latency measured. If it fails, revisit D13 (fallback: a larger NVIDIA card, nearer to the RTX 4080 SUPER the engine is proven on). |
| **1 — carrier and firmware** | Board through the lab order of operations; bridge firmware; `bridge.py`; clock-map | ERC/DRC clean; bench flood test with display + face-ID load; boot-glitch test passes |
| **2 — mechanical** | Room and cage survey; plywood/foam mock-up of the funnel and spout on the real cage panel; then stainless | Fit on the cage; one head at a time; drinking posture faces the camera |
| **3 — bench integration** | Host + recorder + carrier + wl-juicer (+ mass module, if built) on the bench; `docs/bench-day.md` | §16 bench rows pass |
| **4 — cage trial** | **Gated on D18:** wl-xcon's multi-animal session redesign built. Then staff-asserted enrollment (D17) → face-ID threshold → camera-gated tasks | PI's call |

---

## 14. What this owes, and asks of, other repositories

| To | What | Kind |
|---|---|---|
| wl-xsync | Per-board `GPIO_MAP` with `lick` (24) and `scale_drdy` (25) on a kiosk board (§6.2) | ask |
| wl-xsync | Confirm `wl-xsync record` + session endpoint on a Pi 5 (R65: a CM5 on the CM5 IO Board) with the kiosk map, and bench-day flood under kiosk load | ask |
| wl-xcon | Touch input device (evdev, kernel stamps; `RESPONSE_TOUCH` code); identity input device + "identified" trial-start guard, accepting both *camera* and *staff-asserted* identity (D17); the bridge as a DIO Hardware form that owns the port and logs send times (§6.5); juicer status reader on the host; `runs_on` gains `kiosk/host`; Python 3.12 on Fedora 44 | ask |
| wl-xcon | **Interface note**: bridge protocol, kiosk GPIO map, identity-sample format ([`docs/identity-feed-note.md`](../../identity-feed-note.md), 2026-12-23), scale stream, clock-map method | owed by this repo |
| wl-xcon | **One "who drank it" answer per dose** (wl-xcon's design §5.5, `kiosk-design` at `4de1b603`; §3.3, §9.2), from the kiosk camera's view of the spout (R73, §8.2) | owed by this repo |
| wl-xcon (lead) | The multi-animal session/welfare design (D6) | PI + `xcon` |
| wl-juicer | **Counterpart note**: this carrier meets §2.3's asks (inbound front end and 10 kΩ pull-up on the witness) and §2.1's drive (5 V, 100 Ω, LOW through boot) | owed by this repo |
| wl-juicer | Mass module build (D14 depends on it); status connector choice (its Task 10) | dependency |
| wl-juicer | ~~Hot-water flush?~~ Answered 2026-12-06: ≤ 45 °C until a head and line with ratings are chosen (§9.4) | answered |
| wl-works | Readings (`state`, reservoir drop, light state; no drip catch, R121) and the evidence of §9; the brainstorm is settled (2026-12-07, §3.3); its §9 asks are addressed to wl-xcon and to us, and their fields are wl-xcon's; Appendix C content via wl-xcon | owed / ask |
| wl-stack | `hosts.yaml` entries `wl-kiosk0-host` (Fedora 44) and `wl-kiosk0-sync` (Pi OS); roles `host`, `sync` confirmed | ask |
| this repo | `wl.yaml`: `runs_on: [kiosk/host, kiosk/sync]`, `builds_on: [dws]`, `third_party` (KiCad ≥10, ngspice, arm-none-eabi-gcc, CadQuery, onnxruntime…), `requires: [wl-sync/wl-xsync]`, `lifecycle` past `scaffolded`; then `wl-check` | owed |

`requires` lists wl-sync/wl-xsync because the recorder runs it. No edge to wl-xcon is declared:
the kiosk runs wl-xcon, but wl-xcon's own `runs_on` carries that.

The `wl.yaml` edit happens in the plan, when the design is approved, not before. CLAUDE.md:
declaring an edge before a design exists puts a guess into the graph.

---

## 15. What this design does not know

- **The cage.** The quad cage's maker, the removable panel's dimensions and fixings, the
  room's power and network drops, and the facility's wash process and agents. All of these
  come from the Phase 2 survey.
- **Whether the cage room has a socket on the isolated lab network,** which the host needs for its time
  (§7), and how the host reaches the tailnet as well, if it must. The room survey answers the first. If
  there is no socket, wl-time has to give another answer.
- **Beetronics 19TS7M:** glass thickness, touch report rate, touch-through, cleaning-agent
  list, whether its controller is plain HID multitouch under Fedora (the vendor claims
  "all Linux distributions"), and whether it reports contact size (`ABS_MT_TOUCH_MAJOR`),
  which wl-xcon's touch trial would use (Phase 0 plan, Task 1 step 7).
- **Direct display on the RTX 5050:** proven on another NVIDIA card, not on this one (Phase 0).
- **The built PC's heat and size in the back box** (§7): neither is measured or drawn.
- **USB bridge jitter in practice**, and the clock-map residual.
- **Face-ID accuracy on these animals**, enrollment effort, and drift (LXBI retrained 3–4
  times).
- **The mass module's schedule.** If it slips, the fallback is a kiosk reservoir load cell on
  the same ADC. That would reopen D14 with the PI, not be decided silently.
- **The undrunk-dose rate**: unknown until Phase 4. That is the point of §9.
- **Whether one camera can hold the face and the spout tip in focus and frame together**
  (§8.2, R73). The Phase 2 mock-up answers it. If it cannot, R73 comes back to the user (a
  separate spout camera adds hardware), not decided silently.
- **How well the camera judges drinking**, and against what threshold before it credits a
  dose (§8.2): unknown until Phase 4, like face ID.
- **How the multi-animal session resolves** (§3.4; wl-works' side is designed, §3.3, wl-xcon's
  is not built), and with it the kiosk's recording model
  (S13 §5, open item 1). Under D18 no animal session runs before both are settled, so the
  formats of the evdev touch log, the identity samples and `readings.py` are fixed in the plan
  only as far as the bench needs them.

---

## 16. Test plan, with negative controls

Each check is paired with a control that must fail, so the check is shown to be capable of
failing.

| Check | Pass | Negative control |
|---|---|---|
| Direct display timing | present-timing or vblank-counter pacing at 60 Hz with no missed frames over 10 min | `wlx-display window` reports itself not timing-valid |
| Touch latency | photodiode-to-evdev distribution measured, with and without a front pane (if possible) | no touch → no event over 10 min with fluid on the glass |
| Event codes | flood test: every code captured under display + face-ID load | deliberately starved drain logs "RX FIFO was full" |
| Clock map | residual reported; touch times recovered within a stated bound against photodiode ground truth | shuffled host send times → fit visibly fails |
| Boot safety | 100 power cycles of host, Pi and MCU each: **zero** witnessed doses | removing the OE pull-resistor shows the glitch path exists (on the bench, with the juicer disarmed or a scope only) |
| Witness | dose → one decoded Dose; unplugged → Fault | without the pull-up, an unplugged line floats (not Fault) |
| Lick | finger in beam → `lick` edges on the clock | dose with no animal → the dose is confirmed, no lick edges |
| Scales | DRDY count = sample count; one dose resolvable on the reservoir's channel | dropping a DRDY edge → run marked unalignable |
| Status light | each fault → red within N s; power off → dark | host killed while light shows green → red follows |
| Identity gate | two faces / unknown face → no trial | the gate disabled → trial starts (proves the gate is what blocks) |

---

## 17. Cost (prototype, EUR ex VAT, from 2026-12-06 research; prices to be re-checked at order)

| Item | € |
|---|---|
| Beetronics 19TS7M | 569 |
| Built PC (D13), without VAT; €1,565.69 with, read 2026-12-23 | ~1,300 |
| Recorder (R65): CM5 4 GB Lite, CM5 IO Board, NVMe, CR2032, CM5 Cooler, PSU | **unpriced** (the ~180 here was R55's Pi 5 figure, kept in the total until it is re-priced) |
| Carrier board: fab and assembly (5 pcs), parts | ~250 |
| Machine-vision camera, lens, I/O cable | ~600 |
| IR lick pair, photodiode (a load cell was in this price; R121) | ~70 |
| Status light, speaker, cabling, connectors | ~250 |
| Carrier to box panel (R76): 4 × Neutrik NBB75FI insulated BNC feedthrough ($13.35) and 4 × Cinch 415-0028-012 SMA-to-BNC cable ($27.33); ~255 with Pasternack's one-piece cable. Not bought until the box's depth and panel thickness are known | ~150 |
| Stainless adapter plate (first cage) and front module (shop fab), back-box enclosure | ~1,200–1,800 |
| Transport cart with lift | ~300–600 |
| Spare monitor (if no front pane possible) | (569) |
| **Total** | **≈ €4,550–5,450** (≈ $5.0–6.0k), at the top of D9's $2–6k |

wl-juicer and its mass module are excluded (D9). **Each further cage needs its own adapter plate**
(~€200–400 each, shop fab; D19), outside this total.
