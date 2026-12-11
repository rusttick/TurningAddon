# ProtoTRAK SLX output: design

This fork adds `.CAM` output for the ProtoTRAK SLX lathe control (TRAK TRL 1630SX) to the
TurningAddon.

## 1. Decisions

- The code is a fork of the TurningAddon: one addon to install. FreeCAD and LibLathe are used
  unchanged.
- Parts are lines, arcs and threads. Any other curve is refused, naming the edge.
- Geometry comes from a section of the solid on the XZ plane. Fillets and chamfers are ordinary
  arcs and lines; no feature intent is recovered.
- The model is what gets cut. No operation changes a modelled diameter.
- Output is `.CAM` G-code only. Roughing and finishing are separate files.
- Finishing output is **part geometry** with G41/G42; the control applies the nose radius once.
- The lathe knows a tool's number, type and nose radius, nothing else. The insert's shape lives
  in the FreeCAD ToolBit; FreeCAD checks what the insert can reach and simulates the cut.
- FreeCAD writes only the tool number (`Tn M06`). The user keeps the lathe tool table in step with
  FreeCAD. The file's header comments and a printed setup sheet state each tool's nose radius.
- Machine facts are settings in a machine profile. Machine tests change values, not the plan.

## 2. Where the code lives

This repository, branch `slx`, forked from TurningAddon 6.1. Targets: FreeCAD 26.3.0, LibLathe
0.6.1, Python 3.13. The research notes and the machine-test results are kept separately.

```
protolathe/                plain Python, no FreeCAD import (new)
  contour.py               Line / Arc model, mm, double precision
  profile.py               closed outline → outside and inside contours; joins split edges
  rounding.py              round vertices once, refit arc centres, I/K
  arcs.py                  long-arc split, minimum segment
  clip.py                  cut a contour down to an operation's limits
  offset.py                exact offset of lines and arcs (nose-centre path)
  threads.py               G137 words from a thread spec
  machine.py               machine profile: settings, values, sources
  cam.py                   .CAM writer, header comments
  setup_sheet.py           printed sheet: XZ drawing with N numbers, block table, tool list
  converter.py             model of the control's .CAM → event conversion
PathTurnScripts/
  PathTurnSection.py       solid → exact contour (new)
  PathTurnFinish.py        "Finish" operation, with PathTurnFinishGui.py (new)
  PathTurnThread.py        Thread operation: internal mode, starts, passes, plunge angle (edited)
posts/prototrak_post.py    new-style PostProcessor subclass (new)
Data/thread_dimensions.json   internal classes added (edited)
machines/TRAK_TRL_1630SX.fcm   FreeCAD machine definition for the job: XZ lathe, spindle 150–2500 RPM,
                           7.5 HP, manual tool change, inch output (new)
InitTurningAddon.py        registers the Finish command (edited)
package.xml                <machine> entry for machines/; fork URL and <Postprocessor> entry for
                           posts/ to come (edited)
INSTALL.md                 every manual step from a clone to a first program (new)
tests/protolathe/          desk tests for the core; `machine/` holds programs the lathe accepted
tests/freecad/             tests that need FreeCAD: `freecadcmd tests/freecad/run.py`
tests/fixtures/            example parts and the script that builds them
pyproject.toml             pytest and ruff settings for the desk tests
```

- **Upstream files** are edited only for registration, `package.xml` and fixes. Everything else
  is a new file, so upstream merges stay small. Fixes are offered upstream.
- **Install:** INSTALL.md lists every manual step from a clone. FreeCAD finds the post and the
  machine through the `<Postprocessor>` and `<machine>` entries in `package.xml`.
- **Machine.** The addon's machine is a template. FreeCAD 26.3's job editor lists only machines
  saved in the user's own folder, so each computer adds it once from the template, in FreeCAD's
  machine editor.
- The fork replaces the upstream addon: both use the same module and command names, so only one
  can be installed.
- The Addon Manager installs Python packages by name, not version. The fork checks the LibLathe
  version at start-up and refuses any other.

## 3. Data flow

