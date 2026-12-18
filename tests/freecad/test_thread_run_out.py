# SPDX-License-Identifier: LGPL-2.0-or-later
"""A thread that stops in solid material, short of a shoulder, with no relief at its end."""

import unittest

import FreeCAD
from jobs import MACHINE, add_tool, golden, make_job, open_fixture, set_limit, shipped_machine, turned
from Path.Post.Processor import PostProcessorFactory
from shapes import IN

from PathTurnScripts import PathTurnThread
from protolathe.converter import events

PITCH = IN / 12
PLAIN = "Face2"  # the fixture's 1.000 diameter, as machine test D3 leaves it


class ThreadRunOutTest(unittest.TestCase):
    """12 threads per inch on the X1.0 diameter of `thread_shoulder`, whose shoulder is at Z-0.75.

    The depths are typed, to try ends the face itself would not give.
    """

    def setUp(self):
        self.document = open_fixture("thread_shoulder")
        self.job, _ = make_job(self.document)
        turned(self.job)  # a thread is cut on a blank that is turned to size
        self.job.Machine = MACHINE
        self.controller = add_tool(self.job, bit="threading", number=12, TipRadius=0.25)  # mm
        self.controller.SpindleSpeed = 300

    def tearDown(self):
        FreeCAD.closeDocument(self.document.Name)

    def thread(self, final_depth, **settings):
        operation = PathTurnThread.Create("TurnThread", parentJob=self.job)
        operation.ToolController = self.controller
        operation.Proxy.addBase(operation, self.job.Model.Group[0], PLAIN)
        operation.Proxy.setThread(operation, "Imperial", PITCH, fit="3A")  # the class a 1.0000 blank is for
        set_limit(operation, "StartDepth", 0.25 * IN)
        set_limit(operation, "FinalDepth", final_depth * IN)
        operation.SpringPasses = 1
        for name, value in settings.items():
            setattr(operation, name, value)
        return operation

    def refusal(self, operation):
        with self.assertRaises(RuntimeError) as refused:
            operation.Proxy.execute(operation)
        self.assertEqual(operation.Path.Commands, [])
        return str(refused.exception)

    def post(self, operation):
        processor = PostProcessorFactory.get_post_processor(
            {"job": self.job, "operations": [operation]}, "prototrak")
        processor._machine = shipped_machine()
        ((_, text),) = processor.export2()
        return text

    def test_without_the_option_a_thread_needs_a_relief(self):
        operation = self.thread(-0.5)
        self.assertFalse(operation.EndsInMaterial)
        self.assertIn("relief", self.refusal(operation))
        with self.assertRaises(ValueError) as refused:
            self.post(operation)
        self.assertIn("nothing to post", str(refused.exception))

    def test_a_thread_that_stops_short_of_the_shoulder(self):
        operation = self.thread(-0.5, EndsInMaterial=True)
        operation.Proxy.execute(operation)
        text = self.post(operation)
        self.assertEqual(text, golden("thread_shoulder.CAM", text))
        self.assertIn("(T12 THREAD 1-12 UNF-3A: X1.0000 CUT TO X0.8912, TIP R0.0098, RUNS OUT AT Z-0.5000, "
                      "NO RELIEF)\r\n", text)
        self.assertIn("(1-12 UNF-3A: MAJOR 0.9886-1.0000, PITCH DIAMETER 0.9415-0.9459)\r\n", text)
        (thread,) = [event for event in events(text) if event.kind == "THREAD"]
        self.assertEqual((thread.begin, thread.end), ((1.0, 0.25), (1.0, -0.5)))
        self.assertEqual(thread.thread["pitch"], 0.0833)

    def test_the_run_out_must_not_reach_the_shoulder(self):
        # 0.01 in from the shoulder: the flank alone reaches 0.03 in past the end of the stroke.
        message = self.refusal(self.thread(-0.74, EndsInMaterial=True))
        self.assertIn("from a shoulder", message)

    def test_the_insert_must_clear_the_shoulder(self):
        # 0.1 in from the shoulder the run-out fits, but the insert is wider higher up.
        message = self.refusal(self.thread(-0.65, EndsInMaterial=True))
        self.assertIn("would hit the part", message)

    def test_a_square_infeed_needs_less_room(self):
        # At a plunge angle the control may carry the deepest passes past the end; square in, it cannot.
        refused = self.thread(-0.62, EndsInMaterial=True)
        self.refusal(refused)
        refused.Active = False  # or the next one has nothing to start from
        operation = self.thread(-0.62, EndsInMaterial=True, PlungeAngle=0)
        operation.Proxy.execute(operation)
        self.assertIn("A0.000 ", self.post(operation))

    def test_the_thread_must_end_on_the_part(self):
        message = self.refusal(self.thread(-1.5, EndsInMaterial=True))
        self.assertIn("not on the part", message)
