from pathlib import Path

import FreeCAD
import Path.Op.Gui.Base as PathOpGui
from PySide import QtGui

from PathTurnScripts.PathTurnBase import (
    FEED_MODE_PROPERTY,
    FEED_PER_MINUTE,
    FEED_PER_REV,
    FEED_PER_REV_PROPERTY,
    MAX_SPINDLE_SPEED_PROPERTY,
    SPINDLE_MODE_CSS,
    SPINDLE_MODE_PROPERTY,
    SPINDLE_MODE_RPM,
    SURFACE_SPEED_PROPERTY,
    SURFACE_SPEED_UNIT_PROPERTY,
    ensure_turning_spindle_properties,
)
from PathTurnScripts.PathTurnSpindle import (
    FEET_PER_MINUTE,
    METRES_PER_MINUTE,
    controller_feed_per_minute,
    feed_per_minute_shown,
    feed_per_minute_stored,
    feed_per_minute_unit,
    feed_per_rev_shown,
    feed_per_rev_stored,
    feed_per_rev_unit,
    set_controller_feed_per_minute,
    surface_speed_shown,
    surface_speed_stored,
)

SPINDLE_SPEED_PROPERTY = "SpindleSpeed"
FEED_PROPERTIES = ("HorizFeed", "VertFeed")


def translate(text):
    return FreeCAD.Qt.translate("PathTurn", text)


def _number(value):
    """A property's value as a number; a length reads back as a quantity."""
    return float(getattr(value, "Value", value) or 0)