- **Section.** `PathTurnSection.py` cuts the solid with the XZ half-plane (`solid.common`). The
  outer wire of the result is one closed outline, bores included. Its edges are recognised and
  joined (§4), then the outline is divided at the front: the **outside** contour runs from the
  innermost point of the front face over the OD to the outermost point of the back; the
  **inside** contour runs from that same point down the bore to its bottom or to the back. The
  addon's `getSectionProfile()` (drops bores) and `getRotationalProfile()` (falls back to
  approximations) are not used for finishing.
- **Turned stage.** The job's model is the part as turned: one solid whose every face is a
  surface of revolution about Z. Anything else is refused, naming the feature that made the
  face, wherever round the part it sits. When the body also has milled features (cross holes,
  flats, keyways), the model is an earlier stage: a SubShapeBinder on the last turned feature,
  or a separate body that the milled body starts from.
- **Finishing.** The Finish operation cuts the outside contour, with a tool in the Front post.
  It clips the contour to its limits (diameters and depths), which must leave one connected
  stretch; adds a straight lead-in, and a lead-out if asked, continuing the contour's direction
  at each end; offsets the result by the nose radius; and runs the reach check (§5). It stores
  two things: `FinishProgram`, the part geometry with its approach and retract points, for the
  post; and `Path`, the nose-centre path, for display and simulation. The post reads
  `FinishProgram` and ignores `Path`. An operation that fails leaves both empty.
- **Roughing.** The addon's Rough operation, unchanged (LibLathe passes). The post writes its
  path with G40 and merges segments below the minimum length.
- **Grooves and thread reliefs.** The addon's Rough (Radial, Allow Grooving) and Profile
  operations with a grooving ToolBit, posted as roughing is. The Finish operation's limits stop
  short of a groove; a second Finish operation covers what follows it.
- **Threads.** The Thread operation holds the spec (§6). The post writes one G137 from its
  properties and ignores its path.
- **Drill, bore:** G83 and G85, later.

## 4. Contour and arcs

1. **Recognise, don't approximate.** Line and Circle edges are kept. FreeCAD builds fillets and
   chamfers on cone and torus edges as B-spline surfaces, so their section edges are B-splines
   that are arcs or lines: exact at the surface's seam, within 0.00003 mm elsewhere round the
   part. Each is fitted with a line or circle and accepted when every sample lies within
   0.0001 mm; otherwise the edge is refused. Neighbours within that of one line or circle are
   joined, so one model edge is one event.
2. **Direction from geometry.** Compute the turn from centre, start and end in the lathe XZ
   frame and apply the profile rule: G02 is clockwise seen from above, with +X toward the
   viewer's feet and +Z to the right. On an OD a convex corner is G02, a concave fillet G03.
   FreeCAD's and LibLathe's orientation flags are never used.
3. **Round once, then fit.** Round every vertex to 4 decimals (3 in mm). Recompute each arc's
   centre on the perpendicular bisector of its rounded chord, keeping the model radius. Write
   I and K (radius increments) from the rounded start. Neighbouring blocks share identical
   endpoints, so the control's events are connective.
4. **No arc over 120°.** The ARC event stores end points, radius and direction, not the centre,
   so the control rebuilds the centre from the radius. Near 180° that centre is badly
   conditioned: with numbers rounded to the last decimal the middle of the arc moves by up to
   0.007 in, and some half circles have no solution at all. Up to 120° it moves by no more
   than the last decimal. Longer arcs are split at quadrant points, with the fewest and most
   even cuts; a ball's largest diameter or a neck's smallest becomes a vertex.
5. **Minimum segment.** A segment shorter than the minimum is removed by extending its
   neighbours, each along its own line or circle, to where they meet: a tiny corner break
   becomes the sharp corner. One at either end of the contour is dropped. Refused when the
   neighbours do not meet close by. The header says how many were removed.
6. **Nose-centre path.** The offset of an arc is a concentric arc. At an outside corner the
   nose rolls round the corner on its own radius; in an inside corner the path stops where the
   nose touches both sides. `Path` shows it in straight moves, each arc chorded to within
   0.005 mm, because the addon's simulator and stock guide take straight moves only.
7. **Roughing and grooving** stay LibLathe polylines.

To watch: after rounding, nearly tangent edges meet at tiny angles. If the control's
compensation rejects them as it rejects tiny segments, add a profile setting that snaps such
corners to exact tangency.

