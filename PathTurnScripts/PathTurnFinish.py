# SPDX-License-Identifier: LGPL-2.0-or-later
"""Finish: one pass along the part's exact contour, for a control that compensates the nose radius.

The operation keeps two things. `FinishProgram` is the part geometry to post: lines and arcs
exactly as modelled. `Path` is where the centre of the insert's nose goes, for display and
simulation; its arcs are chorded finely because the simulator takes straight moves only.

Mode chooses the outside contour, or in Internal the bore's: from its mouth to its bottom, or to
the back of the part. With faces selected only those are cut, neighbours in one go and the others
each with its own way in and out: see protolathe/faces.py.
"""

import itertools
import json
import math
import re
from typing import NamedTuple

import FreeCAD
import Path
import Path.Op.Base as PathOp
from liblathe.base.point import Point as LathePoint
from liblathe.base.segment import Segment as LatheSegment
from liblathe.base.segmentgroup import SegmentGroup
from liblathe.op.base import MachiningMode
from PathScripts import PathUtils
from PySide import QtCore

from PathTurnScripts import PathTurnAddonHelpers, PathTurnBase
from PathTurnScripts.PathTurnBore import (
    BACK_OFF,
    check_far_side,
    check_near_wall,
    ensure_smallest_bore,
    hole_for,
    smallest_bore,
    warn_unchecked_bar,
)
from PathTurnScripts.PathTurnSection import SectionError, is_turned, lies_on, turned_profile, where
from protolathe.bore import mirrored, way_out
from protolathe.clip import clip, stretches, without_undercut_end
from protolathe.contour import JOIN, Arc, Contour, ContourError, Line, Point, distance
from protolathe.faces import fitted, led_in, led_in_from_the_front, runs
from protolathe.insert import FREE_ANGLE, steepest_descent, way_down
from protolathe.offset import offset
from protolathe.stock import Hollow

CHORD = 0.005  # mm: how far a chord of the displayed path may lie from its arc
CLEARANCE = 0.01  # mm: the reach check holds the insert this far off the part; contact reads as a collision
LEAST_LEAD = 0.5  # mm: a way in meets the line of the cut at least this far before it, whatever Lead-in is
ON_CENTRE = 1e-3  # mm: the nose arc's centre must be this close to the tool's reference point


def translate(context, text, disambig=None):
    return QtCore.QCoreApplication.translate(context, text, disambig)


def length(value):
    return FreeCAD.Units.Quantity(value, FreeCAD.Units.Length).UserString


def finish_face(shape, sub):
    """The face of that name, if it is turned about the spindle axis. Anything else raises ValueError."""
    try:
        face = shape.getElement(sub)
    except Exception as error:  # FreeCAD raises several kinds for a name that is gone
        raise ValueError(translate("PathTurn", "{face} is no longer on the model. Select it again.").format(
            face=sub)) from error
    if getattr(face, "ShapeType", "") != "Face" or not is_turned(face):
        raise ValueError(translate("PathTurn", "Select faces of the model that are turned about the spindle axis."))
    return face


class Cut(NamedTuple):
    """One stretch of the contour: what is wanted of it, and that with its way in and out."""

    surface: Contour
    path: Contour
    selected: bool  # cut for its faces, so its neighbours are left alone
    plunged: bool  # fed in along X first; otherwise along Z, from in front of the part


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
        "PathTurn", "The tool must be positioned by the centre of its nose. Set its Compensation to "
                    "'Tip centre'."))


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


