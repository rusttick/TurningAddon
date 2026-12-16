# SPDX-License-Identifier: LGPL-2.0-or-later
"""Task panel and command for grooving: the shared turning panel and a page for the groove's floor."""

import FreeCAD
import Path.Op.Gui.Base as PathOpGui
from PySide import QtCore

from PathTurnScripts import PathTurnBaseGui, PathTurnGroove, PathTurnHelpGui
from PathTurnScripts.PathTurnThreadGui import TaskPanelFacePage


class TaskPanelGrooveFacePage(TaskPanelFacePage):
    """The page holding the floor of the groove."""

    page_title = "Groove Face"
    face_of = staticmethod(PathTurnGroove.groove_face)


class TaskPanelOpPage(PathTurnBaseGui.TaskPanelTurnBase):
    """Page controller class for the Groove operation."""

    operation = "TurnGroove"
    taskPanelBaseGeometryPage = TaskPanelGrooveFacePage

    def getForm(self):
        form = super().getForm()
        form.grooveFace = PathTurnHelpGui.WrappedText(form)
        form.layout().addWidget(form.grooveFace, form.layout().rowCount(), 0, 1, 2)
        return form

    def help_variant(self, obj):
        return "Internal" if obj.Proxy.is_bore(obj) else ""

    def _show_face(self, obj):
        """Say what the selected face gives, or why it is no groove."""
        self.form.grooveFace.setText(obj.Proxy.face_summary(obj) or FreeCAD.Qt.translate(
            "PathTurn", "No groove yet. Select its floor on the Groove Face page."))

    def setOpFields(self, obj):
        self._show_face(obj)

    def updateData(self, obj, prop):
        super().updateData(obj, prop)
        if prop == "Base":
            self._show_face(obj)


Command = PathOpGui.SetupOperation(
    "TurnGroove",
    PathTurnBaseGui.stockCheckedFactory(PathTurnGroove.Create),
    TaskPanelOpPage,
    "CAM-TurnGroove",
    QtCore.QT_TRANSLATE_NOOP("PathTurnGroove", "Turn Groove"),
    QtCore.QT_TRANSLATE_NOOP("PathTurnGroove", "Cut the groove whose floor is selected on the model"),
    PathTurnGroove.SetupProperties)

FreeCAD.Console.PrintLog("Loading PathTurnGrooveGui... done\n")
