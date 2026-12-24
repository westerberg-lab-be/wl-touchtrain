# The camera program's networks

Three published networks, used as they are until there are pictures of our own to train on. `convert.py` fetches and converts them; no
network is kept in this repository.

| | Published as | Trained by | Licence |
|---|---|---|---|
| Finds faces | PrimateFace v1.0.0, RF-DETR-M | the PrimateFace authors, on pictures of 69 genera of primates | Apache 2.0 |
| Finds eyes, nose and mouth | PrimateFace v1.0.0, HRNetV2-W18 | the same | Apache 2.0 |
| Turns a face into numbers to compare | DINOv2-small | Meta | Apache 2.0 |

Cite PrimateFace as [doi:10.5281/zenodo.24690050](https://doi.org/10.5281/zenodo.24690050). What a first trial showed, and what it did not, is in
[part 2's plan](../../docs/superpowers/plans/2026-12-23-camera-program-2.md).

- `tensors_only.py` reads a PyTorch file's numbers and runs nothing that is in it. The landmark file does not load in PyTorch's own safe mode.
- `landmarks_net.py` is the landmark network without mmpose.
