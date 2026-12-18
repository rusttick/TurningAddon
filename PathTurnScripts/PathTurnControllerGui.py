# SPDX-License-Identifier: LGPL-2.0-or-later
"""The turning Tool Controller editor, and the Tool tab of an operation's panel.

A turning tool's Tool Controller has one editor, wherever it is opened from: the job tree, the
job's own editor or an operation. The Tool tab chooses a Tool Controller and shows what it holds.
"""

import html
from pathlib import Path as FilePath

import FreeCAD
import FreeCADGui
import Path.Op.Gui.Base as PathOpGui
import Path.Tool.Controller as PathToolController
import Path.Tool.Gui.Controller as ControllerGui
from PathScripts import PathUtils
from PySide import QtCore, QtGui

from PathTurnScripts import PathTurnController, PathTurnHelp, PathTurnHelpGui
from PathTurnScripts.PathTurnBase import ensure_turning_spindle_properties
from PathTurnScripts.PathTurnBore import ensure_smallest_bore, smallest_bore
from PathTurnScripts.PathTurnSpindleGui import SpeedAndFeedFields

_ICONS = FilePath(__file__).resolve().parent.parent / "Gui" / "Resources" / "Icons"


def translate(text):
    return FreeCAD.Qt.translate("PathTurn", text)


def names(objects):
    return ", ".join(obj.Label for obj in objects)


def length_field(parent):
    """A field for a length of zero or more, in the user's units."""
    field = FreeCADGui.UiLoader().createWidget("Gui::QuantitySpinBox")
    field.setParent(parent)
    field.setProperty("unit", FreeCAD.Units.Quantity(1, FreeCAD.Units.Length).getUserPreferred()[2])
    field.setProperty("minimum", 0.0)
    return field


