# What wl-xarcade paid to learn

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

### A lesson fixed for one connector was not applied to the next

The mating lesson above was paid for with the BNC row, and its check covered the jacks only.
R84 then put a second USB-C (J14) beside J2 at a 10.8 mm pitch, its courtyard 0.16 mm from
J2's, and every placement test passed. Two USB-C plugs need 12.85 mm (USB Type-C r2.0
§3.10.2, Figure 3-79): their overmolds overlapped by 1.55 mm, so the kiosk PC could use one
port at a time. The final whole-branch review found it by reading the spec. Spreading them
cost a new post (H13), because one post 10 mm from both could reach a 12.26 mm pitch at most,
and moved U2, D14 and R21.

**Now:** `test_bottom_row_plugs_mate_side_by_side` checks the mated plug of every bottom-row
connector against its neighbours along the edge (the spec's overmold for USB-C, each terminal
plug's body from its own data sheet). It fails at the old pitch.

**Lesson:** when a check is added for a failure, add it for every part of that kind on the
board, and to the placement brief for parts still to come, not only for the part that failed.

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

### KiCad's own Python is older than the generators it runs

`route_carrier.py` and the judge run under KiCad's bundled Python, for `pcbnew`. KiCad 10.0.5's
is Python 3.9, which has no `tomllib`. The fibre revision's placement generator began importing
the fibre sheet's generator, which reads `datasheet-params.toml` with `tomllib`. The placement
tests run in the project's own Python 3.11+, so they stayed green, and nothing ran the routing
tools until the routing task: there every KiCad-Python step failed on import.

**Now:** `route_carrier.py` and `judge_carrier.py` fall back to the `tomli` that pip vendors in
KiCad's Python when `tomllib` is missing. The routing tests show the result is the same: the
placement built under KiCad's Python hashes to the committed file.

**Lesson:** a module that both interpreters import must run in the older one. When a shared
module gains an import, run one step of each tool that imports it, not only the tests that use
your own interpreter.

### Silk drawn to a part's face is silk on the board edge

The threaded-ST ports' footprints drew their body outline on the silkscreen right up to the
housing face, and R84 put that face on the board edge. Placement DRC passed: its test counts
errors, and silk at the edge is a warning. The routed board's gate allows no warning, so the
problem showed up only when routing was done.

**Now:** the outline stops 0.4 mm inside the face (`tests/test_custom_lib.py`).

**Lesson:** when a footprint's datum is the board edge, keep every silk line inside the edge
clearance, and grade the placement with the routed board's own DRC severity.

### A join from the nearest end can skip a clamp

`route_carrier.py`'s `finish` joins what Freerouting left open, from each piece's nearest pad
or track end. The status USB-C's data stubs are routed early, J14 to its TPD2E2U06, and J14's
pads leave the net in the DSN. Freerouting then left the TPD2E2U06 to MCP2221A link open, and
`finish` joined it from J14's B6 pad, the nearest end, straight to the MCP2221A. The board was
connected and DRC was clean, but the line no longer met its ESD clamp first. Only the judge's
first-pad measure caught it.

**Now:** `finish` never starts or ends a join at a pin `special()` took out of its net, or at
its hidden stub (`stub_keep_off`). That was not enough. The grid router lets a net's copper run
over its own, so the next join started at the TPD2E2U06 and ran 1.4 mm along J14's DP stub,
and the judge again met the MCP2221A from J14. `finish` now also routes round each clamped stub,
as the DSN's keepouts make Freerouting do, with the same opening at the stub's end pad
(`stub_blocks`).

**Lesson:** a router that joins pieces by distance does not know which end is "behind" a
protection part. Tell it which ends are off limits, and keep a test on the order the pads are
met, not just on connectivity.

### A via can starve a plane's thermal relief without breaking a rule

Freerouting set a via 2 mm under a GND through-hole pad that stands 2 mm from the board edge.
The In1 GND plane had to leave a hole round the via, across the pad's lower spoke, and the
spoke toward the edge was already short. KiCad reported `starved_thermal`, an error, though
every clearance held.

**Now:** `fix_vias` moves, where it has room, any via of another net that sits in a spoke's
band of a GND through-hole pad (`thermal_spokes`). That was not enough. The next search boxed
MCU_BOOTSEL's via in under the same pad, between MCU_RUN on F.Cu and +5V on B.Cu, and no move
was possible. The DSN now carries a via keepout over every such band, so Freerouting never
sets one there, and `finish` sets none there either. Over all 41 GND through-hole pads the
keepouts slowed Freerouting's passes from about 15 s to about 80 s and left two nets open, so
the DSN keeps out only the spokes of the 17 pads that have two or fewer to spare
(`thermal_spokes(scarce=True)`).

**Lesson:** a plane connection is made of spokes, and other nets' antipads can cut them. A via
the clearance rules allow can still disconnect a pad.

### A wide track cannot end at a fine-pitch pin's centre

`finish` joined `+5V_FIB` from the centre of U15's pin 6, a WSON pin 0.375 mm wide, with a
0.5 mm power track. The track's round end reached within 0.14 mm of the exposed GND pad beside
it, and DRC reported a clearance error. The special routing had already ended its own track
0.13 mm off that pin's centre for this reason, but `finish` did not know that.

**Now:** `finish` never starts or ends a join at a pad where a track of the join's width,
ended at the pad's centre, would come within the clearance of another net's pad (`_end_fits`).
It starts from the pin's stub instead. The stub's own end, 0.13 mm off the pin, failed the
same way on the next search: the grid router moved the start onto its 0.05 mm grid, toward the
NC pin below. A track end off a pad now needs that 0.05 mm as well. On the search after that,
the same end sat 0.12 mm from a GND via in U15's copper room: `_end_fits` now checks other
nets' vias and tracks as well as their pads.

**Lesson:** a pad being the right net does not make its centre a legal place to end a track.
Check the end's round cap against the neighbours at the width actually used.

### Stitching placed after the search finds the edge already taken

`stitch_points` put the GND stitching vias along the board edge after Freerouting and `finish`
had run. On the fibre revision's fifth search, ADC_MOSI ran on B.Cu 1 mm under the top edge for
17 mm, with an F.Cu track just inside it, and no via fitted there. The top edge's stitching gap
was 17 mm, against a 10 mm limit.

**Now:** the DSN keeps each stitch site clear of tracks and vias (`stitch site` keepouts).
`stitch_points` runs on the special copper, then again after the search, and finds the same
spots free. A via may also sit nearer the edge, down to its copper's edge clearance
(`STITCH_INSET_MIN`).

A reserved site can also close a way the search needs. One site sat between the board edge
and U1's A column and walled +5V off U1.A3 on every seed. A site that leaves less than a power
track's way to another net's pad is now not reserved; it is placed after the search, as before.

**Lesson:** reserve the space for anything placed after the search inside the search's own
input. Otherwise the search will use that space. Do not reserve space that the search needs to
reach a pin.

### An In2 run can leave its own via under a gap in In1

LC_DRDY's In2 run left its via 1 mm from two +3V3 vias. The In1 GND fill between those vias'
antipads was thinner than the pour's minimum, so KiCad dropped it, and the run's first 0.5 mm
lay under no In1 (R74a, 0.0005 mm^2). The judge's exception covers only the run's own antipad.

**Now:** the grid router keeps a via that ends an In2 run 2 x CLR + MIN_FILL off every other
net's via (`vblock_in2`). The fill between the two antipads then survives. Applied to every via
of an In2 net, the rule cost ADC_MOSI its route, so it covers only the In2 run's own vias.

wl-pcbr's search does not have that rule. On the final review's route, ADC_SCLK's In2 run
entered its via up the side facing X1.1's +3V3 fanout via, 0.84 mm away, and clipped the cusp
between the two antipads by 0.000361 mm^2. `pcbr_finish.IN2_EXITS` redraws that exit 0.15 mm
farther off after the search, with the same ends and the same length.

**Lesson:** a clearance that is legal by itself can still remove the copper between two holes.
Leave room for the fill's own minimum width too.

### Freerouting's item-order seed is a real search parameter

The same DSN routed with `item_order_seed` 0 to 8 ended with between 12 and 17 connections
unrouted. After `finish`, one to four nets were left open, and wl-pcbr could close some of
those but not others. Seed 0 is not special.

**Now:** when `finish` and pcbr leave a net open, route the same DSN with other seeds
(`java -jar ... --router.autorouter.item_order_seed=N`, on a copy of `build/route-carrier/dsn`).
Then feed the best one to `route --ses <ses> --seed N`. The route file records the seed.

When one net stays open across most seeds, the cause is the board, not the seed. ADC_MOSI was
open on five of eight seeds. Its pin, U13.16, stands between ADC_CLK's and ADC_MISO's special
tracks, and its only way out runs under U13's body, which the searches gave to other nets.
Routing its U13-to-U14 leg in `special()` on F.Cu reserves that way out (Task 7 fix round 1).

**Lesson:** try a few seeds before reading a failed search as a placement problem. If the same
net fails on most seeds, reserve its way out in the special routing.

### A label's spot can be taken by a via the search placed

The STATUS label has one place it can go: the board's bottom-left corner beside J14. The
search put USB_STAT_CC2's via there. A ±4 mm search at 1.0 mm and at 0.8 mm text found no
other spot. Labels are outside the route stamp, so the search does not see them.

**Now:** `fix_vias` moves any via whose hole a label's box covers (the judge's LABEL_GAP plus
the drill radius) to the nearest free spot, joined by a short track. This makes the route
depend on the labels. The session that the route file came from is committed as
`routes/freerouting.ses`, and the route file records its sha256. After moving a label, run
`route --ses hardware/carrier/routes/freerouting.ses --seed <item_order_seed>`. No new search is
needed, and no DSN has to lie beside the session: the route file records the DSN's body less
its path line.

