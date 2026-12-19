# SPDX-License-Identifier: LGPL-2.0-or-later
"""The stock one operation leaves is the stock the next one starts from."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

import FreeCAD
import Part
from jobs import add_tool, make_job, open_fixture, set_limit, shipped_machine, turned
from Path.Post.Processor import PostProcessorFactory

from PathTurnScripts import (
    PathTurnChain,
    PathTurnDrill,
    PathTurnFace,
    PathTurnFinish,
    PathTurnRough,
    PathTurnStock,
    PathTurnThread,
)
from PathTurnScripts.PathTurnSection import turned_profile
from PathTurnScripts.PathTurnStockPreview import StockBefore
from protolathe.rough import Height

OVER = 1.5  # mm: how much larger in radius than the part the bar is
LONGER = 2.0  # mm: how far the bar stands in front of the part


class ChainJob(unittest.TestCase):
    """A job on c2_profile with a bar larger and longer than the part: Turn Face, Turn Rough, Turn Finish."""

    def setUp(self):
        self.document = open_fixture("c2_profile")
        machine = shipped_machine()
        self.machine = patch("PathTurnScripts.PathTurnBase.job_machine", lambda obj: machine)
        self.machine.start()
        self.job, self.controller = make_job(self.document, bar=True)
        self.controller.HorizFeed = "127 mm/min"
        box, bar = self.job.Stock, PathTurnStock.create(self.job)
        self.job.Stock = bar
        self.document.removeObject(box.Name)
        self.part = bar.Radius.Value
        bar.Radius, bar.Height = bar.Radius.Value + OVER, bar.Height.Value + LONGER
        self.document.recompute()
        self.face, self.rough, self.finish = (self.add(module, name) for module, name in (
            (PathTurnFace, "TurnFace"), (PathTurnRough, "TurnRough"), (PathTurnFinish, "TurnFinish")))
        self.document.recompute()

    def tearDown(self):
        self.machine.stop()
        FreeCAD.closeDocument(self.document.Name)

    def add(self, module, name):
        operation = module.Create(name, parentJob=self.job)
        operation.ToolController = self.controller
        return operation


class ChainTest(ChainJob):
    def cuts(self):
        return [operation.TurnCut for operation in (self.face, self.rough, self.finish)]

    def stale(self):
        return [bool(PathTurnChain.out_of_date(operation)) for operation in (self.face, self.rough, self.finish)]

    def test_each_operation_starts_from_what_the_ones_before_it_leave(self):
        bar = self.part + OVER
        first = StockBefore(self.face).material
        self.assertAlmostEqual(first.radius, bar, places=6)
        self.assertAlmostEqual(first.face(), LONGER, places=6)
        faced = StockBefore(self.rough).material  # the face is cut; the diameter is not
        self.assertAlmostEqual(faced.face(), 0.0, delta=0.01)
        self.assertAlmostEqual(faced.outer(-10.0), bar, places=6)
        roughed = StockBefore(self.finish).material
        part = Height(turned_profile(self.job.Model.Group[0].Shape).outside)
        for z in (-1.0, -3.0, -10.0, -20.0, -28.0):
            with self.subTest(z=z):
                over = roughed.outer(z) - part.at(z)
                self.assertGreaterEqual(over, self.rough.StockToLeave - 0.01)  # what roughing was told to leave
                self.assertLess(over, self.rough.PassOffset.Value + self.rough.StockToLeave + 0.01)  # and a step at most
        self.assertLess(roughed.area, faced.area - 50)
        self.assertEqual(roughed.inner(-10.0), 0.0)  # solid to the axis

    @staticmethod
    def passes(operation):
        """Each pass of a Turn Rough or Turn Face as (radius, Z) of where its cut starts and ends.

        The cut is the stretch before the last, which leaves the surface; one fed down first has a stretch before it.
        """
        return [(cut["path"][-2]["start"], cut["path"][-2]["end"]) if len(cut["path"]) > 1
                else (cut["path"][0]["start"], cut["path"][0]["end"]) for cut in json.loads(operation.CutProgram)["cuts"]]

    def test_roughing_starts_from_the_face_that_was_cut(self):
        nose, fed = self.rough.Proxy.stock_before(self.rough).material, self.passes(self.rough)[0][0][1]
        self.assertLess(fed, LONGER)  # in front of the faced end, not of the bar's
        self.assertAlmostEqual(fed - nose.front, self.passes(self.face)[0][0][0] - (self.part + OVER), places=6)
        self.face.Active = False
        self.document.recompute()
        self.assertAlmostEqual(self.passes(self.rough)[0][0][1], fed + LONGER - nose.front, places=6)

    def test_a_second_roughing_cuts_what_the_first_left(self):
        self.rough.StockToLeave = 0.6
        again = self.add(PathTurnRough, "TurnRough")
        self.job.Operations.Group = [self.face, self.rough, again, self.finish]
        self.document.recompute()
        first, second = self.passes(self.rough), self.passes(again)

        def length(found):
            return sum(start[1] - end[1] for start, end in found)

        self.assertTrue(second)
        self.assertLess(length(second), length(first) / 2)
        before = StockBefore(again).material
        for start, end in second:  # every pass has material over it, and none where it comes down
            self.assertGreater(before.outer(end[1], min(start[1], before.front)), start[0])
            self.assertLessEqual(before.outer(start[1]), start[0] + 0.02)
        for cut in json.loads(again.CutProgram)["cuts"]:  # and no rapid ends where there is material
            self.assertFalse(before.has(*cut["path"][0]["start"]))
        self.assertLess(max(start[0] for start, _ in second), max(start[0] for start, _ in first))
        # Finish then starts from what the second one left.
        self.assertLess(StockBefore(self.finish).material.area, before.area)
        self.assertEqual(self.stale(), [False, False, False])

    def test_facing_twice_leaves_the_second_nothing(self):
        again = self.add(PathTurnFace, "TurnFace")
        self.job.Operations.Group = [self.face, again, self.rough, self.finish]
        self.document.recompute()
        self.assertEqual(again.CutProgram, "")
        self.assertIn("Invalid", again.State)
        with self.assertRaisesRegex(RuntimeError, "no stock in front of the face"):
            again.Proxy.execute(again)

    def test_a_tube_is_faced_to_its_hole(self):
        hole = 4.0
        tube = self.document.addObject("Part::Feature", "Tube")
        bar = self.job.Stock.Shape
        tube.Shape = bar.cut(Part.makeCylinder(hole, 100, FreeCAD.Vector(0, 0, -50)))
        bar, self.job.Stock = self.job.Stock, tube
        self.document.removeObject(bar.Name)
        self.document.recompute()
        ends = [end[0] for _, end in self.passes(self.face)]
        self.assertTrue(all(0 < end < hole for end in ends))  # into the hole, not on to the axis
        self.assertEqual(StockBefore(self.rough).material.inner(-10.0), hole)

    def test_an_operation_that_is_off_or_not_a_turning_one_is_passed_over(self):
        self.face.Active = False
        self.document.recompute()
        self.assertAlmostEqual(StockBefore(self.rough).material.face(), LONGER, places=6)

    def test_an_operation_with_no_path_stops_the_ones_after_it(self):
        self.rough.PassOffset = 0  # no depth of cut: it fails
        self.document.recompute()
        self.assertFalse(self.rough.Path.Commands)
        with self.assertRaises(ValueError) as refused:
            StockBefore(self.finish)
        self.assertIn("TurnRough, which comes before it in the job, has no path", str(refused.exception))
        with self.assertRaises(RuntimeError):
            self.finish.Proxy.stock_before(self.finish)
        StockBefore(self.rough)  # the one before it is not held up

    def test_a_cut_keeps_its_name_until_it_changes(self):
        named = self.cuts()
        self.assertEqual(self.stale(), [False, False, False])
        for operation in (self.face, self.rough, self.finish):
            operation.touch()
        self.document.recompute()
        self.assertEqual(self.cuts(), named)  # computed again to the same paths

    def test_a_changed_cut_has_the_later_operations_computed_again(self):
        named = self.cuts()
        self.rough.StockToLeave = 0.6
        self.assertEqual(self.finish.State, ["Up-to-date"])  # FreeCAD sees nothing in it to compute
        self.document.recompute()
        after = self.cuts()
        self.assertEqual(after[0], named[0])
        self.assertNotEqual(after[1], named[1])
        self.assertEqual(self.stale(), [False, False, False])  # Finish was computed after the new roughing
        self.assertIn(after[1].split(" ")[0], self.finish.TurnStockFrom)

    def test_one_operation_computed_alone_leaves_the_later_ones_marked(self):
        self.rough.StockToLeave = 0.6
        self.rough.Proxy.execute(self.rough)  # as when one operation's panel is closed with OK
        self.assertEqual(self.stale(), [False, False, True])
        self.assertIn("TurnRough, which comes before TurnFinish in the job, has changed",
                      PathTurnChain.out_of_date(self.finish))
        self.assertIn("Touched", self.finish.State)
        self.document.recompute()
        self.assertEqual(self.stale(), [False, False, False])

    def test_switching_an_operation_off_or_moving_it_is_a_change(self):
        self.face.Active = False
        self.document.recompute()
        self.assertEqual(self.stale()[1:], [False, False])
        self.assertNotIn("TurnFace", self.rough.TurnStockFrom)
        self.face.Active = True
        self.document.recompute()
        self.assertIn("TurnFace", self.rough.TurnStockFrom)
        self.job.Operations.Group = [self.rough, self.face, self.finish]  # Face after Rough
        self.assertIn("Touched", self.rough.State)  # the job says so itself
        self.assertIn("are not the ones it was computed after", PathTurnChain.out_of_date(self.rough))
        self.assertIn("TurnRough was put before TurnFace", PathTurnChain.out_of_date(self.face))
        self.document.recompute()
        self.document.recompute()  # Face was made first, so FreeCAD computes it first: once more for it
        self.assertEqual(self.stale(), [False, False, False])

    def test_another_stock_is_a_change(self):
        self.job.Stock.Radius = self.job.Stock.Radius.Value + 1.0
        self.document.recompute()
        self.assertEqual(self.stale(), [False, False, False])  # the operations were computed again with it
        self.assertAlmostEqual(StockBefore(self.rough).material.radius, self.part + OVER + 1.0, places=6)

    def test_the_names_last_through_saving(self):
        named = self.cuts()
        path = os.path.join(tempfile.mkdtemp(), "chain.FCStd")
        self.document.saveAs(path)
        FreeCAD.closeDocument(self.document.Name)
        self.document = FreeCAD.openDocument(path)
        self.face, self.rough, self.finish = (self.document.getObject(name) for name in ("TurnFace", "TurnRough", "TurnFinish"))
        self.assertEqual(self.stale(), [False, False, False])
        self.face.touch()  # a saved path comes back rounded: computed again, it is still the same cut
        self.document.recompute()
        self.assertEqual(self.cuts(), named)
        self.assertEqual(self.stale(), [False, False, False])

    def test_an_operation_from_before_is_told_apart(self):
        self.finish.TurnStockFrom = ""
        self.assertIn("before operations kept track", PathTurnChain.out_of_date(self.finish))


class BoreChainTest(unittest.TestCase):
    """Roughing fixture bushing_bore's bore, X0.75 through with an X1.0 counterbore, from the hole that is there."""

    def setUp(self):
        self.document = open_fixture("bushing_bore")
        machine = shipped_machine()
        self.machine = patch("PathTurnScripts.PathTurnBase.job_machine", lambda obj: machine)
        self.machine.start()
        self.job, _ = make_job(self.document, bar=True)
        self.bar = add_tool(self.job, bit="ccmt_sclcr_bar", number=16)

    def tearDown(self):
        self.machine.stop()
        FreeCAD.closeDocument(self.document.Name)

    def drilled(self, diameter, depth=None, full=True):
        """A hole of that diameter through the stock, or to a depth; `full` takes the whole diameter there."""
        drill = add_tool(self.job, bit="drill", number=2, Diameter=f"{diameter} mm")
        operation = PathTurnDrill.Create("TurnDrill", parentJob=self.job)
        operation.ToolController = drill
        operation.TipCompensation = full
        if depth is not None:
            set_limit(operation, "FinalDepth", depth)
        return operation

    def roughed(self):
        operation = PathTurnRough.Create("TurnRough", parentJob=self.job)
        operation.ToolController = self.bar
        operation.Mode = "Internal"
        return operation

    def test_it_starts_from_a_drilled_hole(self):
        self.drilled(16.0)
        rough = self.roughed()
        self.document.recompute()
        self.assertEqual(rough.MinDiameter.Value, 0.0)  # nothing typed: the hole is the drill's
        before = StockBefore(rough).material
        self.assertAlmostEqual(before.inner(-10.0), 8.0, places=3)
        radii = sorted({cut["path"][-2]["start"][0] for cut in json.loads(rough.CutProgram)["cuts"]})
        self.assertGreater(radii[0], 8.0)  # every pass is outside the hole
        self.assertAlmostEqual(radii[-1], 0.5 * 25.4 - rough.StockToLeave, places=4)  # out to the counterbore
        self.assertLess(StockBefore(self.roughed()).material.area, before.area)

    def test_a_hole_that_is_too_shallow_is_no_way_in(self):
        self.drilled(16.0, depth=-15.0)
        rough = self.roughed()
        self.document.recompute()
        self.assertEqual(rough.CutProgram, "")
        with self.assertRaisesRegex(RuntimeError, r"no hole for the tool to go in through at Z -1[0-9]\..* mm.*already there"):
            rough.Proxy.execute(rough)

    def test_a_hole_that_ends_in_the_drill_point_is_too_narrow_there(self):
        self.drilled(16.0, full=False)  # the point just reaches the back of the stock
        rough = self.roughed()
        self.document.recompute()
        self.assertEqual(rough.CutProgram, "")
        with self.assertRaisesRegex(RuntimeError, "across at Z -31.*the tool needs .* a drill's point leaves a cone"):
            rough.Proxy.execute(rough)

    def test_the_bar_has_to_fit_the_hole_as_it_is(self):
        self.drilled(16.0)
        rough = self.roughed()
        self.bar.addProperty("App::PropertyLength", "TurnSmallestBore", "Turning", "")
        self.bar.TurnSmallestBore = 17.0  # the finished bore takes it; the drilled hole does not
        self.document.recompute()
        self.assertEqual(rough.CutProgram, "")
        with self.assertRaisesRegex(RuntimeError, r"16\.0+ mm across at Z .* the tool needs 17\.0+ mm"):
            rough.Proxy.execute(rough)

    def test_a_tube_needs_no_drilling(self):
        tube = self.document.addObject("Part::Feature", "Tube")
        tube.Shape = Part.makeCylinder(20, 34, FreeCAD.Vector(0, 0, -33)).cut(Part.makeCylinder(8, 34, FreeCAD.Vector(0, 0, -33)))
        box, self.job.Stock = self.job.Stock, tube
        self.document.removeObject(box.Name)
        rough = self.roughed()
        self.document.recompute()
        self.assertTrue(json.loads(rough.CutProgram)["cuts"])

    def test_a_hole_made_by_hand_is_typed_in(self):
        rough = self.roughed()
        self.document.recompute()
        self.assertEqual(rough.CutProgram, "")  # solid stock and nothing typed
        set_limit(rough, "MinDiameter", 16.0)
        self.document.recompute()
        self.assertTrue(json.loads(rough.CutProgram)["cuts"])


