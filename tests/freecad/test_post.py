# SPDX-License-Identifier: LGPL-2.0-or-later
"""The ProtoTRAK post processor, driven the way FreeCAD's Post Process command drives it."""

import unittest

import FreeCAD
import Path
from jobs import MACHINE, add_tool, golden, make_job, open_fixture, set_limit, shipped_machine, turned
from Path.Post.Processor import PostProcessorFactory
from shapes import IN

from PathTurnScripts import PathTurnFinish, PathTurnThread
from protolathe.converter import events


class PostTest(unittest.TestCase):
    def setUp(self):
        self.document = None

    def tearDown(self):
        if self.document:
            FreeCAD.closeDocument(self.document.Name)

    def job(self, fixture):
        self.document = open_fixture(fixture)
        job, controller = make_job(self.document)
        if fixture == "thread_od":
            turned(job)  # a thread is cut on a blank that is turned to size, its relief included
        job.Machine = MACHINE
        controller.HorizFeed = "127 mm/min"  # 5 in/min
        return job, controller

    def finish(self, job, controller, final_depth=None, execute=True):
        operation = PathTurnFinish.Create("TurnFinish", parentJob=job)
        operation.ToolController = controller
        if final_depth is not None:
            set_limit(operation, "FinalDepth", final_depth * IN)
        if execute:
            operation.Proxy.execute(operation)
        return operation

    def thread(self, job, final_depth=-1.345, execute=True):
        """8 threads per inch on the blank of thread_od, with tool 12 at 300 RPM.

        Axial Min is typed: the tool may go to the back of the relief's floor, so its tip ends in the relief.
        """
        controller = add_tool(job, bit="threading", number=12, TipRadius=0.4)  # mm: an insert made for this pitch
        controller.SpindleSpeed = 300
        operation = PathTurnThread.Create("TurnThread", parentJob=job)
        operation.ToolController = controller
        operation.Proxy.addBase(operation, job.Model.Group[0], "Face3")
        operation.Proxy.setThread(operation, "Imperial", IN / 8)
        set_limit(operation, "FinalDepth", final_depth * IN)
        operation.SpringPasses = 1
        if execute:
            operation.Proxy.execute(operation)
        return operation

    def post(self, job, operations=None):
        """Sections as the Post Process dialog gets them."""
        target = {"job": job, "operations": operations} if operations else job
        processor = PostProcessorFactory.get_post_processor(target, "prototrak")
        processor._machine = shipped_machine()
        return processor, processor.export2()

    def test_precision_follows_the_post_process_options(self):
        job, controller = self.job("c2_profile")
        self.finish(job, controller)
        controller.TurnFeedMode = "Per revolution"
        controller.TurnFeedPerRev = 0.004 * IN

        def posted(units=None, **precision):
            processor = PostProcessorFactory.get_post_processor(job, "prototrak")
            processor._machine = shipped_machine()
            if units:
                processor._machine.output.units = type(processor._machine.output.units)(units)
            for name, value in precision.items():  # what the dialog's Options tab changes
                setattr(processor._machine.output.precision, name, value)
            return processor.export2()[0][1]

        text = posted()  # the machine definition's default: four decimals
        self.assertIn("G01 X0.6000\r\n", text)
        self.assertIn("F0.0040\r\n", text)
        coarse = posted(axis=3, feed=3)
        self.assertIn("G01 X0.600\r\n", coarse)
        self.assertIn("G02 X1.000 Z-0.200 I0.000 K-0.200\r\n", coarse)
        self.assertIn("F0.004\r\n", coarse)
        with self.assertRaises(ValueError) as refused:  # more than the control reads
            posted(axis=5)
        self.assertIn("reads up to 4 decimals in inch", str(refused.exception))
        with self.assertRaises(ValueError) as refused:  # four decimals are too many for mm
            posted(units="metric")
        self.assertIn("reads up to 3 decimals in mm", str(refused.exception))
        self.assertIn("G01 X15.240\r\n", posted(units="metric", axis=3, feed=3))

    def test_a_finish_stored_by_an_older_version_posts_the_same(self):
        import json

        job, controller = self.job("c2_profile")
        self.finish(job, controller)
        processor = PostProcessorFactory.get_post_processor(job, "prototrak")
        processor._machine = shipped_machine()
        now = processor.export2()[0][1]
        finish = next(op for op in job.Operations.Group if hasattr(op, "FinishProgram"))
        stored = json.loads(finish.FinishProgram)
        (cut,) = stored.pop("cuts")
        stored.update(version=2, **cut)
        finish.FinishProgram = json.dumps(stored)
        self.assertEqual(processor.export2()[0][1], now)
        stored.update(version=1, compensation={"left": "G41", "right": "G42"}[stored.pop("side")])
        finish.FinishProgram = json.dumps(stored)
        self.assertEqual(processor.export2()[0][1], now)

    def test_the_duplicate_options_shorten_the_blocks(self):
        job, controller = self.job("c2_profile")
        self.finish(job, controller)

        def posted(commands, parameters):
            processor = PostProcessorFactory.get_post_processor(job, "prototrak")
            processor._machine = shipped_machine()
            processor._machine.output.duplicates.commands = commands
            processor._machine.output.duplicates.parameters = parameters
            return processor.export2()[0][1]

        self.assertIn("G01 X0.6000 Z0.0000\r\n", posted(True, True))
        self.assertIn("G01 X0.6000\r\n", posted(True, False))
        self.assertRegex(posted(False, False), r"N\d+ X0.6000\r\n")
        shipped = shipped_machine().output.duplicates
        self.assertEqual((shipped.commands, shipped.parameters), (True, False))

    def test_block_numbers_follow_the_post_process_options(self):
        job, controller = self.job("c2_profile")
        self.finish(job, controller)
        _, ((_, text),) = self.post(job)  # the machine definition's default: on, from 10 by 10
        blocks = [line for line in text.split("\r\n") if line and not line.startswith(("(", "%"))]
        self.assertEqual([block.split()[0] for block in blocks[:3]], ["N10", "N20", "N30"])

        def posted(**formatting):
            processor = PostProcessorFactory.get_post_processor(job, "prototrak")
            processor._machine = shipped_machine()
            for name, value in formatting.items():  # what the dialog's Options tab changes
                setattr(processor._machine.output.formatting, name, value)
            return processor.export2()[0][1]

        plain = posted(line_numbers=False)
        self.assertFalse(any(line.startswith("N") for line in plain.split("\r\n")))
        self.assertIn("\r\nG98 G40\r\nG20\r\nT10 M06\r\n", plain)
        self.assertEqual(plain, "\r\n".join(
            line.split(" ", 1)[1] if line.startswith("N") else line for line in text.split("\r\n")))
        stepped = posted(line_number_start=100, line_increment=5)
        self.assertIn("\r\nN100 G98 G40\r\nN105 G20\r\nN110 T10 M06\r\n", stepped)

    def test_freecad_finds_the_post_through_package_xml(self):
        self.assertTrue(any(path.rstrip("/").endswith("posts") and "TurningAddon" in path
                            for path in Path.Preferences.searchPathsPost()))
        self.assertEqual(shipped_machine().postprocessor_file_name, "prototrak")

    def test_finish_and_thread_in_one_program(self):
        job, controller = self.job("thread_od")
        self.finish(job, controller, final_depth=-1.0)
        controller.TurnFeedMode = "Per revolution"  # the addon adds these once an operation uses the controller
        controller.TurnFeedPerRev = 0.1  # mm
        controller.TurnSpindleMode = "CSS"
        controller.TurnSurfaceSpeed = 120.0  # m/min
        controller.TurnMaxSpindleSpeed = 2500
        self.thread(job)
        processor, sections = self.post(job)
        self.assertEqual(processor.get_file_extension(), "CAM")
        ((name, text),) = sections
        self.assertEqual(name, "allitems")
        self.assertEqual(text, golden("thread_od.CAM", text))

        found = events(text)
        kinds = [event.kind for event in found]
        # In, the finishing pass, out, beside the thread, to it, the thread, and out beside the stock.
        self.assertEqual(kinds, ["POSITION", "POSITION", "TURN", "TURN", "TURN", "TURN", "POSITION", "POSITION",
                                 "POSITION", "POSITION", "THREAD", "POSITION"])
        cuts = [event for event in found if event.kind == "TURN"]
        self.assertTrue(all(event.offset == "LEFT" and event.tool == 10 for event in cuts))
        self.assertTrue(cuts[0].surface_speed and cuts[0].feed_per_rev)
        self.assertEqual(cuts[0].speed, 394)  # 120 m/min in ft/min
        self.assertAlmostEqual(cuts[0].feed, 0.0039)
        self.assertEqual(cuts[-1].end, (0.9905, -1.0))  # the thread blank, as modelled
        (thread,) = [event for event in found if event.kind == "THREAD"]
        # It begins three pitches in front of the face, and its tip stops 5.105 mm short of where the tool may go.
        self.assertEqual((thread.begin, thread.end), ((0.9905, 0.305), (0.9905, -1.144)))
        # 1-8 UNC-2A: the middle of its pitch diameter is 0.9134, a sharp V of 0.1083 under that is 0.8051,
        # and the 0.0157 tip stops twice its radius short of the sharp point.
        self.assertEqual(thread.thread, {"pitch": 0.125, "passes": 8, "spring_passes": 1, "plunge_angle": 29.5,
                                         "side": "OUTSIDE", "starts": 1, "minor": 0.8366})
        self.assertEqual((thread.tool, thread.speed), (12, 300))

    def test_surface_speed_unit_follows_the_machine(self):
        # Shown and entered in surface feet per minute on an inch machine; stored in m/min either way.
        job, controller = self.job("c2_profile")
        self.finish(job, controller)
        self.assertEqual(controller.TurnSurfaceSpeedUnit, "ft/min")
        self.assertEqual(controller.getEnumerationsOfProperty("TurnSurfaceSpeedUnit"), ["m/min", "ft/min"])
        controller.TurnSpindleMode = "CSS"
        controller.TurnSurfaceSpeed = 121.92  # what entering 400 ft/min stores
        _, ((_, text),) = self.post(job)
        self.assertIn("G96 S400 M03", text)

        other, metric = make_job(self.document)  # a job with no machine chosen
        operation = PathTurnFinish.Create("TurnFinish2", parentJob=other)
        operation.ToolController = metric
        operation.Proxy.execute(operation)
        self.assertEqual(metric.TurnSurfaceSpeedUnit, "m/min")

    def test_feed_per_revolution_needs_a_value(self):
        job, controller = self.job("c2_profile")
        self.finish(job, controller)
        controller.TurnFeedMode = "Per revolution"
        with self.assertRaises(ValueError) as refused:
            self.post(job)
        self.assertIn("feed per revolution", str(refused.exception))
        controller.TurnFeedPerRev = 0.004 * IN
        _, ((_, text),) = self.post(job)
        self.assertIn("G99 G40\r\n", text)
        self.assertIn("G41 G01 Z0.0000 F0.0040\r\n", text)
        self.assertEqual(text.count(" F"), 1)  # once: it does not change

    def test_missing_speed_or_feed_names_the_tool_controller(self):
        job, controller = self.job("c2_profile")
        self.finish(job, controller)
        controller.HorizFeed = 0
        controller.SpindleSpeed = 0
        with self.assertRaises(ValueError) as refused:
            self.post(job)
        self.assertIn("set a spindle speed", str(refused.exception))
        self.assertIn(f"{controller.Label}: set", str(refused.exception))
        controller.TurnSpindleMode = "CSS"
        controller.TurnSurfaceSpeed = 121.92
        with self.assertRaises(ValueError) as refused:
            self.post(job)
        self.assertIn("set a feed per minute", str(refused.exception))
        controller.TurnFeedMode = "Per revolution"
        controller.TurnFeedPerRev = 0.004 * IN
        _, ((_, text),) = self.post(job)  # constant surface speed and feed per revolution need nothing else
        self.assertIn("G96 S400 M03\r\n", text)
        self.assertIn("F0.0040\r\n", text)

    def test_a_thread_needs_a_fixed_rpm(self):
        job, controller = self.job("thread_od")
        self.finish(job, controller, final_depth=-1.0)
        thread = self.thread(job)
        thread.ToolController.SpindleSpeed = 0
        with self.assertRaises(ValueError) as refused:
            self.post(job, [thread])
        self.assertIn("A thread is cut at a fixed RPM", str(refused.exception))

    def test_fixed_rpm_and_feed_per_minute(self):
        job, controller = self.job("c2_profile")
        self.finish(job, controller)
        _, ((_, text),) = self.post(job)
        self.assertEqual(text, golden("c2_profile.CAM", text))
        first = events(text)[2]
        self.assertEqual((first.surface_speed, first.speed, first.feed_per_rev, first.feed), (False, 600, False, 5.0))
        self.assertIn("(T10 NOSE R0.0157 G41 OD)\r\n", text)

    def test_only_the_operations_selected_in_the_dialog(self):
        job, controller = self.job("thread_od")
        finish = self.finish(job, controller, final_depth=-1.0)
        self.thread(job)
        _, ((_, text),) = self.post(job, [finish])
        self.assertNotIn("G138", text)
        self.assertEqual(text.count("M06"), 1)

    def test_split_output_gives_one_file_per_tool(self):
        job, controller = self.job("thread_od")
        self.finish(job, controller, final_depth=-1.0)
        self.thread(job)
        job.SplitOutput = True
        job.OrderOutputBy = "Tool"
        _, sections = self.post(job)
        self.assertEqual(len(sections), 2)
        self.assertIn("G41", sections[0][1])
        self.assertNotIn("G138", sections[0][1])
        self.assertIn("G138", sections[1][1])
        for _, text in sections:
            self.assertTrue(text.endswith("M30\r\n%\r\n") and text.count("M06") == 1)

    def test_every_line_ends_with_carriage_return_and_line_feed(self):
        job, controller = self.job("c2_profile")
        self.finish(job, controller)
        _, ((_, text),) = self.post(job)
        self.assertEqual(text.count("\r\n"), text.count("\n"))
        self.assertEqual(text.count("\r\n"), text.count("\r"))
        self.assertTrue(text.endswith("%\r\n"))

    def test_the_post_process_dialog_gets_plain_line_feeds(self):
        # The dialog writes the file with the computer's own line ends: CR LF only on Windows.
        job, controller = self.job("c2_profile")
        self.finish(job, controller)
        processor = PostProcessorFactory.get_post_processor(job, "prototrak")
        processor._machine = shipped_machine()
        processor._dialog_handled = True  # what the dialog sets before it asks for the text
        ((_, text),) = processor.export2()
        self.assertNotIn("\r", text)
        finished = text.replace("\n", "\r\n")
        self.assertEqual(finished, golden("c2_profile.CAM", finished))

    def test_exactly_one_work_coordinate_system(self):
        # FreeCAD lists the operations once per system; the file itself carries none.
        job, controller = self.job("c2_profile")
        self.finish(job, controller)
        _, ((_, text),) = self.post(job)
        self.assertNotIn("G54", text)
        for fixtures in ([], ["G54", "G55"]):
            job.Fixtures = fixtures
            with self.assertRaises(ValueError) as refused:
                self.post(job)
            self.assertIn("work coordinate system", str(refused.exception))

    def test_a_feed_the_control_cannot_take_is_refused(self):
        job, controller = self.job("c2_profile")
        controller.HorizFeed = "6000 mm/min"  # 236 in/min; the control stops at 99.9
        self.finish(job, controller)
        with self.assertRaises(ValueError) as refused:
            self.post(job)
        self.assertIn("feed", str(refused.exception))

    def test_a_failed_finish_is_not_posted(self):
        job, controller = self.job("c2_profile")
        controller.Tool.Rotation = 135  # the insert points at the chuck
        self.document.recompute()
        operation = self.finish(job, controller, execute=False)
        with self.assertRaises(RuntimeError):
            operation.Proxy.execute(operation)
        with self.assertRaises(ValueError) as refused:
            self.post(job)
        self.assertIn("nothing to post", str(refused.exception))

    def test_a_thread_that_fails_its_own_check_is_not_posted(self):
        # Sent to Z-1.376, the tool would go into the shoulder at Z-1.375.
        job, controller = self.job("thread_od")
        self.finish(job, controller, final_depth=-1.0)
        operation = self.thread(job, final_depth=-1.376, execute=False)
        with self.assertRaises(RuntimeError):
            operation.Proxy.execute(operation)
        with self.assertRaises(ValueError) as refused:
            self.post(job)
        self.assertIn("nothing to post", str(refused.exception))

    def test_a_thread_with_no_face_is_refused(self):
        job, _controller = self.job("thread_od")
        tool = add_tool(job, bit="threading", number=12)
        operation = PathTurnThread.Create("TurnThread", parentJob=job)
        operation.ToolController = tool
        with self.assertRaises(ValueError) as refused:
            self.post(job, [operation])
        self.assertIn("thread face", str(refused.exception))
