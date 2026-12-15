"""The speed and feed fields of the turning Tool Controller editor."""

import FreeCAD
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


def translate(text):
    return FreeCAD.Qt.translate("PathTurn", text)


def _number(value):
    """A property's value as a number; a length reads back as a quantity."""
    return float(getattr(value, "Value", value) or 0)


class SpeedAndFeedFields:
    """A Tool Controller's speed and feed, showing only the fields that count.

    `needs` says which count for the operations using it: see PathTurnController.Needs. Adds its
    rows to the end of the form's grid. Nothing is written to the Tool Controller before store().
    """

    def __init__(self, form, controller, needs):
        self.controller, self.needs, self.rows = controller, needs, {}
        layout = form.layout()

        def row(label, widget):
            title = QtGui.QLabel(translate(label), form)
            number = layout.rowCount()
            layout.addWidget(title, number, 0)
            layout.addWidget(widget, number, 1)
            return title

        self.units = QtGui.QComboBox(form)
        self.shownUnit = METRES_PER_MINUTE
        self.unitsLabel = row("Units", self.units)

        self.spindleMode = QtGui.QComboBox(form)
        self.spindleModeLabel = row("Speed", self.spindleMode)

        self.surfaceSpeed = QtGui.QDoubleSpinBox(form)
        self.surfaceSpeed.setRange(0, 1_000_000)
        self.surfaceSpeed.setDecimals(1)
        self.surfaceSpeed.setSingleStep(10)
        self.surfaceSpeedLabel = row("Surface speed", self.surfaceSpeed)

        self.maxSpindleSpeed = QtGui.QSpinBox(form)
        self.maxSpindleSpeed.setRange(0, 1_000_000)
        self.maxSpindleSpeed.setSuffix(" RPM")
        self.maxSpindleSpeedLabel = row("Maximum spindle speed", self.maxSpindleSpeed)

        self.spindleSpeed = QtGui.QSpinBox(form)
        self.spindleSpeed.setRange(0, 1_000_000)
        self.spindleSpeed.setSuffix(" RPM")
        self.spindleSpeedLabel = row("Spindle speed", self.spindleSpeed)

        self.feedMode = QtGui.QComboBox(form)
        self.feedModeLabel = row("Feed", self.feedMode)

        self.feedPerMinute = QtGui.QDoubleSpinBox(form)
        self.feedPerMinute.setRange(0, 1_000_000)
        self.feedPerMinute.setDecimals(1)
        self.feedPerMinuteLabel = row("Feed per minute", self.feedPerMinute)

        self.feedPerRev = QtGui.QDoubleSpinBox(form)
        self.feedPerRev.setRange(0, 100)
        self.feedPerRevLabel = row("Feed per revolution", self.feedPerRev)

        self.load()
        self.units.currentIndexChanged.connect(self.change_units)
        self.spindleMode.currentIndexChanged.connect(self.show_rows)
        self.feedMode.currentIndexChanged.connect(self.show_rows)

    def load(self):
        """Fill the fields from the Tool Controller."""
        controller = self.controller
        self.shownUnit = str(getattr(controller, SURFACE_SPEED_UNIT_PROPERTY, METRES_PER_MINUTE))
        self._fill(self.units, (
            (translate("Inch"), FEET_PER_MINUTE),
            (translate("Metric"), METRES_PER_MINUTE)), self.shownUnit)
        self._fill(self.spindleMode, (
            (translate("Constant Surface Speed"), SPINDLE_MODE_CSS),
            (translate("Fixed RPM"), SPINDLE_MODE_RPM)),
            str(getattr(controller, SPINDLE_MODE_PROPERTY, SPINDLE_MODE_RPM)))
        self._fill(self.feedMode, (
            (translate("Per revolution"), FEED_PER_REV),
            (translate("Per minute"), FEED_PER_MINUTE)),
            str(getattr(controller, FEED_MODE_PROPERTY, FEED_PER_MINUTE)))
        self._show_units()
        self.spindleSpeed.setValue(round(_number(getattr(controller, SPINDLE_SPEED_PROPERTY, 0))))
        self.surfaceSpeed.setValue(surface_speed_shown(
            _number(getattr(controller, SURFACE_SPEED_PROPERTY, 0)), self.shownUnit))
        self.maxSpindleSpeed.setValue(int(_number(getattr(controller, MAX_SPINDLE_SPEED_PROPERTY, 0))))
        self.feedPerMinute.setValue(feed_per_minute_shown(controller_feed_per_minute(controller), self.shownUnit))
        self.feedPerRev.setValue(feed_per_rev_shown(
            _number(getattr(controller, FEED_PER_REV_PROPERTY, 0)), self.shownUnit))
        self.show_rows()

    def store(self):
        """Write to the Tool Controller what the shown fields say; a field not shown is left as it is."""
        controller, unit = self.controller, self.units.currentData()

        def kept(stored, entered, shown, back, step):
            """The stored value, unless a different one was typed: a field shows fewer decimals
            than are stored, and looking at a value in the other units must not round it."""
            return stored if abs(entered - shown(stored, unit)) < step / 2 else back(entered, unit)

        values = [(SURFACE_SPEED_UNIT_PROPERTY, unit)] if self.rows["units"] else []
        if self.rows["spindleSpeed"]:
            values.append((SPINDLE_SPEED_PROPERTY, kept(
                _number(getattr(controller, SPINDLE_SPEED_PROPERTY, 0)), self.spindleSpeed.value(),
                lambda stored, _: round(stored), lambda entered, _: float(entered), 1)))
        if self.rows["spindleMode"]:
            values.append((SPINDLE_MODE_PROPERTY, self.spindleMode.currentData()))
        if self.rows["surfaceSpeed"]:
            values += [
                (SURFACE_SPEED_PROPERTY, kept(
                    _number(getattr(controller, SURFACE_SPEED_PROPERTY, 0)), self.surfaceSpeed.value(),
                    surface_speed_shown, surface_speed_stored, 0.1)),
                (MAX_SPINDLE_SPEED_PROPERTY, self.maxSpindleSpeed.value())]
        if self.rows["feedMode"]:
            values.append((FEED_MODE_PROPERTY, self.feedMode.currentData()))
        if self.rows["feedPerRev"]:
            values.append((FEED_PER_REV_PROPERTY, kept(
                _number(getattr(controller, FEED_PER_REV_PROPERTY, 0)), self.feedPerRev.value(),
                feed_per_rev_shown, feed_per_rev_stored, self._feed_step())))
        for name, value in values:
            current = getattr(controller, name)
            if (_number(current) if isinstance(value, float) else current) != value:
                setattr(controller, name, value)
        if self.rows["feedPerMinute"]:
            stored = controller_feed_per_minute(controller)
            feed = kept(stored, self.feedPerMinute.value(), feed_per_minute_shown, feed_per_minute_stored, 0.1)
            if feed != stored:
                set_controller_feed_per_minute(controller, feed)

    @staticmethod
    def _fill(combo, items, current):
        """Give a combo its choices and select the one whose data is `current`."""
        combo.clear()
        for text, data in items:
            combo.addItem(text, data)
        combo.setCurrentIndex(max(0, combo.findData(current)))

    def show_rows(self, *args):
        """Show the fields the chosen modes use. A choice with only one answer is not shown either."""
        surface = self.needs.surface_speed and self.spindleMode.currentData() == SPINDLE_MODE_CSS
        per_rev = self.needs.surface_speed and self.feedMode.currentData() == FEED_PER_REV
        self.rows = {
            "units": self.needs.surface_speed or self.needs.feed,
            "spindleMode": self.needs.surface_speed,
            "surfaceSpeed": surface,
            "maxSpindleSpeed": surface,
            "spindleSpeed": not surface or self.needs.fixed_rpm,
            "feedMode": self.needs.surface_speed and self.needs.feed,
            "feedPerMinute": self.needs.feed and not per_rev,
            "feedPerRev": self.needs.feed and per_rev,
        }
        for name, shown in self.rows.items():
            getattr(self, name).setVisible(shown)
            getattr(self, name + "Label").setVisible(shown)

    def change_units(self, *args):
        """Show the same speeds and feeds in the newly chosen units."""
        unit = self.units.currentData()
        if unit != self.shownUnit:
            surface = surface_speed_stored(self.surfaceSpeed.value(), self.shownUnit)
            per_minute = feed_per_minute_stored(self.feedPerMinute.value(), self.shownUnit)
            per_rev = feed_per_rev_stored(self.feedPerRev.value(), self.shownUnit)
            self.shownUnit = unit
            self._show_units()
            self.surfaceSpeed.setValue(surface_speed_shown(surface, unit))
            self.feedPerMinute.setValue(feed_per_minute_shown(per_minute, unit))
            self.feedPerRev.setValue(feed_per_rev_shown(per_rev, unit))

    def _feed_step(self):
        """The last place the feed per revolution field shows."""
        return 0.0001 if self.shownUnit == FEET_PER_MINUTE else 0.001

    def _show_units(self):
        inch = self.shownUnit == FEET_PER_MINUTE
        self.surfaceSpeed.setSuffix(" " + self.shownUnit)
        self.feedPerMinute.setSuffix(" " + feed_per_minute_unit(self.shownUnit))
        self.feedPerMinute.setSingleStep(1 if inch else 10)
        self.feedPerRev.setDecimals(4 if inch else 3)
        self.feedPerRev.setSingleStep(0.001 if inch else 0.01)
        self.feedPerRev.setSuffix(" " + feed_per_rev_unit(self.shownUnit))
