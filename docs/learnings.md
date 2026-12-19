# What wl-touchtrain paid to learn

These are lessons that hold beyond this repository, for anyone laying out or routing a board,
or running long jobs on a shared machine in the lab. Each entry gives what happened, why
nothing caught it, what we now do instead, and where it is recorded. Ruling numbers (R…)
refer to [`rulings.md`](rulings.md).

## Boards

### A courtyard check is not a mating check

The carrier's four BNC jacks passed every placement test and DRC at a 12.6 mm pitch: their
courtyards, 11.1 mm across, stood 1.5 mm apart. A BNC plug's coupling nut is about 14.5 mm
across, so neighbouring plugs overlapped by about 1.9 mm and at most two of the four cables
could be connected. Nothing in the floorplan or the tests modelled a mated plug, so a board
that could not be used was declared ready to order. An independent hardware review found it
by measuring.

**Now:** `tests/test_placement.py` checks each jack's mated plug: the nut's diameter across
corners against its neighbours, and against any taller part under the nut or the wrench. It
fails for the old BNC row. The board carries SMA jacks, with cables to BNC bulkheads on the
box (R76).

**Lesson:** for every connector people plug into, check the mated plug and the hand or tool
that turns it, not the connector's own footprint.

### Count an edge's millimetres before choosing it

The fibre revision's placement brief put three threaded-ST ports "on the top edge, where J6 and
J7 stood". That space was two 12.6 mm jack pitches. The ports need 48.3 mm of edge: 12.7 mm
bodies at a 17.29 mm pitch, so a nut can turn past its neighbour. No edge of the board had that
much free edge, and the left and bottom edges together were about 28 mm short of everything
that needed them. The brief, the spec and the plan each assumed some edge would do. The
placement task found the shortfall only when it tried to place the parts, and it stopped
(BLOCKED). The owner then grew the board 37 mm (R84).

**Now:** `hardware/carrier/floorplan.md` §8 ("Why not the top edge") records each edge's
budget. `tests/test_placement.py` holds the ports' faces, their pitch and their posts.

**Lesson:** before a plan assigns connectors to an edge, add up their widths along it, the
spacing their mated plugs and nuts need, and what already stands there, then compare the
total with the edge's free length. Do it for every edge that might take them.

### A proxy that looks strict can be the wrong measure

The first test for "no inner-layer run cuts a power feed" (R74a) allowed each feed's path
through the plane to grow by 0.36 mm. The first complete board grew one by 5.03 mm, so the
test failed. But all 37 loads were still reached through wide copper, and the longer feeds
served two pull-ups and two bypass capacitors. Path length does not show a cut. A strict
number on the wrong quantity would have blocked a sound board, and would have passed a
genuinely necked feed whose length did not change.

**Now:** the feed is graded by the copper's width: every load is reached through at least
0.5 mm (the board's `power_width`), with and without the runs, plus a 10 mm cap on growth
(R74b). An independent review solved the plane as a resistor grid: the worst rise is 0.38 mΩ.
The change was made after a failure, so the ruling says that openly.

**Lesson:** measure the property you care about (here, width and resistance), and when a test
has to change after it fails, record that it changed and why.

### The checker can be switched off from the file it checks

`route_carrier.py build` copied the project file into the routed board's folder, and no test
compared it. A reviewer set clearance to "ignore", narrowed a gap to 0.068 mm, and every test
passed. The judge also counted two overlapping inner-layer pieces as two short runs, so a
58 mm run passed a 30 mm cap.

**Now:** the project file must equal the generator's stub, and every file `build` writes is
compared, not only the board. Runs are grouped by overlapping copper. Each fix has a test
that mutates a copy and must fail.

**Lesson:** a gate that reads settings from the thing it grades must pin those settings.
Try to make your own gate pass a bad board before you trust it.

### A rail that enters through passive parts has no driver ERC can see

The carrier's +12V comes in on a connector, through a PTC and a series Schottky, all typed
passive. Nothing on it was a `power_in` pin until the fibre revision put a stock LDO's IN there.
KiCad then reported `power_pin_not_driven` as an error, and the usual fix, a PWR_FLAG, is the
very thing this repository forbids, because a flag hides a missing driver.

**Now:** the regulator is a local copy of KiCad's stock symbol with IN typed passive (R83). A
test compares the copy with the stock symbol pin by pin, and as text otherwise, so it cannot
drift, and `test_netlist.py` pins exactly what sits on +12V.

**Lesson:** before putting an IC on an off-board-fed rail, check what ERC will count as its
driver. If you change a stock symbol, pin the copy to the original with a test.

## Shared machines

### Never stop a process by name

While routing, an agent stopped its jobs with `pkill -f` on patterns such as
`freerouting-2.6.0.jar`, `sweep.sh` and `pcbr_finish.py`, on a Mac where other lab sessions run
their own routers and suites. A search of the other sessions' logs found no sign that one was
hit, but nothing would have prevented it.

**Now:** stop only your own processes, by task id or by a PID you have confirmed is yours.

**Lesson:** on a shared machine, a name or pattern is never proof of ownership.