def check_reach(contour, tool, moves, advice=""):
    """Sweep the whole insert outline along the moves, (start, end, ...) held just off the part."""
    part = SegmentGroup()
    for segment in lathe_segments(contour):
        part.addSegment(segment)
    try:
        part.validateToolSweeps(tool, [(LathePoint(a.x, a.z), LathePoint(b.x, b.z)) for a, b, *_ in moves])
    except RuntimeError as error:
        failed = re.match(r"Tool sweep (\d+)", str(error))
        start = moves[int(failed.group(1))][0] if failed else moves[0][0]
        reason = str(error).split(": ", 1)[-1].split(" at origin")[0].split(":")[0]
        raise RuntimeError(translate(
            "PathTurn", "The insert cannot reach the contour near {place} ({reason}). Check the tool's "
                        "rotation, or {advice}.").format(
                place=where(start.x, start.z), reason=reason, advice=advice or translate(
                    "PathTurn", "end the operation before this point"))) from error


class ObjectTurnFinish(PathTurnBase.ObjectOp):
    """Proxy class for the compensated finishing operation."""

    tool_needed = translate("PathTurn", "a turning insert, such as VNMG, WNMG or CCMT")
    uses_pass_offset = False
    supports_internal_mode = True
    supports_direction_control = False  # always toward the chuck
    limited_by_stock = True

    def initOperation(self, obj):
        super().initOperation(obj)
        self._addFinishProperties(obj)

    def opFeatures(self, obj):
        return super().opFeatures(obj) | PathOp.FeatureBaseFaces

    def onDocumentRestored(self, obj):
        if not hasattr(obj, "Base"):  # saved before Finish took faces
            self.addBaseProperty(obj)
        super().onDocumentRestored(obj)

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

    @staticmethod
    def _internal(obj):
        return str(obj.Mode) == MachiningMode.INTERNAL.value

    def checks_the_bar(self, obj):
        return self._internal(obj)

    def isToolSupported(self, obj, tool):
        return super().isToolSupported(obj, tool) and hasattr(tool, "Compensation")

    def opRejectAddBase(self, obj, base, sub):
        try:
            finish_face(base.Shape, sub)
        except ValueError as error:
            FreeCAD.Console.PrintWarning(f"{obj.Label}: {error}\n")
            return True
        return False

    @staticmethod
    def selected(obj):
        """The selected faces as (model object, face name)."""
        return [(base, name) for base, names in (getattr(obj, "Base", None) or ()) for name in names or ("",)]

    def _selected_runs(self, obj):
        """The contour in one segment for each face, and the stretches of it the selected faces make.

        ValueError says which face is not on the side Mode asks for.
        """
        picked = self.selected(obj)
        if any(base != picked[0][0] for base, _ in picked):
            raise ValueError(translate("PathTurn", "Select faces of one model only."))
        shape = picked[0][0].Shape
        faces = [(name, finish_face(shape, name)) for _, name in picked]
        profile = turned_profile(shape, obj.Document, joined=False)
        internal = self._internal(obj)
        contour, other = (profile.inside, profile.outside) if internal else (profile.outside, profile.inside)
        wanted = [False] * len(contour or ())
        for name, face in faces:
            on = [lies_on(segment, face) for segment in contour or ()]
            if any(on):
                wanted = [a or b for a, b in zip(wanted, on, strict=True)]
                continue
            if any(lies_on(segment, face) for segment in other or ()):
                raise ValueError((translate(
                    "PathTurn", "{face} is on the outside. Set Mode to External, or remove it.") if internal else translate(
                    "PathTurn", "{face} is in the bore. Set Mode to Internal, or remove it.")).format(face=name))
            raise ValueError(translate(
                "PathTurn", "{face} cannot be cut from the front of the part. Remove it.").format(face=name))
        return contour, runs(contour, wanted)

    def face_summary(self, obj):
        """What will be cut, in a line for the task panel."""
        if not self.selected(obj):
            if self._internal(obj):
                return translate("PathTurn", "Cuts the whole bore. To cut only some of it, add its faces on the Faces tab.")
            return translate("PathTurn", "Cuts the whole outside, <b>the front face included</b>. To leave a face "
                                         "alone, add the others on the Faces tab.")
        try:
            _, stretches_ = self._selected_runs(obj)
        except ValueError as error:  # SectionError is one
            return str(error)
        places = []
        for run in stretches_:
            depths = [z for item in run for z in (item.start.z, item.end.z)]
            front, back = length(max(depths)), length(min(depths))
            places.append(f"Z {front}" if front == back else translate("PathTurn", "Z {front} to {back}").format(
                front=front, back=back))
        return translate("PathTurn", "Cuts only the selected faces: {places}").format(places="; ".join(places))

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
        if not self._internal(obj):
            self.contour = self.profile.outside
        elif self.profile.inside is None:
            raise RuntimeError(translate(
                "PathTurn", "The model has no bore open at the front. Set Mode to External, or model the bore."))
        else:
            self.contour = self.profile.inside
        return lathe_segments(self.contour)

    def _limited(self, obj, contour, cutter):
        # The limits straight from the properties: LibLathe's bound box keeps single precision.
        return cutter(contour, obj.MinDiameter.Value / 2, obj.MaxDiameter.Value / 2,
                      obj.FinalDepth.Value, obj.StartDepth.Value)

    def _cuts(self, obj, nose, faces):
        """What a nose of that radius cuts, in order: the whole contour, or `faces` from _selected_runs."""
        from PathTurnScripts.PathTurnRough import left_by_roughing

        outside, lead_in, lead_out = not self._internal(obj), obj.LeadIn.Value, obj.LeadOut.Value
        part, wanted = faces or (self.contour, None)
        left = left_by_roughing(obj, str(obj.Mode))  # what an earlier Turn Rough was asked to leave, on walls too
        # How far the nose stays off the line of the cut until it is fed.
        fed = PathTurnBase.control_profile(obj).feed_in
        span = 2 * max(max(item.start.x, item.end.x) for item in part) + 1.0
        # The stock as the operations before this one leave it; in a bore, its hole as the outside of a part.
        material = self.material if outside else Hollow(self.material, span)

        def seen(contour):  # a bore is worked out as the outside of a part
            return contour if outside else mirrored(contour, span)

        def stock_face(x):  # the front of the stock where the nose passes at that radius
            x = max(x if outside else span - x, 0.0)  # a cut from the axis starts just past it
            return self.material.face(max(x - nose, 0.0), x + nose)

        def led(surface):  # with its way in and out, and whether the way in is along X
            cut = surface.extended(0.0, lead_out)
            if distance(surface.start, seen(part).start) <= JOIN:
                # Fed in along Z from in front of whatever stock stands there, not of the bar as it came.
                top = led_in_from_the_front(cut, nose, max(lead_in, LEAST_LEAD), -math.inf).start
                # ... or of the part's own end, where the stock has none there: beside a bore's mouth.
                front = max(stock_face(top.x), top.z - nose) + nose + fed
                return led_in_from_the_front(cut, nose, max(lead_in, LEAST_LEAD), front), False
            # Fed in along X from above whatever stock stands there: a step that roughing left, or all of the bar.
            lead, furthest = max(lead_in, LEAST_LEAD, left), math.inf if outside else span
            top = led_in(cut, nose, lead, 0.0, furthest).start
            stands = material.outer(top.z - nose, top.z + nose) - (top.x - nose)
            room = max(left, stands) + (fed if outside else BACK_OFF)
            return led_in(cut, nose, lead, room, furthest), True

        if wanted is None:
            surface = without_undercut_end(
                self._limited(obj, self.contour, clip), obj.FinalDepth.Value, outside=outside)
            path, plunged = led(seen(surface))
            return [Cut(surface, seen(path), selected=False, plunged=plunged)]

        cuts = []
        for run in wanted:
            for stretch in self._limited(obj, run, stretches):
                surface = without_undercut_end(stretch, obj.FinalDepth.Value, outside=outside)
                surface = fitted(seen(surface), seen(part), nose)
                path, plunged = led(surface)
                cuts.append(Cut(seen(surface), seen(path), selected=True, plunged=plunged))
        if not cuts:
            raise ContourError("the limits leave nothing of the selected faces to cut")
        return cuts

    def op_generate_gcode(self, obj, turnTool):
        internal = self._internal(obj)
        tool = turnTool.get_segmentgroup()
        nose = round(nose_radius(tool.getSegments()), 6)  # LibLathe keeps single precision
        self.material = self.stock_before(obj).material
        if internal:  # the bore is finished from a hole that is there: this far in, and wide enough for the insert
            reach = [-point.X for segment in tool.getSegments() for point in (segment.start, segment.end)]
            depths = [point.z for item in self.contour for point in (item.start, item.end) if point.x > CLEARANCE]
            hole_for(obj, self.material, max(obj.FinalDepth.Value, min(depths)) + CLEARANCE, obj.StartDepth.Value,
                     across=max(reach) - min(reach))
        try:
            faces = self._selected_runs(obj) if self.selected(obj) else None
            cuts = self._cuts(obj, nose, faces)
            paths = [offset(cut.path, nose, left=not internal) for cut in cuts]
            # For the checks, the same for a nose that much larger: off the surfaces beside the cut as well.
            held_off = [offset(cut.path, nose + CLEARANCE, left=not internal)
                        for cut in self._cuts(obj, nose + CLEARANCE, faces)]
        except ValueError as error:  # ContourError and SectionError are both
            raise RuntimeError(str(error)) from error

        job = PathUtils.findParentJob(obj)
        stock = job.Stock.Shape.BoundBox
        clearance = job.SetupSheet.SafeHeightOffset.Value
        # Outside all of the job's stock, as it came: a square bar reaches farther than its bounding box says.
        x_clear = max(stock.XMax, PathTurnAddonHelpers.stockRadius(job.Stock),
                      *(max(s.start.x, s.end.x) for path in paths for s in path)) + clearance
        z_safe = stock.ZMax + clearance
        rapids = self._bore_rapids if internal else self._outside_rapids
        ways = [rapids(cut, path, nose, x_clear, z_safe) for cut, path in zip(cuts, paths, strict=True)]
        # Outside the stock the tool goes straight from one cut to the next, and in a bore by way of its mouth.
        aside = (x_clear, z_safe)
        ways[0][0].insert(0, aside)
        if ways[-1][1][-1] != aside:
            ways[-1][1].append(aside)

        if internal:
            ensure_smallest_bore(obj.ToolController)
            moves = [move for cut, path in zip(cuts, held_off, strict=True)
                     for move in self._bore_moves(cut, path, nose, z_safe)]
            check_near_wall(self.contour, tool, moves, translate(
                "PathTurn", "The insert cannot reach the bore near {place} ({reason}). Check the tool's rotation, "
                            "or end the operation before this point."))
            check_far_side(self.contour, tool, moves, nose, smallest_bore(obj.ToolController))
            warn_unchecked_bar(obj, obj.ToolController)
        else:
            for cut, path in zip(cuts, held_off, strict=True):
                moves = straight_moves(path)
                if cut.selected:
                    moves += itertools.pairwise([path.end, *self._back_off(path, nose, x_clear)])
                if cut.plunged:
                    moves.insert(0, (Point(x_clear, path.start.z), path.start))
                check_reach(self.contour, tool, moves, advice=translate(
                    "PathTurn", "leave out the face there") if cut.selected else "")
        for cut in cuts:
            self._warn_of_rubbing(obj, tool, cut.surface, nose, internal)

        feed = obj.ToolController.HorizFeed.Value
        commands = [Path.Command("G18")]
        for path, (approach, retract) in zip(paths, ways, strict=True):
            commands += [Path.Command("G0", {"X": x, "Z": z}) for x, z in approach]
            commands.append(Path.Command("G0", {"X": path.start.x, "Z": path.start.z}))
            commands += [Path.Command("G1", {"X": end.x, "Z": end.z, "F": feed}) for _, end, _ in straight_moves(path)]
            commands += [Path.Command("G0", {"X": x, "Z": z}) for x, z in retract]
        self.commandlist.extend(commands)

        obj.FinishProgram = json.dumps({
            "version": 3,
            # Toward the chuck the tool is left of the travel outside the part, and right of it in a bore.
            "side": "right" if internal else "left",
            "nose_radius": nose,
            "cuts": [{"approach": approach, "path": cut.path.to_data(), "retract": retract}
                     for cut, (approach, retract) in zip(cuts, ways, strict=True)],
        })

    @staticmethod
    def _back_off(path, nose, x_clear):
        """The way out of a selected cut outside: off the surface and away from a wall behind it, then along X."""
        (hx, hz), gap = path[-1].heading(at_end=True), max(nose, BACK_OFF)
        along = gap if abs(hz) >= abs(hx) else 0.0  # after a face there is only its own side to leave by
        off = Point(path.end.x - hz * gap - hx * along, path.end.z + hx * gap - hz * along)
        return [off, Point(x_clear, off.z)]

    @classmethod
    def _outside_rapids(cls, cut, path, nose, x_clear, z_safe):
        # To the start from the side it is fed from: along X to a plunge, along Z to a cut from the front.
        approach = [(x_clear, path.start.z) if cut.plunged else (path.start.x, z_safe)]
        if cut.selected:
            return approach, [tuple(point) for point in cls._back_off(path, nose, x_clear)]
        return approach, [(x_clear, path.end.z)]

    @classmethod
    def _bore_rapids(cls, cut, path, nose, x_clear, z_safe):
        # In along Z from in front of the part, and back out that way, clear of what was cut.
        return [(path.start.x, z_safe)], [tuple(point) for point in cls._out_of_bore(cut, path, nose, z_safe)]

    @staticmethod
    def _out_of_bore(cut, path, nose, z_safe):
        if not cut.selected:
            return way_out(path, BACK_OFF, z_safe)
        gap = max(nose, BACK_OFF)
        # The way in is nearer the axis than anything it cut.
        out = way_out(Contour(path.segments[1:]) if cut.plunged else path, gap, z_safe)
        hx, hz = path[-1].heading(at_end=True)
        if abs(hz) >= abs(hx):  # away from a floor behind the cut too
            out = [Point(point.x, point.z - hz * gap) for point in out[:-1]] + out[-1:]
        return out

    @classmethod
    def _bore_moves(cls, cut, path, nose, z_safe):
        """Every move made inside the bore: in, along the cut and out."""
        stops = [path.end, *cls._out_of_bore(cut, path, nose, z_safe)]
        return [(Point(path.start.x, z_safe), path.start), *((a, b) for a, b, _ in straight_moves(path)),
                *itertools.pairwise(stops)]

    @staticmethod
    def _warn_of_rubbing(obj, tool, cut, nose, internal):
        """Say so when the insert's trailing edge follows the part with less than the free angle between them."""
        sign = -1 if internal else 1
        points = [(sign * p.X, p.Z) for segment in tool.getSegments() for p in (segment.start, segment.end)]
        free = way_down(points, nose) - steepest_descent(cut, inside=internal)
        if steepest_descent(cut, inside=internal) > 0 and free < FREE_ANGLE - 1e-3:
            FreeCAD.Console.PrintWarning(translate(
                "PathTurn", "{label}: the back of the insert clears the part by only {free} degrees where the "
                            "surface goes down toward the chuck. It should be {wanted} or more.\n").format(
                    label=obj.Label, free=f"{max(free, 0.0):.1f}", wanted=f"{FREE_ANGLE:g}"))


def SetupProperties():
    return ["Mode", "LeadIn", "LeadOut"]


def Create(name, obj=None, parentJob=None):
    """Create(name) ... Creates and returns a TurnFinish operation."""
    if obj is None:
        obj = FreeCAD.ActiveDocument.addObject("Path::FeaturePython", name)
    obj.Proxy = ObjectTurnFinish(obj, name, parentJob)
    return obj
