# wl-xarcade

*Formerly wl-touchtrain (renamed 2026-12-23). Dated documents, the rulings and the version 1
vectors keep the old name.*

*Three neighbors have new names too: wl-xreward was wl-juicer, wl-xgaze was wl-xeyes, and wl-xsavefile was wl-xpreproc, all until 2026-12-24. Dated documents, the rulings
and paths at older commits keep the old names.*

The cage-side touchscreen kiosk monkeys train on, as a physical device: panel, touch sensor, reward mechanism and host — the hardware half of wl-xcon's S13 kiosk design. It runs wl-xcon, deployed as a single-screen kiosk with tasks from wl-xtasks; it rewards through wl-xreward; and the fluid it delivers counts toward the same daily figure as rig work, which wl-works holds.

## Where the design starts

`wl-xcon/docs/superpowers/specs/2026-08-31-S13-kiosk-design.md` designs the kiosk's
software and lists its hardware — panel, touch sensor, reward mechanism, host — as §6 item 2.
That item is this repository. Three questions arrive with it:

- **Driving wl-xreward without a sync box.** wl-xreward takes a command per dose on one link
  and reports each delivered dose on another (BNCs in its original spec, wired to wl-sync; fibre
  since its Step 9o, with a third fibre for its status line, our ruling R77). The kiosk
  gets a reduced sync module (S13 §2, revised by the PI 2026-09-19); the hardware is this
  repo's to design.
- **A local indicator at the cage.** The kiosk cannot initiate a connection to wl.works, so an
  alert that depends on the network cannot report the network failing; S13 §4.1 leaves a local
  indicator to the hardware spec.
- **The host's roles.** The class is `kiosk`, added 2026-11-20; roles `host` and `sync` are
  expected and are this repo's to confirm.

## Status

Built and tested in simulation only. The frame codec, the policy oracle and the C core are
held to each other under `pytest`; the firmware builds for the RP2350, and its platform C and
code strobe are tested on the host and in a simulator; the bench client is tested against a
fake bridge. The carrier board is designed, placed and routed in KiCad (0 DRC errors or
warnings, 0 open connections) and its fabrication files are in `hardware/carrier/fab/`; it is
not ordered.
The recorder it sits on is a Raspberry Pi CM5 on the official CM5 IO Board (ruling R65); the
carrier is a HAT+ on the IO Board's 40-pin header.
**Nothing has been measured**: no board exists, and the firmware has not run on an RP2350.

## What's here

| Document | What it is |
|---|---|
| [`docs/superpowers/specs/2026-12-06-wl-touchtrain-kiosk-design.md`](docs/superpowers/specs/2026-12-06-wl-touchtrain-kiosk-design.md) | The design spec |
| [`docs/superpowers/plans/`](docs/superpowers/plans/) | The plans: the phase-0 spike, then the carrier and bridge |
| [`docs/wl-xcon-interface-note.md`](docs/wl-xcon-interface-note.md) | The USB bridge protocol, for wl-xcon |
| [`docs/identity-feed-note.md`](docs/identity-feed-note.md) | The identity feed (who is at the screen, who drank), for wl-xcon |
| [`docs/picture-log-note.md`](docs/picture-log-note.md) | The camera's log of its pictures, for wl-xsavefile and wl-xcon |
| [`camera/`](camera/README.md) | The camera program, in C++. The camera is simulated so far; what it sees is scripted, or looked for by ready-made face networks |
| [`docs/wl-juicer-counterpart-note.md`](docs/wl-juicer-counterpart-note.md) | The fibre links (reward, witness, status), for wl-xreward |
| [`docs/rulings.md`](docs/rulings.md) | The design rulings R1–R122 that the other documents cite by number |
| [`firmware/README.md`](firmware/README.md) | The bridge firmware: build, flash, host tests, bench counters |
| [`wl_xarcade/bench.py`](wl_xarcade/bench.py) | The bench client (`python -m wl_xarcade.bench`) |
| [`docs/rehearsal.md`](docs/rehearsal.md) | The rehearsal: the parts together for hours on simulated hardware, with faults |
| [`docs/bench-day.md`](docs/bench-day.md) | The bench day: what to measure on the first board |
| [`hardware/carrier/bringup.md`](hardware/carrier/bringup.md) | The first power-up of a carrier |
| [`hardware/carrier/floorplan.md`](hardware/carrier/floorplan.md) | The carrier's placement, routing rules and after-routing steps |
| [`hardware/carrier/procurement-check.md`](hardware/carrier/procurement-check.md) | The order, and the blockers to clear before it |
| [`wl.yaml`](wl.yaml) | This package's manifest for wl-orchestrator, with its current status |

## License

Apache-2.0 — see `LICENSE`. Copyright 2026 Jacob A. Westerberg.
