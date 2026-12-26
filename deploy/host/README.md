# Setting up the kiosk's computer

From an empty computer to one that passes `check.sh`. **Never run on a real computer yet:** `tests/run.sh` tries it in
Fedora 44 containers, which have no kernel, graphics card or Secure Boot of their own.

## Steps

1. **Update the BIOS first.** An update can erase the key that step 7 enrolls (it did on a lab workstation, wl-stack).
   In the BIOS, set the computer to start by itself when power returns.
2. **Install Fedora 44** without a desktop (the Server or Everything image, minimal), with your own account as administrator.
3. **Update and restart:** `sudo dnf -y upgrade`, then `sudo reboot`. The driver is built for the running kernel.
4. **Fetch this repository:** `sudo dnf -y install git`, then `git clone https://github.com/westerberg-lab-be/wl-xarcade`.
5. **The general parts, from wl-stack:** its `stacks/wl-kiosk-host.md`, up to this folder's row. They are the graphics
   driver, with its signing key made first, and no sleep.
6. **Run ours:** `cd wl-xarcade && sudo deploy/host/install.sh 2>&1 | tee ~/kiosk-install.log`. It refuses without the
   driver, and is safe to run again.
7. **Do what it prints at the end.** With Secure Boot on, that is one command, a restart, and a blue screen that needs a
   person at the keyboard.
8. **Check:** `deploy/host/check.sh`, as yourself. It changes nothing and names anything that is not right.

## The lab's clock

*Its installer was tried by wl-time in Fedora 44 containers. The firewall lines below, and all of it on the real computer, are untried.*
Until the kiosk is on the lab's network, leave this out: Fedora's own internet time is enough for the first bench measurements.

1. **Get the files.** wl-time is private. On a computer with a GitHub login:
   `gh release download wl-clock-0.1.0 --repo westerberg-lab-be/wl-time`, commit `945477f88e98ca341d360b6cd4bdea6457a811ee`.
   **Not `92c8ff6`:** it leaves Fedora's own time service running beside it. Copy the `.tar.gz` and its `.sha256` to the kiosk, then
   `sha256sum -c` and `tar xzf`.
2. **Install,** in the unpacked folder:
   `sudo dnf -y install chrony` and
   `sudo follower/install.sh --role ntp --name wl-kiosk0-host --serve ADDRESS/30 --binary wl-clock`. ADDRESS is this computer's own on the
   recorder's private cable (wl-works' network plan). The kiosk then passes the time on to its recorder, on that cable only.
   The name is the plain one, never the park's: reports carry it.
3. **Let the recorder ask,** on that cable's port only (`PORT`, from `nmcli device`; `CABLE`, its connection there):

       sudo firewall-cmd --permanent --new-zone=recorder
       sudo firewall-cmd --permanent --zone=recorder --add-port=123/udp
       sudo firewall-cmd --reload
       sudo nmcli connection modify CABLE connection.zone recorder && sudo nmcli connection up CABLE
       sudo firewall-cmd --get-zone-of-interface=PORT        # recorder
4. **Restart, between sessions:** the clock is set only in the first minutes after a start. Then `wl-clock` says how it is.

## What it sets up

| | |
|---|---|
| Start | to a text login, so nothing but the display program holds the screen |
| User and group `wl-kiosk` | the kiosk's programs run as this user; your account joins the group |
| `/run/wl-kiosk` | the identity service's socket (`docs/identity-feed-note.md`) |
| `/var/lib/wl-kiosk/sessions` | wl-xcon's sessions |
| `/var/lib/wl-kiosk/pictures` | the camera's pictures and its log of them |
| `wl-kiosk-camera.service` | the camera program, installed and **left off** (`camera/README.md`) |
| `/etc/wl-kiosk` | tokens: written by root, read by the kiosk |
| `/dev/wl-xarcade-bridge` | the bridge board (`docs/wl-xcon-interface-note.md` §1) |
| `/dev/wl-xarcade-pump-stop`, `-status` | the two ports to the pump (the same note, §9); ModemManager is kept off both |
| Camera | FLIR USB cameras, open to the group |
| System log | kept across restarts, up to 2 GB |

The driver and the sleep setting were here, in `general.sh`, until wl-stack had a stack for the kiosk (2026-12-23).

## Not here yet

- **The kiosk's programs, and starting them again after a crash.** wl-xcon writes the units for its programs.
- **The network:** a fixed address, the recorder's private cable, and Tailscale wait for the cage room's survey.
