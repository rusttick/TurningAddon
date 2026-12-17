# SPDX-License-Identifier: LGPL-2.0-or-later
import itertools

import pytest
from shapes import IN, P, bushing_inside, c2_part, gap, lines, quarter, samples

from protolathe.bore import mirrored
from protolathe.contour import Arc, Contour, ContourError, Line, Point, distance
from protolathe.faces import fitted, led_in, led_in_from_the_front, runs
from protolathe.offset import offset

LEAD = ROOM = 1.0  # mm


def steps():
    """Two diameters with square shoulders."""
    return Contour(lines(P(0, 0), P(0.2, 0), P(0.2, -0.6), P(0.35, -0.6), P(0.35, -0.9)))


def tapers():
    """A chamfer, a diameter, a fillet smaller than a 0.8 mm nose, a shoulder, a taper."""
    return Contour([
        *lines(P(0, 0), P(0.4, 0), P(0.5, -0.1), P(0.5, -0.67)), quarter(P(0.5, -0.67), P(0.53, -0.7), P(0.53, -0.67)),
        *lines(P(0.53, -0.7), P(0.7, -0.7), P(0.8, -1.1), P(0.8, -1.4))])


def bore():
    """The bushing's bore as the outside of a part."""
    return mirrored(bushing_inside(), 40.0)


def cut(part, wanted, nose):
    """The nose's path for each run of the wanted segments, as Turn Finish puts them together."""
    paths = []
    for run in runs(part, wanted):
        surface = fitted(run, part, nose)
        way = surface.extended(LEAD) if run.start == part.start else led_in(surface, nose, LEAD, ROOM)
        paths.append(offset(way, nose, left=True))
    return paths


def choices(part):
    return [wanted for wanted in itertools.product((False, True), repeat=len(part)) if any(wanted)]


@pytest.mark.parametrize("nose", [0.2, 0.4, 0.8])
@pytest.mark.parametrize("make", [steps, c2_part, tapers, bore])
def test_any_choice_of_faces_is_cut_as_far_as_the_nose_goes_and_the_part_is_left_whole(make, nose):
    part, tried = make(), 0
    for wanted in choices(part):
        try:
            paths = cut(part, wanted, nose)
        except ContourError:  # a wanted fillet smaller than the nose
            assert any(want and isinstance(item, Arc) and not item.clockwise and item.radius <= nose
                       for want, item in zip(wanted, part, strict=True)), wanted
            continue
        tried += 1
        assert min(gap(point, part) for path in paths for point in samples(path, 12)) >= nose - 1e-4, wanted
        for item in (item for want, item in zip(wanted, part, strict=True) if want):
            for point in samples(Contour([item]), 12)[1:-1]:
                # Where the nose would touch that point, from the surface moved out by its radius.
                moved = offset(Contour([item]), nose, left=True) if not (
                    isinstance(item, Arc) and not item.clockwise and item.radius <= nose) else None
                centre = min(samples(moved, 12), key=lambda place: distance(place, point))
                if gap(centre, part) >= nose - 1e-6:
                    assert min(gap(centre, path) for path in paths) < 0.002, (wanted, point)
    assert tried > 5


@pytest.mark.parametrize("make", [steps, c2_part, tapers])
def test_a_front_face_that_is_not_wanted_is_not_cut(make):
    part, nose = make(), 0.4
    face = Contour([part[0]])
    for wanted in choices(part):
        if wanted[0] or (isinstance(part[1], Arc) and wanted[1]):  # a rounded edge runs into the face
            continue
        for path in cut(part, wanted, nose):
            assert min(point.x for point in samples(path)) > face.end.x
            assert min(gap(point, face) for point in samples(path, 40)) > nose - 1e-4
            assert all(point.x >= part[1].start.x for point in (path.start, path.end))


def test_the_numbers_of_a_cut_are_the_part_s():
    part, nose = steps(), 0.8
    (run,) = runs(part, [False, True, True, True])
    way = led_in(fitted(run, part, nose), nose, LEAD, ROOM)
    top = LEAD + 2 * nose
    expected = [Point(0.2 * IN + nose + ROOM, top), Point(0.2 * IN, top), *(item.end for item in part[1:])]
    assert len(way) == len(expected) - 1  # the way in and the first diameter are one line
    for got, want in zip([way.start, *(item.end for item in way)], expected, strict=True):
        assert distance(got, want) < 1e-5


def test_a_diameter_alone_ends_where_the_nose_meets_the_shoulder():
    part, nose = steps(), 0.8
    (run,) = runs(part, [False, True, False, False])
    surface = fitted(run, part, nose)
    assert surface.start == part[1].start
    assert distance(surface.end, Point(0.2 * IN, -0.6 * IN + nose)) < 1e-5


def test_a_shoulder_alone_is_reached_beside_the_diameter_in_front_of_it():
    part, nose = steps(), 0.8
    (run,) = runs(part, [False, False, True, False])
    way = led_in(fitted(run, part, nose), nose, LEAD, ROOM)
    assert [distance(way[1].start, way[1].end) > 0, isinstance(way[1], Line)] == [True, True]
    assert way[1].end.x == pytest.approx(0.2 * IN, abs=1e-5) and way[1].end.z == pytest.approx(-0.6 * IN, abs=1e-5)


def test_one_diameter_in_two_faces_is_one_line():
    part = Contour(lines(P(0, 0), P(0.2, 0), P(0.2, -0.01), P(0.2, -0.6), P(0.35, -0.6)))
    (run,) = runs(part, [False, True, True, False])
    assert len(led_in(fitted(run, part, 0.8), 0.8, LEAD, ROOM)) == 2


@pytest.mark.parametrize("start", [
    lines(P(0, 0), P(0.4, 0)), lines(P(0, 0), P(0.4, -0.1)), lines(P(0, 0), P(0.1, -0.6)), [quarter(P(0, 0), P(0.4, -0.4), P(0, -0.4))]])
def test_the_way_in_from_the_front_is_clear_and_meets_the_cut_early(start):
    nose, cut = 0.8, Contour(start)
    way = led_in_from_the_front(cut, nose, LEAD, clear=nose + ROOM)
    assert way[0].heading() == pytest.approx((0, -1)) and way.start.z >= nose + ROOM and way.start.x < 0
    assert way.end == cut.end
    path = offset(way, nose, left=True)
    hx, hz = cut[0].heading()
    # The nose leaves its first line for the cut's own, LEAD before the cut.
    touch = Point(path[0].end.x + hz * nose, path[0].end.z - hx * nose)
    assert distance(touch, Point(-LEAD * hx, -LEAD * hz)) < 1e-9


def test_the_way_in_stays_on_its_side_of_the_axis():
    part = steps()
    (run,) = runs(part, [False, True, False, False])
    assert led_in(run, 0.4, LEAD, ROOM, furthest=0.2 * IN + 0.7).start.x == pytest.approx(0.2 * IN + 0.7)


def test_a_floor_narrower_than_the_nose_is_refused():
    part = Contour(lines(P(0.5, 0), P(0.5, -0.5), P(0.4, -0.5), P(0.4, -0.55), P(0.5, -0.55), P(0.5, -1)))
    (run,) = runs(part, [False, False, True, False, False])
    with pytest.raises(ContourError, match="does not fit"):
        fitted(run, part, 0.8)
