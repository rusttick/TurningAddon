# SPDX-License-Identifier: LGPL-2.0-or-later
import itertools
import math

import pytest
from shapes import IN, P, bushing_inside, lines, quarter, samples

from protolathe.bore import (
    bar_room,
    bored_length,
    bored_stroke,
    mirrored,
    narrowest,
    threaded_bore,
    way_out,
)
from protolathe.contour import Contour, ContourError, Line, Point, distance
from protolathe.offset import offset

NOSE = 0.4  # mm
GAP = 0.5


def moves(path):
    points = [point for segment in path for point in samples(Contour([segment]), 40)]
    return list(itertools.pairwise(points))


def blind():
    """A flat-bottomed hole of diameter 1.0, 0.8 deep, with an R0.05 corner, cut to its centre."""
    return Contour([Line(P(0.5, 0), P(0.5, -0.75)), quarter(P(0.5, -0.75), P(0.45, -0.8), P(0.45, -0.75)),
                    Line(P(0.45, -0.8), P(0, -0.8))])


def grooved():
    """A bore of diameter 0.8 with a relief to 1.0 near its end."""
    return Contour(lines(P(0.4, 0), P(0.4, -0.5), P(0.5, -0.6), P(0.5, -0.9)))


@pytest.mark.parametrize("z, radius", [(0.1, math.inf), (-0.2, 0.5), (-0.39, 0.47 + math.sqrt(0.03**2 - 0.02**2)),
                                       (-0.4, 0.375), (-1.0, 0.375)])
def test_narrowest_between_the_mouth_and_a_depth(z, radius):
    # The mouth at 1.04, a counterbore of 1.0 with an R0.03 corner on its floor, a bore of 0.75.
    assert narrowest(bushing_inside(), z * IN) == pytest.approx(radius * IN if radius < math.inf else radius)


def test_a_relief_does_not_hide_the_narrow_mouth_in_front_of_it():
    assert narrowest(grooved(), -0.9 * IN) == pytest.approx(0.4 * IN)


def test_the_innermost_point_of_an_arc_counts():
    neck = Contour([quarter(P(0.5, -0.1), P(0.4, -0.2), P(0.5, -0.2)), quarter(P(0.4, -0.2), P(0.5, -0.3), P(0.5, -0.2))])
    assert narrowest(neck, -0.3 * IN) == pytest.approx(0.4 * IN)


def test_out_of_a_bore_inward_first_then_along_z():
    path = offset(bushing_inside(), NOSE, left=False)
    out = way_out(path, GAP, 5.0)
    lane = 0.375 * IN - NOSE - GAP
    assert [tuple(point) for point in out] == [pytest.approx((lane, -1.25 * IN)), pytest.approx((lane, 5.0))]


def test_off_a_floor_along_z_not_past_the_axis():
    path = offset(blind(), NOSE, left=False)
    assert distance(path.end, Point(0, -0.8 * IN + NOSE)) < 1e-9
    off, safe = way_out(path, GAP, 5.0)
    assert distance(off, Point(0, -0.8 * IN + NOSE + GAP)) < 1e-9
    assert distance(safe, Point(0, 5.0)) < 1e-9


def test_out_of_a_relief_the_tool_clears_the_bore_in_front_of_it():
    path = offset(grooved(), NOSE, left=False)
    out = way_out(path, GAP, 5.0)
    assert out[0].x == pytest.approx(0.5 * IN - NOSE - GAP)  # off the relief's floor
    assert out[1].x == out[2].x == pytest.approx(0.4 * IN - NOSE - GAP)  # then inside the bore


def test_a_bar_must_fit_the_bore_with_room_to_back_off():
    contour = bushing_inside()
    path = offset(contour, NOSE, left=False)
    cut = moves(path)
    room, place = bar_room(contour, cut, NOSE)
    assert room == pytest.approx(0.75 * IN)  # the bore itself, with the tip on its wall
    assert place.z < -0.4 * IN + NOSE
    out = list(itertools.pairwise([path.end, *way_out(path, GAP, 5.0)]))
    assert bar_room(contour, cut + out, NOSE)[0] == pytest.approx(0.75 * IN - GAP)


def test_a_floor_cut_to_the_centre_halves_the_room():
    contour = blind()
    path = offset(contour, NOSE, left=False)
    room, place = bar_room(contour, moves(path), NOSE)
    # The tip reaches one nose radius past the axis; the bar's far side meets the corner opposite.
    corner = 0.45 * IN + math.sqrt((0.05 * IN) ** 2 - (0.05 * IN - NOSE) ** 2)
    assert room == pytest.approx(NOSE + corner, abs=1e-6)
    assert place.x == pytest.approx(0, abs=1e-9)


def test_in_front_of_the_part_any_bar_fits():
    assert bar_room(bushing_inside(), [(Point(0, 5.0), Point(10, 5.0))], NOSE)[0] == math.inf


