# wl-touchtrain

The cage-side touchscreen kiosk monkeys train on, as a physical device: panel, touch sensor, reward mechanism and host — the hardware half of wl-xcon's S13 kiosk design. It runs wl-xcon, deployed as a single-screen kiosk with tasks from wl-xtasks; it rewards through wl-juicer; and the fluid it delivers counts toward the same daily figure as rig work, which wl-works holds.

## Where the design starts

`wl-expcontroller/docs/superpowers/specs/2026-08-31-S13-kiosk-design.md` designs the kiosk's
software and lists its hardware — panel, touch sensor, reward mechanism, host — as §6 item 2.
That item is this repository. Three questions arrive with it:

- **Driving wl-juicer without a sync box.** wl-juicer takes a rising edge per dose on one BNC
  and reports each delivered dose on another, and its spec wires both to wl-sync. The kiosk
  gets a reduced sync module (S13 §2, revised by the PI 2026-09-19); the hardware is this
  repo's to design.
- **A local indicator at the cage.** The kiosk cannot initiate a connection to wl.works, so an
  alert that depends on the network cannot report the network failing; S13 §4.1 leaves a local
  indicator to the hardware spec.
- **The host's roles.** The class is `kiosk`, added 2026-11-20; roles `host` and `sync` are
  expected and are this repo's to confirm.

## License

Apache-2.0 — see `LICENSE`. Copyright 2026 Jacob A. Westerberg.
