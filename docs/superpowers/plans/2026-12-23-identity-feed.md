# Identity Feed Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** wl-xcon can connect to a stand-in camera service that tells it who is at the screen and
gives exactly one "who drank it" answer per reward, in a format pinned by a note and vectors.

**Architecture:** `feed.py` is the codec: messages to and from JSON lines. `answers.py` is a pure
state machine that turns rewards and per-frame looks into answers; it takes `now` as an argument and
does no I/O. `service.py` is the socket server around both, fed by a `Source`. `standin.py` is a
scripted `Source`; the real camera will be another, later. Vectors are generated from the first two.

**Tech Stack:** Python >= 3.11, standard library only; pytest.

**Spec:** [`../specs/2026-12-23-identity-feed-design.md`](../specs/2026-12-23-identity-feed-design.md).
Section numbers below are its own.

## Global Constraints

- `proto` is 1. Socket: `/run/wl-kiosk/identity.sock` (a default; every entry point takes a path).
- One JSON object per line, UTF-8, at most 512 KiB (524288 bytes, newline included). A JPEG is at most
  256 KiB (262144 bytes) before base64.
- Times are integer nanoseconds of `CLOCK_MONOTONIC` (`time.monotonic_ns()`).
- Placeholders, each one named constant: window 3 s, missing `dose_end` 30 s, `answer_ms` 2000,
  `stale_ms` 2000, pictures at most every 2 s (1 s for a new unknown face).
- An animal ID is 1 to 8 lowercase letters or digits, wl-xcon's rule.
- `not_judged` reasons, exactly: `judge_off`, `camera_stopped`, `view_blocked`, `unsure`, `several`,
  `not_enrolled`, `cut_short`, `restarted`.
- No new dependency. No package name in the socket path or on the wire (the package may be renamed).
- Commits are local, staged by file name, with the session's trailer. No push without the user's yes.

## Review Focus

1. **The next `dose` lands exactly when the window ends.** Not cut short: `nobody` stands (Task 2).
2. **The camera stalls inside a window, then recovers.** The gap is `camera_stopped`, never `nobody` (Task 2).
3. **The connection drops after a `dose`, and an answer falls due while it is down.** The answer is
   kept and sent once the reward is resent (Task 3).
4. **The host stops reading.** Readings are dropped, every answer still arrives, and the camera side
   never blocks (Task 3).
5. **A socket file left by a crash.** The service starts; but it refuses to displace a live one (Task 3).

---

### Task 1: The codec

**Files:**
- Create: `wl_touchtrain/faceid/__init__.py`, `wl_touchtrain/faceid/feed.py`
- Test: `tests/test_identity_feed.py`

**Interfaces — produces:** frozen dataclasses, `animals` and `frames` as tuples:
- `HostHello(session: str, group: str, animals: tuple[str, ...], proto: int = 1)`
- `Dose(n: int, at: int)`, `DoseEnd(n: int, at: int, given: str)`
- `ServiceHello(service: str, model: str, judges_drinking: bool, unknown_animals: tuple[str, ...], stale_ms: int, answer_ms: int, proto: int = 1)`
- `Reading(seen: str, animal: str | None, confidence: float | None, at: int, run: str, frame: int, animals: tuple[str, ...] = (), jpeg: bytes | None = None)`
- `Drank(n: int, dose_at: int, result: str, animal: str | None, animals: tuple[str, ...], unknown_drinker: bool, confidence: float | None, reason: str | None, run: str | None, frames: tuple[int, int] | None)`
- `Error(reason: str)`
- `encode(msg) -> bytes` (one line with its newline), `decode(line: bytes, sender: str) -> Msg` with
  `sender` `"host"` or `"service"` (both have a `hello`)
- `FeedError(ValueError)` with `.kind`, one of `too_long`, `not_json`, `unknown_type`,
  `missing_field`, `bad_value`, `proto`

- [ ] **Step 1: Write the failing tests**

