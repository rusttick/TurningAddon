"""FreeCAD task panel and command for threading, outside and in a bore."""

from pathlib import Path

import FreeCAD
import Path.Base.Gui.Util as PathGuiUtil
import Path.Op.Gui.Base as PathOpGui
from PySide import QtCore, QtGui

from . import PathTurnBaseGui
from . import PathTurnThread
from protolathe import thread_limits


_icon = Path(__file__).parent.parent / "Gui/Resources/Icons/CAM-TurnThread.svg"


class TaskPanelFacePage(PathOpGui.TaskPanelBaseGeometryPage):
    """A page holding the one face an operation is cut on."""

    page_title = ""  # not "title": FreeCAD's page sets that itself
    face_of = None  # (shape, face name) -> the face, or ValueError

    def __init__(self, obj, features):
        super().__init__(obj, features)
        self.panelTitle = self.page_title

    def getTitle(self, obj):
        return FreeCAD.Qt.translate("PathTurn", self.page_title)

    def modifyPanel(self, panel):
        # It takes one face: no list to build up, and none to share with other operations.
        super().modifyPanel(panel)
        for widget in (panel.label, panel.clearBase, panel.geometryImportList, panel.geometryImportButton):
            widget.hide()
        panel.baseList.setMaximumHeight(3 * panel.baseList.fontMetrics().height())
        panel.addBase.setText(FreeCAD.Qt.translate("PathTurn", "Use Selected Face"))
        panel.addBase.setEnabled(False)

    def setFields(self, obj):
        super().setFields(obj)
        self.form.deleteBase.setEnabled(self.form.baseList.count() > 0)

    def resizeBaseList(self):
        pass  # it holds one face

    def deleteBase(self):
        """Remove the one face, selected in the list or not."""
        self.clearBase()
        self.setFields(self.obj)

    def updateSelection(self, obj, selection):
        self.form.addBase.setEnabled(
            len(selection) == 1 and self.selectionSupportedAsBaseGeometry(selection[0], True))

    def selectionSupportedAsBaseGeometry(self, sel, ignoreErrors):
        names = sel.SubElementNames
        if len(names) != 1 or not hasattr(sel.Object, "Shape"):
            return False
        try:
            self.face_of(sel.Object.Shape, names[0])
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


