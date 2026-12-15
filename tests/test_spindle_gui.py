import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch


def load_spindle_gui():
    class Page:
        def __init__(self, obj, features):
            self.obj = obj
            self.features = features
            self.form = self.getForm()
            self.parent = None

        def setIcon(self, icon):
            self.icon = icon

        def onDirtyChanged(self, callback):
            self.dirty_callback = callback

    class ToolControllerPage(Page):
        def getForm(self):
            return SimpleNamespace(name="native tool controller")

        def initPage(self, obj):
            self.initialized = True

    path = ModuleType("Path")
    path.__path__ = []
    path.Op = ModuleType("Path.Op")
    path.Op.__path__ = []
    path.Op.Gui = ModuleType("Path.Op.Gui")
    path.Op.Gui.__path__ = []
    path.Op.Gui.Base = ModuleType("Path.Op.Gui.Base")
    path.Op.Gui.Base.TaskPanelPage = Page
    path.Op.Gui.Base.TaskPanelToolControllerPage = ToolControllerPage

    def combo():
        widget = Mock()
        widget.blockSignals.return_value = False
        widget.findData.return_value = 0
        widget.currentData.return_value = "RPM"
        return widget

    qtgui = SimpleNamespace(
        QWidget=Mock(side_effect=lambda: Mock()),
        QGridLayout=Mock(side_effect=lambda parent: Mock()),
        QComboBox=Mock(side_effect=lambda parent: combo()),
        QLabel=Mock(side_effect=lambda *args: Mock()),
        QDoubleSpinBox=Mock(side_effect=lambda parent: Mock()),
        QSpinBox=Mock(side_effect=lambda parent: Mock()),
    )
    freecad = SimpleNamespace(
        Qt=SimpleNamespace(translate=lambda context, text: text),
        addDocumentObserver=Mock(),
        removeDocumentObserver=Mock(),
    )
    spindle_base = ModuleType("PathTurnScripts.PathTurnBase")
    spindle_base.SPINDLE_MODE_RPM = "RPM"
    spindle_base.SPINDLE_MODE_CSS = "CSS"
    spindle_base.SPINDLE_MODE_PROPERTY = "TurnSpindleMode"
    spindle_base.SURFACE_SPEED_PROPERTY = "TurnSurfaceSpeed"
    spindle_base.SURFACE_SPEED_UNIT_PROPERTY = "TurnSurfaceSpeedUnit"
    spindle_base.FEED_MODE_PROPERTY = "TurnFeedMode"
    spindle_base.FEED_PER_MINUTE = "Per minute"
    spindle_base.FEED_PER_REV = "Per revolution"
    spindle_base.FEED_PER_REV_PROPERTY = "TurnFeedPerRev"
    spindle_base.MAX_SPINDLE_SPEED_PROPERTY = "TurnMaxSpindleSpeed"
    spindle_base.ensure_turning_spindle_properties = Mock()

    modules = {
        "FreeCAD": freecad,
        "Path": path,
        "Path.Op": path.Op,
        "Path.Op.Gui": path.Op.Gui,
        "Path.Op.Gui.Base": path.Op.Gui.Base,
        "PathTurnScripts.PathTurnBase": spindle_base,
        "PySide": SimpleNamespace(QtGui=qtgui),
    }
    source = Path(__file__).resolve().parents[1] / "PathTurnScripts" / "PathTurnSpindleGui.py"
    spec = importlib.util.spec_from_file_location("test_turning_spindle_gui", source)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module, freecad, Page


def controller(label, mode="RPM", speed=1200, surface=150, maximum=2500, unit="m/min",
               feed_mode="Per minute", feed=0.0, feed_per_minute=100.0):
    return SimpleNamespace(
        Label=label, SpindleSpeed=speed, TurnSpindleMode=mode,
        TurnSurfaceSpeed=surface, TurnSurfaceSpeedUnit=unit, TurnMaxSpindleSpeed=maximum,
        TurnFeedMode=feed_mode, TurnFeedPerRev=feed, HorizFeed=feed_per_minute, VertFeed=feed_per_minute)


