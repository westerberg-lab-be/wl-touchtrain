"""What can be held about deploy/recorder without a container (deploy/recorder/tests/run.sh has the rest)."""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "deploy" / "recorder"


@pytest.mark.parametrize("script", ["install.sh", "check.sh", "tests/run.sh", "tests/inside.sh"])
def test_the_scripts_are_whole_and_can_be_run(script):
    path = HERE / script
    assert path.stat().st_mode & 0o111
    subprocess.run(["bash", "-n", path], check=True)


def test_the_manifest_names_the_wl_sync_that_is_installed():
    installed = re.search(r"^WL_SYNC=([0-9a-f]{40})$", (HERE / "versions").read_text(), re.M)[1]
    assert re.search(r"name: wl-sync\n.*\n    pinned_at: (\w+)", (ROOT / "wl.yaml").read_text())[1] == installed


def test_every_line_for_config_txt_is_explained():
    lines = [x for x in (HERE / "config.txt").read_text().splitlines() if x and x[0] not in "#["]
    why = (ROOT / "firmware" / "README.md").read_text()
    assert len(lines) == 5
    for line in lines:
        assert f"`{line}`" in why, line


def test_the_recorders_pull_on_the_witness_is_off():
    """R127: the board's 47 kOhm (R134) makes a WITNESS whose buffer let go read HIGH, a fault. RP1 resets
    GPIO23 with its pull-down on, which would win, so config.txt takes it off; so does the MCU's code."""
    assert "gpio=23=ip,pn" in (HERE / "config.txt").read_text().splitlines()
    main = (ROOT / "firmware" / "target" / "main.c").read_text()
    body = main[main.index("static void input_init"):]
    assert "gpio_disable_pulls(pin);" in body[:body.index("\n}")] and "input_init(PIN_WITNESS);" in main
    others = "".join(f.read_text() for f in (ROOT / "firmware" / "target").glob("*.c"))
    assert not re.search(r"gpio_(pull_down|pull_up|set_pulls)\(\s*PIN_WITNESS", others)
