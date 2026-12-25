# The kiosk's camera program

`kiosk-camera` takes the camera's pictures, tells wl-xcon who is at the screen and who drank
([the feed's note](../docs/identity-feed-note.md)), logs every picture for wl-xsavefile
([the log's note](../docs/picture-log-note.md)) and keeps some of them. The design is
[here](../docs/superpowers/specs/2026-12-23-camera-program-design.md).

**So far the camera is simulated.** What it sees is scripted, or looked for in the simulated pictures by the face networks. The driver for
the real camera is written in a private lab repository, shared with the behavior cameras. Nothing here has seen an animal of ours, and nothing about its accuracy or its speed on the
kiosk is known.

## Build and run

Needs CMake 3.28, Ninja, a C++20 compiler and TurboJPEG 3 (Fedora: `turbojpeg-devel`; macOS: `brew install jpeg-turbo`). The first
build fetches wl-xgaze at a pinned commit, and by checksum what that needs and ONNX Runtime 1.32.0. Of wl-xgaze only its camera library, `xcore`, is built.

```
cmake -S camera -B camera/build -G Ninja && cmake --build camera/build
camera/build/kiosk-camera --settings my-settings.toml
```

`settings.example.toml` holds every setting, and none has a default. On the kiosk: `sudo cmake --install camera/build`, put the settings in
`/etc/wl-kiosk/camera.toml` and the script they name (`scripted.example.json` is one) in `/etc/wl-kiosk/scripted.json`, and start
`wl-kiosk-camera`, which `deploy/host/install.sh` installs and leaves off. The pictures' list, `kept.csv`, has a row for each reason a
picture was kept: one near two rewards has a row for each.

## Recognition

With `recognition.kind = "networks"` the program looks at the pictures with a **model folder**: three networks, the known animals'
pictures as numbers, and `model.json`, which describes them with each file's checksum (`wl_xarcade/faceid/model.py`). Whatever is
missing or changed is refused by its name. The networks come from [`networks/convert.py`](networks/README.md).

- **Who is there:** a face is compared with the known pictures. Its confidence is 0 until several pictures in a row name the same animal.
  A face far from all of them is `unknown`, and two faces are `several`.
- **Who drinks:** the mouth near the spout, and the same name in several pictures in a row there too. Staff take a picture at the installation, with nobody there, and mark the spout in it
  (`[spout]` in the settings).
- **Nobody has checked who drinks yet**, so wl-xcon is told `judge_off`. The program judges all the same and writes a row a reward to
  `<day>/judged.csv`, for people to compare with the pictures. A reward still open when the program ends has no row.

### Making the model folder

On a workstation, with the kiosk's pictures and wl-xcon's sessions copied to it. None of what this makes goes into this repository.

1. For some days, `pictures.training = true`, and staff name the animal at the screen in wl-xcon, one at a time. Plan for 300 pictures of
   each animal over 10 days.
2. `python camera/networks/convert.py NETWORKS`, once ([its README](networks/README.md)).
3. `python -m wl_xarcade.faceid.enroll join …` names each picture by its time, finds its face, and lists the namings it left out: with no
   end, longer than the limit you give, or while the camera saw another animal. It also leaves out the end of each naming, as long as your
   longest trial: wl-xcon writes a command's time between trials, so the animal may have gone before.
4. Look at each page in `WORK/sheets`, the most doubtful faces first, and put the line it makes in `WORK/struck.txt`.
5. `python -m wl_xarcade.faceid.enroll fit --name NAME WORK MODEL` writes the model folder and `report.md`. The report counts, on days
   held back, how often each animal is named rightly, wrongly or not at all, at each threshold, and how often it would be given another's
   name if it were a stranger. **The PI reads it and sets the threshold in wl-xcon.**
6. Copy MODEL to the kiosk, name it in `recognition.folder`, and start the program again.

`join` and `fit` never write over a folder.

### Checking who drank

Before the judging is switched on, people look at rewards and a report says how often the program was right. It needs a kiosk that runs with
`recognition.kind = "networks"` and keeps pictures around rewards. On a workstation, with the kiosk's pictures copied to it and `pip install -e ".[enroll]"` done:

1. `python -m wl_xarcade.faceid.drank sample --pictures PICTURES --animals a01 a02 --rewards 300 --seed 1 WORK` takes rewards by chance.
   Name every animal that can reach the spout. Take many days, with `--from` and `--to` if the spout or its settings changed; one sample is
   of one model (`--model`, which `judged.csv` names with a part of its checksum).
2. Open `WORK/page.html`, give your initials, and mark for each reward every animal that drank. The page does not say what the program
   judged, so do not look in `WORK/rewards.json` first. Save the answers. A second person does the same, at least for some, to show how sure
   people are. Do not leave hard rewards at the end unmarked: they would count as not reached.
3. `python -m wl_xarcade.faceid.drank report WORK answers-kk.csv answers-ab.csv > report.md` counts right, wrong and unsettled at each
   threshold, and lists every wrong and unsettled answer with its picture.

With none wrong of 300 *named* rewards, the true share of wrong ones may still be 1.3%. **The PI decides from the report**; no threshold for
who drank exists in the program yet, and switching the judging on is a change to it (`judges_drinking` in `looking.cpp`).

`kiosk-faces FOLDER [THREADS]` prints what the networks find in JPEG files, and the milliseconds each stage took.

## Files

| | |
|---|---|
| `feed`, `answers`, `service` | the feed. The same as `wl_xarcade/faceid/` in Python, which is the reference |
| `pictures` | the camera's thread, its log, and the last few seconds |
| `keep`, `storage` | which pictures go to the disk, and the one thread that writes there |
| `model`, `networks`, `judge` | the model folder, its networks, and deciding from the faces they find |
| `looking`, `unheard` | the recognizer made of those, the spout's view, and the judging that nobody hears |
| `recognize`, `settings`, `kiosk_camera` | what a picture shows, the settings, and the program |
| `kiosk_faces` | the networks on JPEG files |
| `*_check` | tools for the tests only |

## Tests

`pytest tests/test_camera_*.py` builds it and runs everything here. `camera/linux/test.sh` does so in Fedora 44, three times at
once: as it ships, with the memory sanitizers, and with the thread sanitizer. The networks are tested with tiny made-up ones
(`tests/tiny_networks.py`). The real ones are compared with Python where `KIOSK_NETWORKS` is a folder that `convert.py` made,
`KIOSK_PHOTOS` one of JPEG files, and Python has `onnxruntime`.
