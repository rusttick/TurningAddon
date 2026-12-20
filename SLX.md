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
- Output is `.CAM` G-code only.
- Every cut with a nosed insert is posted as **part geometry** with G41/G42, roughing and facing included: the
  numbers in the file are the sizes cut, and the control applies the nose radius once. A tool with no nose
  radius is posted by its corner, with G40 and R 0 in the lathe's table.
- One operation for each job, as ISO 14649-12 divides turning: Turn Face, Turn Rough, Turn Finish, Turn Groove,
  Turn Thread, Turn Part-off. The addon's Profile and Chamfer are off the toolbar. Nothing needs their files: no
  older document is kept working, and they go in the step **Profile and Chamfer removed** of `doc/plan2.md`.
- The lathe knows a tool's number, type and nose radius, nothing else. The insert's shape lives
  in the FreeCAD ToolBit; FreeCAD checks what the insert can reach and simulates the cut.
- FreeCAD writes only the tool number (`Tn M06`). The user keeps the lathe tool table in step with
  FreeCAD. The file's header comments and a printed setup sheet state each tool's nose radius.
- Machine facts are settings in a machine profile. Machine tests change values, not the plan. The
  ones still open are in FreeCAD's machine editor too, through the post's property schema; a
  machine definition that does not hold one follows the profile.

## 2. Where the code lives

This repository, branch `slx`, forked from TurningAddon 6.1. Targets: FreeCAD 26.3.0, LibLathe
0.6.1, Python 3.13. The research notes and the machine-test results are kept separately.

