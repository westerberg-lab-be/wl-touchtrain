#!/bin/bash
# The parts any NVIDIA computer of the lab needs: the graphics driver, and no sleep. install.sh runs this first.
# They belong to wl-stack (catalog/nvidia-driver.md, catalog/no-sleep.md), and go from here once it has a kiosk stack.
set -euo pipefail
cd "$(dirname "$0")"
die() { echo "$*" >&2; exit 1; }
cert=/etc/pki/akmods/certs/public_key.der
private=/etc/pki/akmods/private/private_key.priv

# The driver is built for the running kernel, so that has to be the newest one installed.
newest=$(rpm -q kernel-core --qf '%{VERSION}-%{RELEASE}.%{ARCH}\n' | sort -V | tail -1)
[ "$newest" = "$(uname -r)" ] || die "A newer kernel ($newest) is installed than the one running ($(uname -r)). Restart, then run this again."

# NVIDIA's driver comes from RPM Fusion's nonfree part, which needs its free part.
for part in free nonfree; do
    rpm -q "rpmfusion-$part-release" >/dev/null 2>&1 ||
        dnf -y install "https://mirrors.rpmfusion.org/$part/fedora/rpmfusion-$part-release-44.noarch.rpm"
done
dnf -y install akmods mokutil openssl "kernel-devel-$(uname -r)" ||
    die "No kernel-devel for the running kernel. Run: sudo dnf -y upgrade. Restart, then run this again."

# Secure Boot refuses an unsigned module, and akmods never signs one it has already built. So the key is made
# first. Never with --force: that replaces a key the computer may already trust.
[ -s "$private" ] || kmodgenca -a
[ -s "$private" ] && [ -s "$cert" ] || die "No signing key in /etc/pki/akmods, so the driver was not installed: it would be unsigned."
dnf -y install akmod-nvidia xorg-x11-drv-nvidia xorg-x11-drv-nvidia-libs
akmods --kernels "$(uname -r)"
[ -n "$(modinfo -k "$(uname -r)" -F signer nvidia 2>/dev/null)" ] ||
    die "The graphics driver's module is missing or not signed. Read /var/cache/akmods/nvidia/*.log."

install -D -m 644 files/50-wl-no-sleep.conf /usr/local/lib/systemd/sleep.conf.d/50-wl-no-sleep.conf
