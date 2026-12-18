# SPDX-License-Identifier: LGPL-2.0-or-later
"""Roughing, facing and grooving: made, checked, and posted as the sizes they cut."""

import itertools
import json
import unittest

import FreeCAD
import Part
from jobs import MACHINE, add_tool, golden, make_job, open_fixture, set_limit, shipped_machine, solid_bar
from Path.Post.Processor import PostProcessorFactory
from shapes import IN, bushing_inside, c2_part, gap, samples, thread_od_part

from PathTurnScripts import PathTurnController, PathTurnFace, PathTurnFinish, PathTurnGroove, PathTurnProfile, PathTurnRough
from PathTurnScripts.PathTurnBore import ensure_smallest_bore
from protolathe.contour import Contour, Line, Point
from protolathe.converter import events
from protolathe.offset import offset

NOSE = 0.4  # mm, the library ISO C insert
ROUNDING = 0.004  # mm: four decimals of an inch, on two ends


def nose_paths(text, nose):
    """Where the centre of the nose goes in each cut of a posted file, worked out as the lathe does it.

    The cuts are the runs of events that join. LEFT and RIGHT put the nose beside what the file says,
    as it cut a diameter, a face and two tapers to size in round 4.
    """
    runs = []
    for event in events(text):
        if event.kind != "TURN" or event.offset == "CENTER":
            runs.append([])
            continue
        if not runs or not runs[-1] or runs[-1][-1].end != event.begin or runs[-1][-1].offset != event.offset:
            runs.append([])
        runs[-1].append(event)

    def point(place):
        return Point(place[0] / 2 * IN, place[1] * IN)

    return [offset(Contour([Line(point(event.begin), point(event.end)) for event in run]), nose,
                   left=run[0].offset == "LEFT") for run in runs if run]


class Posting(unittest.TestCase):
    bar = True  # roughing starts from the bar: see jobs.make_job
    fixture = "c2_profile"

    def setUp(self):
        self.document = open_fixture(self.fixture)
        self.job, self.controller = make_job(self.document, bar=self.bar)
        self.job.Machine = MACHINE
        self.controller.HorizFeed = "254 mm/min"  # 10 in/min

    def tearDown(self):
        FreeCAD.closeDocument(self.document.Name)

    def post(self, operations=None, **settings):
        target = {"job": self.job, "operations": operations} if operations else self.job
        processor = PostProcessorFactory.get_post_processor(target, "prototrak")
        processor._machine = shipped_machine()
        processor._machine.postprocessor_properties.update(settings)
        return processor.export2()

    def make(self, module, controller=None, **settings):
        operation = module.Create(module.__name__.rsplit("PathTurn", 1)[-1], parentJob=self.job)
        operation.ToolController = controller or self.controller
        for name, value in settings.items():
            if name in ("StartDepth", "FinalDepth", "MinDiameter", "MaxDiameter"):
                set_limit(operation, name, value)
            else:
                setattr(operation, name, value)
        return operation

    def run_(self, module, controller=None, **settings):
        operation = self.make(module, controller, **settings)
        operation.Proxy.execute(operation)
        return operation

    def assert_posted_file_leaves(self, text, part, leave, nose=NOSE):
        """The nose, taken where the lathe takes it, leaves that much on the part, and gets that close."""
        paths = nose_paths(text, nose)
        self.assertTrue(paths)
        closest = min(gap(point, part) for path in paths for point in samples(path, 30))
        self.assertAlmostEqual(closest, nose + leave, delta=ROUNDING)

    def assert_path_is_the_posted_one(self, operation, nose=NOSE):
        """The path shown is the nose beside the surfaces that are posted."""
        program = json.loads(operation.CutProgram)
        cuts = [Contour.from_data(cut["path"]) for cut in program["cuts"]]
        posted = [(round(s.end.x, 4), round(s.end.z, 4)) for cut in cuts
                  for s in offset(cut, nose, left=program["side"] == "left")]
        shown = [(round(c.Parameters["X"], 4), round(c.Parameters["Z"], 4)) for c in operation.Path.Commands
                 if c.Name == "G1"]
        self.assertEqual(shown, posted)