```python
def test_every_message_survives_a_round_trip():          # one of each class, and a Reading with a jpeg
    for sender, msg in SAMPLES:
        assert decode(encode(msg), sender) == msg

def test_an_unknown_field_is_ignored_and_an_unknown_type_is_not():
    assert decode(b'{"type":"dose","n":1,"at":5,"new":true}\n', "host") == Dose(1, 5)
    assert kind(b'{"type":"dose_late","n":1}\n', "host") == "unknown_type"
    assert kind(b'{"type":"drank"}\n', "host") == "unknown_type"      # wrong direction

@pytest.mark.parametrize("line,want", [
    (b"{nope\n", "not_json"), (b"[1]\n", "not_json"), (b"\xff\n", "not_json"),
    (b'{"type":"dose","n":1}\n', "missing_field"),
    (b'{"type":"dose","n":true,"at":5}\n', "bad_value"),
    (b'{"type":"dose","n":0,"at":5}\n', "bad_value"),
    (b'{"type":"dose","n":1,"at":5.0}\n', "bad_value"),
    (b'{"type":"dose_end","n":1,"at":5,"given":"partly"}\n', "bad_value"),
    (b'{"type":"hello","proto":2}\n', "proto"),
])
def test_broken_host_lines(line, want): assert kind(line, "host") == want

def test_size_limits():
    big = Reading("unknown", None, None, 1, "r", 1, jpeg=b"x" * 262144)
    assert len(encode(big)) <= 524288
    with pytest.raises(FeedError): encode(replace(big, jpeg=b"x" * 262145))
    assert kind(b" " * 524289, "host") == "too_long"
```

  And one parametrized test, `test_combinations_that_cannot_be_true_are_refused`, on both `encode` and
  `decode`, for: `confirmed` without an animal or a confidence; `nobody` naming an animal; `animals`
  on a reading that is not `several`; a confidence outside 0 to 1 or NaN; ID `"M07"`; a repeated ID in
  `animals`; and in `Drank`: `animal` with a `reason`; `animal` whose `animals` is not that one ID;
  `nobody` with any drinker; `not_judged` with no reason or one not in the list; `several` with fewer
  than two drinkers, counting `unknown_drinker` as one; `not_enrolled` without `unknown_drinker` or
  naming an animal; `frames` out of order.
- [ ] **Step 2: Run** `pytest tests/test_identity_feed.py -v`. Expected: FAIL, no module `faceid`.
- [ ] **Step 3: Implement `feed.py`.** One `_check(msg)` holds the combination rules and both
  directions call it. `hello` checks `proto` before its other fields. JSON has no NaN: encode with
  `allow_nan=False`, decode with a `parse_constant` that refuses.
- [ ] **Step 4: Run the same command.** Expected: PASS.
- [ ] **Step 5: Commit** `Identity feed: the codec`.

### Task 2: One answer per reward

**Files:**
- Create: `wl_touchtrain/faceid/answers.py`
- Test: `tests/test_identity_answers.py`

**Interfaces:**
- Consumes: `feed.Dose`, `feed.DoseEnd`, `feed.Drank`.
- Produces:
  - `Look(at: int, run: str, frame: int, spout_seen: bool, drinkers: tuple[str, ...] = (), unknown_drinker: bool = False, unsure: bool = False, confidence: float | None = None)`:
    what one frame showed at the spout.
  - `Answers(started_at: int, judges_drinking: bool)`, with `session(name: str)`,
    `dose(d: Dose, now: int)`, `dose_end(e: DoseEnd, now: int)`, `look(l: Look, now: int)`,
    `tick(now: int)`. The last four return `list[Drank]`, the answers due now.
  - `WINDOW_NS`, `NO_END_NS`, `ANSWER_NS`, `STALE_NS`, `KEEP_LOOKS_NS = 60_000_000_000`.

**Rules the spec leaves to this plan:**
- The window is `[dose.at, end]`, `end` being the earliest of `dose_end.at + WINDOW_NS`,
  `dose.at + NO_END_NS + WINDOW_NS` when no `dose_end` came, and the next dose's `at`. Only looks whose
  `at` is inside count. It is cut short only if the next dose's `at` is **less than** the end it had.
- It is decided at the first look past `end`, or at `end + ANSWER_NS`, whichever comes first.
- Decided in this order: `judge_off` (at `dose_end`, or at the 30 s stand-in); `restarted` when
  `dose.at < started_at`; two or more drinkers over the window, `several`; an `unsure` look, `unsure`;
  one recognized drinker, `animal`; only unrecognized drinkers, `not_enrolled`; a gap over `STALE_NS`
  between looks or at either edge, `camera_stopped`; a look without the spout, `view_blocked`; cut
  short, `cut_short`; else `nobody`. An unrecognized drinker counts as one drinker; with `several`, an
  `unsure` look sets `unknown_drinker`.
