# The kiosk's identity feed to wl-xcon: design

**Written 2026-12-23. Approved by the user the same day** (in the question dialog).
**Revised the same day** after wl-xcon's review of `09ef068` (its objection A1 and suggestions B1 to B10);
wl-xcon has no objection at `5272ca3`, and `unknown_drinker` is the addition it asked for then. The format in which this repository's camera service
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
  listens and wl-xcon connects. One client at a time: a new connection replaces the old
  one, which gets `error` `replaced`, so a test tool left connected cannot keep the kiosk paused. Nothing leaves the PC.
- One JSON object per line, UTF-8, at most 512 KiB. Each has a `type`. An unknown field is ignored;
  an unknown `type` or a broken line closes the connection with an `error` message giving the reason.
  A new `type` therefore needs a new `proto`. A `proto` the service does not speak gets `error` `proto`.
- **Times** are integer nanoseconds of the host's `CLOCK_MONOTONIC`, which both programs share.
- wl-xcon reads the socket outside its trial loop and keeps the newest reading in memory, so a frame
  never waits.
- **If wl-xcon reads slowly,** the service drops readings, never a `drank`, and never stops looking at
  the camera. wl-xcon's own sends must likewise never hold back a reward.

## 4. The messages [call]

**wl-xcon to the service**

