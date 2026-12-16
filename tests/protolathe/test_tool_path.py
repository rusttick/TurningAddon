# SPDX-License-Identifier: LGPL-2.0-or-later
"""Where FreeCAD applies the nose radius: the file holds the tool's path with G40, and the part comes out the same."""

import math

import pytest
from shapes import IN, P, bushing_inside, c2_part, gap, lines, quarter, samples

from protolathe.arcs import absorb_short
from protolathe.cam import Feed, Finish, Spindle, program
from protolathe.contour import Arc, Contour, Line, Point, distance
from protolathe.converter import arc_centre, events
from protolathe.machine import CONTROL, FREECAD, NOSE_CENTRE, TOOL_TIP, Machine
from protolathe.offset import offset

ROUNDING = 0.004  # mm: four decimals of an inch, on two ends
NOSES = (0.2, 0.4, 0.7)


def tapers():
    """A chamfer, a taper that meets a diameter, a fillet, a shoulder."""
    return Contour([
        *lines(P(0, 0), P(0.4, 0), P(0.45, -0.05), P(0.5, -0.4), P(0.5, -0.65)),
        quarter(P(0.5, -0.65), P(0.55, -0.7), P(0.55, -0.65)), *lines(P(0.55, -0.7), P(0.7, -0.7), P(0.7, -1.0))])


def cut(path, nose, side="left", bar=False):
    return Finish(tool=10, side=side, spindle=Spindle(False, 500), feed=Feed(False, 5.0), path=path,
                  approach=(P(1, 0.2),), retract=(P(1, -1),), nose=nose, bar=bar)


def nose_centres(text, dx, dz):
    """Points the centre of the nose passes in a posted file, when it is that far from the point the file moves."""
    points = []
    for event in events(text):
        if event.kind not in ("TURN", "ARC"):
            continue
        assert event.offset == "CENTER"
        start, end = (Point(x / 2 * IN, z * IN) for x, z in (event.begin, event.end))
        if event.kind == "ARC":
            x, z = arc_centre(event)
            segment = Arc(start, Point(*end), Point(x * IN, z * IN), event.direction == 1)
            points += [segment.point_at(segment.sweep * step / 12) for step in range(13)]
        else:
            points += samples(Contour([Line(start, end)]), 12)
    return [Point(point.x + dx, point.z + dz) for point in points]


@pytest.mark.parametrize("nose", NOSES)
@pytest.mark.parametrize("follows", [TOOL_TIP, NOSE_CENTRE])
@pytest.mark.parametrize("make, side, bar", [
    (c2_part, "left", False), (tapers, "left", False), (bushing_inside, "right", True),
    (lambda: Contour(lines(P(0.6, 0), P(0, 0))), "right", False)])  # the last is a facing pass
def test_the_nose_goes_beside_the_part(make, side, bar, follows, nose):
    part = make()
    text = program("T", [cut(part, nose, side, bar)], Machine(nose_radius_by=FREECAD, g40_follows=follows))
    assert "G41" not in text and "G42" not in text and text.count("G40 G01") == 1
    tip = follows == TOOL_TIP
    centres = nose_centres(text, (-nose if bar else nose) if tip else 0.0, nose if tip else 0.0)
    path = offset(part, nose, left=side == "left")
    for point in centres:
        assert gap(point, part) == pytest.approx(nose, abs=ROUNDING)
        assert gap(point, path) < ROUNDING
    for point in samples(path):  # and all of it
        assert min(distance(point, other) for other in centres) < 1.0


def test_straight_cuts_read_as_the_sizes_cut_where_g40_follows_the_tip():
    text = program("T", [cut(c2_part(), 0.4)], Machine(nose_radius_by=FREECAD, g40_follows=TOOL_TIP))
    diameters = {event.end[0] for event in events(text) if event.kind == "TURN" and event.begin[0] == event.end[0]}
    assert diameters == {1.0, 1.4}
    assert {event.end[1] for event in events(text) if event.kind == "TURN" and event.begin[1] == event.end[1]} == {0.0}


