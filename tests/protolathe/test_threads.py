# SPDX-License-Identifier: LGPL-2.0-or-later
"""Where a thread on a plain diameter begins and ends, and what one that stops in solid material needs."""

import dataclasses
import math

import pytest
from shapes import IN, P, lines, quarter, thread_od_part

from protolathe.contour import Contour, ContourError
from protolathe.machine import SLX
from protolathe.threads import (
    ThreadedLength,
    basic_major,
    basic_minor,
    bluntest_tip,
    cut_diameter,
    end_overrun,
    flank_reach,
    stroke,
    threaded_length,
)

TAN_30 = math.tan(math.radians(30))
# A 60 degree insert with a 0.1 wide flat, reference point at the middle of the flat, 6 high.
INSERT = [(0, -0.05, 0, 0.05), (0, 0.05, 6, 0.05 + 6 * TAN_30), (6, 0.05 + 6 * TAN_30, 6, -0.05 - 6 * TAN_30),
          (6, -0.05 - 6 * TAN_30, 0, -0.05)]


def test_the_flank_reaches_as_far_as_the_thread_is_deep():
    assert flank_reach(INSERT, 1.3) == pytest.approx(0.05 + 1.3 * TAN_30)
    assert flank_reach(INSERT, 0.0) == pytest.approx(0.05)


def test_an_insert_shallower_than_the_thread_reaches_with_all_of_it():
    assert flank_reach(INSERT, 10.0) == pytest.approx(0.05 + 6 * TAN_30)


def test_only_the_chuck_side_counts():
    leaning = [(0, 0, 5, 3), (5, 3, 5, 0), (5, 0, 0, 0)]  # a tool that lies wholly on the tailstock side
    assert flank_reach(leaning, 2.0) == 0.0


def test_the_overrun_assumed_for_an_angled_infeed():
    # Not known for this control until machine round 3 D4: assumed, on the safe side.
    assert SLX.thread_infeed_overruns
    assert end_overrun(1.3, 29.5, SLX) == pytest.approx(1.3 * math.tan(math.radians(29.5)))
    assert end_overrun(1.3, 0.0, SLX) == 0.0
    assert end_overrun(1.3, 29.5, dataclasses.replace(SLX, thread_infeed_overruns=False)) == 0.0


MAJOR = 0.9905 / 2 * IN  # the blank of fixture thread_od
ROOT = 0.42 * IN
PITCH = IN / 8


def inches(*values):
    return pytest.approx([value * IN for value in values], abs=1e-6)


def stud(*behind):
    """A 1.0 diameter one inch long with a square front, then the given points."""
    return Contour(lines(P(0, 0), P(0.5, 0), P(0.5, -1.0), *behind))


def test_the_diameter_the_tip_is_cut_to():
    # 1-8 UNC 2A, pitch diameter 0.9134 at the middle of its class. A sharp insert goes a sharp V of
    # 0.866 pitch under it; a tip of radius 0.018, the form's own root, stops twice that higher.
    assert cut_diameter(0.9134 * IN, IN / 8, 0.0) == pytest.approx((0.9134 - 0.108253) * IN)
    assert cut_diameter(0.9134 * IN, IN / 8, 0.018 * IN) == pytest.approx(0.8411 * IN, abs=0.003)
    # An internal thread is cut outward, to its major diameter.
    assert cut_diameter(0.9232 * IN, IN / 8, 0.0, internal=True) == pytest.approx((0.9232 + 0.108253) * IN)


def test_the_minor_diameter_a_pitch_gives():
    assert basic_minor(1.0 * IN, IN / 8) == pytest.approx(0.8466 * IN, abs=0.002)  # 1-8 UNC, basic


def test_the_major_diameter_a_bore_gives():
    assert basic_major(0.8647 * IN, IN / 8) == pytest.approx(1.0 * IN, abs=0.002)  # 1-8 UNC, basic


def test_the_bluntest_tip_for_an_internal_thread():
    # On the basic profile the flat at the root is an eighth of a pitch wide, and an arc that stays
    # outside it has a radius of 0.072 pitch. A looser pitch diameter leaves room for more.
    pitch = IN / 8
    basic = IN - 0.64951905 * pitch
    assert bluntest_tip(basic, pitch, IN) == pytest.approx(0.0722 * pitch, rel=1e-3)
    assert bluntest_tip(0.9232 * IN, pitch, IN) == pytest.approx(0.0105 * IN, abs=0.003)