class RoughingTest(Posting):
    def test_rough_passes_as_a_program(self):
        operation = self.run_(PathTurnRough)
        ((_, text),) = self.post()
        self.assertEqual(text, golden("c2_rough.CAM", text))
        self.assertIn("(T10 NOSE R0.0157 G41 OD)\r\n", text)
        self.assertIn("(T10 ROUGHING LEAVES 0.0098 ON EVERY SURFACE)\r\n", text)
        self.assert_path_is_the_posted_one(operation)
        self.assert_posted_file_leaves(text, c2_part(), 0.25)
        cuts = [event for event in events(text) if event.kind == "TURN"]
        self.assertTrue(cuts and all(event.offset == "LEFT" and event.tool == 10 for event in cuts))
        # The file reads as the sizes cut: the part's diameters and the allowance.
        turned = {event.end[0] for event in cuts if event.begin[0] == event.end[0]}
        self.assertTrue({1.4197, 1.0197} <= turned, turned)

    def test_the_nose_starts_clear_of_the_stock(self):
        self.run_(PathTurnRough)
        ((_, text),) = self.post()
        front = self.job.Stock.Shape.BoundBox.ZMax
        for path in nose_paths(text, NOSE):
            self.assertGreaterEqual(path.start.z - NOSE, front + 1.0 - ROUNDING)

    def test_the_tip_keeps_to_the_limits(self):
        operation = self.run_(PathTurnRough, FinalDepth=-20.0)
        surfaces = [point for cut in json.loads(operation.CutProgram)["cuts"] for line in cut["path"]
                    for point in (line["start"], line["end"])]
        self.assertAlmostEqual(min(z for _, z in surfaces), -20.0, places=5)
        operation = self.run_(PathTurnRough, MinDiameter=30.0)
        surfaces = [point for cut in json.loads(operation.CutProgram)["cuts"] for line in cut["path"]
                    for point in (line["start"], line["end"])]
        self.assertGreaterEqual(min(x for x, _ in surfaces), 15.0)

    def test_rough_then_finish_in_one_program_or_two(self):
        self.run_(PathTurnRough)
        self.run_(PathTurnFinish)
        ((_, text),) = self.post()
        self.assertEqual((text.count("M06"), text.count("M00\r\n")), (1, 0))  # one tool, one change, no stop
        self.assertEqual(text.count("(T10 NOSE R0.0157 G41 OD)\r\n"), 1)

        self.job.SplitOutput = True
        self.job.OrderOutputBy = "Operation"
        self.assertEqual(len(self.post()), 2)

    def test_the_tool_must_be_positioned_by_its_nose_centre(self):
        self.controller.Tool.Compensation = "Tip Tangent"
        self.document.recompute()
        with self.assertRaises(RuntimeError) as refused:
            self.run_(PathTurnRough)
        self.assertIn("Tip centre", str(refused.exception))

    def test_a_path_is_not_posted_for_a_tool_with_a_nose(self):
        profile = self.run_(PathTurnProfile)  # off the toolbar; an older job may hold one
        with self.assertRaises(ValueError) as refused:
            self.post([profile])
        self.assertIn("Turn Finish", str(refused.exception))

    def test_an_operation_that_was_never_computed_is_not_posted(self):
        for module in (PathTurnRough, PathTurnFace):
            with self.assertRaises(ValueError) as refused:
                self.post([self.make(module)])
            self.assertIn("nothing to post", str(refused.exception))

    def test_a_grooving_tool_is_not_for_roughing_nor_a_turning_tool_for_grooves(self):
        groover = add_tool(self.job, bit="grooving", number=7)
        rough, groove = self.make(PathTurnRough), self.make(PathTurnGroove, groover)
        self.assertFalse(rough.Proxy.isToolSupported(rough, groover.Tool))
        self.assertFalse(groove.Proxy.isToolSupported(groove, self.controller.Tool))
        self.assertTrue(groove.Proxy.isToolSupported(groove, groover.Tool))

    def test_a_nose_larger_than_the_depth_of_cut_is_worth_a_word(self):
        rough = self.make(PathTurnRough)
        self.assertEqual(PathTurnController.advice(self.controller, rough), [])
        rough.PassOffset = 0.2
        (text,) = PathTurnController.advice(self.controller, rough)
        self.assertIn("nose radius", text)

    def test_facing_goes_to_the_centre(self):
        operation = self.run_(PathTurnFace, PassOffset=0.4)
        ((_, text),) = self.post([operation])
        self.assertIn("(T10 NOSE R0.0157 G42 FACE)\r\n", text)
        self.assert_path_is_the_posted_one(operation)
        self.assert_posted_file_leaves(text, c2_part(), 0.0)
        cuts = [event for event in events(text) if event.offset == "RIGHT" and event.kind == "TURN"]
        self.assertEqual([event.end for event in cuts], [(0.0, 0.0262), (0.0, 0.0131), (0.0, 0.0)])

    def test_facing_with_no_stock_in_front(self):
        with self.assertRaises(RuntimeError) as refused:
            self.run_(PathTurnFace, StartDepth=0.0)
        self.assertIn("no stock in front", str(refused.exception))


