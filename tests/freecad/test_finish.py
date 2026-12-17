# SPDX-License-Identifier: LGPL-2.0-or-later
"""The Finish operation against the example parts in tests/fixtures."""

import json
import unittest

import FreeCAD
from jobs import add_tool, make_job, open_fixture, set_limit
from shapes import IN, P, c2_part, gap, thread_od_part

from PathTurnScripts import PathTurnFinish
from protolathe.contour import Contour, Line, Point, distance

NOSE = 0.4  # mm, the library ISO C insert


class FinishTest(unittest.TestCase):
    def setUp(self):
        self.document = None

    def tearDown(self):
        if self.document:
            FreeCAD.closeDocument(self.document.Name)

    def finish(self, fixture, model=None, **tool):
        """A Finish operation on a fixture, not yet computed."""
        self.document = open_fixture(fixture)
        job, controller = make_job(self.document, model(self.document) if model else None)
        for name, value in tool.items():
            setattr(controller.Tool, name, value)
        self.document.recompute()
        operation = PathTurnFinish.Create("TurnFinish", parentJob=job)
        operation.ToolController = controller
        return operation

    def run_operation(self, operation):
        """What is stored, with its one cut's own entries beside the rest."""
        operation.Proxy.execute(operation)
        stored = json.loads(operation.FinishProgram)
        (cut,) = stored["cuts"]
        return {**stored, **cut}

    def refused(self, operation):
        with self.assertRaises(RuntimeError) as refusal:
            operation.Proxy.execute(operation)
        self.assertEqual(operation.FinishProgram, "")  # nothing left to post
        self.assertFalse([c for c in operation.Path.Commands if c.Name in ("G0", "G1")])
        return str(refusal.exception)

    def test_c2_program_is_the_part_geometry(self):
        operation = self.finish("c2_profile")
        program = self.run_operation(operation)
        path = Contour.from_data(program["path"])
        # In along Z from in front of the stock, so far past centre that the nose meets the face 1 mm before it.
        past, face = -1.0 - NOSE, c2_part()[0]
        expected = [Line(Point(past, 1.0 + NOSE + 1.0), Point(past, 0)), Line(Point(past, 0), face.end), *c2_part().segments[1:]]
        self.assertEqual(len(path), len(expected))
        for got, want in zip(path, expected, strict=True):
            self.assertIs(type(got), type(want))
            self.assertLess(distance(got.start, want.start), 1e-6)
            self.assertLess(distance(got.end, want.end), 1e-6)
        self.assertEqual([s.clockwise for s in path if hasattr(s, "clockwise")], [True, False])
        self.assertEqual(program["side"], "left")
        self.assertAlmostEqual(program["nose_radius"], NOSE, places=6)

    def test_c2_display_path_is_the_nose_centre(self):
        operation = self.finish("c2_profile")
        program = self.run_operation(operation)
        cut = Contour.from_data(program["path"])
        commands = operation.Path.Commands
        self.assertEqual({c.Name for c in commands if c.Name.startswith("G")}, {"G18", "G0", "G1"})
        feeds = [Point(c.Parameters["X"], c.Parameters["Z"]) for c in commands if c.Name == "G1"]
        for point in feeds:  # every feed position is one nose radius from the contour
            self.assertAlmostEqual(gap(point, cut), NOSE, delta=1e-6)
        rapids = [Point(c.Parameters["X"], c.Parameters["Z"]) for c in commands if c.Name == "G0"]
        self.assertLess(distance(rapids[2], Point(-1.0, 1.0 + NOSE + 1.0)), 1e-6)  # in front of the stock, past centre
        self.assertEqual((rapids[0].x, rapids[0].z), tuple(program["approach"][0]))
        self.assertEqual(rapids[1].z, rapids[0].z)  # across at the safe Z
        self.assertEqual(rapids[-2].z, feeds[-1].z)  # straight out in X at the end
        self.assertGreater(rapids[-2].x, 0.7 * IN + NOSE)
        self.assertLess(len(commands), 60)

    def test_the_simulator_and_the_stock_guide_take_the_path(self):
        # Both accept straight moves only, which is why the displayed arcs are chorded.
        from PathTurnScripts.PathTurnStockPreview import feeds
        from PathTurnSimulation.dexel.motion import sample_turning_path
        from PathTurnSimulation.PathSim import isTurningOperation

        operation = self.finish("c2_profile")
        self.run_operation(operation)
        commands = operation.Path.Commands
        self.assertTrue(isTurningOperation(operation))
        samples, _ = sample_turning_path(((c.Name, c.Parameters) for c in commands), 0.5)
        self.assertGreater(len(samples), 50)
        self.assertEqual(len(feeds(commands, 1)), len([c for c in commands if c.Name == "G1"]))

    def test_final_depth_shortens_the_cut(self):
        operation = self.finish("c2_profile")
        set_limit(operation, "FinalDepth", -1.0 * IN)
        program = self.run_operation(operation)
        self.assertLess(distance(Contour.from_data(program["path"]).end, P(0.7, -1.0)), 1e-6)

    def test_lead_out(self):
        operation = self.finish("c2_profile")
        set_limit(operation, "FinalDepth", -1.0 * IN)
        operation.LeadIn = 2.0
        operation.LeadOut = 0.5
        path = Contour.from_data(self.run_operation(operation)["path"])
        self.assertLess(distance(path[0].end, Point(-2.0 - NOSE, 0.0)), 1e-6)
        self.assertLess(distance(path.end, Point(0.7 * IN, -1.0 * IN - 0.5)), 1e-6)

    def test_a_tool_pointing_the_wrong_way_is_refused(self):
        # The library default: the insert's body toward the chuck.
        message = self.refused(self.finish("c2_profile", Rotation=135))
        self.assertIn("cannot reach", message)

    def test_the_tool_must_be_positioned_by_its_nose_centre(self):
        message = self.refused(self.finish("c2_profile", Compensation="Tip Tangent"))
        self.assertIn("Tip centre", message)

    def test_an_inside_radius_smaller_than_the_nose_is_refused(self):
        message = self.refused(self.finish("tight_fillet"))  # R0.010 in against a 0.4 mm nose
        self.assertIn("inside radius", message)

    def test_thread_blank_up_to_the_relief(self):
        operation = self.finish("thread_od")
        message = self.refused(operation)  # an 80 degree insert cannot follow the relief down
        self.assertIn("cannot reach", message)
        set_limit(operation, "FinalDepth", -1.0 * IN)
        path = Contour.from_data(self.run_operation(operation)["path"])
        self.assertEqual(len(path), 4)  # lead-in, face, chamfer, thread blank
        self.assertLess(distance(path.end, thread_od_part()[2].end), 1e-6)
        self.assertAlmostEqual(2 * path.end.x / IN, 0.9905, places=6)

    def test_ball_up_to_its_equator(self):
        operation = self.finish("ball_knob")
        self.assertIn("cannot reach", self.refused(operation))
        set_limit(operation, "FinalDepth", -0.5 * IN)
        path = Contour.from_data(self.run_operation(operation)["path"])
        self.assertLess(distance(path.end, P(0.5, -0.5)), 1e-6)

    def test_bushing_outside_up_to_the_back_chamfer(self):
        operation = self.finish("bushing_bore")
        self.assertIn("cannot reach", self.refused(operation))  # the chamfer at the back faces the chuck
        set_limit(operation, "FinalDepth", -1.22 * IN)
        path = Contour.from_data(self.run_operation(operation)["path"])
        self.assertLess(distance(path[1].start, Point(0.52 * IN - 1.0 - NOSE, 0)), 1e-6)  # in front of the bore's mouth
        self.assertLess(distance(path.end, P(0.75, -1.22)), 1e-6)
        self.assertEqual(len(path), 4)  # the way in, face, front chamfer, OD

    def test_a_milled_part_is_refused_by_feature(self):
        self.assertIn("Pocket", self.refused(self.finish("cross_hole")))

    def test_the_turned_stage_of_a_milled_part(self):
        def stage(document):
            binder = document.addObject("PartDesign::SubShapeBinder", "TurnedStage")
            binder.Support = [(document.getObject("Revolution"), ("",))]
            document.recompute()
            return binder
        path = Contour.from_data(self.run_operation(self.finish("cross_hole", model=stage))["path"])
        self.assertEqual(len(path), 5)  # lead-in and four lines; no hole
        self.assertLess(distance(path.end, P(0.6, -1.2)), 1e-6)

    def test_a_second_tool_number_is_kept(self):
        operation = self.finish("c2_profile")
        other = add_tool(self.document.getObject("Job"), number=14)
        operation.ToolController = other
        self.run_operation(operation)
        self.assertEqual(operation.ToolController.ToolNumber, 14)
