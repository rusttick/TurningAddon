# SPDX-License-Identifier: LGPL-2.0-or-later
"""Turn Finish on selected faces: those and no others, posted as their own sizes."""

import itertools
import json
import os
import tempfile
import unittest

import FreeCAD
import Part
from jobs import MACHINE, add_tool, golden, make_job, open_fixture, set_limit, shipped_machine
from Path.Post.Processor import PostProcessorFactory
from shapes import IN, P, bushing_inside, c2_part, gap, samples
from test_roughing import ROUNDING, nose_paths

from PathTurnScripts import PathTurnFinish, PathTurnRough
from PathTurnScripts.PathTurnBore import ensure_smallest_bore
from protolathe.contour import Contour, Point, distance
from protolathe.converter import events
from protolathe.offset import offset

NOSE = 0.8  # mm, the bundled VNMG


def stepped(*diameters):
    """A bar, in inches: each diameter with the Z where it ends, from the front. One face for each surface."""
    front, parts = 0.0, []
    for diameter, back in diameters:
        parts.append(Part.makeCylinder(diameter / 2 * IN, (front - back) * IN, FreeCAD.Vector(0, 0, back * IN)))
        front = back
    return parts[0].fuse(parts[1:]) if len(parts) > 1 else parts[0]


class FacesTest(unittest.TestCase):
    def setUp(self):
        self.document = None

    def tearDown(self):
        if self.document:
            FreeCAD.closeDocument(self.document.Name)

    def finish(self, part, bit="vnmg_mvjnr", mode="External"):
        """A Turn Finish on a fixture or a solid, with no face selected yet."""
        if self.document:
            FreeCAD.closeDocument(self.document.Name)
        model = None
        if isinstance(part, str):
            self.document = open_fixture(part)
        else:
            self.document = FreeCAD.newDocument("Faces")
            model = self.document.addObject("Part::Feature", "Part")
            model.Shape = part
        self.job, _ = make_job(self.document, model)
        self.job.Machine = MACHINE
        self.tool = add_tool(self.job, bit=bit, number=14)
        self.tool.HorizFeed = "127 mm/min"  # 5 in/min
        if mode == "Internal":
            ensure_smallest_bore(self.tool)
            self.tool.TurnSmallestBore = 0.5 * IN
        operation = PathTurnFinish.Create("TurnFinish", parentJob=self.job)
        operation.ToolController = self.tool
        operation.Mode = mode
        return operation

    def face(self, z, diameter=None):
        """The name of the face whose middle is at that Z, and of that diameter if one is given; inches."""
        shape = self.job.Model.Group[0].Shape
        (name,) = [f"Face{n}" for n, face in enumerate(shape.Faces, 1)
                   if abs((face.BoundBox.ZMin + face.BoundBox.ZMax) / 2 - z * IN) < 0.2
                   and (diameter is None or abs(getattr(face.Surface, "Radius", 0) - diameter / 2 * IN) < 1e-3)]
        return name

    def select(self, operation, *names):
        operation.Base = []
        for name in names:
            operation.Proxy.addBase(operation, self.job.Model.Group[0], name)

    def run_(self, operation, *names):
        self.select(operation, *names)
        operation.Proxy.execute(operation)
        return [Contour.from_data(cut["path"]) for cut in json.loads(operation.FinishProgram)["cuts"]]

    def refused(self, operation, *names):
        with self.assertRaises(RuntimeError) as refusal:
            self.run_(operation, *names)
        self.assertEqual(operation.FinishProgram, "")  # nothing left to post
        self.assertFalse([c for c in operation.Path.Commands if c.Name in ("G0", "G1")])
        return str(refusal.exception)

    def post(self, operation):
        processor = PostProcessorFactory.get_post_processor({"job": self.job, "operations": [operation]}, "prototrak")
        processor._machine = shipped_machine()
        ((_, text),) = processor.export2()
        return text

    def rapids(self, operation):
        """Every rapid of the path shown, as (from, to)."""
        at, found = None, []
        for command in operation.Path.Commands:
            if command.Name in ("G0", "G1"):
                to = Point(command.Parameters["X"], command.Parameters["Z"])
                if command.Name == "G0" and at is not None:
                    found.append((at, to))
                at = to
        return found

    def test_everything_but_the_front_face(self):
        operation = self.finish(stepped((0.372, -0.5912), (0.704, -0.9256)))
        small, shoulder, large = self.face(-0.2956), self.face(-0.5912), self.face(-0.7584)
        (path,) = self.run_(operation, small, shoulder, large)
        self.assertEqual(len(path), 4)  # in along X, then the three faces
        self.assertEqual(operation.Proxy.selected(operation)[0][0], self.job.Model.Group[0])
        for command in operation.Path.Commands:  # the tool never comes nearer the axis than the small diameter
            if "X" in command.Parameters:
                self.assertGreaterEqual(command.Parameters["X"], 0.186 * IN + NOSE - 1e-5)
        text = self.post(operation)
        self.assertEqual(text, golden("finish_faces.CAM", text))
        self.assertIn("G00 X0.5137 Z0.1024\r\nN80 G41 G01 X0.3720 F5.0\r\n", text)
        self.assertNotIn("X0.0000", text)
        self.assertNotIn("X-", text)

    def test_with_nothing_selected_the_whole_outside_is_cut(self):
        operation = self.finish("c2_profile")
        (path,) = self.run_(operation)
        self.assertEqual(len(path), 6)
        self.assertLess(distance(path[0].end, Point(-1.0 - NOSE, 0.0)), 1e-9)  # past the centre
        self.assertIn("front face included", operation.Proxy.face_summary(operation))

    def test_every_choice_of_faces_posts_a_file_that_leaves_the_part_whole(self):
        operation = self.finish("c2_profile")
        names = ["Face1", "Face2", "Face3", "Face4", "Face5"]
        part = c2_part()
        for count in range(1, 6):
            for chosen in itertools.combinations(names, count):
                with self.subTest(faces=chosen):
                    cuts = self.run_(operation, *chosen)
                    apart = sum(1 for n, name in enumerate(names)
                                if name in chosen and (n == 0 or names[n - 1] not in chosen))
                    self.assertEqual(len(cuts), apart)
                    text = self.post(operation)
                    self.assertEqual((text.count("G41 G01"), text.count("G40 G00")), (1, 1))
                    self.assertEqual({e.offset for e in events(text) if e.kind in ("TURN", "ARC")}, {"LEFT"})
                    for (start, end) in self.rapids(operation):  # never through the part, nor skimming it
                        line = samples(Contour([type(cuts[0][0])(start, end)])) if start != end else [start]
                        self.assertGreater(min(gap(point, part) for point in line), NOSE - 1e-4)

    def test_the_posted_straight_cuts_put_the_nose_on_the_selected_faces(self):
        operation = self.finish("thread_shoulder")
        part = Contour([item for item in PathTurnFinish.turned_profile(
            self.job.Model.Group[0].Shape, self.document).outside])
        for chosen in ((-0.375,), (-0.75,), (-0.975,), (-0.375, -0.975), (-0.375, -0.75, -0.975)):
            with self.subTest(faces=chosen):
                self.run_(operation, *(self.face(z) for z in chosen))
                paths = nose_paths(self.post(operation), NOSE)
                self.assertAlmostEqual(min(gap(point, part) for path in paths for point in samples(path, 30)),
                                       NOSE, delta=ROUNDING)
                front = Contour([part[0]])
                self.assertGreater(min(point.x for path in paths for point in samples(path)), front.end.x)

    def test_both_sides_of_a_relief_in_one_operation(self):
        operation = self.finish("thread_od")
        blank, shoulder, behind = self.face(-0.535), self.face(-1.375), self.face(-1.6375)
        first, second = self.run_(operation, blank, shoulder, behind)
        self.assertLess(distance(first.end, P(0.9905 / 2, -1.0)), 1e-6)
        self.assertLess(distance(second.end, P(0.625, -1.9)), 1e-6)
        outside = self.job.Stock.Shape.BoundBox.XMax + NOSE
        retract, approach = (json.loads(operation.FinishProgram)["cuts"][n][way] for n, way in (
            (0, "retract"), (1, "approach")))
        self.assertGreater(retract[-1][0], outside)  # out of the stock before it goes along it
        self.assertEqual(retract[-1][0], approach[0][0])
        self.assertLess(retract[-1][1], 0)  # and not by way of the front of the part

    def test_a_relief_the_insert_cannot_enter_is_refused(self):
        operation = self.finish("thread_od")
        self.assertIn("leave out the face", self.refused(operation, self.face(-1.215)))

    def test_limits_hold_on_top_of_the_faces(self):
        operation = self.finish("thread_shoulder")
        set_limit(operation, "FinalDepth", -0.5 * IN)
        blank, behind = self.face(-0.375), self.face(-0.975)
        (path,) = self.run_(operation, blank, behind)
        self.assertLess(distance(path.end, P(0.5, -0.5)), 1e-6)
        self.assertIn("nothing of the selected faces", self.refused(operation, behind))

    def test_one_of_two_faces_on_one_diameter(self):
        operation = self.finish(stepped((1.0, -0.5), (1.0, -1.5)))
        (path,) = self.run_(operation, self.face(-1.0))
        self.assertAlmostEqual(path.end.z, -1.5 * IN, places=6)
        self.assertLess(path.start.z, -0.5 * IN + 2 * NOSE + 1.1)  # and not from the front of the part
        (path,) = self.run_(operation, self.face(-0.25))
        self.assertAlmostEqual(path.end.z, -0.5 * IN, places=6)
        (path,) = self.run_(operation, self.face(-0.25), self.face(-1.0))
        self.assertEqual(len(path), 2)

    def test_faces_that_go_half_way_round(self):
        half = Part.makeCylinder(0.5 * IN, IN, FreeCAD.Vector(0, 0, -IN), FreeCAD.Vector(0, 0, 1), 180)
        other = half.copy()
        other.rotate(FreeCAD.Vector(), FreeCAD.Vector(0, 0, 1), 180)
        operation = self.finish(half.fuse(other))
        sides = [f"Face{n}" for n, face in enumerate(self.job.Model.Group[0].Shape.Faces, 1)
                 if isinstance(face.Surface, Part.Cylinder)]
        self.assertEqual(len(sides), 2)
        for side in sides:
            (path,) = self.run_(operation, side)
            self.assertAlmostEqual(path.end.x, 0.5 * IN, places=6)

    def test_the_spline_faces_of_dressups(self):
        operation = self.finish("cone_dressups")
        shape = self.job.Model.Group[0].Shape
        ends = [face.BoundBox.ZMin for face in shape.Faces]
        front = next(n for n, face in enumerate(shape.Faces) if face.BoundBox.ZMin > -1e-3)
        names = [f"Face{n + 1}" for n, face in enumerate(shape.Faces)
                 if n != front and not (isinstance(face.Surface, Part.Plane) and face.BoundBox.ZMax < min(ends) + 1e-3)]
        (path,) = self.run_(operation, *names)
        whole = Contour.from_data(json.loads(self.whole(operation))["cuts"][0]["path"])
        self.assertEqual(len(path), len(whole))  # the way in is two lines there, and the lead-in and face two here
        for got, want in zip(path.segments[2:], whole.segments[2:], strict=True):
            self.assertLess(distance(got.end, want.end), 1e-4)

    def whole(self, operation):
        self.run_(operation)
        return operation.FinishProgram

    def test_the_way_in_clears_what_roughing_leaves(self):
        operation = self.finish("thread_shoulder")
        shoulder = self.face(-0.75)
        (before,) = self.run_(operation, shoulder)
        rough = PathTurnRough.Create("TurnRough", parentJob=self.job)
        rough.ToolController = self.tool
        rough.StockToLeave = 0.5
        self.job.Operations.Group = [rough, operation]
        rough.Proxy.execute(rough)  # put first, it roughs the bar, not what the finishing cut left of it
        (after,) = self.run_(operation, shoulder)
        # Unroughed, the way in starts over the whole bar; roughed, over what roughing left, and no lower.
        self.assertLess(after.start.x, before.start.x)
        self.assertGreater(after.start.x - NOSE, 0.5 * IN + 0.5 + 0.9)

    def test_a_face_of_the_other_side_names_the_mode(self):
        operation = self.finish("bushing_bore")
        bore, outside = self.face(-0.195, 1.0), self.face(-0.625, 1.5)
        self.assertIn("Set Mode to Internal", self.refused(operation, bore))
        self.assertIn("Set Mode to Internal", operation.Proxy.face_summary(operation))
        operation = self.finish("bushing_bore", bit="ccmt_sclcr_bar", mode="Internal")
        self.assertIn("Set Mode to External", self.refused(operation, outside))

    def test_the_back_of_the_part_is_refused(self):
        operation = self.finish("c2_profile")
        self.assertIn("from the front", self.refused(operation, "Face3", self.face(-1.2)))

    def test_only_turned_faces_are_taken(self):
        operation = self.finish("cross_hole")
        shape = self.job.Model.Group[0].Shape
        hole = next(f"Face{n}" for n, face in enumerate(shape.Faces, 1)
                    if isinstance(face.Surface, Part.Cylinder) and abs(face.Surface.Axis.z) < 0.5)
        for name in (hole, "Edge1", "Vertex1"):
            self.select(operation, name)
            self.assertFalse(operation.Base, name)

    def test_faces_of_a_bore(self):
        operation = self.finish("bushing_bore", bit="ccmt_sclcr_bar", mode="Internal")
        part = bushing_inside()
        wide, floor, narrow = self.face(-0.195, 1.0), self.face(-0.4), self.face(-0.825, 0.75)
        nose = 0.4
        for chosen in ((wide,), (floor,), (narrow,), (wide, narrow), (floor, narrow)):
            with self.subTest(faces=chosen):
                cuts = self.run_(operation, *chosen)
                text = self.post(operation)
                self.assertEqual((text.count("G42 G01"), text.count("G40 G00")), (1, 1))
                self.assertEqual({e.offset for e in events(text) if e.kind in ("TURN", "ARC")}, {"RIGHT"})
                for cut in cuts:
                    path = offset(cut, nose, left=False)
                    self.assertGreater(min(gap(point, part) for point in samples(path, 30)), nose - 1e-4)
                stored = json.loads(operation.FinishProgram)["cuts"]
                for one in stored:  # in and out by the mouth
                    self.assertGreater(one["approach"][-1][1], 0)
                    self.assertGreater(one["retract"][-1][1], 0)
                for start, end in self.rapids(operation):
                    line = samples(Contour([type(cuts[0][0])(start, end)])) if start != end else [start]
                    self.assertGreater(min(gap(point, part) for point in line), nose - 1e-4)

    def test_the_faces_follow_the_model(self):
        document = self.finish("thread_shoulder").Document
        operation = document.getObject("TurnFinish")
        (path,) = self.run_(operation, self.face(-0.375), self.face(-0.75))
        sketch = document.getObject("Profile")
        for geometry in range(sketch.GeometryCount):
            for end in (1, 2):
                point = sketch.getPoint(geometry, end)
                if abs(point.y + 0.75 * IN) < 1e-6:
                    sketch.moveGeometry(geometry, end, FreeCAD.Vector(point.x, -0.6 * IN, 0))
        document.recompute()
        operation.Proxy.execute(operation)
        (moved,) = (Contour.from_data(cut["path"]) for cut in json.loads(operation.FinishProgram)["cuts"])
        self.assertAlmostEqual(path.end.z, -0.75 * IN, places=5)
        self.assertAlmostEqual(moved.end.z, -0.6 * IN, places=5)

    def test_the_faces_are_saved_and_an_older_document_gets_a_place_for_them(self):
        operation = self.finish("c2_profile")
        self.run_(operation, "Face3")
        before = operation.FinishProgram
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "faces.FCStd")
            for old in (False, True):
                if old:
                    operation.removeProperty("Base")
                self.document.saveAs(path)
                FreeCAD.closeDocument(self.document.Name)
                self.document = FreeCAD.openDocument(path)
                self.job = self.document.getObject("Job")
                operation = self.document.getObject("TurnFinish")
                operation.Proxy.execute(operation)
                if old:
                    self.assertEqual(len(operation.Base), 0)
                    self.assertEqual(len(json.loads(operation.FinishProgram)["cuts"][0]["path"]), 6)
                else:
                    self.assertEqual(operation.FinishProgram, before)
