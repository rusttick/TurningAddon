# Implementation plan

The order of work that brings the code to `design2.md`. Section numbers below are that document's.

## Rules for every step

- One step is one commit.
- Every golden file stays as it is, unless the step's row says otherwise.
- All the checks pass before a step is done: the desk tests, the FreeCAD tests, the upstream tests, the linter.
- No step keeps an old document, tool or saved machine working. After a step that changes what is stored, jobs
  and tools are made again.
- A step that changes a posted file is followed by a part cut again before the result is trusted.
- A step that adds a check can refuse an operation that computed before. Each one it refuses in the tests' jobs
  is looked at: the check is right, or the check is wrong.

## Order

```
A guard rails ─► B the tool ─► C the frame ─► D the chuck ─► E left-hand tools ─► F the live centre
                     │              │
                     │              └─► G one program ─► H layers
                     └─► I peck drilling
```

- A changes no program and can be done beside the machine tests.
- B, C and D are what left-hand tools need. E also needs the lathe test E0.
- F needs B and C. It comes after E so that left-hand tools do not wait for it.
- G needs A only, and can be done any time after it. H needs C and G.
- I needs B only, and can be done any time after it.

## A. Guard rails

Nothing here changes what is posted, except that A1 and A2 refuse what should not be posted.

| # | Step | Done when |
|---|---|---|
| A1 | Refuse a left-hand insert in Turn Face, Turn Rough and Turn Finish, with a message that says so. The tool's hand is read from its outline, in the place `Tool` will keep it (§8) | A test for each operation with both left-hand presets; INSTALL.md no longer warns of Turn Rough |
| A2 | Each operation keeps a mark of the machine settings it read. The post refuses one whose mark no longer fits, and one FreeCAD has marked for recompute, naming what changed | A test that changes Fed approach and posts; INSTALL.md's "recompute after a change in the machine editor" goes |
| A3 | FreeCAD's own ToolBit parameters (`Units`, `ToolHolder`, `Stickout`) pass through the turning shape | The FreeCAD tests pass with the weekly build's CAM Python first on the path |
| A4 | The FreeCAD tests run on a clean profile: no saved machine of the user's, no setting for decimals | They pass with FreeCAD's user folder set to an empty one |
| A5 | A document with every operation in it, made by a script, saved and opened again: it posts the same files | The test |
| A6 | Golden files for Turn Face, Turn Groove outside and in a bore, roughing a bore, Drill and Part-off | The files, reviewed |
| A7 | Contract test: every FreeCAD and LibLathe name the addon patches or uses privately, listed all at once when one is gone | The test, on stable |
| A8 | Layer test (§12), with a list of the imports that break the rule today. The list may only get shorter | The test |
| A9 | A LibLathe other than the pinned one is refused at start-up. The contributor instructions and the package manifest say what the fork does | Read through |
| A10 | Profile and Chamfer go, with the helpers and the LibLathe planners that only they use | Nothing imports them; every other test as it is |

For the owner, with git: a second checkout at a tag, linked into the FreeCAD that posts programs for the lathe,
so that an unfinished edit cannot reach a posted file.

## B. The tool: insert and holder

No posted number changes. B3, B4 and B5 refuse what a tool cannot do.

| # | Step | Done when |
|---|---|---|
| B1 | **Research,** written as `doc/tools.md`: a row for each of the 22 tools the addon ships, in the groups below. Each row has the holder the tool stands for, the sizes of its outline, its maximum depth of cut, and the source of each | Every tool has its row. A size that is taken and not read from a catalogue or off the tool says so, and says what it waits for |
| B2 | `Tool` (§8) in the core, and the kernel module that makes one from a Tool Controller: kind, reference, nose, outline, maximum depth of cut, cutting zone, hand, inside, reach. Every guess from a ToolBit's properties and every nose radius worked out from a shape goes through it | No `hasattr(tool, "Compensation")` or `"ProfileAngle"` outside the kernel |
| B3 | A maximum depth of cut on every shape and preset, from B1. On the drill it is the flute length, in the place of its length. The tool library and the Tool Controller's editor show it. A tool without one is refused, naming the tool | A test for each kind of tool |
| B4 | The cutting zone (§8) in the stock's model and the checks (§11, Depth of cut): the stock is cut with the zone, and the rest of the tool is held against what is left. Turn Rough's Depth of Cut is at most the tool's. The simulator cuts with the zone and shows the whole tool | A Turn Finish in bar that was never roughed is refused, saying how deep the cut is. Golden files as they are |
| B5 | The holders drawn into the shapes and presets, from B1. One commit a group: the four turning holders; the boring bar; the cut-off blade and the grooving tool; the threading and laydown tools; the ISO inserts; the free-form shapes. The drill has no holder | The tool-outline test (§14) holds every shipped tool to B1's sizes. Golden files as they are |
| B6 | INSTALL.md: how a holder is drawn, and the maximum depth of cut. The panels and the header no longer say that the holder is not checked | Read through; the panels opened off screen |

