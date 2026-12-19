"""Straight threading with spindle-synchronized G33, on a selected face of the model.

An outside face is the thread's major diameter and the insert cuts inward from it; a bore is the
minor diameter and the insert cuts outward.

The selected faces give the limits: Axial Max is their front and Axial Min their back, until a number is
typed. Axial Min is where the tool may go to and no farther. Its tip is sent as far short of that as the tool
reaches toward the chuck, so the thread ends that much in front of the limit, in a relief or in material
alike. The thread begins a run-in in front of Axial Max. One check holds: between Axial Min and the start
nothing may stand above the thread face, in the part or in the stock the operations before leave.
"""

import math
from dataclasses import dataclass
from typing import NamedTuple

import FreeCAD
import Part
import Path
import Path.Op.Base as PathOp
import PathScripts.PathUtils as PathUtils
from liblathe.op.base import MachiningMode

from . import PathTurnBase
from . import PathTurnAddonHelpers as helpers
from .PathTurnBore import (
    check_far_side,
    check_near_wall,
    ensure_smallest_bore,
    hole_for,
    mirrored_outline,
    smallest_bore,
    warn_unchecked_bar,
)
from .PathTurnSection import turned_profile
from protolathe import thread_limits
from protolathe.bore import bored_length, narrowest, threaded_bore
from protolathe.contour import Contour, Point
from protolathe.machine import AWAY_FROM_AXIS, FADES, NOT_KNOWN, RING
from protolathe.threads import (
    ON,
    SHARP_V,
    ThreadedLength,
    basic_major,
    basic_minor,
    bluntest_tip,
    cut_diameter,
    end_overrun,
    flank_reach,
    standing,
    threaded_length,
    tooth_height,
)

RUNOUT_MARGIN = 0.02  # mm: LibLathe keeps single precision and reads contact as a collision
SHOULDER_ROOM = 0.1  # mm: how far in front of a shoulder at its back a thread's limit starts out
ON_AXIS = 1e-3  # mm: a cylinder whose axis is this close to the spindle's is on it
BORE_LANE = 1.27  # mm: the least the insert is kept inside a bore on its way to a thread and back
SAME = 1e-6  # mm: diameters closer than this are equal
STANDS = 0.5  # mm: stock this far above a thread face is a wall, not what roughing left on it
NEAR_ENOUGH = 1e-3  # mm: the stock's corners are kept in single precision


def translate(text):
    return FreeCAD.Qt.translate("PathTurn", text)


def _length(value):
    return FreeCAD.Units.Quantity(value, FreeCAD.Units.Length).UserString


class ThreadFace(NamedTuple):
    """A cylinder face about the spindle axis, mm."""

    radius: float
    front: float
    back: float
    inside: bool  # a bore


def thread_face(shape, sub):
    """The cylinder face about the spindle axis that a thread can be cut on.

    Anything else raises ValueError, saying what is wrong with it.
    """
    try:
        face = shape.getElement(sub)
    except (Part.OCCError, ValueError, RuntimeError, IndexError) as error:
        raise ValueError(translate("The thread face is no longer on the model. Select it again.")) from error
    surface = getattr(face, "Surface", None)
    if (face.ShapeType != "Face" or not isinstance(surface, Part.Cylinder) or abs(surface.Axis.z) < 1 - 1e-9
            or math.hypot(surface.Center.x, surface.Center.y) > ON_AXIS):
        raise ValueError(translate("A thread is cut on a cylinder about the spindle axis. Select such a face."))
    u0, u1, v0, v1 = face.ParameterRange
    point, normal = face.valueAt((u0 + u1) / 2, (v0 + v1) / 2), face.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
    depths = [vertex.Z for vertex in face.Vertexes]
    return ThreadFace(
        surface.Radius, max(depths), min(depths), inside=normal.x * point.x + normal.y * point.y < 0)


def face_span(shape, sub):
    """The front and the back Z of any face of the model. ValueError when it is gone, or no face."""
    try:
        face = shape.getElement(sub)
    except (Part.OCCError, ValueError, RuntimeError, IndexError) as error:
        raise ValueError(translate("{face} is no longer on the model. Select it again.").format(face=sub)) from error
    if getattr(face, "ShapeType", "") != "Face":
        raise ValueError(translate("Select faces of the model."))
    depths = [vertex.Z for vertex in face.Vertexes] or [face.BoundBox.ZMin, face.BoundBox.ZMax]
    return max(depths), min(depths)


def _edges(tool):
    """A LibLathe insert outline as (x0, z0, x1, z1) edges; an arc counts as its lowest and farthest point."""
    edges = []
    for segment in tool.getSegments():
        if segment.bulge:
            box = segment.Boundbox()
            edges.append((box.XMin, box.ZMin, box.XMin, box.ZMin))
        else:
            edges.append((segment.start.X, segment.start.Z, segment.end.X, segment.end.Z))
    return edges


@dataclass(frozen=True)
class ThreadSpec:
    """The thread an operation cuts. Lengths are mm."""

    major: float  # the face's diameter, or in a bore what the insert's tip is cut to
    minor: float  # what the insert's tip is cut to, or in a bore the face's diameter
    pitch: float
    tip_radius: float
    name: str = ""  # 7/16-20 UNF-3A; empty for a Custom thread
    limits: thread_limits.Limits | None = None
    inside: bool = False
    warning: str = ""  # the face lies outside the class's limits, or the tip is too blunt
    off_size: bool = False  # the first of those
    bluntest: float = 0.0  # in a bore, the largest tip radius a bolt clears, if this one is larger


