# Installing from a clone

Every manual step between cloning this repository and cutting a first program. Needs FreeCAD
26.3.0 (Python 3.13).

FreeCAD keeps its per-user files in one folder, called `<data>` below. FreeCAD's Python console
prints it with `FreeCAD.getUserAppDataDir()`. On macOS it is
`~/Library/Application Support/FreeCAD/v26-3/`.

## 1. Remove the upstream Turning Addon

This fork uses the same module and command names, so only one of the two can be installed. If
`<data>/Mod/` holds a Turning Addon from the Addon Manager, uninstall it there first.

## 2. Put the clone where FreeCAD looks

Link (or copy) the clone into `<data>/Mod/` under the name `TurningAddon`:

    ln -s /path/to/your/clone "<data>/Mod/TurningAddon"

With a link, FreeCAD runs whatever is in the clone, uncommitted edits included. Restart FreeCAD
after the clone changes: it keeps the code it loaded at start, and a half-updated addon fails in
odd ways.

## 3. Install LibLathe 0.6.1

Into the folder where FreeCAD keeps add-on Python packages, with FreeCAD's own Python:

    <FreeCAD's python> -m pip install --no-deps --target "<data>/AdditionalPythonPackages/py313" liblathe==0.6.1

On macOS FreeCAD's Python is `/Applications/FreeCAD.app/Contents/Resources/bin/python`. The
addon's other dependencies, numpy and packaging, come with FreeCAD.

## 4. Restart FreeCAD and check it loaded

- The Report view shows `Turning Addon: using LibLathe 0.6.1 from …`.
- The CAM workbench has a **Turning Addon** toolbar, and it includes **Turn Finish**.

## 5. Add the machine

A job needs a machine, and FreeCAD's job editor lists only machines saved in your own
`<data>/CamAssets/Machines/` folder. The addon ships the definition as a template:

1. Preferences, CAM, **Assets** page. Under **Machines** press **Add**.
2. In the machine editor's **Template** list open the **TurningAddon** folder and pick
   **TRAK TRL 1630SX**.
3. Type the name again, **TRAK TRL 1630SX**: FreeCAD calls a machine made from a template New Machine.
4. **Save**.

The machine is a 2-axis lathe with a 150–2500 RPM spindle, manual tool change and inch output,
and it names the post processor, `prototrak`, which the addon also ships.

To change it later, select it on the Assets page and edit it. The editor explains itself for a lathe with this
post: each tab says what counts on it, and what this post does not use is hidden.

- **Postprocessor** tab: how the control behaves. Each setting says what it does, how to find the right value
  at the lathe and how sure the addon's own is. A changed one is marked, stays when the addon is updated, and has
  a Reset.
- **Options** tab: units, block numbers, decimals and what is left out of a block.
- **Toolheads** tab: the RPM limits.

Recompute the job after a change.

After updating the clone, compare your saved machine with the template: a machine saved from an
older template keeps its old settings. Delete it on the Assets page and add it again.

## 6. Make a job

1. Create the job on the turned solid. FreeCAD asks for a tool; pick any from its own list,
   such as the default end mill. Turning tools are added afterwards.
2. The job's editor opens on its first tab, **Output**, which has the machine. Where **TRAK TRL 1630SX** is the only
   machine saved on the computer it is chosen already; otherwise choose it. The stock, on the **Setup** tab, is a
   cylinder exactly round the part: from the start where every saved machine is a lathe, and otherwise once the
   lathe is chosen.
3. Set the stock to your bar, on the same editor: **Radius** is half the bar's diameter, and a longer **Height** adds
   to the front, for Turn Face. What you type stays. What you leave follows the part when the model changes, and the
   refresh button beside the stock's type makes all of it follow again.

   Any body can be the stock instead: a tube, a blank with a hole drilled by hand, a part from an earlier set-up.
   Draw it, and choose **Use Existing Solid** as the stock's type. The stock is what is in the chuck when the
   program starts: every operation is planned from it.
4. On the job's Output tab leave exactly one work coordinate system selected (G54). The lathe
   has none and the posted file carries none, but FreeCAD lists the operations once per system.

## 7. Add turning tools to the job

Turning tools come from the addon's own library, not from FreeCAD's tool selector.

1. Press **Turning Tool Library** on the Turning Addon toolbar.
2. Choose a library, or make one with **New library**.
3. **New ToolBit**, choose a shape, set its values and **Create ToolBit**. Give it the tool's
   number on the lathe.
4. Select the tool, select the job, and press **Add to job**.
5. Delete the end mill's Tool Controller from the job if you don't want it there.

The shapes on offer:

- **VNMG in MVJNR**: a 35° insert as it sits in a right-hand 93° OD holder, already set up for
  Turn Finish. Check its size and nose radius against your insert.
- **WNMG in MWLNR**: an 80° trigon insert as it sits in a right-hand 95° OD holder, already set
  up for Turn Finish. Check its size and nose radius against your insert.
- **VNMG in MVJNL** and **WNMG in MWLNL**: the same two inserts in the left-hand holders, which
  cut away from the chuck. No operation cuts that way yet: Turn Finish refuses them, and Turn Rough
  may plan passes toward the chuck with one. Do not post those.
