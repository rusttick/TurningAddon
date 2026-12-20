# Architecture

How the addon is organised: its layers, its few shared ideas, and where each kind of variation is decided.
`plan2.md` is the order of work that brings the code to it; section 15 says what exists today. What each
operation cuts, how threads are worked out and every machine value are in `SLX.md`.

## 1. What the addon does

It takes a turned part modelled in FreeCAD and writes a `.CAM` program for a ProtoTRAK SLX lathe. The user
adds operations to a job; each plans its cuts, checks them, shows them, and stores what the post will write.

## 2. Rules that hold everywhere

1. **The model is what gets cut.** No operation changes a modelled size.
2. **Refuse by name, never approximate.** A curve the control cannot cut, a place the insert cannot reach, a
   rapid through material: the operation fails and says where.
3. **A failed operation leaves nothing to post.**
4. **What is stored is what is posted, shown and simulated.** One program, computed once, read by all three.
5. **A nosed insert's cuts are stored as part geometry.** The file reads as the sizes cut, and the nose radius
   is applied once, by the control or by the writer.
6. **Planners know one case:** an outside surface cut toward the chuck. Every other case is that one, seen
   through a frame (section 5).
7. **The post knows no operation.** It reads programs.
8. **Every fact about the control is a setting** with its source and how far it is proven. A machine test
   changes a value, not code.
9. **An out-of-date program is refused,** naming what changed since it was computed.
10. **The core is plain Python** in millimetres, x a radius. Units, words and number formats belong to the writer.
11. **FreeCAD and LibLathe are touched in two places only:** `host` and `kernel` (section 12).
12. **A tool is its insert and its holder.** Only its cutting zone may enter material, and nothing of it may
    enter the chuck or a centre (sections 8 and 9).
13. **Nothing old is kept working.** A document, a tool or a saved machine made by an earlier version is made
    again. No format, class or name stays for its sake.

## 3. The path of a cut

Every operation goes through the same steps. An operation supplies only the two marked with a star.

```
                    select*  which faces and limits
 solid ───────────► section  exact contour: lines and arcs, outside and inside
 job stock + cuts ► stock    what the operations before this one left
 Tool Controller ─► tool     what the tool is: insert, holder, how deep it cuts
 job, stock ──────► holding  the chuck and the live centre, where they are
                    frame    the one case planners know
                    plan*    passes, as the surfaces they leave
                    ways     how the tool gets to each pass and away from it
                    unframe  back to the part as it is
                    check    the whole tool on every move: part, stock, chuck, centre
                    store    one program on the operation
                    display  the tool's path, from the program
                                   │
 machine settings ─► post ─► writer for the control ─► .CAM
```

| Step    | Takes                                         | Gives                                  | Lives in          |
|---------|-----------------------------------------------|----------------------------------------|-------------------|
| select  | the operation's properties, picked faces      | faces and limits                       | the operation     |
| section | the model's solid                             | `Profile`: outside and inside contours | kernel            |
| stock   | the job's stock, the programs before this one | `Stock`                                | kernel            |
| tool    | the Tool Controller's ToolBit                 | `Tool`                                 | kernel            |
| holding | the job's chuck and centre, the stock's ends  | `Workholding`                          | kernel            |
| frame   | tool, outside or bore, workholding            | `Frame`                                | core              |
| plan    | contour, stock, limits, tool, all framed      | passes                                 | core planners     |
| ways    | passes, stock, frame                          | approach and retract of each pass      | core              |
| check   | program, tool, part, stock, workholding       | a refusal, or nothing                  | kernel            |
| store   | passes and ways, unframed                     | `Program`                              | core              |
| display | program                                       | FreeCAD path, simulator moves          | kernel            |
| post    | the job's programs, Tool Controllers, machine | text                                   | post, core writer |

## 4. The nouns

Seven value types carry everything between the steps. None of them is a FreeCAD object.

