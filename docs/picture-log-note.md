# The kiosk camera's log of its pictures

**Format 2** (2026-12-25), agreed with wl-xsavefile. A later change gets a new number. Nothing has been recorded with a real camera.

**Format 1** (2026-12-23) differs in this: `complete` was empty for a whole picture; a broken one, `0`, had its number, or no row at all; and
`camera_ns` was never empty.

`kiosk-camera` writes one file a run, `<pictures folder>/<day>/<run>.csv`, for wl-xsavefile to join each picture to the edge its
exposure made on the recorder. A run is one unbroken count: each time the camera is started, a new run begins. Times are in ns.
`tests/camera_log.py` reads it, and `tests/test_camera_log.py` holds the program to it.

```
# {"start":{"format":2,"run":"20270301T081502Z-3f9a","boot_id":"…","mono_ns":…,"utc_ns":…,"rate_hz":30.0,"exposure_ms":2.0,
#   "width":1440,"height":1080,"camera":{"maker":…,"model":…,"serial":…,"firmware":…,"time_stamp_marks":…}}}      (one line)
frame,camera_ns,mono_ns,utc_ns,exposure_ns,complete
0,0,812345000000000,1804061702000000000,2000000,1
1,33333333,812345033000000,1804061702033000000,2000000,1
,66666666,812345066000000,1804061702066000000,,0
3,99999999,…
# {"stop":{"mono_ns":…,"utc_ns":…,"pictures":5400,"why":"asked to stop"}}
```

| | |
|---|---|
| `run` | the name the identity feed uses; never given twice |
| `day` | the run's start, in UTC. A run past midnight stays in its file |
| `boot_id` | the running clock (`mono_ns`, CLOCK_MONOTONIC) starts again at each start of the computer |
| start's times | taken just before the camera is told to start; stop's, just after it has been told to stop |
| `rate_hz`, `exposure_ms` | what the camera was set to, and took. Neither is changed during a run |
| `frame` | the camera's own count. **Empty exactly when `complete` is `0`:** a broken picture's number is not to be relied on. Its row stands in its place, so between 1 and 3 with one such row it was 2. If numbers and rows don't add up, nobody can tell which it was. The count is from 0. It only rises: if a camera's count ever went back, that would end the run. The camera is then stopped and rested as after any other run, so the pause is there too |
| `camera_ns` | the **start** of the exposure, on the camera's clock, whatever moment the camera itself stamps: `xcore`'s interface (wl-xgaze) promises this. **Empty: the camera gave no time.** It may be negative. `time_stamp_marks` is the camera's own word for what it stamps |
| `mono_ns`, `utc_ns` | when the picture was in this computer's memory, on both clocks. Where the camera's reader doesn't say, as it may for a broken one, when the program took it, which can be a little later than the next row's |
| `exposure_ns` | this picture's exposure, as the camera reports it. Empty for a broken one |
| `complete` | `1`: the whole picture came. `0`: part of it is missing, and the program looked at none of it |
| `pictures` | how many pictures reached the program, broken ones included: those that never came are not in it. More than there are rows means that the disk refused some. The camera's own last count is not known here, so pictures lost after the last row show only on the recorder |
| `why` | why the run ended: `asked to stop`, `lost: …`, `ended: …`, `no picture for 5 s`, `no whole picture for 5 s` (only broken ones came), `the count went from 65535 to 0`, `a run long enough, and nobody there`. A program that ends by a fault of its own also says `asked to stop` |

- **A number left out,** with no broken row in its place, is a picture that never arrived, or a row the disk refused. Its exposure was made if
  the camera counts exposures, as the simulated one does, and then its edge is there; see the last paragraph for the real one.
- **No last line:** the program or the computer was cut off. The camera may have gone on, so edges after the last row are
  expected.
- **The names of the columns begin with `f`, and a line that is no row with `#`:** wl-xcon counts the rows by that.
- **A line without exactly the right fields,** wherever it is, is to be skipped: the disk took part of it, and could not take it back.
- **A half-written last line,** one with no newline at its end, is what a power cut leaves. A reader drops it.
- **Between two runs** there are no exposures for at least 1 s, also when the program or the computer was started again.
- **If the disk refuses,** full or too slow, rows are left out and the camera goes on. The same file goes on when the disk does, so the
  numbers show how many are missing. If it never does, there is no last line.

**Only the real camera can show:** whether its number also counts pictures that it dropped itself (until then a jump in `frame` means pictures lost,
and does not prove that they were exposed), whether it ever makes an exposure without counting it, which edge of its signal marks the
exposure's start, and whether a run's first exposure can come before `start`'s time (the simulated camera's does).
