# Protocol 3: three gaps in the link between computer and reward board

2026-12-24. The user chose this work ("Reward link gaps"), wl-xcon asked for the three changes and agreed to their form, and the user
approved the one that changes when rewards stop. The contract is [`docs/wl-xcon-interface-note.md`](../../wl-xcon-interface-note.md);
the rulings are R112 to R114.

## What was wrong in protocol 2

| Gap | Effect |
|---|---|
| The board ignored the closing of the port | A program that died left its pulses running until 1 s without a heartbeat. One that restarted sooner found the old session armed |
| A code that the output stage refused was still `Ack`ed | The host believed a code was on the record that was not |
| A message dropped in the board left no trace | The host could not tell a lost `State` from a quiet moment |

## What changes

1. **The port closing ends the session** (R112): as `Session(open=False)`, without an `Ack`. Pulses not started are dropped, a pulse under
   way finishes, the counts are kept. What the old program had sent and the board had not taken is thrown away. A `State` follows each
   `HelloAck`, so that the next program sees the counts at once.
2. **`Nack(CODE_REFUSED)`** (R113), reason 9, on the tick after the word was handed over.
3. **The board's header `seq` counts every message it makes** (R114). A dropped one uses up its number, so a jump is a loss.

No frame layout changes. The version byte and `HelloAck.proto` are 3, and both sides refuse another version. The version 1 and 2 vector
files are frozen.

## Approaches considered

- **A closed port:** a shorter heartbeat limit instead was rejected: it stops rewards when a busy computer is late. Doing nothing was the
  third way; the user chose to stop at once.
- **Lost messages:** a new counter in `State` was rejected: it changes a layout, and a lost `State` would hide it. The number was there
  already, unused.
- **A refused code:** a flag in `State` was rejected: it does not say which code.

## Where it lives

- `wl_xarcade/bridge/policy.py` is the reference: `Inputs.port_closed` and `Inputs.code_refused`. `firmware/core/bridge_core.c` matches it,
  held by the vectors and by random runs of both.
- `firmware/target/plat_rx.c` carries a closing to the tick in the ring that carries the frames, so no frame of the old program can follow
  it. `plat_tx.c` keeps the number of messages dropped before each one it holds. `usb.c` sees the closings: DTR (also a drop and rise between
  two looks), suspend, unmount, VBUS.
- `firmware/host/board_sim.c` does the same behind a pseudo-terminal, and `wl_xarcade/bench.py` takes a jump for a fault.

## Not shown yet

Only simulation has run. On the real board, `docs/bench-day.md` step 13b checks a program that ends, one that is killed and a pulled cable.
