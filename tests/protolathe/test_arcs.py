# SPDX-License-Identifier: LGPL-2.0-or-later
import math

import pytest
from shapes import IN, P

from protolathe.arcs import merge_short, prepare, split_arcs
from protolathe.contour import Arc, Contour, ContourError, Line, Point, distance

MINIMUM = 0.001 * IN


def swept_arc(start_degrees: float, sweep_degrees: float, clockwise: bool):
    """An R10 arc from a view angle (counter-clockwise from +Z in the lathe view) through a sweep."""
    radius, centre = 10.0, Point(30.0, -40.0)

    def at(degrees):
        angle = math.radians(degrees)
        return Point(centre.x - radius * math.sin(angle), centre.z + radius * math.cos(angle))

    sign = -1 if clockwise else 1
    return Arc.through(at(start_degrees), at(start_degrees + sign * sweep_degrees / 2),
                       at(start_degrees + sign * sweep_degrees))


@pytest.mark.parametrize("sweep", [10, 90, 156, 180])
def test_arcs_up_to_the_limit_are_left_alone(sweep):
    contour = Contour([swept_arc(20, sweep, clockwise=True)])
    assert split_arcs(contour, 180).segments == contour.segments


@pytest.mark.parametrize("clockwise", [True, False])
@pytest.mark.parametrize("start", [0, 17, 45, 89.9, 90, 133, 200, 271, 359])
@pytest.mark.parametrize("sweep", [180.5, 200, 270, 300, 350])
def test_long_arcs_are_cut_at_quadrant_points(start, sweep, clockwise):
    arc = swept_arc(start, sweep, clockwise)
    pieces = split_arcs(Contour([arc]), 180).segments
    assert 2 <= len(pieces) <= 3
    assert sum(piece.sweep for piece in pieces) == pytest.approx(arc.sweep)
    assert pieces[0].start == arc.start and pieces[-1].end == arc.end
    for piece in pieces:
        assert piece.sweep <= math.pi + 1e-9
        assert piece.clockwise == arc.clockwise and piece.centre == arc.centre
        assert piece.sweep > math.radians(40)  # no slivers
    for piece in pieces[:-1]:  # every cut is where the arc is furthest along X or Z
        offset = (piece.end.x - arc.centre.x, piece.end.z - arc.centre.z)
        assert min(abs(offset[0]), abs(offset[1])) == 0
        assert max(abs(offset[0]), abs(offset[1])) == pytest.approx(arc.radius)


def test_a_270_degree_arc_needs_one_cut():
    assert len(split_arcs(Contour([swept_arc(45, 270, clockwise=True)]), 180)) == 2


@pytest.mark.parametrize("start", [0, 17, 45, 90, 133, 271])
@pytest.mark.parametrize("sweep", [90, 120, 121, 156, 180, 270, 359])
def test_the_machines_limit_of_120_degrees(start, sweep):
    arc = swept_arc(start, sweep, clockwise=False)
    pieces = split_arcs(Contour([arc]), 120).segments
    assert all(piece.sweep <= math.radians(120) + 1e-9 for piece in pieces)
    assert sum(piece.sweep for piece in pieces) == pytest.approx(arc.sweep)
    assert len(pieces) == 1 if sweep <= 120 else len(pieces) <= math.ceil(sweep / 90) + 1


def test_the_ball_knob_arc_is_cut_at_its_equator():
    # Fixture ball_knob: an R0.5 ball from the axis round to an X0.4 neck, 156 degrees.
    ball = Arc.through(P(0, 0), P(0.5, -0.5), P(0.2, -0.5 - math.sqrt(0.5 ** 2 - 0.2 ** 2)))
    first, _second = split_arcs(Contour([ball]), 120).segments
    assert distance(first.end, P(0.5, -0.5)) < 1e-9  # the largest diameter, X1.0, is now a vertex
    assert first.sweep == pytest.approx(math.pi / 2)


def corner_break(size: float) -> Contour:
    """An X1.0 diameter, a 45 degree break of `size`, then a face out to X1.6."""
    return Contour([
        Line(P(0.5, 0), P(0.5, -0.5)),
        Line(P(0.5, -0.5), P(0.5 + size, -0.5 - size)),
        Line(P(0.5 + size, -0.5 - size), P(0.8, -0.5 - size)),
    ])


