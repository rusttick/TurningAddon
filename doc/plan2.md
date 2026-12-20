# Implementation plan

The order of work that brings the code to `design2.md`. A name in brackets, such as (Tools), is a section of that
document.

Every stage, step and lathe test has a name, and is referred to by it. A row that starts with **Lathe:** is a test
at the machine, named as the machine tests' sheet names it; it is not code.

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
Guard rails ─► The tool ─► The frame ─► The chuck ─► Left-hand tools ─► The live centre
                  │             │
                  │             └─► One program ─► Layers
                  └─► Peck drilling
```

- **Guard rails** changes no program and can be done beside the machine tests.
- **The tool**, **The frame** and **The chuck** are what left-hand tools need. **Left-hand tools** also needs the
  lathe tests **Tool types**, **Left-hand tool in the air** and **Left-hand back shoulder**.
- **The live centre** needs **The tool** and **The frame**. It comes after **Left-hand tools** so that left-hand
  tools do not wait for it.
- **One program** needs **Guard rails** only, and can be done any time after it. **Layers** needs **The frame** and
  **One program**.
- **Peck drilling** needs **The tool** only, and can be done any time after it. Its planner waits for the lathe test
  **Pecks as moves**, and the control's cycle for **Drill cycle, each peck type**.

## Guard rails

Nothing here changes what is posted, except that **Refuse left-hand inserts** and **Stale-settings refusal** refuse
what should not be posted.

| Step | What | Done when |
|---|---|---|
| **Refuse left-hand inserts** | Refuse a left-hand insert in Turn Face, Turn Rough and Turn Finish, with a message that says so. The tool's hand is read from its outline, in the place `Tool` will keep it (Tools) | A test for each operation with both left-hand presets; INSTALL.md no longer warns of Turn Rough |
| **Stale-settings refusal** | Each operation keeps a mark of the machine settings it read. The post refuses one whose mark no longer fits, and one FreeCAD has marked for recompute, naming what changed | A test that changes Fed approach and posts; INSTALL.md's "recompute after a change in the machine editor" goes |
| **FreeCAD's ToolBit parameters** | FreeCAD's own ToolBit parameters (`Units`, `ToolHolder`, `Stickout`) pass through the turning shape | The FreeCAD tests pass with the weekly build's CAM Python first on the path |
| **Clean-profile tests** | The FreeCAD tests run on a clean profile: no saved machine of the user's, no setting for decimals | They pass with FreeCAD's user folder set to an empty one |
| **Save-and-reopen test** | A document with every operation in it, made by a script, saved and opened again: it posts the same files | The test |
| **Golden files for every operation** | Golden files for Turn Face, Turn Groove outside and in a bore, roughing a bore, Drill and Part-off | The files, reviewed |
| **Contract test** | Every FreeCAD and LibLathe name the addon patches or uses privately, listed all at once when one is gone | The test, on stable |
| **Layer test** | The layer test (Layers), with a list of the imports that break the rule today. The list may only get shorter | The test |
| **Pinned LibLathe** | A LibLathe other than the pinned one is refused at start-up. The contributor instructions and the package manifest say what the fork does | Read through |
| **Profile and Chamfer removed** | Profile and Chamfer go, with the helpers and the LibLathe planners that only they use | Nothing imports them; every other test as it is |

For the owner, with git: a second checkout at a tag, linked into the FreeCAD that posts programs for the lathe,
so that an unfinished edit cannot reach a posted file.

## The tool

Insert and holder. No posted number changes. **Maximum depth of cut**, **Cutting zone** and **Holders drawn** refuse
what a tool cannot do.

The lathe tests **Holder codes**, **Threading tool, measured** and **Parting blade depth** bring sizes for **Tool
research**. No step waits for them: a size they have not brought is taken, and marked as taken.

| Step | What | Done when |
|---|---|---|
| **Tool research** | Written as `doc/tools.md`: a row for each of the 22 tools the addon ships, in the groups below. Each row has the holder the tool stands for, the sizes of its outline, its maximum depth of cut, and the source of each | Every tool has its row. A size that is taken and not read from a catalogue or off the tool says so, and says what it waits for |
| **The `Tool` type** | `Tool` (Tools) in the core, and the kernel module that makes one from a Tool Controller: kind, reference, nose, outline, maximum depth of cut, cutting zone, hand, inside, reach. Every guess from a ToolBit's properties and every nose radius worked out from a shape goes through it | No `hasattr(tool, "Compensation")` or `"ProfileAngle"` outside the kernel |
| **Maximum depth of cut** | A maximum depth of cut on every shape and preset, from **Tool research**. On the drill it is the flute length, in the place of its length. The tool library and the Tool Controller's editor show it. A tool without one is refused, naming the tool | A test for each kind of tool |
| **Cutting zone** | The cutting zone (Tools) in the stock's model and the checks (Checks, Depth of cut): the stock is cut with the zone, and the rest of the tool is held against what is left. Turn Rough's Depth of Cut is at most the tool's. The simulator cuts with the zone and shows the whole tool | A Turn Finish in bar that was never roughed is refused, saying how deep the cut is. Golden files as they are |
| **Holders drawn** | The holders drawn into the shapes and presets, from **Tool research**. One commit a group: the four turning holders; the boring bar; the cut-off blade and the grooving tool; the threading and laydown tools; the ISO inserts; the free-form shapes. The drill has no holder | The tool-outline test (Tests) holds every shipped tool to the sizes of **Tool research**. Golden files as they are |
| **Tool documents** | INSTALL.md: how a holder is drawn, and the maximum depth of cut. The panels and the header no longer say that the holder is not checked | Read through; the panels opened off screen |

The groups of **Tool research**:

| Group | Tools | The research needs |
|---|---|---|
| Holder named already | VNMG and WNMG in right and left holders, CCMT in a bar, the A2 cut-off blade, the four laydown inserts, the NTK3R | The catalogue's sizes. For the owner's own holders and bar, the codes stamped on them |
| Insert only | ISO C, D, M, S and T, grooving, threading | A usual holder chosen for each, and its sizes |
| Drill | the drill | Nothing: no holder is drawn, and its flute length is typed with each drill |
| Free-form | the three custom shapes | How a user draws a holder with the insert |

## The frame

Refactoring only. Every golden file stays as it is; those of **Golden files for every operation** are the ones that
guard it. It waits for no lathe test.

| Step | What | Done when |
|---|---|---|
| **The `Frame` type** | `Frame` (The frame) in the core: points, contours, limits and outlines in and back; the side; the three facts about what surrounds a cut | Property tests: in and back changes nothing; the side follows the flips; arcs keep their shape |
| **Stock through the frame** | The stock seen through a frame. The bore's view of the stock becomes the frame's | The stock tests |
| **Surroundings as planner inputs** | The planners take what surrounds a cut as inputs: air or material in front, air or a wall above, bar or air beyond the end | The roughing tests |
| **One `ways` module** | `ways` (Operations, Ways in and out): one module for the way in and out, taken from Turn Finish and Turn Rough | `test_way_in.py` |
| **Turn Rough through the frame** | Turn Rough through the frame, outside and in a bore | `PathTurnRough.py` plans in one place, not once for outside and once for a bore |
| **Turn Finish through the frame** | Turn Finish through the frame | The same for `PathTurnFinish.py` |
| **Turn Groove through the frame** | Turn Groove and the bore checks through the frame. `mirrored` has no caller outside the frame | The layer test's list is shorter |

## The chuck

It waits for no lathe test.

| Step | What | Done when | Posted files |
|---|---|---|---|
| **Stocks that stick out** | The stocks of the tests' jobs and fixtures are as long as a bar that sticks out of the jaws | Each golden file that changes is reviewed | Only where a longer stock changes a pass |
| **Chuck model** | The chuck the addon ships (Workholding): one sketch revolved, a cylinder 16 in across and 6 in long, built by a script as the tool shapes are. INSTALL.md: copy it and change the sketch for another chuck | Its outline is its sketch; a copy with a changed sketch gives the changed outline | |
| **The `Workholding` type** | `Workholding` (Workholding) in the core, and the kernel module that makes it: every lathe job has a chuck, the shipped one unless it names another, with its front on the stock's back end and a bore the size of the stock there. The margin is a machine setting. The chuck is part of what a program was made from | A job that names none has the shipped one. A program computed with one chuck is refused once another is named | |
| **Workholding check** | The workholding check (Checks) on every operation | A test for each operation, and one for a tool that passes the stock's back end in the chuck's bore. The refusal says to give the stock the length that sticks out | |
| **Axial Min follows the chuck** | Axial Min follows the chuck (Operations). What lies beyond the end of a cut comes from the stock and the chuck, and the planners' own bar behind the part goes | The roughing tests; golden files as they are | |
| **Chuck in the header** | The header says which chuck and where its front is. INSTALL.md: the stock is what sticks out of the jaws | Read through | A header line |

## Left-hand tools

| Step | What | Done when | Posted files |
|---|---|---|---|
| **Lathe: Tool types** | Read at the control: its tool types, and where the left-hand one puts SET Z. In the present round | The type's number, and the side of SET Z | |
| **Lathe: Left-hand tool in the air** | A program written by hand: two cuts away from the chuck, one with G40 and one with G42, a nose radius of 0.25 in the tool table, the DRO read at the end of each. In the present round | Where the control takes the tip of that tool type to be, in X and in Z | |
| **Lathe: Left-hand back shoulder** | A program written by hand: a skim away from the chuck with G42, from a shoulder that faces the chuck. In metal. After the two tests above | The diameter cut, and the shoulder's Z from the front face | |
| **Left-hand tool setting** | A machine setting for how a left-hand tool is entered at the control, and the header's line for setting one (Tools) | The answers of **Tool types** and **Left-hand tool in the air** are its value and its source | A header line |
| **Writer knows the tip's side** | The writer takes the side of the tip from the tool, where FreeCAD applies the nose radius and in the radius check | Desk tests for both hands | None for a right-hand tool |
| **Turn Rough, left-hand** | Turn Rough with a left-hand insert, outside: the Z flip, and the refusal of **Refuse left-hand inserts** lifted for it. After **Left-hand back shoulder** | The mirror test (Tests); a golden file on a mirrored fixture | New file only |
| **Turn Finish, left-hand** | Turn Finish likewise | The same | New file only |
| **Left-hand documents** | Panels, help and diagrams say which way a tool cuts. INSTALL.md, the README's status and the presets' descriptions | Read through; the panels opened off screen | |
| **Lathe: First left-hand part** | A first part posted by the addon: a back shoulder cut and measured from the front face, then Z MOD | The numbers, in the machine's settings and their sources | |

If **Left-hand back shoulder** shows that G42 away from the chuck does not cut to size, **Turn Rough, left-hand** and
**Turn Finish, left-hand** post the tool's own path with G40, which the writer already does where FreeCAD applies
the nose radius. Nothing else in the stage changes.

## The live centre

The model's script, the outline, the placing on the stock and the check are those of **The chuck**. This stage adds
the centre to them. It waits for no lathe test.

| Step | What | Done when | Posted files |
|---|---|---|---|
| **Centre model** | The centre the addon ships (Workholding): a flat end, a 60° cone and a body, built by the script of **Chuck model**. INSTALL.md: copy it and change the sketch for another centre | Its outline is its sketch | |
| **Centre in `Workholding`** | A job names a centre, or none. `Workholding` holds it, with the flat end on the stock's front face, and the check takes it. It is part of what a program was made from | A test for each operation. A program computed without the centre is refused once one is in | |
| **Cuts round a centre** | What surrounds a cut with a centre in (The frame; Operations): a cut from the front comes down from above, Turn Face ends at the flat end, the radius check's stop keeps clear | A golden file of a part with a centre in | New file only |
| **Centre in the header** | The header says that a centre is in. Panels, INSTALL.md, the README's status | Read through | A header line |

## One program

The lathe test **Deep thread** says what follows a thread at the control. **Thread stores its program** rewrites
the code that depends on it.

| Step | What | Done when | Posted files |
|---|---|---|---|
| **The `Program` type** | `Program` and its steps (The program) in the core, with their JSON and version | Desk tests | |
| **Cuts stored as `TurnProgram`** | Turn Face, Turn Rough, Turn Finish and Turn Groove store `TurnProgram`. `FinishProgram`, `CutProgram` and `GrooveProgram` go | Golden files as they are | |
| **Thread stores its program** | Turn Thread stores its way in, the thread and its way out. What it shows is what is posted | Golden files as they are; `test_after_thread.py` reads the program | Its displayed path changes |
| **Drill and Part-off store moves** | Drilling and Part-off store moves | Their golden files of **Golden files for every operation** as they are | |
| **Made-from in the program** | What a program was made from (The program) is in the program. The mark of **Stale-settings refusal** moves there | The test of **Stale-settings refusal** | |
| **Post reads programs** | The post reads programs and knows no operation. A shared base, and a class for the SLX | No `hasattr` on an operation in `posts/` | |
| **Facts, choices and help** | The machine's settings split into facts, choices and help (The machine). The writer moves to `controls/slx` | Golden files as they are | |

## Layers

It waits for no lathe test.

| Step | What | Done when |
|---|---|---|
| **Host** | `host` (Layers): the patches move there, each checked and applied on its own | The panel test; the addon loads with one patch made to fail |
| **Kernel** | `kernel`: section, sweeps, the stock's engine, display and the LibLathe conversions leave the operations' files | The list of **Layer test** is empty |
| **Shared sequence** | The shared sequence (The path of a cut) in the operations' base. Each operation supplies select and plan | Each operation's file holds its properties, its selection and its call to a planner |
| **Dead code removed** | The dead code goes, and the rear tool post if the owner says so. The converter model moves to the tests | Nothing imports them |

## Peck drilling

| Step | What | Done when | Posted files |
|---|---|---|---|
| **Lathe: Pecks as moves** | A program written by hand: two pecks at X0 as plain feeds in Z, fast and slow by turns, run in the air. In the present round | It runs to the end, and is slow only where the file says | |
| **Lathe: Tool change watched** | The tool change of the turned part, watched. In the present round | Whether the carriage stays at REF POSN, and whose point is on it | |
| **Lathe: Drill cycle, each peck type** | A G83 opened, and run in the air with each of the control's three peck types. With it **Drill cycle from G130, opened** and, if the VARIABLE pecks are not equal, **Drill cycle, deeper hole**. In the present round | What a G83 and a G130 open as. For each peck type: the Z each peck ends at, where the drill comes back to, where its rapid back in stops | |
| **Drill from three numbers** | The drill (Tools, The drill): three numbers, diameter, point angle and flute length. `Tool` works its outline out from them, in the core, and all of it is the cutting zone. The ToolBit's shape is its picture, drawn from the same numbers. A drill's Tool Controller has a cutting feed and a traverse feed | Desk tests of the outline: three sizes, and a flat point. The tool-outline test holds the shape to it | |
| **Peck planner** | The peck planner in the core: the three moves of a peck (Operations, Peck drilling), in Z alone at X0, every one a feed, from the front plane and back to it. It takes the stock, where the hole ends, the peck and the stand-off. After **Pecks as moves** | Desk tests: a hole in one cut, a hole in pecks, one begun in a bore that is there, one through the stock. Every point of every plan is at X0, and no traverse feed cuts | |
| **Turn Peck Drill** | Turn Peck Drill takes the place of Turn Drill: planned by **Peck planner** on the axis (The frame), checked as every operation is (Checks), the hole no deeper than the drill's flute length, no point behind the front plane off the axis. The stock is cut with the drill's outline. A hole the model does not have is refused. It is posted as its moves, as Turn Groove is | A golden file of a blind hole and one of a hole through the stock; a bore roughed from the hole it leaves. No `centreline_drilling` test and no LibLathe drill is left | The drill's golden file of **Golden files for every operation** is replaced |
| **Drill on the Tool tab** | The operation's Tool tab shows and takes the drill's numbers and its two feeds, and makes a new drill with the next free tool number | The panel opened off screen | |
| **Drill and REF POSN in the header** | The header says how each drill is set: its diameter, point and flute length, Z with its tip on the face, X with the drill on centre. It says what REF POSN must give (Tools, Tool changes). INSTALL.md, the README's status | Read through | Header lines |
| **Lathe: Posted hole** | A hole posted by **Turn Peck Drill**, in the air and then drilled. After **Drill and REF POSN in the header** | The depth drilled | |
| **Drill cycle model** | After **Drill cycle, each peck type**: the control's drill cycle in the core (Operations, Peck drilling). From a `Drill` step and the machine's facts it gives the moves the control makes, for each peck type. The facts are machine settings, with that test as their source, and one says which peck type the control is set to | Desk tests: every Z read at the lathe in that test | |
| **Cycle as the operation's choice** | The operation's choice of the control's cycle (Operations, Peck drilling). The `Drill` step is written as the block that the drill-cycle tests showed to open best. It is shown, simulated and checked from the moves of **Drill cycle model**. The panel shows the numbers each choice uses, and the header says which peck type to set | A golden file for each choice. The stock after the cycle is the stock after the same hole as moves | Only with the cycle chosen |
| **Lathe: Cycle hole beside its simulation** | A hole posted as the cycle, run in the air beside its simulation, then drilled | The Z each peck ends at is the simulated one; the depth drilled | |

The control keeps its own choice of peck, of three, and a file cannot make it. Posted as moves, a hole is
drilled as it was planned and shown, whatever the control is set to. Posted as the control's cycle, it is drilled
as the control is set, and shown as the addon's facts about that setting say. **Drill cycle model** and **Cycle as
the operation's choice** are not begun before **Drill cycle, each peck type** has brought those facts back.

## After

Each of these goes into one place and changes no operation it does not name.

| Feature | Goes in | Waits for |
|---|---|---|
| Left-hand threads | a hand on `Thread`; a `Stop` that names the spindle's direction | the lathe tests **Left-hand thread by REV** and **Thread away from the chuck** |
| A pass along the contour after roughing | the roughing planner | |
| Tapping | a `Tap` step and its writer | the lathe tests **Tap cycle opened** and **Tap event typed in** |
| A second control | facts and a writer | |
| A bare sketch as the model | section | |
| The tailstock's body in the checks | `Workholding` | its design (Open) |
| Ways out of a bore: off the wall first, or cutting on the way out | `ways` | its design (Open) |

## Lathe tests

What each test answers and what it releases. "Present round" is on the machine tests' sheet now.

| Test | Answers | Releases | When |
|---|---|---|---|
| **Holder codes** | The codes stamped on the turning holders and the boring bar | **Tool research** | Present round |
| **Threading tool, measured** | The present threading tool's sizes | **Tool research** | Present round |
| **Parting blade depth** | How deep the blade cuts | **Tool research** | Present round |
| **Tool types** | The left-hand tool type and its SET Z | **Left-hand tool setting** | Present round |
| **Left-hand tool in the air** | Where the control takes a left-hand tool's tip to be | **Left-hand tool setting** | Present round |
| **Left-hand back shoulder** | G42 away from the chuck cuts the programmed size, in X and in Z | **Turn Rough, left-hand** | After the two tests above |
| **First left-hand part** | A back shoulder measured after a left-hand cut posted by the addon | The machine's settings for a left-hand tool | After **Turn Finish, left-hand** |
| **Pecks as moves** | The control runs a hole written as plain feeds | **Peck planner** | Present round |
| **Tool change watched** | Where the carriage is at a tool change, and whose point is on REF POSN | **Drill and REF POSN in the header** | Present round |
| **Drill cycle, each peck type**, **Drill cycle, deeper hole** | How the control runs each peck type | **Drill cycle model** | Present round |
| **Drill cycle from G130, opened** | What a G130 opens as, beside a G83 | **Cycle as the operation's choice** | Present round |
| **Posted hole** | A drilled hole's depth | Trust in **Turn Peck Drill** | After **Drill and REF POSN in the header** |
| **Cycle hole beside its simulation** | A hole run as the control's cycle beside its simulation | Trust in **Cycle as the operation's choice** | After that step |
| **Deep thread** | What follows a thread; how far a pass pulls out; how many passes; where they end | Two machine values; the thread's way out, which **Thread stores its program** rewrites | Present round |
| **Left-hand thread by REV**, **Thread away from the chuck** | Which way the control cuts a left-hand thread | Left-hand threads (After) | Present round |
| **Tap cycle opened**, **Tap event typed in** | What a G84 opens as, and how the control taps | Tapping (After) | Present round |
| **Turned part**, **Long thread, measured** | The centre of a face; a first groove; where a long thread's sections meet | None of the steps above; they set machine values and prove what is built | Present round |

## What the owner has to give or decide

| What | Needed by |
|---|---|
| The codes stamped on the four turning holders and the boring bar | **Tool research** |
| The present threading tool, measured at the bench | **Tool research** |
| Each job's stock as long as its bar sticks out of the jaws | **Workholding check** |
| The chuck in use, as a copy of the shipped model, where the cylinder is not enough | after **Chuck model** |
| The live centres in use, as copies of the shipped model | after **Centre model** |
| Fixes from the upstream addon: merged, or copied by hand | **Host** |
| A package and folder name of the fork's own | **Pinned LibLathe** |
| The rear tool post: removed, or kept | **Dead code removed** |
| A neutral insert: always right-hand, or a direction of its own | after **Left-hand tools** |