def spool():
    """A part with a collar at each end and a plain diameter of 20 between two reliefs: 30, 14, 20, 14, 30 across."""
    parts, z = [], 0.0
    for diameter, length in ((30, 5), (14, 12), (20, 20), (14, 5), (30, 5)):
        z -= length
        parts.append(Part.makeCylinder(diameter / 2, length, FreeCAD.Vector(0, 0, z)))
    return parts[0].multiFuse(parts[1:]).removeSplitter()


class RapidTest(unittest.TestCase):
    """No rapid goes through material: a thread between two collars, which the tool reaches straight down."""

    def setUp(self):
        self.document = FreeCAD.newDocument("Rapids")
        machine = shipped_machine()
        self.machine = patch("PathTurnScripts.PathTurnBase.job_machine", lambda obj: machine)
        self.machine.start()
        self.model = self.document.addObject("Part::Feature", "Part")
        self.model.Shape = spool()
        self.job, self.turning = make_job(self.document, self.model, bar=True)

    def tearDown(self):
        self.machine.stop()
        FreeCAD.closeDocument(self.document.Name)

    def thread(self):
        tool = add_tool(self.job, bit="threading", number=12, TipRadius=0.1)
        operation = PathTurnThread.Create("TurnThread", parentJob=self.job)
        operation.ToolController = tool
        face = next(f"Face{number}" for number, face in enumerate(self.model.Shape.Faces, 1)
                    if isinstance(face.Surface, Part.Cylinder) and abs(face.Surface.Radius - 10.0) < 1e-6)
        operation.Base = [(self.model, [face])]
        operation.Proxy.setThread(operation, "Metric", 1.5)
        return operation

    def test_on_a_bar_that_was_not_turned_it_is_refused(self):
        operation = self.thread()
        self.document.recompute()
        self.assertEqual(operation.Path.Commands, [])
        with self.assertRaisesRegex(RuntimeError, "The stock still stands .* above the thread face at Z .*, between "
                                                  "Axial Min and the start of the thread: the tool would hit it. Turn "
                                                  "it down to the face first"):
            operation.Proxy.execute(operation)

    def test_on_a_part_that_is_turned_it_is_cut(self):
        turned(self.job)
        operation = self.thread()
        self.document.recompute()
        self.assertTrue(operation.Path.Commands)
        self.assertEqual(StockBefore(operation).rapids_through(operation, operation.Path.Commands), [])

    def test_a_rapid_may_rub_the_wall_its_own_cut_left(self):
        # A roughing pass ends against a wall that leans by the insert's end clearance; the tool goes straight out.
        rough = PathTurnRough.Create("TurnRough", parentJob=self.job)
        rough.ToolController = self.turning
        set_limit(rough, "FinalDepth", -3.0)
        self.document.recompute()
        self.assertTrue(rough.Path.Commands)
        self.assertEqual(StockBefore(rough).rapids_through(rough, rough.Path.Commands), [])


