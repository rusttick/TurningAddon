"""FreeCAD task panel and command for external threading."""

from pathlib import Path

import FreeCAD
import FreeCADGui
import Path.Op.Gui.Base as PathOpGui
from PySide import QtCore

from . import PathTurnBaseGui
from . import PathTurnThread
from protolathe import thread_limits


_icon = Path(__file__).parent.parent / "Gui/Resources/Icons/CAM-TurnThread.svg"


class TaskPanelThreadFacePage(PathOpGui.TaskPanelBaseGeometryPage):
    """The page holding the one face a thread is cut on."""

    def __init__(self, obj, features):
        super().__init__(obj, features)
        self.panelTitle = "Thread Face"

    def getTitle(self, obj):
        return FreeCAD.Qt.translate("PathTurn", "Thread Face")

    def selectionSupportedAsBaseGeometry(self, sel, ignoreErrors):
        names = sel.SubElementNames
        if len(names) != 1 or not hasattr(sel.Object, "Shape"):
            return False
        try:
            PathTurnThread.thread_face(sel.Object.Shape, names[0])
        except ValueError as error:
            if not ignoreErrors:
                FreeCAD.Console.PrintWarning(f"{error}\n")
            return False
        return True

    def addBaseGeometry(self, selection):
        """Take the selected face in place of the one held."""
        if len(selection) != 1 or not self.selectionSupportedAsBaseGeometry(selection[0], False):
            return False
        self.obj.Base = []
        return super().addBaseGeometry(selection)