The final review's search then put a GND stitching via under the LIGHT label: `fix_vias`
covered Freerouting's vias only, and the stitching is placed after it. `stitch_points` now
keeps label boxes free too, so the stitching sites reserved in the DSN avoid them as well.

**Lesson:** when something is kept out of a stamp on purpose, still check it after the
search, and fix what the search did to it, for every source of copper, not only the one that
hit it first.

### The build's model of a join must be KiCad's, or its warnings are left behind

`trim_stubs` drew back dead ends only on the nets wl-pcbr re-joined, and it called an end joined
only when it lay within the other track's half-width. On the final review's route KiCad found
four dangling tracks: a +5V stub and an ADC_MISO track on nets wl-pcbr never touched, a CODE10
track laid along itself, and an ADC_MOSI track Freerouting ran along the special copper, from
an end 0.16 mm off that copper's centre line, which KiCad joins because the copper overlaps.
A broader rule tried first (drop any track laid along another, judged by overlap) left 20
connections open, and a narrower form of it still left two new dangling tracks.

**Now:** the build trims every net but the plane nets (their fanout vias join through pours the
model does not have; trimming +12V took D1 off J5), and a special track covers an end whose
copper overlaps it. Each is argued in `route_carrier.py`, where it is made:

- Trimming every non-plane net is sound because trimming only removes copper, and only while
  the net's pads stay joined as they were. On a net with no pour, the model joins copper the
  way KiCad does. It cannot hide an open, because removing copper joins nothing. kicad-cli
  DRC's unconnected count on the built board grades the result.