class PostChainTest(ChainJob):
    """The post holds every operation against the stock the job gives it now."""

    def post(self, operations=None):
        processor = PostProcessorFactory.get_post_processor(
            {"job": self.job, "operations": operations or [self.face, self.rough, self.finish]}, "prototrak")
        processor._machine = shipped_machine()
        return processor.export2()

    def test_the_header_says_what_stock_the_program_starts_from(self):
        ((_, text),) = self.post()
        bar, inch = self.part + OVER, 25.4
        self.assertIn(f"(STOCK AT THE START: X{2 * bar / inch:.3f} ACROSS, ITS END AT Z{LONGER / inch:.3f})\r\n", text)
        # Posted alone, Turn Finish says what the two before it leave: the faced end, and the bar's diameter still.
        ((_, text),) = self.post([self.finish])
        self.assertIn(f"(STOCK AT THE START: X{2 * bar / inch:.3f} ACROSS, ITS END AT Z0.000)\r\n", text)

    def test_an_operation_computed_for_another_stock_is_refused(self):
        self.rough.StockToLeave = 0.6
        self.rough.Proxy.execute(self.rough)  # alone: Turn Finish still has the path it had
        with self.assertRaises(ValueError) as refused:
            self.post()
        self.assertIn("TurnRough, which comes before TurnFinish in the job, has changed since TurnFinish was computed. "
                      "Its path is for a stock that is no longer what it starts from. Recompute the job", str(refused.exception))
        self.document.recompute()
        self.assertTrue(self.post())

    def test_so_is_one_whose_place_in_the_job_changed(self):
        self.job.Operations.Group = [self.rough, self.face, self.finish]
        with self.assertRaisesRegex(ValueError, "Recompute the job, then post it again"):
            self.post()

    def test_and_one_made_before_the_stock_was_kept_track_of(self):
        self.finish.TurnStockFrom = ""
        with self.assertRaisesRegex(ValueError, "TurnFinish was computed before operations kept track of the stock"):
            self.post()

    def test_a_second_roughing_is_posted_with_its_passes_fed_in(self):
        again = self.add(PathTurnRough, "TurnRough")
        self.rough.StockToLeave = 0.6
        self.job.Operations.Group = [self.face, self.rough, again, self.finish]
        self.document.recompute()
        ((_, text),) = self.post([self.face, self.rough, again, self.finish])
        self.assertEqual(text.count("M30"), 1)
        self.assertNotIn("M06\r\n" * 2, text)


