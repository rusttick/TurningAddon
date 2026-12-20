# Audit of design2.md and plan2.md

What is open in the two documents: conflicts between them, and anything that would stop a stage once its lathe
tests are in. Each problem has a name, what it rests on, and a recommendation. Stages, steps and lathe tests are
called as `plan2.md` calls them. A name in brackets, such as (Tools), is a section of `design2.md`.

Nothing here is decided. A problem leaves this file when the two documents no longer have it.

## What each stage waits for

| Stage | Lathe tests | Decisions and designs it waits for |
|---|---|---|
| **Guard rails** | None | The tagged checkout. A fixture step. What neutral means. The package name. The order of post, host and kernel |
| **The tool** | None to start. **Tool research** uses **Holder codes**, **Threading tool, measured** and **Parting blade depth** | Holders in shared shape files. Fields that need later stages. The rear tool post |
| **The frame** | None | The rear tool post. Operations with no step |
| **The chuck** | None | How the user says what sticks out. Axial Min or a refusal. Where the chuck lives |
| **Left-hand tools** | **Tool types** and **Left-hand tool in the air**, then **Left-hand back shoulder**; **First left-hand part** at the end | The left-hand fallback. The mirror test |
| **The live centre** | None | The centre: job or operation |
| **One program** | **Deep thread**, for **Thread stores its program** | Its place in the order. A feed for each move. Operations with no step |
| **Layers** | None | Upstream fixes, merged or copied: the owner's. The rear tool post. The package name |
| **Peck drilling** | **Pecks as moves**; **Tool change watched**; the drill-cycle tests; later **Posted hole** and **Cycle hole beside its simulation** | It needs **The `Program` type**. Where the drill's numbers live |

**Pecks as moves**, **Left-hand tool in the air** and **Drill cycle, deeper hole** are at the end of the present
round's sheet, "if there is time". One that is not run costs the step it releases a round.

Each entry in the last column but the owner's is a problem below.

## Lathe gating

### Header lines and the cut-again rule

- **Problem.** "A step that changes a posted file is followed by a part cut again" also catches **Chuck in the
  header**, **Left-hand tool setting**, **Centre in the header** and **Drill and REF POSN in the header**. They add
  comment lines only. Read as written, that is four rounds at the lathe for no block the control runs.
- **Recommend.** The rule applies to a change in a block the control executes. A change in comments is reviewed in
  the golden file.

### The tagged checkout

- **Problem.** **Guard rails** "can be done beside the machine tests" only if the FreeCAD that posts for the lathe
  does not see the work. The checkout that makes it so is a footnote for the owner, after the last step.
- **Rests on.** The present round's two posted files are still to be posted, and the sheet's numbers are for the
  build of 2026-12-18.
- **Recommend.** Make it the first step of **Guard rails**, done before any other.

### Golden files before the turned part is cut

- **Problem.** **Golden files for every operation** fixes the output of Turn Face and Turn Groove. **Turned part**
  is the first cut of both, and may change the way into a face or the groove's last pass.
- **Recommend.** Write those two golden files after **Turned part** is back. The others do not wait.

### Thread stores its program before the deep thread

- **Problem.** **Deep thread** can change code, not only values: a control that drops the G00 after a thread, or a
  pull-out that drags through the thread. That is the way out that **Thread stores its program** rewrites.
- **Recommend.** That step comes after **Deep thread** is back.

### The left-hand fallback

- **Problem.** The fallback in **Left-hand tools**, the tool's own path with G40, covers one failure of three. If
  the control has no left-hand tool type, G42 and G40 are wrong by the same two nose radii in Z, and the fallback
  changes nothing.
- **Rests on.** Round 3 read the tip one radius toward the chuck of the nose's centre, for one tool type that was
  not recorded. (The machine) holds "G40 follows the nose's centre" as a fact for every type.
- **Recommend.** Write the three outcomes of **Left-hand tool in the air** into the plan, with what each sets:
  the tip on the tailstock side, nothing more to do; the tool taken for a right-hand one, a Z offset of two radii
  in **Left-hand tool setting**; G42 on the wrong side, the tool's own path with G40.

## Order of work

### One program before the stages that store things

- **Problem.** "**One program** can be done any time" and "**Peck drilling** needs **The tool** only" do not hold
  together.
