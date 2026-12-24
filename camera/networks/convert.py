"""Fetch the three published networks and convert them to ONNX, for the camera program's model folder.

    pip install -e '.[networks]'
    python camera/networks/convert.py OUT [--downloads FOLDER]

OUT gets faces.onnx, landmarks.onnx, vectors.onnx and networks.json, which says what each is and where it came from. None of it goes
into this repository. Each download is checked against its SHA-256, every weight that is loaded against the file's, and each converted
network against the original.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

HUB = "https://huggingface.co"
PRIMATEFACE = f"{HUB}/fparodi/primateface-models/resolve/f5f6103ee978d93569262942a958781bba2401ce/v1.0.0"
DINOV2 = f"{HUB}/facebook/dinov2-small/resolve/ed25f3a31f01632728cabb09d1542f84ab7b0056"
SOURCES = {     # name: (address, SHA-256)
    "faces.pth": (f"{PRIMATEFACE}/detection/primateface_rfdetr_m_v1.0.0.pth", "8338a1ec7447cc06b52ba0e84f8d164fc6164b83a45c58012f95f5573f557472"),
    "landmarks.pth": (f"{PRIMATEFACE}/pose/primateface_hrnet_w18_v1.0.0.pth", "3f0a134c2ae3bf581fdd4d7eba19b93ea4380aa5fb995e10ec7491892fe81d32"),
    "vectors/model.safetensors": (f"{DINOV2}/model.safetensors", "ae1e99fcefd534ed978cdeb8326f08030c96e28b7a81ffcbc98a857c84d14be1"),
    "vectors/config.json": (f"{DINOV2}/config.json", "1809f83e3bdb1609a501a610ad4a742f4fd8ae44d72ca4aa0df52d1f2ac8628d"),
}
FACES_SIZE, LANDMARKS_SIZE, VECTORS_SIZE = 384, 256, 224    # why 384: docs/superpowers/plans/2026-12-23-camera-program-2.md
NEAR = 1e-3         # the most a converted network may differ from its original, of its largest output


class Wrong(Exception):
    """A file or a network that is not what it should be."""


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def fetch(folder: Path, sources=SOURCES) -> None:
    """Get what is missing. A file that is not the one named here is never used, whoever put it there."""
    for name, (address, wanted) in sources.items():
        path = folder / name
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_name(path.name + ".part")
            urllib.request.urlretrieve(address, part)
            part.rename(path)
        if (got := sha256(path)) != wanted:
            raise Wrong(f"{path} is not the published file: its SHA-256 is {got}")


def same_weights(net, wanted: dict, what: str) -> None:
    """A library may resize or leave out a weight without a word."""
    import torch
    have = net.state_dict()
    wrong = [k for k in wanted.keys() | have.keys() if k not in have or k not in wanted or not torch.equal(have[k].cpu(), wanted[k].cpu())]
    if wrong:
        raise Wrong(f"{what}: {len(wrong)} of {len(wanted)} weights are not the file's, such as {sorted(wrong)[:3]}")


def faces(downloads: Path):
    import torch
    from rfdetr import RFDETRMedium
    kept = torch.load(downloads / "faces.pth", map_location="cpu", weights_only=True)
    with tempfile.TemporaryDirectory() as clean:        # the library loads files its own way: give it one with nothing but weights in it
        torch.save({"model": kept["model"], "args": kept["args"]}, f"{clean}/faces.pth")
        net = RFDETRMedium(pretrain_weights=f"{clean}/faces.pth", num_classes=1, device="cpu", resolution=960, positional_encoding_size=60)
    same_weights(net.model.model, {k.removeprefix("model."): v for k, v in kept["model"].items()}, "faces")
    return net


def landmarks(downloads: Path):
    import landmarks_net
    import tensors_only
    weights = tensors_only.load(downloads / "landmarks.pth")["state_dict"]
    net = landmarks_net.Net()
    net.load_state_dict(weights, strict=True)
    same_weights(net, weights, "landmarks")
    return net.eval()


def vectors(downloads: Path):
    import torch
    from transformers import Dinov2Model

    class Vector(torch.nn.Module):
        def __init__(self, net):
            super().__init__()
            self.net = net

        def forward(self, image):
            return self.net(pixel_values=image).pooler_output

    net, told = Dinov2Model.from_pretrained(downloads / "vectors", output_loading_info=True, attn_implementation="eager")
    if any(told.values()):
        raise Wrong(f"vectors: {told}")
    return Vector(net).eval()


def differs(path: Path, wanted, image) -> float:
    """The largest difference between the converted network's outputs and `wanted`, as a part of the largest output."""
    import numpy as np
    import onnxruntime
    run = onnxruntime.InferenceSession(path, providers=["CPUExecutionProvider"])
    got = run.run(None, {run.get_inputs()[0].name: image.numpy()})
    return max(float(np.abs(g - w.detach().numpy()).max() / np.abs(w.detach().numpy()).max()) for g, w in zip(got, wanted, strict=True))


def convert(downloads: Path, out: Path) -> dict:
    import shutil

    import torch
    out.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(0)
    sizes = {"faces": FACES_SIZE, "landmarks": LANDMARKS_SIZE, "vectors": VECTORS_SIZE}
    images = {name: torch.randn(1, 3, size, size) for name, size in sizes.items()}

    found = faces(downloads)
    with tempfile.TemporaryDirectory() as folder:
        found.export(output_dir=folder, verbose=False, shape=(FACES_SIZE, FACES_SIZE))
        [made] = Path(folder).glob("*.onnx")
        shutil.move(made, out / "faces.onnx")
    inner = found.model.model.eval()
    if hasattr(inner, "export"):
        inner.export()          # the form it was converted from: boxes and scores only
    with torch.no_grad():
        wanted = {"faces": inner(images["faces"])[:2]}
        for name, make, output in (("landmarks", landmarks, "heatmaps"), ("vectors", vectors, "vector")):
            net = make(downloads)
            wanted[name] = [net(images[name])]
            torch.onnx.export(net, (images[name],), str(out / f"{name}.onnx"), input_names=["image"], output_names=[output], opset_version=18,
                              dynamo=False)
    told = {}
    for name, size in sizes.items():
        path = out / f"{name}.onnx"
        if (much := differs(path, wanted[name], images[name])) > NEAR:
            raise Wrong(f"{name}: the converted network differs from the original by {much:.2g} of its largest output")
        source = "vectors/model.safetensors" if name == "vectors" else f"{name}.pth"
        told[name] = {"file": path.name, "sha256": sha256(path), "size": size, "source": SOURCES[source][0], "source_sha256": SOURCES[source][1],
                      "licence": "Apache-2.0", "differs": much}
    (out / "networks.json").write_text(json.dumps(told, indent=2) + "\n")
    return told


def main() -> None:
    parse = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parse.add_argument("out", type=Path)
    parse.add_argument("--downloads", type=Path, help="keep the published files here (default: OUT/downloads)")
    given = parse.parse_args()
    downloads = given.downloads or given.out / "downloads"
    fetch(downloads)
    for name, what in convert(downloads, given.out).items():
        print(f"{name}: {what['file']}, {what['size']} x {what['size']}, differs from the original by {what['differs']:.1g}")


if __name__ == "__main__":
    main()
