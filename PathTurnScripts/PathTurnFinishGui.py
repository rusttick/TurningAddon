# SPDX-License-Identifier: LGPL-2.0-or-later
"""Gui for the compensated finishing operation: the shared turning panel and a page for the faces to cut."""

from typing import ClassVar

import FreeCAD
import Path.Op.Gui.Base as PathOpGui
from PySide import QtCore

from PathTurnScripts import PathTurnBaseGui, PathTurnFinish, PathTurnHelpGui


class TaskPanelFacesPage(PathOpGui.TaskPanelBaseGeometryPage):
    """The page holding the faces to cut. With none the whole contour is cut."""

    def __init__(self, obj, features):
        super().__init__(obj, features)
        self.panelTitle = self.getTitle(obj)

    def getTitle(self, obj):
        return FreeCAD.Qt.translate("PathTurn", "Faces")

    def modifyPanel(self, panel):
        super().modifyPanel(panel)
        for widget in (panel.label, panel.geometryImportList, panel.geometryImportButton):
            widget.hide()
        panel.addBase.setText(FreeCAD.Qt.translate("PathTurn", "Add Faces"))
        panel.deleteBase.setText(FreeCAD.Qt.translate("PathTurn", "Remove"))
        panel.clearBase.setText(FreeCAD.Qt.translate("PathTurn", "Remove All"))
        panel.addBase.setEnabled(False)

    def setFields(self, obj):
        super().setFields(obj)
        held = self.form.baseList.count() > 0
        self.form.deleteBase.setEnabled(held)
        self.form.clearBase.setEnabled(held)

    def clearBase(self):
        super().clearBase()
        self.setFields(self.obj)

    @staticmethod
    def _faces(selection):
        """The (object, face name) pairs in a selection, and what is wrong with the rest of it."""
        good, wrong = [], []
        for selected in selection:
            for name in selected.SubElementNames if hasattr(selected.Object, "Shape") else ():
                try:
                    PathTurnFinish.finish_face(selected.Object.Shape, name)
                except ValueError as error:
                    wrong.append(str(error))
                else:
                    good.append((selected.Object, name))
        return good, wrong

    def updateSelection(self, obj, selection):
        self.form.addBase.setEnabled(bool(self._faces(selection)[0]))

    def addBaseGeometry(self, selection):
        good, wrong = self._faces(selection)
        for message in dict.fromkeys(wrong):
            FreeCAD.Console.PrintWarning(f"{message}\n")
        for base, name in good:
            self.obj.Proxy.addBase(self.obj, base, name)
        return bool(good)


class TaskPanelOpPage(PathTurnBaseGui.TaskPanelTurnBase):
    """Page controller class for the Finish operation."""

    operation = "TurnFinish"
    taskPanelBaseGeometryPage = TaskPanelFacesPage
    quantity_fields: ClassVar = {
        **PathTurnBaseGui.TaskPanelTurnBase.quantity_fields,
        "LeadIn": "leadIn",
        "LeadOut": "leadOut",
    }

    def getForm(self):
        form = super().getForm()
        self.addLengthRow(form, "leadIn", FreeCAD.Qt.translate("PathTurn", "Lead-in"))
        self.addLengthRow(form, "leadOut", FreeCAD.Qt.translate("PathTurn", "Lead-out"))
        form.whatIsCut = PathTurnHelpGui.WrappedText(form)
        form.layout().addWidget(form.whatIsCut, form.layout().rowCount(), 0, 1, 2)
        return form

    def _show_what_is_cut(self, obj):
        """Say what will be cut, or which face is in the way of it."""
        self.form.whatIsCut.setText(obj.Proxy.face_summary(obj))

    def updateData(self, obj, prop):
        super().updateData(obj, prop)
        if prop in ("Base", "Mode"):
            self._show_what_is_cut(obj)

    def setOpFields(self, obj):
        for name in ("LeadIn", "LeadOut"):
            self.quantitySpinBoxes[name].updateWidget()
        self._show_what_is_cut(obj)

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
        "One pass along the part's exact contour, outside or in the bore, or along the\nfaces selected on "
        "the model. Posted as part geometry for a control that\ncompensates the nose radius."),
    PathTurnFinish.SetupProperties)

FreeCAD.Console.PrintLog("Loading PathTurnFinishGui... done\n")
