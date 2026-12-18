# SPDX-License-Identifier: LGPL-2.0-or-later
import itertools

import pytest
from shapes import IN, P, ball_knob_part, bushing_inside, c2_part, gap, lines, samples, thread_od_part

from protolathe.bore import mirrored
from protolathe.contour import Contour
from protolathe.offset import offset
from protolathe.rough import Height, face, levels, rough
from protolathe.stock import Stock

NOSE = 0.8
COMMON = {"nose": NOSE, "clear": 1.0, "stock_front": 1.0, "depth": 1.5}


def plan(part, stock, back, **settings):
    return rough(part, stock=stock * IN, back=back * IN, **{**COMMON, "leave": 0.25, "down": 50.0, **settings})


def diameters(found):
    """The diameter in inches that each pass cuts."""
    return [round(2 * max(one.surface[-1].start.x, 0) / IN, 4) for one in found.passes]


PARTS = [(c2_part(), 0.8, -1.2), (thread_od_part(), 0.65, -1.9), (ball_knob_part(), 0.65, -1.9)]


@pytest.mark.parametrize(("part", "stock", "back"), PARTS)
@pytest.mark.parametrize("down", [0.0, 3.0, 50.0])
@pytest.mark.parametrize("leave", [0.0, 0.25])
def test_the_nose_leaves_what_it_is_asked_to_and_gets_that_close(part, stock, back, down, leave):
    found = plan(part, stock, back, down=down, leave=leave)
    closest = min(gap(point, part) for one in found.passes
                  for point in samples(offset(one.surface, NOSE, left=True), 40))
    assert closest == pytest.approx(NOSE + leave, abs=1e-4)


def test_a_plain_diameter_gets_a_pass_at_its_own_size():
    found = plan(c2_part(), 0.8, -1.2)
    wanted = [round(size + 2 * 0.25 / IN, 4) for size in (1.4, 1.0)]
    assert all(size in diameters(found) for size in wanted)


def test_no_pass_is_deeper_than_the_depth_of_cut():
    cut = [0.8 * 2, *diameters(plan(c2_part(), 0.8, -1.2))]
    assert all(0 < before - after <= 2 * 1.5 / IN + 1e-4 for before, after in itertools.pairwise(cut))
    assert levels([5.0, 8.0], top=10.0, bottom=0.0, depth=1.5) == pytest.approx([9.0, 8.0, 6.5, 5.0])


def test_the_end_of_the_bar_is_left_to_facing():
    found = plan(c2_part(), 0.8, -1.2)
    assert all(one.surface[0].end.z < 0 for one in found.passes)
    assert min(diameters(found)) > 0.6  # the flat of the face


def test_a_recess_is_entered_down_a_ramp_or_not_at_all():
    into = [one for one in plan(thread_od_part(), 0.65, -1.9).passes if one.recess]
    assert into
    for one in into:
        down, ramp, along, out = one.surface
        assert down.start.z == down.end.z and out.start.z == out.end.z  # straight in and out of the stock
        assert down.start.x >= 0.65 * IN + NOSE and out.end.x >= 0.65 * IN + NOSE
        assert (ramp.start.x - ramp.end.x) / (ramp.start.z - ramp.end.z) == pytest.approx(1.19175, abs=1e-4)
        assert along.start.x == along.end.x
    blunt = plan(thread_od_part(), 0.65, -1.9, down=0.0)
    assert not any(one.recess for one in blunt.passes)
    (left,) = blunt.left
    assert left.front / IN == pytest.approx(-1.007, abs=0.005) and left.back / IN == pytest.approx(-1.365, abs=0.005)


def test_what_the_insert_cannot_reach_is_told():
    assert plan(thread_od_part(), 0.65, -1.9).left == ()
    (left,) = plan(ball_knob_part(), 0.65, -1.9).left  # under the ball, steeper than the insert
    assert -1.0 < left.back / IN < left.front / IN < -0.9


def test_a_groove_another_operation_cuts_is_passed_over():
    groove = (-1.375 * IN, -1.0 * IN, 0.9905 / 2 * IN)
    found = plan(thread_od_part(), 0.65, -1.9, grooves=[groove])
    assert not any(one.recess for one in found.passes) and found.left == ()


def test_the_bar_behind_the_part_is_left_alone():
    found = plan(c2_part(), 0.8, -3.0)  # a long bar: nothing goes down behind the part
    assert not any(one.recess for one in found.passes)
    assert min(size for one, size in zip(found.passes, diameters(found)) if one.surface[0].end.z < -1.2 * IN) > 1.4


def test_the_tip_keeps_to_the_limits():
    found = plan(thread_od_part(), 0.65, -1.2, front=-0.3 * IN, bottom=0.45 * IN, leave=0.0)
    ends = [point for one in found.passes for segment in one.surface for point in (segment.start, segment.end)]
    assert min(point.z for point in ends) == pytest.approx(-1.2 * IN)
    assert min(point.x for point in ends) >= 0.45 * IN - 1e-6
    for one in found.passes:  # it starts in solid material, so it goes in down a ramp, outside the stock before that
        assert one.recess and one.surface.start.x > 0.65 * IN


