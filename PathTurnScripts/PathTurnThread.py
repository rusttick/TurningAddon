"""Straight single-start external threading with spindle-synchronized G33."""

import json
import math
from pathlib import Path as FilePath

import FreeCAD
import Path
import PathScripts.PathUtils as PathUtils

from . import PathTurnBase
from . import PathTurnAddonHelpers as helpers
from protolathe.machine import SLX
from protolathe.threads import end_overrun, flank_reach

RUNOUT_MARGIN = 0.02  # mm: LibLathe keeps single precision and reads contact as a collision


_THREAD_DATA_PATH = FilePath(__file__).parent.parent / "Data" / "thread_dimensions.json"
with _THREAD_DATA_PATH.open(encoding="utf-8") as _stream:
    _THREAD_DIMENSIONS = json.load(_stream)


class ThreadData:
    """Lookups for the bundled external thread dimensions."""

    @staticmethod
    def _standard(standard):
        try:
            return _THREAD_DIMENSIONS["standards"][standard]
        except KeyError as error:
            raise ValueError(f"Unknown thread standard: {standard}") from error

    @staticmethod
    def standards():
        return tuple(_THREAD_DIMENSIONS["standards"])

    @staticmethod
    def sizes(standard):
        return tuple(ThreadData._standard(standard)["sizes"])

    @staticmethod
    def pitches(standard, size):
        """Return {designation: pitch record} for a nominal size, e.g. M10."""
        try:
            return ThreadData._standard(standard)["sizes"][size]["pitches"]
        except KeyError as error:
            raise ValueError(f"Unknown thread size {size!r} for {standard!r}") from error

    @staticmethod
    def size_of(standard, name):
        for size, record in ThreadData._standard(standard)["sizes"].items():
            if name in record["pitches"]:
                return size
        raise ValueError(f"Unknown thread {name!r} for {standard!r}")

    @staticmethod
    def fits(standard, name):
        """Return the fit classes available for a thread designation, e.g. M10 x 1.25."""
        return tuple(ThreadData.pitches(standard, ThreadData.size_of(standard, name))[name]["fits"])

    @staticmethod
    def fit_name(standard, fit):
        return FreeCAD.Qt.translate("PathTurn", ThreadData._standard(standard)["fits"].get(fit, fit))

    @staticmethod
    def default_fit(standard):
        return ThreadData._standard(standard)["default_fit"]

    @staticmethod
    def midpoint_targets(standard, fit, name):
        """Return pitch and tolerance-band midpoint diameters in millimetres."""
        record = ThreadData.pitches(standard, ThreadData.size_of(standard, name))[name]
        try:
            ranges = record["fits"][fit]
        except KeyError as error:
            raise ValueError(f"Fit {fit!r} is not available for {name!r}") from error
        return {
            "pitch_mm": record["pitch_mm"],
            "major_diameter_mm": sum(ranges["major_mm"]) / 2,
            "pitch_diameter_mm": sum(ranges["pitch_diameter_mm"]) / 2,
            "minor_diameter_mm": sum(ranges["minor_mm"]) / 2,
        }


