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
3. **Save**.

The machine is a 2-axis lathe with a 150–2500 RPM spindle, manual tool change and inch output,
and it names the post processor, `prototrak`, which the addon also ships.

What is not known about the control yet is a setting of the machine, at the bottom of the post
processor's settings in the machine editor. Change one when a test at the lathe has answered it,
then recompute the job:

| Setting | Until changed | What it does |
|---|---|---|
| Shortest segment (in) | 0.0005 | merges shorter lines and arcs |
| Fed approach (in) | 0.0394 | how far short of a cut a rapid stops, beyond the nose radius |
| Thread cycle | G138 | the block a thread is written as |
| Thread passes run past Z END | on | keeps a thread farther from a shoulder |
| Thread ending in material | Not known | what the Turn Thread panel and the file say about its end |
| Inside threads pull out | Toward the axis | refuses inside threads if it is away from the axis |

**Duplicate Parameters** is off in the machine's output options: a G00 or G01 leaves out an X or Z
that has not changed. Turn it on to write both every time. **Duplicate Commands** is on; turned off,
a G00 or G01 is not repeated either, which has not been tried at the lathe. The Post Process dialog
has both as well.

After updating the clone, compare your saved machine with the template: a machine saved from an
older template keeps its old settings. Delete it on the Assets page and add it again.

## 6. Make a job

1. Create the job on the turned solid. FreeCAD asks for a tool; pick any from its own list,
   such as the default end mill. Turning tools are added afterwards.
2. In the job's editor choose the machine, **TRAK TRL 1630SX**.
3. On the job's Output tab leave exactly one work coordinate system selected (G54). The lathe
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
- **CCMT in SCLCR bar**: an 80° insert as it sits in a right-hand 95° boring bar, already set
  up for Turn Finish in Internal mode. Check its size and nose radius against your insert.
- **ISO C, D, M, S, T**: 80°, 55°, 86°, square and triangular inserts. They come pointing at
  the chuck and positioned by their tip tangent; set them up as below.
- **Grooving**, **Threading**, **Drill**, and three free-form **Custom** shapes.

Turn Finish refuses a tool that is not set up for it, and the post refuses a roughing path
from one. In the ToolBit:

- **ToolPost:** Front.
- **Compensation:** Tip centre.
- **Rotation:** the way the insert's body points, away from the cut: 0° is toward +Z and 90°
  toward +X. For a right-hand OD holder it is 180° minus the holder's angle, minus half the
  insert's corner angle: 45° for an 80° insert (C or W) in a 95° holder, 69.5° for a 35° insert
  in a 93° holder. For a right-hand boring bar it is the same number below zero: -45° for an 80°
  insert in a 95° bar. The ISO shapes' default, 135°, points at the chuck.
- **TipRadius:** the same nose radius as the tool's R in the lathe's tool table.

A boring bar needs one number more, which belongs to the Tool Controller: **Smallest bore**, the
smallest bore diameter its catalogue page allows. At 0 the bar is not checked, and the posted file
says so.

A grooving tool has none of these settings. Its path is the corner it is positioned by; give
it R 0 in the lathe's tool table.

A threading tool needs **Mode**, Internal for a bar that threads bores and External otherwise, and
**TipRadius**, the radius of the insert's tip. An internal one also needs **Smallest bore**, as a
boring bar does. Turn Thread works out how deep to cut from the TipRadius, so a thread comes out
loose or tight if it is wrong. The bundled Threading tool's 0.05 mm is a placeholder.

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

**Post Process** writes `.CAM` files from the job's active operations: Turn Finish, Turn
Thread, and the paths of Rough and Profile operations (roughing, facing, grooving).

- One program holds them all, in the job's order. For roughing and finishing in separate
  files, turn on **Split Output** on the job's Output tab and order by operation.
- A Rough operation leaves its **Stock To Leave** for Turn Finish, and cuts the whole length of
  the stock unless its final depth says otherwise. Keep it clear of the chuck. Its depths and
  diameters are limits for the tool's tip. The file has the centre of the nose, one nose radius
  short of them, and the control moves the tip the rest of the way.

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
