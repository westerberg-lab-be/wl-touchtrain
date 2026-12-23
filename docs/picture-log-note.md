# The kiosk camera's log of its pictures

**A draft, format 1. Not fixed until wl-xpreproc has read it.** Nothing has been recorded with a real camera.

`kiosk-camera` writes one file a run, `<pictures folder>/<day>/<run>.csv`, for wl-xpreproc to join each picture to the edge its
exposure made on the recorder. A run is one unbroken count: each time the camera is started, a new run begins. Times are in ns.
`tests/camera_log.py` reads it, and `tests/test_camera_log.py` holds the program to it.

```
# {"start":{"format":1,"run":"20270301T081502Z-3f9a","boot_id":"…","mono_ns":…,"utc_ns":…,"rate_hz":30.0,"exposure_ms":2.0,
#   "width":1440,"height":1080,"camera":{"maker":…,"model":…,"serial":…,"firmware":…,"time_stamp_marks":…}}}      (one line)
frame,camera_ns,mono_ns,utc_ns,complete
0,0,812345000000000,1804061702000000000,
1,33333333,…
# {"stop":{"mono_ns":…,"utc_ns":…,"pictures":5400,"why":"asked to stop"}}
```

| | |
|---|---|
| `run` | the name the identity feed uses; never given twice |
| `day` | the run's start, in UTC. A run past midnight stays in its file |
| `boot_id` | the running clock (`mono_ns`, CLOCK_MONOTONIC) starts again at each start of the computer |
| start's times | taken just before the camera is told to start; stop's, just after it has been told to stop |
| `frame` | the camera's own count, from 0 |
| `camera_ns` | the **start** of the exposure, on the camera's clock, whatever moment the camera itself stamps: wl-xeyes' interface promises this. `time_stamp_marks` is the camera's own word for what it stamps |
| `mono_ns`, `utc_ns` | when the picture was in this computer's memory, on both clocks |
| `complete` | `0`: part of it is missing. Empty: not known, which is every other picture until wl-xeyes' interface can say (its XY-095). `1` is for then |
| `why` | why the run ended: `asked to stop`, `lost: …`, `ended: …`, `no picture for 5 s` |

- **A number left out** is a picture that never arrived. Its exposure was made, so its edge should be there.
- **No last line:** the program or the computer was cut off, so pictures after the last row may have been taken.
- **Between two runs** there are no exposures for at least 1 s.
- **If the disk refuses,** the file stops there with no last line, and the program goes on.

**Only the real camera can show:** whether it ever makes an exposure without counting it, which edge of its signal marks the
exposure's start, and whether a run's first exposure can come before `start`'s time (the simulated camera's does).
