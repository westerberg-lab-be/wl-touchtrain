# Setting up the kiosk's recorder

From an empty CM5 to one that passes `check.sh`. The recorder is a Compute Module 5 on the CM5 IO Board, under the carrier; it runs wl-sync.
**Never run on a real one yet:** `tests/run.sh` tries it in Debian 13 containers, with the module's own answers faked. There, wl-sync is really installed and
its shim really built, and it makes a short recording with its simulated pins.

The general steps are wl-sync's (`deploy/README.md`, "Setting up the OS"). Why each setting: [`firmware/README.md`](../../firmware/README.md), "Recorder configuration".

## Steps

1. **Before the carrier goes on:** a CR2032 in BT1, and **both jumpers off J6**. The carrier covers both, and no program can see them.
2. **Write Raspberry Pi OS Lite (64-bit, Debian 13) to a USB drive** with Raspberry Pi Imager: name `wl-kiosk0-sync`, your account with your public key, no Wi-Fi.
3. **Start from the USB drive,** with the SD slot empty, on a network that gives addresses. Then `sudo apt update && sudo apt full-upgrade`, and restart.
4. **Copy it to the NVMe:** wl-sync's step 5 (`rpi-clone`). **That erases the NVMe.** Switch off, take the USB drive out, switch on.
5. **Fetch this repository:** `sudo apt install -y git`, then `git clone https://github.com/westerberg-lab-be/wl-xarcade`.
6. **Run ours:** `cd wl-xarcade && sudo deploy/recorder/install.sh 2>&1 | tee ~/recorder-install.log`. It is safe to run again, and refuses while the
   recorder's service is on. **Its last lines have to begin with "Installed."** Without them it stopped on the way: see the log, and run it again.
7. **Do what it prints at the end,** a restart among it. If `check.sh` then names the start order, set `BOOT_ORDER=0xf2461` with `sudo rpi-eeprom-config --edit`
   and restart. *(Not confirmed: that both work on a CM5 that has started from its NVMe. Raspberry Pi's own way for the Compute Module is `rpiboot`, from another computer.)*
8. **Check:** `deploy/recorder/check.sh`, as yourself. It changes nothing and names anything that is not right.

## Turning it on, after the bench day

Until then run it by hand as yourself, with `--out` under `/tmp`: `/data/kiosk0` is root's.

1. `sudo systemctl enable --now wl-sync`.
2. **Look at the newest recording under `/data/kiosk0` at once.** If the service can't open its pins it starts again every second and records nothing. The first line of
   the file has `gpio_map` with `lick` on 24, and `timebase` `rp1-pio` or `rp1-pio-si`. With `split` there are no event codes, or their clock drifts: stop and look at `journalctl -u wl-sync`.
3. After an hour with a good clock, and between sessions, restart it once: it then has its rate file, and says `rp1-pio-si` (wl-sync's `deploy/README.md`, "The PIO rate file").

## What it sets up

| | |
|---|---|
| `/boot/firmware/config.txt` | nothing else on the pins of the event codes, and the strobe held low. The first file is kept beside it, as `config.txt.before-wl-kiosk` |
| `/opt/wl-sync` | wl-sync and its shim for the pins, at the commits in `versions` |
| `wl-sync.service` | wl-sync's own unit, with the kiosk's board and folder (`files/wl-sync-kiosk.conf`). **Installed and left off** until the bench day has passed |
| `/data/kiosk0` | the recordings |
| `/etc/wl-sync/session-token` | made once, never printed. The kiosk's PC needs the same one, to open and close sessions |
| System log | kept across restarts, up to 2 GB |

Its clock stays with `systemd-timesyncd`: wl-sync's rate measurement needs that one, not the `chrony` of the kiosk's PC.

## Not here yet

- **The network:** its address on the private cable, and asking the kiosk's PC for the time (`NTP=` in `timesyncd.conf`), wait for the network plan. Until then
  it needs the internet or the lab's network to set its clock.
- **Who may reach its port 8740:** every network it is on, until its address is fixed (wl-sync's `deploy/README.md`, "The session endpoint").