class TaskPanelOpPage(PathTurnBaseGui.TaskPanelTurnBase):
    """The thread itself: what thread it is, how the control cuts it, and what the selected face gives."""

    taskPanelBaseGeometryPage = TaskPanelThreadFacePage
    quantity_fields = {
        **PathTurnBaseGui.TaskPanelTurnBase.quantity_fields,
        "Pitch": "pitch",
        "MinDiameter": "threadMinor",
    }
    thread_options = ("threadPassesLabel", "threadPasses", "threadStartsLabel", "threadStarts",
                      "plungeAngleLabel", "plungeAngle", "runInLabel", "runIn", "endsInMaterial")

    def getIcon(self, obj):
        return str(_icon)

    def getForm(self):
        form = super().getForm()
        form.threadStandard.currentIndexChanged.connect(self._standard_changed)
        for combo in (form.threadSize, form.threadPitch):
            # `activated` as well: choosing the entry a typed value replaced changes no index.
            for signal in (combo.currentIndexChanged, combo.activated, combo.lineEdit().editingFinished):
                signal.connect(self._thread_changed)
        return form

    def _fill_combo(self, combo, choices, selected=None, typed=None):
        """Give a list its choices and select one by its value, or show what was typed in place of a choice."""
        blocked = combo.blockSignals(True)
        combo.clear()
        for label, value in choices:
            combo.addItem(label, value)
        index = combo.findData(selected)
        combo.setCurrentIndex(index if index >= 0 else (0 if choices else -1))
        if index < 0 and typed:
            combo.setEditText(typed)
        combo.blockSignals(blocked)

    @staticmethod
    def _chosen(combo):
        """A list's selected value, or the text typed over it."""
        text = combo.currentText().strip()
        if combo.currentIndex() >= 0 and combo.itemText(combo.currentIndex()) == text:
            return combo.currentData(), None
        return None, text

    def _standard(self):
        return self.form.threadStandard.currentData()

    def _nearest_size(self):
        """The listed size nearest the face: what an empty Thread Size means."""
        diameter = self.obj.Proxy.face_diameter(self.obj)
        return thread_limits.nearest_size(self._standard(), diameter).name if diameter else None

    def _populate_sizes(self, keep=True):
        """The standard's sizes, at the operation's own if it is kept, else at the one nearest the face."""
        standard = self._standard()
        names = [size.name for size in thread_limits.sizes(standard)] if standard != "Custom" else []
        held = self.obj.ThreadSize.strip() if keep else ""
        self._fill_combo(self.form.threadSize, [(name, name) for name in names],
                         held or (self._nearest_size() if names else None), typed=held)

    def _populate_pitches(self, keep=True):
        """The standard's pitches, at the operation's own or, failing that, the usual one for the face.

        A pitch the standard does not list is shown as typed, if it is kept.
        """
        standard = self._standard()
        pitches = thread_limits.pitches(standard) if standard != "Custom" else []
        diameter, held = self.obj.Proxy.face_diameter(self.obj), self.obj.Pitch.Value
        listed = next((pitch for pitch, _ in pitches if abs(pitch - held) < 1e-6), None)
        usual = thread_limits.usual_pitch(standard, diameter) if pitches and diameter else None
        typed = None
        if pitches and listed is None and held > 0 and keep:  # a special pitch
            typed = f"{thread_limits.MM_PER_INCH / held:g} TPI" if standard == "Imperial" else f"{held:g} mm"
        self._fill_combo(self.form.threadPitch, [
            (f"{tpi:g} TPI" if tpi else f"{pitch:g} mm", pitch) for pitch, tpi in pitches],
            listed if listed is not None or typed else usual, typed=typed)

    def _pitch(self):
        """The pitch chosen or typed, in mm: threads per inch for Imperial, mm for Metric. None if unreadable."""
        value, typed = self._chosen(self.form.threadPitch)
        if typed is None:
            return value
        try:
            number = float(typed.replace("TPI", "").replace("mm", "").strip())
        except ValueError:
            return None
        if number <= 0:
            return None
        return thread_limits.MM_PER_INCH / number if self._standard() == "Imperial" else number

    def _size(self):
        """The size to store: empty for the one nearest the face, so it follows the model."""
        value, typed = self._chosen(self.form.threadSize)
        value = typed if typed is not None else value
        return "" if not value or value == self._nearest_size() else value

    def _populate_classes(self):
        """The standard's classes, each marked when the face is no blank for it."""
        standard = self._standard()
        choices = []
        if standard != "Custom":
            diameter, pitch = self.obj.Proxy.face_diameter(self.obj), self._pitch()
            for fit in thread_limits.classes(standard):
                label = fit
                try:
                    size = PathTurnThread.nominal_size(standard, self._size(), diameter or 0)
                    low, high = thread_limits.limits(standard, size, pitch or 0, fit).major
                    if diameter and not low - 1e-6 <= diameter <= high + 1e-6:
                        label += FreeCAD.Qt.translate("PathTurn", "  (face outside its major limits)")
                except ValueError:
                    pass
                choices.append((label, fit))
        current = self.form.threadClass.currentData() if self.form.threadClass.count() else self.obj.ThreadClass
        if choices and current not in [fit for _, fit in choices]:
            current = thread_limits.default_class(standard)
        self._fill_combo(self.form.threadClass, choices, current)

    def _fit(self):
        """The class to store: empty for the standard's usual one."""
        value = self.form.threadClass.currentData()
        return "" if not value or value == thread_limits.default_class(self._standard()) else value

    def _standard_changed(self, *args):
        """Another standard was chosen: its nearest size and usual pitch, not what was typed for the last."""
        self._show_standard(keep=False)

    def _show_standard(self, keep=True):
        self._populate_sizes(keep)
        self._populate_pitches(keep)
        self.form.threadClass.clear()
        self._populate_classes()
        self._update_thread_visibility()

    def _thread_changed(self, *args):
        self._populate_classes()

    def _update_thread_visibility(self, *args):
        listed = self._standard() != "Custom"
        for name in ("threadSizeLabel", "threadSize", "threadPitchLabel", "threadPitch", "threadClassLabel",
                     "threadClass"):
            getattr(self.form, name).setVisible(listed)
        for name in ("pitchLabel", "pitch", "threadMinorLabel", "threadMinor"):
            getattr(self.form, name).setVisible(not listed)
        self.form.pitch.setEnabled(not listed)

    def getFields(self, obj):
        super().getFields(obj)
        standard = self._standard()
        if standard == "Custom":
            obj.Proxy.setThread(obj, standard, size="", fit="")
            self.quantitySpinBoxes["Pitch"].updateProperty()
            self.quantitySpinBoxes["MinDiameter"].updateProperty()
        else:
            obj.Proxy.setThread(obj, standard, self._pitch(), self._size(), self._fit())
        obj.SpringPasses = self.form.springPasses.value()
        obj.Passes = self.form.threadPasses.value()
        obj.Starts = self.form.threadStarts.value()
        if abs(obj.PlungeAngle.Value - self.form.plungeAngle.value()) > 0.005:
            obj.PlungeAngle = self.form.plungeAngle.value()
        if abs(obj.RunIn - self.form.runIn.value()) > 0.05:
            obj.RunIn = self.form.runIn.value()
        if obj.EndsInMaterial != self.form.endsInMaterial.isChecked():
            obj.EndsInMaterial = self.form.endsInMaterial.isChecked()
        obj.Proxy.diameters_from_face(obj)
        if standard == "Custom":
            self.quantitySpinBoxes["MinDiameter"].updateWidget()
        self._show_face(obj)

    def _show_face(self, obj):
        """Say what the selected face gives, or why it cannot be threaded."""
        summary = obj.Proxy.face_summary(obj)
        self.form.threadFace.setText(
            FreeCAD.Qt.translate("PathTurn", "Thread face: {summary}").format(summary=summary) if summary else
            FreeCAD.Qt.translate("PathTurn", "No thread face. Select the face to thread on the Thread Face page."))

    def updateData(self, obj, prop):
        super().updateData(obj, prop)
        if prop == "Base" and self.form.threadStandard.count():
            self._show_standard()  # another face: another nearest size, usual pitch and blank
        if prop in ("Base", "MinDiameter", "ToolController"):
            self._show_face(obj)

    def setOpFields(self, obj):
        self.form.threadStandardLabel.show()
        self.form.threadStandard.show()
        choices = [("Custom", "Custom")]
        choices.extend((standard, standard) for standard in thread_limits.STANDARDS)
        self._fill_combo(self.form.threadStandard, choices, str(obj.ThreadStandard))
        self._show_standard()

        self.quantitySpinBoxes["Pitch"].updateWidget()
        self.quantitySpinBoxes["MinDiameter"].updateWidget()
        self.form.pitch.setToolTip(FreeCAD.Qt.translate(
            "PathTurn", "Thread advance per spindle revolution."))
        self.form.threadPitch.setToolTip(FreeCAD.Qt.translate(
            "PathTurn", "The standard's pitches. Type another for a special thread: threads per inch for "
                        "Imperial, mm for Metric."))
        self.form.springPassesLabel.show()
        self.form.springPasses.show()
        self.form.passOffset.setToolTip(FreeCAD.Qt.translate(
            "PathTurn", "Maximum radial depth per pass."))
        self.form.springPasses.setValue(obj.SpringPasses)
        for name in (*self.thread_options, "threadFace"):
            getattr(self.form, name).show()
        for widget, value in ((self.form.threadPasses, obj.Passes), (self.form.threadStarts, obj.Starts),
                              (self.form.plungeAngle, obj.PlungeAngle.Value), (self.form.runIn, obj.RunIn)):
            blocked = widget.blockSignals(True)
            widget.setValue(value)
            widget.blockSignals(blocked)
        blocked = self.form.endsInMaterial.blockSignals(True)
        self.form.endsInMaterial.setChecked(obj.EndsInMaterial)
        self.form.endsInMaterial.blockSignals(blocked)
        self._show_face(obj)
        self.form.setToolTip(FreeCAD.Qt.translate(
            "PathTurn", "External thread on a face of the model.\n"
            "Requires spindle synchronization and run-in/run-out clearance."))

    def getSignalsForUpdate(self, obj):
        return (super().getSignalsForUpdate(obj)
                + [self.form.threadStandard.currentIndexChanged,
                   self.form.threadSize.currentIndexChanged, self.form.threadSize.activated,
                   self.form.threadSize.lineEdit().editingFinished,
                   self.form.threadPitch.currentIndexChanged, self.form.threadPitch.activated,
                   self.form.threadPitch.lineEdit().editingFinished,
                   self.form.threadClass.currentIndexChanged,
                   self.form.pitch.editingFinished, self.form.threadMinor.editingFinished,
                   self.form.springPasses.valueChanged,
                   self.form.threadPasses.valueChanged, self.form.threadStarts.valueChanged,
                   self.form.plungeAngle.editingFinished, self.form.runIn.editingFinished,
                   self.form.endsInMaterial.stateChanged])


Command = PathOpGui.SetupOperation(
    "TurnThread", PathTurnBaseGui.stockCheckedFactory(PathTurnThread.Create), TaskPanelOpPage, "CAM-TurnThread",
    QtCore.QT_TRANSLATE_NOOP("PathTurnThread", "Turn Thread"),
    QtCore.QT_TRANSLATE_NOOP(
        "PathTurnThread", "Cut a straight external thread on a selected face of the model"),
    PathTurnThread.SetupProperties)