@dataclass(frozen=True)
class FaceLength:
    """The selected face and what the model does around it."""

    face: ThreadFace
    length: ThreadedLength
    contour: Contour  # the outside or the inside contour, whichever holds the face
    leaves: float | None = None  # the Z where a through bore leaves the part


@dataclass(frozen=True)
class BoreCut:
    """What an internal thread needs beyond an external one. Points are protolathe's, mm."""

    way_in: tuple[Point, ...]
    at: Point  # where the cycle starts and returns to, clear of the bore
    way_out: tuple[Point, ...]
    past_back: float  # how far the thread runs past the back of the part, or 0
    floor: float | None  # the Z of the step or floor behind the thread


def nominal_size(standard, text, face, pitch=0.0, inside=False):
    """A thread's nominal size from what the operation holds: a size's name, a diameter, or nothing.

    Nothing means the listed size nearest the face, or whose bore is nearest it. A diameter is inches for a Unified thread
    and mm for a metric one, and gives a special size.
    """
    text = (text or "").strip()
    if not text:
        return thread_limits.nearest_size(standard, face, pitch, inside).name
    if any(size.name == text for size in thread_limits.sizes(standard)):
        return text
    try:
        number = float(text[1:] if standard == "Metric" and text[:1] in "Mm" else text)
    except ValueError as error:
        raise ValueError(translate("{text} is not a size of {standard} thread.").format(
            text=text, standard=standard)) from error
    return number * (thread_limits.MM_PER_INCH if standard == "Imperial" else 1.0)


def blank_fault(diameter, held, inside=False):
    """What is wrong with a face's diameter for a thread of those limits, in a few words; empty when nothing is."""
    low, high = held.minor if inside else held.major
    if diameter > high + SAME:
        return translate("bore too large") if inside else translate("face too large")
    if diameter < low - SAME:
        return translate("bore too small") if inside else translate("face too small")
    return ""


def is_threading_tool(tool):
    return hasattr(tool, "ProfileAngle")


