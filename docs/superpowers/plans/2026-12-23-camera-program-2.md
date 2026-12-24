# The camera program, part 2: recognition

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task. Steps
> use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `kiosk-camera` finds faces, says which known animal each is, and judges who drinks, from a model folder an offline tool makes.

**Architecture:** One new `Recognizer` beside the scripted one, split at its networks: `Networks` turns a picture into faces (box, 68 points, a
vector of 384 numbers), and `Judge` turns faces into a reading and a look. `Judge` has no network in it, so its tests script the
faces. The enrolling tool (Python, offline) writes the folder that both read.

**Tech stack:** as part 1, with ONNX Runtime 1.32.0 (its published C++ library, by checksum). The converting tool alone needs PyTorch.

**Spec:** `docs/superpowers/specs/2026-12-23-camera-program-design.md` §4, §7, §8, §9.

## What a trial of the networks showed (2026-12-23, on a Mac)

All three were converted and run in ONNX Runtime 1.32.0 on 21 public pictures turned gray, most of them of macaques in daylight. It says
**nothing about 940 nm, our cage or telling animals apart.**

- **Face finder** (RF-DETR-M, 510 weights). **It was trained at 960 × 960; the `rfdetr` library's own default loads it at 576 and changes a weight without
  a word.** Pass `resolution=960, positional_encoding_size=60` and compare every weight. Exported at 384, its best box was in the same
  place as at 960 on 18 of the 20 pictures with a face, at a tenth of the computing. The other two show many small faces; an animal at the screen is large.
- **Landmarks** (HRNetV2-W18). The published file does not load in PyTorch's safe mode. `camera/networks/tensors_only.py` reads its tensors and
  runs nothing else in it. mmpose is not needed: the network is `camera/networks/landmarks_net.py`, and all 1,839 entries load. Points lay on eyes and mouth by eye.
- **Vectors** (DINOv2-small): converts as it is; largest difference 0.00003 of 8.5.
- **Speed is not known.** The Mac was so loaded that only processor time means anything, and that is too high: about 0.9 s for faces at 384, 0.3 s each
  for the other two. Divided over the kiosk's six cores it is near the 200 ms a picture that §4 asks. Measure on the kiosk's computer before trusting it.
- **Licences:** the PrimateFace collection says "mixed", but the two files used here are each Apache 2.0, as is DINOv2.

## Global constraints

- Part 1's hold. No network, picture, vector or animal's name goes into this public repository; made-up animals are `a01`, `a02`.
- **Never a wrong name with confidence.** Every doubt ends in `unknown`, `several` or a confidence of 0.
- The folder has no defaults: a file missing or changed, or a field missing, unknown or wrong, is refused by its name.
- `judges_drinking` is always false in this part. The unheard judging goes to the log only.
- Python and C++ prepare a picture the same way, and one set of vectors holds both to it.

## Review focus

- **A stranger beside a known animal's look:** named nobody, whatever the nearest distance (Task 3).
- **One wrong picture in a run of right ones:** the confidence is 0, not another animal's (Task 3).
- **A folder half copied, or its networks from another version:** refused by name (Task 2).
- **A face cut by the picture's edge, or two boxes on one face:** no crash, and one animal (Task 3).
- **Recognition slower than the camera:** readings come late and fewer, never old ones as new (Task 4).

---

### Task 0: Owed from part 1

- [x] `tests/test_camera_program.py`: on the small disk, fill it to a set number of bytes so that a row is taken in part; the log then reads back whole.
- [x] `docs/picture-log-note.md`: a reader skips any line without exactly the right fields, wherever it is. `tests/camera_log.py` does.

### Task 1: The converting tool

**Files:** `camera/networks/convert.py`, `camera/networks/README.md`, `tests/test_networks_convert.py`; `pyproject.toml` extra `networks`.

