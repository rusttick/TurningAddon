# SPDX-License-Identifier: LGPL-2.0-or-later
"""Limits taken from features of the model: exact, from every kind of feature, and accepted by the operations."""

import math
import unittest

import FreeCAD
import Part
from jobs import make_job, open_fixture, set_limit
from shapes import IN

from PathTurnScripts import PathTurnFinish, PathTurnRough
from PathTurnScripts.PathTurnSnap import limit

PARTS = ("c2_profile", "thread_od", "thread_shoulder", "cone_dressups", "bushing_bore", "thread_id", "ball_knob")


def give(feature):
    return tuple(limit(name, feature) for name in ("radialMin", "radialMax", "axialMin", "axialMax"))


class SnapTest(unittest.TestCase):
    def setUp(self):
        self.documents = []

    def tearDown(self):
        for document in self.documents:
            FreeCAD.closeDocument(document.Name)

    def shape(self, name):
        self.documents.append(open_fixture(name))
        return self.documents[-1].getObject("Body").Shape

    def face(self, shape, test):
        (found,) = [face for face in shape.Faces if test(face)]
        return found

    def test_a_diameter_gives_its_radius_and_both_its_ends(self):
        shape = self.shape("thread_od")
        blank = self.face(shape, lambda f: isinstance(f.Surface, Part.Cylinder)
                          and abs(f.Surface.Radius - 0.9905 / 2 * IN) < 1e-6)
        inner, outer, back, front = give(blank)
        self.assertAlmostEqual(inner, 0.9905 / 2 * IN, places=6)
        self.assertEqual(inner, outer)
        self.assertAlmostEqual(back, -1.0 * IN, places=6)
        self.assertAlmostEqual(front, -0.07 * IN, places=6)

    def test_a_shoulder_gives_its_z_and_both_its_diameters(self):
        shape = self.shape("thread_shoulder")
        shoulder = self.face(shape, lambda f: isinstance(f.Surface, Part.Plane) and abs(
            f.CenterOfMass.z + 0.75 * IN) < 1e-6)
        for got, wanted in zip(give(shoulder), (0.5, 0.65, -0.75, -0.75), strict=True):
            self.assertAlmostEqual(got, wanted * IN, places=6)

    def test_the_face_of_a_solid_end_reaches_the_centre(self):
        front = self.face(self.shape("c2_profile"), lambda f: isinstance(f.Surface, Part.Plane) and abs(
            f.CenterOfMass.z) < 1e-6)
        self.assertEqual(limit("radialMin", front), 0.0)
        self.assertAlmostEqual(limit("radialMax", front), 0.3 * IN, places=6)

    def test_every_feature_of_every_part_gives_its_true_limits(self):
        # Against points spread over the feature: none lies outside, and the limits are no wider than they need be.
        for name in PARTS:
            shape = self.shape(name)
            for kind in ("Faces", "Edges", "Vertexes"):
                for index, feature in enumerate(getattr(shape, kind), 1):
                    with self.subTest(part=name, feature=f"{kind}{index}"):
                        inner, outer, back, front = give(feature)
                        self.assertNotIn(None, (inner, outer), "a turned part has only round features")
                        points = feature.tessellate(0.02)[0] if kind == "Faces" else (
                            [feature.Point] if kind == "Vertexes" else
                            feature.discretize(400) if feature.Length > 1e-6 else [v.Point for v in feature.Vertexes])
                        radii, depths = [math.hypot(p.x, p.y) for p in points], [p.z for p in points]
                        solid_end = kind == "Faces" and isinstance(feature.Surface, Part.Plane) and inner == 0.0
                        self.assertAlmostEqual(outer, max(radii), delta=0.03)
                        if not solid_end:
                            self.assertAlmostEqual(inner, min(radii), delta=0.03)
                        self.assertAlmostEqual(back, min(depths), delta=0.03)
                        self.assertAlmostEqual(front, max(depths), delta=0.03)

    def test_a_feature_that_is_not_round_gives_its_depth_only(self):
        hole = self.face(self.shape("cross_hole"), lambda f: isinstance(f.Surface, Part.Cylinder)
                         and abs(f.Surface.Axis.z) < 0.5)
        inner, outer, back, front = give(hole)
        self.assertEqual((inner, outer), (None, None))
        self.assertAlmostEqual(front - back, 0.2 * IN, delta=1e-4)

    def test_operations_end_exactly_at_what_was_selected(self):
        document = open_fixture("thread_shoulder")
        self.documents.append(document)
        job, controller = make_job(document)
        shape = job.Model.Group[0].Shape
        thread = self.face(shape, lambda f: isinstance(f.Surface, Part.Cylinder) and abs(f.Surface.Radius - 0.5 * IN) < 1e-6)
        for module, program in ((PathTurnFinish, "FinishProgram"), (PathTurnRough, "CutProgram")):
            operation = module.Create("Op", parentJob=job)
            operation.ToolController = controller
            set_limit(operation, "FinalDepth", limit("axialMin", thread))
            operation.Proxy.execute(operation)
            self.assertTrue(getattr(operation, program))
            self.assertAlmostEqual(operation.FinalDepth.Value, -0.75 * IN, places=6)