| Noun          | What it is                                     | Made from                                              | Used by                   |
|---------------|------------------------------------------------|--------------------------------------------------------|---------------------------|
| `Profile`     | The part in the section plane - *1             | the solid                                              | select, plan, check       |
| `Stock`       | The material at the start of an operation - *2 | the job's stock less every earlier program's cuts      | plan, ways, check         |
| `Tool`        | Section 8                                      | the ToolBit and Tool Controller                        | frame, plan, check, store |
| `Workholding` | Section 9                                      | the job's chuck and centre, placed on the stock        | frame, ways, check        |
| `Frame`       | Section 5                                      | tool, place and workholding                            | plan, ways                |
| `Program`     | Section 7                                      | the operation's passes and ways                        | display, stock, post      |
| `Machine`     | Section 10                                     | the job's machine definition over the addon's defaults | plan, ways, writer        |

 - *1: The part in the section plane: an outside contour and, with a bore, an inside one. Lines and arcs
 - *2: The material at the start of an operation, as cells that answer: how far out material stands over a stretch of Z, how wide its hole is, where its face is


## 5. The frame

A frame maps the part onto the one case the planners know and maps the result back.

**The one case:** an outside surface.
The cut starts at the front and travels toward the back.
Material is below the surface, the tool above it and on the left of its travel.

| Place   | Tool           | Flip                       | Side of the travel | Planned today         |
|---------|----------------|----------------------------|--------------------|-----------------------|
| Outside | right-hand     | none                       | left               | yes                   |
| Bore    | right-hand bar | radius: x becomes span - x | right              | yes, mirrored by hand |
| Outside | left-hand      | Z: z becomes -z            | right              | no                    |
| Bore    | left-hand bar  | both                       | left               | not planned           |
| Axis    | drill          | none                       | none               | by LibLathe           |

- Each flip reverses the sense of every arc and swaps the side. Two flips cancel.
- **The axis** has no flip and no side. A drill is planned there in Z alone, and goes through nothing made for
  a bore.
- The side is stored with the cut. The writer turns it into the control's word: left is G41 on the SLX.
- **Goes in through the frame:** the contour, the stock, the limits, grooves another operation cuts, the tool's outline.
- **Comes back through it:** each pass's surface, its approach and retract, the stretches not reached.
- **Never framed:** the checks. They sweep the real tool along the real moves against the real part, stock, chuck and centre.

The frame also says what surrounds the cut, because a mirror does not change that:

|                       | Outside, right-hand                             | Bore              | Outside, left-hand                              |
|-----------------------|-------------------------------------------------|-------------------|-------------------------------------------------|
| In front of the start | air; with a centre in, the centre near the axis | air, the mouth    | bar, unless cut away, then the chuck            |
| Above the surface     | air                                             | the far wall      | air                                             |
| Beyond the end        | bar at the part's last size, then the chuck     | floor, or through | air; with a centre in, the centre near the axis |

The facts come from the frame, the stock and the workholding (section 9). Planners and `ways` ask them and the
stock. They hold no "if bore", no "if left-hand" and no "if a centre is in".

## 6. Operations

| Operation        | Selects                                    | Planner            | Stores                                                      | Tool               | Places        |
|------------------|--------------------------------------------|--------------------|-------------------------------------------------------------|--------------------|---------------|
| Turn Face        | limits                                     | `rough.face`       | cuts toward the centre                                      | insert             | front face    |
| Turn Rough       | limits; grooves left to Turn Groove        | `rough.rough`      | a cut per pass                                              | insert             | outside, bore |
| Turn Finish      | the whole contour, or picked faces; limits | `faces`, `clip`    | a cut per run of faces                                      | insert             | outside, bore |
| Turn Groove      | the groove's floor                         | `groove.plan`      | moves                                                       | grooving           | outside, bore |
| Turn Thread      | cylinder faces; limits                     | `threads`          | way in, thread, way out                                     | threading          | outside, bore |
| Turn Long Thread | as Turn Thread, and a section length       | `threads.sections` | nothing of its own: it keeps Rough, Finish and Thread steps | threading, inserts | outside       |
| Part-off         | limits                                     | LibLathe           | moves                                                       | grooving           | outside       |
| Turn Peck Drill  | where the hole ends; the peck              | `drill`            | moves, or one hole for the control's cycle                  | drill              | axis          |