- `confidence` is the highest among the looks that saw the named animal drink. `run` and `frames` come
  from the window's looks; if `run` changed inside it, from the last run.
- The key is (`n`, `dose.at`). A resent `dose` returns the stored answer, or nothing if still open. A
  `dose_end` applies to the newest dose with its `n`; one with no such dose, or earlier than its dose,
  changes nothing. `session()` with a new name clears everything; with the same name it clears nothing.

- [ ] **Step 1: Write the failing tests**, in seconds through a helper `run(events) -> list[Drank]`
  that feeds a look every 100 ms unless told otherwise. Each asserts `result`, `reason` and that
  exactly one answer came:

| Test | Asserts |
|---|---|
| `test_the_animal_seen_drinking_is_named` | `animal`, its frames inside the window |
| `test_nobody_needs_the_whole_window_in_view` | all looks: `nobody`; one look without the spout: `view_blocked` |
| `test_a_stall_inside_the_window_is_not_nobody` | a 2.1 s gap: `camera_stopped`; a 1.9 s gap: `nobody` |
| `test_a_next_dose_cuts_the_window` | next dose 1 s after `dose_end`: `cut_short`; an animal seen first: `animal` |
| `test_a_next_dose_exactly_at_the_end_does_not_cut_it` | `nobody` |
| `test_the_next_dose_may_come_before_this_dose_end` | two doses, two answers, each under its own `n` |
| `test_two_drinkers` | `several`, both in `animals`; one known and one unknown: `several`, `unknown_drinker` |
| `test_only_an_unknown_face_drank` | `not_enrolled` |
| `test_a_missing_dose_end` | answered by 35 s after the dose |
| `test_the_deadline_holds_with_no_looks_at_all` | `camera_stopped` at exactly `end + ANSWER_NS`, not before |
| `test_judging_off_answers_at_dose_end` | `judge_off`, on the `dose_end` call itself |
| `test_a_dose_from_before_this_service_started` | `restarted` |
| `test_a_resend_gets_the_same_answer` | equal objects; a late `dose_end` changes nothing |
| `test_a_reused_number_is_a_new_reward` | same `n`, other `at`: its own answer, and the first unchanged |
| `test_a_new_session_forgets_and_the_same_session_does_not` | as named |

  Plus `test_every_dose_gets_exactly_one_answer_by_its_deadline`: 500 seeded random runs mixing doses,
  missing, late and early ends, gaps and resends, asserting one distinct answer per (`n`, `at`), each
  no later than its `end + ANSWER_NS` rounded up to the next tick.
- [ ] **Step 2: Run** `pytest tests/test_identity_answers.py -v`. Expected: FAIL, no module `answers`.
- [ ] **Step 3: Implement `Answers`** to the rules above.
- [ ] **Step 4: Run it.** Expected: PASS. Then change the gap rule to answer `nobody`, see the stall
  test fail, and put it back.
- [ ] **Step 5: Commit** `Identity feed: one answer per reward`.

### Task 3: The service and the stand-in

**Files:**
- Create: `wl_touchtrain/faceid/service.py`, `wl_touchtrain/faceid/standin.py`
- Test: `tests/test_identity_service.py`

**Interfaces:**
- Consumes: Tasks 1 and 2.
- Produces:
  - `Frame(reading: Reading, look: Look, jpeg: bytes | None)`; `reading.jpeg` is left `None` by a source.
  - `Source` (Protocol): `model: str`, `animals: frozenset[str]` (known to the model),
    `judges_drinking: bool`, `frames() -> Iterator[Frame]`, which blocks between frames.
  - `Service(source, path, clock=time.monotonic_ns)`, with `start()` and `stop()`.
  - `standin.Scripted(script: dict, clock)`, a `Source`, and
    `python -m wl_touchtrain.faceid.standin SCRIPT.json --socket PATH`.
- **Script format:** `{"animals": ["m07"], "judges_drinking": true, "frame_ms": 100, "steps": [...]}`.
  Each step has `at_ms` and holds until the next: `seen`, `animal`, `confidence`, `animals`, `drinkers`,
  `unknown_drinker`, `unsure`, `spout_seen` (default true), or `"stalled": true` for no frames, or
  `"frozen": true` for frames whose count does not advance. Times count from the first `hello`.

**Behaviour:**
- One thread reads the source, one accepts and reads the host, one writes. The writer takes answers
  first, from an unbounded queue, then the newest reading from a slot of one. An overwritten reading
  is dropped; its picture is offered again with the next reading.
