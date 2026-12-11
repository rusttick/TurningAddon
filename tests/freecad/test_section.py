# SPDX-License-Identifier: LGPL-2.0-or-later
"""The section adapter against the example parts in tests/fixtures."""

import itertools
import math
import os
import unittest

import FreeCAD
from shapes import HERE as CORE_TESTS
from shapes import IN, P, c2_part, c2_path, quarter

from PathTurnScripts.PathTurnSection import SectionError, turned_profile
from protolathe.cam import Feed, FinishProgram, Spindle, finishing
from protolathe.contour import Arc, Contour, Line, distance

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "fixtures")
CLOSE = 1e-6  # mm


def lines(*points):
    return [Line(a, b) for a, b in itertools.pairwise(points)]


class SectionTest(unittest.TestCase):
    def setUp(self):
        self.documents = {}

    def tearDown(self):
        for document in self.documents.values():
            FreeCAD.closeDocument(document.Name)

    def body(self, name):
        if name not in self.documents:
            self.documents[name] = FreeCAD.openDocument(os.path.join(FIXTURES, name + ".FCStd"))
        return self.documents[name], self.documents[name].getObject("Body")

    def profile(self, name):
        document, body = self.body(name)
        return turned_profile(body.Shape, document)

    def assertContour(self, contour, expected, close=CLOSE):
        expected = Contour(expected)
        self.assertEqual([type(s).__name__ for s in contour], [type(s).__name__ for s in expected])
        for index, (got, want) in enumerate(zip(contour, expected)):
            self.assertLess(distance(got.start, want.start), close, f"segment {index + 1} start")
            self.assertLess(distance(got.end, want.end), close, f"segment {index + 1} end")
            if isinstance(want, Arc):
                self.assertLess(distance(got.middle, want.middle), close, f"segment {index + 1} middle")
                self.assertEqual(got.clockwise, want.clockwise, f"segment {index + 1} direction")

    def test_c2_profile(self):
        profile = self.profile("c2_profile")
        self.assertContour(profile.outside, c2_part())
        self.assertIsNone(profile.inside)

    def test_c2_solid_to_the_golden_finishing_file(self):
        # The whole route: solid, section, contour, program. Same bytes as the desk-test golden.
        outside = self.profile("c2_profile").outside
        program = FinishProgram(
            title="C2 PROFILE - OD FINISH", tool=10, compensation="G41",
            spindle=Spindle(constant_surface_speed=True, speed=400), feed=Feed(per_rev=True, rate=0.005),
            path=Contour([c2_path()[0], *outside]), retract=P(0.9, 0.1),
            notes=("T10 R0.0313 G41 OD", "ABS 0: X ON CENTRE, Z ON THE FRONT FACE"))
        with open(os.path.join(CORE_TESTS, "golden", "c2_finish.CAM"), "rb") as golden:
            self.assertEqual(finishing(program).encode("ascii"), golden.read())

    def test_fillets_and_chamfers_on_cones_are_single_arcs_and_lines(self):
        outside = self.profile("cone_dressups").outside
        kinds = "".join("A" if isinstance(s, Arc) else "L" for s in outside)
        # face, chamfer, cone, R.06, X1.0, R.05, shoulder, chamfer, X1.5, R.05, cone, chamfer, X1.8
        self.assertEqual(kinds, "LLLALALLLALLL")
        arcs = [s for s in outside if isinstance(s, Arc)]
        for arc, radius, clockwise in zip(arcs, (0.06, 0.05, 0.05), (True, False, False)):
            self.assertAlmostEqual(arc.radius, radius * IN, delta=1e-4)
            self.assertEqual(arc.clockwise, clockwise)
        self.assertLess(distance(outside.start, P(0, 0)), CLOSE)
        self.assertLess(distance(outside.end, P(0.9, -2.3)), CLOSE)
        self.assertLess(distance(outside[7].start, P(0.72, -1.0)), 1e-4)  # the shoulder chamfer
        self.assertLess(distance(outside[7].end, P(0.75, -1.03)), 1e-4)
        for index, segment in enumerate(outside):  # every fillet is tangent to its neighbours
            if isinstance(segment, Arc):
                for line, corner in ((outside[index - 1], segment.start), (outside[index + 1], segment.end)):
                    along = (line.end.x - line.start.x, line.end.z - line.start.z)
                    radial = (corner.x - segment.centre.x, corner.z - segment.centre.z)
                    cosine = (along[0] * radial[0] + along[1] * radial[1]) / (line.length * segment.radius)
                    self.assertLess(abs(cosine), 1e-5)
        self.assertIsNone(self.profile("cone_dressups").inside)

    def test_bushing_has_an_outside_and_an_inside(self):
        profile = self.profile("bushing_bore")
        self.assertContour(profile.outside, lines(
            P(0.52, 0), P(0.72, 0), P(0.75, -0.03), P(0.75, -1.22), P(0.72, -1.25)))
        self.assertContour(profile.inside, [
            *lines(P(0.52, 0), P(0.5, -0.02), P(0.5, -0.37)),
            quarter(P(0.5, -0.37), P(0.47, -0.4), P(0.47, -0.37)),
            *lines(P(0.47, -0.4), P(0.375, -0.4), P(0.375, -1.25))])

    def test_thread_blank_and_relief(self):
        major = 0.9905 / 2
        profile = self.profile("thread_od")
        self.assertContour(profile.outside, [
            *lines(P(0, 0), P(major - 0.07, 0), P(major, -0.07), P(major, -1.0),
                   P(0.41, -1.0 - (major - 0.41)), P(0.41, -1.17)),
            quarter(P(0.41, -1.17), P(0.44, -1.2), P(0.44, -1.17)),
            *lines(P(0.44, -1.2), P(0.75, -1.2), P(0.75, -1.8))])
        self.assertIsNone(profile.inside)

    def test_partdesign_hole_gives_the_tap_drill_bore(self):
        bore = 22.25 / 2 / IN
        profile = self.profile("thread_id")
        self.assertContour(profile.outside, lines(P(bore, 0), P(0.97, 0), P(1.0, -0.03), P(1.0, -0.97), P(0.97, -1.0)))
        self.assertContour(profile.inside, lines(P(bore, 0), P(bore, -1.0)))

    def test_ball_knob(self):
        back = -0.5 - math.sqrt(0.5 ** 2 - 0.2 ** 2)
        outside = self.profile("ball_knob").outside
        self.assertContour(outside, [
            Arc.through(P(0, 0), P(0.5, -0.5), P(0.2, back)),
            Line(P(0.2, back), P(0.2, -1.4)),
            quarter(P(0.2, -1.4), P(0.3, -1.5), P(0.3, -1.4)),
            *lines(P(0.3, -1.5), P(0.6, -1.5), P(0.6, -1.9))])
        self.assertTrue(outside[0].clockwise)
        self.assertAlmostEqual(math.degrees(outside[0].sweep), 156.42, places=2)

    def test_tight_fillet_sections_like_any_other(self):
        self.assertContour(self.profile("tight_fillet").outside, [
            *lines(P(0, 0), P(0.4, 0), P(0.4, -0.5)),
            quarter(P(0.4, -0.5), P(0.41, -0.51), P(0.41, -0.5)),
            *lines(P(0.41, -0.51), P(0.6, -0.51), P(0.6, -1.0))])

    def test_a_real_spline_is_refused(self):
        with self.assertRaises(SectionError) as refused:
            self.profile("spline_profile")
        self.assertIn("not a line or an arc", str(refused.exception))

    def test_a_cross_hole_is_refused_by_name(self):
        with self.assertRaises(SectionError) as refused:
            self.profile("cross_hole")
        self.assertIn("Pocket", str(refused.exception))
        self.assertIn("SubShapeBinder", str(refused.exception))

    def test_the_turned_stage_of_the_cross_hole_part(self):
        document, _ = self.body("cross_hole")
        binder = document.addObject("PartDesign::SubShapeBinder", "TurnedStage")
        binder.Support = [(document.getObject("Revolution"), ("",))]
        document.recompute()
        profile = turned_profile(binder.Shape, document)
        self.assertContour(profile.outside, lines(P(0, 0), P(0.4, 0), P(0.4, -0.5), P(0.6, -0.5), P(0.6, -1.2)))
        self.assertIsNone(profile.inside)

    def test_the_section_does_not_depend_on_how_the_solid_is_turned_about_z(self):
        # FreeCAD's B-spline fillets are exact only at their seam; elsewhere they are within
        # a few hundred-thousandths of a mm of the true arc.
        for name in ("c2_profile", "cone_dressups", "bushing_bore"):
            document, body = self.body(name)
            straight = turned_profile(body.Shape, document)
            turned = body.Shape.copy()
            turned.rotate(FreeCAD.Vector(), FreeCAD.Vector(0, 0, 1), 33.0)
            again = turned_profile(turned)
            self.assertContour(again.outside, straight.outside.segments, close=1e-4)
            if straight.inside:
                self.assertContour(again.inside, straight.inside.segments, close=1e-4)

    def test_not_one_solid(self):
        import Part
        two = Part.makeCompound([Part.makeCylinder(5, 10), Part.makeCylinder(5, 10, FreeCAD.Vector(0, 0, 20))])
        with self.assertRaises(SectionError):
            turned_profile(two)
        with self.assertRaises(SectionError):
            turned_profile(Part.makeBox(10, 10, 10))
