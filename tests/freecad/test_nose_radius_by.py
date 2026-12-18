# SPDX-License-Identifier: LGPL-2.0-or-later
"""The machine setting Nose radius applied by: every cut posted as FreeCAD's own path, and the part is the same."""

import math

import Part
from jobs import add_tool, golden, machine_with, set_limit, shipped_machine, solid_bar
from Path.Post.Processor import PostProcessorFactory
from shapes import IN, bushing_inside, c2_part, gap, samples
from test_roughing import Posting

from PathTurnScripts import PathTurnFace, PathTurnFinish, PathTurnGroove, PathTurnRough
from PathTurnScripts.PathTurnBore import ensure_smallest_bore
from protolathe.contour import Arc, Contour, Line, Point
from protolathe.converter import arc_centre, events

TIP = {"nose_radius_by": "FreeCAD", "g40_follows": "Tool tip"}
CENTRE = {"nose_radius_by": "FreeCAD"}
ROUNDING = 0.004  # mm: four decimals of an inch, on two ends


class NoseRadiusByTest(Posting):
    def text(self, operation, **settings):
        processor = PostProcessorFactory.get_post_processor({"job": self.job, "operations": [operation]}, "prototrak")
        processor._machine = shipped_machine()
        processor._machine.postprocessor_properties.update(settings)
        ((_, text),) = processor.export2()
        return text

    def centres(self, text, nose, inside, tip):
        """Where the centre of the nose goes in the cuts of a posted file, on a control whose G40 follows that point."""
        dx, dz = (-nose if inside else nose, nose) if tip else (0.0, 0.0)
        paths, checks = [], text.count("M00\r\n")
        for event in [event for event in events(text) if event.kind in ("TURN", "ARC")][checks:]:
            self.assertEqual(event.offset, "CENTER")
            start, end = (Point(x / 2 * IN + dx, z * IN + dz) for x, z in (event.begin, event.end))
            if event.kind == "ARC":
                x, z = arc_centre(event)
                paths.append(Arc(start, end, Point(x * IN + dx, z * IN + dz), event.direction == 1))
            else:
                paths.append(Line(start, end))
        return paths

    def assert_shown_is_posted(self, operation, nose, inside=False):
        """Both kinds of file put the nose where the operation's own path has it."""
        feeds, at = [], None
        for command in operation.Path.Commands:
            if command.Name in ("G0", "G1"):
                to = Point(command.Parameters["X"], command.Parameters["Z"])
                if command.Name == "G1" and math.dist(at, to) > 1e-5:
                    feeds.append(Line(at, to))
                at = to
        for settings in (TIP, CENTRE):
            paths = self.centres(self.text(operation, **settings), nose, inside, settings is TIP)
            for path in paths:
                points = ([path.point_at(path.sweep * n / 8) for n in range(9)] if isinstance(path, Arc)
                          else samples(Contour([path]), 8))
                for point in points:
                    self.assertLess(min(gap(point, Contour([feed])) for feed in feeds), 0.005 + ROUNDING)
            for feed in feeds:  # and nothing is left out
                middle = feed.middle
                self.assertLess(min(
                    abs(math.dist(middle, path.centre) - path.radius) if isinstance(path, Arc)
                    else gap(middle, Contour([path])) for path in paths), 0.005 + ROUNDING)
        return self.text(operation, **TIP)

    def test_a_finish(self):
        operation = self.run_(PathTurnFinish)
        text = self.assert_shown_is_posted(operation, 0.4)
        self.assertEqual(text, golden("c2_profile_tip.CAM", text))
        self.assertIn("(T10 NOSE R0.0157 G40 OD)\r\n(T10 THE FILE HOLDS THE PATH OF THE TOOL'S TIP FOR THAT R: ", text)
        self.assertNotIn("M00", text)
        self.assertIn("CHECK THE INSERT'S OWN R)", self.text(operation, radius_check=True, **TIP))
        for path in self.centres(text, 0.4, inside=False, tip=True):
            if isinstance(path, Line):
                for point in samples(Contour([path])):
                    self.assertGreater(gap(point, c2_part()), 0.4 - ROUNDING)
        self.assertIn("THE NOSE'S CENTRE FOR THAT R, NOT THE SIZES CUT", self.text(operation, **CENTRE))
        self.assertEqual(self.text(operation, radius_check=True, **CENTRE).count("M00\r\n"), 1)  # there it can

    def test_selected_faces(self):
        operation = self.make(PathTurnFinish)
        for face in ("Face3", "Face5"):
            operation.Proxy.addBase(operation, self.job.Model.Group[0], face)
        operation.Proxy.execute(operation)
        self.assert_shown_is_posted(operation, 0.4)

    def test_roughing_and_facing(self):
        self.assert_shown_is_posted(self.run_(PathTurnRough), 0.4)
        self.job.Stock.ExtZpos = 2
        self.document.recompute()
        text = self.assert_shown_is_posted(self.run_(PathTurnFace), 0.4)
        last = [event.end for event in events(text) if event.kind == "TURN"][-1]
        self.assertEqual(last, (-0.0315, 0.0))  # the tip goes past the centre by its radius, so no pip is left

    def test_a_setting_of_the_control_changes_no_operation(self):
        operation = self.run_(PathTurnFinish)
        program = operation.FinishProgram
        from unittest.mock import patch
        with patch(*machine_with(**TIP)):
            operation.Proxy.execute(operation)
        self.assertEqual(operation.FinishProgram, program)