class TaskPanelThreadFacePage(PathOpGui.TaskPanelBaseGeometryPage):
    """The page holding the faces of a thread: the cylinder it is cut on, and any others that stretch its limits."""

    def __init__(self, obj, features):
        super().__init__(obj, features)
        self.panelTitle = self.getTitle(obj)

    def getTitle(self, obj):
        return FreeCAD.Qt.translate("PathTurn", "Thread Face")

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
                    PathTurnThread.face_span(selected.Object.Shape, name)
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
    """The thread itself: what thread it is, how the control cuts it, and what the selected face gives."""

    operation = "TurnThread"
    taskPanelBaseGeometryPage = TaskPanelThreadFacePage
    quantity_fields = {
        **PathTurnBaseGui.TaskPanelTurnBase.quantity_fields,
        "Pitch": "pitch",
        "MinDiameter": "threadMinor",
    }
    thread_options = ("threadPassesLabel", "threadPasses", "threadStartsLabel", "threadStarts",
                      "plungeAngleLabel", "plungeAngle", "runInLabel", "runIn")

    def getIcon(self, obj):
        return str(_icon)

    def getForm(self):
        form = super().getForm()
        form.threadStandard.currentIndexChanged.connect(self._standard_changed)
        for combo in (form.threadSize, form.threadPitch):
            # `activated` as well: choosing the entry a typed value replaced changes no index.
            for signal in (combo.currentIndexChanged, combo.activated, combo.lineEdit().editingFinished):
                signal.connect(self._thread_changed)
        form.runOutLabel = QtGui.QLabel(FreeCAD.Qt.translate("PathTurn", "Run-out past the back"), form)
        form.runOut = QtGui.QDoubleSpinBox(form)
        form.runOut.setRange(0.0, 50.0)
        form.runOut.setDecimals(1)
        form.runOut.setSingleStep(0.5)
        form.runOut.setSuffix(FreeCAD.Qt.translate("PathTurn", " pitches"))
        layout = form.layout()
        row = layout.rowCount()
        layout.addWidget(form.runOutLabel, row, 0)
        layout.addWidget(form.runOut, row, 1)
        return form

    def initPage(self, obj):
        super().initPage(obj)
        # A Custom thread's other diameter: the minor outside, the major in a bore. One field shows either.
        self.typed_diameters = {
            False: self.quantitySpinBoxes["MinDiameter"],
            True: PathGuiUtil.QuantitySpinBox(self.form.threadMinor, obj, "MaxDiameter")}
        self._show_typed_diameter(obj)

    def works_in_a_bore(self, obj):
        return obj.Proxy.is_bore(obj)

    def help_variant(self, obj):
        return "Internal" if self.works_in_a_bore(obj) else ""

    def _show_typed_diameter(self, obj):
        """Bind the typed diameter's field to the one the selected face does not give."""
        inside = self.works_in_a_bore(obj)
        self.quantitySpinBoxes.pop("MinDiameter", None)
        self.quantitySpinBoxes.pop("MaxDiameter", None)
        name = "MaxDiameter" if inside else "MinDiameter"
        field = self.typed_diameters[inside]
        field.attachTo(obj, name)
        self.quantitySpinBoxes[name] = field
        field.updateWidget()
        self.form.threadMinorLabel.setText(
            FreeCAD.Qt.translate("PathTurn", "Major diameter") if inside
            else FreeCAD.Qt.translate("PathTurn", "Minor diameter"))

    def _typed_diameter(self):
        return self.quantitySpinBoxes.get("MaxDiameter") or self.quantitySpinBoxes["MinDiameter"]

    def _show_end_fields(self, obj):
        """Run-out is for a thread in a bore that goes through the part."""
        leaves = obj.Proxy.is_bore(obj)
        self.form.runOutLabel.setVisible(leaves)
        self.form.runOut.setVisible(leaves)

    def _fill_combo(self, combo, choices, selected=None, typed=None):
        """Give a list its choices and select one by its value, or show what was typed in place of a choice.

        With neither it selects nothing: before a face is picked there is no size or pitch to suggest,
        and the first in the list must not pass for a choice.
        """
        blocked = combo.blockSignals(True)
        combo.clear()
        for label, value in choices:
            combo.addItem(label, value)
        index = combo.findData(selected)
        combo.setCurrentIndex(index if index >= 0 else (0 if choices and selected is not None else -1))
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
        diameter, inside = self.obj.Proxy.face_diameter(self.obj), self.works_in_a_bore(self.obj)
        pitch = self._pitch() or self.obj.Pitch.Value
        return thread_limits.nearest_size(self._standard(), diameter, pitch, inside).name if diameter else None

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
        inside = self.works_in_a_bore(self.obj)
        usual = thread_limits.usual_pitch(standard, diameter, inside) if pitches and diameter else None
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
        standard, inside = self._standard(), self.works_in_a_bore(self.obj)
        choices = []
        if standard != "Custom":
            diameter, pitch = self.obj.Proxy.face_diameter(self.obj), self._pitch()
            for fit in thread_limits.classes(standard, inside):
                label = fit
                try:
                    size = PathTurnThread.nominal_size(standard, self._size(), diameter or 0, pitch or 0, inside)
                    held = thread_limits.limits(standard, size, pitch or 0, fit)
                    fault = PathTurnThread.blank_fault(diameter, held, inside) if diameter else ""
                    if fault:
                        label += f"  ({fault})"
                except ValueError:
                    pass
                choices.append((label, fit))
        current = self.form.threadClass.currentData() if self.form.threadClass.count() else self.obj.ThreadClass
        if choices and current not in [fit for _, fit in choices]:
            current = thread_limits.default_class(standard, inside)
        self._fill_combo(self.form.threadClass, choices, current)

    def _fit(self):
        """The class to store: empty for the standard's usual one."""
        value = self.form.threadClass.currentData()
        usual = thread_limits.default_class(self._standard(), self.works_in_a_bore(self.obj))
        return "" if not value or value == usual else value

    def _standard_changed(self, *args):
        """Another standard was chosen: its nearest size and usual pitch, not what was typed for the last."""
        self._show_standard(keep=False)

    def _show_standard(self, keep=True):
        self._populate_pitches(keep)
        self._populate_sizes(keep)  # after the pitch: the size a bore is for depends on it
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
            self._typed_diameter().updateProperty()
        else:
            obj.Proxy.setThread(obj, standard, self._pitch(), self._size(), self._fit())
        obj.SpringPasses = self.form.springPasses.value()
        obj.Passes = self.form.threadPasses.value()
        obj.Starts = self.form.threadStarts.value()
        if abs(obj.PlungeAngle.Value - self.form.plungeAngle.value()) > 0.005:
            obj.PlungeAngle = self.form.plungeAngle.value()
        if abs(obj.RunIn - self.form.runIn.value()) > 0.05:
            obj.RunIn = self.form.runIn.value()
        if abs(obj.RunOut - self.form.runOut.value()) > 0.05:
            obj.RunOut = self.form.runOut.value()
        obj.Proxy.diameters_from_face(obj)
        if standard == "Custom":
            self._typed_diameter().updateWidget()
        self._show_face(obj)

    def _show_face(self, obj):
        """Say what the selected face gives, or why it cannot be threaded."""
        summary = obj.Proxy.face_summary(obj)
        self.form.threadFace.setText(
            FreeCAD.Qt.translate("PathTurn", "Thread face: {summary}").format(summary=summary) if summary else
            FreeCAD.Qt.translate("PathTurn", "No thread face. Select the faces of the thread on the Thread Face page."))

    def updateData(self, obj, prop):
        super().updateData(obj, prop)
        if prop == "Base" and self.form.threadStandard.count():
            self._show_typed_diameter(obj)
            self._show_standard()  # another face: another nearest size, usual pitch and blank
        if prop == "Base":
            self._show_end_fields(obj)
        if prop in ("Base", "MinDiameter", "MaxDiameter", "ToolController", "StartDepth", "FinalDepth"):
            self._show_face(obj)

    def setOpFields(self, obj):
        self.form.threadStandardLabel.show()
        self.form.threadStandard.show()
        choices = [("Custom", "Custom")]
        choices.extend((standard, standard) for standard in thread_limits.STANDARDS)
        self._fill_combo(self.form.threadStandard, choices, str(obj.ThreadStandard))
        self._show_standard()

        self.quantitySpinBoxes["Pitch"].updateWidget()
        self._typed_diameter().updateWidget()
        self.form.springPassesLabel.show()
        self.form.springPasses.show()
        self.form.springPasses.setValue(obj.SpringPasses)
        for name in (*self.thread_options, "threadFace"):
            getattr(self.form, name).show()
        for widget, value in ((self.form.threadPasses, obj.Passes), (self.form.threadStarts, obj.Starts),
                              (self.form.plungeAngle, obj.PlungeAngle.Value), (self.form.runIn, obj.RunIn),
                              (self.form.runOut, obj.RunOut)):
            blocked = widget.blockSignals(True)
            widget.setValue(value)
            widget.blockSignals(blocked)
        self._show_end_fields(obj)
        self._show_face(obj)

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
                   self.form.runOut.editingFinished])


Command = PathOpGui.SetupOperation(
    "TurnThread", PathTurnBaseGui.stockCheckedFactory(PathTurnThread.Create), TaskPanelOpPage, "CAM-TurnThread",
    QtCore.QT_TRANSLATE_NOOP("PathTurnThread", "Turn Thread"),
    QtCore.QT_TRANSLATE_NOOP(
        "PathTurnThread", "Cut a straight thread on a selected face of the model, outside or in a bore"),
    PathTurnThread.SetupProperties)
