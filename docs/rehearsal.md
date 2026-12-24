# The rehearsal

The kiosk's parts run together for hours on one computer, without hardware. Cables are "pulled" and programs stopped on purpose, and in the
end what each part recorded is compared with what happened.

    .venv/bin/python -m wl_xarcade.rehearse OUT --minutes 120 --seed 1

It needs a C compiler, `make` and a built camera program ([`camera/README.md`](../camera/README.md)). `OUT/report.md` is the result, and it
ends with an error if there is a problem. The same seed gives the same faults in the same order, though not at the same instant of a reward.

| Part | In the rehearsal |
|---|---|
| The reward board | its real C core and frame splitting, in real time (`firmware/host/board_sim.c`) |
| USB, the pump, the recorder's barcode | simulated |
| The camera program | the real one, with a simulated camera of 320 × 240 and scripted recognition |
| wl-xcon | **not there:** `rehearse.Host` stands in, with this repository's ends of both links |

wl-xcon can take the stand-in's place when it speaks the board's protocol (its XC-749) and has its end of the camera's feed (XC-895 to
XC-897).

**The faults:** the board's cable pulled for 0.3 s and for 3 s, the board reset, the pump stuck, the barcode stopped, the camera program
killed, told to stop and hung, the host's program killed, and a camera that is lost every 5 minutes.

**What must hold:**

- No pulse that was not asked for, and none for a reward recorded as not given. A reward recorded as given was pumped whole.
- Every acknowledged code came out once, and none came out unasked.
- Every reward has one answer from the camera program, always the same, and never a wrong animal.
- Every picture that is listed is whole, and no frame is missing from a log.
- After each fault a reward works again within 30 s.

A reward cut off by a fault is recorded as uncertain, which is right: the report counts them.

**What it does not show:** speed on the kiosk, the board's own USB, watchdog, code output and scale, recognition, the screen, or wl-xcon.

## Using the board alone

`make -C firmware/host sim`, then `firmware/host/build/board_sim PORT`: any program that speaks the board's protocol can open `PORT`. It
prints every pulse and code, and takes `unplug`, `plug`, `reset`, `pump stuck` and more on its input; the top of its source lists them.