class TaskPanelTurningSpindlePage(PathOpGui.TaskPanelPage):
    """Edit all of the selected Tool Controller's speed and feed settings for turning."""

    def getForm(self):
        form = QtGui.QWidget()
        layout = QtGui.QGridLayout(form)
        layout.setColumnStretch(1, 1)
        layout.setRowStretch(10, 1)

        self.controllerName = QtGui.QLabel(form)
        self.controllerName.setWordWrap(True)
        layout.addWidget(self.controllerName, 0, 0, 1, 2)

        def row(number, label, widget):
            title = QtGui.QLabel(translate(label), form)
            layout.addWidget(title, number, 0)
            layout.addWidget(widget, number, 1)
            return title

        self.units = QtGui.QComboBox(form)
        self.units.setToolTip(translate(
            "Units the speeds and feeds on this page are shown and entered in.\n"
            "Inch: ft/min, in/min and in/rev.\n"
            "Metric: m/min, mm/min and mm/rev."))
        self.shownUnit = METRES_PER_MINUTE
        row(1, "Units", self.units)

        self.spindleMode = QtGui.QComboBox(form)
        row(2, "Mode", self.spindleMode)

        self.spindleSpeed = QtGui.QSpinBox(form)
        self.spindleSpeed.setRange(0, 1_000_000)
        self.spindleSpeed.setSuffix(" RPM")
        self.spindleSpeedLabel = row(3, "Spindle speed", self.spindleSpeed)

        self.surfaceSpeed = QtGui.QDoubleSpinBox(form)
        self.surfaceSpeed.setRange(0, 1_000_000)
        self.surfaceSpeed.setDecimals(1)
        self.surfaceSpeed.setSingleStep(10)
        self.surfaceSpeedLabel = row(4, "Surface speed", self.surfaceSpeed)

        self.maxSpindleSpeed = QtGui.QSpinBox(form)
        self.maxSpindleSpeed.setRange(0, 1_000_000)
        self.maxSpindleSpeed.setSuffix(" RPM")
        self.maxSpindleSpeedLabel = row(5, "Maximum spindle speed", self.maxSpindleSpeed)

        self.feedMode = QtGui.QComboBox(form)
        self.feedMode.setToolTip(translate(
            "How the feed is given.\n"
            "Per minute: a fixed feed.\n"
            "Per revolution: the feed follows the spindle speed."))
        self.feedModeLabel = row(6, "Feed", self.feedMode)

        self.feedPerMinute = QtGui.QDoubleSpinBox(form)
        self.feedPerMinute.setRange(0, 1_000_000)
        self.feedPerMinute.setDecimals(1)
        self.feedPerMinuteLabel = row(7, "Feed per minute", self.feedPerMinute)

        self.feedPerRev = QtGui.QDoubleSpinBox(form)
        self.feedPerRev.setRange(0, 100)
        self.feedPerRevLabel = row(8, "Feed per revolution", self.feedPerRev)

        self.spindleNote = QtGui.QLabel(form)
        self.spindleNote.setWordWrap(True)
        layout.addWidget(self.spindleNote, 9, 0, 1, 2)
        return form

    def initPage(self, obj):
        self.setIcon(str(Path(__file__).parent.parent / "Gui/Resources/Icons/CAM-TurningAddon.svg"))
        self.updating = False
        self.spindleMode.currentIndexChanged.connect(self._updateSpindleFields)
        self.feedMode.currentIndexChanged.connect(self._updateSpindleFields)
        self.units.currentIndexChanged.connect(self._changeUnits)
        FreeCAD.addDocumentObserver(self)
        self.observing = True
        self.form.destroyed.connect(self.stopObserving)

    def cleanupPage(self, obj):
        self.stopObserving()

    def stopObserving(self, *args):
        if self.observing:
            FreeCAD.removeDocumentObserver(self)
            self.observing = False

    def getTitle(self, obj):
        return translate("Turning Speed and Feed")

    def _supportsCss(self, obj):
        return getattr(obj.Proxy, "supports_css", True)

    def _feedIsPitch(self, obj):
        """True for a thread: it advances one pitch per revolution and takes no feed from here."""
        return getattr(obj.Proxy, "feed_is_pitch", False)

    def getSignalsForUpdate(self, obj):
        signals = [self.units.currentIndexChanged, self.spindleSpeed.editingFinished]
        if not self._feedIsPitch(obj):
            signals.append(self.feedPerMinute.editingFinished)
        if self._supportsCss(obj):
            signals += [
                self.spindleMode.currentIndexChanged,
                self.surfaceSpeed.editingFinished,
                self.maxSpindleSpeed.editingFinished,
                self.feedMode.currentIndexChanged,
                self.feedPerRev.editingFinished,
            ]
        return signals

    def updateData(self, obj, prop):
        if obj == self.obj and prop == "ToolController":
            self.setFields(obj)

    def slotChangedObject(self, obj, prop):
        if (obj == getattr(self.obj, "ToolController", None)
                and prop in ("Label", SPINDLE_MODE_PROPERTY, SURFACE_SPEED_PROPERTY,
                             SURFACE_SPEED_UNIT_PROPERTY, MAX_SPINDLE_SPEED_PROPERTY,
                             FEED_MODE_PROPERTY, FEED_PER_REV_PROPERTY,
                             SPINDLE_SPEED_PROPERTY, *FEED_PROPERTIES)):
            self.setFields(self.obj)

    def setFields(self, obj):
        if self.updating:
            return
        self.updating = True
        try:
            controller = getattr(obj, "ToolController", None)
            supports_css = self._supportsCss(obj)
            self.form.setEnabled(controller is not None)
            self.controllerName.setText(
                translate("Tool Controller: {name}").format(
                    name=controller.Label if controller else translate("None")))
            for widget in (self.surfaceSpeedLabel, self.surfaceSpeed,
                           self.maxSpindleSpeedLabel, self.maxSpindleSpeed,
                           self.feedModeLabel, self.feedMode, self.feedPerRevLabel, self.feedPerRev):
                widget.setVisible(supports_css)
            for widget in (self.feedPerMinuteLabel, self.feedPerMinute):
                widget.setVisible(not self._feedIsPitch(obj))

            mode, feed_mode = SPINDLE_MODE_RPM, FEED_PER_MINUTE
            if controller is not None:
                ensure_turning_spindle_properties(controller, obj)
                self.shownUnit = str(getattr(controller, SURFACE_SPEED_UNIT_PROPERTY, METRES_PER_MINUTE))
                if supports_css:
                    mode = str(getattr(controller, SPINDLE_MODE_PROPERTY, SPINDLE_MODE_RPM))
                    feed_mode = str(getattr(controller, FEED_MODE_PROPERTY, FEED_PER_MINUTE))

            self._fill(self.units, (
                (translate("Inch: ft/min, in/min, in/rev"), FEET_PER_MINUTE),
                (translate("Metric: m/min, mm/min, mm/rev"), METRES_PER_MINUTE)), self.shownUnit)
            if supports_css:
                self._fill(self.spindleMode, (
                    (translate("Fixed RPM"), SPINDLE_MODE_RPM),
                    (translate("Constant Surface Speed"), SPINDLE_MODE_CSS)), mode)
            else:
                self._fill(self.spindleMode, ((translate("Fixed RPM (required)"), SPINDLE_MODE_RPM),), mode)
            self.spindleMode.setEnabled(supports_css and controller is not None)
            self._fill(self.feedMode, (
                (translate("Per minute"), FEED_PER_MINUTE),
                (translate("Per revolution"), FEED_PER_REV)), feed_mode)
            self._showUnits()

            if controller is not None:
                self.spindleSpeed.setValue(int(round(_number(getattr(controller, SPINDLE_SPEED_PROPERTY, 0)))))
                self.surfaceSpeed.setValue(surface_speed_shown(
                    _number(getattr(controller, SURFACE_SPEED_PROPERTY, 0)), self.shownUnit))
                self.maxSpindleSpeed.setValue(int(_number(getattr(controller, MAX_SPINDLE_SPEED_PROPERTY, 0))))
                self.feedPerMinute.setValue(
                    feed_per_minute_shown(controller_feed_per_minute(controller), self.shownUnit))
                self.feedPerRev.setValue(feed_per_rev_shown(
                    _number(getattr(controller, FEED_PER_REV_PROPERTY, 0)), self.shownUnit))
            else:
                for widget in (self.spindleSpeed, self.surfaceSpeed, self.maxSpindleSpeed,
                               self.feedPerMinute, self.feedPerRev):
                    widget.setValue(0)

            self._enable(mode, feed_mode)
            if controller is None:
                note = translate("Select a Tool Controller to configure speed and feed.")
            elif supports_css:
                note = translate("Settings are shared by all operations using this Tool Controller.")
            elif self._feedIsPitch(obj):
                note = translate("A thread is cut at a fixed RPM. Its feed is one pitch per revolution.")
            else:
                note = translate("This operation always uses fixed RPM.")
            self.spindleNote.setText(note)
        finally:
            self.updating = False

    def getFields(self, obj):
        if self.updating:
            return
        controller = getattr(obj, "ToolController", None)
        if controller is None:
            return
        unit = self.units.currentData()

        def kept(stored, entered, shown, back, step):
            """The stored value, unless a different one was typed: a field shows fewer decimals
            than are stored, and looking at a value in the other units must not round it."""
            return stored if abs(entered - shown(stored, unit)) < step / 2 else back(entered, unit)

        self.updating = True
        try:
            ensure_turning_spindle_properties(controller, obj)
            values = [
                (SURFACE_SPEED_UNIT_PROPERTY, unit),
                (SPINDLE_SPEED_PROPERTY, float(self.spindleSpeed.value())),
            ]
            if self._supportsCss(obj):
                values += [
                    (SPINDLE_MODE_PROPERTY, self.spindleMode.currentData()),
                    (SURFACE_SPEED_PROPERTY, kept(
                        _number(getattr(controller, SURFACE_SPEED_PROPERTY, 0)), self.surfaceSpeed.value(),
                        surface_speed_shown, surface_speed_stored, 0.1)),
                    (MAX_SPINDLE_SPEED_PROPERTY, self.maxSpindleSpeed.value()),
                    (FEED_MODE_PROPERTY, self.feedMode.currentData()),
                    (FEED_PER_REV_PROPERTY, kept(
                        _number(getattr(controller, FEED_PER_REV_PROPERTY, 0)), self.feedPerRev.value(),
                        feed_per_rev_shown, feed_per_rev_stored, self._feedStep())),
                ]
            for name, value in values:
                current = getattr(controller, name)
                if (_number(current) if isinstance(value, float) else current) != value:
                    setattr(controller, name, value)
            if not self._feedIsPitch(obj):
                stored = controller_feed_per_minute(controller)
                feed = kept(stored, self.feedPerMinute.value(), feed_per_minute_shown, feed_per_minute_stored, 0.1)
                if feed != stored:
                    set_controller_feed_per_minute(controller, feed)
        finally:
            self.updating = False

    @staticmethod
    def _fill(combo, items, current):
        """Give a combo its choices and select the one whose data is `current`."""
        blocked = combo.blockSignals(True)
        try:
            combo.clear()
            for text, data in items:
                combo.addItem(text, data)
            combo.setCurrentIndex(max(0, combo.findData(current)))
        finally:
            combo.blockSignals(blocked)

    def _enable(self, mode, feed_mode):
        supports_css = self._supportsCss(self.obj)
        is_css = supports_css and mode == SPINDLE_MODE_CSS
        per_rev = supports_css and feed_mode == FEED_PER_REV
        self.spindleSpeed.setEnabled(not is_css)
        self.surfaceSpeed.setEnabled(is_css)
        self.maxSpindleSpeed.setEnabled(is_css)
        self.feedPerMinute.setEnabled(not per_rev)
        self.feedPerRev.setEnabled(per_rev)

    def _updateSpindleFields(self, *args):
        self._enable(self.spindleMode.currentData(), self.feedMode.currentData())

    def _changeUnits(self, *args):
        """Show the same speeds and feeds in the newly chosen units."""
        unit = self.units.currentData()
        if unit != self.shownUnit:
            surface = surface_speed_stored(self.surfaceSpeed.value(), self.shownUnit)
            per_minute = feed_per_minute_stored(self.feedPerMinute.value(), self.shownUnit)
            per_rev = feed_per_rev_stored(self.feedPerRev.value(), self.shownUnit)
            self.shownUnit = unit
            self._showUnits()
            self.surfaceSpeed.setValue(surface_speed_shown(surface, unit))
            self.feedPerMinute.setValue(feed_per_minute_shown(per_minute, unit))
            self.feedPerRev.setValue(feed_per_rev_shown(per_rev, unit))

    def _feedStep(self):
        """The last place the feed per revolution field shows."""
        return 0.0001 if self.shownUnit == FEET_PER_MINUTE else 0.001

    def _showUnits(self):
        inch = self.shownUnit == FEET_PER_MINUTE
        self.surfaceSpeed.setSuffix(" " + self.shownUnit)
        self.feedPerMinute.setSuffix(" " + feed_per_minute_unit(self.shownUnit))
        self.feedPerMinute.setSingleStep(1 if inch else 10)
        self.feedPerRev.setDecimals(4 if inch else 3)
        self.feedPerRev.setSingleStep(0.001 if inch else 0.01)
        self.feedPerRev.setSuffix(" " + feed_per_rev_unit(self.shownUnit))


class TaskPanelToolControllerWithSpindlePage(PathOpGui.TaskPanelToolControllerPage):
    def initPage(self, obj):
        super().initPage(obj)
        # CAM has no extra-page hook; insert after this page before its init loop advances.
        index = self.parent.featurePages.index(self) + 1
        self.parent.featurePages.insert(index, TaskPanelTurningSpindlePage(obj, self.features))