- **CCMT in SCLCR bar**: an 80° insert as it sits in a right-hand 95° boring bar, already set
  up for Turn Finish in Internal mode. Check its size and nose radius against your insert.
- **A2 cut-off 2.2 mm**: a Kennametal A2 cut-off insert (A2022N00), 2.2 mm wide with 0.2 mm corners, for
  Turn Groove and Part-off. Set **Length** to what your blade reaches.
- **NTK3R threading**: a Kennametal Top Notch insert for 10 to 44 threads per inch, with its tip radius,
  0.075 mm. Set **Width** to the width of its tooth.
- **16ER A60, AG60, G60 and 1.5 ISO laydown**: threading inserts that lie flat, drawn as they are: a tooth, the
  insert's side face on the chuck side, and shoulders beside the tooth. Their sizes are a catalogue's (ISO 13399 PDX,
  PDY and RE); check them against your insert. The 1.5 ISO is a full-profile insert: it cuts that pitch only, and
  its shoulders top the crests.
- **ISO C, D, M, S, T**: 80°, 55°, 86°, square and triangular inserts. They come pointing at
  the chuck and positioned by their tip tangent; set them up as below.
- **Grooving**, **Threading**, **Drill**, and three free-form **Custom** shapes.

Turn Face, Turn Rough and Turn Finish refuse a tool that is not set up for them. In the ToolBit:

- **ToolPost:** Front.
- **Compensation:** Tip centre.
- **Rotation:** the way the insert's body points, away from the cut: 0° is toward +Z and 90°
  toward +X. For a right-hand OD holder it is 180° minus the holder's angle, minus half the
  insert's corner angle: 45° for an 80° insert (C or W) in a 95° holder, 69.5° for a 35° insert
  in a 93° holder. For a right-hand boring bar it is the same number below zero: -45° for an 80°
  insert in a 95° bar. For a left-hand OD holder it is 180° minus the right-hand holder's: 135°
  and 110.5°. The ISO shapes' default, 135°, points at the chuck.
- **TipRadius:** the same nose radius as the tool's R in the lathe's tool table.

A boring bar needs one number more, which belongs to the Tool Controller: **Smallest bore**, the
smallest bore diameter its catalogue page allows. At 0 the bar is not checked, and the posted file
says so.

A grooving tool has none of these settings. **Width** must be the insert's real width. At the lathe
touch off its corner **nearest the chuck**, because the posted Z is for that one, and give it R 0 in
the tool table.

A threading tool needs **Mode**, Internal for a bar that threads bores and External otherwise, and
**TipRadius**, the radius of the insert's tip. An internal one also needs **Smallest bore**, as a
boring bar does. Turn Thread works out how deep to cut from the TipRadius, so a thread comes out
loose or tight if it is wrong. The bundled Threading tool's 0.05 mm is a placeholder.

Its **Width** matters as much: the tool's shape is what keeps it off a shoulder. Turn Thread stops the tool's chuck
side at Axial Min and its tip short of that by what the shape reaches toward the chuck: half the Width of the plain
Threading tool, the side face of a laydown insert. The bundled 8 mm is a placeholder. A thread deeper than the
tooth is tall is refused.

