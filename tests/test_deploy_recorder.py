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


def test_every_line_for_config_txt_is_explained_and_checked():
    lines = [x for x in (HERE / "config.txt").read_text().splitlines() if x and x[0] not in "#["]
    why, check = (ROOT / "firmware" / "README.md").read_text(), (HERE / "check.sh").read_text()
    assert len(lines) == 4
    for line in lines:
        assert f"`{line}`" in why and line in check, line
