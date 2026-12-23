# Setting up the kiosk's computer

From an empty computer to one that passes `check.sh`. **Never run on a real computer yet:** `tests/run.sh` tries it in
Fedora 44 containers, which have no kernel, graphics card or Secure Boot of their own.

## Steps

1. **Update the BIOS first.** An update can erase the key that step 6 enrolls (it did on a lab workstation, wl-stack).
   In the BIOS, set the computer to start by itself when power returns.
2. **Install Fedora 44** without a desktop (the Server or Everything image, minimal), with your own account as administrator.
3. **Update and restart:** `sudo dnf -y upgrade`, then `sudo reboot`. The driver is built for the running kernel.
4. **Fetch this repository:** `sudo dnf -y install git`, then `git clone https://github.com/westerberg-lab-be/wl-xarcade`.
5. **Run it:** `cd wl-xarcade && sudo deploy/host/install.sh 2>&1 | tee ~/kiosk-install.log`. It is safe to run again.
6. **Do what it prints at the end.** With Secure Boot on, that is one command, a restart, and a blue screen that needs a
   person at the keyboard.
7. **Check:** `deploy/host/check.sh`, as yourself. It changes nothing and names anything that is not right.

## What it sets up

| | |
|---|---|
| Graphics driver | RPM Fusion's, with its signing key made first, so Secure Boot accepts it |
| Sleep | refused |
| Start | to a text login, so nothing but the display program holds the screen |
| User and group `wl-kiosk` | the kiosk's programs run as this user; your account joins the group |
| `/run/wl-kiosk` | the identity service's socket (`docs/identity-feed-note.md`) |
| `/var/lib/wl-kiosk/sessions` | wl-xcon's sessions |
| `/etc/wl-kiosk` | tokens: written by root, read by the kiosk |
| `/dev/wl-xarcade-bridge` | the bridge board (`docs/wl-xcon-interface-note.md` §1) |
| Camera | FLIR USB cameras, open to the group |
| System log | kept across restarts, up to 2 GB |

`general.sh` holds the driver and the sleep setting. They follow wl-stack's `catalog/nvidia-driver.md` and
`catalog/no-sleep.md`, and leave here once wl-stack has a kiosk stack; `install.sh --kiosk-only` does the rest.

## Not here yet

- **The lab's clock.** wl-time writes the files; we use them once they are on its `main`. Until then the computer keeps
  Fedora's own internet time, which is enough for the first bench measurements.
- **The kiosk's programs, and starting them again after a crash.** wl-xcon writes the units for its programs; ours for the
  identity service comes with the camera program.
- **The network:** a fixed address, the recorder's private cable, and Tailscale wait for the cage room's survey.
