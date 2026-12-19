# SPDX-License-Identifier: LGPL-2.0-or-later
"""A thread that stops in solid material, short of a shoulder, with no relief at its end: its limit is typed."""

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

    def test_a_thread_that_stops_short_of_the_shoulder(self):
        # The tool may go to Z-0.7, 0.05 in front of the shoulder. It is 8 mm wide, so its tip stops 4 mm short
        # of that, and 0.782 mm more for the deepest passes, which may run that far past the end.
        operation = self.thread(-0.7)
        operation.Proxy.execute(operation)
        text = self.post(operation)
        self.assertEqual(text, golden("thread_shoulder.CAM", text))
        self.assertIn("(T12 THREAD 1-12 UNF-3A: X1.0000 CUT TO X0.8912, TIP R0.0098, RUNS OUT AT Z-0.5117, "
                      "NO RELIEF)\r\n", text)
        self.assertIn("(T12 ZERO: TOUCH ITS CHUCK SIDE ON THE FACE, SET Z +0.1575)\r\n(T12 GOES AS FAR AS Z-0.7000)\r\n", text)
        self.assertIn("(1-12 UNF-3A: MAJOR 0.9886-1.0000, PITCH DIAMETER 0.9415-0.9459)\r\n", text)
        (thread,) = [event for event in events(text) if event.kind == "THREAD"]
        self.assertEqual((thread.begin, thread.end), ((1.0, 0.5), (1.0, -0.5117)))  # three pitches in front of Z0.25
        self.assertEqual(thread.thread["pitch"], 0.0833)

    def test_the_tool_may_go_right_up_to_the_shoulder_and_not_into_it(self):
        near = self.thread(-0.749)
        near.Proxy.execute(near)
        self.assertTrue(near.Path.Commands)
        near.Active = False  # or the next one has its cut to start from
        for limit in (-0.75, -0.76, -1.5):
            operation = self.thread(limit)
            message = self.refusal(operation)
            self.assertIn("The part stands 3.810 mm above the thread face at Z -19.050 mm", message)
            operation.Active = False

    def test_a_square_infeed_ends_nearer_the_limit(self):
        # At a plunge angle the control may carry the deepest passes past the end; square in, it cannot.
        angled = self.thread(-0.7)
        angled.Proxy.execute(angled)
        angled.Active = False
        operation = self.thread(-0.7, PlungeAngle=0)
        operation.Proxy.execute(operation)
        self.assertAlmostEqual(operation.Proxy.stroke(operation)[1] / IN, -0.7 + 4.0 / IN, places=6)
        self.assertAlmostEqual(angled.Proxy.stroke(angled)[1] / IN, -0.7 + 4.782 / IN, places=4)
        self.assertIn("A0.000 ", self.post(operation))
