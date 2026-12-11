# SPDX-License-Identifier: LGPL-2.0-or-later
import os

import pytest
from shapes import HERE, IN, P, c2_path, machine_program

from protolathe.cam import Feed, FinishProgram, Spindle, finishing
from protolathe.contour import Contour, Line
from protolathe.machine import Machine


def c2_program(**changes) -> FinishProgram:
    settings = {
        "title": "C2 - CAM SEMANTICS, VIEW ONLY", "tool": 10, "compensation": "G42",
        "spindle": Spindle(constant_surface_speed=True, speed=400), "feed": Feed(per_rev=True, rate=0.005),
        "path": c2_path(), "retract": P(0.9, 0.1)}
    settings.update(changes)
    return FinishProgram(**settings)


def test_reproduces_the_program_the_lathe_accepted():
    # Byte for byte, but for the one comment C2 carried to test the comment field.
    accepted = machine_program("C2.CAM").replace(" (FACE A23456789B23456789C23456789)", "")
    assert finishing(c2_program()) == accepted


def test_golden_od_finishing_file():
    text = finishing(c2_program(
        title="C2 PROFILE - OD FINISH", compensation="G41",
        notes=("T10 R0.0313 G41 OD", "ABS 0: X ON CENTRE, Z ON THE FRONT FACE")))
    golden = HERE / "golden" / "c2_finish.CAM"
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_bytes(text.encode("ascii"))
    assert text == golden.read_bytes().decode("ascii")


def test_file_layout():
    text = finishing(c2_program())
    lines = text.split("\r\n")
    assert lines[-1] == "" and lines[-2] == "%" and "\n" not in text.replace("\r\n", "")
    blocks = [line for line in lines if line.startswith("N")]
    assert [int(block.split()[0][1:]) for block in blocks] == list(range(10, 10 * len(blocks) + 1, 10))
    assert sum("F" in block for block in blocks) == 1  # feed once: it is modal
    assert blocks[-2] == "N130 G40 G00 X1.8000 Z0.1000" and blocks[-1] == "N140 M30"


def test_rpm_and_feed_per_minute_as_in_machine_test_c1():
    path = Contour([Line(P(0.5, 0.1), P(0.5, -0.5)), Line(P(0.5, -0.5), P(0.8, -0.5))])
    text = finishing(FinishProgram(
        title="C1", tool=11, compensation="G40", spindle=Spindle(False, 500), feed=Feed(False, 5.0),
        path=path, retract=P(0.9, -0.5)))
    accepted = machine_program("C1.CAM").split("\r\n")
    ours = [line.split(" ", 1)[1] for line in text.split("\r\n") if line.startswith("N")]
    assert ours[:4] == accepted[1:5]  # G98 G40 / G20 / T11 M06 / G97 S500 M03
    assert ours[4:8] == ["G00 X1.0000 Z0.1000", *accepted[7:10]]


def test_metric_output_as_in_machine_test_c5():
    path = Contour([Line(P(0, 0.1), P(0, 0)), Line(P(0, 0), P(0.3, 0))])
    text = finishing(FinishProgram(
        title="C5", tool=10, compensation="G40", spindle=Spindle(False, 500), feed=Feed(False, 127.0),
        path=path, retract=P(0.9, 0.1)), Machine(units="mm"))
    assert "N20 G21\r\n" in text
    assert "G00 X0.000 Z2.540\r\n" in text and "G40 G01 X0.000 Z0.000 F127.0\r\n" in text
    assert "G01 X15.240 Z0.000\r\n" in text and "G40 G00 X45.720 Z2.540\r\n" in text


def test_merged_segments_are_reported_in_the_header():
    path = Contour([
        Line(P(0.5, 0.1), P(0.5, -0.5)), Line(P(0.5, -0.5), P(0.5003, -0.5003)),
        Line(P(0.5003, -0.5003), P(0.8, -0.5003))])
    text = finishing(c2_program(path=path))
    assert "(1 SEGMENTS SHORTER THAN 0.0010 MERGED)\r\n" in text
    assert "G01 X1.0000 Z-0.5003 F0.0050" in text and "G01 X1.6000 Z-0.5003" in text


def test_comments_are_plain_text():
    text = finishing(c2_program(title="shaft (rev b) Ø 1.4"))
    assert text.startswith("(shaft [rev b] ? 1.4)\r\n")


@pytest.mark.parametrize("changes", [
    {"tool": 0}, {"tool": 100}, {"compensation": "G43"},
    {"feed": Feed(per_rev=True, rate=0.2)}, {"feed": Feed(per_rev=False, rate=0.05)},
    {"spindle": Spindle(True, 0)},
])
def test_settings_the_control_cannot_take_are_refused(changes):
    with pytest.raises(ValueError):
        finishing(c2_program(**changes))


def test_inch_values_come_from_mm_geometry():
    # 0.3 in is 7.62 mm; the diameter must read 0.6000, not 0.5999 or 0.6001.
    assert c2_path()[1].end.x == pytest.approx(0.3 * IN)
    assert "G01 X0.6000 Z0.0000\r\n" in finishing(c2_program())
