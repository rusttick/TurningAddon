# SPDX-License-Identifier: LGPL-2.0-or-later
"""Finish: one pass along the part's exact contour, for a control that compensates the nose radius.

The operation keeps two things. `FinishProgram` is the part geometry to post: lines and arcs
exactly as modelled. `Path` is where the centre of the insert's nose goes, for display and
simulation; its arcs are chorded finely because the simulator takes straight moves only.
"""

import itertools
import json
import math
import re

import FreeCAD
import Path
from liblathe.base.point import Point as LathePoint
from liblathe.base.segment import Segment as LatheSegment
from liblathe.base.segmentgroup import SegmentGroup
from PathScripts import PathUtils
from PySide import QtCore

from PathTurnScripts import PathTurnBase
from PathTurnScripts.PathTurnSection import SectionError, turned_profile, where
from protolathe.clip import clip
from protolathe.contour import Arc, ContourError, Line
from protolathe.offset import offset

CHORD = 0.005  # mm: how far a chord of the displayed path may lie from its arc
CLEARANCE = 0.01  # mm: the reach check holds the insert this far off the part; contact reads as a collision
ON_CENTRE = 1e-3  # mm: the nose arc's centre must be this close to the tool's reference point


def translate(context, text, disambig=None):
    return QtCore.QCoreApplication.translate(context, text, disambig)


def lathe_segments(contour):
    """A protolathe contour as LibLathe segments."""
    segments = []
    for item in contour:
        segment = LatheSegment(LathePoint(item.start.x, item.start.z), LathePoint(item.end.x, item.end.z))
        if isinstance(item, Arc):
            segment.setBulge(item.sweep if item.clockwise else -item.sweep)  # LibLathe: positive is clockwise
        segments.append(segment)
    return segments


def nose_radius(tool_segments):
    """The radius of the insert's nose: the arc of its outline centred on its reference point."""
    for segment in tool_segments:
        if segment.bulge:
            centre = segment.getCentrePoint()
            if math.hypot(centre.X, centre.Z) <= ON_CENTRE:
                return segment.getRadius()
    raise RuntimeError(translate(
        "PathTurn", "Finish positions the tool by the centre of its nose. Set the tool's Compensation "
                    "to 'Tip centre'."))


def straight_moves(path):
    """The path as straight moves: (start, end, index of the path segment it came from)."""
    moves = []
    for index, segment in enumerate(path):
        if isinstance(segment, Line):
            points = [segment.start, segment.end]
        else:
            step = 2 * math.acos(max(0.0, 1 - CHORD / segment.radius))
            count = max(1, math.ceil(segment.sweep / step))
            points = [segment.point_at(segment.sweep * i / count) for i in range(count)] + [segment.end]
        moves.extend((a, b, index) for a, b in itertools.pairwise(points))
    return moves