## 5. Reach check

The control cannot see a flank collision, so the Finish operation refuses a contour its insert
cannot cut, naming the place.

- **Reference point:** the ToolBit must be positioned by the centre of its nose (Compensation
  "Tip centre"). The nose radius is read from the insert outline: the arc centred on the
  reference point.
- **Nose radius:** an inside radius no larger than the nose radius is refused, and so is a
  groove or step too short for the nose to enter.
- **Insert outline:** LibLathe's `validateToolSweeps(tool, moves)` sweeps the ToolBit's XZ
  outline along the nose-centre path against the whole outside contour. The insert is held
  0.01 mm off the part for this, because LibLathe reads contact as a collision.
- **Not checked:** holder, boring bar, chuck and machine travel.

What it refuses in practice: a tool rotated the wrong way for the cut, a contour that descends
more steeply than the insert's trailing edge allows (a thread relief, the back of a ball, a
chamfer facing the chuck). End the operation before that point with its depth limit.

## 6. Threads

The model holds plain cylinders. A helical thread is never modelled: the section would cut
through the teeth. The thread spec is the addon's Thread operation.

### The Thread operation

- From the addon: standard, size and class chosen from lists; pitch; major diameter
  (`MaxDiameter`) and minor diameter (`MinDiameter`), set to the class's mid-tolerance values;
  start and final depth (the Z stroke); spring passes. Custom takes pitch, major and minor as
  typed.
- Added by the fork: mode (External, Internal), starts (default 1), passes, plunge angle
  (default 29.5°).
- Tables: `Data/thread_dimensions.json`, in mm. External: metric 8g, 6g, 4g6g and Unified 1A,
  2A, 3A, common sizes. The fork adds internal 6H, 2B and 3B from FreeCAD's
  `CAM/Data/Threads/`. Check the sizes you rely on against ASME B1.1 or ISO 965 once.

### OD (external) thread

1. **Model the blank.** Draw the threaded length as a plain cylinder at the diameter you will
   turn, inside the class's major limits (0.9830–0.9980 for 1-8 2A). Draw the lead-in chamfer
   and any relief groove as real geometry.