- Turn Face is planned in its own direction, toward the centre. It takes only its side from the frame.
- A tool's hand picks the direction of Rough and Finish. No operation has a direction field.
- Limits have one meaning everywhere: Axial Max is the tailstock end of what is worked, Axial Min the chuck
  end, Radial Max and Radial Min the diameters. The frame turns them into front, back, top and bottom.
- Axial Min starts in front of the chuck, by the margin and by what the tool reaches toward it. It follows the
  chuck until it is changed, as the outer limit follows the stock.
- Turn Rough's Depth of Cut is at most the tool's maximum depth of cut.

### Peck drilling

Turn Peck Drill drills on the axis. A hole it leaves is the hole a bore starts from.

- **The front plane** is the job's Safe Height Offset in front of the stock's Z max, as the operation finds the
  stock. A drill starts and ends on it at X0, and moves in X only in front of it, between operations.
- **The operation says where the hole ends.** Nothing is typed for where it starts: the stock's model says where
  the drill meets it.
- **A drill cuts stock only.** A hole the model does not have is refused, as any cut into the part is.
- **A hole may go through.** It may end behind the stock's back end, in the chuck's bore (section 9).
- **One cut is a peck as deep as the hole.** With no peck given, the hole is drilled in one.

A hole is posted in one of two ways, the operation's choice. The panel shows the numbers the choice uses.

| Posted as           | Stores                                    | Uses                                                    |
|---------------------|-------------------------------------------|---------------------------------------------------------|
| Moves               | `Moves`: feeds in Z at X0, never a rapid  | the peck, the stand-off, the cutting and traverse feeds |
| The control's cycle | `Drill`: one hole                         | the number of pecks, the cutting feed                   |

As moves, a peck is three:

| Move                                                                                            | At                |
|-------------------------------------------------------------------------------------------------|-------------------|
| Down to the stand-off short of what the drill meets next: the stock left, and then the last cut | the traverse feed |
| On by the peck                                                                                  | the cutting feed  |
| Back to the front plane                                                                         | the traverse feed |

- The stand-off is more than 0. It is all that keeps a traverse feed out of the work.

As the control's cycle, the control makes the moves: a rapid to X0 on the front plane, the pecks at the cutting
feed, a rapid out after each and a rapid back in.

- **It is shown, simulated and checked as the control runs it.** The moves are worked out from the `Drill` step
  and the machine's facts about the cycle (section 10), and they are what cuts the stock's model.
- **The facts** are, for each of the control's three peck types: how deep each peck is, where the drill comes
  back to after one, and where its rapid back in stops.
- **The peck type is set at the control,** not by the file. A machine setting says which one, the header says to
  set it, and the simulation follows the setting.

### Ways in and out

One module decides them for every operation that stores cuts, from the frame's facts and the stock.

| Situation, in the frame                               | Way                                                                                               |
|-------------------------------------------------------|---------------------------------------------------------------------------------------------------|
| In: the cut starts at the front, and the front is air | Fed in along Z from one nose radius and the Fed approach in front of the stock                    |
| In: any other start, and above is air                 | Fed straight down from outside the stock, where the stock has air in front of the cut             |
| In: no air to come down in                            | Down a ramp, if the insert can. Otherwise refused, saying which limit to move                     |
| Out: above is air                                     | One nose radius off the surface and clear of what is behind the cut, then out                     |
| Out: above is a wall                                  | Off the surface, toward the axis until clear of everything cut, out through the front, then aside |

No rapid ends on a surface, and no rapid goes through material. Both are checked on the posted moves.

With a centre in, the front is not air near the axis: a cut from the front comes down from above, and Turn
Face ends at the centre's flat end.

## 7. The program

Each operation stores one `Program`, as JSON in one property, `TurnProgram`.

