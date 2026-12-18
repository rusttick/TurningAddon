# SPDX-License-Identifier: LGPL-2.0-or-later
"""How Turn Finish gets to the start of a cut: no rapid of the posted file may put the insert in the part.

Where a rapid ends on the start of a G41 or G42 cut, the control may put the centre of the nose there, or the nose
already beside the cut. Which of the two is not known, so both must be clear.
"""

import math
import unittest

import FreeCAD
import Part
from jobs import MACHINE, add_tool, make_job, open_fixture, set_limit, shipped_machine
from Path.Post.Processor import PostProcessorFactory
from shapes import IN

from PathTurnScripts import PathTurnFace, PathTurnFinish, PathTurnRough
from PathTurnScripts.PathTurnBore import ensure_smallest_bore
from protolathe.contour import Contour, Line, Point
from protolathe.converter import events
from protolathe.offset import offset


def rapids(text, nose):
    """Where the centre of the nose ends each rapid of the file, both ways where it depends on the control."""
    found, at = [], None

    def place(point):
        return Point(point[0] / 2 * IN, point[1] * IN)

    for event in events(text):
        if event.kind == "POSITION":
            at = event.end
            found.append(place(at))
            continue
        if event.begin != at and event.offset != "CENTER":
            start, end = place(event.begin), place(event.end)
            beside = offset(Contour([Line(start, end)]), nose, left=event.offset == "LEFT")
            found += [start, beside.start]
        at = event.end
    return found


class WayInTest(unittest.TestCase):
    def setUp(self):
        self.document = None

    def tearDown(self):
        if self.document:
            FreeCAD.closeDocument(self.document.Name)

    def finish(self, part, bit="vnmg_mvjnr", mode="External", longer=0.0):
        model = None
        if isinstance(part, str):
            self.document = open_fixture(part)
        else:
            self.document = FreeCAD.newDocument("WayIn")
            model = self.document.addObject("Part::Feature", "Part")
            model.Shape = part
        self.job, _ = make_job(self.document, model)
        self.job.Machine = MACHINE
        if hasattr(self.job.Stock, "ExtZpos"):  # FreeCAD's box; a bored blank is as long as it is
            self.job.Stock.ExtZpos = longer
        tool = add_tool(self.job, bit=bit, number=2)
        tool.HorizFeed = "127 mm/min"
        if mode == "Internal":
            ensure_smallest_bore(tool)
            tool.TurnSmallestBore = 5
        self.document.recompute()
        operation = PathTurnFinish.Create("TurnFinish", parentJob=self.job)
        operation.ToolController = tool
        operation.Mode = mode
        return operation

    def post(self, operation):
        operation.Proxy.execute(operation)
        processor = PostProcessorFactory.get_post_processor({"job": self.job, "operations": [operation]}, "prototrak")
        processor._machine = shipped_machine()
        ((_, text),) = processor.export2()
        return text

    def closest(self, operation, nose, front=0.0):
        """How near the nose's edge comes to the part, and to what is left in front of it, at the end of any rapid."""
        self.text = self.post(operation)
        shape = self.job.Model.Group[0].Shape
        if front:
            box = shape.optimalBoundingBox(False, False)
            shape = shape.fuse(Part.makeCylinder(box.XMax, front))

        def away(point):
            place = FreeCAD.Vector(abs(point.x), 0, point.z)
            return 0.0 if shape.isInside(place, 1e-6, True) else shape.distToShape(Part.Vertex(place))[0]

        return min(away(point) for point in rapids(self.text, nose)) - nose

    def test_onto_the_front_face(self):
        operation = self.finish("c2_profile")
        self.assertGreater(self.closest(operation, 0.8), 0.9)  # the machine's fed approach, 1 mm

    def test_no_lead_in(self):
        operation = self.finish("c2_profile")
        operation.LeadIn = 0
        self.assertGreater(self.closest(operation, 0.8), 0.9)
        self.assertIn("X-0.1024 Z0.0709\r\nN80 G41 G01 Z0.0000 F5.0\r\nN90 G01 X0.6000\r\n", self.text)

    def test_onto_a_domed_end(self):
        operation = self.finish("ball_knob")
        set_limit(operation, "FinalDepth", -0.3 * IN)
        self.assertGreater(self.closest(operation, 0.8), 0.9)

    def test_onto_a_bar_that_was_not_faced(self):
        operation = self.finish("c2_profile", longer=3.0)
        self.assertGreater(self.closest(operation, 0.8, front=3.0), 0.9)

    def test_onto_a_cone(self):
        for half_angle in (80, 45, 15):
            with self.subTest(half_angle=half_angle):
                self.tearDown()
                radius, length = 10.0, 10.0 / math.tan(math.radians(half_angle))
                cone = Part.makeCone(radius, 0, length, FreeCAD.Vector(0, 0, -length))
                bar = Part.makeCylinder(radius, 10, FreeCAD.Vector(0, 0, -length - 10))
                operation = self.finish(cone.fuse(bar).removeSplitter())
                self.assertGreater(self.closest(operation, 0.8), 0.9)

    def test_part_way_along_a_diameter(self):
        operation = self.finish("thread_shoulder")
        set_limit(operation, "StartDepth", -0.3 * IN)
        set_limit(operation, "FinalDepth", -0.5 * IN)
        self.assertGreater(self.closest(operation, 0.8), 0.9)

    def test_part_way_out_on_the_front_face(self):
        operation = self.finish("c2_profile")
        set_limit(operation, "MinDiameter", 0.3 * IN)
        self.assertGreater(self.closest(operation, 0.8), 0.9)

    def test_roughing_and_facing(self):
        for module in (PathTurnRough, PathTurnFace):
            for fixture in ("c2_profile", "thread_od", "ball_knob"):  # with a relief and a ball's back to go down into
                with self.subTest(operation=module.__name__, part=fixture):
                    self.tearDown()
                    finish = self.finish(fixture, longer=3.0)
                    tool, finish.Active = finish.ToolController, False  # the job is made with it; this one cuts the bar
                    operation = module.Create("Operation", parentJob=self.job)
                    operation.ToolController = tool
                    self.assertGreater(self.closest(operation, 0.8), 0.0)

    def test_into_a_bore(self):
        operation = self.finish("bushing_bore", bit="ccmt_sclcr_bar", mode="Internal")
        self.assertGreater(self.closest(operation, 0.4), 0.0)

    def test_into_a_bore_with_a_rounded_mouth(self):
        ring = Part.makeCylinder(20, 20, FreeCAD.Vector(0, 0, -20)).cut(Part.makeCylinder(12, 20, FreeCAD.Vector(0, 0, -20)))
        mouth = [edge for edge in ring.Edges if isinstance(edge.Curve, Part.Circle)
                 and abs(edge.Curve.Radius - 12) < 1e-6 and abs(edge.Curve.Center.z) < 1e-6]
        operation = self.finish(ring.makeFillet(2, mouth), bit="ccmt_sclcr_bar", mode="Internal")
        self.assertGreater(self.closest(operation, 0.4), 0.0)

