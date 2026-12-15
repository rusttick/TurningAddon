# SPDX-License-Identifier: LGPL-2.0-or-later
"""Roughing and grooving: the addon's own operations, posted as the path they computed, with G40."""

import itertools
import math
import unittest

import FreeCAD
from jobs import MACHINE, add_tool, golden, make_job, open_fixture, set_limit, shipped_machine
from Path.Post.Processor import PostProcessorFactory
from shapes import IN, c2_part, gap

from PathTurnScripts import PathTurnFinish, PathTurnProfile, PathTurnRough
from protolathe.contour import Point
from protolathe.converter import events

NOSE = 0.4  # mm, the library ISO C insert
STOCK_TO_LEAVE = 0.25  # mm
FEED_IN = 1.0  # mm, what the post keeps between the tool and the stock at the end of a rapid


def approaches(text):
    """Where each rapid that leads into a cut ends: (radius, Z) in mm."""
    blocks = [line.split(" ", 1)[1] for line in text.split("\r\n") if line.startswith("N")]
    found, at = [], {}
    for block, following in itertools.pairwise(blocks):
        at.update((word[0], float(word[1:])) for word in block.split() if word[0] in "XZ")
        if block.startswith("G00") and "G01" in following:
            found.append((at["X"] / 2 * IN, at["Z"] * IN))
    return found


class Posting(unittest.TestCase):
    fixture = "c2_profile"

    def setUp(self):
        self.document = open_fixture(self.fixture)
        self.job, self.controller = make_job(self.document)
        self.job.Machine = MACHINE
        self.controller.HorizFeed = "254 mm/min"  # 10 in/min

    def tearDown(self):
        FreeCAD.closeDocument(self.document.Name)

    def post(self, operations=None):
        target = {"job": self.job, "operations": operations} if operations else self.job
        processor = PostProcessorFactory.get_post_processor(target, "prototrak")
        processor._machine = shipped_machine()
        return processor.export2()

    def assert_rapids_stop_short_of_the_stock(self, text, reach):
        """No rapid into a cut ends with the tool, `reach` wide about its reference point, near the stock."""
        stock = self.job.Stock.Shape.BoundBox
        ends = approaches(text)
        self.assertTrue(ends)
        for radius, z in ends:
            clear = max(radius - stock.XMax, z - stock.ZMax)
            self.assertGreaterEqual(clear, reach + FEED_IN - 0.01, (radius, z))