class ReliefTest(Posting):
    """The thread relief of the stud: X0.82 from Z-1.0 to Z-1.375, between a 45 degree wall and a square one."""

    fixture = "thread_od"

    def groove(self, **settings):
        groover = add_tool(self.job, bit="grooving", number=7)
        groover.HorizFeed = "50.8 mm/min"  # 2 in/min
        operation = self.make(PathTurnGroove, groover, **settings)
        model = self.job.Model.Group[0]
        floor = next(f"Face{n}" for n, face in enumerate(model.Shape.Faces, 1)
                     if abs(getattr(face.Surface, "Radius", 0) - 0.41 * IN) < 1e-3)
        operation.Proxy.addBase(operation, model, floor)
        return operation

    def vnmg(self):
        controller = add_tool(self.job, bit="vnmg_mvjnr", number=11)
        controller.HorizFeed = "254 mm/min"
        return controller

    def test_a_relief_groove_as_a_program(self):
        operation = self.groove()
        operation.Proxy.execute(operation)
        ((_, text),) = self.post([operation])
        self.assertEqual(text, golden("thread_od_relief.CAM", text))
        self.assertIn("(T7 GROOVING G40, TABLE R 0)\r\n", text)
        self.assertIn("CORNER NEAREST THE CHUCK", text)
        cuts = [event for event in events(text) if event.kind == "TURN"]
        self.assertTrue(all(event.offset == "CENTER" and event.tool == 7 for event in cuts))
        self.assertEqual((min(e.end[0] for e in cuts), min(e.end[1] for e in cuts)), (0.82, -1.375))
        for event in cuts:  # the insert's other corner stays off the front wall
            self.assertLessEqual(event.end[1] + 2.0 / IN, -1.0 + (event.end[0] - 0.9905) / 2 + 1e-3)
        rapids = [event for event in events(text) if event.kind == "POSITION"]
        for before, after in itertools.pairwise(rapids):
            if before.end[1] != after.end[1]:  # it moves along Z outside the stock only
                self.assertGreaterEqual(min(before.end[0], after.end[0]), 1.25)

    def test_the_radius_check_reads_the_same_for_every_tool(self):
        rough, groove = self.run_(PathTurnRough), self.groove()
        groove.Proxy.execute(groove)
        ((_, text),) = self.post([rough, groove], radius_check=True)
        self.assertIn("(AT EACH M00 STOP THE DRO MUST READ X3.5000 Z1.5000.", text)
        first, second, _ = text.split("M00\r\n")
        stops = [events(first)[-1].end, events(first + second)[-1].end]
        self.assertEqual(stops, [(3.5315, 1.5157), (3.5, 1.5)])  # the tip is one nose radius inside the centre

    def test_the_relief_is_roughed_if_the_insert_fits(self):
        operation = self.run_(PathTurnRough, self.vnmg())
        self.assertEqual(operation.NotReached, "")
        self.assert_path_is_the_posted_one(operation, 0.8)
        ((_, text),) = self.post([operation])
        self.assert_posted_file_leaves(text, thread_od_part(), 0.25, 0.8)
        self.assertLess(min(event.end[0] for event in events(text) if event.kind == "TURN"), 0.85)

    def test_recesses_can_be_turned_off(self):
        operation = self.run_(PathTurnRough, self.vnmg(), AllowGrooving=False)
        self.assertIn("-25.", operation.NotReached)
        ((_, text),) = self.post([operation])
        self.assertIn("CANNOT REACH Z-1.0", text)

    def test_a_blunt_insert_says_what_it_leaves(self):
        operation = self.run_(PathTurnRough)
        self.assertTrue(operation.NotReached)

    def test_roughing_leaves_a_groove_to_its_own_operation(self):
        self.groove()
        operation = self.run_(PathTurnRough, self.vnmg())
        self.assertEqual(operation.NotReached, "")
        ((_, text),) = self.post([operation])
        self.assertGreater(min(event.end[0] for event in events(text) if event.kind == "TURN"), 0.85)

    def test_a_groove_after_roughing_starts_from_what_that_left(self):
        rough = self.run_(PathTurnRough)
        groove = self.groove()
        groove.Proxy.execute(groove)
        plunges = [x for rapid, x, _ in json.loads(groove.GrooveProgram)["moves"][1:-1] if rapid]
        self.assertAlmostEqual(max(plunges), 0.625 * IN + rough.StockToLeave + 1.0, places=2)  # from the stock as cut

    def test_a_face_that_is_no_groove(self):
        operation = self.groove()
        operation.Base = []
        with self.assertRaises(RuntimeError) as refused:
            operation.Proxy.execute(operation)
        self.assertIn("Groove Face", str(refused.exception))
        model = self.job.Model.Group[0]
        blank = next(f"Face{n}" for n, face in enumerate(model.Shape.Faces, 1)
                     if abs(getattr(face.Surface, "Radius", 0) - 0.9905 / 2 * IN) < 1e-3)
        operation.Proxy.addBase(operation, model, blank)
        with self.assertRaises(RuntimeError) as refused:
            operation.Proxy.execute(operation)
        self.assertIn("wall on both sides", str(refused.exception))