| Step                | Holds                                          | Written as                     | From                                               |
|---------------------|------------------------------------------------|--------------------------------|----------------------------------------------------|
| `Cut`               | a surface of the part - *1                     | G41 or G42 on the surface - *2 | Face, Rough, Finish                                |
| `Moves`             | rapids and feeds of the tool's reference point | G40                            | Groove, Part-off, Peck Drill, the ways of a thread |
| `Thread`            | one thread                                     | the control's cycle            | Thread                                             |
| `Stop`              | a line for the operator                        | M00 with a comment             | later: a spindle direction                         |
| `Drill`             | one hole on the axis                           | the control's cycle            | Peck Drill, posted as the cycle                    |
| `Tap`               |                                                | the control's cycle            | later                                              |

 - *1 a surface of the part, the side, approach and retract points for the nose's centre
 - *2 G41 or G42 on the surface; or the tool's own path with G40, where FreeCAD applies the radius

A program also holds:

- **Its version.** A program of any other version is refused, and the operation is computed again.
- **Facts for the header:** the tool's nose radius and hand, what was not reached, a bar not checked, which
  chuck and where its front is, a centre that is in, the stock's front plane.
- **What it was made from:** the stock's mark and the cuts before it, the tool, the chuck, the centre, and
  every machine setting and job value the operation read. The post compares them with the job as it is and refuses a program that no longer fits.

## 8. Tools

A `Tool` is the tool as it is mounted: the insert and its holder, one outline. It is made once from the ToolBit.
Operations ask it; nothing else inspects a ToolBit.

| Field                | Meaning                                                                                      |
|----------------------|----------------------------------------------------------------------------------------------|
| kind                 | insert, grooving, threading, drill                                                           |
| reference            | the point FreeCAD positions and the file is written for                                      |
| nose                 | the radius, 0 for a tool with none                                                           |
| outline              | insert and holder together, seen from above, as convex pieces about the reference            |
| maximum depth of cut | how deep the tool may cut. It marks off the cutting zone                                     |
| hand                 | right, left or neutral: which side of the nose the body is on along Z. Read from the outline |
| inside               | on a bar; with its Smallest Bore                                                             |
| reach                | how steeply it follows a surface down and up, measured on the framed outline                 |

A neutral insert is planned as a right-hand one.

**The cutting zone** is the only part of a tool that may enter material, and only on a feed. The rest of the
insert and all of the holder may enter nothing: not the stock, the part, the chuck or a centre.

| Tool              | Its cutting zone                                                                           | Its maximum depth of cut                   |
|-------------------|--------------------------------------------------------------------------------------------|--------------------------------------------|
| Insert            | each cutting edge from the nose, as far as a cut of that depth uses it at the edge's angle | the insert's, from its catalogue           |
| Grooving, parting | the front edge and its corners                                                             | how far the blade goes in before its block |
| Threading         | the tooth                                                                                  | the tooth's height                         |
| Drill             | all of it: its point and its body                                                          | the length of its flutes                   |

- The outline is drawn in the ToolBit's shape file, so the simulator shows what is checked.
- The holder's head follows the insert's edges before it widens to the shank. Drawn as a plain block it would
  refuse what a profiling insert is for.
- Seen from above, a holder is checked on the safe side against outside surfaces, the chuck and a centre. Inside
  a bore it is not: a bar keeps its Smallest Bore, from its catalogue.
- A tool with no maximum depth of cut is refused, naming the tool.

### The drill

A drill is three numbers, and nothing of what holds it is drawn (section 17). A tool number is one drill with one
set of numbers.

| Number       | Meaning                                                                                    |
|--------------|--------------------------------------------------------------------------------------------|
| diameter     | of the hole                                                                                |
| point angle  | of the point; 180° is a flat one                                                           |
| flute length | its maximum depth of cut: how far the tip may go behind the stock's Z max                  |

- **The outline is worked out from the three numbers,** in the core: the point, and a plain body that ends the
  flute length from the tip. It is half a profile, from the axis outward, with the tip on the axis. All of it is
  the cutting zone.
