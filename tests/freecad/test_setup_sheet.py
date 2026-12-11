# SPDX-License-Identifier: LGPL-2.0-or-later
"""FreeCAD's job editor builds a Setup Sheet page for every registered operation.

It makes a prototype of each operation and shows the defaults the operation assigned. A length
or an angle assigned as a bare number breaks that page, and with it the job editor.
"""

import unittest

import Path.Base.SetupSheet as PathSetupSheet

from PathTurnScripts import (
    PathTurnChamfer,
    PathTurnDrill,
    PathTurnFinish,
    PathTurnPartoff,
    PathTurnProfile,
    PathTurnRough,
    PathTurnThread,
)

OPERATIONS = {
    "TurnChamfer": PathTurnChamfer, "TurnDrill": PathTurnDrill, "TurnFinish": PathTurnFinish,
    "TurnPartoff": PathTurnPartoff, "TurnProfile": PathTurnProfile, "TurnRough": PathTurnRough,
    "TurnThread": PathTurnThread,
}


class SetupSheetTest(unittest.TestCase):
    def test_every_turning_operation_shows_its_defaults(self):
        for name, module in OPERATIONS.items():
            with self.subTest(operation=name):
                registered = PathSetupSheet._RegisteredOp(module.Create, module.SetupProperties)
                prototype = registered.prototype(name)  # as the job editor builds it
                for property_name in module.SetupProperties():
                    shown = prototype.getProperty(property_name).displayString()
                    self.assertIsInstance(shown, (str, int, float, bool), f"{name}.{property_name}")

    def test_defaults_carry_their_units(self):
        prototype = PathSetupSheet._RegisteredOp(PathTurnFinish.Create, PathTurnFinish.SetupProperties).prototype("F")
        self.assertEqual(prototype.getProperty("LeadIn").getValue().getValueAs("mm").Value, 1.0)
        thread = PathSetupSheet._RegisteredOp(PathTurnThread.Create, PathTurnThread.SetupProperties).prototype("T")
        self.assertEqual(thread.getProperty("PlungeAngle").getValue().getValueAs("deg").Value, 29.5)