| `type` | Fields | When |
|---|---|---|
| `hello` | `proto` 1, `session`, `group`, `animals` (the session's IDs, new animals included), `unanswered` (each reward with no answer yet: `n`, `at`, `end_at`) | on every connect |
| `dose` | `n`, `at` | reward `n` is sent to the pump |
| `dose_end` | `n`, `at`, `given` (`yes`, `no` or `uncertain`) | its delivery ended or failed |

**The service to wl-xcon**

| `type` | Fields | When |
|---|---|---|
| `hello` | `proto` 1, `service`, `model`, `judges_drinking`, `unknown_animals`, `stale_ms`, `answer_ms` | the reply to `hello` |
| `reading` | `seen`, `animal`, `confidence`, `at`, `run`, `frame`; sometimes `animals`, `jpeg` | **every camera frame the service processes** |
| `drank` | `n`, `dose_at`, `result`, `animal`, `animals`, `unknown_drinker`, `confidence`, `reason`, `run`, `frames` (first, last) | once per reward |
| `error` | `reason` | before the service closes the connection |

Example:

    {"type":"dose","n":41,"at":812345000000000}
    {"type":"dose_end","n":41,"at":812345310000000,"given":"yes"}
    {"type":"drank","n":41,"dose_at":812345000000000,"result":"animal","animal":"m07","animals":["m07"],"unknown_drinker":false,"confidence":0.97,"reason":null,"run":"20270301T081502Z-3f9a","frames":[9120,9211]}

### 4.1 Readings

- `seen` is wl-xcon's own set: `confirmed`, `nobody`, `unknown`, `several`. `animal` and `confidence`
  are given only for `confirmed`. **wl-xcon applies its threshold;** the service sends its best match.
- `animals` names the recognized animals in view when `seen` is `several`.
- `jpeg` is the picture, base64, at most 256 KiB before encoding. It comes with any kind of reading, at
  most every 2 s, since the PI asked to see who is at the kiosk (wl-xcon's kiosk design §2). The first
  reading of an unknown face also carries one, but never more than one picture a second in all.
- `frame` is the camera's own frame count. `run` names one unbroken count: a new string, never used
  before, each time the count restarts, the service restarts or the PC reboots. Together they let an
  offline reader match a reading to its exposure edge on `cam_frame_beh`. `at` is when the frame
  reached the PC, not when it was exposed.
- A staff assertion stays wl-xcon's. The service sends only what the camera saw.

### 4.2 A stopped camera

Readings are the only sign of life. There is no separate heartbeat, because one could go on while the
camera had stopped. An empty cage still sends `nobody` for every frame processed, and the service sends
no reading for a frame whose count has not advanced. wl-xcon's `alive()` is false when the connection is
down, or when the newest reading's `at` is older than its limit: **the reading's age counts, not when it
arrived,** so a backlog cannot look live. `stale_ms` (2000 to start) is the service's figure; wl-xcon may
set a shorter one. Until the limit passes, the last animal seen still reads as present.

### 4.3 Who drank it

- **The key is wl-xcon's reward number** `n` with its `dose` time `at`, within its `session`. `drank`
  repeats that time as `dose_at`. The same pair is a resend; the same `n` with another `at` is a
  different reward, judged on its own and never given the old answer. A reward of several pump doses
  is one number and gets one answer.
- **`dose_end`:** `at` is when wl-xcon learned the outcome. `given` is `yes` when every pump dose was
  witnessed, `no` when none was sent, and `uncertain` for anything else, a part-delivered reward
  included. The next `dose` may come before it. A `dose_end` after the answer changes nothing.
- **The time judged** runs from `dose` to 3 s after `dose_end`, or to the next `dose` if that is
  sooner. If no `dose_end` comes within 30 s, that moment stands in for it. If the next `dose` cut the
  time short and nobody was seen drinking, the answer is `not_judged`, `cut_short`, never `nobody`.
- **Water poured late is not judged.** After a disarm wl-juicer may hold a reward and pour it on
  re-arming, after its answer was sent. That answer stands; wl-xcon's record marks the dose late (R78).
  At most one reward can be held this way (R106).
- **The deadline:** the answer is sent within `answer_ms` (2000 to start) of that time's end, and not
  in its first 500 ms, when a `dose` that cuts it may still be on its way. It does not run while the
  connection is down.
- **`result` is one of three:**

| `result` | Means | wl-xcon credits |
|---|---|---|
| `animal` | this one animal, named in `hello` and known to the model, was seen drinking | that animal |
| `nobody` | the spout was in view throughout and nobody drank | the earner |
| `not_judged` | the service cannot say; `reason` tells why | the earner |

  A manual press has no earner, so wl-xcon records its last two results as unattributed. The crediting
  is the PI's existing rule. What is new is that the record can tell the last two apart.
- **`reason`** for `not_judged`: `judge_off`, `camera_stopped`, `view_blocked`, `unsure`, `several`,
  `not_enrolled` (an unknown face drank), `cut_short` or `restarted`.
- **If two animals drink from one reward,** the answer is `not_judged` with `several`, so the earner is
  credited and the record shows why (user, 2026-12-23). Not chosen: naming whoever drank longest.
  `animals` names the recognized animals seen drinking, and `unknown_drinker` is true if any other
  drinker was not recognized, since that one may be the earner.
- **When every drinker is named and the earner is not among them,** wl-xcon shows the water apart, as
  uncertain, with the drinkers named: toward no animal's daily minimum, and as possibly drunk against
  an upper limit ("Show it apart", asked by wl-xcon and confirmed by the user here, 2026-12-23). That crediting is
  wl-xcon's to build.
- **Until the drinking judgement is validated** (kiosk design §8.2), `judges_drinking` is false and
  every answer is `not_judged`, `judge_off`, sent as soon as `dose_end` comes.
- The service applies its own validated threshold for drinking, and never changes an answer it sent.

### 4.4 Reconnecting

wl-xcon connects again and sends `hello`, whose `unanswered` gives every reward still without an answer,
all at once. **The service judges nothing while disconnected.** (Changed 2026-12-23, after the build's
final review: sending them again one by one let the service judge a reward before it heard of the next
one, or of its own end, and credit the wrong animal for good.) The service repeats an answer it already gave. A service that restarted and has no
record of a reward answers `not_judged`, `restarted`. After wl-xcon itself restarts it sends nothing
again: it has already credited those rewards.

**Animals the model does not know are accepted.** The service lists them in `unknown_animals`, sends
their faces as `unknown`, and answers `not_enrolled` if one drinks. Staff-asserted enrollment (D17)
depends on this: a refusal would pause the kiosk for the whole group.

## 5. What gets built here

1. `docs/identity-feed-note.md`: this format as a versioned note, announced to wl-xcon with its sha256.
2. `wl_touchtrain/faceid/feed.py`: encode, decode and check the messages. Standard library only.
3. `docs/identity-vectors/identity-v1.json`: example messages, valid and invalid, and short scenarios.
4. A scripted stand-in service with no camera, so both repositories can test against the same thing.

Python, since nothing here is real time: it runs at a few frames a second, outside the trial loop.

## 6. Tests

Each has a control that must fail. The main ones: a service that stops sending readings reads as
stopped, never as `nobody`; every `dose` gets exactly one answer by its deadline, including with a
lost `dose_end`, a dropped connection and a restarted service; a repeated `dose` never gets a second,
different answer; a reused `n` never gets the old one; and a group with a new animal still connects.

## 7. Left open

- **Whether the pictures of each reward's drinking are kept,** and for how long. R73 makes it
  possible. It is a storage and records question for the user, and `frames` already names the pictures.
- The 3 s, 30 s, 2000 ms and 2000 ms values, until a camera and the animals are measured.
- Whether the chosen camera's frame count includes frames it dropped. Matching frames to exposure
  edges depends on it, so it becomes a requirement when the camera is chosen.
- What a picture costs a trial frame on wl-xcon's side, which it will measure.
