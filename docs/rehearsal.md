# The rehearsal

The kiosk's parts run together for hours on one computer, without hardware. Cables are "pulled" and programs stopped on purpose, and in the
end what each part recorded is compared with what happened.

    .venv/bin/python -m wl_xarcade.rehearse OUT --minutes 120 --seed 1

It needs a C compiler, `make` and a built camera program ([`camera/README.md`](../camera/README.md)). `OUT/report.md` is the result, and it
ends with an error if there is a problem. The same seed gives the same faults in the same order, though not at the same instant of a reward.

| Part | In the rehearsal |
|---|---|
| The reward board | its real C core and frame splitting, in real time (`firmware/host/board_sim.c`) |
| USB, the recorder's barcode | simulated |
| The pump | simulated: wl-juicer's fast pump, by its calculated times |
| The camera program | the real one, with a simulated camera of 320 × 240 and scripted recognition |
| wl-xcon | **not there:** `rehearse.Host` stands in, with this repository's ends of both links |

wl-xcon can take the stand-in's place when it speaks the board's protocol 4 (its XC-749) and has its end of the camera's feed (XC-895 to
XC-897).

**The faults:** the board's cable pulled for 0.3 s and for 3 s, the board reset, the pump jammed, the pump getting no pulses, the barcode stopped, the camera program
killed, told to stop and hung, the host's program dying in any of its waits (it leaves its session open; no frame is cut in half, and a new
one starts at once), and a camera that is lost after each 50 s of pictures.

**What must hold:**

- No pulse that was not asked for, and none for a reward recorded as not given. A reward recorded as given was pumped whole.
- **The board never confirms a dose that the pump did not give,** and says rightly how many pulses it sent. At most 2 wait at the pump. None comes
  after a stop. A reward cut off by a pulled cable or by the host's death still gets its result afterwards, unless the board was reset.
- Every acknowledged code came out once, and none came out unasked.
- Every reward has one answer from the camera program, always the same. Only `a01` drinks, so credit for the wrong reward would not show. A
  reward whose host died needs none.
- Every picture that is listed is whole, and no frame is missing from a log.
- After each fault a reward works again within 30 s, and is judged again.
- No 30 s pass without a reward that works and one that is judged, unless a fault is to blame.
- **Nothing fails without a cause.** A reward that is not sure, a fault of the link to the board, a connection that the camera program ends,
  an answer of it later than agreed, or one that cannot say who drank is excused
  only from the beginning of a fault that was done to that part until the part has been seen to work again.
- No program ends by itself. No pulse comes more than 1 s after its reward ended, each one lasts 10 ms, and what became of it is known.

A busy computer is a cause too: if a program was held up for over 0.5 s, it may have missed a heartbeat. That excuses a missed heartbeat's
own failures, never a lost or garbled message, and for at most 5 s. The report always says how much it excused. If it is over a quarter of
the rewards, the run counts as failed, since it shows little.

A reward cut off by a fault, or stopped, is recorded as uncertain, which is right: the report counts them. The host stops one in twelve.
After a stall with the light on it clears the anomaly at once, without looking at the pump's totals as wl-xcon must; the report does that in the end.

**What it does not show:** speed on the kiosk, the board's own USB, watchdog, code output and scale, recognition, the screen, or wl-xcon.

## Using the board alone

`make -C firmware/host sim`, then `firmware/host/build/board_sim PORT`: any program that speaks the board's protocol can open `PORT`. It
prints every pulse and code, and takes `unplug`, `plug`, `reset`, `pump stuck`, `line cut`, `lose 3` and more on its input; the top of its source lists them.
