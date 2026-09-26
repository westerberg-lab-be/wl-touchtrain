# wl-touchtrain

The cage-side touchscreen kiosk monkeys train on, as a physical device: panel, touch sensor, reward mechanism and host — the hardware half of wl-expcontroller's S13 kiosk design. It runs wl-expcontroller, deployed as a single-screen kiosk with tasks from wl-exptasks; it rewards through wl-juicer; and the fluid it delivers counts toward the same daily figure as rig work, which wl-works holds.

## Where the design starts

`wl-expcontroller/docs/superpowers/specs/2026-08-31-S13-kiosk-design.md` designs the kiosk's
software and lists its hardware — panel, touch sensor, reward mechanism, host — as §6 item 2.
That item is this repository. Three questions arrive with it:

- **Driving wl-juicer without a sync box.** wl-juicer takes a rising edge per dose on one BNC
  and reports each delivered dose on another, and its spec wires both to wl-sync. The kiosk
  has no sync box (S13 §2).
- **A local indicator at the cage.** The kiosk cannot initiate a connection to wl.works, so an
  alert that depends on the network cannot report the network failing; S13 §4.1 leaves a local
  indicator to the hardware spec.
- **A machine class for the host**, which wl-stack's vocabulary does not have yet
  (wl-expcontroller S11, open item 3).

## License

Apache-2.0 — see `LICENSE`. Copyright 2026 Jacob A. Westerberg.