class OverlapTest(ChainJob):
    """Roughing one stretch of the part, then another that starts in it, or where it ended."""

    def setUp(self):
        super().setUp()
        self.document.removeObject(self.face.Name)
        self.document.removeObject(self.finish.Name)
        set_limit(self.rough, "FinalDepth", -15.0)
        self.document.recompute()

    def second(self, start, final=-28.0):
        operation = self.add(PathTurnRough, "TurnRough")
        set_limit(operation, "StartDepth", start)
        set_limit(operation, "FinalDepth", final)
        self.document.recompute()
        return operation

    def test_the_second_takes_up_where_the_first_left_off(self):
        part = Height(turned_profile(self.job.Model.Group[0].Shape).outside)
        for start in (-12.0, -14.5, -15.0):
            with self.subTest(start=start):
                again = self.second(start)
                self.assertTrue(json.loads(again.CutProgram)["cuts"], again.State)
                self.assertEqual(again.NotReached, "")
                after = StockBefore(self.add(PathTurnRough, "TurnRough")).material
                # All along both, and where they meet, the part has what roughing leaves on it and a step at most.
                for z in (-3.0, -10.0, -13.0, -14.6, -15.0, -15.4, -18.0, -26.0):
                    over = after.outer(z) - part.at(z)
                    self.assertGreaterEqual(over, again.StockToLeave - 0.01, z)
                    self.assertLess(over, again.PassOffset.Value + again.StockToLeave + 0.01, z)
                for operation in self.job.Operations.Group[1:]:
                    self.document.removeObject(operation.Name)

    def test_started_in_bar_that_nothing_has_cut_it_says_so(self):
        again = self.second(-18.0)
        self.assertEqual(again.CutProgram, "")
        with self.assertRaisesRegex(RuntimeError, "material stands in front of Axial Max.*Move Axial Max forward"):
            again.Proxy.execute(again)
