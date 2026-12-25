# Identity feed: interface note

**Revision 1, 2026-12-23. `proto` 1.** For wl-xcon, whose kiosk mode reads this feed: which animal is at
the screen, and who drank each reward. The design and its reasons are in
[`superpowers/specs/2026-12-23-identity-feed-design.md`](superpowers/specs/2026-12-23-identity-feed-design.md);
where the two differ, this note holds.

## Status

- **Built and tested:** the messages, the rule for each reward's answer, the socket service, and a
  scripted stand-in for the camera (`wl_xarcade/faceid/`), with
  [test vectors](identity-vectors/identity-v1.json).
- **Built since, tried on simulated pictures only** (`camera/`): the camera program behind this feed, with ready-made face networks and a
  judgement of who drank. The judgement is off, so wl-xcon is told `judge_off`, until people have checked it against real pictures.
- **Not there yet:** the camera itself (tentatively a Basler a2A2464-77umBAS, [`camera-choice.md`](camera-choice.md)), its driver, and
  any picture of the lab's animals.
- **Not measured:** every time limit in section 6 is a placeholder.

## 1. The connection

- The service listens on a Unix stream socket, `/run/wl-kiosk/identity.sock` (mode 0660). wl-xcon
  connects. Nothing leaves the PC. Whoever installs the service makes the folder, and gives wl-xcon's
  user a group in common with it.
- One JSON object per line, UTF-8, at most 524288 bytes with its newline.
- **wl-xcon sends `hello` first,** on every connection, and the service sends nothing before it. The
  newest connection to say `hello` wins, and the one before it gets `error` `replaced`. After
  `replaced`, **do not connect again at once:** two clients that did would displace each other for
  ever. One connection that has not said `hello` may wait; a second closes it.
- **The connection is over at end of file or at any socket error,** a reset included. If the service
  fails it closes the connection and removes the socket, to be restarted.
- An unknown field is ignored. An unknown `type`, a missing field or a value outside the rules below
  gets an `error`, and the service closes the connection. wl-xcon should do the same with a line it
  cannot accept: close, and connect again.
- All times are integer nanoseconds of the PC's `CLOCK_MONOTONIC`, 0 to 2^63 - 1.
- If wl-xcon reads slowly the service drops readings, never an answer, and never waits for it.

## 2. wl-xcon to the service

| `type` | Fields | When |
|---|---|---|
| `hello` | `proto`, `session`, `group`, `animals`, `unanswered` | first on every connection |
| `dose` | `n`, `at` | reward `n` is sent to the pump |
| `dose_end` | `n`, `at`, `given` | its delivery ended or failed |

- `proto` is 1. `session` and `group` are strings of 1 to 200 characters.
- `animals` lists the session's animal IDs, new ones included, each once. An ID is 1 to 8 lowercase
  letters or digits. **An animal the model does not know is accepted.**
- **`unanswered` lists every reward of this session that has had no `drank`,** each as `n`, `at` (its
  `dose`'s) and `end_at` (its `dose_end`'s `at`, or null if it has not ended). It is `[]` when there are
  none, and never absent. Section 4 says why.
  - Leave out a reward wl-xcon has already settled itself, and ignore a later answer to it.
  - **Settle in order: never leave out a reward while an earlier one is still listed.** The earlier one's
    time would no longer be cut short by it, and could take its drink.
- `n` is wl-xcon's reward number, from 1. A reward of several pump doses is one number.
- `dose.at` is when the reward was sent. **`n` and `dose.at` together name the reward** within its
  `session`: the same pair again is a resend, and the same `n` with another `at` is another reward.
- `dose_end.at` is when wl-xcon learned the outcome. It belongs to the newest `dose` with its `n`. The
  first one counts, and one earlier than its dose is ignored. The next `dose` may come before it.
- `given` is `yes` when every pump dose was witnessed, `no` when none was sent, and `uncertain` for
  anything else.
- A `hello` with a new `session` forgets every reward so far. With the same `session` it forgets none.

## 3. The service to wl-xcon

| `type` | Fields | When |
|---|---|---|
| `hello` | `proto`, `service`, `model`, `judges_drinking`, `unknown_animals`, `stale_ms`, `answer_ms` | the reply to `hello` |
| `reading` | `seen`, `animal`, `confidence`, `at`, `run`, `frame`, and sometimes `animals`, `jpeg` | every camera frame processed |
| `drank` | `n`, `dose_at`, `result`, `animal`, `animals`, `unknown_drinker`, `confidence`, `reason`, `run`, `frames` | once per reward, and again each time it is asked for |
| `error` | `reason` | before the service closes the connection |

- `service` and `model` are names for the record. `unknown_animals` lists those from `hello` that the
  model does not know. Their faces read as `unknown`.
- `judges_drinking` is false until the drinking judgement is validated. Every answer is then `judge_off`.
- An `error`'s `reason` is one of `too_long`, `not_json`, `unknown_type`, `missing_field`, `bad_value`,
  `proto` (one the service does not speak), `no_hello` (another message came first) or `replaced`.

### Readings

| `seen` | Means | `animal`, `confidence` | `animals` |
|---|---|---|---|
| `confirmed` | one face, matched | its ID, and 0 to 1 | absent |
| `nobody` | no face | null | absent |
| `unknown` | one face, not matched, or not in the session | null | absent |
| `several` | more than one face | null | those recognized; absent if none |

- **The threshold is wl-xcon's.** The service sends its best match with its confidence.
- `at` is when the frame reached the PC, not when it was exposed. `frame` is the camera's own count.
  `run` names one unbroken count and is never used twice, so `run` and `frame` name one picture.
