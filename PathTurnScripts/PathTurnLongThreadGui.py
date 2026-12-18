# SPDX-License-Identifier: LGPL-2.0-or-later
"""FreeCAD task panel and command for Turn Long Thread: Turn Thread's panel, and the sections below it.

Whenever a field changes, the operations of the sections are made what the panel asks for: see `sync` in
PathTurnLongThread.py. They are in the job's tree, and under this operation too.
"""

from pathlib import Path
from typing import ClassVar

import FreeCAD
import Path.Op.Gui.Base as PathOpGui
from PySide import QtCore, QtGui

from . import PathTurnBaseGui, PathTurnLongThread, PathTurnThreadGui

_icon = Path(__file__).parent.parent / "Gui/Resources/Icons/CAM-TurnLongThread.svg"
LENGTHS = {"SectionLength": "sectionLength", "SectionClearance": "sectionClearance", "DepthOfCut": "depthOfCut"}
TOOLS = {"RoughController": "roughTool", "FinishController": "finishTool"}


def translate(text):
    return FreeCAD.Qt.translate("PathTurn", text)


def show_step(child, kind):
    """Give one of the sections' operations the view its own command would: its icon and its panel."""
    from . import PathTurnFinishGui, PathTurnRoughGui

    command = {"Rough": PathTurnRoughGui, "Finish": PathTurnFinishGui, "Thread": PathTurnThreadGui}[kind].Command
    child.ViewObject.Proxy = PathOpGui.ViewProvider(child.ViewObject, command.res)
    child.ViewObject.Proxy.setDeleteObjectsOnReject(False)  # cancelling its panel must not delete it
    child.ViewObject.Visibility = True


class TaskPanelOpPage(PathTurnThreadGui.TaskPanelOpPage):
    """The thread, as Turn Thread has it, and how it is cut in sections."""

    operation = "TurnLongThread"
    quantity_fields: ClassVar = {**PathTurnThreadGui.TaskPanelOpPage.quantity_fields, **LENGTHS}

    def getIcon(self, obj):
        return str(_icon)

    def getForm(self):
        form = super().getForm()
        self.addLengthRow(form, "sectionLength", translate("Section length"))
        self.addLengthRow(form, "sectionClearance", translate("Clearance from the bar"))
        self.addLengthRow(form, "depthOfCut", translate("Roughing depth of cut"))
        layout = form.layout()
        for name, label in (("roughTool", translate("Roughing tool")), ("finishTool", translate("Finishing tool"))):
            title, combo = QtGui.QLabel(label, form), QtGui.QComboBox(form)
            setattr(form, name, combo)
            setattr(form, name + "Label", title)
            row = layout.rowCount()
            layout.addWidget(title, row, 0)
            layout.addWidget(combo, row, 1)
        form.sections = QtGui.QLabel(form)
        form.sections.setWordWrap(True)
        layout.addWidget(form.sections, layout.rowCount(), 0, 1, max(1, layout.columnCount()))
        return form

    def works_in_a_bore(self, obj):
        return False  # a bore's thread is Turn Thread's

    def _fill_tools(self, obj):
        controllers = obj.Proxy.turning_controllers(obj)
        for prop, name in TOOLS.items():
            combo, held = getattr(self.form, name), getattr(obj, prop)
            blocked = combo.blockSignals(True)
            combo.clear()
            for controller in controllers:
                combo.addItem(f"T{controller.ToolNumber}  {controller.Label}", controller.Name)
            combo.setCurrentIndex(combo.findData(held.Name) if held is not None else -1)
            combo.blockSignals(blocked)

    def setOpFields(self, obj):
        super().setOpFields(obj)
        for prop in LENGTHS:
            self.quantitySpinBoxes[prop].updateWidget()
        self._fill_tools(obj)
        self._show_sections(obj)

    def getFields(self, obj):
        super().getFields(obj)
        for prop in LENGTHS:
            self.quantitySpinBoxes[prop].updateProperty()
        for prop, name in TOOLS.items():
            chosen = getattr(self.form, name).currentData()
            controller = obj.Document.getObject(chosen) if chosen else None
            if controller is not None and getattr(obj, prop) != controller:
                setattr(obj, prop, controller)
        try:
            obj.Proxy.sync(obj)
        except (ValueError, RuntimeError):
            pass  # the line below says what is missing, and the operation refuses to run until it is there
        self._show_sections(obj)

    def _show_sections(self, obj):
        self.form.sections.setText(translate("Sections: {summary}").format(summary=obj.Proxy.summary(obj)))

    def updateData(self, obj, prop):
        super().updateData(obj, prop)
        if prop in ("Base", "ToolController", "Sections", "Pitch", *LENGTHS, *TOOLS):
            self._show_sections(obj)

    def getSignalsForUpdate(self, obj):
        return (super().getSignalsForUpdate(obj)
                + [getattr(self.form, name).editingFinished for name in LENGTHS.values()]
                + [getattr(self.form, name).currentIndexChanged for name in TOOLS.values()])


def install():
    """Show the sections' operations under their Turn Long Thread in the tree, and delete them with it."""
    if getattr(PathOpGui.ViewProvider, "_turning_sections", False):
        return
    PathOpGui.ViewProvider._turning_sections = True
    native_delete = PathOpGui.ViewProvider.onDelete

    def claim_children(self):
        return list(getattr(getattr(self, "Object", None), "Sections", None) or ())

    def on_delete(self, vobj, arg2=None):
        operation = vobj.Object
        for child in list(getattr(operation, "Sections", None) or ()):
            operation.Document.removeObject(child.Name)
        return native_delete(self, vobj, arg2)

    PathOpGui.ViewProvider.claimChildren = claim_children
    PathOpGui.ViewProvider.onDelete = on_delete


install()

Command = PathOpGui.SetupOperation(
    "TurnLongThread", PathTurnBaseGui.stockCheckedFactory(PathTurnLongThread.Create), TaskPanelOpPage,
    "CAM-TurnLongThread", QtCore.QT_TRANSLATE_NOOP("PathTurnLongThread", "Turn Long Thread"),
    QtCore.QT_TRANSLATE_NOOP(
        "PathTurnLongThread", "Turn and thread a long thin part a section at a time, each held by the bar behind it"),
    PathTurnLongThread.SetupProperties)
