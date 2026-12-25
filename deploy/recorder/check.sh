#!/bin/bash
# Is this computer ready to be the kiosk's recorder? Changes nothing. Run it as yourself after a restart, not with sudo.
# WL_ROOT and WL_MODEL_FILE are for tests/ only.
cd "$(dirname "$0")"; . ./versions
r=${WL_ROOT:-}; bad=0
ok() { echo "ok       $1"; }
no() { echo "NOT OK   $1"; bad=1; }
is() { local what=$1; shift; if "$@" >/dev/null 2>&1; then ok "$what"; else no "$what"; fi; }
has() { [[ $1 == *"$2"* ]]; }

model=$(tr -d '\0' <"${WL_MODEL_FILE:-/proc/device-tree/model}" 2>/dev/null)
is "it is a Compute Module 5: ${model:-unknown}" has "$model" "Compute Module 5"
name=$(hostname); is "its name is wl-kiosk0-sync: $name" [ "$name" = wl-kiosk0-sync ]
root=$(findmnt -n -o SOURCE /); is "starts from the NVMe: $root" [ "$root" = /dev/nvme0n1p2 ]
power=$(vcgencmd get_throttled 2>/dev/null); is "power has been good since the start: ${power:-no answer}" [ "$power" = "throttled=0x0" ]
amps=$(od -An -tu4 --endian=big "$r/proc/device-tree/chosen/power/max_current" 2>/dev/null | tr -d ' ')
is "the supply gives 5 A: ${amps:-?} mA" [ "$amps" = 5000 ]

when=$(vcgencmd bootloader_version 2>/dev/null | sed -n 's/^timestamp //p')
is "the bootloader is of 2025-08-20 or later" [ "${when:-0}" -ge 1755648000 ]
is "the start order has the NVMe and USB (BOOT_ORDER=0xf2461)" has "$(rpi-eeprom-config 2>/dev/null)" "BOOT_ORDER=0xf2461"
boot=/boot/firmware/config.txt          # the last line that sets something wins, so ours have to come last
is "config.txt ends with our lines" [ "$(tail -n "$(wc -l <config.txt)" $boot)" = "$(cat config.txt)" ]
is "config.txt turns no I2C, SPI or serial port on, nor 1-Wire" bash -c '! grep -qE "^$1\$" "$2"' - "$PIN_USERS" $boot
# a7 is the PIO, which wl-sync has once it has recorded, until a restart.
strobe=$(pinctrl get 16 2>/dev/null); [[ $strobe =~ 16:\ (ip|a7)\ +pd\ \|\ lo ]] && ok "the strobe rests low" || no "the strobe rests low: ${strobe:-no answer}"
codes=$(pinctrl get 0-15 2>/dev/null); others=$(grep -vE ':[[:space:]]*(no|ip|a7)[[:space:]]' <<<"$codes")
[ -n "$codes" ] && [ -z "$others" ] && ok "nothing else uses the code lines, 0 to 15" || no "nothing else uses the code lines, 0 to 15: ${others:-no answer}"

lines=$(gpioinfo -c gpiochip0 $(seq 0 16) 2>/dev/null); held=$(grep 'consumer=' <<<"$lines" | grep -vE 'consumer="?(wl-sync|kernel)')     # 1-Wire looks like a plain input to pinctrl
[ -n "$lines" ] && [ -z "$held" ] && ok "no driver holds a code line or the strobe" || no "no driver holds a code line or the strobe: ${held:-no answer}"

is "no radio" bash -c "[ -z \"\$(ls -A '$r/sys/class/ieee80211' 2>/dev/null)\" ]"
is "/dev/pio0 is open to the group gpio" [ "$(stat -c '%G %a' "$r/dev/pio0" 2>/dev/null)" = "gpio 660" ]
[[ " $(id -nG) " == *" gpio "* ]] && ok "you are in the group gpio" || no "you are in the group gpio (log in again after install.sh)"
is "the GPIO chip is gpiochip0, pinctrl-rp1" has "$(gpiodetect 2>/dev/null)" "gpiochip0 [pinctrl-rp1]"

is "the clock is set over the network" has "$(timedatectl show -p NTPSynchronized 2>/dev/null)" "=yes"
is "systemd-timesyncd keeps it, as wl-sync needs" [ "$(systemctl is-active systemd-timesyncd 2>/dev/null)" = active ]
is "it never sleeps (wl-stack's no-sleep)" [ "$(systemd-analyze cat-config systemd/sleep.conf 2>/dev/null | sed -n 's/^AllowSuspend=//p' | tail -1)" = no ]
is "the log is kept across restarts" bash -c 'systemd-analyze cat-config systemd/journald.conf | grep -q "^Storage=persistent"'

src=/opt/wl-sync/src
is "wl-sync is at ${WL_SYNC:0:7}" [ "$(git -c safe.directory=$src -C $src rev-parse HEAD 2>/dev/null)" = "$WL_SYNC" ]
is "install.sh went to its end, with these versions" cmp -s versions "$r/opt/wl-sync/installed"
is "wl-sync can open the pins: gpiod, and its own shim" "$r/opt/wl-sync/venv/bin/python" -I -c 'import gpiod; from wl_sync.rp1.backend import _load_shim; _load_shim()'
is "wl-sync runs" "$r/usr/local/bin/wl-sync" --help
run=$(systemctl cat wl-sync 2>/dev/null | grep '^ExecStart=/' | tail -1)
[[ $run == *" --board kiosk --out /data/kiosk0"* && $run != *" --fake"* ]] && ok "its service has the kiosk's board and folder, and the real pins" || no "its service has the kiosk's board and folder, and the real pins: ${run:-no answer}"
is "/data/kiosk0 is there" [ -d "$r/data/kiosk0" ]
is "nothing failed at start" bash -c '[ -z "$(systemctl --failed --no-legend)" ]'

echo
echo "The recorder's own service is $(systemctl is-enabled wl-sync 2>/dev/null || true). It is turned on after the bench day."
echo "Not seen from here: the battery in BT1, and J6's two jumpers, which have to be off (both are under the carrier); and /etc/wl-sync/session-token, which only root can see."
[ $bad = 0 ] && echo "Ready." || echo "Not ready: see the lines above."
exit $bad
