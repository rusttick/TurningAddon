# SPDX-License-Identifier: LGPL-2.0-or-later
import itertools

import pytest
from shapes import machine_program
from test_cam import c2_cut, c4_thread

from protolathe.arcs import prepare
from protolathe.cam import program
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
    cut = c2_cut(compensation="G41")
    found = events(program("T", [cut]))
    rounded = round_contour(prepare(cut.path, SLX.minimum_segment, SLX.maximum_arc_degrees)[0], SLX)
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


def test_c4_thread_as_the_lathe_showed_it():
    found = events(machine_program("C4.CAM"))
    (thread,) = [event for event in found if event.kind == "THREAD"]
    assert thread.thread == {
        "pitch": 0.125, "passes": 8, "spring_passes": 1, "plunge_angle": 29.5, "side": "OUTSIDE", "starts": 1}
    assert thread.begin == (1.0, 0.25) and thread.end == (1.0, -1.0)
    assert thread.tool == 12 and thread.speed == 300 and not thread.surface_speed


def test_a_thread_reads_back_as_written():
    found = events(program("T", [c2_cut(compensation="G41"), c4_thread(outside=False, starts=2)]))
    (thread,) = [event for event in found if event.kind == "THREAD"]
    assert thread.thread["side"] == "INSIDE" and thread.thread["starts"] == 2 and thread.tool == 12
    assert [event.kind for event in found][-3:] == ["POSITION", "THREAD", "POSITION"]


def test_other_cycles_are_not_modelled_yet():
    with pytest.raises(ValueError):
        events("G83 Z-2. Q.25 R.01 F15.\n")


def test_d5_a_posted_program_as_the_lathe_showed_it():
    # A finish and a G138 with N numbers. The G00 after the thread goes back to where the one before it was.
    found = events(machine_program("D5.CAM"))
    assert len(found) == 11 and found[-1].kind == "THREAD"
    assert found[-1].thread["minor"] == 0.8366


def test_d8_opens_with_line_feeds_alone():
    text = machine_program("D8.CAM")
    assert "\r" not in text and len(events(text)) == 5


def test_a_rapid_to_somewhere_new_after_a_thread_is_an_event():
    thread = "G138 XB+1.0A ZB+0.2A XM+0.9A XE+1.0A ZE-0.5A PI0.1 NP04 SP00 A29.5 SI1 ST01 S0300 T12\n"
    assert [event.kind for event in events("G00 X1.2 Z0.2\n" + thread + "G00 X1.2 Z0.2\nG00 X2.0\n")] == [
        "POSITION", "THREAD", "POSITION"]
