#!/bin/bash
# install.sh in a real Fedora 44, in containers: tests/run.sh. Needs Docker; changes nothing here.
# Not covered, because a container has no kernel, graphics card or Secure Boot: building and loading the driver.
set -euo pipefail
cd "$(dirname "$0")/.."
# The kiosk is an x86 computer, so its package lists are; the rest runs as this computer does, which is faster.
here=$(docker version -f '{{.Server.Arch}}')
run() { # arch part
    docker build -q --platform "linux/$1" -t "wl-kiosk-host-test:$1" tests >/dev/null
    docker run --rm --platform "linux/$1" -v "$PWD:/w:ro" "wl-kiosk-host-test:$1" bash /w/tests/inside.sh "$2"
}
pids=()
run amd64 packages & pids+=($!)
run "$here" files & pids+=($!)
run "$here" refuses & pids+=($!)
bad=0; for p in "${pids[@]}"; do wait "$p" || bad=1; done
exit $bad