class BoreTest(Posting):
    fixture = "bushing_bore"
    # a solid bar: the hole is drilled by hand, and Radial Min says so

    def bar(self):
        controller = add_tool(self.job, bit="ccmt_sclcr_bar", number=16)
        controller.HorizFeed = "127 mm/min"
        return controller

    def test_a_bore_is_opened_out(self):
        operation = self.make(PathTurnRough, self.bar())
        operation.Mode = "Internal"
        set_limit(operation, "MinDiameter", 0.7 * IN)
        operation.Proxy.execute(operation)
        self.assert_path_is_the_posted_one(operation)
        ((_, text),) = self.post([operation])
        self.assertIn("(T16 NOSE R0.0157 G42 ID)\r\n", text)
        self.assert_posted_file_leaves(text, bushing_inside(), 0.25)

    def test_it_needs_a_hole_to_go_in_through(self):
        operation = self.make(PathTurnRough, self.bar())
        operation.Mode = "Internal"
        with self.assertRaises(RuntimeError) as refused:
            operation.Proxy.execute(operation)
        self.assertIn("already there", str(refused.exception))


class BoreGrooveTest(unittest.TestCase):
    """A groove X1.2 from Z-0.6 to Z-0.85 in an X1.0 bore, 1.5 long and through."""

    def setUp(self):
        self.document = FreeCAD.newDocument("Bore")
        model = self.document.addObject("Part::Feature", "Part")
        groove = Part.makeCylinder(0.6 * IN, 0.25 * IN, FreeCAD.Vector(0, 0, -0.85 * IN))
        model.Shape = self.sleeve().cut(groove)
        self.job, _ = make_job(self.document, model)
        self.job.Machine = MACHINE
        self.tool = add_tool(self.job, bit="grooving", number=8, Mode="Internal", Length=6)
        self.tool.HorizFeed = "50.8 mm/min"

    def tearDown(self):
        FreeCAD.closeDocument(self.document.Name)

    @staticmethod
    def sleeve(radius=0.5, length=1.5):
        bar = Part.makeCylinder(1.0 * IN, length * IN, FreeCAD.Vector(0, 0, -length * IN))
        return bar.cut(Part.makeCylinder(radius * IN, length * IN, FreeCAD.Vector(0, 0, -length * IN)))

    def groove(self, smallest_bore=0.75 * IN):
        operation = PathTurnGroove.Create("Groove", parentJob=self.job)
        ensure_smallest_bore(self.tool)
        self.tool.TurnSmallestBore = smallest_bore
        self.assertTrue(operation.Proxy.isToolSupported(operation, self.tool.Tool))  # before a face is picked
        operation.ToolController = self.tool
        model = self.job.Model.Group[0]
        operation.Proxy.addBase(operation, model, next(
            f"Face{n}" for n, face in enumerate(model.Shape.Faces, 1)
            if isinstance(face.Surface, Part.Cylinder) and abs(face.Surface.Radius - 0.6 * IN) < 1e-3))
        return operation

    def post(self, *operations):
        processor = PostProcessorFactory.get_post_processor(
            {"job": self.job, "operations": list(operations)}, "prototrak")
        processor._machine = shipped_machine()
        ((_, text),) = processor.export2()
        return text

    def test_the_groove_is_cut_outward_to_its_size(self):
        operation = self.groove()
        operation.Proxy.execute(operation)
        self.assertIn("In the bore", operation.Proxy.face_summary(operation))
        self.assertAlmostEqual(operation.MaxDiameter.Value, 1.2 * IN, places=4)
        self.assertAlmostEqual(operation.MinDiameter.Value, 1.0 * IN, places=4)
        text = self.post(operation)
        for line in ("(T8 THE GROOVE IS IN THE BORE: BORE THAT FIRST)", "(T8 BAR FOR BORES FROM 0.7500)",
                     "(T8 GROOVE WALLS FROM Z-0.6000 TO Z-0.8500)"):
            self.assertIn(line + "\r\n", text)
        _, *cuts = [event for event in events(text) if event.kind == "TURN"]
        self.assertEqual(max(event.end[0] for event in cuts), 1.2)
        self.assertEqual(min(event.end[1] for event in cuts), -0.85)
        for event in cuts:  # between the walls, on both corners
            self.assertGreaterEqual(event.end[1], -0.85)
            self.assertLessEqual(event.end[1] + 2.0 / IN, -0.6 + 1e-3)

    def test_it_moves_along_the_bore_clear_of_its_wall(self):
        operation = self.groove()
        operation.Proxy.execute(operation)
        moves = json.loads(operation.GrooveProgram)["moves"]
        front = self.job.Stock.Shape.BoundBox.ZMax
        self.assertGreater(min(moves[0][2], moves[1][2], moves[-2][2], moves[-1][2]), front)
        for (_, x0, z0), (rapid, x1, z1) in itertools.pairwise(moves):
            if rapid and z0 != z1:
                self.assertLessEqual(max(x0, x1), 0.5 * IN - 1.0 + 1e-6)

    def test_the_path_is_the_posted_moves(self):
        operation = self.groove()
        operation.Proxy.execute(operation)
        moves = json.loads(operation.GrooveProgram)["moves"]
        shown = [(c.Name, c.Parameters["X"], c.Parameters["Z"]) for c in operation.Path.Commands if "X" in c.Parameters]
        self.assertEqual(len(shown), len(moves))
        for (name, x, z), (rapid, at_x, at_z) in zip(shown, moves, strict=True):
            self.assertEqual(name, "G0" if rapid else "G1")  # an internal ToolBit stands on its own chuck-side corner
            self.assertAlmostEqual(x, at_x, places=4)
            self.assertAlmostEqual(z, at_z, places=4)

    def test_a_bar_that_does_not_fit_is_refused(self):
        operation = self.groove(smallest_bore=1.1 * IN)
        with self.assertRaises(RuntimeError) as refused:
            operation.Proxy.execute(operation)
        self.assertIn("the tool needs", str(refused.exception))
        self.assertEqual(operation.GrooveProgram, "")

    def test_an_outside_tool_is_refused(self):
        operation = self.groove()
        outside = add_tool(self.job, bit="grooving", number=9)
        self.assertFalse(operation.Proxy.isToolSupported(operation, outside.Tool))

    def test_roughing_the_bore_leaves_the_groove_alone(self):
        solid_bar(self.job)  # with a hole drilled by hand, which Radial Min says is there
        bar = add_tool(self.job, bit="ccmt_sclcr_bar", number=16)
        rough = PathTurnRough.Create("Rough", parentJob=self.job)
        rough.ToolController = bar
        rough.Mode = "Internal"
        set_limit(rough, "MinDiameter", 0.8 * IN)
        rough.Proxy.execute(rough)
        self.assertTrue(rough.NotReached)
        groove = self.groove()
        rough.Proxy.execute(rough)
        self.assertEqual(rough.NotReached, "")
        groove.Proxy.execute(groove)  # and the groove keeps off what roughing left
        moves = json.loads(groove.GrooveProgram)["moves"]
        self.assertAlmostEqual(moves[1][1], 0.5 * IN - rough.StockToLeave - 1.0, places=2)  # from the stock as cut