def test_a_bore_is_the_mirror_of_an_outside():
    span = 2.0 * IN
    part = mirrored(bushing_inside(), span)
    found = rough(part, stock=span - 0.25 * IN, back=-1.25 * IN, leave=0.2, down=0.0, **COMMON)
    cut = [2 * (span - one.surface.start.x) / IN for one in found.passes]
    assert cut == sorted(cut)  # from the middle outward
    assert cut[-1] == pytest.approx(1.0 - 0.4 / IN, abs=1e-4)


def test_height_is_the_surface_with_the_allowance():
    height = Height(c2_part(), 0.5)
    for z in (-0.1, -0.2, -0.45, -0.8, -1.0):
        point = type(P(0, 0))(height.at(z * IN), z * IN)
        assert gap(point, c2_part()) == pytest.approx(0.5, abs=1e-6)


def faces(part, target=0.0, **settings):
    return face(part, stock=0.8 * IN, target=target * IN, **{**COMMON, "leave": 0.0, "depth": 0.4, **settings})


def test_facing_goes_to_the_centre_in_even_steps():
    found = faces(c2_part())
    assert [round(one.surface.end.z, 4) for one in found.passes] == [0.6667, 0.3333, 0.0]
    assert all(one.surface.end.x == 0.0 and len(one.surface) == 1 for one in found.passes)
    for one in found.passes:
        assert min(gap(point, c2_part()) for point in samples(offset(one.surface, NOSE, left=False))) >= NOSE - 1e-6


def test_facing_down_to_a_shoulder_stops_short_of_what_is_in_front():
    part = Contour(lines(P(0, 0), P(0.3, 0), P(0.3, -0.5), P(0.7, -0.5), P(0.7, -1.2)))
    found = faces(part, target=-0.5, depth=2.0)
    last = found.passes[-1].surface
    assert last.end.x == pytest.approx(0.3 * IN) and last[0].end.z == pytest.approx(-0.5 * IN)
    assert last.end.z > last[0].end.z  # and comes out along it
    for one in found.passes:
        assert min(gap(point, part) for point in samples(offset(one.surface, NOSE, left=False), 30)) >= NOSE - 1e-4


def test_no_stock_in_front_is_nothing_to_face():
    assert faces(c2_part(), stock_front=0.0).passes == ()


@pytest.mark.parametrize("down", [0.0, 50.0])
def test_a_groove_left_to_another_operation_is_not_told_as_left(down):
    groove = (-1.375 * IN, -1.0 * IN, 0.9905 / 2 * IN)
    assert plan(thread_od_part(), 0.65, -1.9, grooves=[groove], down=down).left == ()


# Stock that earlier operations have cut: a planner asks it how far out it stands at a Z (see stock.py).

def bar_cells(*steps):
    """A stock as cells: (back, front, radius) stretches in inches, each a rectangle from the axis out."""
    return Stock([[(0.0, back * IN), (radius * IN, back * IN), (radius * IN, front * IN), (0.0, front * IN)]
                  for back, front, radius in steps])


def test_stock_that_is_a_plain_bar_plans_as_a_radius_does():
    for part, stock, back in PARTS:
        as_radius = plan(part, stock, back)
        as_stock = rough(part, stock=bar_cells((back - 0.1, COMMON["stock_front"] / IN, stock)), back=back * IN,
                         **{**COMMON, "leave": 0.25, "down": 50.0})
        assert [one.surface.to_data() for one in as_stock.passes] == [one.surface.to_data() for one in as_radius.passes]
        assert as_stock.left == as_radius.left


def length(found):
    """How far the passes of a plan cut along Z, mm."""
    return sum(one.surface[-2].start.z - one.surface[-2].end.z for one in found.passes)


def test_what_is_cut_already_is_not_cut_again():
    first = plan(c2_part(), 0.8, -1.2, leave=0.5)
    # A stock cut down to 0.5 mm over the part's two plain diameters, in two steps, and not faced.
    left = bar_cells((-1.3, -0.7, 0.7 + 0.5 / IN), (-0.7, 0.0, 0.5 + 0.5 / IN), (0.0, COMMON["stock_front"] / IN, 0.8))
    second = rough(c2_part(), stock=left, back=-1.2 * IN, **{**COMMON, "leave": 0.25, "down": 50.0})
    assert 0 < length(second) < length(first) / 2
    for one in second.passes:  # every pass has stock over it, and starts where there is none
        level, begin, end = one.surface[-2].start.x, one.surface[-2].start.z, one.surface[-2].end.z
        assert left.outer(end, begin) > level
        assert left.outer(begin) <= level or begin > COMMON["stock_front"]
    assert {round(2 * (size + 0.25 / IN), 4) for size in (0.7, 0.5)} <= set(diameters(second))  # both sizes still get theirs
    # Behind the unfaced front the tool comes down in the air that the first roughing left.
    assert [one for one in second.passes if one.surface.start.z < 0]


