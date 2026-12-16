# SPDX-License-Identifier: LGPL-2.0-or-later
"""The panels' help: every field and tab has its text, and every diagram named is there to draw."""

import glob
import os
import re
import unittest
from xml.etree import ElementTree

import FreeCAD
from jobs import ADDON, add_tool, make_job, open_fixture, set_limit, shipped_machine
from shapes import IN

from PathTurnScripts import PathTurnFinish, PathTurnHelp, PathTurnMachineHelp
from PathTurnScripts.PathTurnController import Needs
from protolathe.machine import Machine

PANELS = os.path.join(ADDON, "Gui", "Resources", "panels")
DIAGRAMS = os.path.join(ADDON, "Gui", "Resources", "Diagrams")
EDITABLE = ("QComboBox", "QSpinBox", "QDoubleSpinBox", "QCheckBox", "QPushButton", "Gui::QuantitySpinBox")


def editable_fields(panel):
    tree = ElementTree.parse(os.path.join(PANELS, panel))
    return {widget.get("name") for widget in tree.iter("widget") if widget.get("class") in EDITABLE}


class HelpTest(unittest.TestCase):
    def tabs(self):
        for operation in PathTurnHelp.FIELDS:
            yield PathTurnHelp.operation_tab(operation)
            yield PathTurnHelp.containment_tab(operation)
        yield from PathTurnHelp.OPERATIONS.values()
        yield PathTurnHelp.tool_tab()
        yield PathTurnHelp.tool_tab(shared=True)
        yield PathTurnHelp.face_tab()
        yield PathTurnHelp.face_tab("TurnGroove")
        yield PathTurnHelp.face_tab("TurnFinish")
        for needs in (Needs(True, False, True), Needs(False, True, True), Needs(False, True, False)):
            yield PathTurnHelp.controller_editor(needs)

    def test_every_tab_has_text_that_parses(self):
        for tab in self.tabs():
            ElementTree.fromstring(f"<tab>{tab.text}</tab>")
            self.assertGreater(len(re.sub("<[^>]*>", "", tab.text)), 80)

    def test_every_diagram_is_there_and_every_file_is_used(self):
        named = {tab.diagram for tab in self.tabs() if tab.diagram} | set(PathTurnMachineHelp.DIAGRAMS.values())
        files = {os.path.basename(path)[:-4] for path in glob.glob(os.path.join(DIAGRAMS, "*.svg"))}
        self.assertEqual(named, files)
        for name in files:
            ElementTree.parse(os.path.join(DIAGRAMS, name + ".svg"))

    def test_every_field_of_the_operation_panel_has_a_tooltip(self):
        told = set().union(*(PathTurnHelp.fields(operation) for operation in PathTurnHelp.FIELDS))
        self.assertEqual(editable_fields("PageOpTurnBaseEdit.ui") - told, set())

    def test_every_field_of_the_containment_panel_has_a_tooltip(self):
        self.assertEqual(
            editable_fields("PageTurnContainment.ui"), {*PathTurnHelp.LIMITS, *PathTurnHelp.CONTAINMENT_FIELDS})

    def test_every_variant_is_of_a_known_operation(self):
        for key in PathTurnHelp.OPERATIONS:
            self.assertIn(key.split("/")[0], PathTurnHelp.FIELDS)


class LeadTest(unittest.TestCase):
    def test_a_lead_out_into_a_shoulder_is_refused(self):
        # The tooltip says so. The part's first diameter ends at a shoulder at Z-0.75.
        document = open_fixture("thread_shoulder")
        try:
            job, _ = make_job(document)
            operation = PathTurnFinish.Create("TurnFinish", parentJob=job)
            operation.ToolController = add_tool(job, number=11)
            set_limit(operation, "FinalDepth", -0.6 * IN)
            operation.Proxy.execute(operation)
            self.assertTrue(operation.FinishProgram)
            operation.LeadOut = 0.2 * IN
            with self.assertRaises(RuntimeError):
                operation.Proxy.execute(operation)
            self.assertEqual(operation.FinishProgram, "")
        finally:
            FreeCAD.closeDocument(document.Name)


class MachineHelpTest(unittest.TestCase):
    """The machine editor's own text: every setting explained, and no option named that FreeCAD does not have."""

    def test_every_setting_says_what_it_does_how_to_choose_it_and_how_sure_it_is(self):
        settings = {setting["name"]: setting for setting in Machine.editable()}
        placed = [name for section in PathTurnMachineHelp.SECTIONS for name in section.settings]
        self.assertEqual(sorted(placed), sorted(settings))
        self.assertEqual(set(PathTurnMachineHelp.CHOOSE), set(settings))
        for setting in settings.values():
            self.assertTrue(setting["help"] and setting["known"], setting["name"])
            self.assertNotRegex(setting["help"] + setting["known"] + PathTurnMachineHelp.CHOOSE[setting["name"]],
                                r"\b(D\d|round \d)")  # a test's name says nothing to a reader who has forgotten it

    def test_the_introductions_parse(self):
        for text in (PathTurnMachineHelp.POST_INTRO, PathTurnMachineHelp.MACHINE_INTRO,
                     PathTurnMachineHelp.TOOLHEADS_INTRO, PathTurnMachineHelp.OPTIONS_INTRO):
            ElementTree.fromstring(f"<tab>{text}</tab>")

    def test_the_options_explained_are_freecads(self):
        machine = shipped_machine()
        for section, name in PathTurnMachineHelp.OPTIONS:
            holder = machine.output if section == "main" else getattr(machine.output, section)
            self.assertTrue(hasattr(holder, name), f"{section}.{name}")

    def test_the_editor_is_not_offered_what_the_post_ignores(self):
        from Path.Post.Processor import SCOPE_JOB, SCOPE_MACHINE, PostProcessorFactory, properties_in_scope

        post = type(PostProcessorFactory.get_post_processor(None, "prototrak"))
        shown = [setting["name"] for setting in properties_in_scope(
            post.get_full_property_schema(), SCOPE_MACHINE, SCOPE_JOB)]
        self.assertEqual(sorted(shown), sorted(setting["name"] for setting in Machine.editable()))
