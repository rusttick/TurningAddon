# SPDX-License-Identifier: LGPL-2.0-or-later
"""Groove: plunges and a cleaning pass that cut the groove whose floor is selected on the model.

The tool is posted by its corner nearest the chuck, with no nose radius: `GrooveProgram` holds where that
corner goes. `Path` holds the same moves for the point FreeCAD positions the ToolBit by.
"""

import json

import FreeCAD
import Path
import Path.Op.Base as PathOp
from PathScripts import PathUtils

from PathTurnScripts import PathTurnAddonHelpers, PathTurnBase
from PathTurnScripts.PathTurnCuts import length, one_profile, planned, translate
from PathTurnScripts.PathTurnSection import turned_profile
from PathTurnScripts.PathTurnThread import thread_face
from protolathe.contour import Point
from protolathe.groove import find, plan

STOCK_TO_LEAVE = 0.1  # mm: what the plunges leave for the cleaning pass
STEP = 0.75  # of the insert's width
SAME = 1e-6  # mm


def groove_face(shape, sub):
    """The cylinder face, outside the part, that can be the floor of a groove. Anything else raises ValueError."""
    try:
        face = thread_face(shape, sub)
    except ValueError as error:
        raise ValueError(translate(
            "Select the floor of the groove: a cylinder about the spindle axis, on the model.")) from error
    if face.inside:
        raise ValueError(translate("That is a bore. Turn Groove cuts grooves in an outside diameter only."))
    return face


