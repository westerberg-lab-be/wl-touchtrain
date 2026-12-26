#!/bin/bash
# One part of run.sh, inside its container.
set -uo pipefail
part=$1; calls=/tmp/calls; : >$calls
fail() { echo "FAILED ($part): $*"; exit 1; }
fake() { printf '#!/bin/bash\necho "%s $*" >>%s\n%s\n' "$1" $calls "${2:-}" >/usr/local/sbin/"$1"; chmod 755 /usr/local/sbin/"$1"; hash -r; }
export PATH=/usr/local/sbin:$PATH

if [ "$part" = packages ]; then
    dnf -C --assumeno install $(grep -v '^#' /w/packages.txt) >/tmp/out 2>&1
    grep -q "Operation aborted by the user" /tmp/out || fail "$(tail -20 /tmp/out)"
    echo "ok (packages): every package exists"
    exit
fi

useradd someone
fake dnf; fake modinfo 'echo "a key of ours"'
export SUDO_USER=someone

if [ "$part" = refuses ]; then
    SUDO_USER= bash /w/install.sh >/dev/null 2>&1 && fail "ran without a person's account"
    bash /w/install.sh --everything >/dev/null 2>&1 && fail "took an option it does not know"
    fake modinfo
    bash /w/install.sh >/tmp/out 2>&1 && fail "went on without a signed driver"
    grep -q "wl-stack" /tmp/out || fail "did not say where the driver comes from: $(cat /tmp/out)"
    fake modinfo 'echo "a key of ours"'
    cp -r /w /tmp/w; sed -i 's/VERSION_ID=44/VERSION_ID=43/' /etc/os-release
    bash /tmp/w/install.sh >/tmp/out 2>&1 && fail "ran on Fedora 43"
    grep -q "^dnf" $calls && fail "installed something before it refused: $(cat $calls)"
    echo "ok (refuses): no account, an unknown option, no signed driver, another Fedora"
    exit
fi

bash /w/install.sh >/tmp/out 2>&1 || fail "the first run: $(tail -20 /tmp/out)"
bash /w/install.sh >/tmp/out 2>&1 || fail "the second run: $(tail -20 /tmp/out)"
[ "$(stat -c '%a %G' /run/wl-kiosk)" = "2770 wl-kiosk" ] || fail "/run/wl-kiosk: $(stat -c '%a %G' /run/wl-kiosk)"
for g in input video render; do id -nG wl-kiosk | grep -qw "$g" || fail "the kiosk's user is not in $g"; done
setpriv --reuid wl-kiosk --regid wl-kiosk --init-groups touch /var/lib/wl-kiosk/sessions/x || fail "the kiosk cannot write its sessions"
[ "$(stat -c '%a %U %G' /etc/wl-kiosk)" = "750 root wl-kiosk" ] || fail "/etc/wl-kiosk"
for g in wl-kiosk dialout input; do id -nG someone | grep -qw "$g" || fail "someone is not in $g"; done
[ "$(systemctl get-default)" = multi-user.target ] || fail "the default target"
systemd-analyze cat-config systemd/journald.conf | grep -q "^Storage=persistent" || fail "journald.conf is not read"
[ -f /usr/local/lib/udev/rules.d/72-wl-xarcade-pump.rules ] || fail "the pump's ports have no rule"
udevadm verify /usr/local/lib/udev/rules.d/*.rules >/tmp/out 2>&1 || fail "udev rules: $(cat /tmp/out)"
unit=/usr/local/lib/systemd/system/wl-kiosk-camera.service
printf '#!/bin/sh\n' >/usr/local/bin/kiosk-camera; chmod 755 /usr/local/bin/kiosk-camera
systemd-analyze verify $unit >/tmp/out 2>&1 && [ ! -s /tmp/out ] || fail "the camera's unit: $(cat /tmp/out)"
[ "$(systemctl is-enabled wl-kiosk-camera.service 2>/dev/null)" = disabled ] || fail "the camera's unit is not left off"
setpriv --reuid wl-kiosk --regid wl-kiosk --init-groups touch /var/lib/wl-kiosk/pictures/x || fail "the kiosk cannot write its pictures"
su someone -c 'touch /run/wl-kiosk/x' || fail "someone cannot write in /run/wl-kiosk"
[ "$(stat -c %G /run/wl-kiosk/x)" = wl-kiosk ] || fail "a new file does not take the group"
echo "ok (files): two runs, the folder, the groups, the target, the settings, the device rules, the camera's unit"
