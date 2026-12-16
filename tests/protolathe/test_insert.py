# SPDX-License-Identifier: LGPL-2.0-or-later
import math

import pytest
from shapes import ball_knob_part, c2_part, thread_od_part

from protolathe.insert import steepest_descent, way_down, way_up


@pytest.mark.parametrize(("corner", "lead", "down"), [(35, 93, 52), (80, 95, 5), (55, 93, 32)])
def test_an_edge_goes_down_as_far_as_its_own_angle(corner, lead, down):
    # Two edges from the nose: the trailing one `down` degrees above the axis, the leading one past square.
    nose = 0.8
    trailing = math.radians(down)
    leading = math.radians(down + corner)
    points = []
    for along in (0.0, 10.0):
        points.append((along * math.sin(trailing) - nose * math.cos(trailing),
                       along * math.cos(trailing) + nose * math.sin(trailing)))
        points.append((along * math.sin(leading) + nose * math.cos(leading),
                       along * math.cos(leading) - nose * math.sin(leading)))
    assert way_down(points, nose) == pytest.approx(down, abs=0.1)
    assert way_up(points, nose) == (90.0 if lead >= 90 else pytest.approx(lead, abs=0.1))


def test_how_steeply_a_part_goes_down():
    assert steepest_descent(c2_part()) == 0.0
    assert steepest_descent(thread_od_part()) == pytest.approx(45.0)
    assert steepest_descent(ball_knob_part()) > 60.0
