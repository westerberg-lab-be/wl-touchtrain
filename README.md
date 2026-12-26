# wl-xarcade

[![Tests](https://github.com/westerberg-lab-be/wl-xarcade/actions/workflows/tests.yml/badge.svg)](https://github.com/westerberg-lab-be/wl-xarcade/actions/workflows/tests.yml)
[![Manifest](https://github.com/westerberg-lab-be/wl-xarcade/actions/workflows/manifest.yml/badge.svg)](https://github.com/westerberg-lab-be/wl-xarcade/actions/workflows/manifest.yml)

A touchscreen station that bolts onto the home cage of socially housed macaques. An animal walks up when it likes, a camera
recognizes its face, it does a task by touch, and it earns juice. Every touch, picture and drop of juice is meant to be recorded on one clock and
credited to the right animal.

This repository is the station as a device: its circuit board and firmware, its camera program, the setup of its two computers, and its
mechanical drawings. The tasks and the staff's console are [wl-xcon](https://github.com/westerberg-lab-be/wl-xcon)'s.

> **Not built yet.** All of this is designed and tested in simulation only. No circuit board exists, the firmware has never run on its chip,
> the camera program has seen no real camera and none of the lab's animals, and nothing has been measured. **Don't use any of it with an animal.**

*Called wl-touchtrain until 2026-12-23. Dated documents, the rulings and the version 1 vectors keep that name, and the older names of three
neighbors: wl-xreward was wl-juicer, wl-xgaze was wl-xeyes, and wl-xsavefile was wl-xpreproc.*

## How it works

```mermaid
flowchart LR
    animal(["Animal"]) -- touch --> screen["Touchscreen"]
    camera["Camera"] -- pictures --> campro
    subgraph pc ["Kiosk computer, Fedora"]
        campro["Camera program"] -- "who is there, who drank" --> xcon["wl-xcon: tasks, water counts"]
    end
    screen <--> xcon
    xcon <-- USB --> board["Reward board"]
    board -- "a light pulse a dose" --> pump["wl-xreward: the pump"]
    pump -- "its light confirms each dose" --> board
    pump -- "status line" --> xcon
    pump -- juice --> animal
    board -- "codes and times" --> recorder["Recorder: wl-sync on a Raspberry Pi CM5"]
```

- **The reward board** sits between the computer and the pump. wl-xcon asks for a whole reward by its number. The board sends the pump one light pulse
  for each dose, counts a dose only when the pump's own light confirms it, and stops by itself at its limits or when the computer falls
  silent. A dose whose outcome nobody knows counts as given.
- **The camera program** tells wl-xcon who is at the screen. It also judges who drank, but only writes that down: wl-xcon isn't told until people have
  checked the judging against pictures.
- **The recorder** puts the events on one hardware clock.

<img src="docs/pictures/carrier.png" width="330" alt="Drawing of the reward board from above: a tall green circuit board with connectors along its left and lower edges">

*The reward board, drawn from its KiCad files; none has been made. The large empty footprints are parts without a 3D model: the
microcontroller at the top left and the three fiber ports down the left edge.*

## What works, and what doesn't yet

| Part | State |
|---|---|
| Reward board | Designed, routed, no open design-rule faults; not ordered |
| Its firmware | Builds for the RP2350. Its core is compared with a second version in Python, step by step |
| Camera program | Runs with a simulated camera, with scripted or ready-made face networks. No driver for the real camera |
| Setup of the computer and the recorder | Scripts, tried in containers only |
| The front of the station | Drawings for a plywood mock-up; nothing cut |
| All parts together | Hours of rehearsal on simulated hardware, with faults caused on purpose. wl-xcon is played by a stand-in |

**Next:** the first measurements on the real screen and computer
([phase 0](docs/superpowers/plans/2026-12-06-phase0-spike.md)), which wait for the parts to be bought. The exact status is in [`wl.yaml`](wl.yaml).

## Try it

You need Python 3.13 or newer, a C compiler and `make`. For the camera program also CMake, Ninja and TurboJPEG 3
([details](camera/README.md#build-and-run)).

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,enroll]"
pytest tests/test_c_core.py tests/test_board_sim.py       # the reward board's logic
cmake -S camera -B camera/build -G Ninja && cmake --build camera/build
python -m wl_xarcade.rehearse OUT --minutes 2 --seed 1     # everything together, simulated; read OUT/report.md
```

**All the tests,** in the kiosk's own system, need only Docker: `tests/linux/run.sh`. GitHub runs the same on every push to `main`. The
circuit board's tests are not among them: they need exactly the KiCad that made its files (10.0.5, in its place on a Mac), and run there with
a plain `pytest`.

## What is where

| Folder | |
|---|---|
| [`firmware/`](firmware/README.md) | The reward board's firmware: a core in plain C that decides everything, and a thin layer for the chip |
| [`wl_xarcade/`](wl_xarcade) | Python: the reference for the board's rules (`bridge/`), the camera feed and the tools for faces (`faceid/`), the bench client, the pump check and the rehearsal |
| [`camera/`](camera/README.md) | The camera program, in C++ |
| [`hardware/`](hardware/README.md) | The reward board: KiCad files, the programs that generate them, parts and simulations |
| [`mechanical/`](mechanical/mockup/README.md) | The front of the station as a plywood mock-up |
| [`deploy/`](deploy) | Setup and check scripts for the [computer](deploy/host/README.md) and the [recorder](deploy/recorder/README.md) |
| [`docs/`](docs/README.md) | The design, the agreements with other projects, the reasons for decisions, the bench instructions |
| [`spike/`](spike/phase0/README.md) | Phase 0: what to buy and what to measure first |
| `tests/` | The tests |

**Start reading** with the [design](docs/superpowers/specs/2026-12-06-wl-touchtrain-kiosk-design.md), sections 1 and 5. All documents are listed in
[`docs/README.md`](docs/README.md).

Conventions for working here, human or AI, are in [`CLAUDE.md`](CLAUDE.md). This repository is public: no pictures, face models or names of animals go into it.

## License

Apache-2.0 — see `LICENSE`. Copyright 2026 Jacob A. Westerberg.
