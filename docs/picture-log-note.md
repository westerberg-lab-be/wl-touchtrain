# The kiosk camera's log of its pictures

**Format 1**, read by wl-xsavefile before it was fixed (2026-12-23). A later change gets a new number. Nothing has been
recorded with a real camera.

`kiosk-camera` writes one file a run, `<pictures folder>/<day>/<run>.csv`, for wl-xsavefile to join each picture to the edge its
exposure made on the recorder. A run is one unbroken count: each time the camera is started, a new run begins. Times are in ns.
`tests/camera_log.py` reads it, and `tests/test_camera_log.py` holds the program to it.

```
# {"start":{"format":1,"run":"20270301T081502Z-3f9a","boot_id":"…","mono_ns":…,"utc_ns":…,"rate_hz":30.0,"exposure_ms":2.0,
#   "width":1440,"height":1080,"camera":{"maker":…,"model":…,"serial":…,"firmware":…,"time_stamp_marks":…}}}      (one line)
frame,camera_ns,mono_ns,utc_ns,exposure_ns,complete
0,0,812345000000000,1804061702000000000,2000000,
1,33333333,…
# {"stop":{"mono_ns":…,"utc_ns":…,"pictures":5400,"why":"asked to stop"}}
```

| | |
|---|---|
| `run` | the name the identity feed uses; never given twice |
| `day` | the run's start, in UTC. A run past midnight stays in its file |
| `boot_id` | the running clock (`mono_ns`, CLOCK_MONOTONIC) starts again at each start of the computer |
| start's times | taken just before the camera is told to start; stop's, just after it has been told to stop |
| `rate_hz`, `exposure_ms` | what the camera was set to, and took. Neither is changed during a run |
| `frame` | the camera's own count, from 0. It only rises: if a camera's count ever went back, that would end the run. The camera is then stopped and rested as after any other run, so the pause is there too |
| `camera_ns` | the **start** of the exposure, on the camera's clock, whatever moment the camera itself stamps: wl-xeyes' interface promises this. `time_stamp_marks` is the camera's own word for what it stamps |
| `mono_ns`, `utc_ns` | when the picture was in this computer's memory, on both clocks |
| `exposure_ns` | this picture's exposure, as the camera reports it |
| `complete` | `0`: part of it is missing. Empty: not known, which is every other picture until we take over wl-xgaze's newer interface, which can say (its XY-095, there since 2026-12-24). `1` is for then |
| `pictures` | how many pictures reached the program: those that never came are not in it. More than there are rows means that the disk refused some. The camera's own last count is not known here, so pictures lost after the last row show only on the recorder |
| `why` | why the run ended: `asked to stop`, `lost: …`, `ended: …`, `no picture for 5 s`, `the count went from 65535 to 0`, `a run long enough, and nobody there`. A program that ends by a fault of its own also says `asked to stop` |

- **A number left out** is a picture that never arrived, or a row the disk refused. Its exposure was made, so its edge should be there.
- **No last line:** the program or the computer was cut off. The camera may have gone on, so edges after the last row are
  expected.
- **A line without exactly the right fields,** wherever it is, is to be skipped: the disk took part of it, and could not take it back.
- **A half-written last line,** one with no newline at its end, is what a power cut leaves. A reader drops it.
- **Between two runs** there are no exposures for at least 1 s, also when the program or the computer was started again.
- **If the disk refuses,** full or too slow, rows are left out and the camera goes on. The same file goes on when the disk does, so the
  numbers show how many are missing. If it never does, there is no last line.

**Only the real camera can show:** whether it ever makes an exposure without counting it, which edge of its signal marks the
exposure's start, and whether a run's first exposure can come before `start`'s time (the simulated camera's does).
