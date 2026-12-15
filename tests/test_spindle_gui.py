"""The speed and feed fields of the Tool Controller editor, with stand-ins for Qt and FreeCAD."""

import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch


class Widget:
    """A field that keeps what it is given."""

    def __init__(self, *args):
        self.number, self.items, self.index, self.shown, self.suffix, self.decimals = 0, [], -1, None, "", None
        self.currentIndexChanged = SimpleNamespace(connect=lambda slot: None)

    def setValue(self, value):
        self.number = value

    def value(self):
        return self.number

    def clear(self):
        self.items = []

    def addItem(self, text, data):
        self.items.append((text, data))

    def findData(self, data):
        return next((index for index, item in enumerate(self.items) if item[1] == data), -1)

    def setCurrentIndex(self, index):
        self.index = index

    def choose(self, data):
        self.index = self.findData(data)

    def currentData(self):
        return self.items[self.index][1]

    def setVisible(self, shown):
        self.shown = shown

    def setSuffix(self, suffix):
        self.suffix = suffix

    def setDecimals(self, decimals):
        self.decimals = decimals

    def setRange(self, low, high):
        pass

    def setSingleStep(self, step):
        pass


def load_spindle_gui():
    qtgui = SimpleNamespace(QComboBox=Widget, QLabel=Widget, QDoubleSpinBox=Widget, QSpinBox=Widget)
    base = ModuleType("PathTurnScripts.PathTurnBase")
    base.SPINDLE_MODE_RPM = "RPM"
    base.SPINDLE_MODE_CSS = "CSS"
    base.SPINDLE_MODE_PROPERTY = "TurnSpindleMode"
    base.SURFACE_SPEED_PROPERTY = "TurnSurfaceSpeed"
    base.SURFACE_SPEED_UNIT_PROPERTY = "TurnSurfaceSpeedUnit"
    base.FEED_MODE_PROPERTY = "TurnFeedMode"
    base.FEED_PER_MINUTE = "Per minute"
    base.FEED_PER_REV = "Per revolution"
    base.FEED_PER_REV_PROPERTY = "TurnFeedPerRev"
    base.MAX_SPINDLE_SPEED_PROPERTY = "TurnMaxSpindleSpeed"
    modules = {
        "FreeCAD": SimpleNamespace(Qt=SimpleNamespace(translate=lambda context, text: text)),
        "PathTurnScripts.PathTurnBase": base,
        "PySide": SimpleNamespace(QtGui=qtgui),
    }
    source = Path(__file__).resolve().parents[1] / "PathTurnScripts" / "PathTurnSpindleGui.py"
    spec = importlib.util.spec_from_file_location("test_turning_spindle_gui", source)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module


def controller(mode="RPM", speed=1200, surface=150, maximum=2500, unit="m/min",
               feed_mode="Per minute", feed=0.0, feed_per_minute=100.0):
    return SimpleNamespace(
        SpindleSpeed=speed, TurnSpindleMode=mode,
        TurnSurfaceSpeed=surface, TurnSurfaceSpeedUnit=unit, TurnMaxSpindleSpeed=maximum,
        TurnFeedMode=feed_mode, TurnFeedPerRev=feed, HorizFeed=feed_per_minute, VertFeed=feed_per_minute)


TURNING = SimpleNamespace(surface_speed=True, fixed_rpm=False, feed=True)
DRILLING = SimpleNamespace(surface_speed=False, fixed_rpm=True, feed=True)
THREADING = SimpleNamespace(surface_speed=False, fixed_rpm=True, feed=False)
TURNING_AND_THREADING = SimpleNamespace(surface_speed=True, fixed_rpm=True, feed=True)


