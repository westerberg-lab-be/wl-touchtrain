# The front in plywood

A cheap front to try on the real cage before any steel is cut: **where the screen, opening, spout and camera belong, and
whether one camera sees both the face and the spout.** Not for use with animals unattended: it is bare plywood.

    pip install -e ".[mockup]"
    python mechanical/mockup/mockup.py --board 11.7      # your plywood's measured thickness

writes to `out/`: `mockup.pdf` (a side view, then a dimensioned page a part), one DXF a part for a laser or router, and
`mockup.step`, the whole front.

**Before cutting:** measure the plywood and give its thickness. Check the screen's own holes against the real screen once it
is here; their sizes come from the maker's drawing. Nothing has been cut yet.

## What is known and what is guessed

| | |
|---|---|
| The screen's sizes and holes | the maker's drawing |
| Eyes 280 mm from the glass, at the picture's middle | the kiosk's design; to be tried |
| Spout 240 mm out, 75 mm below the eyes | a guess. It slides 94 to 260 mm out, and 49 to 123 mm below (12 mm board) |
| Head openings 160 × 200, 190 × 220, 220 × 236 mm | guesses. **Have the animals' caretakers judge them first**: an opening must neither trap a head nor admit two |
| Where it meets the cage | not measured. The cage board has slots around its edge; trim or drill it to suit |
| Camera 184 mm above the eyes | as low as the screen's body allows |

## Putting it together

1. Screw the sides between the screen board and the cage board, then the top and floor over them (4 × 40 mm wood screws).
2. Bolt an insert inside the cage board (M6).
3. Screw the spout's upright to its foot, and bolt the foot through the floor's slots (M6).
4. Bolt the screen behind its board, glass against the wood, by its strips (M3 with washers).
5. Screw the camera's ears on from the front, and its plate between them.

## What to bring back

The spout's place, the opening, the eyes' real distance, and a picture from the camera with a stand-in head drinking.
Those set the steel front, the lens and the light.