class ObjectTurnThread(PathTurnBase.ObjectOp):
    tool_needed = translate("a threading tool")
    supports_css = False
    feed_is_pitch = True  # one pitch per revolution: the Tool Controller's feed is not used
    uses_pass_offset = False  # the control plans the passes, from Passes; the path shown has as many

    def initOperation(self, obj):
        super().initOperation(obj)
        self._addThreadProperties(obj)
        self.setEditorModes(obj, self.opFeatures(obj))

    def opFeatures(self, obj):
        return super().opFeatures(obj) | PathOp.FeatureBaseFaces

    def onDocumentRestored(self, obj):
        if not hasattr(obj, "Base"):  # saved before a thread took a face
            self.addBaseProperty(obj)
        super().onDocumentRestored(obj)

    def opOnDocumentRestored(self, obj):
        super().opOnDocumentRestored(obj)
        self._addThreadProperties(obj)
        self.setEditorModes(obj, self.opFeatures(obj))

    def opRejectAddBase(self, obj, base, sub):
        try:
            face_span(base.Shape, sub)
        except ValueError as error:
            FreeCAD.Console.PrintWarning(f"{obj.Label}: {error}\n")
            return True
        return False

    @staticmethod
    def _picked(obj):
        """The selected faces as (model object, face name)."""
        return [(base, name) for base, names in (getattr(obj, "Base", None) or ()) for name in names or ("",)]

    def faces(self, obj):
        """The thread's face among the selected ones, and the Z of the selection's front and back; None with none.

        The thread is cut on the largest cylinder selected, or in a bore on the smallest. The other faces only
        stretch the limits: a relief for the tool to run into, a chamfer in front. ValueError says what is wrong
        with the selection.
        """
        picked = self._picked(obj)
        if not picked:
            return None
        if any(base != picked[0][0] for base, _ in picked):
            raise ValueError(translate("Select faces of one model only."))
        shape = picked[0][0].Shape
        spans = [face_span(shape, name) for _, name in picked]
        cylinders = []
        for _, name in picked:
            try:
                cylinders.append(thread_face(shape, name))
            except ValueError:
                pass  # a face that only stretches the limits
        if not cylinders:
            raise ValueError(translate("A thread is cut on a cylinder about the spindle axis. Select such a face."))
        if len({face.inside for face in cylinders}) > 1:
            raise ValueError(translate("Select faces of the outside or of the bore, not of both."))
        widest = (min if cylinders[0].inside else max)(cylinders, key=lambda face: (face.radius, -face.front))
        return widest, max(front for front, _ in spans), min(back for _, back in spans)

    def selected_face(self, obj):
        """The face the thread is cut on, or None."""
        try:
            found = self.faces(obj)
        except ValueError:
            return None
        return None if found is None else found[0]

    def face_diameter(self, obj):
        """The diameter of the one selected face in mm, or None."""
        face = self.selected_face(obj)
        return None if face is None else 2 * face.radius

    def is_bore(self, obj):
        """True when the selected face is a bore."""
        face = self.selected_face(obj)
        return face is not None and face.inside

    def isToolSupported(self, obj, tool):
        if not is_threading_tool(tool):
            return False
        if super().isToolSupported(obj, tool):
            return True
        # Until a face is selected the thread may be on either side, so a tool for either will do.
        return (self.selected_face(obj) is None and getattr(tool, "ToolPost", None) in ("Front", "Rear")
                and getattr(tool, "Mode", None) == MachiningMode.INTERNAL.value)

    def checks_the_bar(self, obj):
        return self.is_bore(obj)

    def leaves_the_part(self, obj):
        """True when the thread is in a bore and the tool goes out of the back of the part."""
        try:
            found = self.thread_length(obj)
        except ValueError:  # the operation says what is wrong when it runs
            return False
        return found is not None and found.leaves is not None and self.limits(obj)[1] < found.leaves - ON

    @staticmethod
    def _pass_depth(obj):
        """The depth of each pass of the path shown: the thread's depth in the operation's passes."""
        depth = abs(obj.MaxDiameter.Value - obj.MinDiameter.Value) / 2
        return depth / max(1, obj.Passes) * (1 + 1e-6)  # or rounding makes one pass more

    def required_tool_mode(self, obj=None):
        inside = obj is not None and self.is_bore(obj)
        return (MachiningMode.INTERNAL if inside else MachiningMode.EXTERNAL).value

    def thread_spec(self, obj):
        """The thread on the selected face, or None with no face or no pitch yet.

        A thread of a standard is cut to the middle of its class's pitch diameter, by an insert
        of the tool's tip radius. A Custom thread is cut to the minor diameter typed, or in a bore
        to the major one. Raises ValueError for a thread that cannot be: no such size or class,
        too coarse a pitch, or a tool that is not for threads.
        """
        face, pitch = self.selected_face(obj), obj.Pitch.Value
        if face is None or pitch <= 0:
            return None
        major = 2 * face.radius
        tool = getattr(getattr(obj, "ToolController", None), "Tool", None)
        if tool is not None and not is_threading_tool(tool):
            raise ValueError(translate(
                "T{number}, {tool}, is not a threading tool. Choose one on the Tool tab, or add one to the job with the "
                "Turning Tool Library.").format(number=obj.ToolController.ToolNumber, tool=tool.Label))
        tip = getattr(tool, "TipRadius", 0.0)
        tip = float(getattr(tip, "Value", tip))
        standard = str(obj.ThreadStandard)
        if face.inside:
            return self._bore_spec(obj, standard, 2 * face.radius, pitch, tip)
        if standard == "Custom":
            typed = obj.MinDiameter.Value
            spec = ThreadSpec(major, typed if 0 < typed < major - SAME else basic_minor(major, pitch), pitch, tip)
        else:
            size = nominal_size(standard, getattr(obj, "ThreadSize", ""), major)
            fit = self._fit(obj, standard, inside=False)
            held = thread_limits.limits(standard, size, pitch, fit)
            low, high = held.major
            name = f"{thread_limits.designation(standard, size, pitch)}-{fit}"
            warning = "" if low - SAME <= major <= high + SAME else translate(
                "The face is {diameter} in diameter. {name} takes a blank of {low} to {high}.").format(
                    diameter=_length(major), name=name, low=_length(low), high=_length(high))
            spec = ThreadSpec(major, cut_diameter(sum(held.pitch_diameter) / 2, pitch, tip), pitch, tip, name, held,
                              warning=warning, off_size=bool(warning))
        if not 0 < spec.minor < major:
            raise ValueError(translate("The pitch is too coarse for a face {diameter} in diameter.").format(
                diameter=_length(major)))
        return spec

    @staticmethod
    def _fit(obj, standard, inside):
        """The operation's thread class, which must be one for that side of the part."""
        usual = thread_limits.default_class(standard, inside)
        fit = getattr(obj, "ThreadClass", "") or usual
        if fit not in thread_limits.classes(standard, inside):
            raise ValueError(translate("{fit} is not a class for {side} threads. Choose another, such as {usual}.").format(
                fit=fit, side=translate("internal") if inside else translate("external"), usual=usual))
        return fit

    def _bore_spec(self, obj, standard, minor, pitch, tip):
        """The thread in a bore: the bore is the minor diameter and the major is cut."""
        if standard == "Custom":
            typed = obj.MaxDiameter.Value
            # Anything deeper than the sharp V is the operation's own default, not a thread's diameter.
            major = typed if minor + SAME < typed < minor + 2 * SHARP_V * pitch else basic_major(minor, pitch)
            return ThreadSpec(major, minor, pitch, tip, inside=True)
        size = nominal_size(standard, getattr(obj, "ThreadSize", ""), minor, pitch, inside=True)
        fit = self._fit(obj, standard, inside=True)
        held = thread_limits.limits(standard, size, pitch, fit)
        middle = sum(held.pitch_diameter) / 2
        major = cut_diameter(middle, pitch, tip, internal=True)
        name = f"{thread_limits.designation(standard, size, pitch)}-{fit}"
        low, high = held.minor
        off_size = not low - SAME <= minor <= high + SAME
        bluntest = bluntest_tip(middle, pitch, held.major[0])
        warnings = []
        if off_size:
            warnings.append(translate("The bore is {diameter} in diameter. {name} takes a bore of {low} to {high}.").format(
                diameter=_length(minor), name=name, low=_length(low), high=_length(high)))
        if tip > bluntest + SAME:
            warnings.append(translate(
                "The insert's tip, of radius {tip}, is too blunt for {name}: its bolt needs {bluntest} or less.").format(
                    tip=_length(tip), name=name, bluntest=_length(bluntest)))
        if major <= minor:
            raise ValueError(translate("{name} cannot be cut in a bore {diameter} in diameter.").format(
                name=name, diameter=_length(minor)))
        return ThreadSpec(major, minor, pitch, tip, name, held, inside=True, warning=" ".join(warnings),
                          off_size=off_size, bluntest=bluntest if tip > bluntest + SAME else 0.0)

    def diameters_from_face(self, obj):
        """Give the thread its diameters: one is the face's, and the thread asked for gives the other."""
        try:
            spec = self.thread_spec(obj)
        except ValueError:
            return
        if spec is None:
            return
        for prop, value in (("MaxDiameter", spec.major), ("MinDiameter", spec.minor)):
            if prop in dict(obj.ExpressionEngine):
                obj.setExpression(prop, None)
            if abs(getattr(obj, prop).Value - value) > SAME:
                setattr(obj, prop, value)

    def setThread(self, obj, standard, pitch=None, size=None, fit=None):
        """What thread is cut: a standard or Custom, and whichever of pitch in mm, size and class are given.

        An empty size is the listed size nearest the face; an empty class is the standard's usual one.
        """
        obj.ThreadStandard = standard
        if pitch is not None and abs(obj.Pitch.Value - pitch) > SAME:
            obj.Pitch = pitch
        for prop, value in (("ThreadSize", size), ("ThreadClass", fit)):
            if value is not None and getattr(obj, prop) != value:
                setattr(obj, prop, value)
        self.setEditorModes(obj, self.opFeatures(obj))
        self.diameters_from_face(obj)

    def thread_length(self, obj):
        """The thread's face and what the model does around it, or None with no face selected.

        Raises ValueError when the face cannot be threaded.
        """
        found = self.faces(obj)
        if found is None:
            return None
        face = found[0]
        base = self._picked(obj)[0][0]
        profile = turned_profile(base.Shape, obj.Document)
        root = self._root(obj, face)
        if not face.inside:
            return FaceLength(
                face, threaded_length(profile.outside, face.radius, face.front, face.back, root), profile.outside)
        if profile.inside is None:
            raise ValueError(translate("That bore is not open at the front of the part."))
        length, leaves = bored_length(profile.inside, face.radius, face.front, face.back, root)
        return FaceLength(face, length, profile.inside, leaves)

    @staticmethod
    def _root(obj, face):
        """The radius the insert's tip is cut to."""
        return (obj.MaxDiameter if face.inside else obj.MinDiameter).Value / 2

    def face_depths(self, obj):
        """Axial Max and Axial Min as the selected faces give them, or None with no face or no pitch yet.

        They are the front and the back of the selection. Two things move the back: a shoulder that stands
        there, which the limit starts out a little in front of, and a bore that goes through the part, where
        the thread runs out of the back by RunOut pitches.
        """
        if not hasattr(obj, "RunIn") or obj.Pitch.Value <= 0 or obj.MinDiameter.Value <= 0:
            return None
        found = self.thread_length(obj)
        if found is None:
            return None
        face, front, back = self.faces(obj)
        if face.inside:
            if found.leaves is not None and back <= found.leaves + ON:
                return front, found.leaves - obj.RunOut * obj.Pitch.Value - self.past_tip(obj, face)
            stands = narrowest(found.contour, back - SHOULDER_ROOM, back) < face.radius - ON
        else:
            stands = standing(found.contour, face.radius, back - SHOULDER_ROOM, back) is not None
        return front, back + SHOULDER_ROOM if stands else back

    def limits(self, obj):
        """Axial Max and Axial Min: typed, or what the faces give while the limits still follow the model.

        FreeCAD brings a limit that follows the model up to date when the operation is computed. Asked before
        that, in the panel of a new operation, this already has it.
        """
        bound, given, found = dict(obj.ExpressionEngine), None, []
        for index, name in enumerate(("StartDepth", "FinalDepth")):
            if bound.get(name) == "Op" + name:
                given = given or self.face_depths(obj)
                if given is not None:
                    found.append(given[index])
                    continue
            found.append(getattr(obj, name).Value)
        return tuple(found)

    def reach(self, obj, inside):
        """How far the tool reaches toward the chuck from its tip: its outline's, where it is widest.

        It is also what is entered at the control when the tool's chuck side is touched on the face of the stock:
        the tip is then that far in front of the face.
        """
        if getattr(obj, "ToolController", None) is None:
            return 0.0
        return flank_reach(_edges(self._insert(obj, inside)), math.inf)

    def past_tip(self, obj, face):
        """How far the tool goes toward the chuck beyond where its tip is sent: its reach, and what the control
        may add to the stroke."""
        depth = abs(face.radius - self._root(obj, face))
        return self.reach(obj, face.inside) + end_overrun(
            depth, obj.PlungeAngle.Value, PathTurnBase.control_profile(obj))

    def stroke(self, obj):
        """Z BEGIN and Z END of the thread, for the tool's tip.

        It begins the run-in in front of Axial Max. It ends where the tool, reaching toward the chuck and run on
        by the control, stops at Axial Min.
        """
        face = self.faces(obj)[0]
        start, final = self.limits(obj)
        return start + obj.RunIn * obj.Pitch.Value, final + self.past_tip(obj, face)

    def ends_in_material(self, obj):
        """True when the tip stops in solid material, where the thread runs out, and not in a relief or in air."""
        found, end = self.thread_length(obj), self.stroke(obj)[1]
        root = self._root(obj, found.face)
        if found.face.inside:
            return narrowest(found.contour, end, end) < root - ON
        return standing(found.contour, root, end, end) is not None

    def _check_way(self, obj, found, begin, end):
        """Refuse an outside thread whose tool would meet anything that stands above the thread face.

        Between Axial Min and the start of the thread: in the part, and in the stock as the operations before
        this one leave it. The bar may stand where the part has no shoulder: over a relief that was not cut, or
        behind a stretch that was turned down so far and no farther. Only the tool's outline is known: its
        holder is not.
        """
        face, limit = found.face, self.limits(obj)[1]
        if end >= min(begin, face.front) - SAME:
            raise RuntimeError(translate(
                "There is no room for a thread between the limits. The tool reaches {reach} toward the chuck from "
                "its tip, so the thread would end at Z {end}, in front of where it starts. Move Axial Min "
                "back.").format(reach=_length(end - limit), end=_length(end)))
        stands = standing(found.contour, face.radius, limit, begin)
        if stands is not None:
            raise RuntimeError(translate(
                "The part stands {over} above the thread face at Z {at}, between Axial Min and the start of the "
                "thread: the tool would hit it. Move Axial Min in front of it, or Axial Max behind it.").format(
                    over=_length(stands[1] - face.radius), at=_length(stands[0])))
        # What roughing left on a shoulder of the part just behind the limit is the shoulder's, not a wall.
        behind = standing(found.contour, face.radius, limit - STANDS, limit)
        back = limit if behind is None else max(limit, behind[0] + STANDS)
        if back >= begin:
            return
        stock = self.stock_before(obj).material.rises(face.radius + STANDS, begin, back)
        if stock is not None:
            raise RuntimeError(translate(
                "The stock still stands {over} above the thread face at Z {at}, between Axial Min and the start "
                "of the thread: the tool would hit it. Turn it down to the face first, with operations before "
                "this one in the job, or move Axial Min in front of it.").format(
                    over=_length(stock[1] - face.radius), at=_length(stock[0])))

    def _insert(self, obj, inside):
        """The insert's outline with its tip pointing down, as `flank_reach` takes it."""
        insert = self.turning_tool(obj)[0].get_segmentgroup()
        return mirrored_outline(insert) if inside else insert

    def opUpdateDepths(self, obj):
        super().opUpdateDepths(obj)
        try:
            if hasattr(obj, "Pitch"):
                self.diameters_from_face(obj)
            depths = self.face_depths(obj)
        except (ValueError, RuntimeError):  # the operation says what is wrong when it runs
            return
        if depths is not None:
            obj.OpStartDepth, obj.OpFinalDepth = depths

    def face_summary(self, obj):
        """What the selected faces give, in a line for the task panel; empty with no face selected."""
        try:
            found = self.thread_length(obj)
        except ValueError as error:
            return str(error)
        if found is None:
            return ""
        face = found.face
        diameter = _length(2 * face.radius)
        what = translate("Bore") if face.inside else translate("Diameter")
        summary = translate("{what} {diameter}, Z {front} to Z {back}").format(
            what=what, diameter=diameter, front=_length(face.front), back=_length(face.back))
        if obj.Pitch.Value <= 0:
            return summary
        try:
            spec = self.thread_spec(obj)
        except ValueError as error:
            return f"{summary}. {error}"
        if spec.limits is not None:
            blank = spec.limits.minor if face.inside else spec.limits.major
            summary += translate(
                ". {name}: {which} {blank_low} to {blank_high}, pitch diameter {low} to {high}").format(
                    name=spec.name, which=translate("minor") if face.inside else translate("major"),
                    blank_low=_length(blank[0]), blank_high=_length(blank[1]),
                    low=_length(spec.limits.pitch_diameter[0]), high=_length(spec.limits.pitch_diameter[1]))
        summary += translate(". Cut to a {which} diameter of {cut} with a tip of radius {tip}.").format(
            which=translate("major") if face.inside else translate("minor"),
            cut=_length(spec.major if face.inside else spec.minor), tip=_length(spec.tip_radius))
        if getattr(obj, "ToolController", None) is not None:
            try:
                begin, end = self.stroke(obj)
                in_material = self.ends_in_material(obj)
            except (ValueError, RuntimeError) as error:
                return f"{summary} {error}"
            summary += " " + translate(
                "The tool goes as far as Z {limit}. It reaches {reach} toward the chuck from its tip, so the thread's "
                "last full turn is at Z {end}; it starts at Z {begin}.").format(
                    limit=_length(self.limits(obj)[1]), reach=_length(self.reach(obj, face.inside)),
                    end=_length(end), begin=_length(begin))
            if self.leaves_the_part(obj):
                summary += " " + translate("The tool goes out of the back of the part: keep the chuck clear of it.")
            height, full, leaves = self.tooth(obj)
            if full > 0:
                held = spec.limits and (spec.limits.minor if face.inside else spec.limits.major)
                summary += " " + translate(
                    "A full-profile insert: its shoulders top the crests and leave a {which} diameter of "
                    "{leaves}.").format(which=translate("minor") if face.inside else translate("major"),
                                        leaves=_length(leaves))
                if held and not held[0] - SAME <= leaves <= held[1] + SAME:
                    summary += " " + translate("That is outside the class's {low} to {high}.").format(
                        low=_length(held[0]), high=_length(held[1]))
            if in_material:
                summary += " " + {
                    FADES: translate("It ends in material, where the control lets it fade out."),
                    RING: translate("It ends in material, where the control leaves a ring of full depth."),
                    NOT_KNOWN: translate(
                        "It ends in material. Whether the control leaves a ring of full depth there is not known: "
                        "try it on scrap."),
                }[PathTurnBase.control_profile(obj).thread_end]
        pulled, depth = PathTurnBase.control_profile(obj).pull_out(face.inside), (spec.major - spec.minor) / 2
        if depth > pulled + SAME:
            summary += translate(
                " Air run it first: it is {depth} deep, and the control is only known to pull the tool out by {pulled} "
                "before it goes back.").format(depth=_length(depth), pulled=_length(pulled))
        if spec.warning:
            summary += " " + spec.warning
        else:
            blanks = [name for name, _ in thread_limits.blanks(2 * face.radius, obj.Pitch.Value, face.inside)]
            if spec.limits is None and blanks:
                summary += (translate(" A bore for {threads}.") if face.inside
                            else translate(" A blank for {threads}.")).format(threads=", ".join(blanks))
        return summary

    def tooth(self, obj):
        """What the insert's shape says of the thread it can cut: (tooth height, full-profile pitch, the diameter
        its shoulders leave). The height is None for an outline with no shoulder; the pitch is 0 and the diameter
        None for an insert that is not full profile.

        A full-profile insert's shoulders top the crests: outside they leave the major diameter, in a bore the
        minor. They are the tooth's height from where its tip is cut to.
        """
        tool = getattr(getattr(obj, "ToolController", None), "Tool", None)
        face = self.selected_face(obj)
        if tool is None or face is None:
            return None, 0.0, None
        tip = getattr(tool, "TipRadius", 0.0)
        height = tooth_height(_edges(self._insert(obj, face.inside)), float(getattr(tip, "Value", tip)))
        full = getattr(tool, "FullProfilePitch", 0.0)
        full = float(getattr(full, "Value", full))
        if full <= 0 or height is None:
            return height, 0.0, None
        root = 2 * self._root(obj, face)
        return height, full, root - 2 * height if face.inside else root + 2 * height

    def _check_insert(self, obj, spec):
        """Refuse an insert that cannot cut this thread: a full profile for another pitch, or a tooth too short."""
        height, full, _ = self.tooth(obj)
        tool, depth = obj.ToolController.Tool, (spec.major - spec.minor) / 2
        if full > 0 and abs(full - spec.pitch) > 1e-4:
            raise RuntimeError(translate(
                "T{number}, {tool}, is a full-profile insert for a pitch of {full}. This thread's pitch is "
                "{pitch}: its shoulders would cut the crests wrong. Use the insert for this pitch, or a "
                "partial-profile one.").format(number=obj.ToolController.ToolNumber, tool=tool.Label,
                                               full=_length(full), pitch=_length(spec.pitch)))
        if not full and height is not None and depth > height + NEAR_ENOUGH:
            raise RuntimeError(translate(
                "T{number}, {tool}, has a tooth {height} tall, and this thread is {depth} deep: the insert's "
                "shoulders would cut the crests away. Use an insert for a coarser pitch.").format(
                    number=obj.ToolController.ToolNumber, tool=tool.Label, height=_length(height),
                    depth=_length(depth)))

    def _check_face(self, obj):
        """Refuse a thread with no face or no pitch, or with an insert that cannot cut it."""
        try:
            found = self.thread_length(obj)
        except ValueError as error:
            raise RuntimeError(str(error)) from error
        if found is None:
            raise RuntimeError(translate("Select the face to thread, on the Thread Face page."))
        if obj.Pitch.Value <= 0:
            raise RuntimeError(translate("Choose the thread's pitch."))
        try:
            spec = self.thread_spec(obj)
        except ValueError as error:
            raise RuntimeError(str(error)) from error
        if spec.warning:
            FreeCAD.Console.PrintWarning(f"{obj.Label}: {spec.warning}\n")
        self._check_insert(obj, spec)

    @staticmethod
    def _addThreadProperties(obj):
        if not hasattr(obj, "Pitch"):
            obj.addProperty(
                "App::PropertyLength", "Pitch", "Thread",
                FreeCAD.Qt.translate("PathTurn", "Thread pitch / lead"))
            obj.Pitch = PathTurnBase.millimetres(0)
        if not hasattr(obj, "SpringPasses"):
            obj.addProperty(
                "App::PropertyInteger", "SpringPasses", "Thread",
                FreeCAD.Qt.translate("PathTurn", "Full-depth spring passes"))
            obj.SpringPasses = 0
        if not hasattr(obj, "Passes"):
            obj.addProperty(
                "App::PropertyInteger", "Passes", "Thread",
                FreeCAD.Qt.translate("PathTurn", "Passes the control takes to full depth (G138)"))
            obj.Passes = 8
        if not hasattr(obj, "Starts"):
            obj.addProperty(
                "App::PropertyInteger", "Starts", "Thread",
                FreeCAD.Qt.translate("PathTurn", "Number of thread starts (G138)"))
            obj.Starts = 1
        if not hasattr(obj, "PlungeAngle"):
            obj.addProperty(
                "App::PropertyAngle", "PlungeAngle", "Thread",
                FreeCAD.Qt.translate("PathTurn", "Infeed angle of the control's passes (G138)"))
            obj.PlungeAngle = PathTurnBase.degrees(29.5)
        if not hasattr(obj, "RunIn"):
            obj.addProperty(
                "App::PropertyFloat", "RunIn", "Thread",
                FreeCAD.Qt.translate(
                    "PathTurn", "With a thread face: pitches of travel before the insert meets the part"))
            obj.RunIn = 3.0
        if not hasattr(obj, "RunOut"):
            obj.addProperty(
                "App::PropertyFloat", "RunOut", "Thread",
                FreeCAD.Qt.translate(
                    "PathTurn", "In a bore that goes through the part: pitches the thread runs past the back"))
            obj.RunOut = 1.0
        if not hasattr(obj, "ThreadStandard"):
            obj.addProperty(
                "App::PropertyEnumeration", "ThreadStandard", "Thread",
                FreeCAD.Qt.translate("PathTurn", "Thread standard"))
            obj.ThreadStandard = ["Custom", *thread_limits.STANDARDS]
        else:
            standards = ["Custom", *thread_limits.STANDARDS]
            if obj.getEnumerationsOfProperty("ThreadStandard") != standards:
                legacy = {"ISO Metric": "Metric", "Unified": "Imperial"}
                current = str(obj.ThreadStandard)
                obj.ThreadStandard = standards
                current = legacy.get(current, current)
                obj.ThreadStandard = current if current in standards else "Custom"

        for name, tip in (("ThreadSize", "Nominal size of the thread: a size's name, a diameter for a special "
                                         "thread, or empty for the size nearest the face"),
                          ("ThreadClass", "Class of the thread; empty for the standard's usual one")):
            if not hasattr(obj, name):
                obj.addProperty("App::PropertyString", name, "Thread", FreeCAD.Qt.translate("PathTurn", tip))
                setattr(obj, name, "")

    def setEditorModes(self, obj, features):
        super().setEditorModes(obj, features)
        # EndsInMaterial: an operation saved before the limits alone said where a thread ends still has it.
        for name in ("ThreadStandard", "ThreadSize", "ThreadClass", "MinDiameter", "MaxDiameter", "EndsInMaterial"):
            if hasattr(obj, name):
                obj.setEditorMode(name, 2)
        # Setup Sheet prototypes are write-only, so hasattr is False and values are never read.
        if hasattr(obj, "ThreadStandard"):
            obj.setEditorMode("Pitch", 0 if obj.ThreadStandard == "Custom" else 2)

    def opExecute(self, obj):
        obj.Path = Path.Path()  # a refused thread must leave nothing to post
        self._check_face(obj)
        super().opExecute(obj)

    def getProps(self, obj):
        job = PathUtils.findParentJob(obj)
        if job is None:
            raise ValueError(FreeCAD.Qt.translate("PathTurn", "Threading requires a parent CAM job."))
        return {
            "pitch": obj.Pitch.Value,
            "pass_offset": self._pass_depth(obj),
            "spring_passes": obj.SpringPasses,
            "clearance": job.SetupSheet.SafeHeightOffset.Value,
        }

    def bore_cut(self, obj, found=None):
        """How the tool gets to an internal thread and away again, and what lies past its end.

        It enters along Z from in front of the part, clear of the narrowest place on the way.
        """
        found = found or self.thread_length(obj)
        job = PathUtils.findParentJob(obj)
        stock, clearance = job.Stock.Shape.BoundBox, job.SetupSheet.SafeHeightOffset.Value
        start, limit = self.stroke(obj)[0], self.limits(obj)[1]
        pulled = PathTurnBase.control_profile(obj).pull_out(inside=True)
        lane = min(found.face.radius, narrowest(found.contour, limit)) - max(BORE_LANE, pulled)
        # In front of the stock by the clearance and by as far as the insert reaches toward the chuck from its tip:
        # on its way across to the bore it passes the face of the part.
        outline = helpers.getToolSegments(obj.ToolController.Tool.Shape)
        reach = max(0.0, -min(point.Z for segment in outline for point in (segment.start, segment.end)))
        z_safe, aside = max(stock.ZMax + clearance + reach, start), stock.XMax + clearance
        at = Point(lane, start)
        rapids = [Point(aside, z_safe), Point(lane, z_safe)]
        if z_safe - start < SAME:
            rapids.pop()
        past_back = 0.0 if found.leaves is None else max(0.0, found.leaves - limit)
        return BoreCut(tuple(rapids), at, tuple(reversed(rapids)), past_back, found.length.wall)

    def _bore_thread(self, obj, turnTool):
        """The passes of a thread in a bore, checked against the bore. LibLathe threads outsides only."""
        if obj.ToolController.Tool.ToolPost != "Front":
            raise RuntimeError(translate("An internal thread needs a tool in the Front tool post."))
        if PathTurnBase.control_profile(obj).internal_pull_out == AWAY_FROM_AXIS:
            raise RuntimeError(translate(
                "The job's machine pulls the tool out away from the axis at the end of a pass, which in a bore "
                "hits the part. It cannot cut internal threads."))
        found, pitch = self.thread_length(obj), obj.Pitch.Value
        face, root = found.face, self._root(obj, found.face)
        (start, end), limit = self.stroke(obj), self.limits(obj)[1]
        if end >= min(start, face.front) - SAME:
            raise RuntimeError(translate(
                "There is no room for a thread between the limits. The tool reaches {reach} toward the chuck from "
                "its tip, so the thread would end at Z {end}, in front of where it starts. Move Axial Min "
                "back.").format(reach=_length(end - limit), end=_length(end)))
        tool = turnTool.get_segmentgroup()
        depth = root - face.radius
        overrun = end_overrun(depth, obj.PlungeAngle.Value, PathTurnBase.control_profile(obj))
        cut = self.bore_cut(obj, found)
        lane = cut.at.x
        # The bore has to be there, as far in as the thread goes: bored by the operations before this one.
        across = [point.X for segment in tool.getSegments() for point in (segment.start, segment.end)]
        hole_for(obj, self.stock_before(obj).material, max(limit, found.face.back) + RUNOUT_MARGIN, start,
                 across=max(across) - min(across))

        # What the insert may cut: as far as it goes, which is to Axial Min.
        low = limit - RUNOUT_MARGIN
        if narrowest(found.contour, limit, start) < face.radius - ON:
            raise RuntimeError(translate(
                "The bore is narrower than the thread face between Axial Min and the start of the thread: the "
                "tool would hit it. Move Axial Min in front of where it narrows."))
        inward = [(cut.way_in[-1], cut.at), (cut.at, Point(root, start)), (Point(lane, end), cut.at)]
        feeds = [(Point(root, start), Point(root, end)), (Point(root, end), Point(root, end - overrun)),
                 (Point(root, end - overrun), Point(lane, end - overrun)), (Point(root, end), Point(lane, end))]
        feeds = [move for move in feeds if move[0] != move[1]]
        inward = [move for move in inward if move[0] != move[1]]
        check_near_wall(found.contour, tool, inward, translate(
            "The insert would hit the bore on its way in or out near {place} ({reason}). Check the run-in."))
        check_near_wall(threaded_bore(found.contour, root + RUNOUT_MARGIN, low, start), tool, feeds, translate(
            "The insert would hit the bore at the end of the thread, near {place} ({reason}). End the thread "
            "farther from what is behind it, or past the back of the part."))
        ensure_smallest_bore(obj.ToolController)
        check_far_side(found.contour, tool, inward + feeds, 0.0, smallest_bore(obj.ToolController))
        warn_unchecked_bar(obj, obj.ToolController)

        count = max(1, obj.Passes)
        radii = [face.radius + depth * (index + 1) / count for index in range(count)]
        commands = [("G0", {"X": point.x, "Z": point.z}) for point in (*cut.way_in, cut.at)]
        for radius in [*radii, *[root] * obj.SpringPasses]:
            commands += [("G0", {"X": radius, "Z": start}), ("G1", {"X": radius, "Z": end, "K": pitch}),
                         ("G0", {"X": lane, "Z": end}), ("G0", {"X": lane, "Z": start})]
        commands += [("G0", {"X": point.x, "Z": point.z}) for point in cut.way_out]
        self.commandlist.append(Path.Command("G40"))
        self.commandlist.append(Path.Command("G18"))
        self.commandlist.extend(Path.Command(name, parameters) for name, parameters in commands)

    def op_generate_gcode(self, obj, turnTool):
        if self.is_bore(obj):
            self._bore_thread(obj, turnTool)
            return
        try:
            from liblathe.op.thread import ThreadOP
        except ModuleNotFoundError as error:
            if error.name != "liblathe.op.thread":
                raise
            raise RuntimeError(FreeCAD.Qt.translate(
                "PathTurn", "Turn Thread requires a LibLathe build containing ThreadOP. "
                "Install it into FreeCAD's Python environment, then restart FreeCAD.")) from error

        found = self.thread_length(obj)
        begin, end = self.stroke(obj)
        self._check_way(obj, found, begin, end)
        operation = _run_out_thread(ThreadOP)()
        operation.setParams(self.getProps(obj))
        limits = helpers.getContainment(obj)
        limits.ZMin, limits.ZMax = end, begin  # the tip's stroke, not the tool's limits
        operation.add_containment(limits)
        operation.add_stock(helpers.getStock(obj))
        operation.addPartSegments(self.part_outline)
        operation.add_tool(turnTool)
        commands = self._passes(obj, operation, turnTool, found.face)
        if not operation.tool_paths:
            raise RuntimeError(FreeCAD.Qt.translate(
                "PathTurn", "No threading passes were generated. Check pitch, radial infeed and containment."))
        self.commandlist.append(Path.Command("G40"))
        # TODO: Emit G33 directly once FreeCAD's path display and simulation support it.
        # Until then synchronized passes are stored as G1 with a K lead so they display
        # as feeds;
        self.commandlist.extend(
            Path.Command("G1" if command.get_movement() == "G33" else command.get_movement(),
                         command.getParams())
            for command in commands)

    def _passes(self, obj, operation, turnTool, face):
        """The passes of an outside thread, with the whole insert swept along the deepest one.

        The insert cuts its own way out wherever it stops, so what it may cut reaches from its tip's end to as
        far as the tool goes: Axial Min. Everything else of the part it must clear, also while it pulls out.
        """
        from liblathe.base.point import Point

        limits, tool = operation.containment, turnTool.get_segmentgroup()
        root, z_end = limits.XMin, limits.ZMin
        depth = abs(face.radius - self._root(obj, face))
        overrun = end_overrun(depth, obj.PlungeAngle.Value, PathTurnBase.control_profile(obj))
        operation.run_out = z_end - self.limits(obj)[1] + RUNOUT_MARGIN
        try:
            commands = operation.getGCode()
            if overrun > 0:
                end = Point(root, z_end - overrun)
                lane = operation._local_clearance(tool.boundbox())
                operation._threaded_part().validateToolSweeps(
                    tool, [(Point(root, z_end), end), (end, Point(lane, end.Z))])
        except RuntimeError as error:
            if "collides" not in str(error) and "Tool sweep" not in str(error):
                raise
            reason = str(error).split(": ")[-1]
            raise RuntimeError(FreeCAD.Qt.translate(
                "PathTurn", "The insert would hit the part along the thread or on its way in or out ({reason}). "
                            "Check the run-in, and move Axial Min or Axial Max clear of what it "
                            "hits.").format(reason=reason)) from error
        return commands

def _run_out_thread(base):
    """LibLathe's thread operation, with the insert free to cut `run_out` mm past the end of its tip's stroke."""

    class RunOutThread(base):
        run_out = 0.0

        def _threaded_part(self):
            limits = self.containment
            z_end = limits.ZMin
            limits.ZMin = z_end - self.run_out
            try:
                return super()._threaded_part()
            finally:
                limits.ZMin = z_end

    return RunOutThread


def SetupProperties():
    return ["Pitch", "SpringPasses", "Passes", "Starts", "PlungeAngle", "RunIn", "RunOut"]


def Create(name, obj=None, parentJob=None):
    if obj is None:
        obj = FreeCAD.ActiveDocument.addObject("Path::FeaturePython", name)
    obj.Proxy = ObjectTurnThread(obj, name, parentJob)
    return obj
