#!/bin/bash
# The tests in Fedora 44, the kiosk's system: tests/linux/run.sh [pytest arguments]. Needs Docker; changes nothing here.
# It builds the camera program and the reward board's firmware, then runs every test file but those below, which need KiCad's or cadquery's
# own files and, for the board's, exactly the KiCad that made them: run these on the Mac. WORKERS=5 sets how many run at once.
set -euo pipefail
cd "$(dirname "$0")/../.."
board='bom_matches_netlist|carrier_root|custom_lib|export_fab|mockup|netlist|pin_maps_agree|placement|power_mesh|read_back|routing|sheet_[a-z_]+|spice_usb_hotplug|stackup|stop_budget'
docker build -q -t wl-kiosk-camera-test camera/linux >/dev/null
docker build -q -t wl-xarcade-tests tests/linux >/dev/null
[ $# -gt 0 ] || set -- $(ls tests/test_*.py | grep -Ev "/test_($board)\.py$")
# It works on a copy, so that what another system built here is neither used nor replaced.
exec docker run --rm --init -v "$PWD:/here:ro" -v wl-xarcade-tests:/build --tmpfs /small:size=2m -e KIOSK_SMALL_DISK=/small -e "WORKERS=${WORKERS:-4}" \
    wl-xarcade-tests bash -euo pipefail -c '
        mkdir -p /lab/wl-xarcade && cd /here
        find . \( -name .git -o -name .venv -o -name .claude -o -name .superpowers -o -name "build*" -o -name __pycache__ \) -prune -o -type f -print0 |
            xargs -0 cp --parents -t /lab/wl-xarcade
        cd /lab/wl-xarcade; export PYTHONPATH=$PWD
        cmake -S firmware/target -B firmware/target/build -G Ninja -DPICO_BOARD=pimoroni_pga2350 >/tmp/firmware 2>&1 &&
            cmake --build firmware/target/build >>/tmp/firmware 2>&1 || { tail -40 /tmp/firmware; exit 1; }
        for h in loop tick_hangs tick_stops; do     # the bench'"'"'s watchdog step: they must still build
            cmake -S firmware/target -B firmware/target/build-hang -G Ninja -DPICO_BOARD=pimoroni_pga2350 -DTT_HANG=$h >/tmp/firmware 2>&1 &&
                cmake --build firmware/target/build-hang >>/tmp/firmware 2>&1 && test -f firmware/target/build-hang/xarcade_bridge_HANGS_$h.uf2 || { tail -40 /tmp/firmware; exit 1; }
        done
        PIOASM=$(find firmware/target/build -name pioasm -type f -perm -u+x | head -1); export PIOASM=$PWD/$PIOASM
        python3 -c "import sys; sys.path.insert(0, \"tests\"); import camera_build as b; sys.exit(b._build() or None)"
        exec python3 -m pytest -q -p no:cacheprovider -n "$WORKERS" --dist loadfile -rs "$@"' sh "$@"
