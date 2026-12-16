# SPDX-License-Identifier: LGPL-2.0-or-later
"""Groove: plunges and a cleaning pass that cut the groove whose floor is selected on the model.

The floor may be on the outside of the part or in a bore. A groove in a bore is planned on the bore's
mirror image, where it is a groove in an outside diameter.

The tool is posted by its corner nearest the chuck, with no nose radius: `GrooveProgram` holds where that
corner goes. `Path` holds the same moves for the point FreeCAD positions the ToolBit by.
"""

import itertools
import json
from typing import NamedTuple

import FreeCAD
import Path
import Path.Op.Base as PathOp
from liblathe.op.base import MachiningMode
from PathScripts import PathUtils

from PathTurnScripts import PathTurnAddonHelpers, PathTurnBase
from PathTurnScripts.PathTurnBore import (
    check_far_side,
    check_near_wall,
    ensure_smallest_bore,
    smallest_bore,
    warn_unchecked_bar,
)
from PathTurnScripts.PathTurnCuts import length, one_profile, planned, translate
from PathTurnScripts.PathTurnSection import turned_profile
from PathTurnScripts.PathTurnThread import thread_face
from protolathe.bore import mirrored, narrowest
from protolathe.contour import Contour, Point
from protolathe.groove import Groove, find, plan

STOCK_TO_LEAVE = 0.1  # mm: what the plunges leave for the cleaning pass
STEP = 0.75  # of the insert's width
JUST_INSIDE = 1e-3  # mm: in front of the groove's back wall, which may be the floor of the bore
SAME = 1e-6  # mm


def groove_face(shape, sub):
    """The cylinder face that can be the floor of a groove, outside or in a bore. Anything else raises ValueError."""
    try:
        return thread_face(shape, sub)
    except ValueError as error:
        raise ValueError(translate(
            "Select the floor of the groove: a cylinder about the spindle axis, on the model.")) from error