class RoughingTest(Posting):
    def rough(self, **settings):
        operation = PathTurnRough.Create("TurnRough", parentJob=self.job)
        operation.ToolController = self.controller
        operation.StockToLeave = STOCK_TO_LEAVE
        for name, value in settings.items():
            setattr(operation, name, value)
        operation.Proxy.execute(operation)
        return operation

    def test_rough_passes_as_a_program(self):
        self.rough()
        ((_, text),) = self.post()
        self.assertEqual(text, golden("c2_rough.CAM", text))
        self.assertIn("(T10 NOSE R0.0157 G40, PATH IS THE NOSE CENTRE)\r\n", text)
        self.assertNotIn("G41", text)
        self.assertNotIn("G02", text)

        found = events(text)
        cuts = [event for event in found if event.kind == "TURN"]
        self.assertGreater(len(cuts), 40)
        self.assertTrue(all(event.offset == "CENTER" and event.tool == 10 for event in cuts))
        self.assertEqual((cuts[0].feed, cuts[0].feed_per_rev, cuts[0].speed), (10.0, False, 600))
        for event in cuts:
            # No cut shorter than the control's compensation accepts, even with compensation off.
            length = math.hypot((event.end[0] - event.begin[0]) / 2, event.end[1] - event.begin[1])
            self.assertGreaterEqual(length, 0.001 - 1e-9, event)
            # The nose never comes closer to the finished contour than the stock it is to leave.
            centre = Point(event.end[0] / 2 * IN, event.end[1] * IN)
            if centre.z <= 0.01 and centre.z >= -30.47:  # beside the part, not before or beyond it
                self.assertGreaterEqual(gap(centre, c2_part()), NOSE + STOCK_TO_LEAVE - 0.06, event)
        # The addon ends each rapid with the nose centre on the stock; the post feeds the last stretch.
        self.assert_rapids_stop_short_of_the_stock(text, NOSE)
        self.assertIn("G00 X1.5748\r\nN70 G00 Z0.1102\r\n", text)  # the nose 1.4 mm before the stock's face

    def tip(self, operation):
        """The cuts of an operation as the lathe runs them under G40: (radius, Z) of the tool's tip."""
        moves, x, z = [], None, None
        for command in operation.Path.Commands:
            x, z = command.Parameters.get("X", x), command.Parameters.get("Z", z)
            if command.Name in ("G1", "G01"):
                moves.append((x - NOSE, z - NOSE))
        return moves

    def test_the_tip_keeps_to_the_limits(self):
        # The control takes the tip one nose radius past the path (machine test D1).
        stock = self.job.Stock.Shape.BoundBox
        for direction in ("-Z", "Radial"):
            operation = self.rough(Direction=direction)
            set_limit(operation, "FinalDepth", -20.0)
            operation.Proxy.execute(operation)
            cuts = self.tip(operation)
            self.assertAlmostEqual(min(z for _, z in cuts), -20.0, places=3)
            first_x, first_z = cuts[0]
            taken = stock.XMax - first_x if direction == "-Z" else stock.ZMax - first_z
            self.assertLessEqual(taken, operation.PassOffset.Value + 1e-3, direction)
            self.document.removeObject(operation.Name)

    def test_a_minimum_diameter_is_the_tips_too(self):
        operation = self.rough()
        set_limit(operation, "MinDiameter", 30.0)
        operation.Proxy.execute(operation)
        self.assertGreaterEqual(min(x for x, _ in self.tip(operation)), 15.0 - 1e-3)

    def test_facing_passes_come_down_onto_the_stock_at_feed(self):
        self.rough(Direction="Radial")
        ((_, text),) = self.post()
        self.assert_rapids_stop_short_of_the_stock(text, NOSE)
        cuts = [event for event in events(text) if event.kind == "TURN"]
        self.assertTrue(cuts and all(event.offset == "CENTER" for event in cuts))
        for event in cuts:
            centre = Point(event.end[0] / 2 * IN, event.end[1] * IN)
            if centre.z >= -30.47:
                self.assertGreaterEqual(gap(centre, c2_part()), NOSE + STOCK_TO_LEAVE - 0.06, event)

    def test_rough_then_finish_in_one_program_or_two(self):
        self.rough()
        finish = PathTurnFinish.Create("TurnFinish", parentJob=self.job)
        finish.ToolController = self.controller
        finish.Proxy.execute(finish)
        ((_, text),) = self.post()
        self.assertEqual(text.count("M06"), 1)  # one tool, one change
        self.assertLess(text.index("G40 G01"), text.index("G41 G01"))  # rough first
        self.assertIn("(T10 NOSE R0.0157 G40, PATH IS THE NOSE CENTRE)\r\n", text)
        self.assertIn("(T10 NOSE R0.0157 G41 OD)\r\n", text)

        self.job.SplitOutput = True
        self.job.OrderOutputBy = "Operation"
        sections = self.post()
        self.assertEqual(len(sections), 2)
        self.assertNotIn("G41", sections[0][1])
        self.assertIn("G41", sections[1][1])

    def test_the_tool_must_be_positioned_by_its_nose_centre(self):
        self.controller.Tool.Compensation = "Tip Tangent"
        self.document.recompute()
        self.rough()
        with self.assertRaises(ValueError) as refused:
            self.post()
        self.assertIn("Tip centre", str(refused.exception))

    def test_a_profile_operation_posts_the_same_way(self):
        profile = PathTurnProfile.Create("TurnProfile", parentJob=self.job)
        profile.ToolController = self.controller
        set_limit(profile, "FinalDepth", -1.0 * IN)
        profile.Proxy.execute(profile)
        ((_, text),) = self.post([profile])
        self.assertIn("G40 G01", text)
        cuts = [event for event in events(text) if event.kind == "TURN"]
        self.assertTrue(cuts and all(event.offset == "CENTER" for event in cuts))

    def test_an_operation_that_was_never_computed_is_not_posted(self):
        operation = PathTurnRough.Create("TurnRough", parentJob=self.job)
        operation.ToolController = self.controller
        with self.assertRaises(ValueError) as refused:
            self.post([operation])
        self.assertIn("nothing to post", str(refused.exception))


class GroovingTest(Posting):
    """The thread relief of the stud: X0.82 from Z-1.0 to Z-1.375, cut with the 2 mm grooving tool."""

    fixture = "thread_od"

    def test_a_relief_groove_as_a_program(self):
        groover = add_tool(self.job, bit="grooving", number=7)
        groover.HorizFeed = "50.8 mm/min"  # 2 in/min
        operation = PathTurnRough.Create("TurnRough", parentJob=self.job)
        operation.ToolController = groover
        operation.Direction = "Radial"
        operation.AllowGrooving = True
        set_limit(operation, "StartDepth", -1.0 * IN)
        set_limit(operation, "FinalDepth", -1.375 * IN)
        operation.Proxy.execute(operation)
        ((_, text),) = self.post([operation])
        self.assertEqual(text, golden("thread_od_relief.CAM", text))
        # A grooving tool has no nose to position by: the path is its reference corner, with R 0 at the lathe.
        self.assertIn("(T7 G40, PATH IS THE TOOL'S REFERENCE POINT, TABLE R 0)\r\n", text)
        cuts = [event for event in events(text) if event.kind == "TURN"]
        self.assertTrue(cuts and all(event.offset == "CENTER" and event.tool == 7 for event in cuts))
        self.assertEqual(cuts[0].feed, 2.0)
        # Every plunge is square to the axis, inside the relief, and stops at its floor.
        self.assertTrue(all(event.begin[1] == event.end[1] and -1.375 <= event.end[1] <= -1.0 for event in cuts))
        floor = min(event.end[0] for event in cuts)
        self.assertGreaterEqual(floor, 0.82)
        self.assertLess(floor, 0.825)
        self.assert_rapids_stop_short_of_the_stock(text, 0.0)
