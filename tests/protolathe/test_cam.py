# SPDX-License-Identifier: LGPL-2.0-or-later
import dataclasses
import os

import pytest
from shapes import HERE, IN, P, c2_path, machine_program

from protolathe.cam import Feed, Finish, Passes, Spindle, program
from protolathe.contour import Contour, Line
from protolathe.converter import events
from protolathe.machine import Machine
from protolathe.threads import Thread

C2_TITLE = "C2 - CAM SEMANTICS, VIEW ONLY"


def c2_cut(**changes) -> Finish:
    """Machine test C2 as one operation: straight to the start, one rapid away at the end."""
    cut = Finish(
        tool=10, side="right", spindle=Spindle(constant_surface_speed=True, speed=400),
        feed=Feed(per_rev=True, rate=0.005), path=c2_path(), retract=(P(0.9, 0.1),))
    return dataclasses.replace(cut, **changes)


def c4_thread(**changes) -> Thread:
    """Machine test C4: 1-8 thread, 8 passes and a spring pass, at 300 RPM. The minor diameter is its basic one."""
    thread = Thread(
        tool=12, rpm=300, major=1.0 * IN, minor=0.8466 * IN, z_start=0.25 * IN, z_end=-1.0 * IN,
        pitch=0.125 * IN, passes=8, spring_passes=1, approach=P(0.55, 0.35), retract=P(0.6, 0.35))
    return dataclasses.replace(thread, **changes)


THOUSANDTH = Machine(minimum_segment_inch=0.001)  # for tests of what happens under the minimum


def golden(name: str, text: str) -> str:
    path = HERE / "golden" / name
    if os.environ.get("UPDATE_GOLDEN"):
        path.write_bytes(text.encode("ascii"))
    return path.read_bytes().decode("ascii")


def test_reproduces_the_finishing_program_the_lathe_accepted():
    # Byte for byte, but for the one comment C2 carried to test the comment field.
    accepted = machine_program("C2.CAM").replace(" (FACE A23456789B23456789C23456789)", "")
    assert program(C2_TITLE, [c2_cut()]) == accepted


def test_the_thread_program_is_the_one_the_lathe_accepted_with_a_minor_diameter():
    # C4 was a G137. Ours is a G138: the same block with the minor diameter after Z BEGIN, as the
    # manual lays it out. Byte for byte otherwise, but for block numbers, which C4 did not have.
    accepted = machine_program("C4.CAM").split("\r\n")
    ours = program("C4 - G137 THREAD, VIEW ONLY", [c4_thread()]).split("\r\n")
    ours = [line.split(" ", 1)[1] if line.startswith("N") else line for line in ours]
    assert "G138 XB+1.0000A ZB+0.2500A XM+0.8466A XE+1.0000A ZE-1.0000A PI0.1250 " in "\n".join(ours)
    assert [line.replace("G138", "G137").replace(" XM+0.8466A", "") for line in ours] == accepted


def test_a_thread_as_g92_gives_one_x_a_pass():
    # For a control that will not take G138. Four passes of equal volume: the depth goes as the root
    # of the pass number.
    thread = c4_thread(minor=0.84 * IN, passes=4)
    text = program("T", [thread], Machine(thread_cycle="G92"))
    assert ("N50 G00 X1.1000 Z0.3500\r\nN60 G00 X1.0000 Z0.2500\r\nN70 G92 X0.9200 Z-1.0000 R0.0000 F0.1250\r\n"
            "N80 X0.8869\r\nN90 X0.8614\r\nN100 X0.8400\r\nN110 G00 X1.2000 Z0.3500\r\n") in text
    # G92 carries no plunge angle, spring passes or starts: the control's own are 29.5, one and one.
    for other in ({"plunge_angle": 0.0}, {"spring_passes": 0}, {"starts": 2}):
        with pytest.raises(ValueError, match="G92 cuts a thread at a 29.5 degree"):
            program("T", [c4_thread(**other)], Machine(thread_cycle="G92"))
    with pytest.raises(ValueError, match="one of G138, G92"):
        Machine(thread_cycle="G137")