class ObjectTurnGroove(PathTurnBase.ObjectOp):
    """Proxy class for grooving."""

    supports_direction_control = False
    uses_stock_to_leave = True
    pass_offset_label = translate("Step Over")

    def initOperation(self, obj):
        super().initOperation(obj)
        obj.PassOffset = PathTurnBase.millimetres(0.0)
        obj.StockToLeave = STOCK_TO_LEAVE
        self._addGrooveProperties(obj)
        self.setEditorModes(obj, self.opFeatures(obj))

    def opOnDocumentRestored(self, obj):
        super().opOnDocumentRestored(obj)
        self._addGrooveProperties(obj)

    @staticmethod
    def _addGrooveProperties(obj):
        if not hasattr(obj, "GrooveProgram"):
            obj.addProperty("App::PropertyString", "GrooveProgram", "Turn Path", FreeCAD.Qt.translate(
                "TurnPath", "Where the insert's chuck-side corner goes, as this operation posts it"))
        obj.setEditorMode("GrooveProgram", 2)

    def opFeatures(self, obj):
        return super().opFeatures(obj) | PathOp.FeatureBaseFaces

    def setEditorModes(self, obj, features):
        super().setEditorModes(obj, features)
        for name in ("MinDiameter", "MaxDiameter", "StartDepth", "FinalDepth"):
            if hasattr(obj, name):
                obj.setEditorMode(name, 2)  # the selected face gives them

    def opRejectAddBase(self, obj, base, sub):
        try:
            groove_face(base.Shape, sub)
        except ValueError as error:
            FreeCAD.Console.PrintWarning(f"{obj.Label}: {error}\n")
            return True
        return False

    def isToolSupported(self, obj, tool):
        return super().isToolSupported(obj, tool) and not hasattr(tool, "Compensation") and (
            not hasattr(tool, "ProfileAngle"))

    def groove(self, obj):
        """The groove whose floor is selected, or None with no face selected. ValueError says what is wrong."""
        picked = [(base, name) for base, names in (getattr(obj, "Base", None) or ()) for name in names or ("",)]
        if not picked:
            return None
        if len(picked) > 1:
            raise ValueError(translate("A groove has one floor. Remove the other faces from Groove Face."))
        base, name = picked[0]
        face = groove_face(base.Shape, name)
        return find(turned_profile(base.Shape, obj.Document).outside, face.radius, face.front, face.back)

    def face_summary(self, obj):
        """What the selected face gives, in a line for the task panel; empty with no face selected."""
        try:
            groove = self.groove(obj)
        except (ValueError, RuntimeError) as error:
            return str(error)
        if groove is None:
            return ""
        return translate("Floor {floor} in diameter, {width} wide, walls from Z {front} to {back}").format(
            floor=length(2 * groove.floor), width=length(groove.floor_front - groove.floor_back),
            front=length(groove.front), back=length(groove.back))

    def opUpdateDepths(self, obj):
        super().opUpdateDepths(obj)
        try:
            groove = self.groove(obj)
        except (ValueError, RuntimeError):  # the operation says what is wrong when it runs
            return
        if groove is None:
            return
        obj.OpStartDepth, obj.OpFinalDepth = groove.front, groove.back
        for prop, value in (("MinDiameter", 2 * groove.floor), ("MaxDiameter", 2 * groove.top)):
            if prop in dict(obj.ExpressionEngine):
                obj.setExpression(prop, None)
            if abs(getattr(obj, prop).Value - value) > SAME:
                setattr(obj, prop, value)

    def opExecute(self, obj):
        obj.GrooveProgram = ""  # a failed operation must leave nothing to post
        try:
            self.found = self.groove(obj)
        except ValueError as error:
            obj.Path = Path.Path()
            raise RuntimeError(str(error)) from error
        if self.found is None:
            obj.Path = Path.Path()
            raise RuntimeError(translate("Select the floor of the groove, on the Groove Face page."))
        stepped = obj.PassOffset.Value
        if stepped <= 0:  # the base class wants one; 0 stands for the usual share of the insert's width
            obj.PassOffset = STEP * self._width(obj)
        super().opExecute(obj)

    def _box(self, obj):
        boxes = [segment.Boundbox() for segment in PathTurnAddonHelpers.getToolSegments(obj.ToolController.Tool.Shape)]
        return (min(box.XMin for box in boxes), max(box.XMax for box in boxes),
                min(box.ZMin for box in boxes), max(box.ZMax for box in boxes))

    def _width(self, obj):
        _, _, back, front = self._box(obj)
        return round(front - back, 5)  # LibLathe keeps single precision

    def get_part_outline(self, obj):
        self.profile = one_profile(self, obj)
        return []

    def _stands_at(self, obj, stock):
        """How far out material may stand over the groove, mm: the stock, or what an earlier roughing left."""
        from PathTurnScripts.PathTurnRough import ObjectTurnRough

        edges = max(self.found.front_wall[0].start.x, self.found.back_wall[-1].end.x)
        for other in PathUtils.findParentJob(obj).Operations.Group:
            if other == obj:
                break
            if (isinstance(getattr(other, "Proxy", None), ObjectTurnRough) and getattr(other, "Active", True)
                    and str(other.Mode) == "External" and other.CutProgram
                    and other.FinalDepth.Value <= self.found.back and other.StartDepth.Value >= self.found.front
                    and other.MinDiameter.Value / 2 <= edges):
                return min(stock, edges + other.StockToLeave)
        return stock

    def op_generate_gcode(self, obj, turnTool):
        low, high, back, _ = self._box(obj)
        width, groove = self._width(obj), self.found
        stock, clear = PathTurnAddonHelpers.getStock(obj).XMax, PathTurnBase.control_profile(obj).feed_in
        if obj.PassOffset.Value > width + 1e-4:
            raise RuntimeError(translate("Step Over is more than the insert's width, {width}.").format(
                width=length(width)))
        if high - low < groove.top - groove.floor:
            raise RuntimeError(translate("The insert is {long} long and the groove {deep} deep: it does not reach.").format(
                long=length(high - low), deep=length(groove.top - groove.floor)))
        moves = planned(
            plan, contour=self.profile.outside, groove=groove, width=width, step=min(obj.PassOffset.Value, width),
            leave=obj.StockToLeave, stock=self._stands_at(obj, stock), clear=clear)
        # Come in and go away outside the stock: between them the corner may run below a shoulder beside the groove.
        aside = stock + clear + PathUtils.findParentJob(obj).SetupSheet.SafeHeightOffset.Value
        moves = [(True, Point(aside, moves[0][1].z)), *moves, (True, Point(aside, moves[-1][1].z))]
        feed = obj.ToolController.HorizFeed.Value
        self.commandlist.append(Path.Command("G18"))
        for rapid, point in moves:
            place = {"X": point.x - low, "Z": point.z - back}
            self.commandlist.append(Path.Command("G0", place) if rapid else Path.Command("G1", {**place, "F": feed}))
        obj.GrooveProgram = json.dumps({
            "version": 1, "width": width, "floor": groove.floor, "front": groove.front, "back": groove.back,
            "moves": [[rapid, point.x, point.z] for rapid, point in moves]})


def SetupProperties():
    return []


def Create(name, obj=None, parentJob=None):
    """Create(name) ... Creates and returns a TurnGroove operation."""
    if obj is None:
        obj = FreeCAD.ActiveDocument.addObject("Path::FeaturePython", name)
    obj.Proxy = ObjectTurnGroove(obj, name, parentJob)
    return obj