- **Rests on.**
  - **Cycle as the operation's choice** needs the `Drill` step, and **Turn Peck Drill** needs `Moves`. Both are of
    **The `Program` type**.
  - **The `Workholding` type**, **Turn Rough, left-hand**, **Turn Finish, left-hand**, **Centre in `Workholding`**
    and **Turn Peck Drill** each add stored facts. The four header steps add lines to the post. Done before **One
    program**, each is written into the three old formats and the one post class, then written again.
  - **Drill and Part-off store moves** and **Turn Peck Drill** both claim the drill's golden file.
- **Recommend.** **Guard rails**, then **One program** up to **Made-from in the program**, then **The tool**, **The
  frame**, **The chuck**, **Left-hand tools**. **Peck drilling** after **The tool** and **The `Program` type**.
  The price: left-hand tools start later by the length of **One program**.

### A feed for each move

- **Problem.** A peck is three moves at two feeds. `Moves` (The program) is "rapids and feeds" with no feed of its
  own for a move, and **Turn Peck Drill** is "posted as its moves, as Turn Groove is".
- **Rests on.** `Passes` in `protolathe/cam.py` has one feed for the operation and must start with a rapid.
- **Recommend.** `Moves` holds a feed with each move. **The `Program` type** builds it so, and the writer learns it
  there, before **Turn Peck Drill**.

### The cutting zone refuses its own golden jobs

- **Problem.** **Cutting zone** is done when "a Turn Finish in bar that was never roughed is refused", with
  "golden files as they are". Three golden jobs are that case.
- **Rests on.** `c2_profile.CAM` and `c2_profile_tip.CAM` finish the whole contour from a bar 1.594 in across, down
  to 1.0: 0.30 in a side. `finish_faces.CAM` starts from raw stock too.

### Two steps of the chuck change roughing passes

- **Problem.** **Stocks that stick out** and **Axial Min follows the chuck** cannot both leave golden files as
  they are.
- **Rests on.** Axial Min starts at the stock's Z min today (`PathTurnBase.py`). A longer stock makes every
  roughing pass longer. Moving the start to the chuck's margin changes them again.

### A fixture step

- **Recommend, for the two problems above.** One step in **Guard rails**: every golden job has a bar that sticks
  out, is roughed before it is finished, and has its Axial Min set. One reviewed change of the golden files. After
  it **Cutting zone**, **Stocks that stick out** and **Axial Min follows the chuck** keep what their rows say.

### Fields that need later stages

- **Problem.** **The `Tool` type** builds `reach`, which (Tools) measures "on the framed outline". The frame comes
  a stage later. `Frame` (The nouns) is made from workholding, which comes a stage after that.
- **Recommend.** Reach is asked of a tool and a frame together; it is not a field of `Tool`. `Frame` takes the
  workholding when **The chuck** adds it, and the row of **The `Frame` type** says so.

### Decisions that come after the steps that need them

- **The rear tool post** is decided at **Dead code removed**. It shapes **The `Tool` type** and would be a third
  flip in **The `Frame` type**. Turn Face, Turn Rough, Turn Finish, Turn Thread and the post refuse a Rear tool
  today. Recommend: it goes in **Profile and Chamfer removed**.
- **The package name** is decided at **Pinned LibLathe**. **Layer test** before it and all of **Layers** depend on
  paths. Recommend: decide it before **Layer test**.
- **A neutral insert** is decided after **Left-hand tools**. **Refuse left-hand inserts** has to tell neutral from
  left on its first day. A direction of its own would also break "no operation has a direction field"
  (Operations). Recommend: decide it now; the reader is then written once.

## Designs that stop a step

### How the user says what sticks out

- **Problem.** (Workholding) puts the chuck on the stock's back end and leaves the stock's length to the user.
  The round stock's Height grows forward from the part's back end. To say "2 in sticks out" the user must also
  move its Placement. **The chuck** has no step for it.
- **Rests on.** `PathTurnStock.py`; the present sheet asks for a Height of the part plus 0.02 to face off.
- **Recommend.** A step before **The `Workholding` type**: the round stock takes how far it reaches behind the
  part and how much stands in front of it.

### Axial Min or a refusal

- **Problem.** (Operations) has Axial Min follow the chuck. (Workholding) and **Workholding check** refuse an
  operation that reaches the chuck, and tell the user to give the stock its length. With the default, no operation
  reaches it, so a stock as long as the part gets a short cut and no refusal.
- **Also.** The default roughs the whole bar that sticks out, down to the part's last size.
- **Recommend.** Axial Min starts at the part's back end, held clear of the chuck. An operation whose Axial Min
  had to be moved for the chuck says so in its panel and in the header.

### Where the chuck lives

