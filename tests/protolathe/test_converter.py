# SPDX-License-Identifier: LGPL-2.0-or-later
import itertools

import pytest
from shapes import machine_program
from test_cam import c2_program

from protolathe.arcs import prepare
from protolathe.cam import finishing
from protolathe.converter import events
from protolathe.machine import SLX
from protolathe.rounding import round_contour


def test_c2_as_the_lathe_showed_it():
    found = events(machine_program("C2.CAM"))
    assert [event.kind for event in found] == ["TURN", "TURN", "ARC", "TURN", "ARC", "TURN", "POSITION"]
    first = found[0]
    assert first.begin == (0.0, 0.1) and first.end == (0.0, 0.0)  # the G00 became its begin point
    assert first.comment == "N70 FACE " and first.offset == "RIGHT" and first.tool == 10
    assert first.surface_speed and first.speed == 400 and first.feed_per_rev and first.feed == 0.005
    assert [event.comment for event in found[1:]] == ["N80", "N90", "N100", "N110", "N120", "N130"]
    convex, concave = found[2], found[4]
    assert convex.direction == 1 and concave.direction == 2
    assert convex.radius == pytest.approx(0.2) and concave.radius == pytest.approx(0.2)  # I is a radius
    assert found[-1].end == (1.8, 0.1)


def test_c1_compensation_events():
    found = events(machine_program("C1.CAM"))
    assert len(found) == 13
    offsets = {event.number: event.offset for event in found}
    assert (offsets[2], offsets[3]) == ("CENTER", "CENTER")
    assert (offsets[6], offsets[7]) == ("RIGHT", "RIGHT")
    assert (offsets[10], offsets[11]) == ("LEFT", "LEFT")
    assert not found[1].feed_per_rev and found[1].feed == 5.0 and not found[1].surface_speed
    assert all(event.comment == "N0" for event in found)  # no N numbers in this file


def test_c3_event_count():
    assert len(events(machine_program("C3.CAM"))) == 18


def test_a_program_reads_back_as_its_contour():
    program = c2_program(compensation="G41")
    found = events(finishing(program))
    rounded = round_contour(prepare(program.path, SLX.minimum_segment, SLX.maximum_arc_degrees)[0], SLX)
    cuts = found[:-1]
    assert found[-1].kind == "POSITION" and len(cuts) == len(rounded.moves)
    assert cuts[0].begin == rounded.start
    for before, after in itertools.pairwise(cuts):
        assert after.begin == before.end  # connective events
    for event, move in zip(cuts, rounded.moves):
        assert event.end == (move.x, move.z) and event.offset == "LEFT"
        assert event.kind == ("TURN" if move.kind == "line" else "ARC")
        if move.kind != "line":
            assert event.direction == (1 if move.kind == "cw" else 2)


def test_text_after_the_percent_sign_is_ignored():
    assert len(events("G00 X1.0 Z0.1\nG01 X1.0 Z0.0 F5.0\n%\nG01 X2.0 Z0.0\n")) == 1


def test_cycles_are_not_modelled_yet():
    with pytest.raises(ValueError):
        events("G137 XB+1.0000A ZB+0.2500A XE+1.0000A ZE-1.0000A PI0.1250 NP08 SP01 A29.500 SI1 ST01 S0300 T12\n")
