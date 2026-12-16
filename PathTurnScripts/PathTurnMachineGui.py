# SPDX-License-Identifier: LGPL-2.0-or-later
"""Makes FreeCAD's machine editor explain itself for a lathe posted by this addon.

FreeCAD builds the editor. For a machine whose post has `turning_settings`, this shows its settings with
what they do and how to choose them, hides what the post does not use, and leaves everything else to
FreeCAD. Other machines look as FreeCAD made them. The text is in PathTurnMachineHelp.py.
"""

import html

import FreeCAD
from PySide import QtCore, QtGui

from PathTurnScripts import PathTurnMachineHelp as help_
from PathTurnScripts.PathTurnHelp import rich
from PathTurnScripts.PathTurnHelpGui import Diagram, WrappedText

FIELD_WIDTH = 190  # pixels: the least room a field gets, enough for its longest choice
INDENT = 20


def translate(text):
    return FreeCAD.Qt.translate("PathTurn", text)


def _shown(value, setting):
    """A setting's value as its field shows it."""
    if setting["type"] == "bool":
        return translate("on") if value else translate("off")
    if setting["type"] == "float":
        return f"{value:.{setting.get('decimals', 4)}f}"
    return str(value)


class SettingRow(QtGui.QWidget):
    """One setting: its field, whether it was changed here, and what to know to choose it."""

    def __init__(self, setting, field, properties, parent=None):
        super().__init__(parent)
        self.setting, self.field, self.properties = setting, field, properties
        name = setting["name"]
        grid = QtGui.QGridLayout(self)
        grid.setContentsMargins(0, 6, 0, 10)
        grid.setColumnStretch(0, 1)

        self.label = QtGui.QLabel(f"<b>{html.escape(setting['label'])}</b>", self)
        self.label.setToolTip(rich(setting["help"]))
        field.setToolTip(rich(setting["help"]))
        field.setParent(self)
        if not isinstance(field, QtGui.QCheckBox):
            field.setMinimumWidth(max(FIELD_WIDTH, field.sizeHint().width()))
            field.setSizePolicy(QtGui.QSizePolicy.Fixed, QtGui.QSizePolicy.Fixed)
        field.setFocusPolicy(QtCore.Qt.StrongFocus)  # with the filter below: scrolling the page changes nothing
        field.installEventFilter(self)
        grid.addWidget(self.label, 0, 0)
        grid.addWidget(field, 0, 1, QtCore.Qt.AlignRight)

        self.state = WrappedText(self)
        self.reset = QtGui.QPushButton(translate("Reset"), self)
        self.reset.setAutoDefault(False)
        self.reset.setToolTip(rich(translate("Go back to the addon's value, and follow it when the addon is updated.")))
        self.reset.clicked.connect(self.follow)
        grid.addWidget(self.state, 1, 0)
        grid.addWidget(self.reset, 1, 1, QtCore.Qt.AlignRight)

        self.text = WrappedText(self)
        self.text.setText(
            f"<p style='margin:0'>{html.escape(setting['help'])}</p>"
            f"<p style='margin:4px 0 0 0'><b>{translate('To choose:')}</b> {html.escape(help_.CHOOSE[name])}</p>"
            f"<p style='margin:4px 0 0 0'><b>{translate('How sure:')}</b> {html.escape(setting['known'])}</p>")
        self.text.setContentsMargins(INDENT, 0, 0, 0)
        grid.addWidget(self.text, 2, 0, 1, 2)
        if name in help_.DIAGRAMS:
            self.diagram = Diagram(self)
            self.diagram.show_diagram(help_.DIAGRAMS[name])
            grid.addWidget(self.diagram, 3, 0, 1, 2)

        for signal in ("stateChanged", "valueChanged", "currentIndexChanged"):
            if hasattr(field, signal):
                getattr(field, signal).connect(self.changed)
                break
        self.show_state()

    def eventFilter(self, watched, event):
        if event.type() == QtCore.QEvent.Wheel and not watched.hasFocus():
            event.ignore()
            return True
        return False

    def _is_default(self, value):
        default = self.setting["default"]
        if isinstance(default, float):  # the field keeps so many decimals
            return abs(value - default) < 0.6 * 10 ** -self.setting.get("decimals", 4)
        return value == default

    def changed(self, *args):
        """FreeCAD has stored the new value. The addon's own value needs no storing: it is followed."""
        if self._is_default(self.field.value_getter()):
            self.properties.pop(self.setting["name"], None)
        self.show_state()

    def follow(self):
        """Take the addon's value again."""
        default, field = self.setting["default"], self.field
        if isinstance(field, QtGui.QCheckBox):
            field.setChecked(default)
        elif isinstance(field, QtGui.QComboBox):
            field.setCurrentIndex(field.findData(default))
        else:
            field.setValue(default)
        self.properties.pop(self.setting["name"], None)
        self.show_state()

    def show_state(self):
        held = self.setting["name"] in self.properties
        self.reset.setVisible(held)
        self.state.setVisible(held)
        self.state.setText(translate("⚠ Changed on this machine. The addon's own value is <b>{value}</b>.").format(
            value=html.escape(_shown(self.setting["default"], self.setting))) if held else "")


def _post_class(editor):
    """The class of the editor's chosen post, if it is one of this addon's."""
    name = editor.post_processor_combo.currentText()
    post = type(editor.getPostProcessor(name)) if name else None
    return post if getattr(post, "turning_settings", False) else None


