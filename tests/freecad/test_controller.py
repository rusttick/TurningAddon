# SPDX-License-Identifier: LGPL-2.0-or-later
"""What a Tool Controller means to the operations that share it, and copies of it."""

import unittest

import FreeCAD
from jobs import MACHINE, add_tool, make_job, open_fixture, shipped_machine, turned
from Path.Post.Processor import PostProcessorFactory
from shapes import IN

from PathTurnScripts import PathTurnController, PathTurnDrill, PathTurnFinish, PathTurnRough, PathTurnThread
from PathTurnScripts.PathTurnBase import ensure_turning_spindle_properties
from PathTurnScripts.PathTurnBore import ensure_smallest_bore
from PathTurnScripts.PathTurnController import Needs


class ControllerTest(unittest.TestCase):
    def setUp(self):
        self.document = open_fixture("c2_profile")
        self.job, self.controller = make_job(self.document)

    def tearDown(self):
        FreeCAD.closeDocument(self.document.Name)

    def operation(self, module, controller=None):
        operation = module.Create("Op", parentJob=self.job)
        operation.ToolController = controller or self.controller
        ensure_turning_spindle_properties(operation.ToolController, operation)
        return operation

    def set_up_for_turning(self):
        ensure_smallest_bore(self.controller)
        self.controller.TurnSpindleMode = "CSS"
        self.controller.TurnSurfaceSpeed = 121.92
        self.controller.TurnSurfaceSpeedUnit = "ft/min"
        self.controller.TurnMaxSpindleSpeed = 2000
        self.controller.TurnFeedMode = "Per revolution"
        self.controller.TurnFeedPerRev = 0.008 * IN
        self.controller.TurnSmallestBore = 12

    def test_the_operations_that_share_it(self):
        self.assertEqual(PathTurnController.operations(self.controller), [])
        rough, finish = self.operation(PathTurnRough), self.operation(PathTurnFinish)
        other = self.operation(PathTurnRough, add_tool(self.job, number=11))
        self.assertEqual(PathTurnController.operations(self.controller), [rough, finish])
        self.assertEqual(PathTurnController.operations(other.ToolController), [other])

    def test_a_copy_has_every_setting_and_the_same_tool(self):
        self.operation(PathTurnRough)
        self.set_up_for_turning()
        copy = PathTurnController.copy(self.controller, self.job, "T10 finish")
        for name in ("ToolNumber", "SpindleSpeed", "HorizFeed", *PathTurnController.TURNING_PROPERTIES):
            self.assertEqual(getattr(copy, name), getattr(self.controller, name), name)
        self.assertEqual((copy.Label, copy.Tool), ("T10 finish", self.controller.Tool))
        self.assertIn(copy, self.job.Tools.Group)
        copy.TurnSurfaceSpeed = 200  # from here on they are separate
        self.assertEqual(self.controller.TurnSurfaceSpeed, 121.92)

    def test_no_tool_change_is_posted_between_a_tool_and_its_copy(self):
        self.job.Machine = MACHINE
        rough, finish = self.operation(PathTurnRough), self.operation(PathTurnFinish)
        self.set_up_for_turning()
        finish.ToolController = PathTurnController.copy(self.controller, self.job, "T10 finish")
        finish.ToolController.TurnFeedPerRev = 0.004 * IN
        for operation in (rough, finish):
            operation.Proxy.execute(operation)
        processor = PostProcessorFactory.get_post_processor(self.job, "prototrak")
        processor._machine = shipped_machine()
        ((_, text),) = processor.export2()
        self.assertEqual(text.count("M06"), 1)
        self.assertIn("F0.0080", text)
        self.assertIn("F0.0040", text)

    def test_what_counts_for_a_tool(self):
        self.assertEqual(PathTurnController.needs(self.controller), Needs(True, False, True))
        drill = add_tool(self.job, bit="drill", number=2)
        threading = add_tool(self.job, bit="threading", number=3)
        self.assertEqual(PathTurnController.needs(drill), Needs(False, True, True))
        self.assertEqual(PathTurnController.needs(threading), Needs(False, True, False))
        self.operation(PathTurnDrill, drill)
        self.operation(PathTurnThread, threading)
        self.assertEqual(PathTurnController.needs(drill), Needs(False, True, True))
        self.assertEqual(PathTurnController.needs(threading), Needs(False, True, False))
        self.operation(PathTurnRough, threading)  # the insert turns a diameter as well
        self.assertEqual(PathTurnController.needs(threading), Needs(True, True, True))

    def test_which_tools_are_on_a_bar(self):
        tools = {
            "outside": self.controller,
            "drill": add_tool(self.job, bit="drill", number=2),
            "external threading": add_tool(self.job, bit="threading", number=3),
            "grooving": add_tool(self.job, bit="grooving", number=4),
            "boring bar": add_tool(self.job, bit="ccmt_sclcr_bar", number=5),
            "internal threading": add_tool(self.job, bit="threading", number=6, Mode="Internal"),
        }
        on_a_bar = {name for name, controller in tools.items() if PathTurnController.works_in_bores(controller)}
        self.assertEqual(on_a_bar, {"boring bar", "internal threading"})

    def test_the_summary_says_what_is_posted(self):
        rough = self.operation(PathTurnRough)
        self.set_up_for_turning()
        self.assertEqual(PathTurnController.describe_speed(self.controller, rough), "400 ft/min, up to 2000 RPM")
        self.assertEqual(PathTurnController.describe_feed(self.controller, rough), "0.008 in/rev")
        self.assertEqual(PathTurnController.problems(self.controller, rough), [])
        thread = self.operation(PathTurnThread)  # it takes the fixed RPM, whatever the mode
        self.assertEqual(PathTurnController.describe_speed(self.controller, thread), "600 RPM")
        self.assertEqual(PathTurnController.describe_feed(self.controller, thread), "one pitch per revolution")

    def test_the_warnings_name_what_is_missing(self):
        finish = self.operation(PathTurnFinish)
        self.controller.SpindleSpeed = 0
        self.controller.HorizFeed = 0
        self.controller.Tool.Compensation = "Tip"
        finish.Mode = "Internal"
        found = " ".join(PathTurnController.problems(self.controller, finish))
        for words in ("spindle speed", "feed", "Tip centre", "smallest bore"):
            self.assertIn(words, found)

    def test_freecads_check_asks_only_for_what_is_used(self):
        from Path.Main.Sanity.Sanity import CAMSanity

        PathTurnController.check_before_posting()
        threading = add_tool(self.job, bit="threading", number=3)
        rough = self.operation(PathTurnRough)
        self.operation(PathTurnThread, threading)
        self.set_up_for_turning()
        self.controller.SpindleSpeed = self.controller.HorizFeed = threading.HorizFeed = 0

        def notes():
            return [warning["Note"] for warning in CAMSanity.validate_job(self.job)[0]
                    if self.controller.Label in warning["Note"] or threading.Label in warning["Note"]]

        self.assertEqual(notes(), [])
        self.controller.TurnSurfaceSpeed = 0
        threading.SpindleSpeed = 0
        found = notes()
        self.assertIn(f"{rough.Label}, {self.controller.Label}: No surface speed is set.", found)
        self.assertTrue([note for note in found if threading.Label in note and "No spindle speed is set" in note])

    def test_the_post_dialog_is_not_told_that_the_job_was_never_posted(self):
        from Path.Main.Sanity.Sanity import CAMSanity

        self.operation(PathTurnRough)
        found = CAMSanity.validate_job(self.job)
        never = "The Job has not been post-processed"
        self.assertIn(never, [warning["Note"] for warning in found[0]])
        kept, critical = PathTurnController.asked_before_posting(*found)
        self.assertEqual(len(kept), len(found[0]) - 1)
        self.assertNotIn(never, [warning["Note"] for warning in kept])
        self.assertEqual(critical, found[1])

    def test_a_path_is_drawn_from_its_own_first_move(self):
        import Path

        from PathTurnScripts.PathTurnAddonHelpers import first_position

        rough = self.operation(PathTurnRough)
        rough.Proxy.execute(rough)
        first = next(command for command in rough.Path.Commands if command.Name == "G0")
        start = first_position(rough.Path)
        self.assertEqual((start.x, start.y, start.z), (first.Parameters["X"], 0.0, first.Parameters["Z"]))
        self.assertGreater(start.x, 1.0)  # not the spindle axis
        only_z = Path.Path([Path.Command("G18"), Path.Command("G0", {"Z": 5.0}), Path.Command("G1", {"X": 3.0})])
        self.assertEqual(tuple(first_position(only_z)), (0.0, 0.0, 5.0))
        self.assertIsNone(first_position(Path.Path([Path.Command("G18")])))


class ThreadPassesTest(unittest.TestCase):
    def test_the_path_shown_has_the_operations_passes(self):
        # Passes is what the control is given, so it is what the path shows.
        document = open_fixture("thread_od")
        try:
            job, _ = make_job(document)
            turned(job)
            controller = add_tool(job, bit="threading", number=12, TipRadius=0.4)
            operation = PathTurnThread.Create("TurnThread", parentJob=job)
            operation.ToolController = controller
            body = job.Model.Group[0]
            face = next(
                f"Face{number}" for number, face in enumerate(body.Shape.Faces, 1)
                if getattr(face.Surface, "Radius", 0) and abs(2 * face.Surface.Radius - 0.9905 * IN) < 0.01)
            operation.Base = [(body, [face])]
            operation.Proxy.setThread(operation, "Imperial", IN / 8)
            for passes in (4, 9):
                operation.Passes = passes
                document.recompute()
                cuts = {round(command.Parameters["X"], 4) for command in operation.Path.Commands
                        if command.Name == "G1" and "K" in command.Parameters}
                self.assertEqual(len(cuts), passes)
                self.assertAlmostEqual(min(cuts), operation.MinDiameter.Value / 2, places=3)
        finally:
            FreeCAD.closeDocument(document.Name)
