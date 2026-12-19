# SPDX-License-Identifier: LGPL-2.0-or-later
"""Turn Long Thread: a bolt's thread turned and cut a section at a time, each section held by the bar behind it."""

import re
import unittest

import FreeCAD
import Part
from jobs import MACHINE, add_tool, make_job, set_limit, shipped_machine
from Path.Post.Processor import PostProcessorFactory

from PathTurnScripts import PathTurnGroove, PathTurnLongThread
from PathTurnScripts.PathTurnLongThread import kind_of
from protolathe.converter import events

IN = 25.4
BAR = 0.9 * IN / 2  # mm, the radius of the stock
SHANK, LENGTH, HEAD = 7.9, 60.0, 12.0  # mm: an M8 blank, the thread face's length, and the head behind it
NOSE = 0.4  # mm, the library ISO C insert


def bolt():
    shank = Part.makeCylinder(SHANK / 2, LENGTH, FreeCAD.Vector(0, 0, -LENGTH))
    head = Part.makeCylinder(10.0, HEAD, FreeCAD.Vector(0, 0, -LENGTH - HEAD))
    return shank.fuse(head).removeSplitter()


class LongThreadTest(unittest.TestCase):
    def setUp(self):
        self.document = FreeCAD.newDocument("LongThread")
        self.model = self.document.addObject("Part::Feature", "Bolt")
        self.model.Shape = bolt()
        self.job, self.insert = make_job(self.document, self.model)
        bar = self.document.addObject("Part::Feature", "Bar")
        bar.Shape = Part.makeCylinder(BAR, LENGTH + HEAD + 20, FreeCAD.Vector(0, 0, -LENGTH - HEAD - 20))
        old, self.job.Stock = self.job.Stock, bar
        self.document.removeObject(old.Name)
        self.job.Machine = MACHINE
        self.insert.HorizFeed = "127 mm/min"  # 5 in/min
        self.threading = add_tool(self.job, bit="threading", number=12, TipRadius=0.1, Width="3 mm")
        self.threading.SpindleSpeed = 400
        self.document.recompute()

    def tearDown(self):
        FreeCAD.closeDocument(self.document.Name)

    def long_thread(self, sync=True, **settings):
        operation = PathTurnLongThread.Create("TurnLongThread", parentJob=self.job)
        operation.ToolController = self.threading
        face = next(f"Face{number}" for number, face in enumerate(self.model.Shape.Faces, 1)
                    if isinstance(face.Surface, Part.Cylinder) and abs(face.Surface.Radius - SHANK / 2) < 1e-6)
        operation.Base = [(self.model, [face])]
        operation.Proxy.setThread(operation, "Metric", 1.25)
        for name, value in settings.items():
            setattr(operation, name, value)
        if sync:
            operation.Proxy.sync(operation)
        return operation

    def post(self):
        processor = PostProcessorFactory.get_post_processor(self.job, "prototrak")
        processor._machine = shipped_machine()
        ((_, text),) = processor.export2()
        return text

    def kinds(self, operation):
        return "".join(kind_of(child)[0] for child in operation.Sections)

    def test_the_steps_are_operations_before_it_in_the_job(self):
        operation = self.long_thread()
        children = list(operation.Sections)
        self.assertEqual(self.kinds(operation), "RFTRFTRF")  # 60 mm an inch at a time: 25, 25 and 10
        self.assertEqual(list(self.job.Operations.Group), [*children, operation])
        self.assertEqual([child.Label for child in children[:3]],
                         ["TurnLongThread 1 Rough", "TurnLongThread 1 Finish", "TurnLongThread 1 Thread"])
        # Roughing stops with its tip at the end of a section, in bar that still stands. Finishing stops its nose's
        # centre a nose radius short of that, and at the last section it goes up the head's shoulder.
        self.assertEqual([round(child.FinalDepth.Value, 6) for child in children if kind_of(child) != "Thread"],
                         [-25.0, -25.0 + NOSE, -50.0, -50.0 + NOSE, -60.0, -60.0])
        self.assertEqual([round(child.StartDepth.Value, 6) for child in children[3:5] + children[6:]],
                         [-25.0, -25.0, -50.0, -50.0])
        self.assertTrue(all(child.ToolController == self.insert for child in children if kind_of(child) != "Thread"))
        threads = [child for child in children if kind_of(child) == "Thread"]
        self.assertTrue(all(child.ToolController == self.threading for child in threads))
        self.assertEqual(operation.Proxy.out_of_step(operation), "")

    def past_tip(self, operation):
        """How far the tool goes beyond where its tip is sent: a 3 mm insert reaches 1.5 mm toward the chuck, and
        the control may run the deepest passes on by the depth times the tangent of the plunge angle."""
        return 1.5 + (SHANK - operation.MinDiameter.Value) / 2 * 0.5657727781877700

    def test_a_partial_thread_s_tool_stops_at_the_corner_in_front_of_the_bar(self):
        operation = self.long_thread()
        threads = [child for child in operation.Sections if kind_of(child) == "Thread"]
        # The bar stands from the end of a section; the turning insert's nose leaves a corner in front of it.
        self.assertEqual([round(child.FinalDepth.Value, 6) for child in threads], [-25.0 + NOSE, -50.0 + NOSE])
        for child in threads:
            self.assertAlmostEqual(child.Proxy.stroke(child)[1] - child.FinalDepth.Value, self.past_tip(operation), places=3)
            self.assertEqual(child.StartDepth.Value, operation.StartDepth.Value)  # so each begins where the thread does

    def test_it_is_cut_and_posted_a_section_at_a_time(self):
        operation = self.long_thread()
        self.document.recompute()
        for step in [*operation.Sections, operation]:
            self.assertTrue(step.Path.Commands, step.Label)
        text = self.post()
        tools = re.findall(r"T(\d+) M06", text)
        self.assertEqual(tools, ["10", "12"] * 3)  # one insert roughs and finishes: two tool changes a section
        self.assertEqual(text.count("(T12 ZERO: TOUCH ITS CHUCK SIDE ON THE FACE, SET Z +0.0591)"), 1)  # said once
        self.assertEqual(text.count("(T12 GOES AS FAR AS Z"), 3)
        found = events(text)
        threads = [event for event in found if event.kind == "THREAD"]
        self.assertEqual(len(threads), 3)
        # Every thread begins where the first did, at the same speed and depth: the control cuts in the same groove.
        self.assertEqual(len({(event.begin, event.speed, tuple(sorted(event.thread.items()))) for event in threads}), 1)
        ends = [event.end[1] * IN for event in threads]
        short = NOSE + self.past_tip(operation)
        self.assertAlmostEqual(ends[0], -25.0 + short, delta=0.002)
        self.assertAlmostEqual(ends[1], -50.0 + short, delta=0.002)
        # The last one goes as near the head as the tool can: it stops 0.1 mm in front of the shoulder.
        self.assertAlmostEqual(operation.FinalDepth.Value, -LENGTH + 0.1, places=6)
        self.assertAlmostEqual(ends[2], -LENGTH + 0.1 + self.past_tip(operation), delta=0.002)
        # Nothing is turned behind a section before its thread is cut.
        order = [(event.kind, min(event.begin[1], event.end[1]) * IN) for event in found if event.kind in ("TURN", "THREAD")]
        first_thread = next(index for index, (kind, _) in enumerate(order) if kind == "THREAD")
        self.assertGreaterEqual(min(z for _, z in order[:first_thread]), -25.0 - 1.0)

    def test_another_insert_finishes(self):
        finishing = add_tool(self.job, bit="vnmg_mvjnr", number=2)
        finishing.HorizFeed = "127 mm/min"
        operation = self.long_thread(sync=False)
        operation.FinishController = finishing
        operation.Proxy.sync(operation)
        self.document.recompute()
        self.assertEqual(re.findall(r"T(\d+) M06", self.post()), ["10", "2", "12"] * 3)
        self.assertIn("9 tool changes", operation.Proxy.summary(operation))

    def test_it_is_refused_until_its_steps_are_what_it_asks_for(self):
        operation = self.long_thread(sync=False)
        with self.assertRaisesRegex(RuntimeError, "it has 0 steps in the job and its settings ask for 8. Open it"):
            operation.Proxy.execute(operation)
        operation.Proxy.sync(operation)
        self.document.recompute()
        self.assertTrue(operation.Path.Commands)
        operation.SectionLength = 35.0
        self.assertIn("ask for 5", operation.Proxy.out_of_step(operation))
        with self.assertRaises(RuntimeError):
            operation.Proxy.execute(operation)
        self.assertEqual(operation.Path.Commands, [])
        kept = list(operation.Sections)[:3]
        operation.Proxy.sync(operation)
        self.assertEqual(self.kinds(operation), "RFTRF")
        self.assertEqual(list(operation.Sections)[:3], kept)  # set right, not made again
        self.assertEqual(len(self.job.Operations.Group), 6)
        self.assertEqual(round(kept[0].FinalDepth.Value, 6), -35.0)
        self.document.recompute()
        self.assertEqual(self.post().count("G138"), 2)

    def test_a_step_changed_by_hand_is_named(self):
        operation = self.long_thread()
        rough = operation.Sections[3]
        set_limit(rough, "FinalDepth", -40.0)
        self.assertIn("TurnLongThread 2 Rough is not set as it asks", operation.Proxy.out_of_step(operation))
        operation.Sections[2].Passes = 5
        operation.Proxy.sync(operation)
        self.assertEqual((round(rough.FinalDepth.Value, 6), operation.Sections[2].Passes), (-50.0, operation.Passes))

    def test_the_thread_itself_changes_every_partial_thread(self):
        operation = self.long_thread()
        operation.Proxy.setThread(operation, "Metric", 1.0)
        operation.Passes = 12
        self.assertNotEqual(operation.Proxy.out_of_step(operation), "")
        operation.Proxy.sync(operation)
        for child in operation.Sections:
            if kind_of(child) == "Thread":
                self.assertEqual((child.Pitch.Value, child.Passes), (1.0, 12))
                self.assertAlmostEqual(child.MinDiameter.Value, operation.MinDiameter.Value, places=6)

    def test_an_operation_put_before_the_thread_stays_there(self):
        operation = self.long_thread()
        groove = PathTurnGroove.Create("TurnGroove", parentJob=self.job)
        group = list(self.job.Operations.Group)
        group.remove(groove)
        group.insert(group.index(operation), groove)
        self.job.Operations.Group = group
        operation.SectionLength = 20.0
        operation.Proxy.sync(operation)
        self.assertEqual(list(self.job.Operations.Group), [*operation.Sections, groove, operation])

    def test_a_short_face_is_one_section(self):
        operation = self.long_thread(SectionLength=80.0)
        self.assertEqual(self.kinds(operation), "RF")
        self.assertIn("One section", operation.Proxy.summary(operation))
        self.document.recompute()
        self.assertEqual(self.post().count("G138"), 1)

    def test_what_cannot_be_is_said(self):
        operation = self.long_thread(sync=False)
        operation.SectionLength = 4.0
        with self.assertRaisesRegex(ValueError, "Section Length, 4.000 mm, is too short"):
            operation.Proxy.sync(operation)
        self.assertEqual(list(operation.Sections), [])
        operation.SectionLength = 25.0
        operation.Proxy.sync(operation)
        self.assertIn("A partial thread's tool stops 0.400 mm short of its section's end", operation.Proxy.summary(operation))

    def test_a_thread_too_near_the_bar_that_still_stands_is_refused(self):
        operation = self.long_thread()
        partial = operation.Sections[2]
        set_limit(partial, "FinalDepth", -25.3)  # into the bar that the second section has yet to turn down
        self.document.recompute()
        self.assertEqual(partial.Path.Commands, [])
        with self.assertRaisesRegex(RuntimeError, "The stock still stands .* above the thread face at Z .*, between "
                                                  "Axial Min and the start of the thread"):
            partial.Proxy.execute(partial)