def test_a_tiny_corner_break_becomes_the_sharp_corner():
    merged, count = merge_short(corner_break(0.0003), MINIMUM)
    assert count == 1 and len(merged) == 2
    corner = P(0.5, -0.5003)
    assert distance(merged[0].end, corner) < 1e-9 and distance(merged[1].start, corner) < 1e-9
    assert merged[0].start == P(0.5, 0) and merged[1].end == P(0.8, -0.5003)  # neighbours keep their lines


def test_segments_at_the_minimum_are_kept():
    contour = corner_break(0.001)  # the break is 0.0014 long
    merged, count = merge_short(contour, MINIMUM)
    assert count == 0 and merged.segments == contour.segments


def test_a_tiny_fillet_becomes_the_sharp_corner():
    radius = 0.0004
    fillet = Arc.through(P(0.5, -0.5), P(0.5 + radius * (1 - math.sqrt(0.5)), -0.5 - radius * math.sqrt(0.5)),
                         P(0.5 + radius, -0.5 - radius))
    contour = Contour([Line(P(0.5, 0), fillet.start), fillet, Line(fillet.end, P(0.8, -0.5 - radius))])
    merged, count = merge_short(contour, MINIMUM)
    assert count == 1 and len(merged) == 2
    assert distance(merged[0].end, P(0.5, -0.5 - radius)) < 1e-9


def test_a_short_line_before_an_arc_is_absorbed_onto_the_circle():
    arc = Arc.through(P(0.5, -0.5004), P(0.5586, -0.6418), P(0.7, -0.7004))
    contour = Contour([Line(P(0.5, 0), P(0.5, -0.5)), Line(P(0.5, -0.5), arc.start), arc])
    merged, count = merge_short(contour, MINIMUM)
    assert count == 1 and len(merged) == 2
    assert isinstance(merged[1], Arc) and merged[1].centre == arc.centre and merged[1].end == arc.end
    assert distance(merged[1].start, arc.centre) == pytest.approx(arc.radius)


def corner_steps(step: float) -> Contour:
    """Machine test D2: axial, 45 degree and radial segments of `step` between two long cuts."""
    return Contour([
        Line(P(0.5, -0.4), P(0.5, -0.7)),
        Line(P(0.5, -0.7), P(0.5, -0.7 - step)),
        Line(P(0.5, -0.7 - step), P(0.5 - step, -0.7 - 2 * step)),
        Line(P(0.5 - step, -0.7 - 2 * step), P(0.5 - 2 * step, -0.7 - 2 * step)),
        Line(P(0.5 - 2 * step, -0.7 - 2 * step), P(0.4, -0.7 - 2 * step)),
    ])


def test_short_segments_in_line_with_a_neighbour_join_it():
    # Steps of 0.0008: the axial and radial ones join the long cuts they continue. The 45
    # degree one is 0.0011 long and stays.
    contour = corner_steps(0.0008)
    merged, count = merge_short(contour, MINIMUM)
    assert count == 2 and len(merged) == 3
    assert merged.start == contour.start and merged.end == contour.end
    assert distance(merged[1].start, P(0.5, -0.7008)) < 1e-9 and distance(merged[1].end, P(0.4992, -0.7016)) < 1e-9


def test_three_short_segments_in_a_row_become_the_sharp_corner():
    contour = corner_steps(0.0004)
    merged, count = merge_short(contour, MINIMUM)
    assert count == 3 and len(merged) == 2
    assert merged.start == contour.start and merged.end == contour.end
    assert distance(merged[0].end, P(0.5, -0.7008)) < 1e-9


def test_short_segments_at_the_ends_are_dropped():
    contour = Contour([
        Line(P(0.5, 0.0005), P(0.5, 0)), Line(P(0.5, 0), P(0.5, -0.5)), Line(P(0.5, -0.5), P(0.5004, -0.5))])
    merged, count = merge_short(contour, MINIMUM)
    assert count == 2 and merged.segments == (contour[1],)


def test_a_short_step_between_parallel_lines_is_refused():
    contour = Contour([
        Line(P(0.5, 0), P(0.5, -0.5)), Line(P(0.5, -0.5), P(0.5004, -0.5)), Line(P(0.5004, -0.5), P(0.5004, -1))])
    with pytest.raises(ContourError) as error:
        merge_short(contour, MINIMUM)
    assert error.value.index == 1
    with pytest.raises(ContourError):
        merge_short(Contour([Line(P(0.5, 0), P(0.5, -0.0005))]), MINIMUM)


def test_prepare_splits_then_merges():
    contour = Contour([swept_arc(45, 270, clockwise=True), ])
    prepared, count = prepare(contour, MINIMUM, 180)
    assert len(prepared) == 2 and count == 0
