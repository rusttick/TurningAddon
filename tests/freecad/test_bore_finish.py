# SPDX-License-Identifier: LGPL-2.0-or-later
"""The Finish operation in Internal mode: bores, with a boring bar."""

import json
import math
import unittest

import FreeCAD
import Part
from jobs import MACHINE, add_tool, golden, make_job, open_fixture, set_limit, shipped_machine
from Path.Post.Processor import PostProcessorFactory
from shapes import IN, P, bushing_inside, gap

from PathTurnScripts import PathTurnFinish
from PathTurnScripts.PathTurnBore import BACK_OFF, ensure_smallest_bore
from protolathe.contour import Contour, Line, Point, distance
from protolathe.converter import events

NOSE = 0.4  # mm, the bundled boring bar's insert


def sleeve(*bores, length, radius=1.0):
    """A bar, in inches, bored out: the radius, front Z and back Z of each bore."""
    solid = Part.makeCylinder(radius * IN, length * IN, FreeCAD.Vector(0, 0, -length * IN))
    for bore, front, back in bores:
        solid = solid.cut(Part.makeCylinder(bore * IN, (front - back) * IN, FreeCAD.Vector(0, 0, back * IN)))
    return solid


class BoreFinishTest(unittest.TestCase):
    def setUp(self):
        self.document = None

    def tearDown(self):
        if self.document:
            FreeCAD.closeDocument(self.document.Name)

    def finish(self, part="bushing_bore", smallest_bore=0.5 * IN, **tool):
        """An internal Finish on a fixture or a given solid, not yet computed."""
        model = None
        if isinstance(part, str):
            self.document = open_fixture(part)
        else:
            self.document = FreeCAD.newDocument("Bore")
            model = self.document.addObject("Part::Feature", "Part")
            model.Shape = part
        self.job, _turning = make_job(self.document, model)
        controller = add_tool(self.job, bit="ccmt_sclcr_bar", number=15, **tool)
        ensure_smallest_bore(controller)
        controller.TurnSmallestBore = smallest_bore
        operation = PathTurnFinish.Create("TurnFinish", parentJob=self.job)
        operation.ToolController = controller
        operation.Mode = "Internal"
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

    def post(self, operation, **settings):
        self.job.Machine = MACHINE
        operation.ToolController.HorizFeed = "127 mm/min"  # 5 in/min
        processor = PostProcessorFactory.get_post_processor(self.job, "prototrak")
        processor._machine = shipped_machine()
        processor._machine.postprocessor_properties.update(settings)
        ((_name, text),) = processor.export2()
        return text

    def test_the_bushing_is_bored_from_its_mouth_to_the_back(self):
        program = self.run_operation(self.finish())
        path, inside = Contour.from_data(program["path"]), bushing_inside()
        self.assertEqual((program["side"], len(path)), ("right", len(inside) + 1))
        self.assertIsInstance(path[0], Line)  # in along Z, then the mouth's chamfer carried on in front of the part
        self.assertAlmostEqual(path[0].start.x, path[0].end.x, places=6)
        self.assertGreater(path[0].end.z, 0)
        self.assertGreater(path[0].end.x, 0.52 * IN)
        self.assertLess(math.dist(path[1].heading(), inside[0].heading()), 1e-6)
        for number, (got, want) in enumerate(zip(path.segments[1:], inside, strict=True)):
            self.assertIs(type(got), type(want))
            if number:
                self.assertLess(distance(got.start, want.start), 1e-6)
            self.assertLess(distance(got.end, want.end), 1e-6)

    def test_the_display_path_is_the_nose_centre_inside_the_bore(self):
        operation = self.finish()
        cut = Contour.from_data(self.run_operation(operation)["path"])
        commands = operation.Path.Commands
        feeds = [Point(c.Parameters["X"], c.Parameters["Z"]) for c in commands if c.Name == "G1"]
        for point in feeds:
            self.assertAlmostEqual(gap(point, cut), NOSE, delta=1e-6)
        self.assertAlmostEqual(feeds[-1].x, 0.375 * IN - NOSE, places=6)

    def test_in_and_out_along_the_axis(self):
        operation = self.finish()
        self.run_operation(operation)
        rapids = [Point(c.Parameters["X"], c.Parameters["Z"]) for c in operation.Path.Commands if c.Name == "G0"]
        _clear, across, into, off, out, aside = rapids
        self.assertEqual(across.x, into.x)
        self.assertLess(distance(off, Point(0.375 * IN - NOSE - BACK_OFF, -1.25 * IN)), 1e-6)  # off the wall
        self.assertAlmostEqual(out.x, off.x)  # out of the bore
        self.assertGreater(out.z, 0)
        self.assertEqual(aside.z, out.z)  # and only then aside
        self.assertGreater(aside.x, 0.75 * IN)

    def test_the_simulator_and_the_stock_guide_take_the_path(self):
        from PathTurnScripts.PathTurnStockPreview import feeds
        from PathTurnSimulation.dexel.motion import sample_turning_path
        from PathTurnSimulation.PathSim import isTurningOperation

        operation = self.finish()
        self.run_operation(operation)
        commands = operation.Path.Commands
        self.assertTrue(isTurningOperation(operation))
        self.assertGreater(len(sample_turning_path(((c.Name, c.Parameters) for c in commands), 0.5)[0]), 50)
        self.assertEqual(len(feeds(commands, 1)), len([c for c in commands if c.Name == "G1"]))

    def test_a_blind_bore_to_its_centre(self):
        program = self.run_operation(self.finish(sleeve((0.6, 0, -0.8), length=1.5)))
        self.assertLess(distance(Contour.from_data(program["path"]).end, P(0, -0.8)), 1e-6)
        off, out, _aside = program["retract"]
        self.assertLess(distance(Point(*off), Point(0, -0.8 * IN + NOSE + BACK_OFF)), 1e-6)  # straight up off the floor
        self.assertAlmostEqual(out[0], 0, places=6)

    def test_a_square_relief_is_refused_and_the_bore_before_it_is_cut(self):
        operation = self.finish(sleeve((0.5, 0, -1.5), (0.6, -0.8, -1.0), length=1.5))
        self.assertIn("cannot reach the bore", self.refused(operation))
        set_limit(operation, "FinalDepth", -0.8 * IN)
        path = Contour.from_data(self.run_operation(operation)["path"])
        self.assertLess(distance(path.end, P(0.5, -0.8)), 1e-6)

    def test_an_outside_tool_is_refused(self):
        self.assertIn("cannot reach the bore", self.refused(self.finish(Rotation=45)))

    def test_an_insert_wider_than_the_bore_is_refused(self):
        self.assertIn("the tool needs", self.refused(
            self.finish(sleeve((0.125, 0, -1.0), length=1.0), smallest_bore=0)))

    def test_the_bar_needs_its_smallest_bore_and_room_to_back_off(self):
        operation = self.finish(smallest_bore=0.75 * IN)  # the bore itself: nothing left to back off in
        self.assertIn("bar does not fit", self.refused(operation))
        operation.ToolController.TurnSmallestBore = 0.75 * IN - BACK_OFF - 0.05
        self.run_operation(operation)

    def test_a_floor_cut_to_the_centre_needs_a_narrower_bar(self):
        operation = self.finish(sleeve((0.6, 0, -0.8), length=1.5), smallest_bore=0.8 * IN)
        self.assertIn("bar does not fit", self.refused(operation))  # a bore of 1.2, but 0.6 behind the tip
        set_limit(operation, "MinDiameter", 0.8 * IN)
        self.run_operation(operation)

    def test_a_part_with_no_bore_is_refused(self):
        self.assertIn("no bore", self.refused(self.finish("c2_profile")))

    def test_an_operation_is_external_unless_asked(self):
        self.document = open_fixture("c2_profile")
        job, controller = make_job(self.document)
        operation = PathTurnFinish.Create("TurnFinish", parentJob=job)
        operation.ToolController = controller
        self.assertEqual(operation.Mode, "External")
        self.assertFalse(hasattr(operation, "Direction"))
        self.assertEqual(self.run_operation(operation)["side"], "left")

    def test_the_posted_bore(self):
        operation = self.finish()
        self.run_operation(operation)
        text = self.post(operation)
        self.assertEqual(text, golden("bushing_bore.CAM", text))
        self.assertIn("(T15 NOSE R0.0157 G42 ID)\r\n(T15 BAR FOR BORES FROM 0.5000)\r\n", text)
        cuts = [event for event in events(text) if event.kind in ("TURN", "ARC")]
        self.assertEqual({event.offset for event in cuts}, {"RIGHT"})
        self.assertEqual(cuts[-1].end, (0.75, -1.25))
        # With the radius check on: a bar's tip is one nose radius farther out than the centre, so the centre stops
        # that much nearer the axis.
        check = next(event for event in events(self.post(operation, radius_check=True)) if event.kind == "TURN")
        self.assertEqual((check.offset, check.end), ("CENTER", (3.9685, 1.5157)))

    def test_an_unchecked_bar_is_named_in_the_header(self):
        operation = self.finish(smallest_bore=0)
        self.run_operation(operation)
        self.assertIn("(T15 BAR NOT CHECKED AGAINST THE BORE)", self.post(operation))
