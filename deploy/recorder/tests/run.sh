#!/bin/bash
# install.sh and check.sh in Debian 13 (what Raspberry Pi OS is made from), in containers: tests/run.sh. Needs Docker and the internet.
# Faked, since a container has none of it: the module's kind, its bootloader, pins, NVMe and supply.
set -euo pipefail
cd "$(dirname "$0")/.."
docker build -q --platform linux/arm64 -t wl-kiosk-recorder-test tests >/dev/null
pids=()
for part in refuses install repairs check; do
    docker run --rm --platform linux/arm64 -v "$PWD:/w:ro" wl-kiosk-recorder-test bash /w/tests/inside.sh $part & pids+=($!)
done
bad=0; for p in "${pids[@]}"; do wait "$p" || bad=1; done
exit $bad
