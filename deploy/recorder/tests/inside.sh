#!/bin/bash
# One part of run.sh, inside its container.
set -uo pipefail
part=$1; calls=/tmp/calls; : >$calls
fail() { echo "FAILED ($part): $*"; exit 1; }
fake() { printf '#!/bin/bash\necho "%s $*" >>%s\n%s\n' "$1" $calls "${2:-}" >/usr/local/sbin/"$1"; chmod 755 /usr/local/sbin/"$1"; hash -r; }
export PATH=/usr/local/sbin:$PATH

useradd -m someone; groupadd -f gpio; export SUDO_USER=someone
mkdir -p /boot/firmware /tmp/board; echo "Raspberry Pi reference 2026-10-01" >/etc/rpi-issue
printf 'Raspberry Pi Compute Module 5 Rev 1.0\0' >/tmp/board/model; export WL_MODEL_FILE=/tmp/board/model
stock() { cat >/boot/firmware/config.txt <<'C'
# For more options see http://rptl.io/configtxt
#dtparam=i2c_arm=on
dtparam=i2c_arm=on
dtparam=audio=on
camera_auto_detect=1
display_auto_detect=1
dtparam=spi=on
enable_uart=1
arm_64bit=1

[cm4]
otg_mode=1

[cm5]
dtoverlay=dwc2,dr_mode=host
C
    truncate -s -1 /boot/firmware/config.txt        # a last line without its end
}
stock
sleepless=/usr/local/lib/systemd/sleep.conf.d/50-no-sleep.conf          # wl-stack's, which comes before ours
mkdir -p ${sleepless%/*}; printf '[Sleep]\nAllowSuspend=no\nAllowHibernation=no\nAllowSuspendThenHibernate=no\nAllowHybridSleep=no\n' >$sleepless

if [ "$part" = refuses ]; then
    fake apt-get
    no() { local why=$1; shift; "$@" >/tmp/out 2>&1 && fail "went on: $why"; grep -q "^apt-get" $calls && fail "installed something before it refused: $why"; }
    no "no account" env SUDO_USER= bash /w/install.sh
    no "an option it does not know" bash /w/install.sh --everything
    printf 'Raspberry Pi 5 Model B Rev 1.0\0' >/tmp/board/model;  no "a Pi 5" bash /w/install.sh
    grep -q "Compute Module 5" /tmp/out || fail "does not say what it wants: $(cat /tmp/out)"
    printf 'Raspberry Pi Compute Module 5 Rev 1.0\0' >/tmp/board/model
    mv /etc/rpi-issue /tmp/; no "plain Debian" bash /w/install.sh; mv /tmp/rpi-issue /etc/
    fake systemctl '[ "$*" = "is-active --quiet wl-sync" ]'; no "the recorder is on" bash /w/install.sh; 
    fake systemctl '[ "$*" = "is-enabled --quiet wl-sync" ]'; no "the recorder is off for a second, between two of its starts" bash /w/install.sh; rm /usr/local/sbin/systemctl; hash -r
    { echo; cat /w/config.txt; } >>/boot/firmware/config.txt; sed -i '/^# wl-kiosk recorder: end/d' /boot/firmware/config.txt; echo dtoverlay=mine >>/boot/firmware/config.txt
    no "our last line is gone from config.txt" bash /w/install.sh; grep -q "^dtoverlay=mine" /boot/firmware/config.txt || fail "it took out a line that is not ours"; stock
    rm /boot/firmware/config.txt; no "no config.txt" bash /w/install.sh
    echo "ok (refuses): no account, an unknown option, another board, plain Debian, a recorder that is on or starts again and again, config.txt without our last line, no config.txt"
    exit
fi

# What the kernel and the firmware would say on a good recorder.
fake vcgencmd 'case $1 in get_throttled) echo throttled=0x0;; bootloader_version) printf "2026/01/09 12:00:00\nversion abc (release)\ntimestamp 1767960000\n";; esac'
fake rpi-eeprom-config 'echo "[all]"; echo "BOOT_ORDER=0xf2461"'
fake pinctrl 'case $2 in 16) echo "16: ip    pd | lo // GPIO16 = input";; *) for p in $(seq 0 15); do echo " $p: no    pn | -- // GPIO$p = none"; done;; esac'
fake gpiodetect 'echo "gpiochip0 [pinctrl-rp1] (54 lines)"'
fake timedatectl 'echo NTPSynchronized=yes'
fake gpioinfo 'for p in $(seq 0 27); do printf "gpiochip0 %s\t\"GPIO%s\"\tinput\n" $p $p; done'
fake hostname 'echo wl-kiosk0-sync'
fake findmnt 'echo /dev/nvme0n1p2'
fake systemctl 'case "$*" in "is-active systemd-timesyncd") echo active;; "is-enabled wl-sync") echo ${WL_ENABLED:-disabled}; [ "${WL_ENABLED:-}" = enabled ];; *--failed*) ;; "cat wl-sync") echo "ExecStart=/usr/local/bin/wl-sync record --board kiosk --out /data/kiosk0";; *--quiet*) exit 1;; esac'

if [ "$part" = repairs ]; then
    # The check on what is really installed, as an ordinary user, and after each way an installation can be half there.
    export WL_ROOT=/tmp/r; mkdir -p $WL_ROOT/{proc/device-tree/chosen/power,sys/class/ieee80211,dev,data/kiosk0}; ln -s /usr /opt $WL_ROOT/
    printf '\0\0\x13\x88' >$WL_ROOT/proc/device-tree/chosen/power/max_current; touch $WL_ROOT/dev/pio0; chgrp gpio $WL_ROOT/dev/pio0; chmod 660 $WL_ROOT/dev/pio0
    look() { su someone -c "PATH=$PATH WL_ROOT=$WL_ROOT WL_MODEL_FILE=$WL_MODEL_FILE bash /w/check.sh" >/tmp/check 2>&1; }
    names() { look && fail "Ready, $1"; grep "^NOT OK" /tmp/check | grep -q "$2" || fail "does not name it, $1: $(cat /tmp/check)"; }
    c=/boot/firmware/config.txt; bash /w/install.sh >/tmp/out 2>&1 || fail "the first run: $(tail -20 /tmp/out)"
    look || fail "a good installation does not pass: $(cat /tmp/check)"
    /opt/wl-sync/venv/bin/pip uninstall -q -y gpiod 2>/dev/null; names "without gpiod" "can open the pins"
    bash /w/install.sh >/tmp/out 2>&1 || fail "does not repair it: $(tail -5 /tmp/out)"; look || fail "not repaired: $(cat /tmp/check)"
    echo junk >/usr/local/lib/libwlsync_pio.so; names "with a shim that is no library" "can open the pins"
    cp -r /w /tmp/w2; sed -i 's/^UTILS=.*/UTILS=0000000000000000000000000000000000000000/' /tmp/w2/versions
    bash /w/install.sh >/tmp/out 2>&1; bash /tmp/w2/install.sh >/tmp/out 2>&1 && fail "went on without its shim's source"; names "after an update that stopped half way" "went to its end"
    rm /opt/wl-sync/venv/bin/pip* && rm -rf /opt/wl-sync/venv/lib/python3*/site-packages/pip*       # the power went while it was made
    bash /w/install.sh >/tmp/out 2>&1 || fail "does not recover a cut-off venv: $(tail -5 /tmp/out)"; look || fail "not recovered: $(cat /tmp/check)"
    printf 'dtoverlay=w1-gpio\ndtparam=uart0=on\ndtparam=i2c_arm=on,i2c_arm_baudrate=400000\n' >>$c         # as raspi-config adds them
    names "with other users of the pins" "turns no I2C"; bash /w/install.sh >/tmp/out 2>&1; look || fail "a rerun leaves them on: $(cat /tmp/check)"
    echo "ok (repairs): the check on a real installation, five half installations or changed settings, each named and repaired"
    exit
fi

if [ "$part" = install ]; then
    bash /w/install.sh >/tmp/out 2>&1 || fail "the first run: $(tail -20 /tmp/out)"
    cp /boot/firmware/config.txt /tmp/once
    bash /w/install.sh >/tmp/out 2>&1 || fail "the second run: $(tail -20 /tmp/out)"
    cmp -s /tmp/once /boot/firmware/config.txt || fail "a second run changes config.txt: $(diff /tmp/once /boot/firmware/config.txt)"
    c=/boot/firmware/config.txt
    [ "$(tail -8 $c | grep -c .)" = 8 ] && grep -A7 '^\[all\]$' $c | grep -q '^force_eeprom_read=0' || fail "our lines are not under [all] at the end: $(cat $c)"
    for l in force_eeprom_read=0 gpio=16=ip,pd gpio=23=ip,pn camera_auto_detect=0 display_auto_detect=0; do [ "$(grep -c "^$l$" $c)" = 1 ] || fail "$l is not there once"; done
    grep -qE '^(dtparam=i2c|dtparam=spi|enable_uart=1|camera_auto_detect=1|display_auto_detect=1)' $c && fail "a line that uses the code pins is still on: $(cat $c)"
    grep -q '^dtoverlay=dwc2,dr_mode=host' $c && grep -q '^dtparam=audio=on' $c || fail "it took out lines that are not ours to change"
    grep -q '^dtparam=i2c_arm=on' $c.before-wl-kiosk || fail "the first config.txt was not kept"
    grep -q "^Storage=persistent" <(systemd-analyze cat-config systemd/journald.conf) || fail "the log is not kept"
    [ "$(git -C /opt/wl-sync/src rev-parse HEAD)" = "$(. /w/versions; echo $WL_SYNC)" ] || fail "another wl-sync"
    python3 -c 'import ctypes; exit(ctypes.CDLL("/usr/local/lib/libwlsync_pio.so").wlsync_shim_version() != 6)' || fail "the shim does not load"
    id -nG someone | grep -qw gpio || fail "someone is not in gpio"
    [ "$(stat -c '%a %U' /etc/wl-sync/session-token)" = "600 root" ] && [ "$(wc -c </etc/wl-sync/session-token)" = 65 ] || fail "the token"
    grep -q "$(cat /etc/wl-sync/session-token)" /tmp/out && fail "it prints the token"
    old=$(cat /etc/wl-sync/session-token); bash /w/install.sh >/dev/null 2>&1; [ "$old" = "$(cat /etc/wl-sync/session-token)" ] || fail "a further run makes another token"
    grep -Eq "^systemctl (enable|start|restart) .*wl-sync" $calls && fail "it starts the recorder"
    rm /usr/local/sbin/systemctl; hash -r
    systemd-analyze verify wl-sync.service >/tmp/v 2>&1; grep -i "wl-sync" /tmp/v && fail "the unit: $(cat /tmp/v)"
    run=$(systemd-analyze cat-config systemd/system/wl-sync.service | grep '^ExecStart=/' | tail -1)
    [[ $run == *"--board kiosk"* && $run == *"--out /data/kiosk0"* && $run != *--fake* ]] || fail "the unit runs: $run"
    # The installed program itself, with its simulated pins.
    /usr/local/bin/wl-sync record --board kiosk --out /tmp/rec/kiosk0 --fake --duration 3 >/tmp/rec.out 2>&1 || fail "wl-sync: $(tail -5 /tmp/rec.out)"
    seg=$(find /tmp/rec -name 'seg-*.log' | head -1); head -1 "$seg" | python3 -c 'import json,sys; h=json.load(sys.stdin); m=h["gpio_map"]; exit(not (h["rig"]=="kiosk0" and m["rwd_cmd"]==22 and m["rwd_dlvr"]==23 and m["lick"]==24))' || fail "its recording: $(head -1 "$seg")"
    echo "ok (install): three runs, config.txt, the log, wl-sync at its commit and its shim, the token, the unit left off, a short recording"
    exit
fi

# check: a good recorder passes, and each single fault is named.
. /w/versions
{ echo arm_64bit=1; cat /w/config.txt; } >/boot/firmware/config.txt
export WL_ROOT=/tmp/r; mkdir -p $WL_ROOT/{proc/device-tree/chosen/power,sys/class/ieee80211,dev,opt,usr/local/lib,usr/local/bin,data/kiosk0}
printf '\0\0\x13\x88' >$WL_ROOT/proc/device-tree/chosen/power/max_current
touch $WL_ROOT/dev/pio0; printf '#!/bin/sh\n' >$WL_ROOT/usr/local/bin/wl-sync; chmod 755 $WL_ROOT/usr/local/bin/wl-sync; chgrp gpio $WL_ROOT/dev/pio0; chmod 660 $WL_ROOT/dev/pio0
fake git "echo $WL_SYNC"
mkdir -p $WL_ROOT/opt/wl-sync/venv/bin; cp /w/versions $WL_ROOT/opt/wl-sync/installed; printf '#!/bin/sh\n' >$WL_ROOT/opt/wl-sync/venv/bin/python; chmod 755 $WL_ROOT/opt/wl-sync/venv/bin/python
mkdir -p /etc/systemd/journald.conf.d; cp /w/files/50-wl-kiosk-journal.conf /etc/systemd/journald.conf.d/
usermod -aG gpio someone
look() { su someone -c "PATH=$PATH WL_ROOT=$WL_ROOT WL_MODEL_FILE=$WL_MODEL_FILE bash /w/check.sh" >/tmp/out 2>&1; }
look || fail "a good recorder does not pass: $(cat /tmp/out)"
grep -q "^Ready" /tmp/out || fail "it does not say Ready"
cp /usr/local/sbin/pinctrl /tmp/pinctrl     # once wl-sync has recorded, its PIO has the pins, as function a7
fake pinctrl 'case $2 in 16) echo "16: a7    pd | lo // GPIO16 = PIO16";; *) for p in $(seq 0 15); do echo " $p: a7    pn | lo // GPIO$p = PIO$p"; done;; esac'
look || fail "a good recorder does not pass after a recording: $(cat /tmp/out)"
cp /tmp/pinctrl /usr/local/sbin/pinctrl
broken() { # name of the line, and what breaks it; the fake is put back afterwards
    local what=$1 was; rm -rf /tmp/keep; cp -a /usr/local/sbin /tmp/keep; cp -a $WL_ROOT /tmp/keep-r; cp /boot/firmware/config.txt /tmp/keep-c
    eval "$2"
    look && fail "passes with a fault: $what"
    grep "^NOT OK" /tmp/out | grep -q "$what" || fail "does not name it: $what: $(cat /tmp/out)"
    [ "$(grep -c "^NOT OK" /tmp/out)" = 1 ] || fail "$what: it names others too: $(grep "^NOT OK" /tmp/out)"
    rm -rf /usr/local/sbin $WL_ROOT; mv /tmp/keep /usr/local/sbin; mv /tmp/keep-r $WL_ROOT; cp /tmp/keep-c /boot/firmware/config.txt
}
broken "starts from the NVMe" "fake findmnt 'echo /dev/sda2'"
broken "power" "fake vcgencmd 'case \$1 in get_throttled) echo throttled=0x50000;; *) echo timestamp 1767960000;; esac'"
broken "5 A" "printf '\0\0\x0b\xb8' >$WL_ROOT/proc/device-tree/chosen/power/max_current"
broken "bootloader" "fake vcgencmd 'case \$1 in get_throttled) echo throttled=0x0;; *) echo timestamp 1750000000;; esac'"
broken "start order" "fake rpi-eeprom-config 'echo BOOT_ORDER=0xf641'"
broken "config.txt ends with our lines" "sed -i /^force_eeprom_read=0/d /boot/firmware/config.txt"
broken "config.txt ends with our lines" "echo camera_auto_detect=1 >>/boot/firmware/config.txt"
broken "config.txt ends with our lines" "sed -i 's/^\[all\]/[pi4]/' /boot/firmware/config.txt"
for l in dtparam=i2c_arm=on dtparam=spi=on enable_uart=1 dtparam=uart0=on dtparam=i2c_arm=on,i2c_arm_baudrate=400000 dtoverlay=w1-gpio dtoverlay=w1-gpio,gpiopin=4; do broken "I2C, SPI or serial" "sed -i '1i $l' /boot/firmware/config.txt"; done
broken "strobe" "fake pinctrl 'case \$2 in 16) echo \"16: ip    pu | hi // GPIO16 = input\";; *) echo \" 0: no    pn | -- // GPIO0 = none\";; esac'"
broken "code lines" "fake pinctrl 'case \$2 in 16) echo \"16: ip    pd | lo // GPIO16 = input\";; *) echo \" 2: a3    pu | hi // GPIO2 = SDA1\";; esac'"
broken "code lines" "fake pinctrl 'case \$2 in 16) echo \"16: ip    pd | lo // GPIO16 = input\";; *) echo \" 9: a0    pn | -- // GPIO9 = SPI0_MISO\";; esac'"
broken "radio" "mkdir $WL_ROOT/sys/class/ieee80211/phy0"
broken "pio0" "chmod 600 $WL_ROOT/dev/pio0"
broken "GPIO chip" "fake gpiodetect 'echo \"gpiochip0 [other] (32 lines)\"'"
broken "clock is set" "fake timedatectl 'echo NTPSynchronized=no'"
broken "timesyncd" "fake systemctl 'case \"\$*\" in *--failed*) ;; \"cat wl-sync\") echo ExecStart=/usr/local/bin/wl-sync record --board kiosk --out /data/kiosk0;; *) echo inactive;; esac'"
broken "name" "fake hostname 'echo raspberrypi'"
broken "wl-sync is at" "fake git 'echo 0000000'"
broken "can open the pins" "printf '#!/bin/sh\nexit 1\n' >$WL_ROOT/opt/wl-sync/venv/bin/python"
broken "went to its end" "rm $WL_ROOT/opt/wl-sync/installed"
broken "went to its end" "echo WL_SYNC=0 >$WL_ROOT/opt/wl-sync/installed"
broken "code lines" "fake pinctrl 'case \$2 in 16) echo \"16: ip    pd | lo // GPIO16 = input\";; *) echo \" 4: op dh pn | hi // GPIO4 = output\";; esac'"
broken "no driver holds" "fake gpioinfo 'printf \"gpiochip0 4\\t\\\"GPIO4\\\"\\tinput consumer=\\\"onewire@4\\\"\\n\"'"
broken "no driver holds" "fake gpioinfo"
broken "its service has the kiosk's board" "fake systemctl 'case \"\$*\" in \"is-active systemd-timesyncd\") echo active;; \"cat wl-sync\") echo ExecStart=/usr/local/bin/wl-sync record --board kiosk --out /data/kiosk0 --fake;; esac'"
broken "wl-sync runs" "printf '#!/bin/sh\nexit 1\n' >$WL_ROOT/usr/local/bin/wl-sync"
broken "wl-sync runs" "rm $WL_ROOT/usr/local/bin/wl-sync"
broken "its service has the kiosk's board" "fake systemctl 'case \"\$*\" in \"is-active systemd-timesyncd\") echo active;; \"cat wl-sync\") echo ExecStart=/usr/local/bin/wl-sync record --out /data/rig0 --fake;; esac'"
mv $sleepless /tmp/sleepless; broken "never sleeps" ":"; mv /tmp/sleepless $sleepless
mkdir -p /etc/systemd/sleep.conf.d; printf '[Sleep]\nAllowSuspend=yes\n' >/etc/systemd/sleep.conf.d/90-other.conf; broken "never sleeps" ":"; rm /etc/systemd/sleep.conf.d/90-other.conf
broken "/data/kiosk0" "rmdir $WL_ROOT/data/kiosk0"
echo "ok (check): a good recorder passes, before and after a recording, and 38 single faults are each named"
