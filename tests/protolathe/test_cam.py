# SPDX-License-Identifier: LGPL-2.0-or-later
import dataclasses
import os

import pytest
from shapes import HERE, IN, P, c2_path, machine_program

from protolathe.cam import Feed, Finish, Spindle, program
from protolathe.contour import Contour, Line
from protolathe.machine import Machine
from protolathe.threads import Thread

C2_TITLE = "C2 - CAM SEMANTICS, VIEW ONLY"


def c2_cut(**changes) -> Finish:
    """Machine test C2 as one operation: straight to the start, one rapid away at the end."""
    cut = Finish(
        tool=10, compensation="G42", spindle=Spindle(constant_surface_speed=True, speed=400),
        feed=Feed(per_rev=True, rate=0.005), path=c2_path(), retract=(P(0.9, 0.1),))
    return dataclasses.replace(cut, **changes)


def c4_thread(**changes) -> Thread:
    """Machine test C4: 1-8 thread, 8 passes and a spring pass, at 300 RPM."""
    thread = Thread(
        tool=12, rpm=300, major=1.0 * IN, z_start=0.25 * IN, z_end=-1.0 * IN, pitch=0.125 * IN, passes=8,
        spring_passes=1, approach=P(0.55, 0.35), retract=P(0.6, 0.35))
    return dataclasses.replace(thread, **changes)


def golden(name: str, text: str) -> str:
    path = HERE / "golden" / name
    if os.environ.get("UPDATE_GOLDEN"):
        path.write_bytes(text.encode("ascii"))
    return path.read_bytes().decode("ascii")


def test_reproduces_the_finishing_program_the_lathe_accepted():
    # Byte for byte, but for the one comment C2 carried to test the comment field.
    accepted = machine_program("C2.CAM").replace(" (FACE A23456789B23456789C23456789)", "")
    assert program(C2_TITLE, [c2_cut()]) == accepted


def test_reproduces_the_thread_program_the_lathe_accepted():
    # Byte for byte, but for block numbers, which C4 did not have.
    accepted = machine_program("C4.CAM").split("\r\n")
    ours = program("C4 - G137 THREAD, VIEW ONLY", [c4_thread()]).split("\r\n")
    assert [line.split(" ", 1)[1] if line.startswith("N") else line for line in ours] == accepted


def test_golden_od_finishing_file():
    text = program("C2 PROFILE - OD FINISH", [c2_cut(compensation="G41")],
                   notes=("T10 R0.0313 G41 OD", "ABS 0: X ON CENTRE, Z ON THE FRONT FACE"))
    assert text == golden("c2_finish.CAM", text)


def test_golden_finish_then_thread():
    # Two tools in one program: the second tool change restarts the spindle, at a fixed RPM.
    text = program("FINISH THEN THREAD", [
        c2_cut(compensation="G41", approach=(P(1.0, 0.2), P(0, 0.2)), retract=(P(1.0, -1.2), P(1.0, 0.2))),
        c4_thread()])
    assert text == golden("finish_then_thread.CAM", text)
    assert text.count("M06") == 2 and "G97 S300 M03" in text


def test_file_layout():
    text = program(C2_TITLE, [c2_cut()])
    lines = text.split("\r\n")
    assert lines[-1] == "" and lines[-2] == "%" and "\n" not in text.replace("\r\n", "")
    blocks = [line for line in lines if line.startswith("N")]
    assert [int(block.split()[0][1:]) for block in blocks] == list(range(10, 10 * len(blocks) + 1, 10))
    assert sum("F" in block for block in blocks) == 1  # feed once: it is modal
    assert blocks[-2] == "N130 G40 G00 X1.8000 Z0.1000" and blocks[-1] == "N140 M30"


def test_approach_and_retract_rapids():
    text = program("T", [c2_cut(approach=(P(1.0, 0.2), P(0, 0.2)), retract=(P(1.0, -1.2), P(1.0, 0.2)))])
    blocks = [line.split(" ", 1)[1] for line in text.split("\r\n") if line.startswith("N")]
    start = blocks.index("G00 X2.0000 Z0.2000")
    assert blocks[start:start + 3] == ["G00 X2.0000 Z0.2000", "G00 X0.0000 Z0.2000", "G00 X0.0000 Z0.1000"]
    assert blocks[-3:] == ["G40 G00 X2.0000 Z-1.2000", "G00 X2.0000 Z0.2000", "M30"]


def test_same_tool_twice_changes_tools_once():
    text = program("T", [c2_cut(), c2_cut()])
    assert text.count("T10 M06") == 1 and text.count("G96 S400 M03") == 1 and text.count("G99") == 1
    assert text.count("G42 G01") == 2


def test_feed_mode_follows_each_operation():
    per_minute = c2_cut(tool=11, spindle=Spindle(False, 500), feed=Feed(False, 5.0))
    text = program("T", [c2_cut(), per_minute])
    blocks = [line.split(" ", 1)[1] for line in text.split("\r\n") if line.startswith("N")]
    assert blocks.index("G99") < blocks.index("T11 M06") < blocks.index("G97 S500 M03") < blocks.index("G98")
    assert "G42 G01 X0.0000 Z0.0000 F5.0" in blocks


