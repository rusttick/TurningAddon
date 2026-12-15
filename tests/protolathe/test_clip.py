# SPDX-License-Identifier: LGPL-2.0-or-later
import math

import pytest
from shapes import IN, P, ball_knob_part, c2_part, lines, thread_od_part

from protolathe.clip import clip, without_undercut_end
from protolathe.contour import Arc, Contour, ContourError, Line, distance

FAR = 100 * IN


def test_limits_that_hold_everything_change_nothing():
    part = c2_part()
    assert clip(part, 0, FAR, -FAR, FAR).segments == part.segments
    assert clip(part, 0, 0.7 * IN, -1.2 * IN, 0).segments == part.segments  # limits are included


def test_final_depth_shortens_the_last_cut():
    clipped = clip(c2_part(), 0, FAR, -1.0 * IN, FAR)
    assert len(clipped) == 5 and clipped.segments[:4] == c2_part().segments[:4]
    assert distance(clipped.end, P(0.7, -1.0)) < 1e-9


def test_minimum_diameter_starts_the_face_at_a_bore():
    clipped = clip(c2_part(), 0.1 * IN, FAR, -FAR, FAR)
    assert distance(clipped.start, P(0.1, 0)) < 1e-9 and len(clipped) == 5


def test_a_limit_through_an_arc_cuts_the_arc():
    clipped = clip(c2_part(), 0, FAR, -FAR, -0.1 * IN)  # start 0.1 below the face, part way round the R0.2
    first = clipped[0]
    assert isinstance(first, Arc) and first.clockwise and len(clipped) == 4
    assert first.start.z == pytest.approx(-0.1 * IN) and first.radius == pytest.approx(0.2 * IN)
    assert first.start.x == pytest.approx((0.3 + 0.2 * math.sqrt(0.75)) * IN)
    assert math.degrees(first.sweep) == pytest.approx(30)
    assert first.end == c2_part()[1].end and first.centre == c2_part()[1].centre


def test_maximum_diameter_ends_the_cut_on_the_fillet():
    clipped = clip(c2_part(), 0, 0.6 * IN, -FAR, FAR)
    assert len(clipped) == 4 and isinstance(clipped[-1], Arc) and not clipped[-1].clockwise
    assert clipped.end.x == pytest.approx(0.6 * IN)


def test_both_ends_of_the_ball():
    ball = ball_knob_part()
    clipped = clip(ball, 0, FAR, -0.9 * IN, -0.1 * IN)
    assert len(clipped) == 1 and isinstance(clipped[0], Arc) and clipped[0].centre == ball[0].centre
    assert clipped.start.z == pytest.approx(-0.1 * IN) and clipped.end.z == pytest.approx(-0.9 * IN)
    assert clipped[0].sweep < ball[0].sweep


def test_nothing_left_is_refused():
    with pytest.raises(ContourError):
        clip(c2_part(), 0.8 * IN, FAR, -FAR, FAR)


def test_two_separate_stretches_are_refused():
    # Above X0.9 the thread blank and the shoulder are both in; the relief between them is not.
    with pytest.raises(ContourError) as refused:
        clip(thread_od_part(), 0.45 * IN, FAR, -FAR, FAR)
    assert "2 separate stretches" in str(refused.value)
    # The usual way to finish this part: stop before the relief.
    clipped = clip(thread_od_part(), 0, FAR, -1.0 * IN, FAR)
    assert len(clipped) == 3 and isinstance(clipped[-1], Line) and distance(clipped.end, P(0.49525, -1.0)) < 1e-9


def test_a_limit_a_hair_past_a_vertex_leaves_no_sliver():
    # A depth limit that went through single precision lands 0.0000009 mm past the vertex.
    clipped = clip(thread_od_part(), 0, FAR, -1.0 * IN - 9e-7, FAR)
    assert len(clipped) == 3 and clipped.segments == thread_od_part().segments[:3]


def test_a_limit_at_a_square_relief_ends_the_cut_at_its_edge():
    groove = Contour(lines(P(0.5, 0), P(0.5, -0.8), P(0.4, -0.8), P(0.4, -1.0), P(0.5, -1.0), P(0.5, -1.2)))
    bored = Contour(lines(P(0.5, 0), P(0.5, -0.8), P(0.6, -0.8), P(0.6, -1.0), P(0.5, -1.0), P(0.5, -1.2)))
    for contour, outside in ((groove, True), (bored, False)):
        z_min = -0.8 * IN
        cut = clip(contour, 0, IN, z_min, 0)
        assert len(cut) == 2  # the limits are included, and with them the relief's near wall
        assert without_undercut_end(cut, z_min, outside).segments == cut.segments[:1]
        # Seen from the other side the same face is a shoulder or a floor, and is cut.
        assert without_undercut_end(cut, z_min, not outside) is cut


def test_only_a_face_on_the_limit_is_left_out():
    stepped = Contour(lines(P(0.5, 0), P(0.5, -0.8), P(0.4, -0.8)))
    assert without_undercut_end(stepped, -0.9 * IN, outside=True) is stepped