def test_the_rapids_move_with_the_path():
    by = {name: events(program("T", [cut(c2_part(), 0.4)], Machine(nose_radius_by=name, g40_follows=TOOL_TIP)))
          for name in (CONTROL, FREECAD)}
    ours, theirs = (by[name][-1] for name in (FREECAD, CONTROL))
    assert ours.kind == theirs.kind == "POSITION"
    assert ours.end[0] == pytest.approx(theirs.end[0] - 0.8 / IN, abs=1e-4)
    assert ours.end[1] == pytest.approx(theirs.end[1] - 0.4 / IN, abs=1e-4)


def test_the_control_s_own_files_do_not_change():
    plain = program("T", [cut(c2_part(), 0.4)])
    assert "G41 G01" in plain and program("T", [cut(c2_part(), 0.0)]) == plain
    # What G40 follows makes no difference to a file the control compensates.
    assert program("T", [cut(c2_part(), 0.4)], Machine(g40_follows=TOOL_TIP)) == plain


def test_a_cut_must_say_what_its_nose_radius_is():
    with pytest.raises(ValueError, match="nose radius"):
        program("T", [cut(c2_part(), 0.0)], Machine(nose_radius_by=FREECAD))


@pytest.mark.parametrize("kink", [1e-6, 1e-4, 0.003, 0.01])  # radians
@pytest.mark.parametrize("turn", [1, -1])
def test_edges_that_are_nearly_tangent_leave_no_sliver(kink, turn):
    # A taper into a round of radius 5, out of tangent by a little either way: the nose rolls round that on next
    # to nothing, and the taper and the round carried on need not meet.
    slope, radius, start = math.radians(10), 5.0, Point(10.0, -10.0)
    along = slope - turn * kink  # the round's heading where it starts; smaller turns away from the tool

    def on(swept):
        angle = along - swept
        return Point(start.x + radius * (math.cos(angle) - math.cos(along)),
                     start.z + radius * (math.sin(angle) - math.sin(along)))

    part = Contour([Line(Point(start.x - 8 * math.sin(slope), start.z + 8 * math.cos(slope)), start),
                    Arc.through(start, on(0.1), on(0.2))])
    assert part[1].clockwise and part[1].radius == pytest.approx(radius)
    beside = offset(part, 0.8, left=True)
    assert len(beside) == (3 if turn > 0 and kink > 1e-6 else 2)  # the smallest is as good as tangent
    machine = Machine(nose_radius_by=FREECAD, g40_follows=TOOL_TIP)
    text = program("T", [cut(part, 0.8)], machine)
    for event in events(text):
        if event.kind in ("TURN", "ARC"):
            long = math.hypot((event.end[0] - event.begin[0]) / 2, event.end[1] - event.begin[1])
            assert long > machine.minimum_segment_inch - 1e-4
    for point in nose_centres(text, 0.8, 0.8):
        assert gap(point, part) == pytest.approx(0.8, abs=machine.minimum_segment)


def test_short_pieces_are_taken_up_by_their_neighbours():
    arc = quarter(P(0.5, -0.5), P(0.7, -0.7), P(0.7, -0.5))
    nudged = Point(arc.start.x, arc.start.z + 0.005)
    path = Contour([Line(P(0.5, 0), nudged), Line(nudged, arc.start), arc, Line(arc.end, P(0.9, -0.7))])
    out = absorb_short(path, 0.0127)
    assert [type(item) for item in out] == [Line, Arc, Line]
    assert out.start == path.start and out.end == path.end
    for point in samples(out):
        assert gap(point, path) < 0.0064
    assert absorb_short(out, 0.0127).segments == out.segments


def test_a_path_shorter_than_the_least_is_left_alone():
    path = Contour(lines(P(0.5, 0), Point(0.5 * IN, -0.005)))
    assert absorb_short(path, 0.0127).segments == path.segments
