# SPDX-License-Identifier: LGPL-2.0-or-later
"""Speed and feed live on the Tool Controller; the simulator and every operation take them from there."""

import unittest

import FreeCAD
from jobs import MACHINE, add_tool, make_job, open_fixture, set_limit
from shapes import IN

from PathTurnScripts import PathTurnFinish, PathTurnProfile, PathTurnThread
from PathTurnSimulation.PathSim import PathSim, ToolSetupError


class SpeedAndFeedTest(unittest.TestCase):
    def setUp(self):
        self.document = open_fixture("thread_od")
        self.job, self.controller = make_job(self.document)
        self.job.Machine = MACHINE
        self.finish = PathTurnFinish.Create("TurnFinish", parentJob=self.job)
        self.finish.ToolController = self.controller
        set_limit(self.finish, "FinalDepth", -1.0 * IN)
        self.finish.Proxy.execute(self.finish)
        self.simulator = PathSim()

    def tearDown(self):
        FreeCAD.closeDocument(self.document.Name)

    def css_per_rev(self):
        """Constant surface speed and feed per revolution, with the fixed RPM and feed per minute left at zero."""
        self.controller.SpindleSpeed = 0
        self.controller.HorizFeed = 0
        self.controller.VertFeed = 0
        self.controller.TurnSpindleMode = "CSS"
        self.controller.TurnSurfaceSpeed = 121.92  # 400 ft/min
        self.controller.TurnFeedMode = "Per revolution"
        self.controller.TurnFeedPerRev = 0.004 * IN

    def test_the_simulator_times_moves_from_surface_speed_and_feed_per_revolution(self):
        self.css_per_rev()
        speeds = self.simulator.operationSpeeds(self.finish)
        settings = speeds["turning"]
        self.assertTrue(settings["css"] and settings["per_rev"])
        # At the X0.9905 thread blank: 400 ft/min is 1543 RPM, and 0.004 in/rev is 6.2 in/min.
        from PathTurnScripts.PathTurnSpindle import feed_rate, rpm_at
        radius = 0.9905 / 2 * IN
        self.assertAlmostEqual(rpm_at(settings, radius), 400 * 12 / (3.141592653589793 * 0.9905), places=3)
        self.assertAlmostEqual(feed_rate(settings, radius) * 60 / IN, 0.004 * rpm_at(settings, radius), places=6)
        self.assertEqual(rpm_at(settings, 0.5), 2500)  # the machine's limit, near the centre
        self.assertGreater(speeds["HorizFeed"], 0)

    def test_the_simulator_says_what_is_missing_and_where(self):
        self.controller.SpindleSpeed = 0
        self.controller.HorizFeed = 0
        with self.assertRaises(ToolSetupError) as refused:
            self.simulator.operationSpeeds(self.finish)
        self.assertIn("a spindle speed and a feed per minute", str(refused.exception))
        self.assertIn(f"Tool Controller '{self.controller.Label}'", str(refused.exception))

    def test_fixed_rpm_and_feed_per_minute_still_work(self):
        self.controller.SpindleSpeed = 600
        self.controller.HorizFeed = "127 mm/min"
        speeds = self.simulator.operationSpeeds(self.finish)
        self.assertAlmostEqual(speeds["HorizFeed"], 127.0 / 60)
        self.assertEqual(self.simulator.spindleRPM, 600)

    def test_a_thread_is_timed_by_its_pitch(self):
        tool = add_tool(self.job, bit="threading", number=12)
        tool.SpindleSpeed = 300
        tool.HorizFeed = tool.VertFeed = 0  # a thread has no feed to set
        thread = PathTurnThread.Create("TurnThread", parentJob=self.job)
        thread.ToolController = tool
        thread.Proxy.setThread(thread, "Imperial", IN / 8)
        speeds = self.simulator.operationSpeeds(thread)
        self.assertAlmostEqual(speeds["HorizFeed"], 0.125 * IN * 300 / 60)  # one pitch per revolution

    def test_upstream_operations_accept_surface_speed_on_an_inch_machine(self):
        # They used to refuse it; nothing in a path carries the speed now.
        self.css_per_rev()
        profile = PathTurnProfile.Create("TurnProfile", parentJob=self.job)
        profile.ToolController = self.controller
        set_limit(profile, "FinalDepth", -1.0 * IN)
        profile.Proxy.execute(profile)
        names = {command.Name for command in profile.Path.Commands}
        self.assertFalse(names & {"G96", "G97"})
        self.assertIn("G1", names)
        self.simulator.operationSpeeds(profile)