- Counting an overlapping end as joined to special copper is sound because every track is at
  least MIN_W wide. So an end within half of MIN_W of the special copper's edge overlaps it,
  and KiCad joins it. The model gains no join KiCad lacks. A wider reach only frees fewer
  ends, so less copper is trimmed.

**To reinstate on the next route search:** a via keepout round each connector label in the DSN
(`fix_vias` and `stitch_points` keep label boxes clear after the search, but Freerouting does
not see them). It was tried on the final review's route and taken out: it changes the DSN, so
it needs a new search, and that route was accepted as it stood. With it, the search cannot put
a via where `fix_vias` must move it.

**Lesson:** a clean-up pass that decides what is connected must decide it as the checker does,
and be tried on one case before it is widened.

## Protocols

### A reset answered after the inputs are read can swallow what they changed

The bridge's tick reads the witness first and answers the host's frame later in the same tick.
Protocol 2's open zeroes the session's counters. So a dose witnessed, a write-off or an anomaly
latched on the open's own tick changed the counters and was then zeroed before any `State` showed
it: `owed` fell with no counter raised. The oracle, the C core and 79 vector scenarios all agreed,
and a differential run against wl-xreward's own reader matched, because each one did the same
thing. It was found while writing the host's accounting into the interface note as an identity
("every `Ack`ed dose ends in exactly one of …") and testing that sentence against the step order
with a scripted open on the proof tick.

