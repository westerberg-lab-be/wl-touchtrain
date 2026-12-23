#!/bin/bash
# One part of run.sh, inside its container.
set -uo pipefail
part=$1; calls=/tmp/calls; : >$calls
fail() { echo "FAILED ($part): $*"; exit 1; }
fake() { printf '#!/bin/bash\necho "%s $*" >>%s\n%s\n' "$1" $calls "${2:-}" >/usr/local/sbin/"$1"; chmod 755 /usr/local/sbin/"$1"; hash -r; }
export PATH=/usr/local/sbin:$PATH

if [ "$part" = packages ]; then
    dnf -C --assumeno install $(grep -v '^#' /w/packages.txt) akmods openssl kernel-devel akmod-nvidia xorg-x11-drv-nvidia xorg-x11-drv-nvidia-libs >/tmp/out 2>&1
    grep -q "Operation aborted by the user" /tmp/out || fail "$(tail -20 /tmp/out)"
    echo "ok (packages): every package exists; driver $(awk '$1=="akmod-nvidia"{print $3}' /tmp/out)"
    exit
fi

useradd someone
makes_key='mkdir -p /etc/pki/akmods/{certs,private}; echo key | tee /etc/pki/akmods/certs/public_key.der >/etc/pki/akmods/private/private_key.priv'
fake uname 'echo 7.2.8-200.fc44.x86_64'
kernel() { fake rpm "[[ \$* == *kernel-core* ]] && printf '7.2.5-200.fc44.x86_64\\n$1\\n'; exit 0"; }
kernel 7.2.8-200.fc44.x86_64
fake dnf; fake akmods; fake kmodgenca "$makes_key"
rm -f /etc/pki/akmods/*/*
fake modinfo 'echo "a key of ours"'
export SUDO_USER=someone

if [ "$part" = refuses ]; then
    SUDO_USER= bash /w/install.sh >/dev/null 2>&1 && fail "ran without a person's account"
    fake kmodgenca
    bash /w/install.sh >/tmp/out 2>&1 && fail "went on without a signing key"
    grep -q "akmod-nvidia" $calls && fail "installed the driver before its key"
    fake kmodgenca "$makes_key"; fake modinfo
    bash /w/install.sh >/tmp/out 2>&1 && fail "accepted an unsigned driver"
    grep -q "not signed" /tmp/out || fail "did not say the driver is unsigned: $(cat /tmp/out)"
    fake modinfo 'echo "a key of ours"'; kernel 7.2.10-200.fc44.x86_64
    bash /w/install.sh >/tmp/out 2>&1 && fail "built the driver for an old kernel"
    grep -q "Restart, then" /tmp/out || fail "did not ask for a restart: $(cat /tmp/out)"
    kernel 7.2.8-200.fc44.x86_64
    cp -r /w /tmp/w; sed -i 's/VERSION_ID=44/VERSION_ID=43/' /etc/os-release
    bash /tmp/w/install.sh >/tmp/out 2>&1 && fail "ran on Fedora 43"
    echo "ok (refuses): no account, no key, an unsigned driver, an old kernel, another Fedora"
    exit
fi

for time in first second; do bash /w/install.sh >/tmp/out 2>&1 || fail "the $time run: $(tail -20 /tmp/out)"; done
grep -n "kmodgenca\|akmod-nvidia" $calls | head -1 | grep -q kmodgenca || fail "the key was not made first"
[ "$(grep -c kmodgenca $calls)" = 1 ] || fail "a second run made the key again"
[ "$(stat -c '%a %G' /run/wl-kiosk)" = "2770 wl-kiosk" ] || fail "/run/wl-kiosk: $(stat -c '%a %G' /run/wl-kiosk)"
for g in input video render; do id -nG wl-kiosk | grep -qw "$g" || fail "the kiosk's user is not in $g"; done
setpriv --reuid wl-kiosk --regid wl-kiosk --init-groups touch /var/lib/wl-kiosk/sessions/x || fail "the kiosk cannot write its sessions"
[ "$(stat -c '%a %U %G' /etc/wl-kiosk)" = "750 root wl-kiosk" ] || fail "/etc/wl-kiosk"
for g in wl-kiosk dialout input; do id -nG someone | grep -qw "$g" || fail "someone is not in $g"; done
[ "$(systemctl get-default)" = multi-user.target ] || fail "the default target"
systemd-analyze cat-config systemd/sleep.conf | grep -q "^AllowSuspend=no" || fail "sleep.conf is not read"
systemd-analyze cat-config systemd/journald.conf | grep -q "^Storage=persistent" || fail "journald.conf is not read"
udevadm verify /usr/local/lib/udev/rules.d/*.rules >/tmp/out 2>&1 || fail "udev rules: $(cat /tmp/out)"
su someone -c 'touch /run/wl-kiosk/x' || fail "someone cannot write in /run/wl-kiosk"
[ "$(stat -c %G /run/wl-kiosk/x)" = wl-kiosk ] || fail "a new file does not take the group"
: >$calls; bash /w/install.sh --kiosk-only >/dev/null 2>&1 || fail "--kiosk-only"
grep -q nvidia $calls && fail "--kiosk-only touched the driver"
echo "ok (files): two runs, the folder, the groups, the target, the settings, the device rules"
