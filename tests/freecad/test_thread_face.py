# SPDX-License-Identifier: LGPL-2.0-or-later
"""A thread is cut on a selected face: its diameter, start and end come from the model."""

import os
import tempfile
import unittest

import FreeCAD
import Part
from jobs import MACHINE, add_tool, golden, make_job, open_fixture, set_limit, shipped_machine, turned
from Path.Post.Processor import PostProcessorFactory
from shapes import IN

from PathTurnScripts import PathTurnFinish, PathTurnThread
from protolathe.thread_limits import limits
from protolathe.threads import basic_minor

BLANK, RELIEF_FLOOR, CHAMFER = "Face3", "Face5", "Face2"  # of thread_od
PLAIN = "Face2"  # of thread_shoulder: the 1.000 diameter up to the shoulder


class ThreadFaceTest(unittest.TestCase):
    def setUp(self):
        self.document = None

    def tearDown(self):
        if self.document is not None:
            FreeCAD.closeDocument(self.document.Name)

    def thread(self, fixture, face=None, tpi=None, fit=None, tip=None, **settings):
        """A Thread operation on the fixture, on a face of its model if one is named.

        The thread defaults to the fixture's: 1-8 UNC-2A on thread_od, whose blank is 0.9905, and
        1-12 UNF-3A on thread_shoulder, whose blank is 1.0000. The insert's tip radius, in mm,
        defaults to one made for that pitch.
        """
        shoulder = fixture == "thread_shoulder"
        tpi, fit = tpi or (12 if shoulder else 8), fit or ("3A" if shoulder else "2A")
        self.document = open_fixture(fixture)
        self.job, _ = make_job(self.document)
        turned(self.job)  # a thread is cut on a blank that is turned to size
        self.job.Machine = MACHINE
        controller = add_tool(self.job, bit="threading", number=12, TipRadius=tip or (0.25 if shoulder else 0.4))
        controller.SpindleSpeed = 300
        operation = PathTurnThread.Create("TurnThread", parentJob=self.job)
        operation.ToolController = controller
        for name, value in settings.items():
            setattr(operation, name, value)
        if face:
            operation.Proxy.addBase(operation, self.job.Model.Group[0], face)
        operation.Proxy.setThread(operation, "Imperial", IN / tpi, fit=fit)
        return operation

    def depths(self, operation):
        operation.Proxy.execute(operation)
        return operation.StartDepth.Value / IN, operation.FinalDepth.Value / IN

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

    def test_the_face_gives_the_stroke(self):
        operation = self.thread("thread_od", BLANK)
        start, final = self.depths(operation)
        self.assertAlmostEqual(start, 0.375, places=6)  # three pitches before the chamfer meets the insert
        # The middle of the relief is Z-1.2213. The insert stops short of it, to clear the shoulder at
        # Z-1.375 even if the deepest passes run 0.043 past the end.
        self.assertAlmostEqual(final, -1.1991, places=4)
        text = self.post(operation)
        self.assertEqual(text, golden("thread_od_face.CAM", text))
        self.assertIn("G138 XB+0.9905A ZB+0.3750A XM+0.8366A XE+0.9905A ZE-1.1991A PI0.1250 ", text)
        self.assertIn("(T12 THREAD 1-8 UNC-2A: X0.9905 CUT TO X0.8366, TIP R0.0157)\r\n", text)
        self.assertIn("(1-8 UNC-2A: MAJOR 0.9830-0.9980, PITCH DIAMETER 0.9100-0.9168)\r\n", text)

    def test_a_thread_ends_in_the_middle_of_its_relief(self):
        # Fed straight in, no pass runs past the end, and the middle of the relief clears the shoulder.
        final = self.depths(self.thread("thread_od", BLANK, PlungeAngle=0))[1]
        self.assertAlmostEqual(final, -1.2213, places=4)

    def test_a_relief_too_narrow_for_the_insert(self):
        # At 75 degrees the passes are taken to run 0.28 past the end: more than the relief has.
        message = self.refusal(self.thread("thread_od", BLANK, PlungeAngle=75))
        self.assertIn("too narrow", message)

    def test_the_run_in_is_a_setting(self):
        self.assertAlmostEqual(self.depths(self.thread("thread_od", BLANK, RunIn=2.0))[0], 0.25, places=6)

    def test_a_typed_depth_replaces_the_face_s(self):
        operation = self.thread("thread_od", BLANK)
        set_limit(operation, "FinalDepth", -1.15 * IN)
        start, final = self.depths(operation)
        self.assertAlmostEqual(start, 0.375, places=6)
        self.assertAlmostEqual(final, -1.15, places=6)

    def test_the_class_and_the_tip_set_the_depth(self):
        # The face is the major diameter. The minor is cut for the middle of the class's pitch diameter:
        # a sharp V of 0.866 pitch under it, less twice the tip's radius.
        operation = self.thread("thread_od", BLANK)
        self.depths(operation)
        self.assertAlmostEqual(operation.MaxDiameter.Value, 0.9905 * IN, places=6)
        self.assertAlmostEqual(operation.MinDiameter.Value / IN, 0.9134 - 0.108253 + 2 * 0.4 / IN, places=4)
        summary = operation.Proxy.face_summary(operation)
        self.assertIn("1-8 UNC-2A: major", summary)
        self.assertNotIn("takes a blank of", summary)
        tighter = self.thread("thread_od", BLANK, fit="3A")  # its pitch diameter is 0.9137 to 0.9188
        self.depths(tighter)
        self.assertAlmostEqual(tighter.MinDiameter.Value / IN, 0.91625 - 0.108253 + 2 * 0.4 / IN, places=4)

    def test_a_sharper_insert_cuts_deeper_and_needs_a_deeper_relief(self):
        # The bundled tool's 0.05 mm tip goes to 0.8091, under the relief's 0.82 floor.
        message = self.refusal(self.thread("thread_od", BLANK, tip=0.05))
        self.assertIn("no relief behind it deeper than the thread", message)
        self.assertIn("minor diameter of 20.5", message)

    def test_only_a_threading_tool_cuts_a_thread(self):
        self.document = open_fixture("thread_od")
        job, turning = make_job(self.document)
        finish = PathTurnFinish.Create("TurnFinish", parentJob=job)
        self.assertEqual(finish.ToolController, turning)
        grooving, bar = add_tool(job, bit="grooving", number=3), add_tool(job, bit="ccmt_sclcr_bar", number=4)
        none = PathTurnThread.Create("None", parentJob=job)  # FreeCAD offers it the tool of the operation before
        self.assertIsNone(none.ToolController)
        threading = add_tool(job, bit="threading", number=12)
        operation = PathTurnThread.Create("TurnThread", parentJob=job)
        self.assertEqual(operation.ToolController, threading)
        for controller in (turning, grooving, bar):
            self.assertFalse(operation.Proxy.isToolSupported(operation, controller.Tool), controller.Label)
        self.assertFalse(finish.Proxy.isToolSupported(finish, threading.Tool))
        self.assertFalse(finish.Proxy.isToolSupported(finish, grooving.Tool))

    def test_a_thread_left_with_a_turning_insert_says_so(self):
        # As a document saved before the tool was checked has it. The insert's radius is a catalogue entry, not a number.
        self.document = open_fixture("thread_od")
        job, _ = make_job(self.document)
        add_tool(job, bit="threading", number=12)
        operation = PathTurnThread.Create("TurnThread", parentJob=job)
        operation.ToolController = add_tool(job, bit="wnmg_mwlnr", number=2)
        operation.Proxy.addBase(operation, job.Model.Group[0], "Face3")
        operation.Proxy.setThread(operation, "Imperial", IN / 8)
        with self.assertRaises(RuntimeError) as refused:
            operation.Proxy.execute(operation)
        self.assertIn("T2, WNMG in MWLNR, is not a threading tool", str(refused.exception))
        self.assertIn("is not a threading tool", operation.Proxy.face_summary(operation))
        self.assertFalse(operation.Path.Commands)  # nothing to post

    def test_the_class_list_says_which_way_a_diameter_is_off(self):
        fault = PathTurnThread.blank_fault
        for inside, fit, word in ((False, "2A", "face"), (True, "2B", "bore")):
            held = limits("Imperial", "1", IN / 8, fit)
            low, high = held.minor if inside else held.major
            for diameter in (low, high, (low + high) / 2):
                self.assertEqual(fault(diameter, held, inside), "")
            self.assertEqual(fault(high + 0.001, held, inside), f"{word} too large")
            self.assertEqual(fault(low - 0.001, held, inside), f"{word} too small")

    def test_a_face_outside_the_class_is_warned_of_and_posted(self):
        # A 1.0000 blank is over 1-12 UNF-2A's largest major diameter, 0.9982.
        operation = self.thread("thread_shoulder", PLAIN, fit="2A", EndsInMaterial=True)
        self.depths(operation)
        self.assertIn("1-12 UNF-2A takes a blank of", operation.Proxy.face_summary(operation))
        text = self.post(operation)
        self.assertIn("(1-12 UNF-2A: MAJOR 0.9868-0.9982, PITCH DIAMETER 0.9382-0.9441)\r\n", text)
        self.assertIn("(X1.0000 IS OUTSIDE THE MAJOR LIMITS)\r\n", text)
        self.assertIn("G138 XB+1.0000A ", text)

    def test_another_face_gives_another_thread(self):
        operation = self.thread("thread_od", BLANK)
        operation.Base = [(self.job.Model.Group[0], (RELIEF_FLOOR,))]
        self.assertAlmostEqual(operation.MaxDiameter.Value, 0.82 * IN, places=6)
        self.assertIn("13/16-8 UNS-2A", operation.Proxy.face_summary(operation))  # the size nearest 0.82

    def test_a_special_thread(self):
        # A size and a pitch of no standard series, typed: 0.990-10 on the 0.9905 blank is a UNS thread.
        operation = self.thread("thread_od", BLANK, tpi=10)
        operation.Proxy.setThread(operation, "Imperial", size="0.99")
        self.depths(operation)
        self.assertIn("(T12 THREAD 0.9900-10 UNS-2A: X0.9905 CUT TO X", self.post(operation))
        operation.Proxy.setThread(operation, "Imperial", size="one inch")
        self.assertIn("not a size of Imperial thread", self.refusal(operation))

    def test_a_metric_thread(self):
        operation = self.thread("thread_od", BLANK)
        operation.Proxy.setThread(operation, "Metric", 3.0, size="M25", fit="6g")  # a special: M25 x 3
        self.depths(operation)
        text = self.post(operation)
        self.assertIn("(T12 THREAD M25 x 3-6g: X0.9905 CUT TO X", text)
        self.assertIn(" PI0.1181 ", text)

    def test_a_thread_needs_a_face(self):
        operation = self.thread("thread_od")
        self.assertIn("Select the face to thread", self.refusal(operation))
        self.assertEqual(operation.Proxy.face_summary(operation), "")

    def test_only_a_cylinder_about_the_axis_is_taken(self):
        operation = self.thread("thread_od", CHAMFER)
        self.assertEqual(operation.Base, [])
        self.assertEqual(operation.Proxy.face_summary(operation), "")
        with self.assertRaises(ValueError):
            PathTurnThread.thread_face(Part.makeCylinder(5, 10, FreeCAD.Vector(3, 0, 0)), "Face1")  # off the axis

    def test_a_custom_thread_is_cut_to_the_minor_diameter_typed(self):
        operation = self.thread("thread_shoulder", PLAIN, EndsInMaterial=True)
        operation.Proxy.setThread(operation, "Custom")
        operation.Pitch = IN / 11.5
        operation.MinDiameter = 0.9 * IN
        self.depths(operation)
        text = self.post(operation)
        self.assertIn("G138 XB+1.0000A ZB+0.2609A XM+0.9000A XE+1.0000A ", text)
        self.assertIn(" PI0.0870 ", text)
        self.assertIn("(T12 THREAD 11.5 TPI: X1.0000 CUT TO X0.9000, RUNS OUT AT Z", text)
        operation.MinDiameter = 1.2 * IN  # no minor diameter: the depth of the 60 degree form
        self.depths(operation)
        self.assertAlmostEqual(operation.MinDiameter.Value, basic_minor(1.0 * IN, IN / 11.5), places=6)

    def test_the_face_replaces_a_diameter_held_by_an_expression(self):
        operation = self.thread("thread_shoulder", PLAIN, EndsInMaterial=True)
        operation.setExpression("MaxDiameter", "24 mm")
        self.document.recompute()
        self.depths(operation)
        self.assertNotIn("MaxDiameter", dict(operation.ExpressionEngine))
        self.assertAlmostEqual(operation.MaxDiameter.Value, 1.0 * IN, places=6)

    def test_a_thread_on_a_face_needs_a_pitch(self):
        operation = self.thread("thread_shoulder", PLAIN)
        operation.Pitch = 0
        self.assertIn("Choose the thread's pitch", self.refusal(operation))
        operation.Pitch = 40  # mm, on a 25.4 mm face
        self.assertIn("too coarse", self.refusal(operation))

    def test_a_thread_is_cut_on_one_face(self):
        operation = self.thread("thread_od", BLANK)
        operation.Base = [(self.job.Model.Group[0], (BLANK, RELIEF_FLOOR))]
        self.assertIn("one face", self.refusal(operation))

    def test_with_no_relief_the_option_is_asked_for(self):
        message = self.refusal(self.thread("thread_shoulder", PLAIN))
        self.assertIn("Ends In Material", message)

    def test_with_no_relief_the_thread_stops_short_of_the_shoulder(self):
        operation = self.thread("thread_shoulder", PLAIN, EndsInMaterial=True)
        start, final = self.depths(operation)
        self.assertAlmostEqual(start, 0.25, places=6)
        # The shoulder is at Z-0.75 and stands 0.15 above the thread: the insert is 0.124 wide there, and
        # the deepest passes may run 0.031 past the end.
        self.assertAlmostEqual(final, -0.5916, places=4)
        self.assertIn(", RUNS OUT AT Z-0.5916, NO RELIEF)", self.post(operation))
        square = self.thread("thread_shoulder", PLAIN, EndsInMaterial=True, PlungeAngle=0)
        self.assertAlmostEqual(self.depths(square)[1], -0.6224, places=4)

    def test_the_depths_follow_the_model(self):
        operation = self.thread("thread_shoulder", PLAIN, EndsInMaterial=True)
        before = self.depths(operation)[1]
        sketch = self.document.getObject("Profile")
        shoulder = 2  # the sketch's third line; move it from Z-0.75 to Z-1.0
        sketch.moveGeometry(shoulder, 1, FreeCAD.Vector(0.5 * IN, -1.0 * IN, 0))
        sketch.moveGeometry(shoulder, 2, FreeCAD.Vector(0.65 * IN, -1.0 * IN, 0))
        self.document.recompute()
        turned(self.job)  # the blank is turned to the model as it is now
        self.assertAlmostEqual(self.job.Model.Group[0].Shape.getElement(PLAIN).BoundBox.ZMin, -1.0 * IN, places=6)
        self.assertAlmostEqual(self.depths(operation)[1], before - 0.25, places=6)

    def test_the_face_is_kept_in_a_saved_document(self):
        operation = self.thread("thread_od", BLANK)
        expected, name = self.depths(operation), operation.Name
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "saved.FCStd")
            self.document.saveAs(path)
            FreeCAD.closeDocument(self.document.Name)
            self.document = FreeCAD.openDocument(path)
        operation = self.document.getObject(name)
        self.assertEqual([names for _, names in operation.Base], [(BLANK,)])
        self.assertEqual(self.depths(operation), expected)

    def test_an_operation_saved_before_threads_took_a_face(self):
        operation = self.thread("thread_od")
        operation.removeProperty("Base")
        operation.Proxy.onDocumentRestored(operation)
        self.assertEqual(operation.Base, [])
        self.assertIn("Select the face to thread", self.refusal(operation))
        operation.Proxy.addBase(operation, self.job.Model.Group[0], BLANK)
        self.assertAlmostEqual(self.depths(operation)[0], 0.375, places=6)