**Now:** an open first sends the `State` as it stands if a field it resets has changed since the
last `State` (R102), and three vector scenarios put an open on a dose's proof tick, a write-off's
tick and an anomaly's tick.

**Lesson:** where one step of a cycle resets state that an earlier step of the same cycle may
have changed, check the boundary tick on purpose. Conformance between two implementations does
not catch a shared ordering, and writing down what the receiver must be able to conclude does.

### A stand-in's own bookkeeping can look like the device's fault

The rehearsal's host kept to the board's limit of 275 doses a minute by adding up what it had asked for. With the pulse line cut the board sent 2 of each
reward and gave up, but the host still counted all of them, had nothing left to ask for, and stood still for 21 s. The report said "no reward worked, and
nothing had been done to the board".

**Now:** it counts what the board says it sent, and all that was asked for only while there is no result.

**Lesson:** a limit that two sides count must be counted from the same event, or the stricter side starves after faults. wl-xcon counts the same minute.

### A final answer needs everything that bears on it, so a resend must arrive whole

The identity feed answers "who drank this reward?" once, and never changes the answer. Its first design
had the host send its unanswered rewards again after a dropped connection, one line at a time. The
service judged each line as it came. Told of reward 1 and not yet of reward 2, it took reward 2's drink
for reward 1's, and one drink was credited to two rewards. Told of a reward but not yet of its end, it
judged a window 30 s too long. 140 tests passed. The one that dropped the connection resent a single
reward, and the 500-run random test counted the answers without asking whether they were right.

**Now:** the `hello` carries every unanswered reward at once, nothing is judged while the connection is
down, and a random test holds each run with an outage to the same run without one.

**Lesson:** when an answer is final and depends on what comes next, find every moment the judge can know
part of the story: a resend, an outage, a message still on its way. Test a fault by comparing with the
run that had no fault, not by counting outputs.

### macOS does not show what Linux does when a socket closes

Closing a Unix socket with input still unread gives the other end `ECONNRESET` on Linux, and a plain end
of file on macOS. The suite passed on the Mac and failed on the kind of machine the kiosk is.

**Now:** the service shuts down its sending side, then reads until the other end hangs up.

**Lesson:** run socket code on the system it is for. `docker run --network none` with the repository and
pytest mounted is enough.

### Renaming the project reaches the routed board

The KiCad library carries the project's name, and every footprint's id carries the library's. So the
rename changed the placement's hash, and the saved routes were refused as stale, though no copper
had moved. The board's title and the router's saved session hold the name as well.

