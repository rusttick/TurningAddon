# SPDX-License-Identifier: LGPL-2.0-or-later
import math

import pytest
from shapes import IN, P, c2_part, quarter

from protolathe.contour import Arc, Contour, ContourError, Line, Point, distance


def test_direction_comes_from_the_points():
    # Round 1: on an OD cut toward the chuck a convex corner is clockwise (G02), a concave
    # fillet counter-clockwise (G03).
    convex = quarter(P(0.3, 0), P(0.5, -0.2), P(0.3, -0.2))
    concave = quarter(P(0.5, -0.7), P(0.7, -0.9), P(0.7, -0.7))
    assert convex.clockwise and not concave.clockwise
    assert convex.radius == pytest.approx(0.2 * IN) and concave.radius == pytest.approx(0.2 * IN)
    assert distance(convex.centre, P(0.3, -0.2)) < 1e-9


def test_reversing_an_arc_reverses_its_direction_only():
    arc = quarter(P(0.3, 0), P(0.5, -0.2), P(0.3, -0.2))
    back = arc.reversed()
    assert back.start == arc.end and back.end == arc.start and back.clockwise != arc.clockwise
    assert back.sweep == pytest.approx(arc.sweep) == pytest.approx(math.pi / 2)
    assert distance(back.middle, arc.middle) < 1e-9


def test_points_along_an_arc():
    arc = quarter(P(0.3, 0), P(0.5, -0.2), P(0.3, -0.2))
    assert distance(arc.point_at(0), arc.start) < 1e-9
    assert distance(arc.point_at(arc.sweep), arc.end) < 1e-9
    assert distance(arc.middle, arc.centre) == pytest.approx(arc.radius)
    assert arc.length == pytest.approx(0.2 * IN * math.pi / 2)


def test_long_way_round():
    # The same ends and centre, passing the far side: 270 degrees, the other direction.
    short = quarter(P(0.3, 0), P(0.5, -0.2), P(0.3, -0.2))
    far = Arc.through(short.start, P(0.1, -0.2), short.end)
    assert far.clockwise != short.clockwise
    assert far.sweep == pytest.approx(1.5 * math.pi)


def test_three_points_in_a_line_make_no_arc():
    with pytest.raises(ContourError):
        Arc.through(P(0, 0), P(0.1, 0), P(0.2, 0))


def test_contour_must_be_connected():
    with pytest.raises(ContourError) as error:
        Contour([Line(P(0, 0), P(0.3, 0)), Line(P(0.3001, 0), P(0.5, -0.2))])
    assert error.value.index == 1


def test_contour_refuses_a_segment_with_no_length():
    with pytest.raises(ContourError) as error:
        Contour([Line(P(0, 0), P(0.3, 0)), Line(P(0.3, 0), P(0.3, 0))])
    assert error.value.index == 1


def test_contour_refuses_an_arc_whose_ends_disagree_about_the_radius():
    with pytest.raises(ContourError):
        Contour([Arc(P(0.3, 0), P(0.5, -0.21), P(0.3, -0.2), clockwise=True)])
    with pytest.raises(ContourError):
        Contour([])


def test_reversed_contour():
    part = c2_part()
    back = part.reversed()
    assert back.start == part.end and back.end == part.start and len(back) == len(part)
    assert [isinstance(s, Arc) for s in back] == [isinstance(s, Arc) for s in reversed(part.segments)]


def test_extended_continues_the_direction_at_each_end():
    part = c2_part()
    longer = part.extended(before=0.05 * IN, after=0.1 * IN)
    assert len(longer) == len(part) + 2 and longer.segments[1:-1] == part.segments
    assert distance(longer.start, P(-0.05, 0)) < 1e-9  # the face runs outward, so its lead-in is past centre
    assert distance(longer.end, P(0.7, -1.3)) < 1e-9
    arc = quarter(P(0.3, 0), P(0.5, -0.2), P(0.3, -0.2))
    curved = Contour([arc]).extended(before=1.0, after=1.0)
    assert distance(curved.start, Point(arc.start.x - 1.0, arc.start.z)) < 1e-9  # tangent: it starts heading +X
    assert distance(curved.end, Point(arc.end.x, arc.end.z - 1.0)) < 1e-9  # and ends heading -Z
    assert part.extended().segments == part.segments


def test_contour_survives_storing():
    import json
    part = c2_part()
    again = Contour.from_data(json.loads(json.dumps(part.to_data())))
    assert again.segments == part.segments
