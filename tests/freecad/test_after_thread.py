# SPDX-License-Identifier: LGPL-2.0-or-later
"""The moves to a thread and away from it, as the control makes them from the posted file.

After the cycle the tool is at the thread's major diameter at Z BEGIN, and a G00 back to where it was before the
thread makes no event (round 3 D5). What follows starts from there.
"""

import unittest

import FreeCAD
import Part
from jobs import MACHINE, add_tool, make_job, set_limit, shipped_machine, turned
from Path.Post.Processor import PostProcessorFactory
from shapes import IN

from PathTurnScripts import PathTurnFinish, PathTurnThread
from PathTurnScripts.PathTurnFinish import check_reach
from protolathe.contour import Point
from protolathe.converter import events


def bar(*diameters):
    """A solid from the front: (diameter, length) in mm."""
    z, parts = 0.0, []
    for diameter, length in diameters:
        z -= length
        parts.append(Part.makeCylinder(diameter / 2, length, FreeCAD.Vector(0, 0, z)))
    return parts[0].fuse(parts[1:]).removeSplitter() if len(parts) > 1 else parts[0]


class AfterThreadTest(unittest.TestCase):
    def setUp(self):
        self.document = None

    def tearDown(self):
        if self.document:
            FreeCAD.closeDocument(self.document.Name)

    def thread(self, shape, diameter, stock=1.0, **properties):
        self.document = FreeCAD.newDocument("AfterThread")
        model = self.document.addObject("Part::Feature", "Part")
        model.Shape = shape
        self.job, _ = make_job(self.document, model)
        self.job.Machine = MACHINE
        for name in ("ExtXneg", "ExtXpos", "ExtYneg", "ExtYpos"):
            setattr(self.job.Stock, name, stock)
        self.job.Stock.Placement.Base = FreeCAD.Vector(*(-shape.BoundBox.XMax,) * 2, shape.BoundBox.ZMin)
        self.document.recompute()
        turned(self.job)  # a thread is cut on a part that is turned already
        tool = add_tool(self.job, bit="threading", number=12, TipRadius=0.1)
        operation = PathTurnThread.Create("Thread", parentJob=self.job)
        operation.ToolController = tool
        body = self.job.Model.Group[0]
        operation.Base = [(body, [next(
            f"Face{n}" for n, face in enumerate(body.Shape.Faces, 1)
            if isinstance(face.Surface, Part.Cylinder) and abs(2 * face.Surface.Radius - diameter) < 1e-6)])]
        for name, value in properties.items():
            setattr(operation, name, value)
        operation.Proxy.setThread(operation, "Metric", 1.5)
        self.document.recompute()
        return operation

    def post(self, *operations, **settings):
        processor = PostProcessorFactory.get_post_processor(
            {"job": self.job, "operations": list(operations)}, "prototrak")
        processor._machine = shipped_machine()
        processor._machine.postprocessor_properties.update(settings)
        ((_, text),) = processor.export2()
        return text

    @staticmethod
    def moves(text):
        """Every rapid of the threading tool outside its cycle, (from, to), and the points themselves."""
        at, found = None, []
        for event in events(text):
            if event.tool != 12:
                continue
            here = Point(event.end[0] / 2 * IN, event.end[1] * IN)
            begin = None if event.begin is None else Point(event.begin[0] / 2 * IN, event.begin[1] * IN)
            if event.kind == "THREAD":
                found.append((at, begin))
                at = begin  # it ends where it began
            else:
                if at is not None:
                    found.append((at, here))
                at = here
        return found, at

    def check(self, operation, text):
        """The insert along all those moves, against the part."""
        tool = operation.Proxy.turning_tool(operation)[0].get_segmentgroup()
        contour = PathTurnFinish.turned_profile(self.job.Model.Group[0].Shape, self.document).outside
        moves, last = self.moves(text)
        check_reach(contour, tool, moves)
        stock = self.job.Stock.Shape.optimalBoundingBox(False, False)
        self.assertGreater(last.x, stock.XMax)  # where a tool change or another operation finds it
        self.assertGreater(last.z, stock.ZMax)
        return moves

    def test_behind_a_collar(self):
        operation = self.thread(bar((30, 5), (14, 12), (20, 20), (14, 5), (30, 5)), 20)
        self.assertLess(operation.StartDepth.Value, -5)
        self.assertTrue(operation.Path.Commands)
        self.check(operation, self.post(operation))

    def test_behind_a_lip_lower_than_the_clear_diameter(self):
        # The tool clears the lip on its way to the thread and not on its way back from the major diameter.
        operation = self.thread(bar((23, 5), (14, 12), (20, 20), (14, 5), (30, 5)), 20)
        self.check(operation, self.post(operation))

    def test_at_the_front_of_the_part(self):
        operation = self.thread(bar((20, 20), (14, 6), (30, 5)), 20)
        moves = self.check(operation, self.post(operation))
        self.assertAlmostEqual(moves[-1][0].x, 10, places=3)  # from the thread's major diameter
        self.assertAlmostEqual(moves[-1][1].z, moves[-1][0].z, places=3)  # straight out

    def test_the_move_out_is_an_event_on_a_bar_of_the_threads_size(self):
        # With nothing to go round it would go back to where it came from, and the control would leave it out.
        operation = self.thread(bar((20, 30)), 20, stock=0.0, EndsInMaterial=True)
        set_limit(operation, "FinalDepth", -15)
        self.document.recompute()
        text = self.post(operation)
        self.assertEqual(events(text)[-1].kind, "POSITION")
        self.check(operation, text)

    def test_the_file_goes_where_freecad_shows_it(self):
        operation = self.thread(bar((30, 5), (14, 12), (20, 20), (14, 5), (30, 5)), 20)
        rapids = [command.Parameters for command in operation.Path.Commands if command.Name == "G0"]
        moves, last = self.moves(self.post(operation))
        for shown, posted in ((rapids[0], moves[0][0]), (rapids[1], moves[0][1]), (rapids[-1], last)):
            self.assertGreater(shown["X"], 15)
            self.assertGreater(posted.x, 15)
        self.assertAlmostEqual(moves[0][1].z, rapids[1]["Z"], places=2)

    def test_between_two_operations(self):
        operation = self.thread(bar((20, 20), (14, 6), (30, 5)), 20, SpringPasses=1)
        finish = PathTurnFinish.Create("Finish", parentJob=self.job)
        finish.ToolController = add_tool(self.job, bit="vnmg_mvjnr", number=2)
        finish.ToolController.HorizFeed = "127 mm/min"
        set_limit(finish, "FinalDepth", -20)
        finish.Proxy.execute(finish)
        self.check(operation, self.post(finish, operation, finish))
        out = self.post(operation, thread_cycle="G92").split("G92")[-1].split("G00 X")[1:]
        self.assertEqual([line.split()[0] for line in out[-1:]], ["1.4961"])  # 3 mm outside the stock
