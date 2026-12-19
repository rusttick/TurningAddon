# Implementation plan

The order of work that brings the code to `design2.md`. Section numbers below are that document's.

## Rules for every step

- One step is one commit.
- Every golden file stays as it is, unless the step's row says otherwise.
- All the checks pass before a step is done: the desk tests, the FreeCAD tests, the upstream tests, the linter.
- The saved-document test (A5) passes from the step that adds it.
- A step that changes a posted file is followed by a part cut again before the result is trusted.

## Order

```
A  guard rails ──► B  tool and frame ──► C  left-hand tools
                          │
                          └──► D  one program ──► E  layers
```

- A changes no program and can be done beside the machine tests.
- C needs B and the lathe test C0. It does not need D or E.
- D needs A. E needs B and D.
- C and D can be done in either order. C first gives left-hand tools soonest.

## A. Guard rails

Nothing here changes what is posted, except that A1 and A2 refuse what should not be posted.

| # | Step | Done when |
|---|---|---|
| A1 | Refuse a left-hand insert in Turn Face, Turn Rough and Turn Finish, with a message that says so. The tool's hand is read from its outline, in the place `Tool` will keep it (§8) | A test for each operation with both left-hand presets; INSTALL.md no longer warns of Turn Rough |
| A2 | Each operation keeps a mark of the machine settings it read. The post refuses one whose mark no longer fits, and one FreeCAD has marked for recompute, naming what changed | A test that changes Fed approach and posts; INSTALL.md's "recompute after a change in the machine editor" goes |
| A3 | FreeCAD's own ToolBit parameters (`Units`, `ToolHolder`, `Stickout`) pass through the turning shape | The FreeCAD tests pass with the weekly build's CAM Python first on the path |
| A4 | The FreeCAD tests run on a clean profile: no saved machine of the user's, no setting for decimals | They pass with FreeCAD's user folder set to an empty one |
| A5 | A document with every operation in it, saved by this version, as a fixture that must open and post | The test |
| A6 | Golden files for Turn Face, Turn Groove outside and in a bore, roughing a bore, Drill and Part-off | The files, reviewed |
| A7 | Contract test: every FreeCAD and LibLathe name the addon patches or uses privately, listed all at once when one is gone | The test, on stable |
| A8 | Layer test (§11), with a list of the imports that break the rule today. The list may only get shorter | The test |
| A9 | A LibLathe other than the pinned one is refused at start-up. The contributor instructions and the package manifest say what the fork does | Read through |

For the owner, with git: a second checkout at a tag, linked into the FreeCAD that posts programs for the lathe,
so that an unfinished edit cannot reach a posted file.

## B. Tool and frame

Refactoring only. Every golden file stays as it is; A6's are the ones that guard it.

| # | Step | Done when |
|---|---|---|
| B1 | `Tool` (§8) in the core, and the kernel module that makes one from a Tool Controller. Every guess from a ToolBit's properties and every nose radius worked out from a shape goes through it | No `hasattr(tool, "Compensation")` or `"ProfileAngle"` outside the kernel |
| B2 | `Frame` (§5) in the core: points, contours, limits and outlines in and back; the side; the three facts about what surrounds a cut | Property tests: in and back changes nothing; the side follows the flips; arcs keep their shape |
| B3 | The stock seen through a frame. The bore's view of the stock becomes the frame's | The stock tests |
| B4 | The planners take what surrounds a cut as inputs: air or material in front, air or a wall above, bar or air beyond the end | The roughing tests |
| B5 | `ways` (§6): one module for the way in and out, taken from Turn Finish and Turn Rough | `test_way_in.py` |
| B6 | Turn Rough through the frame, outside and in a bore | `PathTurnRough.py` plans in one place, not once for outside and once for a bore |
| B7 | Turn Finish through the frame | The same for `PathTurnFinish.py` |
| B8 | Turn Groove and the bore checks through the frame. `mirrored` has no caller outside the frame | The layer test's list is shorter |

## C. Left-hand tools