class NoseRadiusByBoreTest(NoseRadiusByTest):
    fixture = "bushing_bore"
    bar = False  # the bore is finished from a hole that is there

    # Only the bore here: the rest is the class above.
    test_a_finish = test_selected_faces = test_roughing_and_facing = None
    test_a_setting_of_the_control_changes_no_operation = None

    def test_a_bore(self):
        bar = add_tool(self.job, bit="ccmt_sclcr_bar", number=15)
        bar.HorizFeed = "127 mm/min"
        ensure_smallest_bore(bar)
        bar.TurnSmallestBore = 0.5 * IN
        finish = self.run_(PathTurnFinish, bar, Mode="Internal")
        text = self.assert_shown_is_posted(finish, 0.4, inside=True)
        self.assertIn("(T15 NOSE R0.0157 G40 ID)", text)
        diameters = {event.end[0] for event in events(text) if event.kind == "TURN" and event.begin[0] == event.end[0]}
        self.assertTrue({1.0, 0.75} <= diameters, diameters)
        for path in self.centres(text, 0.4, inside=True, tip=True):
            if isinstance(path, Line):
                for point in samples(Contour([path])):
                    self.assertGreater(gap(point, bushing_inside()), 0.4 - ROUNDING)
        finish.Active = False
        solid_bar(self.job)  # roughed from a hole drilled by hand, which Radial Min says is there
        rough = self.make(PathTurnRough, bar, Mode="Internal")
        set_limit(rough, "MinDiameter", 0.6 * IN)
        rough.Proxy.execute(rough)
        self.assert_shown_is_posted(rough, 0.4, inside=True)


class NoseRadiusByGrooveTest(Posting):
    fixture = "thread_od"

    def test_a_groove_is_posted_as_before(self):
        tool = add_tool(self.job, bit="grooving", number=13)
        tool.HorizFeed = "50 mm/min"
        operation = self.make(PathTurnGroove, tool)
        model = self.job.Model.Group[0]
        floor = next(f"Face{n}" for n, face in enumerate(model.Shape.Faces, 1)
                     if isinstance(face.Surface, Part.Cylinder) and abs(face.Surface.Radius - 0.41 * IN) < 1e-3)
        operation.Proxy.addBase(operation, model, floor)
        operation.Proxy.execute(operation)
        texts = []
        for settings in ({}, TIP):
            processor = PostProcessorFactory.get_post_processor(
                {"job": self.job, "operations": [operation]}, "prototrak")
            processor._machine = shipped_machine()
            processor._machine.postprocessor_properties.update(settings)
            texts.append(processor.export2()[0][1])
        self.assertEqual(*texts)