class ToolControllerDialog(QtGui.QDialog):
    """Edits one turning Tool Controller. OK writes it; Cancel leaves everything as it was."""

    def __init__(self, controller, parent=None):
        super().__init__(parent or FreeCADGui.getMainWindow())
        self.controller = controller
        ensure_turning_spindle_properties(controller, controller)
        self.setWindowTitle(translate("Tool Controller"))
        self.setWindowIcon(QtGui.QIcon(str(_ICONS / "CAM-TurnSpeedFeed.svg")))
        outer = QtGui.QVBoxLayout(self)
        form = QtGui.QWidget(self)
        outer.addWidget(form)
        layout = QtGui.QGridLayout(form)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setColumnStretch(1, 1)
        self.form = form

        self.usedBy = PathTurnHelpGui.WrappedText(form)
        self.usedBy.setText(self._used_by())
        layout.addWidget(self.usedBy, 0, 0, 1, 2)
        form.tcName = QtGui.QLineEdit(controller.Label, form)
        form.tcNumber = QtGui.QSpinBox(form)
        form.tcNumber.setRange(1, 99)
        form.tcNumber.setValue(controller.ToolNumber)
        form.tcNameLabel = QtGui.QLabel(translate("Name"), form)
        form.tcNumberLabel = QtGui.QLabel(translate("Tool number"), form)
        for row, name in enumerate(("tcName", "tcNumber"), 1):
            layout.addWidget(getattr(form, name + "Label"), row, 0)
            layout.addWidget(getattr(form, name), row, 1)

        needs = PathTurnController.needs(controller)
        self.speeds = SpeedAndFeedFields(form, controller, needs)
        self.on_a_bar = PathTurnController.works_in_bores(controller)
        if self.on_a_bar:
            form.smallestBore = length_field(form)
            form.smallestBore.setProperty("rawValue", smallest_bore(controller))
            form.smallestBoreLabel = QtGui.QLabel(translate("Smallest bore"), form)
            row = layout.rowCount()
            layout.addWidget(form.smallestBoreLabel, row, 0)
            layout.addWidget(form.smallestBore, row, 1)
        PathTurnHelpGui.set_tooltips(form, PathTurnHelp.CONTROLLER_FIELDS)
        PathTurnHelpGui.set_tooltips(self.speeds, PathTurnHelp.SPEED_FIELDS)
        PathTurnHelpGui.HelpFooter(form).show_help(PathTurnHelp.controller_editor(needs))

        buttons = QtGui.QDialogButtonBox(QtGui.QDialogButtonBox.Ok | QtGui.QDialogButtonBox.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        for mode in (self.speeds.spindleMode, self.speeds.feedMode):
            mode.currentIndexChanged.connect(lambda *_: QtCore.QTimer.singleShot(0, self.adjustSize))

    def _used_by(self):
        users = PathTurnController.operations(self.controller)
        if not users:
            return translate("No operation uses this tool yet.")
        if len(users) == 1:
            return translate("Used by <b>{names}</b>.").format(names=html.escape(names(users)))
        return translate("Used by <b>{names}</b>. A change here changes all of them.").format(
            names=html.escape(names(users)))

    def accept(self):
        number = self.form.tcNumber.value()
        owner = self._other_tool_with(number)
        if owner is not None:
            QtGui.QMessageBox.warning(
                self, translate("Tool number in use"),
                translate("{name} is tool {number} already, and is a different tool.").format(
                    name=owner.Label, number=number))
            return
        self.store()
        super().accept()

    def _other_tool_with(self, number):
        group = self.controller.getParentGroup()
        return ControllerGui.findConflictingToolController(
            group.Group if group else [], number, getattr(self.controller.Tool, "ToolBitID", None), self.controller)

    def store(self):
        controller = self.controller
        name = self.form.tcName.text().strip()
        if name and name != controller.Label:
            controller.Label = name
        if self.form.tcNumber.value() != controller.ToolNumber:
            controller.ToolNumber = self.form.tcNumber.value()
        self.speeds.store()
        if self.on_a_bar:
            bore = float(self.form.smallestBore.property("rawValue"))
            ensure_smallest_bore(controller)
            if abs(bore - smallest_bore(controller)) > 1e-6:
                controller.TurnSmallestBore = bore


def edit(controller, parent=None):
    """Open the editor. True when the Tool Controller was changed or confirmed with OK."""
    document = controller.Document
    own_step = not document.HasPendingTransaction  # an open panel's step takes the change in otherwise
    if own_step:
        document.openTransaction(translate("Edit Tool Controller"))
    accepted = bool(ToolControllerDialog(controller, parent).exec_())
    if own_step:
        if accepted:
            document.commitTransaction()
            document.recompute()
        else:
            document.abortTransaction()
    return accepted


class TaskPanelToolPage(PathOpGui.TaskPanelPage):
    """The Tool tab: which Tool Controller the operation uses, and what that one holds."""

    def getForm(self):
        form = QtGui.QWidget()
        layout = QtGui.QGridLayout(form)
        layout.setColumnStretch(1, 1)
        form.tool = QtGui.QComboBox(form)
        form.tool.setMinimumWidth(80)
        form.tool.setSizeAdjustPolicy(QtGui.QComboBox.AdjustToMinimumContentsLengthWithIcon)

        def row(name, label, widget):
            title = QtGui.QLabel(label, form)
            title.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)
            number = layout.rowCount()
            layout.addWidget(title, number, 0)
            layout.addWidget(widget, number, 1)
            setattr(form, name, widget)
            setattr(form, name + "Label", title)

        row("tool", translate("Tool"), form.tool)
        for name, label in (("speed", translate("Speed")), ("feed", translate("Feed")),
                            ("bore", translate("Smallest bore")), ("sharedWith", translate("Also used by"))):
            text = QtGui.QLabel(form)
            text.setWordWrap(True)
            row(name, label, text)

        form.problems = PathTurnHelpGui.WrappedText(form)
        layout.addWidget(form.problems, layout.rowCount(), 0, 1, 2)
        form.editTool = QtGui.QPushButton(translate("Edit Tool Controller…"), form)
        form.copyTool = QtGui.QPushButton(translate("Copy for This Operation…"), form)
        for button in (form.editTool, form.copyTool):
            button.setAutoDefault(False)
            layout.addWidget(button, layout.rowCount(), 0, 1, 2)
        return form

    def initPage(self, obj):
        self.setIcon(str(_ICONS / "CAM-TurnTool.svg"))
        self.panelTitle = "Tool"

    def getTitle(self, obj):
        return translate("Tool")

    def setFields(self, obj):
        self.keep_supported(obj)
        combo = self.form.tool
        blocked = combo.blockSignals(True)
        combo.clear()
        for controller in PathUtils.getToolControllers(obj):
            combo.addItem(f"T{controller.ToolNumber}  {controller.Label}", controller.Name)
        combo.setCurrentIndex(combo.findData(obj.ToolController.Name) if obj.ToolController else -1)
        combo.blockSignals(blocked)
        self.show_controller(obj)

    def getFields(self, obj):
        chosen = obj.Document.getObject(self.form.tool.currentData() or "")
        if chosen is not None and chosen != obj.ToolController:
            obj.ToolController = chosen

    def getSignalsForUpdate(self, obj):
        return [self.form.tool.currentIndexChanged]

    def registerSignalHandlers(self, obj):
        self.form.editTool.clicked.connect(self.edit_tool)
        self.form.copyTool.clicked.connect(self.copy_tool)

    def updateData(self, obj, prop):
        if prop == "ToolController":
            self.setFields(obj)
        elif prop in ("Mode", "Base"):
            self.show_controller(obj)

    def keep_supported(self, obj):
        """Give the operation a tool that suits it, if the job has one and it has not.

        True when the tool was changed.
        """
        if obj.Proxy.isToolSupported(obj, getattr(obj.ToolController, "Tool", None)):
            return False
        suited = PathUtils.getToolControllers(obj)
        if not suited:
            return False
        obj.ToolController = suited[0]
        return True

    def show_controller(self, obj):
        """Show what the operation takes from its Tool Controller, and what is wrong with that."""
        form, controller = self.form, obj.ToolController
        others = [user for user in PathTurnController.operations(controller) if user != obj] if controller else []
        bar = controller is not None and obj.Proxy.checks_the_bar(obj)
        if controller is not None:
            ensure_turning_spindle_properties(controller, obj)
            form.speed.setText(PathTurnController.describe_speed(controller, obj))
            form.feed.setText(PathTurnController.describe_feed(controller, obj))
            bore = smallest_bore(controller)
            form.bore.setText(
                FreeCAD.Units.Quantity(bore, FreeCAD.Units.Length).UserString if bore > 0 else translate("not set"))
            form.sharedWith.setText(names(others))
        for name, shown in (("speed", controller is not None), ("feed", controller is not None),
                            ("bore", bar), ("sharedWith", bool(others))):
            getattr(form, name).setVisible(shown)
            getattr(form, name + "Label").setVisible(shown)
        if controller is None:
            found = [translate("The job has no tool for this operation. Add one with the Turning Tool Library.")]
        elif not obj.Proxy.isToolSupported(obj, controller.Tool):
            found = [translate("This tool does not suit the operation, and the job has none that does.")]
        else:
            found = PathTurnController.problems(controller, obj) + PathTurnController.advice(controller, obj)
        form.problems.setText("".join(f"<p>⚠ {html.escape(text)}</p>" for text in found))
        form.problems.setVisible(bool(found))
        form.editTool.setVisible(controller is not None)
        form.copyTool.setVisible(bool(others))  # alone on its tool, an operation has its own settings already
        if hasattr(form, "helpFooter"):
            form.helpFooter.show_help(PathTurnHelp.tool_tab(shared=bool(others)))

    def edit_tool(self, *args):
        if edit(self.obj.ToolController, self.form.window()):
            self._changed()

    def copy_tool(self, *args):
        """Give the operation a Tool Controller of its own and open it; Cancel takes it away again."""
        shared = self.obj.ToolController
        job = PathUtils.findParentJob(self.obj)
        label = translate("{tool} for {operation}").format(tool=shared.Label, operation=self.obj.Label)
        own = PathTurnController.copy(shared, job, label)
        self.obj.ToolController = own
        if edit(own, self.form.window()):
            self._changed()
        else:
            self.obj.ToolController = shared
            self.obj.Document.removeObject(own.Name)
            self.setFields(self.obj)

    def _changed(self):
        self.obj.touch()
        self.setFields(self.obj)
        self.setDirty()


