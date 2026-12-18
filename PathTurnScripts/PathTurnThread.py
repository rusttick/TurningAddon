"""Straight threading with spindle-synchronized G33, on a selected face of the model.

An outside face is the thread's major diameter and the insert cuts inward from it; a bore is the
minor diameter and the insert cuts outward.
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
from protolathe.bore import bored_length, bored_stroke, narrowest, threaded_bore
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
    stroke,
    threaded_length,
)

RUNOUT_MARGIN = 0.02  # mm: LibLathe keeps single precision and reads contact as a collision
SHOULDER_ROOM = 0.1  # mm: added to the room a thread with no relief keeps from a shoulder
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
            thread_face(base.Shape, sub)
        except ValueError as error:
            FreeCAD.Console.PrintWarning(f"{obj.Label}: {error}\n")
            return True
        return False

    @staticmethod
    def _picked(obj):
        """The selected faces as (model object, face name)."""
        return [(base, name) for base, names in (getattr(obj, "Base", None) or ()) for name in names or ("",)]

    def selected_face(self, obj):
        """The one selected face, or None."""
        picked = self._picked(obj)
        if len(picked) != 1:
            return None
        try:
            return thread_face(picked[0][0].Shape, picked[0][1])
        except ValueError:
            return None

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
        """True when the selected face is a bore whose thread runs out of the back of the part."""
        try:
            found = self.thread_length(obj)
        except ValueError:  # the operation says what is wrong when it runs
            return False
        return found is not None and found.leaves is not None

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
        """The selected face and what the model does around it, or None with no face selected.

        Raises ValueError when the face cannot be threaded.
        """
        picked = self._picked(obj)
        if not picked:
            return None
        if len(picked) > 1:
            raise ValueError(translate("A thread is cut on one face. Remove the others from Thread Face."))
        base, name = picked[0]
        face = thread_face(base.Shape, name)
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
        """Start and final depth for the selected face, or None with no face or no pitch yet."""
        if not hasattr(obj, "RunIn") or obj.Pitch.Value <= 0 or obj.MinDiameter.Value <= 0:
            return None
        found = self.thread_length(obj)
        if found is None:
            return None
        run_in, room = obj.RunIn * obj.Pitch.Value, self._room(obj, found)
        if found.face.inside:
            return bored_stroke(found.length, found.leaves, run_in, obj.RunOut * obj.Pitch.Value, room)
        return stroke(found.length, run_in, room)

    def _room(self, obj, found):
        """How far the end of the stroke must stay from the wall behind the thread, for the insert to clear it."""
        if found.length.wall is None or getattr(obj, "ToolController", None) is None:
            return 0.0
        return self.room_from(obj, found.face, found.length.wall_top)

    def room_from(self, obj, face, top):
        """How far the end of the stroke must stay from something behind it that stands as far out as `top`.

        What the control may add to the stroke, and the insert's flank where it is as wide as it gets under `top`.
        Only the insert's outline is known: its holder is not.
        """
        root = self._root(obj, face)
        insert = self._insert(obj, face.inside)
        return (end_overrun(abs(face.radius - root), obj.PlungeAngle.Value, PathTurnBase.control_profile(obj))
                + flank_reach(_edges(insert), abs(top - root)) + SHOULDER_ROOM)

    def _check_stock(self, obj):
        """Refuse an outside thread whose insert would meet stock that still stands above the thread face.

        The model says where the part's own shoulders are, and the checks against it keep the insert off them.
        The bar may stand where the part has none: over a relief that was not cut, or behind a stretch that was
        turned down so far and no farther.
        """
        found = self.thread_length(obj)
        face, end = found.face, obj.FinalDepth.Value
        back = end - self.room_from(obj, face, math.inf)
        if found.length.wall is not None:
            # From the part's own shoulder on, the checks against the model hold; and what roughing left on it is
            # the shoulder's, not a wall in front of it.
            back = max(back, found.length.wall + STANDS)
        if back >= face.front:
            return
        stands = self.stock_before(obj).material.rises(face.radius + STANDS, face.front, back)
        if stands is None:
            return
        at, top = stands
        if at > end + NEAR_ENOUGH:
            raise RuntimeError(translate(
                "The stock still stands {over} above the thread face at Z {at}, where the thread is cut. Turn it "
                "down to the face first, with operations before this one in the job.").format(
                    over=_length(top - face.radius), at=_length(at)))
        needed = self.room_from(obj, face, top)
        if end - at < needed - NEAR_ENOUGH:
            raise RuntimeError(translate(
                "The stock still stands {over} above the thread face at Z {at}, {have} behind the end of the "
                "thread. The insert needs {needed}; its holder is not checked. Turn the stock down farther first, "
                "or end the thread farther forward.").format(
                    over=_length(top - face.radius), at=_length(at), have=_length(end - at), needed=_length(needed)))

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
        """What the selected face gives, in a line for the task panel; empty with no face selected."""
        try:
            found = self.thread_length(obj)
        except ValueError as error:
            return str(error)
        if found is None:
            return ""
        face, length = found.face, found.length
        diameter = _length(2 * face.radius)
        what = translate("Bore") if face.inside else translate("Diameter")
        if obj.Pitch.Value <= 0:  # what lies behind depends on the thread's depth
            return translate("{what} {diameter}, Z {front} to Z {back}").format(
                what=what, diameter=diameter, front=_length(length.front), back=_length(length.back))
        if found.leaves is not None and obj.FinalDepth.Value < found.leaves:
            behind = translate("through the part")
        elif length.relief is not None:
            behind = translate("a relief behind it")
        elif length.wall is not None:
            behind = (translate("a floor or step behind it, no relief") if face.inside
                      else translate("a shoulder behind it, no relief"))
        else:
            behind = translate("no relief behind it")
        summary = translate("{what} {diameter}, Z {front} to Z {back}, {behind}").format(
            what=what, diameter=diameter, front=_length(length.front), back=_length(length.back), behind=behind)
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
        if obj.EndsInMaterial and not (found.leaves is not None and obj.FinalDepth.Value < found.leaves):
            summary += " " + {
                FADES: translate("It ends in material, where the control lets it fade out."),
                RING: translate("It ends in material, where the control leaves a ring of full depth."),
                NOT_KNOWN: translate(
                    "It ends in material. Whether the control leaves a ring of full depth there is not known: try "
                    "it on scrap."),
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

    def _check_face(self, obj):
        """Refuse a thread with no face, no pitch, or a face with nowhere for the thread to end."""
        try:
            found = self.thread_length(obj)
        except ValueError as error:
            raise RuntimeError(str(error)) from error
        if found is None:
            raise RuntimeError(translate("Select the face to thread, on the Thread Face page."))
        length = found.length
        if obj.Pitch.Value <= 0:
            raise RuntimeError(translate("Choose the thread's pitch."))
        try:
            spec = self.thread_spec(obj)
        except ValueError as error:
            raise RuntimeError(str(error)) from error
        if spec.warning:
            FreeCAD.Console.PrintWarning(f"{obj.Label}: {spec.warning}\n")
        if obj.EndsInMaterial or found.leaves is not None:
            return
        if length.relief is None:
            raise RuntimeError(translate(
                "The thread face has no relief behind it deeper than the thread, which is cut to a {which} "
                "diameter of {cut}. Model one, or turn on Ends In Material to let the thread run out.").format(
                    which=translate("major") if spec.inside else translate("minor"),
                    cut=_length(spec.major if spec.inside else spec.minor)))
        room = self._room(obj, found)
        if length.wall is not None and length.wall + room > length.relief[0]:
            raise RuntimeError(translate(
                "The relief behind the thread face is too narrow: the insert needs {room} from the shoulder "
                "and the relief starts {have} from it. Widen the relief, or turn on Ends In Material to stop "
                "the thread short of it.").format(room=_length(room), have=_length(length.relief[0] - length.wall)))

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
        if not hasattr(obj, "EndsInMaterial"):
            obj.addProperty(
                "App::PropertyBool", "EndsInMaterial", "Thread",
                FreeCAD.Qt.translate(
                    "PathTurn", "The thread stops in solid material, with no relief at its end: the "
                                "insert pulls straight out and the thread runs out (G138)"))
            obj.EndsInMaterial = False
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
        for name in ("ThreadStandard", "ThreadSize", "ThreadClass", "MinDiameter", "MaxDiameter"):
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
        start, end = obj.StartDepth.Value, obj.FinalDepth.Value
        pulled = PathTurnBase.control_profile(obj).pull_out(inside=True)
        lane = min(found.face.radius, narrowest(found.contour, end)) - max(BORE_LANE, pulled)
        # In front of the stock by the clearance and by as far as the insert reaches toward the chuck from its tip:
        # on its way across to the bore it passes the face of the part.
        outline = helpers.getToolSegments(obj.ToolController.Tool.Shape)
        reach = max(0.0, -min(point.Z for segment in outline for point in (segment.start, segment.end)))
        z_safe, aside = max(stock.ZMax + clearance + reach, start), stock.XMax + clearance
        at = Point(lane, start)
        rapids = [Point(aside, z_safe), Point(lane, z_safe)]
        if z_safe - start < SAME:
            rapids.pop()
        past_back = 0.0 if found.leaves is None else max(0.0, found.leaves - end)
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
        start, end = obj.StartDepth.Value, obj.FinalDepth.Value
        tool = turnTool.get_segmentgroup()
        depth = root - face.radius
        overrun = end_overrun(depth, obj.PlungeAngle.Value, PathTurnBase.control_profile(obj))
        cut = self.bore_cut(obj, found)
        lane = cut.at.x
        # The bore has to be there, as far in as the thread goes: bored by the operations before this one.
        across = [point.X for segment in tool.getSegments() for point in (segment.start, segment.end)]
        hole_for(obj, self.stock_before(obj).material, max(end, found.face.back) + RUNOUT_MARGIN, start,
                 across=max(across) - min(across))

        # What the insert may cut: to the end of the stroke, or with no relief as far as its flank runs out.
        low = end
        if obj.EndsInMaterial and cut.past_back <= 0:
            low -= overrun + flank_reach(_edges(mirrored_outline(tool)), depth) + RUNOUT_MARGIN
        if narrowest(found.contour, low, start) < face.radius - ON:
            raise RuntimeError(translate(
                "The bore is narrower than the thread face before the thread has ended. Check the start and "
                "final depth."))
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

        self._check_stock(obj)
        ends_in_material = bool(getattr(obj, "EndsInMaterial", False))
        operation = _run_out_thread(ThreadOP)() if ends_in_material else ThreadOP()
        operation.setParams(self.getProps(obj))
        operation.add_containment(helpers.getContainment(obj))
        operation.add_stock(helpers.getStock(obj))
        operation.addPartSegments(self.part_outline)
        operation.add_tool(turnTool)
        if ends_in_material:
            commands = self._run_out(obj, operation, turnTool)
        else:
            commands = operation.getGCode()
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


    def _run_out(self, obj, operation, turnTool):
        """The passes of a thread that stops in solid material, checked for what the insert meets there.

        The insert cuts its own way out, so the material it may cut reaches past the end of the
        stroke: by what the control may add to the stroke, and by the flank's reach at the surface.
        Nothing may stand above the thread's surface along that stretch, and the insert must
        clear whatever lies beyond it.
        """
        from liblathe.base.point import Point

        def length(value):
            return FreeCAD.Units.Quantity(value, FreeCAD.Units.Length).UserString

        limits, part, tool = operation.containment, operation.partSegmentGroup, turnTool.get_segmentgroup()
        root, z_end = limits.XMin, limits.ZMin
        if not part.isInside(Point(root, z_end)):
            raise RuntimeError(FreeCAD.Qt.translate(
                "PathTurn", "The thread's final depth is not on the part. Without a relief the thread "
                            "must end in material."))
        inside, outside = root, part.boundbox().XMax + 1.0
        for _ in range(40):  # the part's surface where the thread ends
            middle = (inside + outside) / 2
            inside, outside = (middle, outside) if part.isInside(Point(middle, z_end)) else (inside, middle)
        surface = outside
        depth = surface - root
        overrun = end_overrun(depth, obj.PlungeAngle.Value, PathTurnBase.control_profile(obj))
        operation.run_out = overrun + flank_reach(_edges(tool), depth) + RUNOUT_MARGIN
        steps = math.ceil(operation.run_out / RUNOUT_MARGIN)
        for step in range(steps + 1):
            gap = operation.run_out * step / steps
            if part.isInside(Point(surface + RUNOUT_MARGIN, z_end - gap)):
                raise RuntimeError(FreeCAD.Qt.translate(
                    "PathTurn", "The thread ends {gap} from a shoulder. The insert needs {needed} of plain "
                                "diameter to run out in. End the thread farther from the shoulder.").format(
                        gap=length(gap), needed=length(operation.run_out)))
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
                "PathTurn", "The insert would hit the part at the end of the thread or on its way in or "
                            "out ({reason}). Check the run-in, and end the thread farther from the "
                            "shoulder.").format(reason=reason)) from error
        return commands


def _run_out_thread(base):
    """LibLathe's thread operation for a thread with no relief: `run_out` mm past its end may be cut."""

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
    return ["Pitch", "SpringPasses", "Passes", "Starts", "PlungeAngle", "RunIn", "RunOut", "EndsInMaterial"]


def Create(name, obj=None, parentJob=None):
    if obj is None:
        obj = FreeCAD.ActiveDocument.addObject("Path::FeaturePython", name)
    obj.Proxy = ObjectTurnThread(obj, name, parentJob)
    return obj