def test_a_thread_needs_a_minor_diameter_under_its_major():
    for minor in (0.0, 1.0 * IN, 1.1 * IN):
        with pytest.raises(ValueError, match="minor diameter"):
            program("T", [c4_thread(minor=minor)])


def test_golden_od_finishing_file():
    text = program("C2 PROFILE - OD FINISH", [c2_cut(side="left")],
                   notes=("T10 R0.0313 G41 OD", "ABS 0: X ON CENTRE, Z ON THE FRONT FACE"))
    assert text == golden("c2_finish.CAM", text)


def test_golden_finish_then_thread():
    # Two tools in one program: the second tool change restarts the spindle, at a fixed RPM.
    text = program("FINISH THEN THREAD", [
        c2_cut(side="left", approach=(P(1.0, 0.2), P(0, 0.2)), retract=(P(1.0, -1.2), P(1.0, 0.2))),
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
        tool=11, side="on", spindle=Spindle(False, 500), feed=Feed(False, 5.0), path=path,
        retract=(P(0.9, -0.5),))])
    accepted = machine_program("C1.CAM").split("\r\n")
    ours = [line.split(" ", 1)[1] for line in text.split("\r\n") if line.startswith("N")]
    assert ours[:4] == accepted[1:5]  # G98 G40 / G20 / T11 M06 / G97 S500 M03
    assert ours[4:8] == ["G00 X1.0000 Z0.1000", *accepted[7:10]]


def test_metric_output_as_in_machine_test_c5():
    path = Contour([Line(P(0, 0.1), P(0, 0)), Line(P(0, 0), P(0.3, 0))])
    text = program("C5", [Finish(
        tool=10, side="on", spindle=Spindle(False, 500), feed=Feed(False, 127.0), path=path,
        retract=(P(0.9, 0.1),))], Machine(units="mm"))
    assert "N20 G21\r\n" in text
    assert "G00 X0.000 Z2.540\r\n" in text and "G40 G01 X0.000 Z0.000 F127.0\r\n" in text
    assert "G01 X15.240 Z0.000\r\n" in text and "G40 G00 X45.720 Z2.540\r\n" in text


def test_metric_thread():
    text = program("M24", [c4_thread(major=24.0, minor=20.32, pitch=3.0, z_start=9.0, z_end=-30.0)],
                   Machine(units="mm"))
    assert ("G138 XB+24.000A ZB+9.000A XM+20.320A XE+24.000A ZE-30.000A PI3.000 NP08 SP01 A29.500 SI1 ST01 "
            "S0300 T12") in text


def test_internal_thread_and_starts():
    text = program("T", [c4_thread(outside=False, starts=2, spring_passes=0, z_start=0)])
    assert "ZB+0.0000A" in text and " SP00 " in text and " SI0 ST02 " in text


def test_merged_segments_are_reported_in_the_header():
    path = Contour([
        Line(P(0.5, 0.1), P(0.5, -0.5)), Line(P(0.5, -0.5), P(0.5003, -0.5003)),
        Line(P(0.5003, -0.5003), P(0.8, -0.5003))])
    text = program("T", [c2_cut(path=path)], THOUSANDTH)
    assert "(1 SEGMENTS SHORTER THAN 0.0010 MERGED)\r\n" in text
    assert "G01 X1.0000 Z-0.5003 F0.0050" in text and "G01 X1.6000 Z-0.5003" in text


def test_comments_are_plain_text():
    text = program("shaft (rev b) Ø 1.4", [c2_cut()])
    assert text.startswith("(shaft [rev b] ? 1.4)\r\n")