class SpeedAndFeedFieldsTests(unittest.TestCase):
    def setUp(self):
        self.module = load_spindle_gui()

    def fields(self, tool_controller, needs=TURNING):
        return self.module.SpeedAndFeedFields(Mock(), tool_controller, needs)

    def shown(self, fields):
        names = {name for name in fields.rows if getattr(fields, name).shown}
        self.assertEqual(names, {name for name in fields.rows if getattr(fields, name + "Label").shown})
        return names

    def test_fixed_rpm_and_feed_per_minute(self):
        held = controller()
        fields = self.fields(held)
        self.assertEqual(self.shown(fields), {"units", "spindleMode", "spindleSpeed", "feedMode", "feedPerMinute"})
        self.assertEqual((fields.spindleSpeed.value(), fields.feedPerMinute.value()), (1200, 100.0))
        fields.spindleSpeed.setValue(600)
        fields.feedPerMinute.setValue(127.0)
        self.assertEqual(held.SpindleSpeed, 1200)  # nothing is written before store()
        fields.store()
        self.assertEqual((held.SpindleSpeed, held.HorizFeed, held.VertFeed), (600, 127.0, 127.0))

    def test_constant_surface_speed_and_feed_per_revolution(self):
        fields = self.fields(controller(mode="CSS", feed_mode="Per revolution", feed=0.2))
        self.assertEqual(self.shown(fields), {
            "units", "spindleMode", "surfaceSpeed", "maxSpindleSpeed", "feedMode", "feedPerRev"})

    def test_choosing_a_mode_changes_the_fields_shown_and_stored(self):
        held = controller()
        fields = self.fields(held)
        fields.spindleMode.choose("CSS")
        fields.show_rows()
        self.assertIn("surfaceSpeed", self.shown(fields))
        self.assertNotIn("spindleSpeed", self.shown(fields))
        fields.spindleSpeed.setValue(1)  # hidden, so not this Tool Controller's business
        fields.surfaceSpeed.setValue(200)
        fields.store()
        self.assertEqual((held.TurnSpindleMode, held.TurnSurfaceSpeed, held.SpindleSpeed), ("CSS", 200, 1200))

    def test_a_drill_has_a_speed_and_a_feed_per_minute(self):
        held = controller(mode="CSS", feed_mode="Per revolution")
        fields = self.fields(held, DRILLING)
        self.assertEqual(self.shown(fields), {"units", "spindleSpeed", "feedPerMinute"})
        fields.spindleSpeed.setValue(300)
        fields.store()
        self.assertEqual((held.SpindleSpeed, held.TurnSpindleMode, held.TurnFeedMode), (300, "CSS", "Per revolution"))

    def test_a_thread_has_a_speed_and_no_feed(self):
        held = controller()
        fields = self.fields(held, THREADING)
        self.assertEqual(self.shown(fields), {"spindleSpeed"})
        fields.spindleSpeed.setValue(300)
        fields.feedPerMinute.setValue(999.0)
        fields.store()
        self.assertEqual((held.SpindleSpeed, held.HorizFeed), (300, 100.0))

    def test_a_tool_that_turns_and_threads_has_both_speeds(self):
        fields = self.fields(controller(mode="CSS"), TURNING_AND_THREADING)
        self.assertLessEqual({"surfaceSpeed", "spindleSpeed"}, self.shown(fields))

    def test_inch_units_cover_every_field(self):
        # Stored in m/min, mm/min and mm: 121.92 m/min is 400 ft/min, 127 mm/min is 5 in/min,
        # 0.1016 mm is 0.004 in.
        held = controller(mode="CSS", surface=121.92, unit="ft/min", feed_mode="Per revolution", feed=0.1016,
                          feed_per_minute=127.0)
        fields = self.fields(held)
        self.assertAlmostEqual(fields.surfaceSpeed.value(), 400.0)
        self.assertAlmostEqual(fields.feedPerMinute.value(), 5.0)
        self.assertAlmostEqual(fields.feedPerRev.value(), 0.004)
        self.assertEqual((fields.surfaceSpeed.suffix, fields.feedPerMinute.suffix, fields.feedPerRev.suffix),
                         (" ft/min", " in/min", " in/rev"))
        self.assertEqual(fields.feedPerRev.decimals, 4)

        fields.surfaceSpeed.setValue(500.0)
        fields.feedPerRev.setValue(0.006)
        fields.store()
        self.assertAlmostEqual(held.TurnSurfaceSpeed, 152.4)
        self.assertAlmostEqual(held.TurnFeedPerRev, 0.1524)
        self.assertEqual(held.HorizFeed, 127.0)  # untouched

    def test_changing_the_units_keeps_every_value(self):
        held = controller(mode="CSS", surface=121.92, feed_mode="Per revolution", feed=0.1016, feed_per_minute=127.0)
        fields = self.fields(held)
        fields.units.choose("ft/min")
        fields.change_units()
        self.assertAlmostEqual(fields.surfaceSpeed.value(), 400.0)
        self.assertAlmostEqual(fields.feedPerMinute.value(), 5.0)
        self.assertAlmostEqual(fields.feedPerRev.value(), 0.004)

        # A field shows rounded inch figures; nothing was typed, so nothing stored changes.
        fields.surfaceSpeed.setValue(400.0)
        fields.feedPerRev.setValue(0.004)
        fields.store()
        self.assertEqual((held.TurnSurfaceSpeed, held.TurnFeedPerRev, held.HorizFeed), (121.92, 0.1016, 127.0))
        self.assertEqual(held.TurnSurfaceSpeedUnit, "ft/min")


if __name__ == "__main__":
    unittest.main()
