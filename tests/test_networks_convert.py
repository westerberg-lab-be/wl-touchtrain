"""The tool that fetches and converts the published networks (camera/networks). What needs PyTorch or the files is skipped without:
KIOSK_NETWORKS is a folder that convert.py made, with its downloads."""

import hashlib
import json
import os
import pickle
import sys
from pathlib import Path

import pytest

from camera_build import ROOT

sys.path.insert(0, str(ROOT / "camera" / "networks"))
import convert  # noqa: E402

MADE = os.environ.get("KIOSK_NETWORKS")
needs_files = pytest.mark.skipif(not MADE, reason="needs KIOSK_NETWORKS")


def test_a_download_that_is_not_the_published_file_is_refused(tmp_path):
    there = tmp_path / "there.bin"
    there.write_bytes(b"weights")
    good = hashlib.sha256(b"weights").hexdigest()
    convert.fetch(tmp_path / "a", {"x/n.bin": (there.as_uri(), good)})
    assert (tmp_path / "a/x/n.bin").read_bytes() == b"weights"
    with pytest.raises(convert.Wrong, match="not the published file"):
        convert.fetch(tmp_path / "b", {"n.bin": (there.as_uri(), "0" * 64)})
    (tmp_path / "a/x/n.bin").write_bytes(b"changed")
    with pytest.raises(convert.Wrong):
        convert.fetch(tmp_path / "a", {"x/n.bin": (there.as_uri(), good)})


class Runs:
    def __init__(self, path):
        self.path = path

    def __reduce__(self):
        return os.mkdir, (self.path,)


def test_reading_a_file_runs_nothing_in_it(tmp_path):
    torch = pytest.importorskip("torch")
    import tensors_only
    torch.save({"state_dict": {"w": torch.arange(3.0)}, "meta": Runs(str(tmp_path / "ran"))}, tmp_path / "f.pth")
    with (tmp_path / "f.pth").open("rb"):
        got = tensors_only.load(tmp_path / "f.pth")
    assert torch.equal(got["state_dict"]["w"], torch.arange(3.0)) and not (tmp_path / "ran").exists()
    pickle.loads(pickle.dumps(Runs(str(tmp_path / "ran"))))
    assert (tmp_path / "ran").exists()          # it would have


def test_a_weight_that_was_changed_or_left_out_is_noticed():
    torch = pytest.importorskip("torch")
    net = torch.nn.Linear(2, 2)
    good = {k: v.clone() for k, v in net.state_dict().items()}
    convert.same_weights(net, good, "net")
    for bad in ({**good, "bias": good["bias"] + 1e-6}, {"weight": good["weight"]}, {**good, "more": good["bias"]}, {**good, "bias": torch.zeros(3)}):
        with pytest.raises(convert.Wrong, match="1 of"):
            convert.same_weights(net, bad, "net")


@needs_files
def test_the_networks_convert_and_agree_with_the_originals(tmp_path):
    pytest.importorskip("rfdetr")
    told = convert.convert(Path(MADE) / "downloads", tmp_path)
    assert {n: w["size"] for n, w in told.items()} == {"faces": 384, "landmarks": 256, "vectors": 224}
    assert all(w["differs"] < 1e-3 and convert.sha256(tmp_path / w["file"]) == w["sha256"] for w in told.values())
    assert json.loads((tmp_path / "networks.json").read_text()) == told