**Now:** `route_carrier.py rename` moves the stamps, and only if the placement, the special copper and
the router's own input are the old ones to the byte with the name put back. The fabrication files
then showed one change: the silkscreen.

**Lesson:** name a project's libraries for what they are, not for the project, or expect a rename to
reach everything that is hashed.

## Shared machines

### Never stop a process by name

While routing, an agent stopped its jobs with `pkill -f` on patterns such as
`freerouting-2.6.0.jar`, `sweep.sh` and `pcbr_finish.py`, on a Mac where other lab sessions run
their own routers and suites. A search of the other sessions' logs found no sign that one was
hit, but nothing would have prevented it.

**Now:** stop only your own processes, by task id or by a PID you have confirmed is yours.

**Lesson:** on a shared machine, a name or pattern is never proof of ownership.

## Firmware builds

### A changed default does not reach an old CMake build folder

**What happened (2026-12-26).** The firmware's number was `set(X 1 CACHE STRING …)`. A test asked for a higher number whenever the code that doses changed, and a
weighing is kept under it. But a build folder keeps a cached value: after the default was raised, the old folder went on building new
code with the old number. **Why nothing caught it:** the test compared the cache with the compile line, and those two agreed. A fresh reviewer tried
it. **What we do now:** what describes the code is a plain `set`, and the build refuses a cached one. What a person may choose for one build is a cache variable. (`firmware/target/CMakeLists.txt`)

## Mechanical drawings

### Fit tests do not see what the parts are for

The mock-up's tests showed that no two boards overlapped and that the camera saw the spout. The spout's upright still stood in
front of the screen, and the side boards had screw holes that met no other board. Both showed at once in a picture.

**Now:** the tests also ask whether the animal sees the whole picture, and whether each screw meets wood.

**Lesson:** draw the whole assembly and look at it before believing its tests, then turn what you saw into a test.

## The camera program (2026-12-23)

- **A pause after each run is not a pause before each run.** The promise between two runs broke when the program itself was
  restarted (14 ms instead of 1 s). A promise about time between things has to be tested across a restart.
- **A test of a full disk needs a full disk.** One that only raised the "keep this much free" setting passed, while a real full disk
  ended the picture log for good. In Docker, `--tmpfs /small:size=2m` gives a test a disk it can fill.
- **Take back half a line when a write fails** (`ftruncate`), and try the next: a log that closes at its first error loses months.
- **Growing memory is not always a leak.** Resident memory climbed in steps because lines queued while `fsync` ran; with an `fsync` that
  does nothing (`LD_PRELOAD`) it was flat over 100,000 pictures. Find which one it is before setting a test's limit.
- **`sys.exit("")` ends with status 1.** Any string does, an empty one too.
- **A library that loads a checkpoint may change it without a word.** RF-DETR shrank its position weights to the default size and went on.
  Compare every loaded weight with the file's.
- **A planted fault has to build.** Six "caught" faults had only failed to compile. Build first, say so if it fails, then run the tests.
- **A row's wall time is when it was written, not when the thing happened.** wl-xcon writes a naming at the end of a trial. Two starts of a
  computer pass the same numbers on the running clock, so match each stretch between two starts to one of them, and use nothing from
  before the stretch began.
- **The thread sanitizer reports races inside a library that was not built with it,** and only now and then: ONNX Runtime's own tasks, in 1
  run of 4. Read whose frames both sides have; then suppress that library by name (`camera/linux/tsan.supp`), and plant a race of your own
  to see that it is still caught.
- **A held-out animal has to be held out of everything.** Leaving its pictures out of the comparison, but not out of the fit, reported 0.6%
  of strangers named where the truth was 18%.