- **The ToolBit's shape is the same pointed cylinder,** drawn from the same numbers. It is the picture, and a test
  holds it to the outline.
- **The half profile is the whole drill only on the axis.** So behind the front plane a drill is at X0
  (sections 6 and 11).
- **The drill's side runs along the wall it cut** on every move out of the hole and back in. That is touching,
  not entering.

| Where | Holds | Why there |
|---|---|---|
| The drill's Tool Controller | tool number, diameter, point angle, flute length, RPM, cutting feed, traverse feed | speed and feeds follow the drill; the lathe sets Z for each drill under its own number; two holes with one drill share them |
| The operation | where the hole ends, whether its depth is the tip's or the full diameter's, how it is posted, the peck, the stand-off | they belong to the hole |

- The drill's numbers are typed where the hole is defined: the operation's Tool tab shows and takes them, and makes
  a new drill with the next free tool number.

How each kind meets the lathe:

| Tool               | Reference                | R in the lathe's table | The file holds      | Z is set                                                                               |
|--------------------|--------------------------|------------------------|---------------------|----------------------------------------------------------------------------------------|
| Insert, right-hand | nose centre              | its nose radius        | the part's sizes    | chuck side of the nose, on the face                                                    |
| Insert, left-hand  | nose centre              | its nose radius        | the part's sizes    | tailstock side of the nose, on a surface that faces the chuck in the plane of the face |
| Insert on a bar    | nose centre              | its nose radius        | the part's sizes    | as right-hand; X on the far side                                                       |
| Grooving, parting  | corner nearest the chuck | 0                      | that corner's moves | that corner, on the face                                                               |
| Threading          | tip                      | none                   | a cycle             | chuck side on the face, Z set to plus the tool's reach                                 |
| Drill              | tip, on the axis         | none                   | moves               | tip, on the face; X with the drill on centre                                           |

- The header of every file says how each of its tools is to be set.
- Planning never uses where a tool was touched. The control turns the set point into the nose's centre, so it
  must know the side the nose is on. How a left-hand tool is entered at the control is a machine setting.

### Tool changes

For a tool change the control takes the tool to REF POSN. That is entered at the control, and a file cannot set
it. The header says what it must give, once for the job and the same in every file: at every tool change, the tip
of each of the job's tools in front of the job's front plane, which is that of its stock before any cut. It gives
that plane's Z and names the drills.

Nothing checks what is entered at the control, or what a tool meets toward the tailstock.

## 9. Workholding

The chuck and the live centre are bodies of revolution. Each touches the stock and neither is inside it, so the
stock's model stays as it is and the checks ask one thing of a tool: does it enter the chuck or the centre.

|             | The addon ships                                                                                       | Where it is put                        | In a job                                          |
|-------------|-------------------------------------------------------------------------------------------------------|----------------------------------------|---------------------------------------------------|
| Chuck       | a cylinder 16 in across and 6 in long, with a bore the size of the stock                              | its front on the stock's back end      | always: the shipped one, or another the job names |
| Live centre | a flat end the size of a centre hole, a 60° cone and a body. Its point in the centre hole is left out | its flat end on the stock's front face | when the job names one                            |

- **Each is the revolve of one sketch.** A copy with its sketch changed is another chuck or another centre: a
  chuck with its jaws, a longer cone. Its outline is taken as a stock body's is.
- **The stock is what sticks out of the jaws,** and its length is the user's to set. A stock as long as the part
  puts the chuck at the part's back end: an operation that reaches there is refused, and says to give the stock
  the length that sticks out.
- **The front of a chuck** is its point nearest the tailstock: the jaws' faces, where they are drawn.
- **The shipped chuck is as wide as the lathe's swing,** so nothing passes beside it. That is on the safe side. One
  drawn with its jaws leaves the space beside them free.
- **The chuck's bore is the stock's size at its back end,** whatever its sketch. A drill, a boring bar and a
  thread in a bore may pass the back end into it. What is in it is out of scope (section 17).