def test_a_thread_ends_in_the_middle_of_its_relief():
    length = threaded_length(thread_od_part(), MAJOR, -0.07 * IN, -1.0 * IN, ROOT)
    assert (length.front, length.back) == inches(-0.07, -1.0)
    # Under the root on the 45 degree entry, back up to it on the R0.03 corner.
    under, up = -1.0 - (0.9905 / 2 - 0.42), -1.345 - math.sqrt(0.03 ** 2 - 0.02 ** 2)
    assert length.relief == inches(under, up)
    assert (length.wall, length.wall_top) == inches(-1.375, 0.625)  # the shoulder behind the relief
    assert stroke(length, 3 * PITCH) == inches(0.375, (under + up) / 2)


def test_in_a_relief_the_insert_stays_clear_of_the_shoulder_behind():
    length = threaded_length(thread_od_part(), MAJOR, -0.07 * IN, -1.0 * IN, ROOT)
    assert stroke(length, 3 * PITCH, room=0.1 * IN)[1] == pytest.approx(-1.2213 * IN, abs=0.01)  # the middle fits
    assert stroke(length, 3 * PITCH, room=0.2 * IN)[1] == pytest.approx(-1.175 * IN)


def test_the_run_in_is_measured_from_where_the_insert_meets_material():
    # The lead-in chamfer of thread_od starts above the root, at the part's face.
    assert threaded_length(thread_od_part(), MAJOR, -0.07 * IN, -1.0 * IN, ROOT).entry == pytest.approx(0.0)
    # A square corner: the same.
    assert threaded_length(stud(P(0.5, -1.5)), 0.5 * IN, 0, -1.0 * IN, ROOT).entry == pytest.approx(0.0)
    # A pilot smaller than the root is passed in air; one larger than the root is cut.
    for pilot, entry in ((0.3, -0.2), (0.45, 0.0)):
        part = Contour(lines(P(0, 0), P(pilot, 0), P(pilot, -0.2), P(0.5, -0.2), P(0.5, -1.0), P(0, -1.0)))
        assert threaded_length(part, 0.5 * IN, -0.2 * IN, -1.0 * IN, ROOT).entry == pytest.approx(entry * IN)


def test_any_part_of_the_face_finds_the_whole_diameter():
    length = threaded_length(thread_od_part(), MAJOR, -0.3 * IN, -0.6 * IN, ROOT)
    assert (length.front, length.back) == inches(-0.07, -1.0)


def test_a_thread_with_no_relief_stops_short_of_the_shoulder():
    part = stud(P(0.65, -1.0), P(0.65, -1.5))
    length = threaded_length(part, 0.5 * IN, 0, -1.0 * IN, ROOT)
    assert length.relief is None
    assert (length.wall, length.wall_top) == inches(-1.0, 0.65)
    assert stroke(length, 3 * PITCH, room=0.15 * IN) == inches(0.375, -0.85)


def test_a_fillet_into_the_shoulder_is_part_of_the_wall():
    part = Contour([*lines(P(0, 0), P(0.5, 0), P(0.5, -0.9)),
                    quarter(P(0.5, -0.9), P(0.6, -1.0), P(0.6, -0.9)), *lines(P(0.6, -1.0), P(0.7, -1.0))])
    length = threaded_length(part, 0.5 * IN, 0, -0.9 * IN, ROOT)
    assert (length.wall, length.wall_top) == inches(-0.9, 0.7)


def test_a_groove_shallower_than_the_thread_is_no_relief():
    # Down to 0.45, above the 0.42 root, and along: the insert would still be cutting there.
    length = threaded_length(stud(P(0.45, -1.0), P(0.45, -1.2), P(0.6, -1.2)), 0.5 * IN, 0, -1.0 * IN, ROOT)
    assert length == ThreadedLength(front=0.0, back=pytest.approx(-25.4), entry=0.0)
    assert stroke(length, 3 * PITCH) == inches(0.375, -1.0)


def test_a_reduced_shank_is_entered_by_the_run_in_only():
    length = threaded_length(stud(P(0.4, -1.0), P(0.4, -4.0), P(0.7, -4.0)), 0.5 * IN, 0, -1.0 * IN, ROOT)
    assert length.relief == inches(-1.0, -4.0)
    assert (length.wall, length.wall_top) == inches(-4.0, 0.7)
    assert stroke(length, 3 * PITCH) == inches(0.375, -1.375)