The groups of B1:

| Group | Tools | The research needs |
|---|---|---|
| Holder named already | VNMG and WNMG in right and left holders, CCMT in a bar, the A2 cut-off blade, the four laydown inserts, the NTK3R | The catalogue's sizes. For the owner's own holders and bar, the codes stamped on them |
| Insert only | ISO C, D, M, S and T, grooving, threading | A usual holder chosen for each, and its sizes |
| Drill | the drill | Nothing: no holder is drawn, and its flute length is typed with each drill |
| Free-form | the three custom shapes | How a user draws a holder with the insert |

## C. The frame

Refactoring only. Every golden file stays as it is; A6's are the ones that guard it.

| # | Step | Done when |
|---|---|---|
| C1 | `Frame` (§5) in the core: points, contours, limits and outlines in and back; the side; the three facts about what surrounds a cut | Property tests: in and back changes nothing; the side follows the flips; arcs keep their shape |
| C2 | The stock seen through a frame. The bore's view of the stock becomes the frame's | The stock tests |
| C3 | The planners take what surrounds a cut as inputs: air or material in front, air or a wall above, bar or air beyond the end | The roughing tests |
| C4 | `ways` (§6): one module for the way in and out, taken from Turn Finish and Turn Rough | `test_way_in.py` |
| C5 | Turn Rough through the frame, outside and in a bore | `PathTurnRough.py` plans in one place, not once for outside and once for a bore |
| C6 | Turn Finish through the frame | The same for `PathTurnFinish.py` |
| C7 | Turn Groove and the bore checks through the frame. `mirrored` has no caller outside the frame | The layer test's list is shorter |

## D. The chuck

| # | Step | Done when | Posted files |
|---|---|---|---|
| D1 | The stocks of the tests' jobs and fixtures are as long as a bar that sticks out of the jaws | Each golden file that changes is reviewed | Only where a longer stock changes a pass |
| D2 | The chuck the addon ships (§9): one sketch revolved, a cylinder 16 in across and 6 in long, built by a script as the tool shapes are. INSTALL.md: copy it and change the sketch for another chuck | Its outline is its sketch; a copy with a changed sketch gives the changed outline | |
| D3 | `Workholding` (§9) in the core, and the kernel module that makes it: every lathe job has a chuck, the shipped one unless it names another, with its front on the stock's back end and a bore the size of the stock there. The margin is a machine setting. The chuck is part of what a program was made from | A job that names none has the shipped one. A program computed with one chuck is refused once another is named | |
| D4 | The workholding check (§11) on every operation | A test for each operation, and one for a tool that passes the stock's back end in the chuck's bore. The refusal says to give the stock the length that sticks out | |
| D5 | Axial Min follows the chuck (§6). What lies beyond the end of a cut comes from the stock and the chuck, and the planners' own bar behind the part goes | The roughing tests; golden files as they are | |
| D6 | The header says which chuck and where its front is. INSTALL.md: the stock is what sticks out of the jaws | Read through | A header line |

## E. Left-hand tools

