# SPDX-License-Identifier: LGPL-2.0-or-later
import pytest
from shapes import IN, P, c2_part, lines, thread_od_part

from protolathe.contour import Contour, ContourError
from protolathe.groove import find, plan
from protolathe.rough import Height

WIDTH = 2.0


def relief():
    part = thread_od_part()
    return part, find(part, 0.41 * IN, -1.2 * IN, -1.3 * IN)


def square(width=0.2):
    part = Contour(lines(P(0, 0), P(0.5, 0), P(0.5, -0.4), P(0.4, -0.4), P(0.4, -0.4 - width), P(0.5, -0.4 - width),
                         P(0.5, -1.0)))
    return part, find(part, 0.4 * IN, -0.41 * IN, (-0.39 - width) * IN)


def cut(part, groove, **settings):
    return plan(part, groove, **{"width": WIDTH, "step": 1.5, "leave": 0.1, "stock": 0.65 * IN, "clear": 1.0, **settings})


def test_a_groove_is_found_from_its_floor():
    _, groove = relief()
    assert (groove.floor / IN, groove.top / IN) == pytest.approx((0.41, 0.9905 / 2))
    assert (groove.front / IN, groove.back / IN) == pytest.approx((-1.0, -1.375))


def test_a_diameter_with_no_walls_is_no_groove():
    with pytest.raises(ContourError, match="no wall on both sides"):
        find(c2_part(), 0.5 * IN, -0.3 * IN, -0.6 * IN)
    with pytest.raises(ContourError, match="not a plain diameter"):
        find(c2_part(), 0.2 * IN, -0.3 * IN, -0.6 * IN)


@pytest.mark.parametrize("make", [relief, square])
@pytest.mark.parametrize("leave", [0.0, 0.1])
def test_the_insert_never_goes_into_the_part(make, leave):
    part, groove = make()
    surface = Height(part)
    for rapid, corner in cut(part, groove, leave=leave):
        for step in range(41):  # along the insert's edge, its ends a hair inside
            z = corner.z + 0.006 + (WIDTH - 0.012) * step / 40
            assert corner.x >= surface.at(z) - 0.006, (rapid, corner, z)


def test_walls_and_floor_are_cut_to_size():
    part, groove = square()
    feeds = [corner for rapid, corner in cut(part, groove) if not rapid]
    assert min(corner.x for corner in feeds) == pytest.approx(0.4 * IN)
    assert min(corner.z for corner in feeds) == pytest.approx(-0.6 * IN)  # its own corner is on the back wall
    assert max(corner.z for corner in feeds) == pytest.approx(-0.4 * IN - WIDTH)  # the other on the front one
    floor = sorted(corner.z for corner in feeds if corner.x == pytest.approx(0.4 * IN))
    assert floor[-1] - floor[0] >= 0.2 * IN - WIDTH - 1e-6


def test_an_insert_as_wide_as_the_groove_goes_in_once():
    part, groove = square(width=WIDTH / IN)
    feeds = [corner for rapid, corner in cut(part, groove) if not rapid]
    assert len(feeds) == 1 and feeds[0].x == pytest.approx(0.4 * IN)


def test_an_insert_wider_than_the_groove_is_refused():
    part, groove = square(width=0.05)
    with pytest.raises(ContourError, match="use a narrower one"):
        cut(part, groove)
