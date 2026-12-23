#!/bin/bash
# Is this computer ready to be the kiosk? Changes nothing. Run it as yourself after a restart, not with sudo.
bad=0
ok() { echo "ok       $1"; }
no() { echo "NOT OK   $1"; bad=1; }
is() { local what=$1; shift; if "$@" >/dev/null 2>&1; then ok "$what"; else no "$what"; fi; }

gpu=$(nvidia-smi --query-gpu=name,driver_version --format=csv,noheader 2>/dev/null)
[[ $gpu == *"RTX 3050"* ]] && ok "graphics card: $gpu" || no "graphics card: ${gpu:-nvidia-smi gives nothing}"

vulkan=$(vulkaninfo 2>/dev/null)
for ext in VK_KHR_display VK_EXT_acquire_drm_display VK_EXT_display_control VK_EXT_present_timing; do
    [[ $vulkan == *"$ext "* ]] && ok "Vulkan has $ext" || no "Vulkan has $ext"
done

[ "$(systemctl get-default)" = multi-user.target ] && ok "starts to a text login" || no "starts to a text login"
is "no desktop is running" bash -c '! systemctl is-active -q display-manager.service'
[[ $(busctl call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager CanSuspend 2>/dev/null) == 's "no"' ]] &&
    ok "never sleeps" || no "never sleeps"
for g in wl-kiosk dialout input; do
    [[ " $(id -nG) " == *" $g "* ]] && ok "you are in the group $g" || no "you are in the group $g (log in again after install.sh)"
done
[ "$(stat -c '%a %G' /run/wl-kiosk 2>/dev/null)" = "2770 wl-kiosk" ] && ok "/run/wl-kiosk is there" || no "/run/wl-kiosk is there"
is "the clock is being kept by a time server" bash -c 'chronyc -c sources | cut -d, -f2 | grep -q "\*"'
is "nothing failed at start" bash -c '[ -z "$(systemctl --failed --no-legend)" ]'

echo
[ $bad = 0 ] && echo "Ready." || echo "Not ready: see the lines above."
exit $bad