| # | Step | Done when | Posted files |
|---|---|---|---|
| C0 | **At the lathe.** A program written by hand: a skim away from the chuck with G42, in the air and then in metal. Read the control's tool types and where the left-hand one puts SET Z | Three answers: the diameter cut, the tool type's number, the side of SET Z | |
| C1 | A machine setting for how a left-hand tool is entered at the control, and the header's line for setting one (§8) | The answer from C0 is its value and its source | A header line |
| C2 | The writer takes the side of the tip from the tool, where FreeCAD applies the nose radius and in the radius check | Desk tests for both hands | None for a right-hand tool |
| C3 | Turn Rough with a left-hand insert, outside: the Z flip, and A1's refusal lifted for it | The mirror test (§13); a golden file on a mirrored fixture | New file only |
| C4 | Turn Finish likewise | The same | New file only |
| C5 | Panels, help and diagrams say which way a tool cuts. INSTALL.md, the README's status and the presets' descriptions | Read through; the panels opened off screen | |
| C6 | **At the lathe.** A first part: a back shoulder cut and measured from the front face, then Z MOD | The numbers, in the machine's settings and their sources | |

If C0 shows that G42 away from the chuck does not cut to size, C3 and C4 post the tool's own path with G40,
which the writer already does where FreeCAD applies the nose radius. Nothing else in C changes.

## D. One program

| # | Step | Done when | Posted files |
|---|---|---|---|
| D1 | `Program` and its steps (§7) in the core, with their JSON and version. The three stored formats are read into it | Desk tests; every stored program in A5's document reads | |
| D2 | Turn Face, Turn Rough, Turn Finish and Turn Groove store `TurnProgram` | Golden files as they are | |
| D3 | Turn Thread stores its way in, the thread and its way out. What it shows is what is posted | Golden files as they are; `test_after_thread.py` reads the program | Its displayed path changes |
| D4 | Drill and Part-off store moves | A6's golden files as they are | |
| D5 | What a program was made from (§7) is in the program. A2's mark moves there | A2's test | |
| D6 | The post reads programs and knows no operation. A shared base, and a class for the SLX | No `hasattr` on an operation in `posts/` | |
| D7 | The machine's settings split into facts, choices and help (§9). The writer moves to `controls/slx` | Golden files as they are | |

## E. Layers

| # | Step | Done when |
|---|---|---|
| E1 | `host` (§11): the patches move there, each checked and applied on its own | The panel test; the addon loads with one patch made to fail |
| E2 | `kernel`: section, sweeps, the stock's engine, display and the LibLathe conversions leave the operations' files | A8's list is empty |
| E3 | The shared sequence (§3) in the operations' base. Each operation supplies select and plan | Each operation's file holds its properties, its selection and its call to a planner |
| E4 | Profile, Chamfer, the rear tool post and the dead code go. The converter model moves to the tests | A5's document still opens, or the owner has said it need not |

## After

Each of these goes into one place and changes no operation it does not name.

| Feature | Goes in | Waits for |
|---|---|---|
| Holder, chuck, live centre | more outlines in the reach check (§10) | their sizes |
| Left-hand threads | a hand on `Thread`; a `Stop` that names the spindle's direction | the control's answer on REV and on a thread cut away from the chuck |
| A pass along the contour after roughing | the roughing planner | |
| Tapping | a `Tap` step and its writer | the control's answer on its tap cycle |
| A second control | facts and a writer | |
| A bare sketch as the model | section | |

## What the lathe has to answer

| Answer | Needed by |
|---|---|
| G42 away from the chuck cuts the programmed size | C3 |
| The left-hand tool type and its SET Z | C1 |
| A back shoulder measured after a left-hand cut | C6 |
| The open questions of the present round of tests | none of the steps above; they set machine values |

## What the owner has to decide

| Decision | Needed by |
|---|---|
| Fixes from the upstream addon: merged, or copied by hand | E1 |
| A package and folder name of the fork's own | A9 |
| Profile, Chamfer and the rear tool post: removed, or kept | E4 |
| A neutral insert: always right-hand, or a direction of its own | after C |