| # | Step | Done when | Posted files |
|---|---|---|---|
| E0 | **At the lathe.** A program written by hand: a skim away from the chuck with G42, in the air and then in metal. Read the control's tool types and where the left-hand one puts SET Z | Three answers: the diameter cut, the tool type's number, the side of SET Z | |
| E1 | A machine setting for how a left-hand tool is entered at the control, and the header's line for setting one (§8) | The answer from E0 is its value and its source | A header line |
| E2 | The writer takes the side of the tip from the tool, where FreeCAD applies the nose radius and in the radius check | Desk tests for both hands | None for a right-hand tool |
| E3 | Turn Rough with a left-hand insert, outside: the Z flip, and A1's refusal lifted for it | The mirror test (§14); a golden file on a mirrored fixture | New file only |
| E4 | Turn Finish likewise | The same | New file only |
| E5 | Panels, help and diagrams say which way a tool cuts. INSTALL.md, the README's status and the presets' descriptions | Read through; the panels opened off screen | |
| E6 | **At the lathe.** A first part: a back shoulder cut and measured from the front face, then Z MOD | The numbers, in the machine's settings and their sources | |

If E0 shows that G42 away from the chuck does not cut to size, E3 and E4 post the tool's own path with G40,
which the writer already does where FreeCAD applies the nose radius. Nothing else in E changes.

## F. The live centre

The model's script, the outline, the placing on the stock and the check are D's. F adds the centre to them.

| # | Step | Done when | Posted files |
|---|---|---|---|
| F1 | The centre the addon ships (§9): a flat end, a 60° cone and a body, built by D2's script. INSTALL.md: copy it and change the sketch for another centre | Its outline is its sketch | |
| F2 | A job names a centre, or none. `Workholding` holds it, with the flat end on the stock's front face, and the check takes it. It is part of what a program was made from | A test for each operation. A program computed without the centre is refused once one is in | |
| F3 | What surrounds a cut with a centre in (§5, §6): a cut from the front comes down from above, Turn Face ends at the flat end, the radius check's stop keeps clear | A golden file of a part with a centre in | New file only |
| F4 | The header says that a centre is in. Panels, INSTALL.md, the README's status | Read through | A header line |

## G. One program

| # | Step | Done when | Posted files |
|---|---|---|---|
| G1 | `Program` and its steps (§7) in the core, with their JSON and version | Desk tests | |
| G2 | Turn Face, Turn Rough, Turn Finish and Turn Groove store `TurnProgram`. `FinishProgram`, `CutProgram` and `GrooveProgram` go | Golden files as they are | |
| G3 | Turn Thread stores its way in, the thread and its way out. What it shows is what is posted | Golden files as they are; `test_after_thread.py` reads the program | Its displayed path changes |
| G4 | Drilling and Part-off store moves | A6's golden files as they are | |
| G5 | What a program was made from (§7) is in the program. A2's mark moves there | A2's test | |
| G6 | The post reads programs and knows no operation. A shared base, and a class for the SLX | No `hasattr` on an operation in `posts/` | |
| G7 | The machine's settings split into facts, choices and help (§10). The writer moves to `controls/slx` | Golden files as they are | |

## H. Layers

| # | Step | Done when |
|---|---|---|
| H1 | `host` (§12): the patches move there, each checked and applied on its own | The panel test; the addon loads with one patch made to fail |
| H2 | `kernel`: section, sweeps, the stock's engine, display and the LibLathe conversions leave the operations' files | A8's list is empty |
| H3 | The shared sequence (§3) in the operations' base. Each operation supplies select and plan | Each operation's file holds its properties, its selection and its call to a planner |
| H4 | The dead code goes, and the rear tool post if the owner says so. The converter model moves to the tests | Nothing imports them |

## I. Peck drilling