def test_a_stroke_stays_on_the_part():
    # A shank shorter than the run-in, to the back of the part: the middle of it.
    length = threaded_length(stud(P(0.4, -1.0), P(0.4, -1.2)), 0.5 * IN, 0, -1.0 * IN, ROOT)
    assert length.relief == inches(-1.0, -1.2)
    assert stroke(length, 3 * PITCH) == inches(0.375, -1.1)


def test_the_face_must_be_a_diameter_of_the_outside():
    # No such diameter; and a face that reaches past the diameter's end.
    for radius, front, back in ((0.45, -0.2, -0.6), (0.9905 / 2, -0.07, -1.2)):
        with pytest.raises(ContourError, match="plain diameter"):
            threaded_length(thread_od_part(), radius * IN, front * IN, back * IN, ROOT)


def test_a_long_thread_in_sections():
    from protolathe.threads import Section, sections

    # 75 mm of blank an inch at a time, the insert stopping 4 mm short of the bar that still stands.
    assert sections(0.0, -75.0, 25.0, 4.0, least=3.0) == [
        Section(0.0, -25.0, -21.0), Section(-25.0, -50.0, -46.0), Section(-50.0, -75.0, None)]
    # A rest of a quarter section or more is a section of its own; a shorter one goes to the last.
    assert [one.back for one in sections(0.0, -82.0, 25.0, 4.0)] == [-25.0, -50.0, -75.0, -82.0]
    assert [one.back for one in sections(0.0, -80.0, 25.0, 4.0)] == [-25.0, -50.0, -80.0]
    # It need not start at Z0, and a blank shorter than a section is one section.
    assert sections(-2.0, -52.0, 25.0, 4.0) == [Section(-2.0, -27.0, -23.0), Section(-27.0, -52.0, None)]
    assert sections(0.0, -20.0, 25.0, 4.0) == [Section(0.0, -20.0, None)]
    assert sections(0.0, -30.0, 25.0, 4.0) == [Section(0.0, -30.0, None)]


def test_a_section_must_add_some_thread():
    from protolathe.threads import sections

    with pytest.raises(ValueError, match="adds no thread"):
        sections(0.0, -75.0, 6.0, 4.0, least=3.0)
    assert len(sections(0.0, -5.0, 6.0, 4.0, least=3.0)) == 1  # one section has no bar behind its thread
    for bad in ((0.0, -75.0, 0.0, 4.0), (0.0, -75.0, 25.0, -1.0), (0.0, 0.0, 25.0, 4.0)):
        with pytest.raises(ValueError):
            sections(*bad)


def test_where_a_contour_stands_above_a_radius():
    from protolathe.contour import Line, Point
    from protolathe.threads import standing

    # A diameter of 10 to Z-20, a relief of 8 to Z-25, a shoulder of 15 from there.
    part = Contour([Line(Point(0, 0), Point(10, 0)), Line(Point(10, 0), Point(10, -20)), Line(Point(10, -20), Point(8, -20)),
                    Line(Point(8, -20), Point(8, -25)), Line(Point(8, -25), Point(15, -25)), Line(Point(15, -25), Point(15, -40))])
    assert standing(part, 10, -24.9, 5) is None  # the diameter itself and the relief do not stand above it
    assert standing(part, 10, -25, 5) == (-25.0, 15.0)  # the shoulder does, where it is
    assert standing(part, 10, -30, -26) == (-26.0, 15.0)  # asked from behind it: it stands from the front of what was asked
    assert standing(part, 9, -30, 5) == (0.0, 15.0)  # above 9 the diameter stands too, from the front face
    assert standing(part, 9, -22, -21) is None
    assert standing(part, 20, -40, 5) is None


def test_how_tall_a_tooth_is():
    from protolathe.threads import tooth_height

    plain = [(0.0, 0.0, 2.0, 1.2), (2.0, 1.2, 2.0, -1.2), (2.0, -1.2, 0.0, 0.0)]  # a triangle: its top is its end
    assert tooth_height(plain) == 2.0
    shouldered = [(0.0, 0.0, 0.92, 0.6), (0.92, 0.6, 0.92, 1.9), (0.92, 1.9, 7.5, 13.4), (7.5, 13.4, 15.8, -0.9),
                  (15.8, -0.9, 0.92, -0.9), (0.92, -0.9, 0.92, -0.6), (0.92, -0.6, 0.0, 0.0)]
    assert tooth_height(shouldered) == 0.92
    assert tooth_height([(0.0, 0.0, 5.0, 3.0), (5.0, 3.0, 9.0, -3.0), (9.0, -3.0, 0.0, 0.0)]) is None  # no shoulder