**Interfaces, produced:** `convert.py OUT` fetches the three files by commit and SHA-256, writes `faces.onnx` (384), `landmarks.onnx` (256), `vectors.onnx` (224)
and `networks.json` (each file's checksum, input size, source and licence).

- [x] Tests: a changed download is refused; a checkpoint holding a class that would run code runs nothing (`tensors_only`); every weight loaded equals the file's; ONNX and
  PyTorch agree within 0.001. Those that need the files are skipped without `KIOSK_NETWORKS`.
- [x] Run (fails), write, run (passes), commit.

### Task 2: The model folder, read in C++ and in Python

**Files:** `camera/include/kiosk/model.hpp`, `camera/src/model.cpp`, `wl_xarcade/faceid/model.py`, `tests/test_camera_model.py`.

**Interfaces, produced:** `Model load_model(folder)`; `model.json`: `format` 1, `name`, `networks` (three, each `file`, `sha256`, `size`), `face_least` (score), `known` (`file`, `sha256`: rows of an
animal's index and 384 float32), `animals`, `unknown_beyond` (distance), `sure` (rising steps from distance margin to confidence), `agree` (pictures).

- [x] Tests: every field missing, unknown or wrong, and every file missing or changed, is refused alike by both; no known animals is allowed.
- [x] Run, write, run, commit.

### Task 3: Deciding who, and who drinks

**Files:** `camera/include/kiosk/judge.hpp`, `camera/src/judge.cpp`, `tests/test_camera_judge.py`, a `judge-check` tool.

**Interfaces, produced:** `struct Face { box, points[68], vector, score }`; `Judge(const Model&, SpoutPlace)`; `Seen Judge::see(at, faces, spout_patch)`.

- Nearest known pictures by cosine distance, the mean of the 5 nearest for each animal; the best animal's margin over the second gives the confidence.
- The name's confidence is 0 until `agree` pictures in a row name it, and again after a gap of 1 s, a new run or another name.
- Spout: a circle in the picture, from new settings `[spout]` `x`, `y`, `radius`, `dark_below`, `unlike_above`, refused by name as others are.
- [x] Tests: two animals, a stranger, a close call, a flicker between names, two faces, one face found twice, no animals enrolled, a hidden mouth, a dark spout, a spout covered. A planted fault that
  names a stranger must fail them.
- [x] Run, write, run, commit.

### Task 4: The networks in the program

**Files:** `camera/include/kiosk/networks.hpp`, `camera/src/networks.cpp`; `recognition.kind = "networks"` with `folder` and `threads`; `tests/test_camera_networks.py`; `docs/bench-day.md` (speed on the kiosk).

**Interfaces, produced:** `std::vector<Face> Networks::see(const Picture&)`; `networks-check PICTURE...` prints faces and milliseconds a stage.

- Before a vector is taken the face is turned until its eyes are level, and cut to 224 × 224.
- [x] Tests: ONNX Runtime by checksum on both systems; made-up tiny networks for what every run can test; with `KIOSK_NETWORKS` and `KIOSK_PHOTOS`, C++ and Python agree on boxes, points and vectors.
- [x] The unheard judging: a file `judged.csv` beside the log, a row a reward, marked `unheard`. The feed still says `judge_off`.
- [x] Run, write, run, commit.

### Task 5: The enrolling tool

**Files:** `wl_xarcade/faceid/enroll.py`, `tests/test_enroll.py`.

- Joins kept pictures to wl-xcon's record of who staff named and when: **agree its form with wl-xcon first.**
- [x] Tests on made-up animals with known answers: days never split, a wrong label found on the sheet, a day unlike the others, each animal left out in turn, the report's counts right by hand.
- [x] Run, write, run, commit.

### As built, where it differs

- `agree`, `point_least` and `nearest` are in the model folder too, and `[spout]` has `reach` and `picture` (one taken at the installation).
- `networks-check` is `kiosk-faces`, a program of its own: the enrolling tool gets its vectors from it, so that there is one way to prepare a
  picture and not two to hold together.
- The enrolling tool has two steps, `join` and `fit`, with the sheets between them.

### Task 6: Whole, and reviewed

- [x] A made-up folder through the whole program and the real socket; the whole suite in parallel parts, here and in Fedora 44; one fresh reviewer on the branch; `wl.yaml`, READMEs. Then ask to merge and push.
