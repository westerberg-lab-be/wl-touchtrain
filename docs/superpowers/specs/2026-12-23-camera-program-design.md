# The kiosk's camera program

*Approved by the user, 2026-12-23. The user chose: all in C++; ready-made models first, our own later; keep training pictures and
pictures around rewards.*

## 1. What it is for

wl-xcon starts no trial until one known animal is at the screen, and credits each reward to the animal seen drinking
it. This program is what looks. It takes the camera's pictures, says who is there and who drinks, and answers wl-xcon
over the connection already agreed ([`identity-feed-note.md`](../../identity-feed-note.md)). It also gathers the
labelled pictures the recognition is built from.

**Goals.** It never names an animal it is not sure of. It never blocks the camera. Everything but the real camera, the
light and the accuracy is tested before any part is bought.

**Not here.** Crediting (wl-xcon's), staff's naming of animals (wl-xcon's console), training our own networks (second
stage, §8), and the camera's own driver (wl-xeyes', its XY-002, planned and not built),
and joining pictures to the recorder's edges (§5).

**What would make it a failure:** a wrong animal named with confidence, since that animal's water and record would be
another's; or a stopped program that looks like an empty cage.

## 2. Ways considered

| | Trade-off |
|---|---|
| Two parts: C++ takes pictures, Python recognizes | Keeps our Python service. Two programs, and pictures copied between them |
| **One C++ program (the user's choice)** | One thing to run, and the fastest. Our Python service must be written again in C++ |
| All Python | Simplest, but a second camera driver in the lab |

**The Python service stays, as the reference.** The C++ one must give the same answers: it runs through the same
example file (`docs/identity-vectors/identity-v1.json`), and one set of tests drives both over the real connection, each playing
the same scripts. Python tests that reach inside the service are written again in C++. This is how the bridge's firmware
is already held to its Python model. wl-xcon keeps testing against the Python stand-in.

## 3. What is reused

| From | What | How |
|---|---|---|
| wl-xeyes | The `Camera` interface, the simulated, file and pushed cameras, the picture record | The few source files we need, from its public repository at a pinned commit, behind one thin file of ours. Its whole library would bring the eye tracker along. When the lab's shared camera library (`xcore`, planned by wl-xspectator) exists, we use that |
| wl-xspectator | The model folder's rules (nothing has a default, a wrong field is refused by name), its pinned ONNX Runtime 1.32.0, its export tool's approach | Followed, not linked: its work is not published yet, and its folder fits whole-picture models, not face crops |
| This repository | The feed, its rules for who drank, its example file and tests | Written again in C++, held to the Python |

## 4. How it works

One program, `kiosk-camera`, in `camera/`. Four threads:

1. **Camera.** Takes each picture, logs it, and puts it in a ring holding the last few seconds. Nothing else may make it
   wait. If the camera is lost it closes and opens it again, and says so.
2. **Recognition.** Takes the newest picture, skipping any it had no time for:
   find faces → find the mouth and eyes in each → say who each is → decide the reading, and what was seen at the spout.
3. **The feed.** The agreed connection to wl-xcon.
4. **Storage.** Writes the kept pictures and the log.

**Deciding who.** wl-xcon owns the threshold for acting on a name, and staff set it there. This program sends its best
match and how sure it is, 0 to 1.

- A face too unlike every known animal is `unknown`. Where that line lies is fitted by the enrolling tool and kept in
  the model folder.
- **How sure** is the enrolling tool's own measure on days it was not fitted on. It is sent as 0 until the last few
  pictures name the same animal, because one wrong picture could otherwise end an animal's trial.
- A picture with two faces is `several`, whoever they are.
- **With no animal enrolled yet it runs all the same:** every face is `unknown`. That is how the first training pictures
  are taken.

**Deciding who drinks.** The mouth within a set distance of the spout's place in the picture; staff mark that place at each
installation.

- The mouth is hidden, and a face covers the spout: unsure.
- The spout's place is dark or looks unlike it did at installation, with no face there: the spout is out of view.
- **`judges_drinking` stays false** until this is checked, so every answer to wl-xcon is `judge_off`, and it credits
  as it does without a camera. Meanwhile a second copy of the judging runs unheard, its answers going to the log. Staff
  look through the pictures of a sample of rewards and mark who drank, and the tool compares the two.

**Speed.** The camera runs at 30 pictures a second. Recognition must manage at least 5 a second, each within 300 ms of
its arrival (my call; not measured on anything yet).

**When something fails**, readings stop and wl-xcon pauses the kiosk; it never reads as "nobody". If a thread fails the
program ends, and the computer starts it again.

## 5. Joining pictures to the recorder

The camera's exposure signal reaches the recorder, one edge a picture. From wl-xeyes' study of the driver
(on paper, no camera yet):

- A picture damaged on USB still counts as one edge. It is logged as incomplete and never looked at.
- The camera's count starts again at 0 whenever pictures start, so each start gets a new `run`, as the feed has it.
- The number alone is not proof. The log keeps every picture's number, camera time, arrival time and completeness, so
  the join can also compare the times and the totals. It gives each time on the computer's running clock and in UTC, with
  the boot's ID, since the running clock starts again at a restart.

**This program supplies the log; wl-xpreproc makes the join** (agreed in principle 2026-12-23; its design and date are to
come). At its asking the log also has:

- a row for each run's start and stop, with the time, the frame rate and the exposure;
- between runs, a pause of at least 1 s with no exposures, so that a run's first edge stands out.

Whether the camera's time marks the exposure's start or its end, and whether it can expose without counting, only the real
camera can show.

## 6. What is kept

| | When | How much |
|---|---|---|
| Training pictures | while `training` is on in the settings, and a face is there | up to 2 a second |
| Reward pictures | from 1 s before each reward until 3 s after it ends, judging on or off | up to 5 a second |
| Unsure faces | while `training` is off | up to 1 every 10 s |
| The log | always | one line a picture, no image |

Whole pictures, as JPEG, under `/var/lib/wl-kiosk/pictures/<day>/`, each named by its run and number. At a **guessed**
250 kB each, two a second for three hours is about 5 GB a day. *(2026-12-24, at 2448 × 2048:
public photos came to about 1.3 MB each, so 500 rewards a day would take 16 GB. `pictures.reward_half` keeps a reward's pictures at half
width and height, about 0.25 MB each or 3 GB a day, except while training pictures are kept. The program takes that size at 30 a second
in 690 MB of memory, and recognition took the same processor time as at 1440 × 1080: it is spent in the networks, not on the picture.)* **It never deletes anything.** When the disk has less
free than the settings ask, it stops keeping pictures, goes on recognizing, and logs a warning.

## 7. From pictures to names

An offline tool in Python, `wl_xarcade/faceid/enroll.py`; nothing about it is live.

1. **Join.** wl-xcon records when staff named an animal and when they ended it, one animal at a time. The tool gives each
   picture that name by its time. A picture with two faces, or from a time nobody was named, is left out.
2. **Check.** It writes a sheet of small pictures per animal, and staff strike out wrong ones.
3. **Fit**, on some days, and **test on other days**. Splitting the pictures at random would flatter it: one published
   set gave 76% that way and 57% across days (different animals, so only a hint).
4. **Test strangers:** leave each animal out in turn, and count how often it is called by another's name.
5. **Write the model folder and a report:** how often each animal is named rightly, wrongly or not at all, at each
   threshold. **The PI reads it and sets the threshold in wl-xcon.** The tool sets none.

Plan for about 300 pictures an animal over at least 10 days (Cabrera-Moreno 2022: long-tailed macaques, a cage
touchscreen, gray pictures).

**The model folder** holds the three networks, the known animals' numbers, and one description with each file's checksum.
The program refuses a folder with anything missing or changed, and names what. A folder with no known animals is allowed.

## 8. The models

| Stage | Finds the face | Finds mouth and eyes | Says who |
|---|---|---|---|
| **First: ready-made** | PrimateFace RF-DETR, 137 MB | PrimateFace HRNet, 41 MB | DINOv2-small, 88 MB, with the closest known pictures |
| **Second: our own** | small networks trained on our pictures, which the first stage labels | the same | a small gray network |

- The second stage is a later design. It changes the folder, not the program. Where it is trained is to be agreed with wl-xeval.
- All three are published under Apache 2.0. PrimateFace's authors trained on many pictures whose owners set their own
  terms; the user was told this before choosing.
- They are fetched and converted by a tool, checked against fixed checksums, and **never put in this public repository**.
- **None was tested on macaques at 940 nm**, or with a spout over the mouth. That is the main risk.
- They run on the processor first. The graphics card also draws the screen, so it is used only if the processor is too
  slow and the display's timing is shown not to suffer. Neither speed is measured.

## 9. Tests, before there is a camera

- **The feed:** every example and service test passes on both programs. A planted fault in the C++ must fail them.
- **The camera thread:** simulated pictures that are lost, late, frozen, incomplete or restarted. Each reaches the log
  as it should, and from the log alone the test can tell which exposure each picture was.
- **Recognition with scripted faces:** two animals, a stranger, a close call, a flicker between names. A stranger is
  never named, with a planted fault to show that the test would catch it.
- **The real networks on public macaque pictures**, turned gray: that they load and find faces, in C++ as in Python.
  This says nothing about accuracy here.
- **The enrolling tool** on made-up animals with known answers, including a wrong label and a day unlike the others.
- **A day in an hour:** memory does not grow, and a full disk stops the pictures and nothing else.

Linux (Fedora 44 in a container) and macOS both build and run it.

## 10. Order of work

1. The feed in C++, against the examples and tests.
2. The camera thread, the log and the ring, on wl-xeyes' simulated camera.
3. Keeping pictures.
4. The model folder and recognition, first scripted, then the real networks.
5. The enrolling tool.
6. The service file for the computer's setup, installed and left off.

Then it waits for wl-xeyes' camera driver, the camera, and animals.

## 11. My calls, to correct

- `training` is a switch staff set in the settings file, not something wl-xcon sends. The names still come from wl-xcon.
- Pictures, not video, and JPEG, not lossless.
- Recognition is offline-tested by day, never by random split.
- 2, 5 and 0.1 pictures a second, and the speeds in §4, are starting values.

## 12. Asked of others

- **wl-xeyes:** a mark for an incomplete picture, in its interface and its simulated camera (its XY-095, planned); and a
  picture file that need not name an eye, since its file and pushed cameras refuse one without.
- **wl-xpreproc:** the join of §5. It sees the log's format before it is fixed.