- **A margin** is kept from both: a machine setting.
- Not modelled: the tool post, the cross slide, the tailstock's body.

## 10. The machine

| Part    | Holds                                   | Example                                               |
|---------|-----------------------------------------|-------------------------------------------------------|
| Facts   | what the control does                   | G40 follows the nose's centre; an arc is 120° at most |
| Choices | what the program does                   | who applies the nose radius; G40 after every pass     |
| Help    | the text FreeCAD's machine editor shows |                                                       |

- Each setting has a default, a source, and a line saying how far it is proven. The machine editor shows them.
- A control is a set of facts and a writer. The SLX is one; a second control adds one of each and changes no operation.
- An operation records the settings it read (section 7). A setting only the writer reads needs no recompute.

## 11. Checks

| Check            | What against what                                                                   | Where    | Result                                                         |
|------------------|-------------------------------------------------------------------------------------|----------|----------------------------------------------------------------|
| Turned           | every face is a surface of revolution                                               | section  | refused, naming the feature                                    |
| Curves           | every edge is a line or an arc within 0.0001 mm                                     | section  | refused, naming the edge                                       |
| Tool suits       | kind, hand, post, reference, and max DOC against the operation and its place        | tool     | refused, saying what tool is needed or what the tool lacks     |
| Nose fits        | inside radii and short steps against the nose                                       | planners | refused, naming the place                                      |
| Reach            | the whole tool swept along every move, against the part                             | kernel   | refused, naming the place                                      |
| Depth of cut     | the stock cut with the cutting zone, then the rest of the tool against what is left | kernel   | refused, saying how deep the cut is and how deep the tool cuts |
| Bore             | the insert against the near wall and the far side - *1                              | kernel   | refused; warned when the bar has no number                     |
| Rapids           | the whole tool on every rapid, against the stock as it is at that move              | kernel   | refused, naming the move                                       |
| Workholding      | the whole tool swept along every move, against the chuck and the centre             | kernel   | refused, naming which and the place                            |
| Thread           | nothing above the thread between its limits; the insert against the thread          | Thread   | refused                                                        |
| Drill            | the hole's depth behind the stock's Z max, against the drill's flute length         | planners | refused, saying both                                           |
| Drill on axis    | every point of a drill's moves behind the front plane, against X0                   | planners | refused, naming the move                                       |
| Out of date      | what the program was made from against the job                                      | post     | refused, naming what changed                                   |
| Control's limits | shortest segment, feeds, decimals, largest coordinate                               | writer   | refused, or absorbed and counted in the header                 |


 - *1 the insert against the near wall and the far side; the bar against its Smallest Bore, and its end against the floor

Not checked: the tool post, the cross slide, the tailstock's body, the machine's travel, what holds a drill, the
REF POSN entered at the control. The panels and the header say so.

## 12. Layers

A module imports only from layers below its own. A desk test enforces it.

```
panels       PathTurnScripts/PathTurn*Gui.py, PathTurnHelp*.py                Qt
operations   PathTurnScripts/PathTurn<Operation>.py, Base, Chain,             FreeCAD documents
             Controller, Stock
───────────────────────────────────────────────────────────────────────────
post         posts/: a shared base and a small class for each control
host         PathTurnHost/: every patch and private name of FreeCAD
kernel       PathTurnKernel/: section, stock, tool, workholding, sweeps,      FreeCAD shapes, LibLathe
             display
───────────────────────────────────────────────────────────────────────────
core         protolathe/                                                      plain Python
```

| Core module                                                                               | Holds                               |
|-------------------------------------------------------------------------------------------|-------------------------------------|
| `contour`, `profile`, `offset`, `clip`, `rounding`, `arcs`                                | geometry                            |
| `rough`, `faces`, `groove`, `drill`, `threads`, `thread_limits`, `bore`, `insert`, `ways` | planners                            |
| `frame`, `tool`, `stock`, `workholding`, `program`                                        | the nouns                           |
| `machine`, `controls/slx`                                                                 | the control: facts, choices, writer |