class _TurningToolControllerEdit:
    """Stands in for FreeCAD's dialog, which the job editor opens, and answers as it does."""

    def __init__(self, controller):
        self.controller = controller

    def exec_(self):
        return not edit(self.controller, QtGui.QApplication.activeWindow())


def not_posted_yet_is_no_warning():
    """Leave "The Job has not been post-processed" out of the Post Process dialog's warnings.

    The dialog is where a job is posted. FreeCAD's Quick Validate and its report still say it.
    """
    from Path.Main.Sanity.Sanity import CAMSanity
    from Path.Post.Gui.DlgPostProcess import PostProcessDialog

    if getattr(PostProcessDialog, "_turning_warnings", False):
        return
    PostProcessDialog._turning_warnings = True
    native = PostProcessDialog._populate_warnings

    def populate_warnings(self, *args, **kwargs):
        validate = CAMSanity.validate_job

        def without_the_note(job, overrides=None):
            return PathTurnController.asked_before_posting(*validate(job, overrides=overrides))

        CAMSanity.validate_job = staticmethod(without_the_note)
        try:
            return native(self, *args, **kwargs)
        finally:
            CAMSanity.validate_job = staticmethod(validate)

    PostProcessDialog._populate_warnings = populate_warnings


def install():
    """Open the turning editor for turning tools wherever FreeCAD opens its own, and mend its copy."""
    if getattr(ControllerGui, "_turning_editor", False):
        return
    ControllerGui._turning_editor = True
    PathTurnController.check_before_posting()
    not_posted_yet_is_no_warning()

    native_dialog, native_edit = ControllerGui.DlgToolControllerEdit, ControllerGui.ViewProvider.setEdit
    native_copy = PathToolController.copyTC

    def dialog(controller):
        return (_TurningToolControllerEdit if PathTurnController.is_turning(controller) else native_dialog)(controller)

    def set_edit(self, vobj=None, mode=0):
        controller = (vobj or self.vobj).Object
        if mode == 0 and PathTurnController.is_turning(controller):
            edit(controller)
            return False  # a dialog, already closed: there is no edit mode to stay in
        return native_edit(self, vobj, mode)

    def copy_controller(controller, job):
        new = native_copy(controller, job)
        PathTurnController.copy_turning_settings(controller, new)
        return new

    ControllerGui.DlgToolControllerEdit = dialog
    ControllerGui.ViewProvider.setEdit = set_edit
    PathToolController.copyTC = copy_controller