**Zero a threading tool on its chuck side.** The posted file is for the tool's tip. Touch the tool's chuck side on
the face of the stock and set Z to **plus the tool's reach**, not 0: the tip is then that far in front of the
face. The file's header gives the number for each threading tool, as `T3 ZERO: TOUCH ITS CHUCK SIDE ON THE FACE,
SET Z +0.0550`. Set to 0, every thread starts and ends that much farther from the chuck than the file says.

## 8. Set speed and feed

A tool's speed and feed are in its Tool Controller, with its name, number and smallest bore. Open it
by double-clicking it in the job's tree, or with **Edit Tool Controller** on an operation's **Tool**
tab. All the operations that use it change with it; the editor names them.

- **Units:** inch (ft/min, in/min, in/rev) or metric (m/min, mm/min, mm/rev).
- **Speed:** Constant Surface Speed, with the surface speed and the RPM it may not exceed; or
  Fixed RPM, with the spindle speed.
- **Feed:** Per revolution or Per minute, with its value.

The editor shows only what the tool's operations use: a drill has a fixed RPM and a feed per minute,
and a thread a fixed RPM alone, since it advances one pitch per revolution.

To rough and finish with one insert at different speeds, press **Copy for This Operation** on the
Tool tab of one of them. Both Tool Controllers have the tool's number, and no tool change is posted
between them.

## 9. Post a program

The usual order in a job is Turn Face, Turn Rough, Turn Groove, Turn Finish, Turn Thread, Turn Part-off.

**Each operation starts from the stock that the ones before it in the job leave.** The order in the job is the order
at the lathe.

- A second Turn Rough cuts only what the first left. Turn Face after another Turn Face finds nothing to cut.
- An operation whose rapid moves would go through material that is still there is refused: rough first.
- Work in a bore needs the hole to be there: drilled or bored by operations before it, or in the stock itself. For a
  hole made by hand, give the job a stock that has it, or set **Radial Min** on a Turn Rough in Internal mode.
- An operation with an error stops the ones after it. Clear the error, or switch the operation off.
- After changing, moving or switching off an operation, recompute the job. The ones after it are computed again
  with it, and Post Process refuses any that were not.

- **Turn Face** brings the end of the bar to the part's face. If you face by hand, leave it out and make the stock
  end at the part's face.
- **Turn Rough** leaves its **Stock To Leave** for Turn Finish, and cuts the whole length of the stock unless its
  final depth says otherwise. Keep it clear of the chuck. Its panel says where the insert did not reach.
- **Turn Groove** takes the floor of one groove, selected on the model, outside or in a bore. For a bore the
  grooving ToolBit's **Mode** must be Internal and its Tool Controller needs **Smallest bore**; bore the hole
  before it. Recompute Turn Rough after adding
  one: it then leaves that groove alone.
- **Turn Finish** cuts the whole outside, the front face included, or only the faces you give it. Select them in the
  3D view (Ctrl for several) before starting it, or add them on its **Faces** tab. To leave the front face alone, add
  all the others. Faces on both sides of a groove are cut in one operation. Rough them first: between faces the tool
  only clears what Turn Rough leaves. It is refused where the insert cannot follow.

The arrows on that tab take a limit from any point, edge or face you click, in Turn Face and Turn Rough too. The
number is copied: set it again if the model changes there.

- **Turn Thread** takes the cylinder to thread, selected on the model. Its limits on the **Containment** tab start
  as that face's front and back.
  - **Axial Min is how far the tool may go.** The thread ends in front of it by the tool's reach, in a relief or in
    material alike; the line on the Operation tab says where. Beside a shoulder the limit starts 0.1 mm in front of
    the shoulder. A typed limit is taken as it is.
  - To let the tool run on into a relief, select the relief's faces with the cylinder, or type Axial Min.
  - It is refused where anything stands above the thread face between Axial Min and the start: a shoulder of the
    part, or stock that was not turned down, more than 0.5 mm over the face. Turn the blank to size first.
  - The thread starts the **Run-in** in front of Axial Max.
- **Turn Long Thread** is for a thread on a part too thin to turn in one go. It needs a threading tool and a turning
  insert in the job, and no Turn Rough or Turn Finish of its own.
  1. Select the thread's face and start it. Set the thread as in Turn Thread.
  2. Set **Section length**, the **Roughing tool** and the **Finishing tool**. One insert for both saves a tool change
     a section. The line at the bottom says where each section and each partial thread ends.
  3. A partial thread's tool goes as far as the corner the turning insert leaves in front of the bar that still
     stands, and its thread ends the tool's reach in front of that. Only the tool's shape is known, not its holder:
     if the holder is nearer the chuck than the insert's side, make the ToolBit as wide as the holder.
  4. Press OK. The steps appear in the job before the operation, and under it in the tree: for each section a Turn
     Rough and a Turn Finish, and for each but the last a Turn Thread. The operation itself is the last thread. Change
     them through this operation's panel; it refuses to run while they differ from what it asks.
  5. The sections turn the bar as far as the back of the thread face. For a relief behind it, put a Turn Groove
     between the last step and the operation, on the job's Workplan tab, and add the relief's faces to the thread's.
  6. At the lathe every thread starts from the same Z at the same speed, and the control cuts each in the groove of
     the one before. Do not change or override the spindle speed between them. The threading tool is taken out and
     put back for every section, and each thread cuts the whole length again: what the tool is off by along Z when
     it comes back, it takes off one flank.

Recompute jobs made with an older version of the addon before posting them.

**Post Process** writes `.CAM` files from the job's active operations. One program holds them all, in the job's
order. For separate files turn on **Split Output** on the job's Output tab and order by operation.

Every X and Z that a turning insert cuts is the size of the part there. For a groove Z is the insert's
chuck-side corner. Print the file's header: the control does not show it. Its second line is the stock the
program starts from, as the operations before it leave it: check the bar in the chuck against it. If the machine setting **Nose radius
applied by** is FreeCAD, the numbers are the tool's path instead, for one insert radius only; the header says so.

**Nose radius:** the header lists each tool's. Set the same one in the lathe's tool table before the first run.

**G40 after every pass** is on the Post Process dialog's Options tab and in the machine's settings. It is off: the file
has one G40 after the last pass on a side. Turn it on for a control that applies the nose radius to rapids too.

FreeCAD writes the computer's own line ends. The control takes the files either way.

Open the files at the control with Open As CAM.

## 10. Check the installation

From the clone, run the tests that drive FreeCAD:

    <FreeCAD's freecadcmd> tests/freecad/run.py

On macOS that is `/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd`. It should end
with `OK`. The tests open the example parts in `tests/fixtures/`, section them, run Rough,
Turn Finish and Turn Thread, load the machine and post programs.

## For development

The plain-Python core has its own tests, which need no FreeCAD:

    python3 -m venv .venv && .venv/bin/pip install pytest hypothesis ruff
    .venv/bin/pytest