2. **Finish** turns it as modelled.
3. **Thread operation:** choose standard, size and class; set the start depth (default: three
   pitches off the thread's start) and the final depth; tool, passes, spring passes, plunge
   angle.

### ID (internal) thread

1. **Model the bore** as a plain cylinder at the diameter you will bore, inside the class's
   minor limits (0.8650–0.8900 for 1-8 2B). A PartDesign Hole with Threaded on and Model thread
   off does this: it cuts the tap-drill diameter (22.25 mm for 1-8 UNC).
2. **Finish** bores it as modelled.
3. **Thread operation** in Internal mode, as for an OD.

The operation compares the modelled diameter over its Z stroke with the class limits and warns
when it lies outside. It refuses left-hand and tapered threads.

### What reaches the file

`G137 XB XE` major diameter (for internal threads too, per the manual), `ZB` start depth, `ZE`
final depth, `PI` pitch, `NP`/`SP` passes and spring passes, `A` plunge angle, `SI1` outside /
`SI0` inside, `ST` starts, `S` RPM, `T` tool. G137 takes no minor diameter (the control computes
it), so class fit relies on the major diameter, XMOD and a gauge. G138, which sets the minor
explicitly, is for later. The setup sheet lists each thread's pitch diameter limits, for
checking with wires or a gauge.

The operation's path is LibLathe's passes (the fork's own straight passes in Internal mode). It
is for display; the control plans its own passes.

## 7. Compensation and tools

The control maps G40 → CENTER, G41 → LEFT, G42 → RIGHT. LEFT and RIGHT move the tool by R either
side of CENTER, and compensation still runs under CENTER when R > 0: CENTER most likely puts
the nose centre on the programmed path.

- **ToolBits:** turning inserts use the compensation reference **Tip centre**, and their
  `TipRadius` is the R in the lathe tool table. A grooving tool has R 0 in the lathe table, so
  its programmed point is the ToolBit's reference corner.
- **Finishing:** G41 for OD work toward the chuck, G42 for ID work toward the chuck. The
  header comment prints, for example, `T10 TYPE 1 R0.0313 G41 OD`; the operator checks it
  against the tool table.
- **Roughing and grooving:** G40. FreeCAD's path is the path the control follows. Compensation
  happens once, in FreeCAD.
- The only way FreeCAD and the lathe can disagree is R itself: the ToolBit against the lathe's
  table.

## 8. Preview

- The Finish operation's path is the nose-centre path in straight moves, so FreeCAD's path
  display, the addon's simulator (insert shape, stock removal) and its stock guide take it as
  they take any turning operation.
- A test checks that every feed position of the path is one nose radius from the stored part
  geometry, so what is previewed is what is posted.

## 9. Machine profile (current values)

- Units word: always G20 or G21; G21 switches the control to mm (round 2).
- Decimals: 4 inch, 3 mm, decimal point always (manual).
- G00 followed by a feed makes no event; it becomes that event's begin point (round 1).
- Arcs: G02 = clockwise seen from above, operator at the bottom (round 1). I and K are radius
  increments (round 1). Largest arc per block: 120° (§4, rule 4).
- Compensation: OD G41, ID G42 (round 2; ID by symmetry). Roughing G40 with Tip centre (round
  2; round 3 D1).
- Minimum segment: 0.001 in (round 2; round 3 D2).
- Comments: 9 visible characters including the block's N number (round 2). N numbers on every
  motion block.
- Speed and feed: G96 S (surface speed), G97 S (RPM), G99 F (per rev), G98 F (per min)
  (round 2). Feed limits 0.1–99.9 in/min, 0.001–0.099 in/rev (manual).
- Threads: G137, SI1 outside (round 2); SI0 inside (manual). Right-hand only until tested.
- Arc following error (service code 129): 0.005014 in. For accuracy work, not the emitter.

## 10. Feeds and speeds (later)

FreeCAD 26.3 has a resolver (`Path/Tool/FeedsSpeeds/`) that asks a list of providers and writes
the result to the Tool Controller. Its inputs are the ToolBit and the stock's Material. The
insert and material database becomes a provider.

The resolver is built for mills (diameter, flutes, chipload). Turning needs surface speed → G96
S and feed per rev → G99 F, on the Tool Controller's turning properties the addon already adds.

## 11. Tests

Every fact from the machine becomes a desk test. Tests live in the fork's `tests/`. The desk
tests need no FreeCAD: `pytest` from the repository root.

1. Unit tests: recognition, rounding and arc refit, direction, splitting, offsets, number
   format.
2. Property tests (Hypothesis): random line/arc contours stay connected and arc-consistent after
   rounding; no segment below the minimum; re-reading the `.CAM` gives the same events; the
   posted contour offset by R equals the path.
3. Golden files: reference parts → committed `.CAM`, header and setup sheet; diffs reviewed.
4. Converter model: cases from the machine-test results (event counts and numbers, offsets,
   arc directions).
5. FreeCAD integration (FreeCADCmd, few): `.FCStd` fixtures → contour → `.CAM`. Fixtures
   include fillets and chamfers on cones, a bore, a part the insert cannot reach, and a thread.

## 12. Risks

- Upstream changes its internals often; each merge can touch the base operation, the tool
  library and the simulator. Test 5 catches breaks.
- The Finish command, its toolbar button and the addon load in FreeCAD's GUI; its task panel
  has not been opened and tried by hand yet.
- If R differs between FreeCAD and the lathe, preview and cut disagree silently. The header
  and setup sheet are the only guard.
- CENTER under G40 is confirmed by round 3 (D1).
- Not yet tried on the lathe: an arc whose I and K do not land on the last decimal, so that the
  two ends are slightly different distances from the written centre.

## 13. Later

- **Sketch input**, once the solid route works: a closed profile on the XZ plane as the job's
  model. The finishing contour comes straight from the sketch elements; the profile is revolved
  internally for roughing, the reach check, simulation and stock.
- Finishing the inside contour (bores, G42) and Rear tool posts.
- Drill and bore cycles, G138, metric output, ignoring milled features automatically,
  pre-filling a Thread operation from a PartDesign Hole, feeds and speeds (§10), accuracy
  calibration with measured parts.
