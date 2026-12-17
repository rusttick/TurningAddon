# SPDX-License-Identifier: LGPL-2.0-or-later
"""The machine definition the addon ships for FreeCAD's job."""

import unittest

import FreeCAD
from jobs import MACHINE as NAME
from jobs import make_job, open_fixture, shipped_machine
from Machine.models.machine import MachineFactory

from PathTurnScripts import PathTurnBase, PathTurnFinish
from protolathe.machine import SLX, Machine


class MachineTest(unittest.TestCase):
    def test_freecad_finds_the_machine_through_package_xml(self):
        found = [name for _, tree in MachineFactory.get_addon_machine_tree() for kind, name, _ in tree
                 if kind == "file"]
        self.assertIn(NAME, found)

    def test_what_the_definition_says(self):
        machine = shipped_machine()
        self.assertEqual(machine.name, NAME)
        self.assertEqual(sorted(machine.linear_axes), ["X", "Z"])
        self.assertEqual(machine.rotary_axes, {})
        (spindle,) = machine.toolheads
        self.assertEqual((spindle.min_rpm, spindle.max_rpm, spindle.tool_change), (150, 2500, "manual"))
        self.assertAlmostEqual(spindle.max_power_kw, 5.59)  # 7.5 HP
        self.assertEqual(machine.output.units.value, "imperial")
        self.assertEqual(machine.postprocessor_file_name, "prototrak")
        formatting = machine.output.formatting
        self.assertEqual((formatting.line_numbers, formatting.line_number_start, formatting.line_increment),
                         (True, 10, 10))
        self.assertEqual((machine.output.precision.axis, machine.output.precision.feed), (4, 4))

    def test_the_machine_editor_offers_what_is_still_open(self):
        from Path.Post.Processor import PostProcessorFactory

        processor = PostProcessorFactory.get_post_processor(None, "prototrak")
        offered = {setting["name"]: setting for setting in type(processor).get_property_schema()}
        self.assertEqual(set(offered), {
            "minimum_segment_inch", "feed_in_inch", "radius_check", "nose_radius_by", "g40_follows", "thread_cycle",
            "g40_every_pass",
            "thread_infeed_overruns", "thread_end", "thread_pull_out_inch", "internal_pull_out_inch", "internal_pull_out"})
        for name, setting in offered.items():
            # In the machine editor; one of them at every posting as well.
            self.assertEqual(setting["scope"], "job" if name == "g40_every_pass" else "machine")
            self.assertEqual(setting["default"], getattr(SLX, name))
            self.assertTrue(setting["label"] and setting["help"])

    def test_the_definition_leaves_them_to_the_fork(self):
        # So a machine saved before a machine test follows the answer when the fork takes it in.
        self.assertEqual(Machine.settings_in(shipped_machine().postprocessor_properties), {})

    def test_a_job_on_this_machine(self):
        document = open_fixture("c2_profile")
        try:
            job, controller = make_job(document)
            job.Machine = NAME
            operation = PathTurnFinish.Create("TurnFinish", parentJob=job)
            operation.ToolController = controller
            operation.Proxy.execute(operation)
            self.assertEqual(PathTurnBase.configured_machine_max_rpm(operation), 2500)
            self.assertTrue(PathTurnBase.machine_outputs_imperial(PathTurnBase.job_machine(operation)))
        finally:
            FreeCAD.closeDocument(document.Name)
