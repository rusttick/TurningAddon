# SPDX-License-Identifier: LGPL-2.0-or-later
import itertools
import math

import pytest
from shapes import P, c2_part, quarter

from protolathe.contour import Arc, ContourError, Line, distance
from protolathe.profile import join_same, split_loop


def lines(*points):
    return [Line(a, b) for a, b in itertools.pairwise(points)]


def closed(*points):
    return lines(*points, points[0])


def rotated(loop, by):
    return loop[by:] + loop[:by]


def solid_shaft():
    """The C2 part as a closed outline: its surfaces, the back face and the axis."""
    part = list(c2_part())
    return [*part, Line(part[-1].end, P(0, -1.2)), Line(P(0, -1.2), P(0, 0))]


def bushing():
    """Fixture bushing_bore, drawn the way its sketch is: OD first, then back up the bore."""
    return [
        *lines(P(0.52, 0), P(0.72, 0), P(0.75, -0.03), P(0.75, -1.22), P(0.72, -1.25), P(0.375, -1.25),
               P(0.375, -0.4), P(0.47, -0.4)),
        quarter(P(0.47, -0.4), P(0.5, -0.37), P(0.47, -0.37)),
        *lines(P(0.5, -0.37), P(0.5, -0.02), P(0.52, 0))]


def same(contour, expected):
    assert len(contour) == len(expected)
    for got, want in zip(contour, expected, strict=True):
        assert type(got) is type(want)
        assert distance(got.start, want.start) < 1e-9 and distance(got.end, want.end) < 1e-9
        if isinstance(want, Arc):
            assert got.clockwise == want.clockwise and distance(got.middle, want.middle) < 1e-9


@pytest.mark.parametrize("by", range(7))
@pytest.mark.parametrize("backwards", [False, True])
def test_solid_part_whatever_way_the_outline_is_listed(by, backwards):
    loop = rotated(solid_shaft(), by)
    if backwards:
        loop = [segment.reversed() for segment in reversed(loop)]
    profile = split_loop(loop)
    same(profile.outside, list(c2_part()))
    assert profile.inside is None


@pytest.mark.parametrize("by", range(12))
@pytest.mark.parametrize("backwards", [False, True])
def test_bushing_whatever_way_the_outline_is_listed(by, backwards):
    loop = rotated(bushing(), by)
    if backwards:
        loop = [segment.reversed() for segment in reversed(loop)]
    profile = split_loop(loop)
    same(profile.outside, lines(P(0.52, 0), P(0.72, 0), P(0.75, -0.03), P(0.75, -1.22), P(0.72, -1.25)))
    same(profile.inside, [
        *lines(P(0.52, 0), P(0.5, -0.02), P(0.5, -0.37)),
        quarter(P(0.5, -0.37), P(0.47, -0.4), P(0.47, -0.37)),
        *lines(P(0.47, -0.4), P(0.375, -0.4), P(0.375, -1.25))])
    assert profile.outside[0].start == profile.inside[0].start  # both start at the bore's mouth


def test_blind_bore_stops_at_the_axis():
    # A 118 degree drill point is part of the bore; the axis and the back face are not.
    loop = closed(P(0.25, 0), P(0.5, 0), P(0.5, -1), P(0, -1), P(0, -0.65), P(0.25, -0.5))
    profile = split_loop(loop)
    same(profile.outside, lines(P(0.25, 0), P(0.5, 0), P(0.5, -1)))
    same(profile.inside, lines(P(0.25, 0), P(0.25, -0.5), P(0, -0.65)))


def test_back_that_ends_in_a_point():
    loop = closed(P(0, 0), P(0.5, 0), P(0.5, -1), P(0, -1.5))
    profile = split_loop(loop)
    same(profile.outside, lines(P(0, 0), P(0.5, 0), P(0.5, -1), P(0, -1.5)))
    assert profile.inside is None


def test_an_open_outline_is_refused():
    with pytest.raises(ContourError):
        split_loop(lines(P(0, 0), P(0.5, 0), P(0.5, -1), P(0, -1)))
    with pytest.raises(ContourError):
        split_loop(closed(P(0, 0), P(0.5, 0)))


def test_join_lines_cut_in_two():
    cut = lines(P(0.5, 0), P(0.5, -0.3), P(0.5, -1), P(0.8, -1))
    joined = join_same(cut)
    same(joined, lines(P(0.5, 0), P(0.5, -1), P(0.8, -1)))


def test_join_an_arc_cut_at_a_seam():
    whole = quarter(P(0.3, 0), P(0.5, -0.2), P(0.3, -0.2))
    seam = whole.point_at(math.radians(30))
    pieces = [Arc(whole.start, seam, whole.centre, True), Arc(seam, whole.end, whole.centre, True)]
    joined = join_same([Line(P(0, 0), P(0.3, 0)), *pieces, Line(P(0.5, -0.2), P(0.5, -0.7))])
    assert len(joined) == 3
    same(joined[1:2], [whole])


def test_join_across_the_ends_of_a_closed_outline():
    loop = closed(P(0.5, -0.4), P(0.5, -1), P(0, -1), P(0, 0), P(0.5, 0))  # the X1.0 diameter is cut at Z-0.4
    joined = join_same(loop, closed=True)
    assert len(joined) == 4
    assert any(distance(s.start, P(0.5, 0)) < 1e-9 and distance(s.end, P(0.5, -1)) < 1e-9 for s in joined)


def test_what_is_not_joined():
    corner = lines(P(0.5, 0), P(0.5, -1), P(0.8, -1))
    assert len(join_same(corner)) == 2
    doubled_back = lines(P(0.5, 0), P(0.5, -1), P(0.5, -0.5))
    assert len(join_same(doubled_back)) == 2
    # Tangent arcs of different radius, and arcs that turn opposite ways.
    first = quarter(P(0.3, 0), P(0.5, -0.2), P(0.3, -0.2))
    bigger = Arc.through(first.end, P(0.57, -0.47), P(0.5, -0.74))
    assert len(join_same([first, bigger])) == 2
    s_curve = [first, quarter(P(0.5, -0.2), P(0.7, -0.4), P(0.7, -0.2))]
    assert len(join_same(s_curve)) == 2


def test_join_tolerates_the_kernels_noise():
    # Two pieces of one R0.2 arc whose shared point is 0.00002 mm off the circle.
    whole = quarter(P(0.3, 0), P(0.5, -0.2), P(0.3, -0.2))
    seam = whole.point_at(math.radians(40))
    seam = type(seam)(seam.x + 2e-5, seam.z)
    pieces = [Arc.through(whole.start, whole.point_at(math.radians(20)), seam),
              Arc.through(seam, whole.point_at(math.radians(65)), whole.end)]
    joined = join_same(pieces)
    assert len(joined) == 1 and abs(joined[0].radius - whole.radius) < 1e-3