def test_rpm_and_feed_per_minute_as_in_machine_test_c1():
    path = Contour([Line(P(0.5, 0.1), P(0.5, -0.5)), Line(P(0.5, -0.5), P(0.8, -0.5))])
    text = program("C1", [Finish(
        tool=11, compensation="G40", spindle=Spindle(False, 500), feed=Feed(False, 5.0), path=path,
        retract=(P(0.9, -0.5),))])
    accepted = machine_program("C1.CAM").split("\r\n")
    ours = [line.split(" ", 1)[1] for line in text.split("\r\n") if line.startswith("N")]
    assert ours[:4] == accepted[1:5]  # G98 G40 / G20 / T11 M06 / G97 S500 M03
    assert ours[4:8] == ["G00 X1.0000 Z0.1000", *accepted[7:10]]


def test_metric_output_as_in_machine_test_c5():
    path = Contour([Line(P(0, 0.1), P(0, 0)), Line(P(0, 0), P(0.3, 0))])
    text = program("C5", [Finish(
        tool=10, compensation="G40", spindle=Spindle(False, 500), feed=Feed(False, 127.0), path=path,
        retract=(P(0.9, 0.1),))], Machine(units="mm"))
    assert "N20 G21\r\n" in text
    assert "G00 X0.000 Z2.540\r\n" in text and "G40 G01 X0.000 Z0.000 F127.0\r\n" in text
    assert "G01 X15.240 Z0.000\r\n" in text and "G40 G00 X45.720 Z2.540\r\n" in text


def test_metric_thread():
    text = program("M24", [c4_thread(major=24.0, pitch=3.0, z_start=9.0, z_end=-30.0)], Machine(units="mm"))
    assert "G137 XB+24.000A ZB+9.000A XE+24.000A ZE-30.000A PI3.000 NP08 SP01 A29.500 SI1 ST01 S0300 T12" in text


def test_internal_thread_and_starts():
    text = program("T", [c4_thread(outside=False, starts=2, spring_passes=0, z_start=0)])
    assert "ZB+0.0000A" in text and " SP00 " in text and " SI0 ST02 " in text


def test_merged_segments_are_reported_in_the_header():
    path = Contour([
        Line(P(0.5, 0.1), P(0.5, -0.5)), Line(P(0.5, -0.5), P(0.5003, -0.5003)),
        Line(P(0.5003, -0.5003), P(0.8, -0.5003))])
    text = program("T", [c2_cut(path=path)])
    assert "(1 SEGMENTS SHORTER THAN 0.0010 MERGED)\r\n" in text
    assert "G01 X1.0000 Z-0.5003 F0.0050" in text and "G01 X1.6000 Z-0.5003" in text


def test_comments_are_plain_text():
    text = program("shaft (rev b) Ø 1.4", [c2_cut()])
    assert text.startswith("(shaft [rev b] ? 1.4)\r\n")


@pytest.mark.parametrize("changes", [
    {"tool": 0}, {"tool": 100}, {"compensation": "G43"}, {"retract": ()},
    {"feed": Feed(per_rev=True, rate=0.2)}, {"feed": Feed(per_rev=False, rate=0.05)},
    {"spindle": Spindle(True, 0)},
])
def test_cuts_the_control_cannot_take_are_refused(changes):
    with pytest.raises(ValueError):
        program("T", [c2_cut(**changes)])


@pytest.mark.parametrize("changes", [
    {"passes": 0}, {"passes": 100}, {"starts": 11}, {"spring_passes": -1}, {"pitch": 0},
    {"z_end": 0.25 * IN}, {"plunge_angle": 90}, {"rpm": 0}, {"tool": 0},
])
def test_threads_the_control_cannot_take_are_refused(changes):
    with pytest.raises(ValueError):
        program("T", [c4_thread(**changes)])


def test_an_empty_program_is_refused():
    with pytest.raises(ValueError):
        program("T", [])


def test_inch_values_come_from_mm_geometry():
    # 0.3 in is 7.62 mm; the diameter must read 0.6000, not 0.5999 or 0.6001.
    assert c2_path()[1].end.x == pytest.approx(0.3 * IN)
    assert "G01 X0.6000 Z0.0000\r\n" in program("T", [c2_cut()])


def test_block_numbers_can_be_turned_off_or_renumbered():
    numbered = program(C2_TITLE, [c2_cut()])
    plain = program(C2_TITLE, [c2_cut()], Machine(block_numbers=False))
    assert not any(line.startswith("N") for line in plain.split("\r\n"))
    assert plain == "\r\n".join(
        line.split(" ", 1)[1] if line.startswith("N") else line for line in numbered.split("\r\n"))
    stepped = program(C2_TITLE, [c2_cut()], Machine(block_number_start=100, block_number_step=5))
    assert "\r\nN100 G98 G40\r\nN105 G20\r\n" in stepped
    with pytest.raises(ValueError):
        Machine(block_number_step=0)


def test_fewer_decimals_than_the_control_reads():
    text = program(C2_TITLE, [c2_cut()], Machine(axis_decimals=3, feed_decimals=3))
    assert "G02 X1.000 Z-0.200 I0.000 K-0.200\r\n" in text and "F0.005\r\n" in text
    thread = program("T", [c4_thread()], Machine(axis_decimals=3))
    assert "G137 XB+1.000A ZB+0.250A XE+1.000A ZE-1.000A PI0.125 " in thread
    for impossible in ({"axis_decimals": 5}, {"feed_decimals": 5}, {"units": "mm", "axis_decimals": 4}):
        with pytest.raises(ValueError):
            Machine(**impossible)
