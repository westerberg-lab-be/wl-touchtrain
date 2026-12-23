# The camera program, part 1: everything but recognition

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task by task. Steps
> use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `kiosk-camera`, a C++ program that takes pictures from wl-xeyes' simulated camera, logs and keeps them, and speaks the
identity feed exactly as the Python service does.

**Architecture:** A library `kiosk` in `camera/` with four pieces (feed, answers, service, camera), and one program on it. The Python
in `wl_xarcade/faceid/` is the reference: the same example file, the same service tests and random event sequences drive both.
Recognition is an interface here, with a scripted form; part 2 (its own plan) adds the networks and the enrolling tool. Part 2 also
owes, from the design's section 4: the second copy of the drinking judgement, unheard, with its answers in the log; and a confidence of
0 until several pictures agree. (Found by this part's final review.)

**Tech stack:** C++20, CMake ≥ 3.28, nlohmann/json 3.12.0, libjpeg-turbo, wl-xeyes camera sources at a pinned commit, pytest.

**Spec:** `docs/superpowers/specs/2026-12-23-camera-program-design.md`; the feed: `docs/identity-feed-note.md`.

## Global constraints

- The feed's format does not change. `wl_xarcade/faceid/*.py` and the merged tests are not edited; tests are only added.
- No setting has a default. A missing, unknown or wrong one is refused by its name.
- Nothing makes the camera thread wait: not the disk, the feed or recognition.
- The program deletes nothing.
- No readings while the camera is stopped. If a thread fails, the program ends with an error.
- Builds without warnings (`-Wall -Wextra -Wpedantic -Werror`) on macOS and in Fedora 44.
- Every third-party source is pinned by hash or full commit, and named in `wl.yaml`.
- No model, picture or animal's name goes into this public repository.

## Review focus

- **A host that stops reading** while the camera runs: loses readings, never an answer (Task 3).
- **A camera that is lost and comes back:** a new run, a pause of 1 s, and no reading in between (Task 4).
- **A full disk:** pictures stop, readings go on, one warning (Task 5).
- **A run whose count restarts at 0:** no picture overwrites another (Task 5).
- **Numbers only one language takes** (1.0 for 1, 2^63, a lone surrogate): both refuse alike (Task 1).

---

### Task 1: The feed's messages

**Files:** create `camera/CMakeLists.txt`, `camera/include/kiosk/feed.hpp`, `camera/src/feed.cpp`, `camera/src/feed_check.cpp`,
`tests/camera_build.py`, `tests/test_camera_feed.py`; modify `.gitignore`.

**Interfaces, produced:**
- `kiosk::feed`: structs `Unanswered, HostHello, Dose, DoseEnd, ServiceHello, Reading, Drank, Error` with the Python's fields;
  `using Msg = std::variant<...>`; `enum class Sender {host, service}`; `struct FeedError : std::runtime_error { std::string kind; }`;
  `std::string encode(const Msg&)`; `Msg decode(std::string_view line, Sender)`; the Python's constants under its names.
- `feed-check`: a test tool. Reads one JSON request a line, writes one reply a line.
  `{"op":"decode","sender":…,"line_b64":…}` → `{"again":<encode of it>}` or `{"kind":…}`.
- `tests/camera_build.py`: `binary(name: str) -> Path`, building once a session under a lock; skips if there is no compiler or cmake.

- [ ] Write `test_every_valid_line_reads_and_writes_the_same` and `test_every_invalid_line_is_refused_for_the_same_reason`, over the
  example file, and `test_random_damage_is_judged_alike`: 3,000 example lines with a value swapped, a byte changed or a field
  dropped (seeded), C++ and Python giving the same kind or the same message.
- [ ] Run: `pytest tests/test_camera_feed.py`. Expected: fails, no `feed-check`.
- [ ] Write the library, the tool and the build. Run again. Expected: pass.
- [ ] Commit.

### Task 2: Who drank

**Files:** create `camera/include/kiosk/answers.hpp`, `camera/src/answers.cpp`, `tests/test_camera_answers.py`; modify `feed_check.cpp`.

**Interfaces, produced:** `kiosk::Look` and `kiosk::Answers` with `connect, disconnect, dose, dose_end, look, tick`, each taking `now` in
ns and returning `std::vector<feed::Drank>`; the Python's constants. `feed-check` gains `{"op":"new","started_at":…,"judges":…}` and one
op an event, each replying with the answers due.

- [ ] Write `test_every_scenario_is_answered_the_same` over the example file, and `test_random_days_are_answered_the_same`: 300 seeded
  sequences of 80 events (rewards, resends, ends out of order, looks, stalls, lost connections, new sessions), compared event by
  event; assert that together they reach every reason in `REASONS`.
- [ ] Run. Expected: fails, unknown op. Write it. Run again. Expected: pass.
- [ ] Commit.

### Task 3: The service, and a scripted camera

**Files:** create `camera/include/kiosk/service.hpp`, `camera/src/service.cpp`, `camera/src/service_check.cpp`,
`camera/linux/`, `tests/test_camera_service.py`.

**Interfaces:**
- Consumes: Tasks 1 and 2.
- Produces: `struct Frame { feed::Reading reading; Look look; std::shared_ptr<const std::string> jpeg; }`;
  `class Source { model(), animals(), judges_drinking(), std::optional<Frame> next(); }`, which returns nothing at least twice a second while
  there is no frame and throws when it fails; `class Service(Source&, path, clock)` with `start, wait, stop`.
- `service-check SOCKET`: a test tool of its own, one JSON frame a line, so that the kiosk's program holds no test code.

- [ ] Write the test file: it takes every test of `tests/test_identity_service.py` that needs only a source and a socket, and runs it with a
  `serve` fixture that drives `service-check` in place of `Service`. List by name, with a reason, any that cannot run so, and
  assert that the list and the tests run make up the whole file, so a new Python test cannot be missed.
- [ ] Run. Expected: fails, no `service-check`. Write it. Run again. Expected: pass.
- [ ] Run it in Linux too: `docker run` on Fedora 44, since sockets differ (docs/learnings.md).
- [ ] Commit.

### Task 4: The camera and its log

**Files:** create `camera/include/kiosk/camera.hpp`, `camera/src/camera.cpp`, `docs/picture-log-note.md`, `tests/test_camera_log.py`;
modify `camera/CMakeLists.txt`.

**Interfaces, produced:**
- `class Pictures(std::unique_ptr<xeyes::Camera>, Log&, settings)`: runs the camera thread; `std::shared_ptr<const Picture> newest(after)`,
  `ring()`. `Picture { run, frame, camera_ns, at_ns, complete, exposure_ns, gain_mdb, width, height, pixels }`.
- The log: one CSV a run, `pictures/<day>/<run>.csv`. Its first lines give the run, boot ID, frame rate, exposure, camera and start time (both
  clocks); then `frame,camera_ns,arrived_mono_ns,arrived_utc_ns,complete`; then a last line with the stop and why. A run without
  its last line was cut off.

- [ ] Write tests on the simulated camera: a dropped image leaves a gap in the count; one lost for good ends the run, waits at least 1 s and
  starts another with a new name; a frozen one yields no pictures; a slow reader of `newest` costs the log no line.
- [ ] Run. Expected: fails. Write it. Run again. Expected: pass.
- [ ] Send the log's note to wl-xpreproc before it is fixed.
- [ ] Commit.

### Task 5: Keeping pictures

**Files:** create `camera/include/kiosk/keep.hpp`, `camera/src/keep.cpp`, `tests/test_camera_keep.py`; modify `camera/CMakeLists.txt`.

**Interfaces, produced:** `std::string jpeg(const Picture&, int quality)`; `class Keeper(folder, settings)` with
`offer(picture, why)`, never waiting, where `why` is `training`, `reward` or `unsure`; files `pictures/<day>/<run>-<frame>.jpg`, and
`kept.csv` with `run,frame,why,reward`.

- [ ] Write tests: each kind's rate (2, 5 and 0.1 a second); a reward keeps from 1 s before it to 3 s after its end; a disk with less free
  than set stops pictures, warns once and leaves readings running; an existing file is never replaced; the picture read back
  matches the gray original.
- [ ] Run. Expected: fails. Write it. Run again. Expected: pass.
- [ ] Commit.

### Task 6: The program whole, and its unit

**Files:** create `camera/src/kiosk_camera.cpp`, `camera/settings.example.toml`, `deploy/host/files/wl-kiosk-camera.service`, `tests/test_camera_program.py`;
modify `deploy/host/install.sh`, `deploy/host/tests/inside.sh`, `wl.yaml`, `README.md`.

**Interfaces, produced:** `kiosk-camera --settings FILE`; `class Recognizer { virtual Seen see(const Picture&) = 0; }`, with a scripted form
here; `Seen { reading parts, look parts, training-worthy }`.

- [ ] Write tests: a simulated morning through the whole program and the real socket, with a lost camera in the middle; every missing or
  unknown setting refused by name; memory after 20,000 pictures within 10% of that after 2,000.
- [ ] Run. Expected: fails. Write it. Run again. Expected: pass.
- [ ] The unit: user `wl-kiosk`, started again after a failure, installed and not enabled. `deploy/host/tests/run.sh` checks it with
  `systemd-analyze verify`.
- [ ] Run the whole suite, in parts at once, here and in Fedora 44. Then one fresh reviewer on the whole branch.
- [ ] Commit.