```
protolathe/                plain Python, no FreeCAD import (new)
  contour.py               Line / Arc model, mm, double precision
  profile.py               closed outline → outside and inside contours; joins split edges
  insert.py                how steeply an insert goes down and up
  rough.py                 roughing and facing passes as surfaces
  stock.py                 the stock in the section plane: any outline as pieces for the engine, and what is left;
                           a tool's outline as convex pieces
  groove.py                a groove and the moves that cut it
  rounding.py              round vertices once, refit arc centres, I/K
  arcs.py                  long-arc split, minimum segment
  clip.py                  cut a contour down to an operation's limits
  offset.py                exact offset of lines and arcs (nose-centre path)
  faces.py                 some faces of a contour: the runs they make, where the nose fits, the way in
  bore.py                  working inside a bore: where a thread in it ends, the way out, the bar's room
  threads.py               a thread as one G138 block, or G92; the depth a class asks for; where a
                           thread on a diameter begins and ends
  thread_limits.py         limits of size of Unified and ISO metric threads, from the standards' formulas
  machine.py               machine profile: settings, values, sources
  cam.py                   .CAM writer: a program of finishing cuts, threads and tool paths
  converter.py             model of the control's .CAM → event conversion
PathTurnScripts/
  PathTurnSection.py       solid → exact contour (new)
  PathTurnFinish.py        "Finish" operation, with PathTurnFinishGui.py: the panel and its Faces page (new)
  PathTurnHelp.py          the panels' tooltips and the text at the bottom of each tab; PathTurnHelpGui.py
                           shows them, with the diagrams (new)
  PathTurnController.py    what a Tool Controller means to turning: its users, the settings that count, copies;
                           PathTurnControllerGui.py is its editor and the operations' Tool tab (new)
  PathTurnBore.py          checks of the insert and the bar inside a bore; the tool's smallest bore (new)
  PathTurnThread.py        Thread operation: thread face, passes, starts, plunge angle, with
                           PathTurnThreadGui.py (edited)
  PathTurnLongThread.py    a thread turned and cut a section at a time: the thread, and the keeper of the
                           operations that are its steps; with PathTurnLongThreadGui.py (new)
Gui/Resources/Diagrams/    the diagrams on the tabs; their dark lines take the theme's text colour (new)
posts/prototrak_post.py    the post processor FreeCAD's Post Process command runs (new)
Tools/make_shapes.py       builds insert shapes that are variants of a bundled one (new)
Tools/Shape/Iso_V.fcstd    35° rhombic insert, made by that script from Iso_D.fcstd (new)
Tools/Shape/Iso_W.fcstd    80° trigon insert, made the same way with an outline of its own (new)
Tools/Bit/vnmg_mvjnr.fctb  tool preset: VNMG in a right-hand 93° OD holder, set up for Finish (new)
PathTurnScripts/PathTurnCuts.py   what Turn Rough and Turn Face share: checks, stored passes (new)
PathTurnScripts/PathTurnRough.py  roughing, planned by protolathe/rough.py (rewritten)
PathTurnScripts/PathTurnFace*.py  facing, and its panel (new)
PathTurnScripts/PathTurnStock.py  the cylinder a lathe job has for stock, round the body; a new job's machine (new)
PathTurnScripts/PathTurnJobGui.py  FreeCAD's job editor with the machine's tab first (new)
PathTurnScripts/PathTurnChain.py  which stock an operation was computed from, and who is told when a cut changes (new)
PathTurnScripts/PathTurnStockPreview.py  the stock before and after any operation; any body as stock (edited)
PathTurnScripts/PathTurnSnap.py  the limit a point, edge or face of the model gives (new)
PathTurnScripts/PathTurnMachine*.py  explains a lathe in FreeCAD's machine editor (new)
PathTurnScripts/PathTurnGroove*.py  grooving from the groove's floor, and its panel (new)
Tools/Bit/wnmg_mwlnr.fctb  tool preset: WNMG in a right-hand 95° OD holder, set up for Finish (new)
Tools/Bit/ccmt_sclcr_bar.fctb  tool preset: CCMT in a right-hand 95° boring bar, set up for Finish (new)
Tools/Bit/vnmg_mvjnl.fctb  tool preset: VNMG in a left-hand 93° OD holder; no operation uses it yet (new)
Tools/Bit/wnmg_mwlnl.fctb  tool preset: WNMG in a left-hand 95° OD holder; no operation uses it yet (new)
Tools/Bit/a2_cutoff_022.fctb  tool preset: Kennametal A2 cut-off insert, 2.2 mm wide (new)
Tools/Bit/ntk3r.fctb       tool preset: Kennametal Top Notch NTK3R threading insert (new)
Tools/Shape/Threading_Laydown.fcstd  laydown threading insert: tooth, side face and shoulders, made by
                           make_shapes.py from Threading.fcstd (new)
Tools/Bit/laydown_16er_*.fctb  tool presets: 16ER A60, AG60, G60 and 1.5 ISO laydown inserts (new)
machines/TRAK_TRL_1630SX.fcm   FreeCAD machine definition for the job: XZ lathe, spindle 150–2500 RPM,
                           7.5 HP, manual tool change, inch output (new)
InitTurningAddon.py        registers the Finish command (edited)
package.xml                <machine> and <Postprocessor> entries for machines/ and posts/ (edited)
INSTALL.md                 every manual step from a clone to a first program (new)
doc/design2.md             the architecture: layers, the frame, the tool, the program (new)
doc/plan2.md               the order of work toward it (new)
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
- **Finishing.** The Finish operation cuts the outside contour or, with Mode at Internal, the
  inside one, toward the chuck, with a tool in the Front post.
  It clips the contour to its limits (diameters and depths), which must leave one connected
  stretch; adds a straight lead-in, and a lead-out if asked, continuing the contour's direction
  at each end; offsets the result by the nose radius; and runs the reach check (§5). It stores
  two things: `FinishProgram`, the part geometry of each cut with its approach and retract points, for the
  post; and `Path`, the nose-centre path, for display and simulation. The post reads
  `FinishProgram` and ignores `Path`. An operation that fails leaves both empty.
- **Finishing some faces.** With faces on the Faces page only those are cut, inside the limits; with none, the
  whole contour, the front face included. Neighbours are one cut. Others are cuts of their own, outside with
  the tool going along the stock between them and in a bore by way of its mouth. The profile is taken with one segment for
  each face, so two faces on one diameter are told apart. The faces follow the model. A face on the side Mode
  does not name, or on the back of the part, is refused by name.
  - **Way in.** A cut from the front of the part, the whole contour included, is fed in along Z from one nose radius and the
    Fed approach in front of the stock as it is there, faced or not, then turns onto the line the cut starts on, Lead-in before it: past the axis on a
    front face, outside the mouth of a bore. Any other, also one that a limit starts part way, is fed straight in along X, two nose radii plus the lead-in (0.5 mm at least) in front of the cut, then
    follows Z to it. The rapid stops one nose radius, the machine's Fed approach and whatever stock stands there
    short of that line: a step that roughing left, or all of the bar; in a bore 0.5 mm takes the place of the Fed approach.
  - **No rapid ends on a surface.** Where the control puts the nose when a rapid ends on the start of a G41 cut is
    not known: its centre there, or the nose already beside the cut. `test_way_in.py` reads the posted file both ways.
  - **Beside a wall that is not selected** the cut stops, or starts, where the nose touches the wall. A shoulder
    selected alone is reached along the diameter in front of it, at that diameter's own size.
  - **Way out.** One nose radius off the surface and back from what is behind the cut, then out.
- **Limits at a relief.** A final depth at the edge of a square relief ends the cut there: the
  relief's near wall faces the chuck and is left out.
- **In and out of a bore.** The tool enters along Z from in front of the part. After the cut it
  backs 0.5 mm off the surface, moves inward until it clears everything it cut by that much,
  leaves along Z, and only then moves aside.
- **Stock from operation to operation.** The stock an operation starts from is the job's stock less what every
  active turning operation before it in the job cuts. `StockBefore` in `PathTurnStockPreview.py` works it out with
  LibLathe's stock engine, from the same paths that are displayed, and `protolathe/stock.py` answers the planners:
  how far out material stands at a Z, how wide its hole is, where its front is.
  - **Any valid body is a stock.** A body turned about the spindle gives its own section, steps and holes
    included, curves in chords of 0.005 mm. Any other gives the envelope it sweeps as it turns, filled in to the
    axis: a hex bar is the cylinder across its corners. FreeCAD's own box round the model stands for the bar that
    fits it. The engine starts from one convex outline, so a stock is given to it as its bounding box with the
    pieces outside the outline cut off.
  - **Order.** The order in the job is the order at the lathe. An operation whose path changes touches the ones
    after it, so one recompute takes them all; so does moving, adding or removing one, and another stock
    (`PathTurnChain.py`). Each keeps the name of its cut (`TurnCut`) and what it started from (`TurnStockFrom`).
    The post refuses one whose marks no longer fit the job.
  - **An operation with no path stops the ones after it**, until it is put right or switched off.
  - **No rapid goes through material.** Every operation's path is run against its stock: the feeds cut, and a
    rapid that would take the insert through what is still there refuses the operation. The insert is drawn
    0.3 mm smaller for this, so that going straight out along a wall its own cut left leaning does not count.
  - **A bore needs its hole.** Rough, Finish, Groove and Thread in a bore are refused where the stock is solid, or
    where its hole is narrower than the tool's Smallest Bore or than the insert is wide. A hole made by hand is in
    the stock's body, or is Radial Min of a Turn Rough in Internal mode: that takes it off the stock for that
    operation and the ones after it.
- **Roughing.** `protolathe/rough.py` plans straight passes toward the chuck, each as the surface it leaves. A pass
  runs only where stock stands over it by more than 0.02 mm. Where there is air in front of that, down to the pass,
  the nose is fed straight down there from outside the stock, as into a recess; in a bore the pass cuts the air
  from the mouth instead. So a roughing that starts part-way along, at its Axial Max, takes up where one before it
  left off: it comes down in what that one cut, in front of its own limit if need be. Where bar still stands in
  front of its start it goes down a ramp, as far as the insert can, and is refused if the insert cannot.
  Every plain diameter gets a pass at its size plus Stock To Leave; between two of them the steps are equal and
  no deeper than Depth of Cut. The part is taken as a height over Z with the allowance on it, filled in where
  the insert's trailing edge, less 2 degrees (Sandvik's free cutting angle), cannot follow. With Enter Recesses
  (on) a pass goes into a recess down a ramp at that angle, from outside the stock and straight out again. Off,
  and in a bore, recesses are passed over. A groove with a Turn Groove operation is always left to it. The
  panel and the file's header say where more than the allowance is left. The bar behind the part is taken as
  solid at the part's last size. A bore is planned on its mirror image; its hole must be there already.
- **Facing.** Turn Face: passes toward the centre with G42, each at its own Z, from the stock's face as it is down
  to the part's face or, with a limit, to a shoulder. A pass to the centre ends at X0, as the control's manual does
  it; in a tube it ends in the hole.
- **Checks.** LibLathe sweeps the insert along every pass against the part. The holder is not checked; the
  panels say so.
- **A new job.** A job made in FreeCAD's GUI is given its machine where only one is saved, before its stock is made
  (`new_job` in `PathTurnStock.py`). Its editor has the tab with the machine first and opens on it
  (`PathTurnJobGui.py`); FreeCAD has it third, and opens on the stock.
- **Stock.** `PathTurnStock.py` gives a lathe job a cylinder exactly round the body, once: when the job is made, if its
  machine is a lathe or every saved machine is one; otherwise in the place of FreeCAD's default box, when the job
  gets a machine with X and Z and no Y, or else with its first turning tool or operation. A job that has operations, another
  stock, other allowances or a default stock in FreeCAD's preferences keeps what it has. The radius follows the body
  until it is changed, and the length and position, as one, until either is. On a lathe job FreeCAD's own Create Cylinder
  makes the same stock: its own is 1.41 times too large on a round part.
- **The outer limit** of Face, Rough, Finish and Part-off is the stock's diameter, and follows it, until it is
  changed. FreeCAD would take it once, from the display mesh, where a cylinder is a little too small.
- **Fed approach.** A rapid stops one nose radius plus 1 mm short of the stock and the rest is fed.
- **Grooves and thread reliefs.** Turn Groove takes the groove's floor, one cylinder face, outside or in a bore;
  `protolathe/groove.py` finds its walls. Plunges from the middle out, then a pass down each wall and along the
  floor. Z is the insert's corner nearest the chuck. It plunges from the stock as the operations before it leave it.
- **A groove in a bore** is planned on the bore's mirror image, from the bore as the operations before it leave
  it. The tool goes in and out along Z, 1 mm
  inside the narrowest place on its way. The insert is checked against both sides of the bore and the bar
  against its Smallest Bore. Not checked: the end of the bar against a blind bore's floor.
- **Radius check,** off unless the machine setting Radius check at tool changes is on. After each tool change, but
  for threads and drills, the tool goes to a point an inch clear of the stock under G40 and the program stops
  (M00). The nose centre is sent one radius beyond a round number, so the readout should show the same round number
  for every tool whose R in the lathe's table is right. At the lathe it did not show the expected numbers (round 4).
- **Threads.** The Thread operation holds the spec (§6). The post writes one G138 from its
  properties and ignores its path.
- **Posting.** The post is `prototrak_post.py`, which the machine definition names. The header's second line is
  the stock the file's first operation starts from: how far across, where its end is, and its hole. It posts Turn Rough, Turn
  Face and Turn Finish from the part geometry they stored, a Turn Thread operation as G138, Turn Groove as its
  corner's moves, and Drill and Part-off as the path they computed. A path is refused for a tool with a nose
  radius. The job's own settings decide the files: every active operation in
  one program, in order, with a tool change wherever the tool differs; or, with Split Output,
  one file per tool or per operation. Each file is a `.CAM` with a header: units and ABS 0,
  then a line per tool: its nose radius and compensation side, its thread, or, under G40, what
  its path is (the nose centre, or the reference point of a tool with R 0 in the lathe table).
- **Speed and feed** are the Tool Controller's: fixed RPM or constant surface speed with an RPM limit;
  feed per minute or per revolution. A turning tool's Tool Controller has one editor, opened from the
  job's tree, the job's editor or an operation's Tool tab, which shows the settings without changing
  them. The editor has only the fields that the operations using the tool take. They are stored in RPM, m/min, mm/min and mm; the editor shows and takes them in
  metric or inch units, starting with inch on an inch machine. No operation's path carries
  spindle commands. The post reads the Tool Controller and converts surface speed to ft/min for
  an inch program. The simulator reads it too and times each move from where the tool is, since
  surface speed and feed per revolution change with the diameter. A thread is cut at the fixed
  RPM, and is timed by its pitch.
- **Writing the files.** FreeCAD's Post Process dialog writes them, with the computer's own line
  ends. The control takes carriage return and line feed, or a line feed alone.
  The job needs exactly one work coordinate system selected (G54): FreeCAD lists the operations
  once per system, and the file carries none.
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
7. **Roughing and facing** are straight lines; grooves are straight moves, arcs chorded to 0.005 mm.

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
- **In a bore** every move is swept, the ones in and out included, against the near wall and
  against the far side of the bore.
- **The bar** is checked against one number, the **Smallest Bore** it enters, from its catalogue
  page. The Tool Controller keeps it and the operation's Tool tab shows it in Internal mode. From
  the cut to the far side there must be that much room all the way in, backing off included; a
  floor cut to the centre has only the bore's radius. With no number the operation warns and
  the file's header says `BAR NOT CHECKED AGAINST THE BORE`.
- **Not checked:** the OD holder, the bar's reach, chuck and machine travel.

What it refuses in practice: a tool rotated the wrong way for the cut, a contour that descends
more steeply than the insert's trailing edge allows (a thread relief, the back of a ball, a
chamfer facing the chuck). End the operation before that point with its depth limit.

## 6. Threads

The model holds plain cylinders. A helical thread is never modelled: the section would cut
through the teeth. The thread spec is the addon's Thread operation.

### The Thread operation

- **Thread Face** page: every thread is cut on a cylinder face of the model about the spindle
  axis, an outside diameter or a bore. Select it and click Add Faces, or select it before starting Turn Thread. An
  operation with no face is refused. Other faces may be added with it: the thread is cut on the largest
  cylinder among them, in a bore on the smallest, and the others only stretch the limits.
- **Operation** page, with a standard chosen:
  - Thread Size: the standard's size nearest the face, unless another is chosen.
  - Pitch: the standard's pitches (threads per inch, or mm), starting at the coarse pitch of
    that size.
  - Thread Class: 2A or 6g unless another is chosen. A class the face is no blank for is
    marked "face too large" or "face too small" (in a bore "bore"); choosing it warns, names the limits, and still posts.
  - A special thread: type a diameter as the size (inches for Imperial, mm for Metric) or a
    pitch the list lacks. It gets a class all the same: Unified by the UNS rule, metric by
    the formulas ISO 965's tables were made from.
- **Operation** page, with Custom: a typed pitch and a typed minor diameter. No class.
- **Operation** page, always, in the order the control uses them: plunge angle (default 29.5°),
  run-in (default 3 pitches), starts (default 1), passes (default 8), spring passes, and a
  line saying what the face gave, the thread's limits, the minor diameter it is cut to, how far the tool goes
  and where the thread's last full turn is.
- **Containment** page: Axial Max and Axial Min are the front and the back of the selected faces and follow
  the model; a depth typed here replaces the model's. The diameters are shown, not edited.
- **The threading tool's TipRadius** is the insert's tip radius. The depth of every thread of
  a standard rests on it.
- Thread limits: `protolathe/thread_limits.py` works them out, for any size and pitch of a
  standard.
  - Unified, by the formulas of ASME B1.1: number sizes and 1/4 to 6 in by sixteenths, 4 to
    80 threads per inch; classes 1A, 2A, 3A and 1B, 2B, 3B. A thread is named with its series:
    UNC, UNF, UNEF, UN, or UNS for one in no standard series.
  - ISO metric, by ISO 965-1: M1 to M300 at the pitches its tables give each diameter range;
    classes 4h, 4g6g, 6h, 6g, 8g and 5H, 6H, 7H, 6G. The grade 6 tolerance tables are held;
    other grades are four preferred numbers apart.
  - Checked against the 600 rows of FreeCAD's CAM thread tables: the same to the tables' last
    place, but for 16 rows that are wrong there (`tests/freecad/test_thread_limits.py`).
    Those rows do not reach classes 1A, 1B, 4h, 6h, 8g, 5H, 7H and 6G, pitches of 5.5 mm and
    over for external threads, or pitches of 4 mm and over above M90. Check a thread you rely
    on there against the standard once.
- The operation's own check must pass before it is posted: see "Where a thread ends".

### OD (external) thread

1. **Model the blank.** Draw the threaded length as a plain cylinder at the diameter you will
   turn, inside the class's major limits (0.9830–0.9980 for 1-8 2A). A lead-in chamfer is
   optional. Draw it and any relief groove as real geometry. A relief is best deeper than
   the minor diameter the thread is cut to, which a sharp insert puts under the class's own: a shallower
   one is cut into by the tip.
2. **Finish** turns it as modelled.
3. **Thread operation:** select the cylinder's face; choose the pitch and the class; tool,
   passes, spring passes, plunge angle.

What the face gives:

- **Diameters:** the face is the major diameter, written as XB. The minor, written as XM, is
  what brings the pitch diameter to the middle of the class with the tool's insert: the pitch
  diameter, less 0.866 pitch, plus twice the tip radius. So 1-8 UNC-2A, pitch diameter
  0.9100–0.9168, is cut to 0.8091 by a tip of radius 0.002 and to 0.8366 by one of 0.0157.
- A face the model no longer has stops the operation with a base geometry error. Select it
  again.

### Where a thread ends

The limits say it, and nothing else: no relief is looked for, and there is no option for a thread that ends in
material.

- **Axial Min is how far the tool may go.** Its chuck side stops there. Its tip is sent short of that by the
  tool's reach toward the chuck (`reach`: its outline, where it is widest on that side) and by what the control
  may add to the stroke (§9). That is Z END, `stroke` in `PathTurnThread.py`. The thread's last full turn is
  there, in a relief or in material alike.
- **Axial Max is the front.** Z BEGIN is the run-in in front of it.
- **The limits start as the selected faces'**: their front and their back, and they follow the model. Two things
  move the back. A shoulder standing there: the limit starts 0.1 mm in front of it. A bore that goes through the
  part: the tip runs out of the back by Run-out, 1 pitch unless changed, and the tool farther.
- **To run into a relief,** add the relief's faces, or type Axial Min. With the cylinder alone the tool stops at
  the cylinder's end and the thread one reach in front of it. A typed limit is taken as it is: 0.001 in in front
  of a shoulder is allowed, on it is not.
- **One check.** Between Axial Min and the start of the thread nothing may stand above the thread face: in the
  part (`standing` in `protolathe/threads.py`), and in the stock as the operations before leave it, more than
  0.5 mm above the face, which is more than roughing leaves. What roughing left on a shoulder of the part just
  behind the limit is the shoulder's. In a bore it is the same the other way round: nothing narrower than the
  bore. LibLathe then sweeps the whole insert along the deepest pass against the part, free to cut what lies
  between its tip's end and Axial Min. Only the tool's outline is known: its holder is not.
- **At the lathe** each pass feeds to Z END and rapids 0.050 in straight out (manual 8.7). Where that is in
  material the thread ends in a run-out no deeper than its root, which this control lets fade (round 5). The
  file's header then says `RUNS OUT AT Z…, NO RELIEF`. A relief shallower than the thread is cut into by the tip.
- **The file is for the tool's tip.** The header gives each threading tool's reach: touch its chuck side on the
  face of the stock and set Z to plus that. Entered as 0, every thread ends and starts that much farther from the
  chuck than the file says.

### The insert against the thread

- A tool's tooth is as tall as its lowest shoulder (`tooth_height`): the top of a plain triangle, the shoulders
  of a laydown insert. A thread deeper than that is refused: the shoulders would cut the crests away.
- A full-profile insert (a laydown insert with **FullProfilePitch**) cuts one pitch and is refused on another.
  Its shoulders top the crests: they leave the major diameter at the minor it is cut to plus twice its tooth
  height, in a bore the minor at the major less that. The panel and the header say what that is, and the panel
  whether it is in the class.

### A long thread, in sections

For a thread on a part too long and thin to turn in one go: Turn Long Thread. The bar is turned down one section
at a time and the thread is cut after each, so what is cut is never far from bar at its full size.

- **One operation, many steps.** FreeCAD gives an operation one tool, and the stock, the simulator and the post
  follow that. So Turn Long Thread is the thread itself, cut to its end as Turn Thread cuts it, and its steps are
  operations of their own, which it keeps in the job just before itself: for each section a Turn Rough and a Turn
  Finish between two depths, and for each but the last a Turn Thread with its own Axial Min. `sync` makes them
  what the settings ask for, whenever a field of the panel changes; a step that is there is kept and set right. The
  operation refuses to run while they differ. Another operation put among them stays where it is.
- **Sections** (`sections` in `protolathe/threads.py`) are Section length long, counted from the front of the thread
  face to its back. A rest shorter than a quarter of a section goes to the last one.
- **Where a section's cuts end.** Roughing stops with the insert's tip at the section's end. Finishing stops its
  nose's centre one nose radius short of that, inside what roughing cleared; the next section's finishing cut starts
  in front of it and takes the corner. The last finishing cut goes up the part's shoulder, if the face ends at one.
- **Where a partial thread ends:** its Axial Min is the section's end plus the corner the turning inserts leave in
  front of the bar, which is as wide as the larger nose. The tool goes that far and its thread ends one reach in
  front of it. A section must add three pitches of thread.
- **The same groove.** Every thread has the last one's Z BEGIN, RPM, passes and diameters; only Z END differs, and
  the control cuts each in the groove of the one before (cut by the user, 2026-12-18, the operations set up by
  hand). The threading tool is changed for every section: what it is off by along Z when it comes back, it takes
  off one flank.
- **Not turned by the sections:** anything behind the thread face. A relief there is a Turn Groove's, placed
  between the last step and the operation, and its faces are added to the thread's for the tool to run into it.

### ID (internal) thread

1. **Model the bore** as a plain cylinder at the diameter you will bore, inside the class's
   minor limits (0.8650–0.8900 for 1-8 2B). A PartDesign Hole with Threaded on and Model thread
   off does this: it cuts the tap-drill diameter (22.25 mm for 1-8 UNC).
2. **Thread operation** on the bore's face, with a threading tool whose Mode is Internal. The
   bore must be open at the front of the part.

What the face gives:

- **Diameters:** the bore is the minor diameter, XM. The major, XB, is what brings the pitch
  diameter to the middle of the class: the pitch diameter, plus 0.866 pitch, less twice the tip
  radius. So 1-8 UNC-2B, pitch diameter 0.9188–0.9276, is cut to 1.0118 by a tip of radius
  0.0098.
- **Size and class:** the size whose bore is nearest the face's; class 2B or 6H unless chosen. A
  bore outside the class's minor limits warns, and posts.
- **Tip radius:** a tip too blunt for a bolt's crest to clear warns, names the largest radius
  that does (0.0105 for 1-8 2B), and posts.
- **Through bore:** the thread runs past the back of the part by **Run-out**, 1 pitch unless
  changed, and the tool by its reach more: Axial Min is behind the part.
- **Blind bore, or a step behind the thread:** as outside. The tool stops 0.1 mm in front of the floor, or
  where the limit is typed.
- **Custom:** a typed pitch and a typed major diameter.

The tool enters and leaves along Z, 0.050 in inside the narrowest place on its way, which is
also how far the control pulls out between passes (manual 8.7). The checks are Finish's for a
bore (§5): the insert on every move, against the near wall and the far side, and the bar's
Smallest Bore. Not checked: the front end of the bar against the floor of a blind bore. The
header says so, and says how far a thread runs past the back.

Left-hand and tapered threads are not supported.

### What reaches the file

A rapid to beside the stock at Z BEGIN, by way of a point in front of it where the thread starts behind its front, and
one to a clearance outside the major diameter (for a bore: to inside it, by way of a point in front of the part), then G138, the control's
custom thread: `XB XE` major diameter, `ZB` where the tip starts, `XM` minor diameter, `ZE` where the tip stops,
`PI` pitch, `NP`/`SP` passes and spring passes, `A` plunge angle, `SI1` outside / `SI0` inside,
`ST` starts, `S` RPM, `T` tool, then the same rapids back out. The program sets the depth; the control
divides it into passes. G138 needs the control's Advanced Features Option.

- The header names the thread and its class, the two diameters and the tip radius, then how the tool is zeroed
  and how far it goes, then the class's major and pitch diameter limits: what the thread is gauged against.
- G137, the standard thread, is not written: the control works its depth out from the pitch,
  which no class can ask for.
- G92 is the other cycle that sets the depth, with one X for each pass. `thread_cycle` in the
  machine profile switches to it. It carries no plunge angle, spring passes or starts: the
  control gives it 29.5°, one and one, and a thread asking for anything else is refused. It has
  no word for the side either, so an internal thread is refused.
- Fit still wants a gauge or wires: tool offsets and deflection move the result.

The operation's path is LibLathe's passes, or in a bore the fork's own: LibLathe threads outsides
only. It is for display; the control plans its own passes.

## 7. Compensation and tools

The control maps G40 → CENTER, G41 → LEFT, G42 → RIGHT. LEFT and RIGHT move the tool by R either
side of CENTER. CENTER puts the centre of the nose on the programmed path: with R 0.25 the tip went
0.25 deeper in X and Z than with R 0 (round 3).

- **ToolBits:** turning inserts use the compensation reference **Tip centre**, and their
  `TipRadius` is the R in the lathe tool table. A grooving tool has R 0 in the lathe table, so
  its programmed point is the ToolBit's reference corner.
- **Finishing:** G41 for OD work toward the chuck, G42 for ID work toward the chuck. The
  header comment prints, for example, `T10 NOSE R0.0313 G41 OD` or `T15 NOSE R0.0157 G42 ID`;
  the operator checks it against the tool table.
- **Roughing and facing:** as finishing. Toward the chuck G41 outside and G42 in a bore; toward the centre G42.
- **One G40 after the last of a run of cuts** by one tool on one side, whichever operations they belong to. On the
  ProtoTRAK a rapid becomes a POSITION event, which has no tool offset, so nothing needs cancelling between passes:
  parts cut that way came out to size (round 5). A control that applies the offset to rapids too would put the nose R
  closer to the part on the way back, since left and right go by the direction of travel. For one, the machine
  setting G40 after every pass (off) writes a G40 before every rapid out of a pass; it is on the Post Process dialog's
  Options tab too, for one file. Only `cam.py` reads it, so nothing has to be recomputed. Sources: `PathTurnRough.py`.
- **Grooving:** G40 and R 0: the file gives the insert's corner.
- On a straight cut R then cancels out, but not at the start of a pass, nor on a wall that faces the chuck, a
  taper or an arc. R in the lathe's table is the operator's to set; the header lists it for each tool.
- The only way FreeCAD and the lathe can disagree is R itself: the ToolBit against the lathe's
  table.
- **Where FreeCAD applies the nose radius** (the machine setting Nose radius applied by) the same cuts are written as
  the path of the point that G40 follows, with G40: the tip's, or the nose centre's. `_tool_path` in `cam.py` offsets
  the part geometry by R and moves it to that point, so lines stay lines and arcs arcs; slivers where two edges are
  not quite tangent are taken up by their neighbours. For the tip, straight cuts still read as the sizes cut. The
  stored operations, what FreeCAD shows and the checks do not change. The header says whose path it is, and that
  another insert radius needs another file. It is the way out if G41 turns out not to cut the programmed size.

## 8. Preview

- The Finish operation's path is the nose-centre path in straight moves, so FreeCAD's path
  display, the addon's simulator (insert shape, stock removal) and its stock guide take it as
  they take any turning operation.
- The simulator's turning profile engine and the panels' stock guide start from any stock body's outline. The grid
  engine takes a complete cylinder only.
- A thread is shown as rings, one per pitch, on one grid for all its passes: what its helix makes of
  one section plane. Depth, flanks, crests and pitch diameter are true. The helix, the starts and
  what is left where a thread ends in material are not shown. The passes are equal steps; the
  control plans its own. The turning profile engine and the panels' stock guide cut them, the grid
  engine does not.
- The simulator starts with the turning profile engine, which cuts the 2D profile and turns it into a
  solid for display. The grid engine is far slower. A choice in the engine box is remembered.
- A test checks that every feed position of the path is one nose radius from the stored part
  geometry, so what is previewed is what is posted.
- Roughing, facing and finishing passes are shown one nose radius from the surfaces that are posted. A test takes
  the posted file, works out where the nose goes as the lathe does, and checks it against the part.

## 9. Machine profile (current values)

- Units word: always G20 or G21; G21 switches the control to mm (round 2).
- Line ends: carriage return and line feed, or a line feed alone (round 3).
- Repeated words, with the machine definition's Duplicate Parameters off: an X or Z that stays the same is left out of
  a G00 or G01, a feed and a compensation are said once, a rapid to where the tool is and the G00 back to where a
  thread ended are not written. Everything is said again after a tool change and a thread, and an arc always gives
  its X and Z. The events are the same as with everything written out, which a test checks. Parts
  have been cut that way, with X or Z left out beside G41 and G42 too (round 4).
- A repeated G00 or G01 may be left out (Duplicate Commands): parts have been cut that way (round 4).
- M00 stops until GO and shows 15 characters of the comment in its block (round 4).
- Decimals: the control reads 4 in inch and 3 in mm, decimal point always (manual). The machine
  definition asks for 4; the Post Process dialog's axis and feed precision can ask for fewer,
  and more than the control reads is refused. Feed per minute always has one decimal.
- G00 followed by a feed makes no event; it becomes that event's begin point (round 1).
- Arcs: G02 = clockwise seen from above, operator at the bottom (round 1). I and K are radius
  increments (round 1). Largest arc per block: 120° (§4, rule 4).
- Compensation: operations store the side of the travel the tool is on, left or right, seen from above. The post
  writes the control's word for it: left is G41 here (round 2), G42 on a Fanuc or Haas, where G02 and G03 are
  the other way round too. One setting, `seen_from_above`, decides both; the machine editor does not show it,
  because a wrong one puts the tool in the part.
- G40 follows the nose centre (round 3 D1, read off the DRO; other owners of this control report the same).
  Cuts made with G41 agree with it (round 4). A setting, shown in the machine editor. On a control where it follows the tip the radius
  check is left out, and where FreeCAD applies the nose radius the file holds the tip's path.
- Nose radius applied by: the control, with G41 and G42: a diameter, a face and two tapers (round 4) and arcs both
  ways (round 5) came out to size. FreeCAD is the other choice (§7).
- The spindle: the control does not start it or choose its direction from a program (manual 4.12). The operator
  does, with FWD or REV.
- Minimum segment: 0.0005 in. 0.0003 ran under G41 (round 3), 0.0002 failed (round 2).
- Comments: 9 visible characters including the block's N number (round 2).
- Block numbers: on, from N10 in tens, in the machine definition, so each event's comment field
  names its block. The Post Process dialog's line-number options turn them off or renumber them.
- Speed and feed: G96 S (surface speed), G97 S (RPM), G99 F (per rev), G98 F (per min)
  (round 2). Feed limits 0.1–99.9 in/min, 0.001–0.099 in/rev (manual).
- Threads: G138 with XM (manual); G137 loaded and showed SI1 as outside (round 2); SI0 is
  inside. A 3/4-20 UNEF-2A cut with G138 came out within its class (round 5). G92 has not been loaded.
  Right-hand only until tested.
- Thread end: a pass cut at a plunge angle is taken to run past Z END by the thread depth times
  the tangent of the angle. Not known: the end of the thread cut in round 5 was not measured.
- A thread with no relief fades out: it keeps its shape and gets shallower until it is gone (round 5: 20 threads per
  inch, 0.035 deep, 1000 RPM).
- Inside threads pull out toward the axis (round 3).
- How far a thread pulls out: the manual says 0.050 in. Whether that is from the pass or from the surface is not
  known; from the pass, a deeper thread is not cleared. Two settings, outside and inside, 0.050 in both: the header
  and the Turn Thread panel say to air run a thread that is deeper. Not measured outside: the thread cut in round 5 was 0.035 deep.
- Arc following error (service code 129): 0.005014 in. For accuracy work, not the emitter.

**In FreeCAD's machine editor.** The settings with a label are on the Postprocessor tab, through the post's
property schema. `PathTurnMachineGui.py` lays them out with their explanation and a Reset; a setting at the
addon's value is not stored, so it follows the addon. FreeCAD's own settings for every post are marked internal,
because this post reads none. Options, axes and toolheads get an introduction and tooltips, and what the post does
not use is hidden. A machine with another post looks as FreeCAD made it. The text is in `PathTurnMachineHelp.py`, and
what a setting does and how far it is proven stand beside its value in `protolathe/machine.py`: change them with it.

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
3. Golden files: reference parts → committed `.CAM` with its header; diffs reviewed.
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
- Turn Rough cuts the full length of the stock unless its limits stop it, and nothing checks the chuck. Set
  its final depth.
- The stock is known through the displayed paths and the insert's outline, with arcs as chords: to about 0.005 mm.
  A body that is not turned counts as solid inside its envelope, so a hole in a square bar is not seen.
- Nothing planned from the stock an earlier operation left has been cut: the first of each kind is a test cut.
- A pull-out shorter than the thread is deep would drag the tool back through it (§9). Air run the
  first inside thread, and any the header names, and treat it as a test cut.
- After a thread the control ends at the major diameter at Z BEGIN, and a G00 back to where the one before the thread
  went makes no event (round 3 D5). So the G00 after an outside thread goes farther out, beside the stock, where its events are
  expected to show one more POSITION. If the control drops every G00 after a thread, the next move still starts from the thread: not
  opened at the lathe yet.
- No inside thread has been cut, only air-run, and no outside one deeper than 0.035 in.

## 13. Later

- **Sketch input**, once the solid route works: a closed profile on the XZ plane as the job's
  model. The finishing contour comes straight from the sketch elements; the profile is revolved
  internally for roughing, the reach check, simulation and stock.
- Rear tool posts.
- The printed setup sheet: XZ drawing with N numbers, block table, tool list.
- Drill and bore cycles, metric output, ignoring milled features automatically,
  pre-filling a Thread operation from a PartDesign Hole, feeds and speeds (§10), accuracy
  calibration with measured parts.
