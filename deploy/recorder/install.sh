#!/bin/bash
# Turns a fresh Raspberry Pi OS Lite (Debian 13) on a CM5 into the kiosk's recorder. From a checkout: sudo deploy/recorder/install.sh
# Safe to run again. It ends with what is left for a person to do. README.md has the whole sequence.
set -euo pipefail
cd "$(dirname "$0")"
die() { echo "$*" >&2; exit 1; }
. ./versions
boot=/boot/firmware/config.txt

[ $# = 0 ] || die "Unknown: $*"
[ "$(id -u)" = 0 ] || die "Run it with sudo."
person=${SUDO_USER:-}
[ -n "$person" ] && [ "$person" != root ] || die "Run it with sudo from your own account, which it gives access to the pins."
. /etc/os-release
[ "$ID" = debian ] && [ "$VERSION_CODENAME" = trixie ] && [ -e /etc/rpi-issue ] || die "This is $PRETTY_NAME. The recorder runs Raspberry Pi OS Lite, Debian 13 (trixie)."
model=$(tr -d '\0' <"${WL_MODEL_FILE:-/proc/device-tree/model}" 2>/dev/null || true)
[[ $model == "Raspberry Pi Compute Module 5"* ]] || die "This is ${model:-no Raspberry Pi}. The recorder is a Compute Module 5."
[ -f $boot ] || die "No $boot."
! systemctl is-active --quiet wl-sync && ! systemctl is-enabled --quiet wl-sync || die "The recorder is on. Between sessions: sudo systemctl disable --now wl-sync, then this, then sudo systemctl enable --now wl-sync."
[ "$(grep -c '^# wl-kiosk recorder: these lines' $boot)" = "$(grep -c '^# wl-kiosk recorder: end' $boot)" ] || die "In $boot our lines have no end. Put '# wl-kiosk recorder: end' back on a line of its own, right after display_auto_detect=0."

mkdir -p /opt/wl-sync; rm -f /opt/wl-sync/installed          # written again at the end: without it, check.sh says so
apt-get update
apt-get install -y --no-install-recommends build-essential git gpiod python3-venv python3-dev

# The firmware's settings. The event codes come in on GPIO0 to 15, so no I2C, SPI or serial port may use those pins.
[ -e $boot.before-wl-kiosk ] || cp $boot $boot.before-wl-kiosk
{ sed -E -e '/^# wl-kiosk recorder: these lines/,/^# wl-kiosk recorder: end/d' \
         -e "s@^($PIN_USERS|(camera_auto_detect|display_auto_detect|force_eeprom_read)=1[[:space:]]*)\$@#\1@" $boot
  [ -z "$(tail -c 1 $boot)" ] || echo            # its last line had no end
  cat config.txt; } >$boot.new
sync $boot.new; mv $boot.new $boot; sync

install -D -m 644 files/50-wl-kiosk-journal.conf /etc/systemd/journald.conf.d/50-wl-kiosk-journal.conf

# wl-sync, and its shim for the pins, at the commits in `versions`.
at() { # folder, repository, commit
    [ -d "$1/.git" ] || git clone -q "$2" "$1"
    git -C "$1" cat-file -e "$3^{commit}" 2>/dev/null || git -C "$1" fetch -q origin
    git -C "$1" checkout -q --detach "$3"
}
mkdir -p /data/kiosk0
at /opt/wl-sync/utils https://github.com/raspberrypi/utils.git "$UTILS"
at /opt/wl-sync/src https://github.com/westerberg-lab-be/wl-sync.git "$WL_SYNC"
built=$(mktemp -d); trap 'rm -rf "$built"' EXIT
/opt/wl-sync/src/pio/build-shim.sh /opt/wl-sync/utils/piolib "$built"
install -m 644 "$built/libwlsync_pio.so" /usr/local/lib/; ldconfig
/opt/wl-sync/venv/bin/pip --version >/dev/null 2>&1 || python3 -m venv --clear /opt/wl-sync/venv          # a cut-off one has no pip
/opt/wl-sync/venv/bin/pip install -q -e "/opt/wl-sync/src[pi]"
ln -sfn /opt/wl-sync/venv/bin/wl-sync /usr/local/bin/wl-sync

install -m 644 /opt/wl-sync/src/deploy/wl-sync.service /etc/systemd/system/wl-sync.service        # left off
install -D -m 644 files/wl-sync-kiosk.conf /etc/systemd/system/wl-sync.service.d/kiosk.conf
systemctl daemon-reload

usermod -aG gpio "$person"
install -d -m 700 /etc/wl-sync
[ -s /etc/wl-sync/session-token ] || (umask 077; python3 -c 'import secrets; print(secrets.token_hex(32))' >/etc/wl-sync/session-token)
install -m 644 versions /opt/wl-sync/installed; sync

cat <<'M'

Installed. Left for you:
  1. sudo rpi-eeprom-update              an update waiting? sudo rpi-eeprom-update -a
  2. Restart. Then, as yourself: deploy/recorder/check.sh
  3. Copy /etc/wl-sync/session-token to the kiosk's PC, by hand. It is a secret.
  4. The recorder (wl-sync.service) stays off until the bench day has passed. Then: sudo systemctl enable --now wl-sync
M