- Before a valid `hello` nothing is sent. A `reading` names only animals in `hello.animals` that the
  model knows; any other face is `unknown`. An animal outside that set who drinks is an unknown drinker.
- A frame whose (`run`, `frame`) does not advance sends no reading and gives `Answers` no look.
- A new connection gets the old one closed with `error` `replaced`. A broken line gets `error` with
  the `FeedError` kind, then a close. `session`, `dose` and the rest reach `Answers` under one lock.
- An answer that falls due with no connection stays in `Answers` and goes out when its `dose` is resent.
- `start()` on an existing socket path tries to connect: refused means a leftover, which is removed;
  answered means a live service, and it raises. The socket's mode is 0660.

- [ ] **Step 1: Write the failing tests** against real sockets, with a short path from
  `tempfile.mkdtemp(dir="/tmp")` (a socket path is limited to about 104 bytes on macOS) and waits on
  received lines with a 5 s limit, never bare sleeps:

| Test | Asserts |
|---|---|
| `test_hello_then_readings_then_an_answer` | the spec's §4 exchange, through the stand-in |
| `test_an_empty_cage_keeps_sending_nobody` | several `nobody` readings with rising `frame` |
| `test_a_stalled_or_frozen_camera_sends_no_readings` | none while stalled, none while frozen; the connection stays open |
| `test_a_new_animal_is_accepted_and_listed` | `unknown_animals == ("m99",)`; its face reads `unknown` |
| `test_another_proto_is_refused` | `error` `proto`, then end of file |
| `test_the_newest_connection_wins` | the first gets `replaced`, the second gets readings |
| `test_an_answer_due_while_disconnected_arrives_on_resend` | one answer, the right one |
| `test_a_host_that_stops_reading_loses_readings_not_answers` | 200 answers all arrive in order, and the source thread kept its pace |
| `test_picture_pacing` | with a fake clock: at most one per 2 s; a new unknown face gets one at once unless one went out under 1 s ago |
| `test_a_leftover_socket_file` | starts over a dead one; raises over a live one, which keeps working |

- [ ] **Step 2: Run** `pytest tests/test_identity_service.py -v`. Expected: FAIL, no module `service`.
- [ ] **Step 3: Implement both modules.** `stop()` joins every thread and removes the socket file.
- [ ] **Step 4: Run it five times over** (`for i in 1 2 3 4 5; do pytest tests/test_identity_service.py -q || break; done`).
  Expected: PASS each time.
- [ ] **Step 5: Commit** `Identity feed: the service and a scripted stand-in`.

### Task 4: The vectors, the note and the manifest

**Files:**
- Create: `wl_touchtrain/faceid/vectors.py`, `docs/identity-vectors/identity-v1.json`, `docs/identity-feed-note.md`
- Modify: `README.md` (the document table), `wl.yaml` (`status`), the kiosk design's §14 row for
  "identity-sample format" (link the note)
- Test: `tests/test_vectors_identity.py`

**Interfaces — produces:** `python -m wl_touchtrain.faceid.vectors` writes the file, sorted keys,
byte for byte reproducible, holding:
- `proto`; `valid`: `{sender, line, msg}`; `invalid`: `{sender, line, kind}`;
- `scenarios`: `{name, why, judges_drinking, started_at, events, answers}`, where an event is
  `{now, look | dose | dose_end | session | tick}` and an answer is `{now, drank}`. There is one for every
  row of Task 2's table.

- [ ] **Step 1: Write the failing tests:** `test_the_file_is_what_the_generator_writes`,
  `test_every_line_decodes_as_recorded`, `test_every_scenario_replays`,
  `test_every_type_kind_and_reason_is_covered` (compared with the lists in `feed.py`), and
  `test_the_note_names_every_field_reason_and_constant` (each appears in the note's text).
- [ ] **Step 2: Run** `pytest tests/test_vectors_identity.py -v`. Expected: FAIL.
- [ ] **Step 3: Write the generator, run it, and write the note:** the spec's §3 and §4 as rules for an
  implementer, revision 1, with how to run the stand-in, and a Status section that says what is built
  and that no camera exists and nothing is measured.
- [ ] **Step 4: Run the whole suite and `wl-check`.** Expected: no failure, "no findings".
- [ ] **Step 5: Commit** `Identity feed: vectors and note revision 1`. After the merge and push the
  user approves, send wl-xcon the note's and the vector file's sha256.
