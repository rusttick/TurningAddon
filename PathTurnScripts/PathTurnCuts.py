# SPDX-License-Identifier: LGPL-2.0-or-later
"""What Turn Rough and Turn Face share: several passes, each kept as the surface it leaves.

`CutProgram` is what the post writes: every pass as part geometry, for a control that puts the nose
beside it. `Path` is where the centre of the nose goes, for display and simulation. Both come from
the same passes, so what is shown is what is posted.
"""

import json
import math

import FreeCAD
import Path
from PathScripts import PathUtils

from PathTurnScripts import PathTurnAddonHelpers, PathTurnBase
from PathTurnScripts.PathTurnFinish import CLEARANCE, check_reach, nose_radius, straight_moves
from PathTurnScripts.PathTurnSection import SectionError, turned_profile
from protolathe.contour import ContourError
from protolathe.insert import FREE_ANGLE, STEEPEST, way_down, way_up
from protolathe.offset import offset


def translate(text):
    return FreeCAD.Qt.translate("PathTurn", text)


def length(value):
    return FreeCAD.Units.Quantity(value, FreeCAD.Units.Length).UserString


def insert_points(tool, inside=False):
    """The corners of an insert's outline as (x away from the surface it cuts, z), about its reference point."""
    sign = -1 if inside else 1
    return [(sign * point.X, point.Z) for segment in tool.getSegments() for point in (segment.start, segment.end)]


def insert_reach(tool, nose, inside=False):
    """How steeply an insert follows the part down toward the chuck, clearance kept, and up from it: degrees."""
    points = insert_points(tool, inside)
    return min(STEEPEST, max(0.0, way_down(points, nose) - FREE_ANGLE)), way_up(points, nose)


class CutsOp(PathTurnBase.ObjectOp):
    """Base of the operations that keep their passes as part geometry. They need a tool with a nose."""

    tool_needed = translate("a turning insert, such as VNMG, WNMG or CCMT")
    supports_direction_control = False
    limited_by_stock = True
    uses_stock_to_leave = True
    posts_surfaces = True

    def initOperation(self, obj):
        super().initOperation(obj)
        self._addCutProperties(obj)

    def opOnDocumentRestored(self, obj):
        super().opOnDocumentRestored(obj)
        self._addCutProperties(obj)

    @staticmethod
    def _addCutProperties(obj):
        for name, tip in (("CutProgram", "The part geometry this operation posts"),
                          ("NotReached", "Where the tool leaves more than Stock To Leave")):
            if not hasattr(obj, name):
                obj.addProperty("App::PropertyString", name, "Turn Path", FreeCAD.Qt.translate("TurnPath", tip))
            obj.setEditorMode(name, 2 if name == "CutProgram" else 1)

    def isToolSupported(self, obj, tool):
        return super().isToolSupported(obj, tool) and hasattr(tool, "Compensation")

    def opExecute(self, obj):
        obj.CutProgram = obj.NotReached = ""  # a failed operation must leave nothing to post
        super().opExecute(obj)

    def get_part_outline(self, obj):
        self.profile = one_profile(self, obj)
        return []

    def cuts_start(self, obj):
        """What every plan starts from: the stock as the operations before this one leave it, the radius that is
        outside all of the job's stock, the fed approach and the clearance, mm."""
        job = PathUtils.findParentJob(obj)
        return (self.stock_before(obj).material, PathTurnAddonHelpers.getStock(obj).XMax,
                PathTurnBase.control_profile(obj).feed_in, job.SetupSheet.SafeHeightOffset.Value)

    def check_outside(self, tool, passes, nose, left):
        """Refuse passes that would take the insert into the part."""
        for one in passes:
            check_reach(self.profile.outside, tool, straight_moves(offset(one.surface, nose + CLEARANCE, left=left)))

    def keep(self, obj, side, nose, cuts, left=()):
        """Store the passes for the post, and their path. `cuts` are (surface, nose path, approach, retract)."""
        if not cuts:
            raise RuntimeError(translate("There is nothing to cut between the limits."))
        feed = obj.ToolController.HorizFeed.Value
        commands = [Path.Command("G18")]
        for _, path, approach, retract in cuts:
            commands += [Path.Command("G0", {"X": x, "Z": z}) for x, z in (*approach, path.start)]
            commands += [Path.Command("G1", {"X": end.x, "Z": end.z, "F": feed}) for _, end, _ in straight_moves(path)]
            commands += [Path.Command("G0", {"X": x, "Z": z}) for x, z in retract]
        self.commandlist.extend(commands)
        obj.CutProgram = json.dumps({
            "version": 2, "side": side, "nose_radius": nose,
            "left": [[one.front, one.back] for one in left],
            "cuts": [{"approach": [list(point) for point in approach], "path": surface.to_data(),
                      "retract": [list(point) for point in retract]} for surface, _, approach, retract in cuts]})


def one_profile(operation, obj):
    """The sectioned profile of the job's one model, for an operation with a tool in the Front post."""
    if len(operation.model) != 1:
        raise RuntimeError(translate("{label} needs a job with exactly one model.").format(label=obj.Label))
    if obj.ToolController.Tool.ToolPost != "Front":
        raise RuntimeError(translate("{label} supports a Front tool post only.").format(label=obj.Label))
    try:
        return turned_profile(operation.model[0].Shape, obj.Document)
    except SectionError as error:
        raise RuntimeError(str(error)) from error


def nose_of(tool):
    return round(nose_radius(tool.getSegments()), 6)  # LibLathe keeps single precision


def planned(plan, **settings):
    """Run a planner and turn its refusals into the operation's."""
    try:
        return plan(**settings)
    except (ContourError, ValueError) as error:
        raise RuntimeError(str(error)) from error


def depth_of_cut(obj):
    depth = obj.PassOffset.Value
    if not math.isfinite(depth) or depth <= 0:
        raise RuntimeError(translate("The depth of cut must be more than zero."))
    return depth