| # | Step | Done when | Posted files |
|---|---|---|---|
| I1 | The drill (§8): three numbers, diameter, point angle and flute length. `Tool` works its outline out from them, in the core, and all of it is the cutting zone. The ToolBit's shape is its picture, drawn from the same numbers. A drill's Tool Controller has a cutting feed and a traverse feed | Desk tests of the outline: three sizes, and a flat point. The tool-outline test holds the shape to it | |
| I2 | The peck planner in the core: the three moves of a peck (§6), in Z alone at X0, every one a feed, from the front plane and back to it. It takes the stock, where the hole ends, the peck and the stand-off | Desk tests: a hole in one cut, a hole in pecks, one begun in a bore that is there, one through the stock. Every point of every plan is at X0, and no traverse feed cuts | |
| I3 | Turn Peck Drill takes the place of Turn Drill: planned by I2 on the axis (§5), checked as every operation is (§11), the hole no deeper than the drill's flute length, no point behind the front plane off the axis. The stock is cut with the drill's outline. A hole the model does not have is refused. It is posted as its moves, as Turn Groove is | A golden file of a blind hole and one of a hole through the stock; a bore roughed from the hole it leaves. No `centreline_drilling` test and no LibLathe drill is left | The drill's golden file of A6 is replaced |
| I4 | The operation's Tool tab shows and takes the drill's numbers and its two feeds, and makes a new drill with the next free tool number | The panel opened off screen | |
| I5 | The header says how each drill is set: its diameter, point and flute length, Z with its tip on the face, X with the drill on centre. It says what REF POSN must give (§8). INSTALL.md, the README's status | Read through | Header lines |
| I6 | **At the lathe,** D15 and D16 of the machine tests. A posted hole, in the air and then drilled. A G83 and a G130, opened, and the G83 run in the air with each of the control's three peck types. A tool change watched | The depth drilled. What a G83 and a G130 open as. For each peck type: the Z each peck ends at, where the drill comes back to, where its rapid back in stops. Whether the carriage stays at REF POSN, and whose point is on it | |
| I7 | After I6: the control's drill cycle in the core (§6). From a `Drill` step and the machine's facts it gives the moves the control makes, for each peck type. The facts are machine settings, with I6 as their source, and one says which peck type the control is set to | Desk tests: every Z read at the lathe in I6 | |
| I8 | The operation's choice of the control's cycle (§6). The `Drill` step is written as the block I6 showed to open best. It is shown, simulated and checked from I7's moves. The panel shows the numbers each choice uses, and the header says which peck type to set | A golden file for each choice. The stock after the cycle is the stock after the same hole as moves | Only with the cycle chosen |
| I9 | **At the lathe.** A hole posted as the cycle, run in the air beside its simulation, then drilled | The Z each peck ends at is the simulated one; the depth drilled | |

The control keeps its own choice of peck, of three, and a file cannot make it. Posted as moves, a hole is
drilled as it was planned and shown, whatever the control is set to. Posted as the control's cycle, it is drilled
as the control is set, and shown as the addon's facts about that setting say. I7 and I8 are not begun before I6 has
brought those facts back.

## After

Each of these goes into one place and changes no operation it does not name.

| Feature | Goes in | Waits for |
|---|---|---|
| Left-hand threads | a hand on `Thread`; a `Stop` that names the spindle's direction | the control's answer on REV and on a thread cut away from the chuck |
| A pass along the contour after roughing | the roughing planner | |
| Tapping | a `Tap` step and its writer | the control's answer on its tap cycle |
| A second control | facts and a writer | |
| A bare sketch as the model | section | |
| The tailstock's body in the checks | `Workholding` | its design (§16) |
| Ways out of a bore: off the wall first, or cutting on the way out | `ways` | its design (§16) |
## What the lathe has to answer

| Answer | Needed by |
|---|---|
| G42 away from the chuck cuts the programmed size | E3 |
| The left-hand tool type and its SET Z | E1 |
| A back shoulder measured after a left-hand cut | E6 |
| A drilled hole's depth, what a G83 and a G130 open as, and how the control runs each peck type | I6, for I7 |
| A hole run as the control's cycle beside its simulation | I9 |
| Where the carriage is at a tool change, and whose point is on REF POSN | I6 |
| The open questions of the present round of tests | none of the steps above; they set machine values |

## What the owner has to give or decide

| What | Needed by |
|---|---|
| The codes stamped on the four turning holders and the boring bar | B1 |
| The present threading tool, measured at the bench | B1 |
| Each job's stock as long as its bar sticks out of the jaws | D4 |
| The chuck in use, as a copy of the shipped model, where the cylinder is not enough | after D2 |
| The live centres in use, as copies of the shipped model | after F1 |
| Fixes from the upstream addon: merged, or copied by hand | H1 |
| A package and folder name of the fork's own | A9 |
| The rear tool post: removed, or kept | H4 |
| A neutral insert: always right-hand, or a direction of its own | after E |