# A 1-8 thread in a bore of 0.876, cut to a major diameter of 1.0175.
RADIUS, TIP, PITCH = 0.438, 0.50875, 0.125


def bored(*behind, mouth=()):
    """A bore one inch deep with a square mouth, unless one is given, then the points behind it."""
    return Contour(lines(*(mouth or [P(RADIUS, 0)]), P(RADIUS, -1.0), *behind))


def threaded(contour, front=0.0):
    return bored_length(contour, RADIUS * IN, front * IN, -1.0 * IN, TIP * IN)


def ends(contour, room=0.0, run_out=1.0):
    begin, end = bored_stroke(*threaded(contour), 3 * PITCH * IN, run_out * PITCH * IN, room * IN)
    return begin / IN, end / IN


def test_a_mirrored_bore_is_an_outside():
    again = mirrored(mirrored(bushing_inside(), 30.0), 30.0)
    assert all(distance(a.start, b.start) < 1e-9 and distance(a.end, b.end) < 1e-9
               for a, b in zip(again, bushing_inside(), strict=True))
    flipped = mirrored(bushing_inside(), 30.0)
    assert flipped.start.x == pytest.approx(30.0 - 0.52 * IN)
    assert [segment.clockwise for segment in flipped if hasattr(segment, "clockwise")] == [False]


def test_a_through_bore_is_threaded_past_the_back():
    assert ends(bored()) == pytest.approx((0.375, -1.125))
    assert ends(bored(), run_out=2.5) == pytest.approx((0.375, -1.3125))
    assert ends(bored(P(RADIUS + 0.02, -1.02))) == pytest.approx((0.375, -1.145))  # a chamfer at the back
    assert ends(bored(P(RADIUS + 0.1, -1.1))) == pytest.approx((0.375, -1.225))  # deeper than the thread: no relief yet


def test_a_relief_before_the_back_is_used():
    assert ends(bored(P(0.55, -1.0), P(0.55, -1.2)))[1] == pytest.approx(-1.1)  # its middle
    assert ends(bored(P(0.55, -1.0), P(0.55, -1.2), P(RADIUS, -1.2), P(RADIUS, -1.5)))[1] == pytest.approx(-1.1)


def test_a_blind_bore_ends_short_of_its_floor():
    length, leaves = threaded(bored(P(0, -1.0)))
    assert (length.relief, leaves) == (None, None)
    assert length.wall == pytest.approx(-1.0 * IN)
    assert ends(bored(P(0, -1.0)), room=0.1)[1] == pytest.approx(-0.9)
    with_relief = bored(P(0.55, -1.0), P(0.55, -1.2), P(0, -1.2))
    assert ends(with_relief)[1] == pytest.approx(-1.1)
    assert ends(with_relief, room=0.15)[1] == pytest.approx(-1.05)


def test_the_run_in_starts_at_the_mouth_s_chamfer():
    chamfered = bored(mouth=[P(0.5, 0.0), P(RADIUS, 0.0 - (0.5 - RADIUS))])
    assert threaded(chamfered, -(0.5 - RADIUS))[0].entry == pytest.approx(0.0)
    sunk = bored(mouth=[P(0.7, 0.0), P(0.7, -0.3), P(RADIUS, -0.3)])  # a counterbore wider than the thread
    assert threaded(sunk, -0.3)[0].entry == pytest.approx(-0.3 * IN)


def test_a_face_that_is_not_the_bore_is_refused():
    with pytest.raises(ContourError, match="bore open at the part's front"):
        bored_length(bored(), 0.3 * IN, 0, -1.0 * IN, TIP * IN)


def test_the_threaded_bore_is_wide_as_far_as_the_thread_goes():
    blind_bore = bored(P(0, -1.0))
    cut = threaded_bore(blind_bore, TIP * IN, -0.8 * IN, 0.375 * IN)
    assert [(segment.end.x / IN, segment.end.z / IN) for segment in cut] == [
        pytest.approx(point) for point in [(TIP, -0.8), (RADIUS, -0.8), (RADIUS, -1.0), (0, -1.0)]]
    assert cut.start.x == pytest.approx(TIP * IN)
    relieved = bored(P(0.55, -1.0), P(0.55, -1.2))  # a relief deeper than the thread keeps its shape
    cut = threaded_bore(relieved, TIP * IN, -1.1 * IN, 0.375 * IN)
    assert distance(cut.end, P(0.55, -1.2)) < 1e-9
    assert max(point.x for segment in cut for point in (segment.start, segment.end)) == pytest.approx(0.55 * IN)


def test_an_arc_in_the_way_is_cut_at_the_tip():
    cut = threaded_bore(bushing_inside(), 0.49 * IN, -2 * IN, 1 * IN)
    assert min(point.x for segment in cut for point in samples(Contour([segment]))) == pytest.approx(0.49 * IN)
    assert distance(cut.end, P(0.49, -1.25)) < 1e-9
