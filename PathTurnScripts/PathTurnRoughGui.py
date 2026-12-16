# -*- coding: utf-8 -*-

# Copyright (c) 2019 Daniel Wood <s.d.wood.82@gmail.com>
# SPDX-License-Identifier: LGPL-2.0-or-later
# See LICENSE for terms. This software is provided WITHOUT ANY WARRANTY.

import FreeCAD
import PathTurnScripts.PathTurnBaseGui as PathTurnBaseGui
import PathTurnScripts.PathTurnRough as PathTurnRough
from PathTurnScripts import PathTurnHelpGui
import Path.Log as PathLog
import Path.Op.Gui.Base as PathOpGui

from PySide import QtCore

__title__ = "Path Turn Rough Gui"
__author__ = "dubstar-04 (Daniel Wood)"
__url__ = "http://www.freecadweb.org"
__doc__ = "Gui implementation for turning profiling operations."

LOGLEVEL = False

if LOGLEVEL:
    PathLog.setLevel(PathLog.Level.DEBUG, PathLog.thisModule())
    PathLog.trackModule(PathLog.thisModule())
else:
    PathLog.setLevel(PathLog.Level.NOTICE, PathLog.thisModule())


class TaskPanelOpPage(PathTurnBaseGui.TaskPanelTurnBase):
    '''Page controller class for Turning operations.'''

    operation = "TurnRough"

    def getForm(self):
        form = super().getForm()
        form.allowGrooving.setText(FreeCAD.Qt.translate("PathTurn", "Enter Recesses"))
        form.notReached = PathTurnHelpGui.WrappedText(form)
        form.layout().addWidget(form.notReached, form.layout().rowCount(), 0, 1, 2)
        return form

    def _show_not_reached(self, obj):
        """Say where the last path left more than Stock To Leave."""
        self.form.notReached.setText(FreeCAD.Qt.translate(
            "PathTurn", "Not reached, so more is left: {places}").format(places=obj.NotReached) if obj.NotReached else "")
        self.form.notReached.setVisible(bool(obj.NotReached))

    def _show_recesses(self, obj):
        self.form.allowGrooving.setVisible(str(obj.Mode) == "External")  # in a bore it stays out of them

    def setOpFields(self, obj):
        self._show_not_reached(obj)
        self._show_recesses(obj)

    def updateData(self, obj, prop):
        super().updateData(obj, prop)
        if prop == "NotReached":
            self._show_not_reached(obj)
        elif prop == "Mode":
            self._show_recesses(obj)


Command = PathOpGui.SetupOperation('TurnRough',
                                   PathTurnBaseGui.stockCheckedFactory(PathTurnRough.Create),
                                   TaskPanelOpPage,
                                   'CAM-TurnRough',
                                   QtCore.QT_TRANSLATE_NOOP("PathTurnRough", "Turn Rough"),
                                   QtCore.QT_TRANSLATE_NOOP("PathTurnRough",
                                                            "Passes toward the chuck that bring the stock close to the part, outside or in a bore"),
                                   PathTurnRough.SetupProperties)

FreeCAD.Console.PrintLog("Loading PathTurnRoughGui... done\n")