class ObjectTurnFinish(PathTurnBase.ObjectOp):
    """Proxy class for the compensated finishing operation."""

    uses_pass_offset = False

    def initOperation(self, obj):
        super().initOperation(obj)
        self._addFinishProperties(obj)

    def opOnDocumentRestored(self, obj):
        super().opOnDocumentRestored(obj)
        self._addFinishProperties(obj)

    @staticmethod
    def _addFinishProperties(obj):
        if not hasattr(obj, "LeadIn"):
            obj.addProperty("App::PropertyLength", "LeadIn", "Turn Path", translate(
                "TurnPath", "Straight run before the contour, continuing its direction at the start"))
            obj.LeadIn = PathTurnBase.millimetres(1.0)
        if not hasattr(obj, "LeadOut"):
            obj.addProperty("App::PropertyLength", "LeadOut", "Turn Path", translate(
                "TurnPath", "Straight run after the contour, continuing its direction at the end"))
            obj.LeadOut = PathTurnBase.millimetres(0.0)
        if not hasattr(obj, "FinishProgram"):
            obj.addProperty("App::PropertyString", "FinishProgram", "Turn Path", translate(
                "TurnPath", "The part geometry this operation posts"))
            obj.setEditorMode("FinishProgram", 2)

    def opExecute(self, obj):
        obj.FinishProgram = ""  # a failed operation must leave nothing to post
        super().opExecute(obj)

    def get_part_outline(self, obj):
        """Section the model exactly; the base class hands the outline on to the tool checks."""
        if len(self.model) != 1:
            raise RuntimeError(translate("PathTurn", "Finish needs a job with exactly one model."))
        if obj.ToolController.Tool.ToolPost != "Front":
            raise RuntimeError(translate("PathTurn", "Finish supports a Front tool post only."))
        try:
            self.profile = turned_profile(self.model[0].Shape, obj.Document)
        except SectionError as error:
            raise RuntimeError(str(error)) from error
        return lathe_segments(self.profile.outside)

    def op_generate_gcode(self, obj, turnTool):
        tool = turnTool.get_segmentgroup()
        nose = round(nose_radius(tool.getSegments()), 6)  # LibLathe keeps single precision
        try:
            # The limits straight from the properties: LibLathe's bound box keeps single precision.
            cut = clip(self.profile.outside, obj.MinDiameter.Value / 2, obj.MaxDiameter.Value / 2,
                       obj.FinalDepth.Value, obj.StartDepth.Value)
            cut = cut.extended(obj.LeadIn.Value, obj.LeadOut.Value)
            path = offset(cut, nose, left=True)
            held_off = offset(cut, nose + CLEARANCE, left=True)
        except ContourError as error:
            raise RuntimeError(str(error)) from error
        self._check_reach(tool, held_off)

        job = PathUtils.findParentJob(obj)
        stock = job.Stock.Shape.BoundBox
        clearance = job.SetupSheet.SafeHeightOffset.Value
        x_clear = max(stock.XMax, max(max(s.start.x, s.end.x) for s in path)) + clearance
        z_safe = stock.ZMax + clearance
        # Come down onto the start from the side the tool is on: along Z onto a face, along X onto a diameter.
        heading = cut[0].heading()
        onto_a_face = abs(heading[0]) > abs(heading[1])
        approach = [(x_clear, z_safe), (path.start.x, z_safe) if onto_a_face else (x_clear, path.start.z)]
        retract = [(x_clear, path.end.z), (x_clear, z_safe)]

        feed = obj.ToolController.HorizFeed.Value
        commands = [Path.Command("G18")]
        commands += [Path.Command("G0", {"X": x, "Z": z}) for x, z in approach]
        commands.append(Path.Command("G0", {"X": path.start.x, "Z": path.start.z}))
        commands += [Path.Command("G1", {"X": end.x, "Z": end.z, "F": feed}) for _, end, _ in straight_moves(path)]
        commands += [Path.Command("G0", {"X": x, "Z": z}) for x, z in retract]
        self.commandlist.extend(commands)

        obj.FinishProgram = json.dumps({
            "version": 1,
            "compensation": "G41",  # the tool is left of the travel: outside an OD cut toward the chuck
            "nose_radius": nose,
            "approach": approach,
            "path": cut.to_data(),
            "retract": retract,
        })

    def _check_reach(self, tool, held_off):
        """Sweep the whole insert outline along the path, held just off the part."""
        part = SegmentGroup()
        for segment in lathe_segments(self.profile.outside):
            part.addSegment(segment)
        moves = straight_moves(held_off)
        try:
            part.validateToolSweeps(
                tool, [(LathePoint(a.x, a.z), LathePoint(b.x, b.z)) for a, b, _ in moves])
        except RuntimeError as error:
            failed = re.match(r"Tool sweep (\d+)", str(error))
            start = moves[int(failed.group(1))][0] if failed else held_off.start
            reason = str(error).split(": ", 1)[-1].split(" at origin")[0].split(":")[0]
            raise RuntimeError(translate(
                "PathTurn", "The insert cannot reach the contour near {place} ({reason}). Check the tool's "
                            "rotation, or end the operation before this point.").format(
                    place=where(start.x, start.z), reason=reason)) from error


def SetupProperties():
    return ["LeadIn", "LeadOut"]


def Create(name, obj=None, parentJob=None):
    """Create(name) ... Creates and returns a TurnFinish operation."""
    if obj is None:
        obj = FreeCAD.ActiveDocument.addObject("Path::FeaturePython", name)
    obj.Proxy = ObjectTurnFinish(obj, name, parentJob)
    return obj
