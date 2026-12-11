# SPDX-License-Identifier: LGPL-2.0-or-later
import math

import pytest
from shapes import IN, P, c2_path

from protolathe.contour import Arc, Contour, ContourError, Line, Point
from protolathe.machine import SLX, Machine
from protolathe.rounding import Move, round_contour


def test_c2_rounds_to_the_blocks_the_lathe_accepted():
    rounded = round_contour(c2_path(), SLX)
    assert rounded.start == (0.0, 0.1)
    assert rounded.moves == (
        Move("line", 0.0, 0.0),
        Move("line", 0.6, 0.0),
        Move("cw", 1.0, -0.2, 0.0, -0.2),
        Move("line", 1.0, -0.7),
        Move("ccw", 1.4, -0.9, 0.2, 0.0),
        Move("line", 1.4, -1.2),
    )


def test_x_is_a_diameter_and_values_have_the_machines_decimals():
    contour = Contour([Line(Point(12.34567, 1.00004), Point(20.00001, -7.77777))])
    inch = round_contour(contour, SLX)
    assert inch.start == (round(2 * 12.34567 / IN, 4), round(1.00004 / IN, 4))
    mm = round_contour(contour, Machine(units="mm"))
    assert mm.start == (24.691, 1.0) and mm.moves == (Move("line", 40.0, -7.778),)


def test_no_negative_zero():
    rounded = round_contour(Contour([Line(Point(5, -1e-7), Point(-1e-7, -10))]), SLX)
    assert str(rounded.start[1]) == "0.0" and str(rounded.moves[0].x) == "0.0"


def test_arc_centre_is_refitted_to_the_rounded_ends():
    # Ends that do not fall on the 0.0001 grid: the written centre must still be the same
    # distance from both rounded ends, and that distance the model radius.
    arc = Arc.through(Point(7.123456, -3.337), Point(11.9, -6.2), Point(13.33333, -11.98765))
    move = round_contour(Contour([Line(Point(7.123456, 5), arc.start), arc]), SLX).moves[1]
    start = (round(2 * arc.start.x / IN, 4) / 2, round(arc.start.z / IN, 4))
    centre = (start[0] + move.i, start[1] + move.k)
    to_start = math.hypot(centre[0] - start[0], centre[1] - start[1])
    to_end = math.hypot(centre[0] - move.x / 2, centre[1] - move.z)
    assert abs(to_start - to_end) < 1.5e-4
    assert abs(to_start - arc.radius / IN) < 1e-4
    assert move.kind == ("cw" if arc.clockwise else "ccw")


def test_refusals_name_the_segment():
    long_arc = Arc.through(P(0.3, 0), P(0.1, -0.2), P(0.5, -0.2))  # 270 degrees
    with pytest.raises(ContourError) as error:
        round_contour(Contour([Line(P(0.3, 0.1), P(0.3, 0)), long_arc]), SLX)
    assert error.value.index == 1 and "120 degrees" in str(error.value)
    with pytest.raises(ContourError) as error:  # shorter than half the last decimal
        round_contour(Contour([Line(P(0.3, 0.1), P(0.3, 0)), Line(P(0.3, 0), P(0.3, -0.00001))]), SLX)
    assert error.value.index == 1
    with pytest.raises(ContourError) as error:  # X as a diameter would be 120 in
        round_contour(Contour([Line(P(0.3, 0.1), P(60, 0))]), SLX)
    assert error.value.index == 0