class Place(NamedTuple):
    """The groove an operation cuts, as it is planned: in a bore every radius x is at span - x."""

    groove: Groove
    contour: Contour
    inside: Contour | None  # the bore as it is, or None for a groove outside
    span: float

    def radius(self, x):
        """A radius of the plan as the part has it, or the other way round."""
        return x if self.inside is None else self.span - x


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

    def is_bore(self, obj):
        """True when the selected floor is in a bore."""
        picked = getattr(obj, "Base", None) or ()
        try:
            return any(groove_face(base.Shape, name).inside for base, names in picked for name in names)
        except ValueError:
            return False

    def checks_the_bar(self, obj):
        return self.is_bore(obj)

    def required_tool_mode(self, obj=None):
        inside = obj is not None and self.is_bore(obj)
        return (MachiningMode.INTERNAL if inside else MachiningMode.EXTERNAL).value

    def isToolSupported(self, obj, tool):
        if hasattr(tool, "Compensation") or hasattr(tool, "ProfileAngle"):
            return False
        if super().isToolSupported(obj, tool):
            return True
        # Until a floor is selected the groove may be on either side, so a tool for either will do.
        return (not getattr(obj, "Base", None) and getattr(tool, "ToolPost", None) in ("Front", "Rear")
                and getattr(tool, "Mode", None) == MachiningMode.INTERNAL.value)

    def place(self, obj):
        """The groove whose floor is selected, or None with no face selected. ValueError says what is wrong."""
        picked = [(base, name) for base, names in (getattr(obj, "Base", None) or ()) for name in names or ("",)]
        if not picked:
            return None
        if len(picked) > 1:
            raise ValueError(translate("A groove has one floor. Remove the other faces from Groove Face."))
        base, name = picked[0]
        face = groove_face(base.Shape, name)
        profile = turned_profile(base.Shape, obj.Document)
        if not face.inside:
            return Place(find(profile.outside, face.radius, face.front, face.back), profile.outside, None, 0.0)
        if profile.inside is None:
            raise ValueError(translate("That bore is not open at the front of the part."))
        span = 2 * max(max(item.start.x, item.end.x) for item in profile.inside) + 1.0
        contour = mirrored(profile.inside, span)
        return Place(find(contour, span - face.radius, face.front, face.back), contour, profile.inside, span)

    def face_summary(self, obj):
        """What the selected face gives, in a line for the task panel; empty with no face selected."""
        try:
            place = self.place(obj)
        except (ValueError, RuntimeError) as error:
            return str(error)
        if place is None:
            return ""
        groove = place.groove
        what = translate("In the bore: floor") if place.inside else translate("Floor")
        return translate("{what} {floor} in diameter, {width} wide, walls from Z {front} to {back}").format(
            what=what, floor=length(2 * place.radius(groove.floor)), width=length(groove.floor_front - groove.floor_back),
            front=length(groove.front), back=length(groove.back))

    def opUpdateDepths(self, obj):
        super().opUpdateDepths(obj)
        try:
            place = self.place(obj)
        except (ValueError, RuntimeError):  # the operation says what is wrong when it runs
            return
        if place is None:
            return
        groove = place.groove
        low, high = sorted(2 * place.radius(x) for x in (groove.floor, groove.top))
        obj.OpStartDepth, obj.OpFinalDepth = groove.front, groove.back
        for prop, value in (("MinDiameter", low), ("MaxDiameter", high)):
            if prop in dict(obj.ExpressionEngine):
                obj.setExpression(prop, None)
            if abs(getattr(obj, prop).Value - value) > SAME:
                setattr(obj, prop, value)

    def opExecute(self, obj):
        obj.GrooveProgram = ""  # a failed operation must leave nothing to post
        try:
            self.found = self.place(obj)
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

    def _earlier_roughing(self, obj, mode):
        """The Turn Rough operations before this one in the job that cut that side and will be posted."""
        from PathTurnScripts.PathTurnRough import ObjectTurnRough

        found = []
        for other in PathUtils.findParentJob(obj).Operations.Group:
            if other == obj:
                break
            if (isinstance(getattr(other, "Proxy", None), ObjectTurnRough) and getattr(other, "Active", True)
                    and str(other.Mode) == mode and other.CutProgram):
                found.append(other)
        return found

    def _stands_at(self, obj, stock):
        """How far out material may stand over a groove outside, mm: the stock, or what an earlier roughing left."""
        groove = self.found.groove
        edges = max(groove.front_wall[0].start.x, groove.back_wall[-1].end.x)
        for other in self._earlier_roughing(obj, "External"):
            if (other.FinalDepth.Value <= groove.back and other.StartDepth.Value >= groove.front
                    and other.MinDiameter.Value / 2 <= edges):
                return min(stock, edges + other.StockToLeave)
        return stock

    def op_generate_gcode(self, obj, turnTool):
        low, high, back, _ = self._box(obj)
        width, place, groove = self._width(obj), self.found, self.found.groove
        job = PathUtils.findParentJob(obj)
        stock, clear = PathTurnAddonHelpers.getStock(obj).XMax, PathTurnBase.control_profile(obj).feed_in
        clearance = job.SetupSheet.SafeHeightOffset.Value
        if obj.PassOffset.Value > width + 1e-4:
            raise RuntimeError(translate("Step Over is more than the insert's width, {width}.").format(
                width=length(width)))
        if high - low < groove.top - groove.floor:
            raise RuntimeError(translate("The insert is {long} long and the groove {deep} deep: it does not reach.").format(
                long=length(high - low), deep=length(groove.top - groove.floor)))
        if place.inside is None:
            stands = self._stands_at(obj, stock)
        else:
            # The bore is there already, at its size or with what roughing leaves on it.
            left = max((other.StockToLeave for other in self._earlier_roughing(obj, "Internal")), default=0.0)
            hole = narrowest(place.inside, groove.back + JUST_INSIDE) - left
            if hole - clear <= 0:
                raise RuntimeError(translate("The bore in front of the groove is too small for a tool to go in."))
            stands = place.span - hole
        moves = planned(
            plan, contour=place.contour, groove=groove, width=width, step=min(obj.PassOffset.Value, width),
            leave=obj.StockToLeave, stock=stands, clear=clear)
        moves = [(rapid, Point(place.radius(point.x), point.z)) for rapid, point in moves]
        # Come in and go away outside the stock, or in front of the part: between them the corner may run below a
        # shoulder beside the groove.
        aside, first, last = stock + clear + clearance, moves[0][1], moves[-1][1]
        if place.inside is None:
            moves = [(True, Point(aside, first.z)), *moves, (True, Point(aside, last.z))]
            tip = low
        else:
            z_safe = job.Stock.Shape.BoundBox.ZMax + width + clearance
            moves = [(True, Point(aside, z_safe)), (True, Point(first.x, z_safe)), *moves,
                     (True, Point(last.x, z_safe)), (True, Point(aside, z_safe))]
            tip = high
            self._check_bore(obj, turnTool.get_segmentgroup(), [point for _, point in moves[1:-1]], tip, back)
        feed = obj.ToolController.HorizFeed.Value
        self.commandlist.append(Path.Command("G18"))
        for rapid, point in moves:
            at = {"X": point.x - tip, "Z": point.z - back}
            self.commandlist.append(Path.Command("G0", at) if rapid else Path.Command("G1", {**at, "F": feed}))
        obj.GrooveProgram = json.dumps({
            "version": 1, "inside": place.inside is not None, "width": width, "floor": place.radius(groove.floor),
            "front": groove.front, "back": groove.back, "moves": [[rapid, point.x, point.z] for rapid, point in moves]})

    def _check_bore(self, obj, tool, points, tip, back):
        """Hold the insert and its bar against the bore: the way in and out, and the side opposite the cut."""
        points = [Point(point.x - tip, point.z - back) for point in points]
        moves = [move for move in itertools.pairwise(points) if move[0] != move[1]]
        check_near_wall(self.found.inside, tool, [moves[0], moves[-1]], translate(
            "The insert would hit the bore on its way in or out near {place} ({reason})."))
        ensure_smallest_bore(obj.ToolController)
        check_far_side(self.found.inside, tool, moves, tip, smallest_bore(obj.ToolController))
        warn_unchecked_bar(obj, obj.ToolController)


def SetupProperties():
    return []


def Create(name, obj=None, parentJob=None):
    """Create(name) ... Creates and returns a TurnGroove operation."""
    if obj is None:
        obj = FreeCAD.ActiveDocument.addObject("Path::FeaturePython", name)
    obj.Proxy = ObjectTurnGroove(obj, name, parentJob)
    return obj