- **Host.** A table of patches: what is replaced in FreeCAD, why, and what is lost without it. Each is checked
  and applied on its own, and one that does not fit is reported and skipped. Only a missing post or ToolBit
  interface stops the addon. Differences between FreeCAD versions live here, asked by `hasattr`, never by
  version number.
- **Kernel.** The only code that sees FreeCAD shapes or LibLathe. LibLathe sweeps outlines and keeps the stock;
  it plans no pass.
- **The simulator and the tool library** are separate packages and stay as they are.

FreeCAD writes class paths and property names into saved documents. None is held for that reason (rule 13):
operations, panels, ToolBit and stock classes, their properties and the machine's settings are named and placed
as the layers ask.

## 13. Where each variation is decided

| What varies                                   | Decided by                                            | Seen by             |
|-----------------------------------------------|-------------------------------------------------------|---------------------|
| Outside or bore                               | the frame, from the operation's Mode                  | frame, ways         |
| Toward or away from the chuck                 | the frame, from the tool's hand                       | frame, ways         |
| Left or right of the travel                   | the frame                                             | stored with the cut |
| G41 or G42 for a side                         | the control's facts                                   | writer              |
| Who applies the nose radius; what G40 follows | machine choices and facts                             | writer              |
| What kind of tool                             | `Tool`                                                | select, store       |
| Which drill                                   | the Tool Controller's three numbers                   | tool                |
| A hole as moves or as the control's cycle     | the operation                                         | `drill`, writer     |
| What part of a tool may cut                   | `Tool`, from its maximum depth of cut                 | check               |
| Which chuck                                   | the job; the shipped one unless it names another      | workholding         |
| Which centre, or none                         | the job                                               | workholding         |
| Where the chuck and the centre are            | the stock's two ends                                  | workholding         |
| How a tool is set at the lathe                | `Tool` and a machine setting                          | header              |
| Which stock                                   | the order of operations in the job                    | stock               |
| Whole contour, faces, limits                  | the operation                                         | select              |
| Which control                                 | the job's machine                                     | post, writer        |
| Inch or mm, decimals, block numbers           | the machine definition                                | writer              |
| Which FreeCAD                                 | host                                                  | host                |

Code that tests for anything in the first column, outside the places named beside it, is a defect.

## 14. Tests

| Kind            | Guards                                                                                 | Runs on                   |
|-----------------|----------------------------------------------------------------------------------------|---------------------------|
| Desk tests      | geometry, planners, frame, writer                                                      | no FreeCAD                |
| Property tests  | a frame that goes in and back changes nothing; rounding keeps contours connected       | no FreeCAD                |
| Mirror test     | a left-hand program of a mirrored part is the right-hand program, mirrored             | no FreeCAD                |
| Converter model | the posted file read back as the control reads it                                      | no FreeCAD                |
| Golden files    | the whole posted file of a reference part, for every operation                         | FreeCAD                   |
| Save and reopen | a document with every operation, saved and opened again, posts the same files          | FreeCAD                   |
| Contract test   | every FreeCAD and LibLathe name the addon patches or uses privately still exists       | FreeCAD                   |
| Tool outlines   | every shipped tool has a maximum depth of cut and, but for the drill, its holder       | FreeCAD                   |
| Layer test      | no import goes upward                                                                  | no FreeCAD                |
| Panel test      | the patches still work                                                                 | FreeCAD's GUI, off screen |

- A refactoring step leaves every golden file as it is.
- The FreeCAD tests run on a clean profile, so they pass on any computer.
- A step that changes a posted file is followed by a part cut again.

## 15. The code today