def test_a_pass_comes_straight_down_where_there_is_air_in_front_of_it():
    # A bar turned down to the part's small diameter at the front, and untouched from Z-0.7 back.
    turned = 0.5 * IN + 0.25
    left = bar_cells((-1.3, -0.7, 0.8), (-0.7, 1.0 / IN, turned / IN))
    found = rough(c2_part(), stock=left, back=-1.2 * IN, **{**COMMON, "leave": 0.25, "down": 50.0})
    over = [one for one in found.passes if one.surface[-2].start.x > turned]
    assert len(over) >= 3
    for one in over:
        down, along = one.surface[0], one.surface[1]
        assert one.recess and len(one.surface) == 3  # fed in from outside the stock, like a pass in a recess
        assert down.start.x == pytest.approx(0.8 * IN + NOSE + COMMON["clear"])  # where the nose is clear of all of it
        assert down.start.z == down.end.z == pytest.approx(-0.7 * IN + 2 * NOSE + COMMON["clear"])  # the whole nose in air
        assert down.end.x == along.start.x == along.end.x  # then along the pass
        assert left.outer(down.start.z - 2 * NOSE, down.start.z) <= along.start.x  # nothing under the nose on its way down
    for one in found.passes:  # what is under the turned diameter is the front corner, cut from the front as ever
        if one.surface[-2].start.x <= turned:
            assert not one.recess
            assert one.surface.start.z == pytest.approx(COMMON["stock_front"] + NOSE + COMMON["clear"])
    # In a bore there is no coming down: the pass cuts the air from the front.
    from_front = rough(c2_part(), stock=left, back=-1.2 * IN, come_down=False, **{**COMMON, "leave": 0.25, "down": 50.0})
    assert not any(one.recess for one in from_front.passes)
    assert all(one.surface.start.z == pytest.approx(COMMON["stock_front"] + NOSE + COMMON["clear"]) for one in from_front.passes)


def test_a_gap_too_short_to_come_down_in_is_cut_through():
    left = bar_cells((-1.3, -0.5, 0.8), (-0.5, -0.45, 0.5), (-0.45, 1.0 / IN, 0.8))
    found = rough(c2_part(), stock=left, back=-1.2 * IN, **{**COMMON, "leave": 0.25, "down": 50.0})
    assert [one.surface.to_data() for one in found.passes] == [one.surface.to_data() for one in plan(c2_part(), 0.8, -1.2).passes]


def test_stock_a_skim_over_a_pass_is_left():
    left = bar_cells((-1.3, 1.0 / IN, 0.7 + (0.25 + 0.015) / IN))
    found = rough(c2_part(), stock=left, back=-1.2 * IN, **{**COMMON, "leave": 0.25, "down": 50.0})
    assert round(2 * (0.7 + 0.25 / IN), 4) not in diameters(found)  # no pass at X1.4, where 0.015 mm stands
    assert round(2 * (0.5 + 0.25 / IN), 4) in diameters(found)


def test_a_cut_that_starts_where_another_ended_comes_down_in_what_that_one_cut():
    # The front of the bar is turned down to the part's small diameter as far as Z-0.6, as a first roughing left it.
    turned, ended = 0.5 * IN + 0.25, -0.6
    left = bar_cells((-1.3, ended, 0.8), (ended, 1.0 / IN, turned / IN))
    settings = {**COMMON, "leave": 0.25, "down": 3.0, "ramp": 3.0}  # an insert that cannot go down behind material
    for start in (ended + 0.1, ended + 0.02, ended):  # overlapping it by a little, by less than the nose needs, not at all
        found = rough(c2_part(), stock=left, back=-1.2 * IN, front=start * IN, **settings)
        assert found.left == ()
        assert len(found.passes) >= 4
        for one in found.passes:
            down, along = one.surface[0], one.surface[1]
            assert down.start.z == down.end.z == pytest.approx(ended * IN + 2 * NOSE + COMMON["clear"])  # in the air
            assert left.outer(down.start.z - 2 * NOSE, down.start.z) <= along.start.x + 0.02
            assert along.end.z < ended * IN  # and on into the bar
    # The same start in a bar nothing has cut: this insert has no way down, and says where it leaves the bar.
    solid = rough(c2_part(), stock=0.8 * IN, back=-1.2 * IN, front=(ended + 0.1) * IN, **settings)
    assert solid.left and not solid.passes
    # Behind what was cut, with bar still standing in front of the start, it is as in a bar.
    behind = rough(c2_part(), stock=left, back=-1.2 * IN, front=(ended - 0.2) * IN, **settings)
    assert behind.left and not behind.passes
