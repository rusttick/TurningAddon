# SPDX-License-Identifier: LGPL-2.0-or-later
"""Properties that must hold for any contour of lines and arcs."""

import itertools
import math

from hypothesis import given, settings
from hypothesis import strategies as st
from shapes import IN

from protolathe.arcs import prepare
from protolathe.cam import Feed, FinishProgram, Spindle, finishing
from protolathe.contour import Arc, Contour, Line, Point
from protolathe.converter import arc_centre, events
from protolathe.machine import SLX
from protolathe.rounding import round_contour

LAST = 1e-4  # the last decimal of an inch program


@st.composite
def contours(draw):
    """One to eight lines and arcs, 2 to 40 mm long, arcs from shallow to well over 180 degrees."""
    at = Point(draw(st.floats(5, 60)), draw(st.floats(-20, 20)))
    segments = []
    for _ in range(draw(st.integers(1, 8))):
        heading, length = draw(st.floats(0, math.tau)), draw(st.floats(2, 40))
        dx, dz = length * math.cos(heading), length * math.sin(heading)
        end = Point(at.x + dx, at.z + dz)
        if draw(st.booleans()):
            segments.append(Line(at, end))
        else:
            bulge = draw(st.floats(0.05, 1.6)) * draw(st.sampled_from([-1, 1])) / 2
            segments.append(Arc.through(at, Point(at.x + dx / 2 - bulge * dz, at.z + dz / 2 + bulge * dx), end))
        at = end
    return Contour(segments)


def prepared(contour):
    return prepare(contour, SLX.minimum_segment, SLX.maximum_arc_degrees)[0]


@given(contours())
def test_prepared_contour_fits_the_control(contour):
    ready = prepared(contour)
    assert ready.start == contour.start and ready.end == contour.end
    assert sum(s.length for s in ready) <= sum(s.length for s in contour) * (1 + 1e-9)
    for segment in ready:
        assert segment.length >= SLX.minimum_segment
        if isinstance(segment, Arc):
            assert segment.sweep <= math.radians(SLX.maximum_arc_degrees) + 1e-9


@given(contours())
def test_rounded_arcs_are_consistent(contour):
    ready = prepared(contour)
    rounded = round_contour(ready, SLX)
    at = rounded.start
    for segment, move in zip(ready, rounded.moves):
        if isinstance(segment, Arc):
            centre = (at[0] / 2 + move.i, at[1] + move.k)
            to_start = math.hypot(centre[0] - at[0] / 2, centre[1] - at[1])
            to_end = math.hypot(centre[0] - move.x / 2, centre[1] - move.z)
            assert abs(to_start - to_end) <= 1.5 * LAST  # both ends on the written circle
            assert abs(to_start - segment.radius / IN) <= LAST  # which has the model radius
            assert move.kind == ("cw" if segment.clockwise else "ccw")
        at = (move.x, move.z)


@settings(max_examples=200)
@given(contours())
def test_the_control_cuts_what_was_modelled(contour):
    """Write the program, read it back as events, and compare each event with the model.

    An ARC event is rebuilt as the control rebuilds it: from its ends, radius and direction.
    """
    ready = prepared(contour)
    program = FinishProgram(
        title="PROPERTY", tool=10, compensation="G41", spindle=Spindle(True, 400), feed=Feed(True, 0.005),
        path=contour, retract=Point(contour.end.x + 5, contour.end.z))
    found = events(finishing(program))
    cuts = found[:-1]
    assert found[-1].kind == "POSITION" and len(cuts) == len(ready)
    for before, after in itertools.pairwise(cuts):
        assert after.begin == before.end  # connective: identical numbers, not merely close
    for segment, event in zip(ready, cuts):
        for point, vertex in ((segment.start, event.begin), (segment.end, event.end)):
            assert abs(2 * point.x / IN - vertex[0]) <= 0.5 * LAST + 1e-12
            assert abs(point.z / IN - vertex[1]) <= 0.5 * LAST + 1e-12
        if isinstance(segment, Line):
            assert event.kind == "TURN"
            continue
        assert event.kind == "ARC" and event.direction == (1 if segment.clockwise else 2)
        centre = arc_centre(event)
        # The middle of the arc the control cuts, against the middle of the modelled arc.
        chord_x = (event.begin[0] + event.end[0]) / 4 - centre[0]
        chord_z = (event.begin[1] + event.end[1]) / 2 - centre[1]
        reach = event.radius / math.hypot(chord_x, chord_z)
        middle = (centre[0] + chord_x * reach, centre[1] + chord_z * reach)
        model = segment.middle
        assert math.hypot(middle[0] - model.x / IN, middle[1] - model.z / IN) <= 2 * LAST
