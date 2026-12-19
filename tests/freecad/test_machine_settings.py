# SPDX-License-Identifier: LGPL-2.0-or-later
"""What is not known about the control yet, set in the machine definition: what each setting changes."""

import unittest
from unittest.mock import patch

import FreeCAD
import Part
from jobs import MACHINE, add_tool, machine_with, make_job, open_fixture, shipped_machine, turned
from Path.Post.Processor import PostProcessorFactory
from shapes import IN

from PathTurnScripts import PathTurnFinish, PathTurnRough, PathTurnThread
from protolathe.converter import events


class MachineSettingsTest(unittest.TestCase):
    def setUp(self):
        self.document = None

    def tearDown(self):
        if self.document:
            FreeCAD.closeDocument(self.document.Name)

    def thread(self, fixture, diameter, tpi, mode="External", tip=0.25, **properties):
        self.document = open_fixture(fixture)
        job, _ = make_job(self.document)
        if mode == "External":
            turned(job)  # a thread is cut on a blank that is turned to size
        job.Machine = MACHINE
        controller = add_tool(job, bit="threading", number=12, Mode=mode, TipRadius=tip)
        operation = PathTurnThread.Create("TurnThread", parentJob=job)
        operation.ToolController = controller
        body = job.Model.Group[0]
        face = next(f"Face{number}" for number, face in enumerate(body.Shape.Faces, 1)
                    if isinstance(face.Surface, Part.Cylinder)
                    and abs(2 * face.Surface.Radius - diameter * IN) < 0.01)
        operation.Base = [(body, [face])]
        for name, value in properties.items():
            setattr(operation, name, value)
        operation.Proxy.setThread(operation, "Imperial", IN / tpi)
        self.document.recompute()
        return job, operation

    def post(self, job, **settings):
        processor = PostProcessorFactory.get_post_processor(job, "prototrak")
        processor._machine = shipped_machine()
        processor._machine.postprocessor_properties.update(settings)
        ((_, text),) = processor.export2()
        return text

    def test_whether_passes_run_past_the_end(self):
        _, operation = self.thread("thread_shoulder", 1.0, 12)
        limit, assumed = operation.FinalDepth.Value, operation.Proxy.stroke(operation)[1]
        with patch(*machine_with(thread_infeed_overruns=False)):
            operation.touch()
            self.document.recompute()
            self.assertLess(operation.Proxy.stroke(operation)[1], assumed)  # the thread may go nearer to the shoulder
        self.assertEqual(operation.FinalDepth.Value, limit)  # the tool goes as far either way

    def test_what_a_thread_in_material_ends_in(self):
        job, operation = self.thread("thread_shoulder", 1.0, 12)
        summary = operation.Proxy.face_summary
        self.assertIn("lets it fade out", summary(operation))  # what this control does
        with patch(*machine_with(thread_end="Not known")):
            self.assertIn("is not known", summary(operation))
        with patch(*machine_with(thread_end="Leaves a ring")):
            self.assertIn("leaves a ring of full depth", summary(operation))
        self.assertNotIn("RING", self.post(job))
        self.assertIn("NO RELIEF, A RING IS LEFT THERE", self.post(job, thread_end="Leaves a ring"))

    def test_which_way_an_inside_thread_pulls_out(self):
        job, operation = self.thread("thread_id", 0.876, 8, mode="Internal")
        self.assertIn("WHICH WAY THE TOOL PULLS OUT IS NOT PROVEN", self.post(job, internal_pull_out="Not known"))
        text = self.post(job)  # toward the axis, as machine test D6 showed; how far is not proven
        self.assertNotIn("WHICH WAY", text)
        self.assertIn("AIR RUN THIS THREAD FIRST: IT IS DEEPER THAN THE 0.0500 THE TOOL PULLS OUT", text)
        with patch(*machine_with(internal_pull_out="Away from the axis")), self.assertRaises(RuntimeError) as refused:
            operation.Proxy.execute(operation)
        self.assertIn("cannot cut internal threads", str(refused.exception))
        with self.assertRaises(ValueError):  # and nothing is left to post
            self.post(job)

    def test_how_far_an_outside_thread_pulls_out(self):
        job, operation = self.thread("thread_shoulder", 1.0, 12)
        depth = (1.0 * IN - operation.MinDiameter.Value) / 2 / IN
        self.assertGreater(depth, 0.05)
        warning = "AIR RUN THIS THREAD FIRST: IT IS DEEPER THAN THE 0.0500 THE TOOL PULLS OUT"
        self.assertIn(warning, self.post(job))  # the manual's number, until the lathe shows another
        self.assertIn("Air run it first", operation.Proxy.face_summary(operation))
        cut = [line for line in self.post(job).splitlines() if "G138" in line]
        clears = {"thread_pull_out_inch": round(depth + 0.001, 4)}
        self.assertNotIn("AIR RUN", self.post(job, **clears))
        self.assertEqual([line for line in self.post(job, **clears).splitlines() if "G138" in line], cut)
        with patch(*machine_with(**clears)):
            self.assertNotIn("Air run it first", operation.Proxy.face_summary(operation))
        # A bore's own number has no say outside.
        self.assertIn(warning, self.post(job, internal_pull_out_inch=0.2))

    def test_how_far_an_inside_thread_pulls_out(self):
        job, operation = self.thread("thread_id", 0.876, 8, mode="Internal")
        self.assertIn("AIR RUN", self.post(job, thread_pull_out_inch=0.2))  # nor an outside thread's in a bore
        usual = operation.Proxy.bore_cut(operation).at.x
        with patch(*machine_with(internal_pull_out_inch=0.1)):
            operation.Proxy.execute(operation)
            self.assertAlmostEqual(operation.Proxy.bore_cut(operation).at.x, usual - 0.05 * IN, places=6)
            self.assertNotIn("AIR RUN", self.post(job, internal_pull_out_inch=0.1))
        with patch(*machine_with(internal_pull_out_inch=0.01)):  # never nearer the wall than before
            self.assertAlmostEqual(operation.Proxy.bore_cut(operation).at.x, usual, places=6)

    def test_the_thread_cycle(self):
        job, _ = self.thread("thread_shoulder", 1.0, 12, SpringPasses=1)
        self.assertIn("G138", self.post(job))
        self.assertIn("G92", self.post(job, thread_cycle="G92"))

    def test_the_fed_approach(self):
        self.document = open_fixture("c2_profile")
        job, controller = make_job(self.document)
        job.Machine = MACHINE
        controller.HorizFeed = "127 mm/min"
        operation = PathTurnRough.Create("TurnRough", parentJob=job)
        operation.ToolController = controller
        operation.Proxy.execute(operation)
        usual = self.post(job)
        self.assertIn("Z0.0945", usual)  # the stock's face at 1 mm, 1 mm more and the 0.4 mm nose
        with patch(*machine_with(feed_in_inch=0.2)):
            operation.Proxy.execute(operation)  # roughing plans its passes with it
        self.assertIn("Z0.2551", self.post(job, feed_in_inch=0.2))

    def test_the_radius_check_can_be_turned_on(self):
        self.document = open_fixture("c2_profile")
        job, controller = make_job(self.document)
        job.Machine = MACHINE
        controller.HorizFeed = "127 mm/min"
        operation = PathTurnRough.Create("TurnRough", parentJob=job)
        operation.ToolController = controller
        operation.Proxy.execute(operation)
        self.assertEqual(self.post(job, radius_check=True).count("M00\r\n"), 1)
        tip = self.post(job, radius_check=True, g40_follows="Tool tip")  # such a control's readout would not show a wrong radius
        self.assertNotIn("M00\r\n", tip)
        self.assertIn("(NO STOP CHECKS R: ", tip)
        off = self.post(job)
        self.assertNotIn("M00", off)
        self.assertNotIn("DRO", off)

    def test_g40_after_every_pass(self):
        self.document = open_fixture("c2_profile")
        job, controller = make_job(self.document)
        job.Machine = MACHINE
        controller.HorizFeed = "127 mm/min"
        for module in (PathTurnRough, PathTurnFinish):
            operation = module.Create(module.__name__.split(".")[-1], parentJob=job)
            operation.ToolController = controller
            operation.Proxy.execute(operation)
        usual, every = self.post(job), self.post(job, g40_every_pass=True)
        self.assertGreater(every.count("G40 G00"), 10)
        self.assertEqual((usual.count("G40 G00"), usual.count("G41 G01")), (1, 1))  # roughing and finishing are one run
        self.assertNotIn("AIR RUN", usual)

        def cuts(text):
            return [(event.kind, event.begin, event.end, event.offset) for event in events(text)
                    if event.kind != "POSITION"]

        self.assertEqual(cuts(every), cuts(usual))

    def test_the_post_process_dialog_changes_it_for_one_file(self):
        self.document = open_fixture("c2_profile")
        job, controller = make_job(self.document)
        job.Machine = MACHINE
        controller.HorizFeed = "127 mm/min"
        operation = PathTurnRough.Create("TurnRough", parentJob=job)
        operation.ToolController = controller
        operation.Proxy.execute(operation)
        processor = PostProcessorFactory.get_post_processor(job, "prototrak")
        processor._machine = shipped_machine()
        processor.apply_configuration_bundle(overrides={"g40_every_pass": True})  # as the dialog does
        processor._bundle_applied = True
        self.assertGreater(processor.export2()[0][1].count("G40 G00"), 10)

    def test_a_setting_the_fork_does_not_know_is_refused(self):
        job, _ = self.thread("thread_shoulder", 1.0, 12)
        with self.assertRaises(ValueError) as refused:
            self.post(job, thread_end="Maybe")
        self.assertIn("Thread ending in material is one of", str(refused.exception))