def _show_post_settings(editor, post):
    """Put the post's fields, which FreeCAD has made and wired, on a page that explains them."""
    form = editor.post_properties_layout
    page = QtGui.QWidget()
    column = QtGui.QVBoxLayout(page)
    column.setContentsMargins(0, 0, 0, 0)
    intro = WrappedText(page)
    intro.setText(help_.POST_INTRO)
    column.addWidget(intro)
    settings = {setting["name"]: setting for setting in post.get_property_schema()}
    fields = editor.post_properties_widgets
    rows = {}
    for section in help_.SECTIONS:
        box = QtGui.QGroupBox(section.title, page)
        inside = QtGui.QVBoxLayout(box)
        for name in section.settings:
            taken = form.takeRow(fields[name])
            if taken.labelItem is not None:
                taken.labelItem.widget().hide()
                taken.labelItem.widget().deleteLater()
            rows[name] = SettingRow(settings[name], fields[name], editor.machine.postprocessor_properties, box)
            inside.addWidget(rows[name])
        column.addWidget(box)
    form.addRow(page)
    editor._turning_rows = rows


def _intro(editor, name, add, text, shown):
    """Show or hide an explanation at the top of a tab. `add` puts the label in place the first time."""
    labels = editor.__dict__.setdefault("_turning_intros", {})
    if name not in labels:
        labels[name] = WrappedText()
        labels[name].setText(text)
        add(labels[name])
    labels[name].setVisible(shown)


def _show_options(editor, ours):
    """On the Options tab show and explain what the post uses, and hide the rest."""
    notes = editor.__dict__.setdefault("_turning_notes", {})
    for section, widgets in (getattr(editor, "_turning_options", None) or {}).items():
        any_used = False
        for name, widget in widgets.items():
            used = help_.OPTIONS.get((section, name))
            any_used = any_used or bool(used)
            form = widget.parentWidget().layout()
            label = form.labelForField(widget) if isinstance(form, QtGui.QFormLayout) else None
            for part in (label, widget):
                if part is not None:
                    part.setVisible(bool(used) or not ours)
            if used and label is not None:
                if (section, name) not in notes:
                    notes[section, name] = note = WrappedText()
                    note.setText(f"<p style='margin:0'>{html.escape(used)}</p>")
                    note.setContentsMargins(INDENT, 0, 0, 6)
                    form.insertRow(form.getWidgetPosition(widget)[0] + 1, note)
                notes[section, name].setVisible(ours)
        box = next(iter(widgets.values())).parentWidget() if widgets else None
        if isinstance(box, QtGui.QGroupBox):
            box.setVisible(any_used or not ours)


def _tip(widget, text):
    if widget is not None:
        widget.setToolTip(rich(text))


def _label_of(widget):
    parent = widget.parentWidget()
    form = parent.layout() if parent else None
    return form.labelForField(widget) if isinstance(form, QtGui.QFormLayout) else None


def _explain(editor):
    """Explain every tab for a machine with this addon's post, or leave it as FreeCAD made it."""
    if not hasattr(editor, "output_tab") or not hasattr(editor, "post_processor_combo"):
        return  # still being built
    ours = _post_class(editor) is not None
    machine_form = editor.machine_scroll.widget().layout()
    _intro(editor, "machine", lambda label: machine_form.insertRow(0, label), help_.MACHINE_INTRO, ours)
    _intro(editor, "toolheads", lambda label: editor.toolheads_tab.layout().insertWidget(0, label),
           help_.TOOLHEADS_INTRO, ours)
    options = editor.output_tab.findChild(QtGui.QScrollArea).widget().layout()
    _intro(editor, "options", lambda label: options.insertWidget(0, label), help_.OPTIONS_INTRO, ours)
    editor.kinematics_group.setVisible(not ours)  # rotary axes: a mill's
    _show_options(editor, ours)
    if not ours:
        return
    for name, text in help_.MACHINE_FIELDS.items():
        widget = getattr(editor, name)
        _tip(widget, text)
        _tip(_label_of(widget), text)
    for edits in getattr(editor, "axis_edits", {}).values():
        for name, text in help_.AXIS_FIELDS.items():
            _tip(edits.get(name), text)
    for edits in getattr(editor, "toolhead_edits", []):
        for name, text in help_.TOOLHEAD_FIELDS.items():
            _tip(edits.get(name), text)


def _after(native, then):
    """The method with `then(editor)` after it. Trouble in that is logged: the editor must open whatever happens."""
    def method(self):  # no *args: Qt would then pass on a signal's value, which FreeCAD's method does not take
        result = native(self)
        try:
            then(self)
        except (AttributeError, IndexError, KeyError, RuntimeError, TypeError) as error:  # FreeCAD changed its editor
            FreeCAD.Console.PrintWarning(f"Turning Addon: the machine editor is not explained in full: {error}\n")
        return result
    return method


def install():
    """Explain lathes in FreeCAD's machine editor from now on."""
    from Machine.ui.editor import machine_editor

    dialog = machine_editor.MachineEditorDialog
    if getattr(dialog, "_turning_help", False):
        return
    dialog._turning_help = True
    made = {}
    native_options = machine_editor.build_output_options

    def build_output_options(machine, layout):
        made["options"] = native_options(machine, layout)
        return made["options"]

    def keep_options(editor):
        editor._turning_options = made.pop("options", None)

    def post_settings(editor):
        post = _post_class(editor)
        if post is not None:
            _show_post_settings(editor, post)
        _explain(editor)

    machine_editor.build_output_options = build_output_options
    dialog.setup_output_tab = _after(dialog.setup_output_tab, keep_options)
    dialog.updatePostProcessorProperties = _after(dialog.updatePostProcessorProperties, post_settings)
    dialog.update_axes = _after(dialog.update_axes, _explain)
    dialog.update_toolheads = _after(dialog.update_toolheads, _explain)
