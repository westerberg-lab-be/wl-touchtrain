#!/bin/bash
# The camera program's tests in Fedora 44, the kiosk's system, three builds at once: as it ships, with the address and undefined-
# behavior sanitizers, and with the thread sanitizer. camera/linux/test.sh [pytest arguments]. Needs Docker; changes nothing here.
# The builds are kept in Docker volumes, wl-kiosk-camera-*, so that a second run compiles only what changed. BUILDS="plain memory" runs only those.
# It runs as this computer does: on an ARM Mac that is not the kiosk's x86.
set -euo pipefail
cd "$(dirname "$0")/../.."
docker build -q -t wl-kiosk-camera-test camera/linux >/dev/null
[ $# -gt 0 ] || set -- tests/test_camera_*.py
one() { # name, CMake option, pytest arguments
    local name=$1 option=$2; shift 2
    # ptrace and an unconfined profile: the thread sanitizer turns off address randomization for itself.
    docker run --rm --security-opt seccomp=unconfined -v "$PWD:/w:ro" -v "wl-kiosk-camera-$name:/build" -w /w -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/w \
        --tmpfs /small:size=2m -e KIOSK_SMALL_DISK=/small -e KIOSK_CAMERA_BUILD=/build -e KIOSK_CAMERA_CMAKE="$option" -e TSAN_OPTIONS="halt_on_error=1 suppressions=/w/camera/linux/tsan.supp" \
        wl-kiosk-camera-test sh -c 'python3 -c "import sys; sys.path.insert(0, \"tests\"); import camera_build as b; sys.exit(b._build() or None)" &&
            exec python3 -m pytest -q -p no:cacheprovider -n 3 "$@"' sh "$@" >"$out/$name" 2>&1 && echo "ok ($name): $(tail -1 "$out/$name")" ||
        { echo "FAILED ($name)"; tail -60 "$out/$name"; return 1; }
}
out=$(mktemp -d); pids=()
for build in ${BUILDS:-plain memory threads}; do
    case $build in
        plain) option="" ;;
        memory) option=-DKIOSK_SANITIZE=ON ;;
        threads) option=-DKIOSK_SANITIZE_THREADS=ON ;;
        *) echo "BUILDS: no build is called $build"; exit 2 ;;
    esac
    one "$build" "$option" "$@" & pids+=($!)
done
bad=0; for p in "${pids[@]}"; do wait "$p" || bad=1; done
rm -r "$out"; exit $bad
