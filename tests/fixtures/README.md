# Example parts

PartDesign bodies for the tests, one `.FCStd` each. `make_parts.py` builds them and checks each
part's XZ section; edit the script and re-run, don't edit the files:

    freecadcmd tests/fixtures/make_parts.py

`PARTS="thread_od ball_knob"` in the environment rebuilds only those.

Dimensions are inches. X is the diameter, Z the spindle axis; the front face is at Z 0 and the
part extends toward -Z. Each body is a sketch on the XZ plane revolved about Z. Sketches carry
coincidence constraints only.

## Parts that must produce a program

- **c2_profile**: the contour of machine test C2. Face to X0.6, convex R0.2 to X1.0, straight to
  Z-0.7, concave R0.2 to X1.4, straight to Z-1.2. Its finishing file must match the blocks the
  lathe has already accepted.
- **cone_dressups**: two tapers with PartDesign Fillet and Chamfer features. Three of them sit on
  a cone edge, which FreeCAD stores as B-splines: two are exact R arcs and one is an exact line.
  Each must come out as one arc or one line.
- **bushing_bore**: chamfered OD X1.5, through bore X0.75, counterbore X1.0 by 0.4 deep with an
  R0.03 floor fillet. The section must give both the OD and the ID contour.
- **thread_od**: a 1-8 UNC 2A stud. Thread blank X0.9905 by 1.0 long, 0.07 lead-in chamfer,
  relief to X0.82 from Z-1.0 to Z-1.375 (three pitches) with a 45° entry and an R0.03 corner,
  shoulder to X1.25. One G137, its stroke ending in the relief; the finishing insert must stop
  at the relief, which a grooving tool cuts.
- **thread_shoulder**: X1.0 by 0.75 long up to a square shoulder at X1.3, no relief: the part
  machine test D3 leaves. A thread on it must stop in solid material, short of the shoulder.
- **thread_id**: a collar X2.0 by 1.0 long with a PartDesign Hole on the axis: UNC 1, class 2B,
  threaded, thread not modelled, through. The bore is the tap-drill diameter (22.25 mm). One
  G138 with SI0, its stroke ending one pitch past the back.
- **ball_knob**: an R0.5 ball on an X0.4 neck. The ball is one arc of 156° that passes its
  equator and descends to the neck; an insert reaches only part of it.

## Parts that must be refused

- **tight_fillet**: a shoulder with a concave R0.010 fillet, smaller than any insert's nose
  radius.
- **spline_profile**: a profile with a real B-spline between X0.6 and X1.2.
- **cross_hole**: a stepped shaft with an X0.2 hole drilled across it at Z-0.85. The hole lies
  in the section plane and splits the section into two faces. Refused, naming the Pocket. A
  SubShapeBinder on its Revolution feature is the turned stage and must produce a program.
