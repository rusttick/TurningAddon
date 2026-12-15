# SPDX-License-Identifier: LGPL-2.0-or-later
"""Gui for the compensated finishing operation. It uses the shared turning task panel."""

import FreeCAD
import Path.Op.Gui.Base as PathOpGui
from PySide import QtCore

from PathTurnScripts import PathTurnBaseGui, PathTurnFinish


class TaskPanelOpPage(PathTurnBaseGui.SmallestBoreField, PathTurnBaseGui.TaskPanelTurnBase):
    """Page controller class for the Finish operation."""

    def getForm(self):
        form = super().getForm()
        self._addSmallestBore(form)
        return form

    @staticmethod
    def works_in_a_bore(obj):
        return str(obj.Mode) == "Internal"

    def setOpFields(self, obj):
        self._setSmallestBore(obj)

    def getFields(self, obj):
        super().getFields(obj)
        self._getSmallestBore(obj)

    def updateData(self, obj, prop):
        super().updateData(obj, prop)
        if prop in ("Mode", "ToolController"):
            self._setSmallestBore(obj)

    def getSignalsForUpdate(self, obj):
        return super().getSignalsForUpdate(obj) + [self.form.smallestBore.editingFinished]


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
