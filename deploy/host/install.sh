#!/bin/bash
# Turns a fresh Fedora 44 into the kiosk's computer. From a checkout: sudo deploy/host/install.sh
# Safe to run again. It ends with what is left for a person to do. README.md has the whole sequence.
# The graphics driver and no sleep come first, from wl-stack's stacks/wl-kiosk-host.md.
set -euo pipefail
cd "$(dirname "$0")"
die() { echo "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "Run it with sudo."
. /etc/os-release
[ "$ID" = fedora ] && [ "$VERSION_ID" = 44 ] || die "This is $PRETTY_NAME. The kiosk runs Fedora 44."
person=${SUDO_USER:-}
[ -n "$person" ] && [ "$person" != root ] || die "Run it with sudo from your own account, which it gives access to the kiosk's devices."

# --kiosk-only, which that stack passes, once left those two out. It still works, and changes nothing.
[ $# = 0 ] || [ "$*" = --kiosk-only ] || die "Unknown: $*"
[ -n "$(modinfo -F signer nvidia 2>/dev/null)" ] || die "No signed graphics driver. Do wl-stack's stacks/wl-kiosk-host.md first: this is its last part."

mapfile -t tools < <(grep -v '^#' packages.txt)
dnf -y install "${tools[@]}"

lib=/usr/local/lib
put() { install -D -m 644 "files/$1" "$2"; }
put 50-wl-kiosk-journal.conf "$lib/systemd/journald.conf.d/50-wl-kiosk-journal.conf"
put 70-wl-xarcade-bridge.rules "$lib/udev/rules.d/70-wl-xarcade-bridge.rules"
put 71-wl-kiosk-camera.rules "$lib/udev/rules.d/71-wl-kiosk-camera.rules"
put wl-kiosk.sysusers "$lib/sysusers.d/wl-kiosk.conf"
put wl-kiosk.tmpfiles "$lib/tmpfiles.d/wl-kiosk.conf"
put wl-kiosk-camera.service "$lib/systemd/system/wl-kiosk-camera.service"      # left off
systemd-sysusers "$lib/sysusers.d/wl-kiosk.conf"
systemd-tmpfiles --create "$lib/tmpfiles.d/wl-kiosk.conf"
usermod -aG wl-kiosk,dialout,input "$person"

# A text login: nothing but the display program may hold the screen.
systemctl set-default multi-user.target

cert=/etc/pki/akmods/certs/public_key.der
echo
echo "Installed. Left for you:"
if mokutil --sb-state 2>/dev/null | grep -q enabled && ! mokutil --test-key "$cert" 2>/dev/null | grep -q "already enrolled"; then
    echo "  1. sudo mokutil --import $cert      (choose a password; you need it once)"
    echo "  2. Restart, at the computer. At the blue screen: Enroll MOK, Continue, Yes, the password, Reboot."
else
    echo "  1. Restart."
fi
echo "  Then: deploy/host/check.sh"
