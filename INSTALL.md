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

With a link, FreeCAD runs whatever is in the clone, uncommitted edits included.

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

The machine is a 2-axis lathe with a 150–2500 RPM spindle, manual tool change and inch output.
Pick it in each job's editor.

## 6. Set up each turning tool

Turn Finish refuses a tool that is not set up for it. On the ToolBit:

- **ToolPost:** Front.
- **Compensation:** Tip centre.
- **Rotation:** the way the insert's body points, away from the cut. 45° for a right-hand OD
  tool cutting toward the chuck. The library's default, 135°, points at the chuck.
- **TipRadius:** the same nose radius as the tool's R in the lathe's tool table.

## 7. Check the installation

From the clone, run the tests that drive FreeCAD:

    <FreeCAD's freecadcmd> tests/freecad/run.py

On macOS that is `/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd`. It should end
with `OK`. The tests open the example parts in `tests/fixtures/`, section them, run Turn Finish
and load the machine.

## For development

The plain-Python core has its own tests, which need no FreeCAD:

    python3 -m venv .venv && .venv/bin/pip install pytest hypothesis ruff
    .venv/bin/pytest