- **Problem.** "A job names a chuck" and "copy it and change the sketch" do not say where a chuck is: a body in
  each document, or a file the addon keeps. **Chuck model** and **The `Workholding` type** cannot start without it.
- **Recommend.** A file, as a tool shape is, with the job holding its name. A cylinder 16 in across in every
  document would bury the part in the 3D view.

### Holders in shared shape files

- **Problem.** **Holders drawn** draws a holder into each shape file. The files are shared in ways a holder is not.
- **Rests on.**
  - `Iso_V` and `Iso_W` each serve a right-hand and a left-hand preset, by Rotation. A holder's other hand is a
    mirror, not a rotation.
  - `Iso_C` serves an outside holder and the boring bar.
  - (Tools) has one outline, and exempts the holder inside a bore but not the insert. The pieces need a label.
  - ISO C, D, M and S ship at Rotation 135°, which INSTALL.md gives as the left-hand angle, and as Tip Tangent.
- **Recommend.** **Tool research** also gives the shape's parameters, a hand for each of the 22 tools, and what
  becomes of the ISO presets: ready to use right-hand, or gone.

### What neutral means

- **Problem.** (Tools) reads the hand "from the outline", and plans a neutral insert as right-hand. Nothing says
  which outlines are neutral. **Refuse left-hand inserts** is tested with two presets.
- **Recommend.** A rule in (Tools), in angles of the two edges from the nose. The test runs all 22 presets against
  the hand **Tool research** gives each.

### Operations with no step

- **Turn Thread in a bore.** `threaded_length` in `protolathe/bore.py` calls `mirrored`, so the done-when of
  **Turn Groove through the frame** fails. Recommend: a step for it in **The frame**.
- **Turn Face with a left-hand tool.** **Refuse left-hand inserts** refuses it and no later step lifts it. (Operations)
  has Turn Face take "its side from the frame", which is then always the same side. Recommend: say that Turn Face
  is right-hand only.
- **Part-off.** (Operations) has it planned by LibLathe. (Layers) says LibLathe "plans no pass". Recommend: one
  sentence in (Layers) that names it as the exception, or a planner step.
- **Turn Long Thread.** (Operations) says it stores nothing of its own. Its module says the operation is the last
  thread. No step of **One program** or **Layers** names it. Recommend: a row in **Thread stores its program**.

### The mirror test

- **Problem.** (Tests) holds a left-hand program to the right-hand one in a mirror. (The frame) says what surrounds
  a cut does not mirror: air in front of one, bar and the chuck in front of the other. The ways in differ.
- **Recommend.** The test holds the passes, with the surroundings mirrored too. Ways are tested on their own.

### The centre: job or operation

- **Problem.** A centre is in for the whole job or not at all. "The stock's front face" is not said to be before
  or after facing.
- **Why now.** It decides whether `Workholding` belongs to the job or to the operation, in **The `Workholding`
  type**, two stages before the centre.
- **Recommend.** `Workholding` is made for an operation, from the stock as it finds it.

### Where the drill's numbers live

- **Problem.** (Tools, The drill) keeps the three numbers on the Tool Controller. **Maximum depth of cut** and
  **Drill from three numbers** put the flute length on the shape, and draw the ToolBit "from the same numbers".
- **Recommend.** On the ToolBit, which the Tool Controller holds. One copy.

## Words

- **reach** is how steeply a tool follows a surface in (Tools), how far it cuts beyond its reference point in
  (Words), and a check in (Checks). Recommend: "reach" for the distance, "follows" for the angles, "Collision" for
  the check.
- **front plane** is an operation's in (Operations) and (Words), and the job's in (Tools, Tool changes).
  Recommend: "the job's front plane" is defined in (Words) beside the other.
- **step** is a step of the path, a step of a program, a step of Turn Long Thread and a step of the plan.
  Recommend: a program has "blocks" or keeps "steps" alone; Turn Long Thread has "sections".
- **The way out of a bore** is given in the table of (Operations, Ways in and out) and listed as to be designed in
  (Open). One of them goes.
- **The simulator and the tool library** "stay as they are" in (Layers). **Maximum depth of cut** and **Cutting
  zone** change both.
- **The layers** give no order among post, host and kernel, and **Layer test** must encode one.
- **A missing Smallest Bore** warns (Checks). A missing maximum depth of cut refuses. One rule for both.
- **The live centre** "needs **The tool** and **The frame**" in the plan's order. It needs **The chuck**.
- **"From the operation's Mode"** (Where each variation is decided) is not how Turn Thread and Turn Groove know a
  bore: they go by the picked face.