class SpindlePageTests(unittest.TestCase):
    def setUp(self):
        self.module, self.freecad, self.page_base = load_spindle_gui()
        self.obj = SimpleNamespace(
            Proxy=SimpleNamespace(supports_css=True),
            ToolController=controller("First"),
        )

    def make_page(self):
        """A page whose widgets read back what the Tool Controller holds, as untouched widgets do."""
        page = self.module.TaskPanelTurningSpindlePage(self.obj, 1)
        page.initPage(self.obj)
        self.show(page, self.obj.ToolController)
        self.addCleanup(page.cleanupPage, self.obj)
        return page

    @staticmethod
    def show(page, tool_controller, unit=None):
        inch = (unit or tool_controller.TurnSurfaceSpeedUnit) == "ft/min"
        page.units.currentData.return_value = unit or tool_controller.TurnSurfaceSpeedUnit
        page.spindleMode.currentData.return_value = tool_controller.TurnSpindleMode
        page.feedMode.currentData.return_value = tool_controller.TurnFeedMode
        page.spindleSpeed.value.return_value = tool_controller.SpindleSpeed
        page.surfaceSpeed.value.return_value = tool_controller.TurnSurfaceSpeed / (0.3048 if inch else 1)
        page.maxSpindleSpeed.value.return_value = tool_controller.TurnMaxSpindleSpeed
        page.feedPerMinute.value.return_value = tool_controller.HorizFeed / (25.4 if inch else 1)
        page.feedPerRev.value.return_value = tool_controller.TurnFeedPerRev / (25.4 if inch else 1)

    def test_spindle_page_is_registered_separately_before_operation(self):
        class OtherPage(self.page_base):
            def getForm(self):
                return object()

            def initPage(self, obj):
                self.initialized = True

        containment = OtherPage(self.obj, 1)
        tool_page = self.module.TaskPanelToolControllerWithSpindlePage(self.obj, 1)
        operation = OtherPage(self.obj, 1)
        panel = SimpleNamespace(featurePages=[containment, tool_page, operation])
        callback = Mock()
        for page in panel.featurePages:
            page.parent = panel
            page.initPage(self.obj)
            page.onDirtyChanged(callback)

        spindle = panel.featurePages[2]
        self.addCleanup(spindle.cleanupPage, self.obj)
        self.assertEqual(panel.featurePages, [containment, tool_page, spindle, operation])
        self.assertIsInstance(spindle, self.module.TaskPanelTurningSpindlePage)
        self.assertIsNot(spindle.form, tool_page.form)
        self.assertEqual(tool_page.form.name, "native tool controller")
        self.assertEqual(spindle.getTitle(self.obj), "Turning Speed and Feed")
        self.assertIs(spindle.parent, panel)
        self.assertIs(spindle.dirty_callback, callback)
        self.assertTrue(operation.initialized)

    def test_controller_switch_and_edits_use_selected_controller(self):
        page = self.make_page()
        first = self.obj.ToolController
        page.setFields(self.obj)

        second = controller("Second", mode="CSS", speed=900, surface=200, maximum=1800)
        self.obj.ToolController = second
        page.updateData(self.obj, "ToolController")
        page.controllerName.setText.assert_called_with("Tool Controller: Second")
        page.surfaceSpeed.setValue.assert_called_with(200)
        page.maxSpindleSpeed.setValue.assert_called_with(1800)
        page.spindleSpeed.setValue.assert_called_with(900)

        self.show(page, second)
        page.surfaceSpeed.value.return_value = 175
        page.maxSpindleSpeed.value.return_value = 1600
        page.getFields(self.obj)
        self.assertEqual((second.TurnSpindleMode, second.TurnSurfaceSpeed,
                          second.TurnMaxSpindleSpeed), ("CSS", 175, 1600))
        self.assertEqual((first.TurnSpindleMode, first.TurnSurfaceSpeed,
                          first.TurnMaxSpindleSpeed), ("RPM", 150, 2500))
        self.assertEqual(second.SpindleSpeed, 900)

    def test_external_controller_changes_refresh_and_observer_is_removed(self):
        page = self.make_page()
        current = self.obj.ToolController
        page.setFields(self.obj)
        current.TurnSurfaceSpeed = 180
        page.slotChangedObject(current, "TurnSurfaceSpeed")
        page.surfaceSpeed.setValue.assert_called_with(180)
        current.SpindleSpeed = 750  # as the Tool Controller's own editor would change it
        page.slotChangedObject(current, "SpindleSpeed")
        page.spindleSpeed.setValue.assert_called_with(750)

        page.cleanupPage(self.obj)
        page.stopObserving()
        self.freecad.addDocumentObserver.assert_called_once_with(page)
        self.freecad.removeDocumentObserver.assert_called_once_with(page)

    def test_initializing_controller_properties_does_not_reenter_refresh(self):
        page = self.make_page()
        ensure = self.module.ensure_turning_spindle_properties
        ensure.side_effect = lambda tc, obj: page.slotChangedObject(tc, "TurnSpindleMode")
        page.setFields(self.obj)
        ensure.assert_called_once_with(self.obj.ToolController, self.obj)
        self.assertFalse(page.updating)

    def test_fixed_rpm_only_operations_edit_rpm_and_feed_but_not_css_settings(self):
        # A drill: fixed RPM, feed per minute, and nothing about surface speed.
        self.obj.Proxy.supports_css = False
        self.obj.ToolController.TurnSpindleMode = "CSS"
        page = self.make_page()
        page.setFields(self.obj)
        page.surfaceSpeedLabel.setVisible.assert_called_with(False)
        page.maxSpindleSpeedLabel.setVisible.assert_called_with(False)
        page.feedPerRev.setVisible.assert_called_with(False)
        page.spindleMode.addItem.assert_called_with("Fixed RPM (required)", "RPM")
        page.spindleSpeed.setEnabled.assert_called_with(True)
        self.assertEqual(page.getSignalsForUpdate(self.obj), [
            page.units.currentIndexChanged, page.spindleSpeed.editingFinished,
            page.feedPerMinute.editingFinished])
        page.spindleSpeed.value.return_value = 300
        page.getFields(self.obj)
        self.assertEqual(self.obj.ToolController.SpindleSpeed, 300)
        self.assertEqual(self.obj.ToolController.TurnSpindleMode, "CSS")  # another operation's choice

    def test_a_thread_has_a_speed_and_no_feed(self):
        # It advances one pitch per revolution: the Tool Controller's feed is neither shown nor written.
        self.obj.Proxy = SimpleNamespace(supports_css=False, feed_is_pitch=True)
        page = self.make_page()
        page.setFields(self.obj)
        page.feedPerMinuteLabel.setVisible.assert_called_with(False)
        page.feedPerMinute.setVisible.assert_called_with(False)
        page.feedPerRev.setVisible.assert_called_with(False)
        self.assertIn("one pitch per revolution", page.spindleNote.setText.call_args.args[0])
        self.assertEqual(page.getSignalsForUpdate(self.obj), [
            page.units.currentIndexChanged, page.spindleSpeed.editingFinished])
        page.spindleSpeed.value.return_value = 300
        page.feedPerMinute.value.return_value = 999.0
        page.getFields(self.obj)
        self.assertEqual(self.obj.ToolController.SpindleSpeed, 300)
        self.assertEqual(self.obj.ToolController.HorizFeed, 100.0)

    def test_fixed_rpm_and_feed_per_minute_are_edited_here(self):
        page = self.make_page()
        page.setFields(self.obj)
        page.spindleSpeed.setValue.assert_called_with(1200)
        page.feedPerMinute.setValue.assert_called_with(100.0)
        page.spindleSpeed.setEnabled.assert_called_with(True)  # fixed RPM mode
        page.surfaceSpeed.setEnabled.assert_called_with(False)
        page.feedPerMinute.setEnabled.assert_called_with(True)
        page.feedPerRev.setEnabled.assert_called_with(False)

        page.spindleSpeed.value.return_value = 600
        page.feedPerMinute.value.return_value = 127.0
        page.getFields(self.obj)
        tool_controller = self.obj.ToolController
        self.assertEqual(tool_controller.SpindleSpeed, 600)
        self.assertEqual((tool_controller.HorizFeed, tool_controller.VertFeed), (127.0, 127.0))

    def test_inch_units_cover_every_field(self):
        # Stored in m/min, mm/min and mm: 121.92 m/min is 400 ft/min, 127 mm/min is 5 in/min,
        # 0.1016 mm is 0.004 in.
        self.obj.ToolController = controller(
            "Inch", mode="CSS", surface=121.92, unit="ft/min", feed_mode="Per revolution", feed=0.1016,
            feed_per_minute=127.0)
        page = self.make_page()
        page.setFields(self.obj)
        self.assertAlmostEqual(page.surfaceSpeed.setValue.call_args.args[0], 400.0)
        self.assertAlmostEqual(page.feedPerMinute.setValue.call_args.args[0], 5.0)
        self.assertAlmostEqual(page.feedPerRev.setValue.call_args.args[0], 0.004)
        page.surfaceSpeed.setSuffix.assert_called_with(" ft/min")
        page.feedPerMinute.setSuffix.assert_called_with(" in/min")
        page.feedPerRev.setSuffix.assert_called_with(" in/rev")
        page.feedPerRev.setDecimals.assert_called_with(4)
        page.surfaceSpeed.setEnabled.assert_called_with(True)
        page.spindleSpeed.setEnabled.assert_called_with(False)
        page.feedPerRev.setEnabled.assert_called_with(True)
        page.feedPerMinute.setEnabled.assert_called_with(False)

        page.surfaceSpeed.value.return_value = 500.0
        page.feedPerRev.value.return_value = 0.006
        page.getFields(self.obj)
        tool_controller = self.obj.ToolController
        self.assertAlmostEqual(tool_controller.TurnSurfaceSpeed, 152.4)
        self.assertAlmostEqual(tool_controller.TurnFeedPerRev, 0.1524)
        self.assertEqual(tool_controller.HorizFeed, 127.0)  # untouched
        self.assertEqual((tool_controller.TurnSurfaceSpeedUnit, tool_controller.TurnFeedMode),
                         ("ft/min", "Per revolution"))

    def test_changing_the_units_keeps_every_value(self):
        tool_controller = controller("Metric", mode="CSS", surface=121.92, feed=0.1016, feed_per_minute=127.0)
        self.obj.ToolController = tool_controller
        page = self.make_page()
        page.setFields(self.obj)
        page.units.currentData.return_value = "ft/min"
        page._changeUnits()
        self.assertAlmostEqual(page.surfaceSpeed.setValue.call_args.args[0], 400.0)
        self.assertAlmostEqual(page.feedPerMinute.setValue.call_args.args[0], 5.0)
        self.assertAlmostEqual(page.feedPerRev.setValue.call_args.args[0], 0.004)

        # The fields now show rounded inch figures; nothing was typed, so nothing stored changes.
        self.show(page, tool_controller, unit="ft/min")
        page.surfaceSpeed.value.return_value = 400.0
        page.feedPerRev.value.return_value = 0.004
        page.getFields(self.obj)
        self.assertEqual((tool_controller.TurnSurfaceSpeed, tool_controller.TurnFeedPerRev,
                          tool_controller.HorizFeed), (121.92, 0.1016, 127.0))
        self.assertEqual(tool_controller.TurnSurfaceSpeedUnit, "ft/min")


if __name__ == "__main__":
    unittest.main()
