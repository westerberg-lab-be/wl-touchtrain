# The kiosk's camera program

`kiosk-camera` takes the camera's pictures, tells wl-xcon who is at the screen and who drank
([the feed's note](../docs/identity-feed-note.md)), logs every picture for wl-xpreproc
([the log's note](../docs/picture-log-note.md)) and keeps some of them. The design is
[here](../docs/superpowers/specs/2026-12-23-camera-program-design.md).

**So far the camera is simulated and what it sees is scripted.** The face networks are part 2, and the driver for the real
camera is wl-xeyes' to write. Nothing here has seen an animal.

## Build and run

Needs CMake 3.28, Ninja, a C++20 compiler and TurboJPEG 3 (Fedora: `turbojpeg-devel`; macOS: `brew install jpeg-turbo`). The first
build fetches three pinned sources.

```
cmake -S camera -B camera/build -G Ninja && cmake --build camera/build
camera/build/kiosk-camera --settings my-settings.toml
```

`settings.example.toml` holds every setting, and none has a default. On the kiosk: `sudo cmake --install camera/build`, put the settings in
`/etc/wl-kiosk/camera.toml` and the script they name (`scripted.example.json` is one) in `/etc/wl-kiosk/scripted.json`, and start
`wl-kiosk-camera`, which `deploy/host/install.sh` installs and leaves off. The pictures' list, `kept.csv`, has a row for each reason a
picture was kept: one near two rewards has a row for each.

## Files

| | |
|---|---|
| `feed`, `answers`, `service` | the feed. The same as `wl_xarcade/faceid/` in Python, which is the reference |
| `pictures` | the camera's thread, its log, and the last few seconds |
| `keep`, `storage` | which pictures go to the disk, and the one thread that writes there |
| `recognize`, `settings`, `kiosk_camera` | what a picture shows, the settings, and the program |
| `*_check` | tools for the tests only |

## Tests

`pytest tests/test_camera_*.py` builds it and runs everything here. `camera/linux/test.sh` does so in Fedora 44, three times at
once: as it ships, with the memory sanitizers, and with the thread sanitizer.
