# SPDX-License-Identifier: LGPL-2.0-or-later
"""Task panel and command for facing. It uses the shared turning task panel."""

import FreeCAD
import Path.Op.Gui.Base as PathOpGui
from PySide import QtCore

from PathTurnScripts import PathTurnBaseGui, PathTurnFace


class TaskPanelOpPage(PathTurnBaseGui.TaskPanelTurnBase):
    """Page controller class for the Face operation."""

    operation = "TurnFace"


Command = PathOpGui.SetupOperation(
    "TurnFace",
    PathTurnBaseGui.stockCheckedFactory(PathTurnFace.Create),
    TaskPanelOpPage,
    "CAM-TurnFace",
    QtCore.QT_TRANSLATE_NOOP("PathTurnFace", "Turn Face"),
    QtCore.QT_TRANSLATE_NOOP(
        "PathTurnFace", "Passes toward the centre that bring the end of the stock down to the part's face"),
    PathTurnFace.SetupProperties)

FreeCAD.Console.PrintLog("Loading PathTurnFaceGui... done\n")
