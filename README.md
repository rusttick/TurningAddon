# SLX Turning Addon

A FreeCAD CAM addon that programs CNC lathes with a ProtoTRAK SLX control. It turns a model of the part into `.CAM`
files, which the control opens and converts into its own events. It is made for one lathe, the TRAK TRL 1630SX.

It is a fork of the [Turning Addon](https://github.com/dubstar-04/TurningAddon) 6.1 and replaces it: only one of the
two can be installed.

> **Experimental:** This addon is under development. Check every program, and run it in the air before it cuts.

- [INSTALL.md](INSTALL.md): installing it, and every step to a first program.
- [SLX.md](SLX.md): what each operation cuts, and what is known about the control.
- [doc/design2.md](doc/design2.md): how the code is organised. [doc/plan2.md](doc/plan2.md): the order of work
  toward it. [doc/audit.md](doc/audit.md): what is open in the two.

## Status

**Checked** means that it has done its job for real, at the lathe or in FreeCAD, and that nothing about how it behaves
is in question. **Not checked** means that it is built, but has not been proven that way; the line says what is missing.
Treat the first use of anything not checked as a test on scrap.

### Cutting

Checked: the addon's programs have cut metal.

- [x] **Turn Rough, outside:** straight passes toward the chuck
- [x] **Turn Finish, outside:** diameters and tapers, cut to size
- [x] **Turn Finish, arcs:** rounded corners and fillets, cut to size
- [ ] **Turn Finish, the front face and single faces you pick.** Single faces not cut. A cut from the front face left a
  small mark in the centre; its way in has been changed since, and not cut
- [ ] **Turn Rough, into recesses.** No cut on record
- [ ] **Turn Face.** A facing cut written by hand came out right; the operation's own has not been cut, and whether it
  leaves a pip in the centre is not known
- [ ] **Turn Groove**, outside or in a bore. Not cut
- [ ] **Boring:** Turn Rough and Turn Finish in Internal mode. Not cut
- [ ] **Turn Thread, outside.** A 3/4-20 UNEF-2A came out within its class. The tool may drag through a thread deeper
  than 0.050 in on its way back. Its move out beside the stock afterwards has not been seen at the lathe
- [x] **Turn Thread, ending in material** with no relief: the thread fades out
- [ ] **Turn Thread, in a bore.** Run in the air; not cut
- [ ] **Turn Long Thread,** a thread turned and cut a section at a time. A thread was cut that way with the
  operations set up by hand, and each thread fell in the groove of the one before; the operation itself has not
  been run at the lathe
- [ ] **Turn Drill.** Not run at the lathe, and its posted file has no automatic test
- [ ] **Turn Part**, parting off. Not run at the lathe, and its posted file has no automatic test

### Programs for the control

- [x] **`.CAM` files** that the control opens and runs, in inches
- [x] **Nose radius applied by the control,** with G41 and G42, on outside diameters, tapers and arcs
- [x] **Fixed RPM and feed per revolution**
- [x] **Short programs:** repeated G00, G01, X and Z are left out
- [ ] **Constant surface speed.** The control reads it; not cut
- [ ] **Millimetre programs.** The control converts them; not cut
- [x] **One G40 after a run of passes,** not one after each
- [ ] **Nose radius applied by FreeCAD.** Not tried
- [ ] **Radius check at tool changes.** Off: the readout did not show the expected numbers

### In FreeCAD

Checked: used by hand with no open question.

- [x] **Turning Tool Library:** make a tool and add it to a job
- [ ] **Round stock:** a lathe job starts with a cylinder exactly round the part. Tested only by script
- [ ] **Stock from operation to operation:** each operation starts from what the ones before it leave, and any body
  can be the stock. Tested only by script; nothing planned this way has been cut
- [ ] **Tool Controller editor,** for speed and feed. Tested only by script
- [ ] **Containment:** limits for an operation. FreeCAD crashed once while the box was in use; the cause is not known
- [ ] **Remaining Stock:** the stock before or after an operation. Tested only by script
- [ ] **Simulation.** Slow on some computers; a faster engine is now the default and has not been tried there
- [ ] **Machine settings** in FreeCAD's machine editor. Tested only by script

### Not possible yet

- Left-hand threads, tapered threads and tapping
- Left-hand tools, which cut away from the chuck, and tools in a rear post
- Grooves in a face
- Curves other than lines and arcs. The addon refuses them and names the edge

### What nobody checks but you

- **Collisions of the toolholder, the chuck, the tailstock and a live centre.** The addon checks the insert against the
  part and, in a bore, the bar's smallest bore. Nothing else.
- **Where Turn Rough ends.** It cuts the whole length of the stock unless you set its final depth.
- **The lathe's tool table.** The nose radius there must be the one in the file's header.
- **The spindle.** You start it and choose its direction at the control. The highest RPM is set there too.

## Requirements

- FreeCAD 26.3 (Python 3.13).
- [LibLathe](https://pypi.org/project/liblathe/) 0.6.1.
- On the control, the Advanced Features Option: threads, constant surface speed and feed per revolution need it.

INSTALL.md gives the macOS paths; the Windows ones are still to be added.

The commands are on the **Turning Addon** toolbar of the CAM workbench, and under **CAM > CAM Addons > Turning Addon**.

## Turning operations

<table>
  <tr>
    <td align="center"><strong>Turn Face</strong><br><img src="Gui/Resources/Diagrams/face.svg" alt="Facing passes toward the centre"></td>
    <td align="center"><strong>Turn Rough</strong><br><img src="Gui/Resources/Diagrams/rough_axial.svg" alt="Roughing passes toward the chuck, with stock left"></td>
  </tr>
  <tr>
    <td align="center"><strong>Turn Finish</strong><br><img src="Gui/Resources/Diagrams/finish.svg" alt="One finishing cut along the outside of the part"></td>
    <td align="center"><strong>Turn Finish, in a bore</strong><br><img src="Gui/Resources/Diagrams/finish_bore.svg" alt="A finishing cut in a bore, and the room the bar needs"></td>
  </tr>
  <tr>
    <td align="center"><strong>Turn Groove</strong><br><img src="Gui/Resources/Diagrams/groove.svg" alt="Plunges to a groove's floor, then its walls"></td>
    <td align="center"><strong>Turn Thread</strong><br><img src="Gui/Resources/Diagrams/thread_od.svg" alt="A thread ending in a relief"></td>
  </tr>
  <tr>
    <td align="center"><strong>Turn Thread, in a bore</strong><br><img src="Gui/Resources/Diagrams/thread_id.svg" alt="A thread through a bore"></td>
    <td align="center"><strong>Turn Drill</strong><br><img src="Gui/Resources/Diagrams/drill.svg" alt="Drilling in pecks on the centreline"></td>
  </tr>
  <tr>
    <td align="center"><strong>Turn Part</strong><br><img src="Gui/Resources/Diagrams/partoff.svg" alt="Parting off behind the part"></td>
    <td></td>
  </tr>
</table>

- **Turn Face** brings the end of the bar to the part's face.
- **Turn Rough** clears the stock and leaves **Stock To Leave** for Turn Finish. Its panel says where the insert cannot
  reach.
- **Turn Finish** cuts the whole outside or bore in one pass, or only the faces you select.
- **Turn Groove** cuts one groove from its floor, a face you select on the model.
- **Turn Thread** cuts a thread on a plain cylinder or bore you select. See [Threading](#threading).
- **Turn Long Thread** turns and threads a long thin part a section at a time, so that the bar behind each section
  holds it. See [Threading](#threading).
- **Turn Drill** drills on the spindle's centreline, in one feed or in pecks.
- **Turn Part** parts the finished part off.

Each panel explains its settings, with a diagram, at the bottom of every tab.

## Threading

- **The face.** Turn Thread takes a plain cylinder or bore. Its front and back are the limits, Axial Max and Axial
  Min, until you type others or add faces to stretch them.
- **The thread.** The panel offers the Unified or ISO metric size nearest the face, its pitches and its classes: 2A or
  6g outside and 2B or 6H in a bore, unless you choose another. A typed size or pitch makes a special thread. Custom
  takes a pitch and a minor diameter.
- **The depth** comes from the middle of the class's pitch diameter and the insert's **TipRadius**. If the TipRadius
  is wrong, the thread comes out loose or tight.
- **The end.** Axial Min is how far the tool may go. Its tip, and the thread, stop short of that by what the tool's
  shape reaches toward the chuck, in a relief or in material alike; in material the thread fades out. Nothing may
  stand above the thread face between Axial Min and the start: a shoulder, or stock not yet turned down.
- **The tool's shape counts.** A plain tooth, or a laydown insert with its side face and shoulders. Zero the tool by
  touching its chuck side on the face of the stock and setting Z to plus its reach, which the file's header gives.
- **The passes.** The file gives the control the whole thread as one event, and the control divides the depth between
  the **Passes** (1 to 99) so that each removes the same volume. The first pass is the deepest: about a third of the
  depth with 8 passes, a quarter with 16. **Spring Passes** follow at full depth.
- **The speed** is a fixed RPM.
- **A thread too long and thin to turn in one go:** Turn Long Thread, with the same settings and a **Section length**.
  It roughs and finishes one section of the bar, cuts the thread that far, and goes on to the next: the thread is cut
  again from its start each time, as far as the bar has been turned. Its steps are ordinary operations, listed under
  it in the job. Each partial thread's tool stops at the corner in front of the bar that still stands.

### The pitch in the file

The file carries the pitch to as many decimals as the control reads: four in an inch program, three in a millimetre
one. An inch program therefore rounds a metric pitch:

| Thread | Inch program | Millimetre program |
|---|---|---|
| 1.25 mm | `PI0.0492`, 0.026% short | `PI1.250`, exact |
| 12 per inch | `PI0.0833`, 0.04% short | `PI2.117`, 0.016% long |
| 20 per inch | `PI0.0500`, exact | `PI1.270`, exact |

Over the length of a nut that is nothing. Over a long thread it adds up: an M8 x 1.25 from an inch program is 0.02 mm
short in 75 mm. For a long metric thread post a millimetre program: in the machine editor, on the **Options** tab, set
the units to Metric and both precisions to 3, then recompute the job. A thread from a millimetre program has not been
run at the lathe.

## Posting

FreeCAD's Post Process command writes the files. Where an insert cuts, the numbers in the file are the sizes of the
part. The header lists what the program assumes, such as each tool's nose radius; print it, because the control does not
show it.

The machine definition **TRAK TRL 1630SX** holds what is particular to the control. Each setting says in the machine
editor what it does and how sure its value is.

## Tools

The **Turning Tool Library** makes and edits tools, and adds them to a job.

<img src="Screenshots/screenshot_toollibrary.png" alt="Turning Tool Library" width="640">

It offers ISO C, D, M, S and T inserts, grooving, threading and drilling tools, three custom shapes, and three tools
ready for use: VNMG and WNMG in outside holders, and CCMT in a boring bar. The same two inserts in left-hand holders
are there as well, for when an operation can cut away from the chuck.

## Containment

- Containment sets the area an operation can machine.
- While editing, a section view shows the limits on the model.
- Drag the handles to change a limit. They snap to model edges.
- Or take a limit from a point, edge or face of the model. It is copied, and does not follow the model.

<img src="Screenshots/screenshot_containment.png" alt="Containment bounds" width="640">

## Remaining Stock

- View the stock after an operation, or before it while the operation has no path yet.
- It is the stock the operations are planned from: each starts from what the ones before it in the job leave.

<img src="Screenshots/screenshot_remainingstock.png" alt="Remaining-stock guide" width="640">

## Simulation

- Choose which operations to simulate. Each has its own colour on the stock.
- Click an operation to jump to it, or skip to the previous or next one.
- Scrub the timeline, or step forward or back 1 mm.
- Show or hide the stock and the tool path.
- A thread is shown as rings, not as a helix.
- The default engine, `turning_profile_engine`, cuts the part's 2D profile. `dexel_engine` cuts a 3D grid: it is far
  slower and leaves threads out.

<img src="Screenshots/screenshot_simulation.png" alt="Turning simulation" width="640">

The pictures in these last sections come from the original addon. The cuts they show are its own, not this fork's.

## Speed and feed

- A turning tool's Tool Controller holds the spindle speed and the feed.
- Choose Fixed RPM or Constant Surface Speed, and feed Per minute or Per revolution.
- Operations using the same Tool Controller share them. **Copy for This Operation**, on an operation's
  Tool tab, gives it its own.
- The maximum RPM starts at the limit in the machine definition. Set it at the control as well: the file cannot.
- Drilling and threading always use fixed RPM.

## License

[LGPL-2.1](LICENSE)