- `jpeg` is the picture in base64, at most 262144 bytes before encoding.
- **A stopped camera sends no readings,** and neither does one whose count has stopped. There is no
  heartbeat. Judge by the age of the newest reading's `at`, not by when it arrived: older than
  `stale_ms` means the camera has stopped. An empty cage keeps sending `nobody`.

### Who drank

| `result` | Means | `animal`, `confidence` | `reason` |
|---|---|---|---|
| `animal` | this one animal drank | its ID, and 0 to 1 | null |
| `nobody` | the spout was in view throughout, and nobody drank | null | null |
| `not_judged` | the service cannot say | null | one of those below |

| `reason` | Means |
|---|---|
| `judge_off` | the service does not judge drinking yet |
| `restarted` | the reward is from before the service's record: it started later, or no longer keeps that far back (section 6) |
| `several` | two or more animals drank |
| `unsure` | someone drank, or may have, and the service could not tell who |
| `not_enrolled` | only an unrecognized animal drank |
| `camera_stopped` | nobody was seen drinking, but no frame came for over 2 s of the time judged |
| `view_blocked` | nobody was seen drinking, but the spout was not always in view |
| `cut_short` | nobody was seen drinking before the next `dose` came |

- The first reason that applies, in that order, is the one given.
- `animals` is always there, and may be empty. It names every recognized animal seen drinking, and `unknown_drinker` is true if there was, or
  may have been, a drinker who was not recognized. It is always true for `unsure`. **Every drinker is
  named only when `unknown_drinker` is false.** An animal outside the session counts as not recognized.
- `dose_at` repeats the `dose`'s `at`. `run` and `frames` (first, last) are the frames judged, or null
  if there were none. If the count restarted, they are the last run's.
- **The time judged** runs from `dose` to 3 s after `dose_end`, or to the next `dose` if that is sooner.
  A next `dose` exactly at the end cuts nothing.
- **Ignore a `drank` whose `n` and `dose_at` you do not know,** such as one from before wl-xcon restarted.
- **An answer never changes.** Water poured after it, as wl-xreward may do on re-arming, is not judged.

**What to credit** is the PI's rule, and wl-xcon's to apply:

| Answer | Credit |
|---|---|
| `animal` | that animal |
| `nobody`, or `not_judged` for any reason but the next row's | the animal that earned it |
| `several` with `unknown_drinker` false, and the earner not in `animals` | none: show the water apart as uncertain, with the drinkers named. It counts toward no animal's daily minimum, and as possibly drunk against an upper limit |

A manual press has no earner, so where the table says the earner it is unattributed. **A press with two
or more drinkers is wl-xcon's to decide:** the last row's rule was made for an earned reward. If no answer comes,
treat the reward as `not_judged` and record that no answer came. Allow a second more than `answer_ms`.

## 4. Reconnecting

Connect, and send `hello` with every unanswered reward in `unanswered`, whether or not its `dose` was
sent before. Then carry on: do not send those `dose`s again. The service sends each answer it already
has, and the others when they fall due.

**They come together because an answer depends on the next reward and never changes.** Told of one
reward and not yet of the next, the service would take a drink of the second for a drink of the first.
For the same reason it judges nothing while no one is connected, so **the deadline does not run during
an outage:** an answer that fell due then comes within `answer_ms` of the `hello`.

A `dose` or `dose_end` should be sent as soon as it happens. The service allows one 500 ms to arrive.

A service that restarted answers `restarted`, or `judge_off` if it does not judge. After wl-xcon itself
restarts, `unanswered` is `[]`: it has already credited those rewards.

## 5. Trying it without a camera

    python -m wl_xarcade.faceid.standin SCRIPT.json --socket /tmp/identity.sock

This is the real service with a script for a camera. Times count from the first `hello`.

    {"animals": ["m07"], "judges_drinking": true, "frame_ms": 100, "steps": [
        {"at_ms": 0},
        {"at_ms": 2000, "seen": "confirmed", "animal": "m07", "drinkers": ["m07"]},
        {"at_ms": 9000, "stalled": true}]}

The module's own text lists what a step may say. It needs Python 3.13 or later and nothing else.

**The vectors** are in `identity-vectors/identity-v1.json`:
- **`valid`:** a `line` from `sender` (`host` is wl-xcon), without its newline, and the `msg` it means,
  with every field given. An absent `animals` reads as empty and an absent `jpeg` as null.
- **`invalid`:** a line to refuse. `kind` is the reason this package gives; what matters is refusing it.
- **`pad_to`,** in either: add spaces until the line has that many bytes with its newline. **`line_hex`**
  stands in for `line` when the bytes are not text.
- **`scenarios`:** what the service is told (`events`, in order, each at `now`) and the `answers` it
  gives. `hello` and `disconnect` are the connection's; a `look` is what one frame showed at the spout and is internal to the service. wl-xcon can
  use the `dose`, `dose_end` and `answers` of each to test its crediting.

## 6. The time limits

| Limit | Value |
|---|---|
| `stale_ms` | 2000 |
| `answer_ms` | 2000: the longest an answer takes after the time judged ends |
| Time judged after `dose_end` | 3 s |
| Stand-in for a missing `dose_end` | 30 s after `dose` |
| The soonest answer | 500 ms after the time judged ends |
| Looks kept for judging a reward heard of late | 10 minutes |
| Pictures, most often | every 2 s |
| First picture of a new unknown face | 1 s after the last picture, at the soonest |

All are placeholders until a camera and the animals are measured. Take `stale_ms` and `answer_ms` from
the service's `hello`, not from here. While connected, an answer comes at most 35 s after its `dose`.

## Changes

- **Revision 1:** the first.