class ObjectTurnThread(PathTurnBase.ObjectOp):
    supports_css = False
    pass_offset_label = FreeCAD.Qt.translate("TurnPath", "Radial Pass Offset")
    stock_guide_skip_feeds = True

    def initOperation(self, obj):
        had_pass_offset = hasattr(obj, "PassOffset")
        super().initOperation(obj)
        if not had_pass_offset:
            obj.PassOffset = PathTurnBase.millimetres(0.1)
        self._addThreadProperties(obj)
        self.setEditorModes(obj, self.opFeatures(obj))

    def opOnDocumentRestored(self, obj):
        super().opOnDocumentRestored(obj)
        self._addThreadProperties(obj)
        self.setEditorModes(obj, self.opFeatures(obj))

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
                FreeCAD.Qt.translate("PathTurn", "Passes the control takes to full depth (G137)"))
            obj.Passes = 8
        if not hasattr(obj, "Starts"):
            obj.addProperty(
                "App::PropertyInteger", "Starts", "Thread",
                FreeCAD.Qt.translate("PathTurn", "Number of thread starts (G137)"))
            obj.Starts = 1
        if not hasattr(obj, "PlungeAngle"):
            obj.addProperty(
                "App::PropertyAngle", "PlungeAngle", "Thread",
                FreeCAD.Qt.translate("PathTurn", "Infeed angle of the control's passes (G137)"))
            obj.PlungeAngle = PathTurnBase.degrees(29.5)
        if not hasattr(obj, "EndsInMaterial"):
            obj.addProperty(
                "App::PropertyBool", "EndsInMaterial", "Thread",
                FreeCAD.Qt.translate(
                    "PathTurn", "The thread stops in solid material, with no relief at its end: the "
                                "insert pulls straight out and the thread runs out (G137)"))
            obj.EndsInMaterial = False
        if not hasattr(obj, "ThreadStandard"):
            obj.addProperty(
                "App::PropertyEnumeration", "ThreadStandard", "Thread",
                FreeCAD.Qt.translate("PathTurn", "Thread standard"))
            obj.ThreadStandard = ["Custom", *ThreadData.standards()]
        else:
            standards = ["Custom", *ThreadData.standards()]
            if obj.getEnumerationsOfProperty("ThreadStandard") != standards:
                legacy = {"ISO Metric": "Metric", "Unified": "Imperial"}
                current = str(obj.ThreadStandard)
                obj.ThreadStandard = standards
                current = legacy.get(current, current)
                obj.ThreadStandard = current if current in standards else "Custom"
        if not hasattr(obj, "ThreadSize"):
            obj.addProperty(
                "App::PropertyString", "ThreadSize", "Thread",
                FreeCAD.Qt.translate("PathTurn", "Standard thread size"))
            obj.ThreadSize = ""
        if not hasattr(obj, "ThreadClass"):
            obj.addProperty(
                "App::PropertyString", "ThreadClass", "Thread",
                FreeCAD.Qt.translate("PathTurn", "Thread tolerance class"))
            obj.ThreadClass = ""

    def setEditorModes(self, obj, features):
        super().setEditorModes(obj, features)
        for name in ("ThreadStandard", "ThreadSize", "ThreadClass"):
            if hasattr(obj, name):
                obj.setEditorMode(name, 2)
        # Setup Sheet prototypes are write-only, so hasattr is False and values are never read.
        if hasattr(obj, "ThreadStandard"):
            is_custom = obj.ThreadStandard == "Custom"
            obj.setEditorMode("Pitch", 0 if is_custom else 2)
            for name in ("MinDiameter", "MaxDiameter"):
                if hasattr(obj, name):
                    obj.setEditorMode(name, 0 if is_custom else 2)

    def setThreadPreset(self, obj, standard, thread_class=None, name=None):
        if standard == "Custom":
            obj.ThreadStandard = "Custom"
            obj.ThreadSize = ""
            obj.ThreadClass = ""
            self.setEditorModes(obj, self.opFeatures(obj))
            return None

        expressions = dict(obj.ExpressionEngine)
        constrained = [property_name for property_name in ("Pitch", "MinDiameter", "MaxDiameter")
                       if property_name in expressions]
        if constrained:
            raise ValueError(
                "Clear expressions on {} before selecting a standard thread size.".format(
                    ", ".join(constrained)))

        targets = ThreadData.midpoint_targets(standard, thread_class, name)
        obj.ThreadStandard = standard
        obj.ThreadClass = thread_class
        obj.ThreadSize = name
        obj.Pitch = targets["pitch_mm"]
        obj.MinDiameter = targets["minor_diameter_mm"]
        obj.MaxDiameter = targets["major_diameter_mm"]
        self.setEditorModes(obj, self.opFeatures(obj))
        return targets

    def getProps(self, obj):
        job = PathUtils.findParentJob(obj)
        if job is None:
            raise ValueError(FreeCAD.Qt.translate("PathTurn", "Threading requires a parent CAM job."))
        return {
            "pitch": obj.Pitch.Value,
            "pass_offset": obj.PassOffset.Value,
            "spring_passes": obj.SpringPasses,
            "clearance": job.SetupSheet.SafeHeightOffset.Value,
        }

    def op_generate_gcode(self, obj, turnTool):
        try:
            from liblathe.op.thread import ThreadOP
        except ModuleNotFoundError as error:
            if error.name != "liblathe.op.thread":
                raise
            raise RuntimeError(FreeCAD.Qt.translate(
                "PathTurn", "Turn Thread requires a LibLathe build containing ThreadOP. "
                "Install it into FreeCAD's Python environment, then restart FreeCAD.")) from error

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
        edges = []
        for segment in tool.getSegments():
            if segment.bulge:  # an arc counts as its lowest and farthest point at once
                box = segment.Boundbox()
                edges.append((box.XMin, box.ZMin, box.XMin, box.ZMin))
            else:
                edges.append((segment.start.X, segment.start.Z, segment.end.X, segment.end.Z))
        overrun = end_overrun(depth, obj.PlungeAngle.Value, SLX)
        operation.run_out = overrun + flank_reach(edges, depth) + RUNOUT_MARGIN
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
    return ["Pitch", "PassOffset", "SpringPasses", "Passes", "Starts", "PlungeAngle", "EndsInMaterial"]


def Create(name, obj=None, parentJob=None):
    if obj is None:
        obj = FreeCAD.ActiveDocument.addObject("Path::FeaturePython", name)
    obj.Proxy = ObjectTurnThread(obj, name, parentJob)
    return obj