| Part                                               | State                                                                                                                                 |
|----------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------|
| Core geometry, planners, writer, machine settings  | Built. 505 desk tests                                                                                                                 |
| Section, stock from operation to operation, checks | Built. They live in the operations' own files, and eight modules import one another                                                   |
| `Tool`                                             | Not built. A tool's kind is guessed from its properties in ten places. Its outline is the insert alone, and all of the insert may cut |
| `Workholding`                                      | Not built. Nothing knows the chuck or a centre                                                                                        |
| `Frame`                                            | Not built. Finish, Rough, Groove and the bore checks each mirror a bore by hand                                                       |
| `ways`                                             | Not built. Finish and Rough each have their own                                                                                       |
| `Program`                                          | Three formats: `FinishProgram`, `CutProgram`, `GrooveProgram`. Thread, Drill and Part-off store none                                  |
| Made from                                          | The stock and the cuts before it. Not the machine settings: after one changes, the old program posts without a warning                |
| Post                                               | One class that knows every operation                                                                                                  |
| Host                                               | 13 patches, applied together when the base panel module loads                                                                         |
| Left-hand tools                                    | Presets only. Turn Finish refuses one for reach; Turn Rough may plan toward the chuck with one                                        |
| Drilling                                           | Turn Drill: planned by LibLathe, one ToolBit for each drill, posted as its path. Its outline is worked out from 3 numbers. No test    |
| Tool changes                                       | The header says nothing of REF POSN                                                                                                   |
| Tests                                              | 330 FreeCAD tests, 12 golden files. None for Face, Groove alone, roughing a bore, Drill or Part-off                                   |

## 16. Open

Settled at the lathe:

| Question                                                                           | Decides                                                                  |
|------------------------------------------------------------------------------------|--------------------------------------------------------------------------|
| Does G42 away from the chuck cut the programmed size?                              | whether left-hand cuts are posted as part geometry or as the tool's path |
| Does the control have a left-hand tool type, and where does its picture put SET Z? | the header's line for setting a left-hand tool                           |
| Does a thread run with the spindle in REV, or cut away from the chuck?             | how a left-hand thread is stored                                         |
| Does G42 toward the chuck cut a bore to size?                                      | nothing in the structure; a first bore is a test cut                     |
| What does a G83 open as, and how does the control run each of its peck types?      | the `Drill` step's fields; the moves shown and simulated for the cycle   |
| At a tool change, does the carriage stay at REF POSN, and whose point is on it?    | which tool change brings a drill nearest the stock                       |

Settled by the owner:

- Whether fixes from the upstream addon are merged or copied by hand.
- A package and folder name of the fork's own.
- Whether the rear tool post is removed.
- Whether a neutral insert gets a direction of its own.

To be designed:

- **The tailstock's body.** Nothing models it, and no check sees a tool meet it. A long drill puts REF POSN
  toward it.
- **How a boring bar leaves a bore:** off the wall in X before it moves in Z, or cutting on the way out.
## 17. Out of scope

The addon does not model these, check them or say anything of them. They are the user's to know.

- **Form drills:** centre drills, step drills, drills with a curved end, any drill that is not a plain point.
- **A dwell** at the end of a peck.
- **What holds a drill,** and whether it clears the work.
- **What is in the chuck's bore:** the bar in the jaws, the spindle's bore.
- **The tool post,** its holder blocks, the cross slide, the carriage and the ways.

## Words

| Word          | Means                                                                                           |
|---------------|-------------------------------------------------------------------------------------------------|
| front, back   | where a cut starts and ends, in the frame. For a right-hand tool the front is the tailstock end |
| above, below  | away from the surface and into the material, in the frame                                       |
| outside, bore | the two contours of a profile                                                                   |
| side          | which side of its travel the tool is on, seen from above with the operator at the bottom        |
| surface       | part geometry a pass leaves                                                                     |
| path          | where a tool's reference point goes                                                             |
| reach         | how far a tool cuts beyond its reference point                                                  |
| cutting zone  | the part of a tool's edge that may enter material                                               |
| front plane   | the stock's Z max as an operation finds it, plus the job's Safe Height Offset                   |
| traverse feed | a drill's feed down a hole already cut and back out of it: faster than cutting, never a rapid   |
| stand-off     | how far short of the last cut a drill's traverse feed stops                                     |
| mark          | a short name for a stock, a cut or a set of settings, kept to see later whether it changed      |
