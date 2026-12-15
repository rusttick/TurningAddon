# SPDX-License-Identifier: LGPL-2.0-or-later
"""Gui for the compensated finishing operation. It uses the shared turning task panel."""

from typing import ClassVar

import FreeCAD
import Path.Op.Gui.Base as PathOpGui
from PySide import QtCore

from PathTurnScripts import PathTurnBaseGui, PathTurnFinish


class TaskPanelOpPage(PathTurnBaseGui.TaskPanelTurnBase):
    """Page controller class for the Finish operation."""

    operation = "TurnFinish"
    quantity_fields: ClassVar = {
        **PathTurnBaseGui.TaskPanelTurnBase.quantity_fields,
        "LeadIn": "leadIn",
        "LeadOut": "leadOut",
    }

    def getForm(self):
        form = super().getForm()
        self.addLengthRow(form, "leadIn", FreeCAD.Qt.translate("PathTurn", "Lead-in"))
        self.addLengthRow(form, "leadOut", FreeCAD.Qt.translate("PathTurn", "Lead-out"))
        return form

    def setOpFields(self, obj):
        for name in ("LeadIn", "LeadOut"):
            self.quantitySpinBoxes[name].updateWidget()

    def getFields(self, obj):
        super().getFields(obj)
        for name in ("LeadIn", "LeadOut"):
            self.quantitySpinBoxes[name].updateProperty()

    def getSignalsForUpdate(self, obj):
        return super().getSignalsForUpdate(obj) + [
            self.form.leadIn.editingFinished, self.form.leadOut.editingFinished]


Command = PathOpGui.SetupOperation(
    'TurnFinish',
    PathTurnBaseGui.stockCheckedFactory(PathTurnFinish.Create),
    TaskPanelOpPage,
    'CAM-TurnFinish',
    QtCore.QT_TRANSLATE_NOOP("PathTurnFinish", "Turn Finish"),
    QtCore.QT_TRANSLATE_NOOP(
        "PathTurnFinish",
        "One pass along the part's exact contour, outside or in the bore,\nposted as part geometry "
        "for a control that compensates the nose radius."),
    PathTurnFinish.SetupProperties)

FreeCAD.Console.PrintLog("Loading PathTurnFinishGui... done\n")
