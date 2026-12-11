# SPDX-License-Identifier: LGPL-2.0-or-later
"""Gui for the compensated finishing operation. It uses the shared turning task panel."""

import FreeCAD
import Path.Op.Gui.Base as PathOpGui
from PySide import QtCore

from PathTurnScripts import PathTurnBaseGui, PathTurnFinish


class TaskPanelOpPage(PathTurnBaseGui.TaskPanelTurnBase):
    """Page controller class for the Finish operation."""

    def setOpFields(self, obj):
        pass


Command = PathOpGui.SetupOperation(
    'TurnFinish',
    PathTurnBaseGui.stockCheckedFactory(PathTurnFinish.Create),
    TaskPanelOpPage,
    'CAM-TurnFinish',
    QtCore.QT_TRANSLATE_NOOP("PathTurnFinish", "Turn Finish"),
    QtCore.QT_TRANSLATE_NOOP(
        "PathTurnFinish",
        "One pass along the part's exact contour, posted as part geometry\n"
        "for a control that compensates the nose radius."),
    PathTurnFinish.SetupProperties)

FreeCAD.Console.PrintLog("Loading PathTurnFinishGui... done\n")
