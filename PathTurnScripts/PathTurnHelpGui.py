# SPDX-License-Identifier: LGPL-2.0-or-later
"""Shows PathTurnHelp.py on the turning panels: tooltips, and a diagram and text at each tab's bottom."""

from pathlib import Path

import Path.Op.Gui.Base as PathOpGui
from PySide import QtCore, QtGui, QtSvg

from PathTurnScripts import PathTurnHelp
from PathTurnScripts.PathTurnContainmentGui import TaskPanelContainment
from PathTurnScripts.PathTurnHelp import rich
from PathTurnScripts.PathTurnSpindleGui import TaskPanelTurningSpindlePage

DIAGRAMS = Path(__file__).resolve().parent.parent / "Gui" / "Resources" / "Diagrams"
INK = "#2e3436"  # the diagrams' lines and lettering; shown in the panel's own text colour
TEXT_WIDTH = 300  # the width a tab asks for, so its text does not widen the task panel
LABELS = {"stockToLeave": "label_6", "finishPasses": "label_5"}  # labels not named after their field


def set_tooltips(form, tips):
    """Give each field its tooltip, and its label the same one."""
    for name, text in tips.items():
        for widget in (getattr(form, name, None), getattr(form, LABELS.get(name, name + "Label"), None)):
            if widget is not None:
                widget.setToolTip(rich(text))


def end_rows(form):
    """Take out a panel's bottom spacer, so rows can be added below the ones it has."""
    layout = form.layout()
    for index in reversed(range(layout.count())):
        if layout.itemAt(index).spacerItem() is not None:
            layout.takeAt(index)


class WrappedText(QtGui.QLabel):
    """Wrapped text that always asks for the height its width needs; a plain label can be cut short."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWordWrap(True)
        self.setTextFormat(QtCore.Qt.RichText)
        self.setAlignment(QtCore.Qt.AlignTop | QtCore.Qt.AlignLeft)

    def sizeHint(self):
        return QtCore.QSize(TEXT_WIDTH, self.heightForWidth(TEXT_WIDTH))

    def minimumSizeHint(self):
        return QtCore.QSize(120, self.heightForWidth(max(120, self.width())))

    def setText(self, text):
        super().setText(text)
        self._fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _fit(self):
        self.setMinimumHeight(0)  # the height for a width is never less than the minimum still set
        self.setMinimumHeight(max(0, self.heightForWidth(self.width())))


class Diagram(QtGui.QWidget):
    """One of the diagrams, in the colours of the theme, no larger than it was drawn."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.name, self.source, self.ink, self.renderer = "", "", None, None

    def show_diagram(self, name):
        self.setVisible(bool(name))
        if not name or name == self.name:
            return
        self.name, self.ink = name, None
        self.source = (DIAGRAMS / f"{name}.svg").read_text(encoding="utf-8")
        size = QtSvg.QSvgRenderer(QtCore.QByteArray(self.source.encode())).defaultSize()
        self.setFixedHeight(size.height())
        self.update()

    def paintEvent(self, event):
        if not self.source:
            return
        # A theme colours labels, not bare widgets, so the ink is the text's beside it.
        ink = self.parentWidget().text.palette().color(QtGui.QPalette.WindowText).name()
        if ink != self.ink:
            self.ink = ink
            self.renderer = QtSvg.QSvgRenderer(QtCore.QByteArray(self.source.replace(INK, ink).encode()))
        size = self.renderer.defaultSize()
        scale = min(1.0, self.width() / size.width())
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        self.renderer.render(painter, QtCore.QRectF(0, 0, size.width() * scale, size.height() * scale))
        painter.end()


class HelpFooter(QtGui.QWidget):
    """The bottom of a tab: a line, the diagram if there is one, and the text."""

    def __init__(self, form):
        super().__init__(form)
        self.rule = QtGui.QFrame(self)
        self.rule.setFrameShape(QtGui.QFrame.HLine)
        self.rule.setFrameShadow(QtGui.QFrame.Sunken)
        self.diagram = Diagram(self)
        self.text = WrappedText(self)
        column = QtGui.QVBoxLayout(self)
        column.setContentsMargins(0, 6, 0, 0)
        for widget in (self.rule, self.diagram, self.text):
            column.addWidget(widget)
        end_rows(form)
        self.row = None
        self.move_to_end()

    def move_to_end(self):
        """Stay below rows added to the tab since, with the spare height below that."""
        layout = self.parentWidget().layout()
        if self.row is not None:
            layout.removeWidget(self)
            layout.setRowStretch(self.row + 1, 0)
        self.row = layout.rowCount()
        layout.addWidget(self, self.row, 0, 1, max(1, layout.columnCount()))
        layout.setRowStretch(self.row + 1, 1)

    def show_help(self, help_):
        self.text.setText(help_.text)
        self.diagram.show_diagram(help_.diagram)


def describe(page, operation, variant=""):
    """Put tooltips and a footer on every tab of a panel. `page` is the operation's own."""
    for other in page.parent.featurePages:
        if other is page:
            tips, shown = PathTurnHelp.fields(operation), PathTurnHelp.operation_tab(operation, variant)
        elif isinstance(other, TaskPanelContainment):
            tips, shown = PathTurnHelp.CONTAINMENT_FIELDS, PathTurnHelp.containment_tab(operation)
            for name in PathTurnHelp.LIMITS:
                side = "radial" if name.startswith("radial") else "axial"
                getattr(other.form, name + "Set").setToolTip(rich(PathTurnHelp.LIMIT_BUTTONS[side]))
        elif isinstance(other, TaskPanelTurningSpindlePage):
            tips, shown = PathTurnHelp.SPEED_FIELDS, PathTurnHelp.speed_tab(operation)
            for name, text in tips.items():  # this page keeps its fields on itself
                for widget in (getattr(other, name), getattr(other, name + "Label", None)):
                    if widget is not None:
                        widget.setToolTip(rich(text))
        elif isinstance(other, PathOpGui.TaskPanelToolControllerPage):
            tips, shown = PathTurnHelp.TOOL_FIELDS, PathTurnHelp.tool_tab()
        elif isinstance(other, PathOpGui.TaskPanelBaseGeometryPage):
            tips, shown = PathTurnHelp.FACE_FIELDS, PathTurnHelp.face_tab()
        else:
            continue
        set_tooltips(other.form, tips)
        footer = HelpFooter(other.form)
        footer.show_help(shown)
        other.form.helpFooter = footer


def tool_editor_replaced(page):
    """The Tool Controller tab puts a new editor below everything each time the tool changes."""
    footer = getattr(page.form, "helpFooter", None)
    if footer is not None:
        footer.move_to_end()
    set_tooltips(page.tcEditor.controller, PathTurnHelp.TOOL_FIELDS)