@pytest.mark.parametrize("changes", [
    {"tool": 0}, {"tool": 100}, {"side": "above"}, {"retract": ()},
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
    assert "G138 XB+1.000A ZB+0.250A XM+0.847A XE+1.000A ZE-1.000A PI0.125 " in thread
    for impossible in ({"axis_decimals": 5}, {"feed_decimals": 5}, {"units": "mm", "axis_decimals": 4}):
        with pytest.raises(ValueError):
            Machine(**impossible)


def passes(*moves, **changes) -> Passes:
    path = Passes(tool=11, spindle=Spindle(False, 500), feed=Feed(False, 5.0),
                  moves=tuple((kind == "rapid", P(x, z)) for kind, x, z in moves))
    return dataclasses.replace(path, **changes)


def blocks_of(text: str) -> list[str]:
    return [line.split(" ", 1)[1] for line in text.split("\r\n") if line.startswith("N")]


def test_a_tools_own_path_as_in_machine_test_c1():
    # The first group of C1: rapid in, a cut along Z, a face out, rapids away. Compensation off.
    text = program("C1", [passes(
        ("rapid", 0.9, 0.1), ("rapid", 0.5, 0.1), ("feed", 0.5, -0.5), ("feed", 0.8, -0.5),
        ("rapid", 0.9, -0.5), ("rapid", 0.9, 0.1))])
    accepted = machine_program("C1.CAM").split("\r\n")
    assert blocks_of(text)[:8] == [*accepted[1:9]]  # G98 G40 ... through G01 X1.6000 Z-0.5000
    assert blocks_of(text)[8:] == ["G00 X1.8000 Z-0.5000", "G00 X1.8000 Z0.1000", "M30"]


def test_a_path_drops_moves_that_go_nowhere_without_comment():
    # The addon's roughing repeats each pass's start as a feed of no length.
    text = program("T", [passes(
        ("rapid", 0.5, 0.1), ("feed", 0.5, 0.1), ("feed", 0.5, -0.5), ("rapid", 0.5, -0.5), ("rapid", 0.9, -0.5))])
    assert blocks_of(text)[4:-1] == ["G00 X1.0000 Z0.1000", "G40 G01 X1.0000 Z-0.5000 F5.0", "G00 X1.8000 Z-0.5000"]
    assert "MERGED" not in text


def test_a_path_keeps_no_segment_under_the_minimum():
    step = 0.0004  # each under the 0.001 in minimum
    text = program("T", [passes(
        ("rapid", 0.5, 0.1), ("feed", 0.5, -0.5), ("feed", 0.5 + step, -0.5 - step),
        ("feed", 0.5 + 2 * step, -0.5 - 2 * step), ("feed", 0.5 + 3 * step, -0.5 - 3 * step),
        ("feed", 0.8, -0.5 - 3 * step), ("rapid", 0.9, 0.1))], THOUSANDTH)
    cuts = [block for block in blocks_of(text) if "G01" in block]
    # Each step is 0.0006 long. The first and third vertices go; the second is 0.0011 from the
    # last one kept. The run still ends where it did.
    assert cuts == ["G40 G01 X1.0000 Z-0.5000 F5.0", "G01 X1.0016 Z-0.5008", "G01 X1.6000 Z-0.5012"]
    assert "(2 SEGMENTS SHORTER THAN 0.0010 MERGED)\r\n" in text


def test_a_short_last_segment_joins_the_one_before_it():
    text = program("T", [passes(
        ("rapid", 0.5, 0.1), ("feed", 0.5, -0.5), ("feed", 0.6, -0.5), ("feed", 0.6003, -0.5), ("rapid", 0.9, 0.1))])
    assert [b for b in blocks_of(text) if "G01" in b] == ["G40 G01 X1.0000 Z-0.5000 F5.0", "G01 X1.2006 Z-0.5000"]


def test_a_cut_shorter_than_the_minimum_is_left_out():
    text = program("T", [passes(
        ("rapid", 0.5, 0.1), ("feed", 0.5, 0.0995), ("rapid", 0.9, 0.1), ("rapid", 0.6, 0.1), ("feed", 0.6, -0.5),
        ("rapid", 0.9, -0.5))], THOUSANDTH)
    assert [b for b in blocks_of(text) if "G01" in b] == ["G40 G01 X1.2000 Z-0.5000 F5.0"]
    assert "(1 SEGMENTS SHORTER THAN 0.0010 MERGED)\r\n" in text


def test_rough_then_finish_with_one_tool():
    rough = passes(("rapid", 0.9, 0.1), ("rapid", 0.75, 0.1), ("feed", 0.75, -1.2), ("rapid", 0.9, -1.2),
                   ("rapid", 0.9, 0.1), tool=10, spindle=Spindle(True, 400), feed=Feed(True, 0.008))
    text = program("T", [rough, c2_cut(side="left")])
    lines = blocks_of(text)
    assert text.count("M06") == 1 and text.count("G96 S400 M03") == 1 and text.count("G99") == 1
    assert "G40 G01 X1.5000 Z-1.2000 F0.0080" in lines and "G41 G01 X0.0000 Z0.0000 F0.0050" in lines


def test_a_rapid_into_a_cut_is_fed_over_its_last_stretch():
    # The addon's rapids end on the stock. Along Z the cut carries straight on, so no block is added.
    text = program("T", [passes(
        ("rapid", 0.9, 0.2), ("rapid", 0.5, 0.2), ("rapid", 0.5, 0.04), ("feed", 0.5, 0.04), ("feed", 0.5, -0.5),
        ("feed", 0.8, -0.5), ("rapid", 0.9, -0.5), ("rapid", 0.9, 0.2), feed_in=0.05 * IN)])
    assert blocks_of(text)[4:-1] == [
        "G00 X1.8000 Z0.2000", "G00 X1.0000 Z0.2000", "G00 X1.0000 Z0.0900", "G40 G01 X1.0000 Z-0.5000 F5.0",
        "G01 X1.6000 Z-0.5000", "G00 X1.8000 Z-0.5000", "G00 X1.8000 Z0.2000"]


def test_a_fed_approach_that_turns_into_the_cut_keeps_its_corner():
    # A rapid down to a face, then the cut along Z; and a plunge that comes back out the way it went in.
    text = program("T", [passes(
        ("rapid", 0.9, 0.2), ("rapid", 0.9, 0.0), ("rapid", 0.5, 0.0), ("feed", 0.5, -0.5), ("rapid", 0.9, -0.5),
        ("rapid", 0.9, -0.7), ("rapid", 0.6, -0.7), ("feed", 0.4, -0.7), ("feed", 0.6, -0.7), ("rapid", 0.9, -0.7),
        feed_in=0.05 * IN)])
    assert blocks_of(text)[4:-1] == [
        "G00 X1.8000 Z0.2000", "G00 X1.8000 Z0.0000", "G00 X1.1000 Z0.0000", "G40 G01 X1.0000 Z0.0000 F5.0",
        "G01 X1.0000 Z-0.5000", "G00 X1.8000 Z-0.5000", "G00 X1.8000 Z-0.7000", "G00 X1.3000 Z-0.7000",
        "G01 X0.8000 Z-0.7000", "G01 X1.2000 Z-0.7000", "G00 X1.8000 Z-0.7000"]


def test_a_rapid_shorter_than_the_fed_approach_is_fed_whole():
    text = program("T", [passes(
        ("rapid", 0.9, 0.1), ("rapid", 0.5, 0.1), ("rapid", 0.5, 0.07), ("feed", 0.5, -0.5), ("rapid", 0.9, -0.5),
        feed_in=0.05 * IN)])
    assert blocks_of(text)[4:-1] == [
        "G00 X1.8000 Z0.1000", "G00 X1.0000 Z0.1000", "G40 G01 X1.0000 Z0.0700 F5.0", "G01 X1.0000 Z-0.5000",
        "G00 X1.8000 Z-0.5000"]


def test_only_a_rapid_into_a_cut_is_shortened():
    # Not the path's first move, whose start is unknown, nor a rapid before a feed that goes nowhere.
    moves = (("rapid", 0.5, 0.1), ("feed", 0.5, -0.5), ("rapid", 0.9, -0.5), ("feed", 0.9, -0.5), ("rapid", 0.9, 0.1))
    assert program("T", [passes(*moves, feed_in=0.05 * IN)]) == program("T", [passes(*moves)])
    with pytest.raises(ValueError):
        program("T", [passes(*moves, feed_in=-1.0)])


@pytest.mark.parametrize("moves", [
    (), (("feed", 0.5, -0.5),), (("rapid", 0.5, 0.1), ("rapid", 0.9, 0.1)),
])
def test_paths_the_writer_cannot_take_are_refused(moves):
    with pytest.raises(ValueError):
        program("T", [passes(*moves)])


def test_an_inside_thread_is_written_as_machine_round_3_asks_about_it():
    # Program D6: the bore as the minor diameter, SI0, and rapids that enter and leave the bore along Z.
    thread = Thread(
        tool=12, rpm=300, major=1.0 * IN, minor=0.91 * IN, z_start=0.25 * IN, z_end=-0.5 * IN, pitch=0.0833 * IN,
        passes=4, outside=False, approach=P(0.4, 0.25), retract=P(0.4, 0.25),
        way_in=(P(0.9, 0.3), P(0.4, 0.3)), way_out=(P(0.4, 0.3), P(0.9, 0.3)))
    text = program("T", [thread], Machine(block_numbers=False))
    assert ("G00 X1.8000 Z0.3000\r\nG00 X0.8000 Z0.3000\r\nG00 X0.8000 Z0.2500\r\n"
            "G138 XB+1.0000A ZB+0.2500A XM+0.9100A XE+1.0000A ZE-0.5000A PI0.0833 NP04 SP00 A29.500 SI0 ST01 "
            "S0300 T12\r\n"
            "G00 X0.8000 Z0.2500\r\nG00 X0.8000 Z0.3000\r\nG00 X1.8000 Z0.3000\r\nM30\r\n") in text
    with pytest.raises(ValueError, match="inside thread needs G138"):  # G92 has no word for the side
        program("T", [dataclasses.replace(thread, plunge_angle=29.5, spring_passes=1)], Machine(thread_cycle="G92"))


def short_forms(operations):
    """The program in full, without repeated coordinates, and without repeated G00 and G01 either."""
    return [program("T", operations, Machine(repeat_axis_values=axes, repeat_commands=commands))
            for axes, commands in ((True, True), (False, True), (False, False))]


def test_a_coordinate_that_stays_the_same_is_left_out_when_asked():
    moves = passes(("rapid", 0.9, 0.1), ("rapid", 0.5, 0.1), ("feed", 0.5, -0.5), ("feed", 0.8, -0.5),
                   ("rapid", 0.9, -0.5), ("rapid", 0.9, 0.1))
    _, axes, both = short_forms([moves])
    assert blocks_of(axes)[4:-1] == [
        "G00 X1.8000 Z0.1000", "G00 X1.0000", "G40 G01 Z-0.5000 F5.0", "G01 X1.6000", "G00 X1.8000",
        "G00 Z0.1000"]
    assert blocks_of(both)[4:-1] == [
        "G00 X1.8000 Z0.1000", "X1.0000", "G40 G01 Z-0.5000 F5.0", "X1.6000", "G00 X1.8000", "Z0.1000"]


def test_arcs_tool_changes_and_threads_are_never_shortened():
    _, _, text = short_forms([c2_cut(), c4_thread(), c2_cut()])
    lines = blocks_of(text)
    assert "G02 X1.0000 Z-0.2000 I0.0000 K-0.2000" in lines and "G03 X1.4000 Z-0.9000 I0.2000 K0.0000" in lines
    for index, line in enumerate(lines):
        if line.startswith(("G138", "T")):
            following = next(block for block in lines[index + 1:] if "X" in block and "XB" not in block)
            assert following.startswith("G00 X") and " Z" in following


def test_the_short_forms_make_the_same_events():
    rough = passes(("rapid", 0.9, 0.1), ("rapid", 0.75, 0.1), ("feed", 0.75, -1.2), ("feed", 0.8, -1.2),
                   ("rapid", 0.9, -1.2), ("rapid", 0.9, 0.1))
    full, axes, both = (events(text) for text in short_forms([rough, c2_cut(), c4_thread()]))
    assert len(full) > 10 and full == axes == both


def roughing_pass(x, **changes):
    """A pass as Turn Rough stores it, from in front of the part to a shoulder."""
    path = Contour([Line(P(x, 0.05), P(x, -0.6)), Line(P(x, -0.6), P(x + 0.07, -0.6))])
    return dataclasses.replace(c2_cut(
        side="left", path=path, approach=(P(0.7, 0.05),), retract=(P(0.7, -0.58),)), **changes)


def test_passes_say_only_what_changes():
    short = program("T", [roughing_pass(0.5), roughing_pass(0.4)],
                    Machine(repeat_axis_values=False, g40_every_pass=True))
    assert blocks_of(short) == [
        "G99 G40", "G20", "T10 M06", "G96 S400 M03",
        "G00 X1.4000 Z0.0500", "G00 X1.0000", "G41 G01 Z-0.6000 F0.0050", "G01 X1.1400", "G40 G00 X1.4000 Z-0.5800",
        "G00 Z0.0500", "G00 X0.8000", "G41 G01 Z-0.6000", "G01 X0.9400", "G40 G00 X1.4000 Z-0.5800",
        "M30"]


def test_g40_once_after_the_last_pass_on_a_side():
    machine = Machine(repeat_axis_values=False, g40_every_pass=False)
    short = program("T", [roughing_pass(0.5), roughing_pass(0.4)], machine)
    assert blocks_of(short) == [
        "G99 G40", "G20", "T10 M06", "G96 S400 M03",
        "G00 X1.4000 Z0.0500", "G00 X1.0000", "G41 G01 Z-0.6000 F0.0050", "G01 X1.1400", "G00 X1.4000 Z-0.5800",
        "G00 Z0.0500", "G00 X0.8000", "G01 Z-0.6000", "G01 X0.9400", "G40 G00 X1.4000 Z-0.5800",
        "M30"]
    assert short == program("T", [roughing_pass(0.5), roughing_pass(0.4)], Machine(repeat_axis_values=False))  # the default


def test_g40_comes_before_another_side_tool_or_kind_of_cut():
    machine = Machine(repeat_axis_values=False, g40_every_pass=False)
    groove = passes(("rapid", 0.9, -0.3), ("feed", 0.4, -0.3), ("rapid", 0.9, -0.3))
    cuts = [roughing_pass(0.5), roughing_pass(0.45), c2_cut(side="right"), roughing_pass(0.4), roughing_pass(0.35, tool=11),
            roughing_pass(0.3, tool=11), c4_thread(tool=11), roughing_pass(0.25, tool=11),
            dataclasses.replace(groove, tool=11), roughing_pass(0.2, tool=11)]
    words = [word for line in blocks_of(program("T", cuts, machine))[1:] for word in line.split() if word in ("G40", "G41", "G42")]
    assert words == ["G41", "G40", "G42", "G40", "G41", "G40", "G41", "G40", "G41", "G40", "G41", "G40"]
    alone = program("T", [roughing_pass(0.5)], machine)
    every = Machine(repeat_axis_values=False, g40_every_pass=True)
    assert alone == program("T", [roughing_pass(0.5)], every)  # nothing to leave out


def test_without_g40_the_control_makes_the_same_cuts():
    cuts = [roughing_pass(0.5), roughing_pass(0.45), roughing_pass(0.4), c2_cut(side="left"), c4_thread(tool=10)]

    def made(**settings):
        found = events(program("T", cuts, Machine(block_numbers=False, **settings)))
        # A POSITION has no tool offset at the control; the model gives it the one in force.
        return [dataclasses.replace(event, offset="") if event.kind == "POSITION" else event for event in found]

    for short in (True, False):
        for commands in (True, False):
            form = {"repeat_axis_values": not short, "repeat_commands": commands}
            assert made(g40_every_pass=False, **form) == made(g40_every_pass=True, **form)


def test_g40_every_pass_does_nothing_where_freecad_applies_the_radius():
    cuts = [roughing_pass(0.5, nose=0.4), roughing_pass(0.45, nose=0.4)]
    texts = [program("T", cuts, Machine(nose_radius_by="FreeCAD", g40_every_pass=every)) for every in (True, False)]
    assert texts[0] == texts[1]


def test_the_feed_is_said_again_when_it_or_its_unit_or_the_tool_changes():
    machine = Machine(repeat_axis_values=False)
    cuts = [roughing_pass(0.5), roughing_pass(0.45, feed=Feed(True, 0.003)), roughing_pass(0.4, feed=Feed(False, 5.0)),
            roughing_pass(0.35), roughing_pass(0.3, tool=11), c4_thread(tool=11), roughing_pass(0.25, tool=11)]
    feeds = [line.split("F")[1] for line in blocks_of(program("T", cuts, machine)) if " F" in line]
    assert feeds == ["0.0050", "0.0030", "5.0", "0.0050", "0.0050", "0.0050"]


def test_a_rapid_to_where_the_tool_is_is_left_out():
    twice = roughing_pass(0.5, approach=(P(0.7, 0.05), P(0.7, 0.05), P(0.5, 0.05)))
    lines = blocks_of(program("T", [twice], Machine(repeat_axis_values=False)))
    assert lines[4:7] == ["G00 X1.4000 Z0.0500", "G00 X1.0000", "G41 G01 Z-0.6000 F0.0050"]


def test_a_thread_ends_with_nothing_the_control_ignores():
    machine = Machine(repeat_axis_values=False)
    same = c4_thread(retract=c4_thread().approach)
    lines = blocks_of(program("T", [same, roughing_pass(0.5, tool=12)], machine))
    thread = next(index for index, line in enumerate(lines) if line.startswith("G138"))
    assert lines[thread + 1:thread + 4] == ["G96 S400 M03", "G00 X1.4000 Z0.0500", "G00 X1.0000"]  # in full again
    assert blocks_of(program("T", [same], dataclasses.replace(machine, repeat_axis_values=True)))[-2].startswith("G00 X")
    g92 = blocks_of(program("T", [same], dataclasses.replace(machine, thread_cycle="G92")))
    assert g92[-2].startswith("G00 X")  # a bare X after G92 would be one more pass
    assert blocks_of(program("T", [c4_thread()], machine))[-2] == "G00 X1.2000 Z0.3500"  # it goes somewhere else


def test_a_shorter_program_makes_the_same_events():
    at = P(1.7657, 1.5157)
    groove = passes(("rapid", 0.9, -0.3), ("rapid", 0.55, -0.3), ("feed", 0.4, -0.3), ("rapid", 0.55, -0.3),
                    ("rapid", 0.55, -0.35), ("feed", 0.4, -0.35), ("feed", 0.4, -0.3), ("rapid", 0.9, -0.35))
    operations = [
        roughing_pass(0.5, check=at), roughing_pass(0.45), roughing_pass(0.4, feed=Feed(False, 5.0)), c2_cut(side="left"),
        dataclasses.replace(groove, tool=13, check=at), dataclasses.replace(groove, tool=13),
        c4_thread(retract=c4_thread().approach), roughing_pass(0.3, tool=12), c4_thread(), roughing_pass(0.35, tool=12), c2_cut(side="left", tool=12)]

    def made(**settings):
        text = program("T", operations, Machine(block_numbers=False, **settings))
        return [dataclasses.replace(event, comment="") for event in events(text)], len(text)

    full, long = made()
    for commands in (True, False):
        short, size = made(repeat_axis_values=False, repeat_commands=commands)
        assert short == full
        assert size < (0.85 if commands else 0.8) * long


def test_a_radius_check_after_each_tool_change():
    at = P(1.7657, 1.5157)  # the nose centre of a tool with R0.0157 whose tip is at X3.5 Z1.5
    rough = dataclasses.replace(passes(("rapid", 0.9, 0.1), ("feed", 0.5, 0.1), ("rapid", 0.9, 0.1)), check=at)
    text = program("T", [rough, rough, dataclasses.replace(c2_cut(), check=at, tool=14)])
    lines = blocks_of(text)
    assert lines.count("M00") == 2  # two tools, not three operations
    stop = lines.index("M00")
    assert lines[stop - 2:stop] == ["G00 X3.5314 Z1.6157", "G40 G01 X3.5314 Z1.5157 F5.0"]
    assert lines[stop - 3].startswith("G97")  # speed and feed are known before the first move
    assert " Z" in lines[stop + 1]  # and the next move says where it goes in full
    assert "M00" not in program("T", [c2_cut()])


def test_a_control_that_sees_the_part_from_below_has_both_senses_the_other_way():
    # As Fanuc and Haas: OD toward the chuck G42, a convex corner G03. The coordinates are the same.
    ours = program("T", [c2_cut(side="left")])
    theirs = program("T", [c2_cut(side="left")], Machine(seen_from_above=False))
    swapped = {"G41": "G42", "G42": "G41", "G02": "G03", "G03": "G02"}
    assert "G41 G01" in ours and "G42 G01" in theirs
    assert [" ".join(swapped.get(word, word) for word in line.split()) for line in blocks_of(ours)] == blocks_of(theirs)