- **Overlap by the smaller box makes one of two animals.** A small face in front of a large one lies inside its box.
- **A command's time may be when it was taken, not when it was given.** wl-xcon takes staff's between trials.
- **A warning that ends at the first good moment comes back at the next bad one,** and fills the log. Let some time pass first.
- **Pytest puts a test's name in the environment.** Bytes as a parameter made it too long for a program to be started at all. Give `ids`.
- **Before a rule excuses a failure, show that the cause makes it and that without the cause it goes away.** A long reward failed on a busy
  computer, so the pauses looked guilty. The same reward failed at the same dose wherever the pause fell: the simulated pump subtracted two
  unsigned times and got a huge number instead of one below 0. An excuse for pauses would have hidden it. Compare unsigned times by adding.
- **A check that something is there does not say that it works.** Reviewers found it four times in a day (2026-12-24). "Ready" with a library that could not
  be loaded: load it. "Ready" after an installation that stopped half way: write a mark as its last step, and look for that. "No problem" with a
  pump far from its own specification, since only the board's wide limit was compared: compare with what the part should do as well. And "no
  problem" with the results of another run: tie two files together by their times, not by their counts.
- **Numbers retired at the end of a sheet are invisible to the next one.** The schematic's generators count on from the highest reference in the
  sheets before. When the load cell's parts left the end of a sheet, the fibre sheet would have started at U14 again and renamed 30 placed
  parts. The burnt numbers now stand in a table (`carrier_sheet.BURNT_LAST`), with a test. Compare every reference before and after a part leaves.
- **Add up the capacitors before copying a circuit to a USB port.** The reward sender's 10 µF is right on our own 5 V and wrong on a PC's: USB allows
  10 µF in all when a device is plugged in, and the chip's own had used 3.
- **A pull-up's rule moves with its supply.** 1.8 kΩ was right for the status receiver at 3.3 V ±1.5 % into one chip and failed at another's lowest 3.3 V
  into a buffer. Compute it again from the new supply's lowest value, and let a test hold it.
- **A ceramic capacitor on a plugged-in supply rings with the cable.** 4.7 µF and a USB cable reach 6.6 V from 5.25, and the clamp for static acts far above that. Simulate the
  plug-in with the lowest resistance the loop can have, and put a small resistor and capacitor before the pins that can't take it.
- **Hang a "fault" pull-up on a supply that survives the fault.** One on the same rail as the buffer it watches goes down with it and reads "all well".

## Laying the carrier out again (2026-12-26)

- **KiCad 10's position file gives a bottom part's turn as the board does,** not mirrored as a check of ours assumed. Compare one known part (here J1) before trusting a rule about
  the bottom side.
- **A keep-out inside a footprint is not in the board's list of zones.** Our stitching read only `board.Zones()` and put ground vias under four screws. Read `footprint.Zones()` too, and let a
  check that knows nothing of the program measure the copper at each screw.
- **What the autorouter can't see, it routes over.** Copper withheld from it, to be put back later, has to be handed over as a keep-out. A spark gap's ground via was missing there,
  and a track went straight through it.
- **Lay a pair of supply pins that stand beside each other first, and a supply's long way last.** With the recorder's 5 V laid first and wide, the bus of 16 lines it crosses lost several of them. Left to the
  router, the 5 V sometimes stayed open. Trial seeds show which of the two a board does; one seed shows nothing.
- **A supply's own pour over its tracks widens every neck without a new search.** It fills only what the neighbors leave, down to the board's 0.2 mm: name the lines a supply must not come near, or it
  wraps their pins. Ours came to 0.2 mm from the reward's gate.
- **A short neck is not an endless track.** Onderdonk's formula lets no heat out and gave 352 °C at a neck 0.6 mm wide beside a pour; heat in three dimensions gives 92 °C, and still finds a neck of the same
  sort that is 3 mm long. Compute the place. Don't raise its limit after the result.
- **KiCad 10 has a rule for the mask's openings** (`solder_mask_expansion`): one part can have its own without touching its footprint, and the Gerbers follow it.
- **A check of a short circuit needs the supply's own limit.** With "25 A, as a big supply might give", every 12 V track on the board failed. The named supply can't give more than 2 A.
