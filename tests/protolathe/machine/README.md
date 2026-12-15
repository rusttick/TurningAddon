# Programs the lathe has accepted

Copied unchanged from machine rounds 2 and 3 (TRL 1630SX, software 5.11). The tests compare the
writer and the converter model against them.

- **C1.CAM**: compensation. 13 events. G40 → CENTER (events 2–3), G42 → RIGHT (6–7), G41 → LEFT
  (10–11).
- **C2.CAM**: a finishing contour. 7 events: TURN, TURN, ARC (convex), TURN, ARC (concave), TURN,
  POSITION. Event 1 showed comment `N70 FACE `, tool offset RIGHT, SURFACE SPEED 400 and FEED PER
  REV 0.0050; the other events showed only their N number.
- **C3.CAM**: short segments. 18 events.
- **C4.CAM**: a G137 thread. Opened as a THREAD event: side OUTSIDE (SI1), pitch 0.125, 1 start.
  LOOK and an air run were fine. How many events the file made was not recorded.
- **D5.CAM**: a posted finish and a G138 thread. 11 events, the THREAD last, X MINOR 0.8366. The G00
  after the thread made none. Opened, not run.
- **D8.CAM**: G40 moves with line feeds alone. 5 events. With carriage returns as well it ran under
  CENTER with T11 at R 0 and at R 0.25: the second time the tip went 0.25 deeper in X and in Z, so
  the programmed path is the nose centre's.
