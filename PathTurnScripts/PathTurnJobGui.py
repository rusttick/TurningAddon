# SPDX-License-Identifier: LGPL-2.0-or-later
"""FreeCAD's job editor with the machine first.

A job's machine says what the job is: with a lathe it gets round stock and turning operations. FreeCAD's editor
has the machine on its third tab, Output, and opens a new job on Setup. Here the tab with the machine comes
first, and a new job opens on it.

FreeCAD's own code names the tabs by number, in the order it made them. Those numbers go on meaning the same
tabs: see machine_first.
"""

import FreeCAD


def machine_first(panel):
    """Move the tab that holds the machine to the front of a job editor just set up; open a new job on it."""
    form = panel.form
    pages = [form.widget(index) for index in range(form.count())]  # as FreeCAD numbers them
    machine = next(page for page in pages if page.isAncestorOf(form.jobMachine))
    shown = form.currentWidget()
    panel._turning_pages = pages
    # FreeCAD's "tab 1" and "tab 3" stay General and Tools, wherever they are now.
    form.setCurrentIndex = lambda index: form.setCurrentWidget(pages[index])
    form.tabBar().moveTab(form.indexOf(machine), 0)
    form.setCurrentWidget(machine if panel.deleteOnReject else shown)  # a job being made is deleted on Cancel


def _then(native, then):
    """A job editor's method with `then(panel)` after it. Trouble there is logged: the editor must open."""
    def method(self, activate):
        result = native(self, activate)
        try:
            then(self)
        except (AttributeError, RuntimeError, StopIteration, TypeError, ValueError) as error:  # FreeCAD changed its editor
            FreeCAD.Console.PrintWarning(f"Turning Addon: the job editor's tabs are as FreeCAD has them: {error}\n")
        return result

    method._turning = True
    return method


def _as_numbered(native):
    """The editor's answer to a change of tab, told the number FreeCAD gave the tab and not where it is now."""
    def tab_page_changed(self, index):  # a Qt slot: these arguments and no others
        pages = getattr(self, "_turning_pages", None)
        page = self.form.widget(index) if pages else None
        return native(self, pages.index(page) if page in (pages or ()) else index)

    tab_page_changed._turning = True
    return tab_page_changed


def install():
    """Put the machine's tab first in FreeCAD's job editor from now on."""
    from Path.Main.Gui import Job as PathJobGui

    panel = PathJobGui.TaskPanel
    if not getattr(panel.setupUi, "_turning", False):
        panel.setupUi = _then(panel.setupUi, machine_first)
    if not getattr(panel.tabPageChanged, "_turning", False):
        panel.tabPageChanged = _as_numbered(panel.tabPageChanged)
