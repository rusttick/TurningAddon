# SPDX-License-Identifier: LGPL-2.0-or-later
import math

import pytest
from shapes import IN, P, ball_knob_part, bushing_inside, c2_part, gap, lines, samples, thread_od_part

from protolathe.contour import Arc, Contour, ContourError, Line, distance
from protolathe.offset import offset

NOSE_32 = 0.0313 * IN  # a 1/32 nose
NOSE_64 = 0.0156 * IN  # a 1/64 nose


@pytest.mark.parametrize("part, nose, left", [
    (c2_part, NOSE_32, True), (c2_part, NOSE_64, True), (thread_od_part, NOSE_64, True),
    (ball_knob_part, NOSE_32, True), (bushing_inside, NOSE_64, False),
])
def test_the_nose_centre_stays_one_radius_from_the_contour(part, nose, left):
    contour = part()
    path = offset(contour, nose, left)
    for point in samples(path):
        assert gap(point, contour) == pytest.approx(nose, abs=1e-9)
    for point in samples(contour):  # nothing is gouged; only a sharp inside corner is left uncut
        assert gap(point, path) >= nose - 1e-9
    if part is c2_part:  # no sharp inside corner: every point of the contour is cut
        assert all(gap(point, path) == pytest.approx(nose, abs=1e-9) for point in samples(contour))


def test_c2_path_segment_by_segment():
    path = offset(c2_part(), NOSE_32, left=True)
    kinds = [(type(s).__name__, round(s.radius / IN, 4) if isinstance(s, Arc) else None) for s in path]
    assert kinds == [
        ("Line", None),  # the face, with the nose on its +Z side
        ("Arc", 0.2313),  # round the convex R0.2: larger
        ("Line", None),
        ("Arc", 0.1687),  # into the concave R0.2: smaller
        ("Arc", 0.0313),  # rolling round the sharp corner onto the X1.4 diameter
        ("Line", None)]
    assert distance(path.start, P(0, 0.0313)) < 1e-9
    assert distance(path.end, P(0.7313, -1.2)) < 1e-9
    assert [s.clockwise for s in path if isinstance(s, Arc)] == [True, False, True]


def test_the_tool_side():
    od = Contour([Line(P(0.5, 0), P(0.5, -1))])  # toward the chuck
    assert distance(offset(od, NOSE_32, left=True).start, P(0.5313, 0)) < 1e-9  # outside an OD
    assert distance(offset(od, NOSE_32, left=False).start, P(0.4687, 0)) < 1e-9  # inside a bore


def test_inside_corner_stops_where_the_nose_touches_both_sides():
    step = Contour(lines(P(0.4, 0), P(0.4, -0.5), P(0.6, -0.5), P(0.6, -1)))
    path = offset(step, NOSE_32, left=True)
    assert [type(s).__name__ for s in path] == ["Line", "Line", "Arc", "Line"]
    assert distance(path[0].end, P(0.4313, -0.4687)) < 1e-9  # in the corner, one radius from each face
    assert distance(path[2].centre, P(0.6, -0.5)) < 1e-9  # then round the outside corner


def test_an_inside_radius_smaller_than_the_nose_is_refused():
    # Fixture tight_fillet: R0.010 in the corner.
    from shapes import quarter
    contour = Contour([
        *lines(P(0, 0), P(0.4, 0), P(0.4, -0.5)), quarter(P(0.4, -0.5), P(0.41, -0.51), P(0.41, -0.5)),
        *lines(P(0.41, -0.51), P(0.6, -0.51), P(0.6, -1.0))])
    with pytest.raises(ContourError) as refused:
        offset(contour, NOSE_64, left=True)
    assert refused.value.index == 2 and "inside radius" in str(refused.value)
    with pytest.raises(ContourError) as refused:  # the thread relief's R0.03 corner against a 1/32 nose
        offset(thread_od_part(), NOSE_32, left=True)
    assert refused.value.index == 5


def test_a_groove_narrower_than_the_nose_is_refused():
    groove = Contour(lines(P(0.5, 0), P(0.5, -0.5), P(0.4, -0.5), P(0.4, -0.54), P(0.5, -0.54), P(0.5, -1)))
    with pytest.raises(ContourError) as refused:
        offset(groove, NOSE_32, left=True)
    assert refused.value.index == 2 and "too short" in str(refused.value)  # the groove's floor
    assert len(offset(groove, 0.015 * IN, left=True)) > len(groove)  # a small enough nose fits


def test_the_ball_meets_its_neck_in_an_inside_corner():
    ball = ball_knob_part()
    path = offset(ball, NOSE_32, left=True)
    assert len(path) == len(ball) + 1  # one roll, round the corner onto the X1.2 diameter
    assert math.degrees(path[0].sweep) < math.degrees(ball[0].sweep) - 1  # the nose stops short of the neck
    assert path[0].radius == pytest.approx(ball[0].radius + NOSE_32)


def test_the_distance_must_be_positive():
    with pytest.raises(ValueError):
        offset(c2_part(), 0, left=True)
