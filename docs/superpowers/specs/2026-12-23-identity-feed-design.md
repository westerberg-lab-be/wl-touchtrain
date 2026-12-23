# The kiosk's identity feed to wl-xcon: design

**Written 2026-12-23. Approved by the user the same day** (in the question dialog). The format in which this repository's camera service
tells wl-xcon who is at the screen and who drank each reward (wl-xcon's XC-681 and XC-645; our
kiosk design §8 and §14; ruling R73). No camera exists yet: every time below is a placeholder until
it is measured.

**Marking.** **(user)** is the user's choice. **[call]** is this design's, open to correction.

## 1. Why, and what it covers

wl-xcon's kiosk mode refuses to start without this feed. Its side is written against an interface of
four questions (`wl_xcon/identity.py`): the latest reading, who drank dose `n`, the latest frame, and
whether the source is alive. This design gives each one a message.

- **Goals.** wl-xcon can build and test its side before the camera is chosen. A stopped camera never
  reads as an empty cage. Every reward gets exactly one answer, by a deadline.
- **Not here.** The face model, the drinking judgement, camera capture, enrollment tools, and whether
  the pictures of each reward's drinking are kept (§7). The touch panel's axes and contact size, the
  rest of XC-681, wait for phase 0.
- **It has failed if** a trial frame ever waits on the feed, or a missing judgement is recorded as
  "nobody drank".

## 2. Approaches

| | Live connection | Shared files | A library inside wl-xcon |
|---|---|---|---|
| A crash | shows at once | shows when the file looks old | takes the task down too |
| Reward numbers | sent as a message | need a second file | a call |
| Cost | reconnect code on both sides | least code | wl-xcon would import this package, which it does not do |

**Chosen (user, 2026-12-23): the live connection.**

## 3. The connection [call]

- A Unix stream socket on the kiosk PC, `/run/wl-kiosk/identity.sock`, named for the
  machine class and not for this package, so renaming the package changes nothing here. The camera service
  listens and wl-xcon connects. One client at a time. Nothing leaves the PC.
- One JSON object per line, UTF-8, at most 512 KiB. Each has a `type`. An unknown field is ignored;
  an unknown `type` or a broken line closes the connection with an `error` message giving the reason.
- **Times** are integer nanoseconds of the host's `CLOCK_MONOTONIC`, which both programs share.
- wl-xcon reads the socket outside its trial loop and keeps the newest reading in memory, so a frame
  never waits.

## 4. The messages [call]

**wl-xcon to the service**

| `type` | Fields | When |
|---|---|---|
| `hello` | `proto` 1, `session`, `group`, `animals` (the enrolled IDs) | on every connect |
| `dose` | `n`, `at` | reward `n` is sent to the pump |
| `dose_end` | `n`, `at`, `given` (`yes`, `no` or `uncertain`) | its delivery ended or failed |

**The service to wl-xcon**

| `type` | Fields | When |
|---|---|---|
| `hello` | `proto` 1, `service`, `model`, `judges_drinking`, `stale_ms`, `answer_ms` | the reply to `hello` |
| `reading` | `seen`, `animal`, `confidence`, `at`, `run`, `frame`, and `jpeg` for some unknown faces | **every camera frame the service processes** |
| `drank` | `n`, `result`, `animal`, `confidence`, `reason`, `run`, `frames` (first, last) | once per reward |
| `error` | `reason` | before the service closes the connection |

Example:

    {"type":"dose","n":41,"at":812345000000000}
    {"type":"dose_end","n":41,"at":812345310000000,"given":"yes"}
    {"type":"drank","n":41,"result":"animal","animal":"m07","confidence":0.97,"reason":null,"run":3,"frames":[9120,9211]}

### 4.1 Readings

- `seen` is wl-xcon's own set: `confirmed`, `nobody`, `unknown`, `several`. `animal` and `confidence`
  are given only for `confirmed`. **wl-xcon applies its threshold;** the service sends its best match.
- `jpeg` is the picture, base64, sent with an unknown face at most once a second.
- `frame` is the camera's own frame count and `run` changes whenever that count restarts. Together
  they let an offline reader match a reading to its exposure edge on `cam_frame_beh`. `at` is when the
  frame reached the PC, not when it was exposed.
- A staff assertion stays wl-xcon's. The service sends only what the camera saw.

### 4.2 A stopped camera

Readings are the only sign of life. There is no separate heartbeat, because one could go on while the
camera had stopped. An empty cage still sends `nobody` for every frame processed. wl-xcon's `alive()`
is false when the connection is down, or when no reading has come for `stale_ms` (2000 to start).

### 4.3 Who drank it

- **The key is wl-xcon's reward number** `n`, within its `session`. A reward of several pump doses is
  one number and gets one answer.
- **The time judged** runs from `dose` to 3 s after `dose_end`, or to the next `dose` if that is
  sooner. If no `dose_end` comes within 30 s, that moment stands in for it.
- **The deadline:** the answer is sent within `answer_ms` (2000 to start) of that time's end.
- **`result` is one of three:**

| `result` | Means | wl-xcon credits |
|---|---|---|
| `animal` | this enrolled animal was seen drinking | that animal |
| `nobody` | the spout was in view throughout and nobody drank | the earner |
| `not_judged` | the service cannot say; `reason` tells why | the earner |

  The crediting is the PI's existing rule. What is new is that the record can tell the last two apart.
- **`reason`** for `not_judged`: `judge_off`, `camera_stopped`, `view_blocked`, `unsure`, `several` or
  `restarted`.
- **If two animals drink from one reward,** the answer is `not_judged` with `several`, so the earner is
  credited and the record shows why (user, 2026-12-23). Not chosen: naming whoever drank longest.
- **Until the drinking judgement is validated** (kiosk design §8.2), `judges_drinking` is false and
  every answer is `not_judged`, `judge_off`.
- The service applies its own validated threshold for drinking, and never changes an answer it sent.

### 4.4 Reconnecting

wl-xcon connects again, sends `hello`, then sends again the `dose` and any `dose_end` of each reward
still unanswered. The service repeats an answer it already gave. A service that restarted and has no
record of a reward answers `not_judged`, `restarted`. If wl-xcon's `hello` names a group or an animal
the loaded face model does not know, the service refuses with `error`.

## 5. What gets built here

1. `docs/identity-feed-note.md`: this format as a versioned note, announced to wl-xcon with its sha256.
2. `wl_touchtrain/faceid/feed.py`: encode, decode and check the messages. Standard library only.
3. `docs/identity-vectors/identity-v1.json`: example messages, valid and invalid, and short scenarios.
4. A scripted stand-in service with no camera, so both repositories can test against the same thing.

Python, since nothing here is real time: it runs at a few frames a second, outside the trial loop.

## 6. Tests

Each has a control that must fail. The main ones: a service that stops sending readings reads as
stopped, never as `nobody`; every `dose` gets exactly one answer by its deadline, including with a
lost `dose_end`, a dropped connection and a restarted service; and a repeated `dose` never gets a
second, different answer.

## 7. Left open

- **Whether the pictures of each reward's drinking are kept,** and for how long. R73 makes it
  possible. It is a storage and records question for the user, and `frames` already names the pictures.
- The 3 s, 30 s, 2000 ms and 2000 ms values, until a camera and the animals are measured.
- Whether the chosen camera's frame count includes frames it dropped. Matching frames to exposure
  edges depends on it, so it becomes a requirement when the camera is chosen.
- wl-xcon's review. The format is theirs to object to before either side builds on it.
