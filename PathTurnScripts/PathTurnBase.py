# -*- coding: utf-8 -*-

# Copyright (c) 2019 Daniel Wood <s.d.wood.82@gmail.com>
# SPDX-License-Identifier: LGPL-2.0-or-later
# See LICENSE for terms. This software is provided WITHOUT ANY WARRANTY.

import math

import FreeCAD
import Path
import Path.Log as PathLog
import Path.Op.Base as PathOp
import PathScripts.PathUtils as PathUtils
import PathTurnScripts.PathTurnAddonHelpers as PathTurnHelpers
from PathTurnScripts import PathTurnChain

from PySide import QtCore

from liblathe.op.base import Direction, MachiningMode
from liblathe.tool.tool import Tool, ToolSide

__title__ = "Path Turn Base Operation"
__author__ = "dubstar-04 (Daniel Wood)"
__url__ = "http://www.freecadweb.org"
__doc__ = "Base class implementation for turning operations."


# Qt translation handling
def translate(context, text, disambig=None):
    return QtCore.QCoreApplication.translate(context, text, disambig)


LOGLEVEL = False

if LOGLEVEL:
    PathLog.setLevel(PathLog.Level.DEBUG, PathLog.thisModule())
    PathLog.trackModule(PathLog.thisModule())
else:
    PathLog.setLevel(PathLog.Level.INFO, PathLog.thisModule())


NO_RETRACT = "None"
PARTIAL_RETRACT = "Partial Retract"
FULL_RETRACT = "Full Retract"
RETRACTION_MODES = [NO_RETRACT, PARTIAL_RETRACT, FULL_RETRACT]
SPINDLE_MODE_RPM = "RPM"
SPINDLE_MODE_CSS = "CSS"
SPINDLE_MODE_PROPERTY = "TurnSpindleMode"
SURFACE_SPEED_PROPERTY = "TurnSurfaceSpeed"
SURFACE_SPEED_UNIT_PROPERTY = "TurnSurfaceSpeedUnit"
FEED_MODE_PROPERTY = "TurnFeedMode"
FEED_PER_MINUTE = "Per minute"
FEED_PER_REV = "Per revolution"
FEED_PER_REV_PROPERTY = "TurnFeedPerRev"
MAX_SPINDLE_SPEED_PROPERTY = "TurnMaxSpindleSpeed"


PathTurnChain.watch()


def millimetres(value):
    """A length default. FreeCAD's Setup Sheet keeps what an operation assigns to a new property
    and shows it as a quantity, so a length or angle must be given as one, not as a bare number."""
    return FreeCAD.Units.Quantity(value, FreeCAD.Units.Length)


def degrees(value):
    """An angle default; see millimetres()."""
    return FreeCAD.Units.Quantity(value, FreeCAD.Units.Angle)


def job_machine(obj):
    """Return the machine configured on the operation's Job, or None."""
    job = PathUtils.findParentJob(obj)
    get_machine = getattr(getattr(job, "Proxy", None), "getMachine", None)
    return get_machine() if get_machine else None


def control_profile(obj):
    """The control as the Job's machine definition describes it; with no machine, as the fork knows it."""
    from protolathe.machine import Machine

    return Machine(**Machine.settings_in(getattr(job_machine(obj), "postprocessor_properties", None) or {}))


def machine_outputs_imperial(machine):
    """Return True if the machine's new-style post output units are imperial (G20)."""
    units = getattr(getattr(machine, "output", None), "units", None)
    return getattr(units, "value", units) == "imperial"


def configured_machine_max_rpm(obj, machine=None):
    """Return the sole configured rotary toolhead's max RPM, or zero if unavailable."""
    if machine is None:
        machine = job_machine(obj)
    if machine is None:
        return 0

    rotary_toolheads = [
        toolhead for toolhead in getattr(machine, "toolheads", ())
        if getattr(getattr(toolhead, "toolhead_type", None), "value",
                   getattr(toolhead, "toolhead_type", None)) == "rotary"
    ]
    if len(rotary_toolheads) != 1:
        return 0

    max_rpm = float(rotary_toolheads[0].max_rpm or 0)
    return math.floor(max_rpm) if math.isfinite(max_rpm) and max_rpm > 0 else 0


def ensure_turning_spindle_properties(controller, obj):
    """Add persistent Addon spindle settings to a Tool Controller."""
    if controller is None:
        return

    if not hasattr(controller, SPINDLE_MODE_PROPERTY):
        controller.addProperty(
            "App::PropertyEnumeration", SPINDLE_MODE_PROPERTY, "Turning",
            translate("PathTurn", "Spindle speed control mode"))
        setattr(controller, SPINDLE_MODE_PROPERTY, [SPINDLE_MODE_RPM, SPINDLE_MODE_CSS])
        setattr(controller, SPINDLE_MODE_PROPERTY, SPINDLE_MODE_RPM)

    if not hasattr(controller, SURFACE_SPEED_PROPERTY):
        controller.addProperty(
            "App::PropertyFloat", SURFACE_SPEED_PROPERTY, "Turning",
            translate("PathTurn", "Constant surface speed in metres per minute"))
        setattr(controller, SURFACE_SPEED_PROPERTY, 0.0)

    if not hasattr(controller, SURFACE_SPEED_UNIT_PROPERTY):
        from PathTurnScripts.PathTurnSpindle import FEET_PER_MINUTE, METRES_PER_MINUTE, SURFACE_SPEED_UNITS

        controller.addProperty(
            "App::PropertyEnumeration", SURFACE_SPEED_UNIT_PROPERTY, "Turning",
            translate("PathTurn", "Unit the surface speed is shown and entered in; it is stored in m/min"))
        setattr(controller, SURFACE_SPEED_UNIT_PROPERTY, list(SURFACE_SPEED_UNITS))
        imperial = machine_outputs_imperial(job_machine(obj))
        setattr(controller, SURFACE_SPEED_UNIT_PROPERTY, FEET_PER_MINUTE if imperial else METRES_PER_MINUTE)

    if not hasattr(controller, FEED_MODE_PROPERTY):
        controller.addProperty(
            "App::PropertyEnumeration", FEED_MODE_PROPERTY, "Turning",
            translate("PathTurn", "Feed per minute, from the Tool Controller's feed, or per revolution"))
        setattr(controller, FEED_MODE_PROPERTY, [FEED_PER_MINUTE, FEED_PER_REV])
        setattr(controller, FEED_MODE_PROPERTY, FEED_PER_MINUTE)

    if not hasattr(controller, FEED_PER_REV_PROPERTY):
        controller.addProperty(
            "App::PropertyLength", FEED_PER_REV_PROPERTY, "Turning",
            translate("PathTurn", "Feed per revolution"))
        setattr(controller, FEED_PER_REV_PROPERTY, millimetres(0.0))

    if not hasattr(controller, MAX_SPINDLE_SPEED_PROPERTY):
        controller.addProperty(
            "App::PropertyInteger", MAX_SPINDLE_SPEED_PROPERTY, "Turning",
            translate("PathTurn", "Maximum spindle speed in RPM"))
        setattr(controller, MAX_SPINDLE_SPEED_PROPERTY, configured_machine_max_rpm(obj))
    elif getattr(controller, MAX_SPINDLE_SPEED_PROPERTY) <= 0:
        machine_max_rpm = configured_machine_max_rpm(obj)
        if machine_max_rpm > 0:
            setattr(controller, MAX_SPINDLE_SPEED_PROPERTY, machine_max_rpm)


def peck_parameters(obj, peck_depth):
    """Return LibLathe peck parameters for the operation's RetractionMode."""
    from liblathe.op.base import RetractMode

    mode = str(obj.RetractionMode)
    return {
        "peck_depth": peck_depth if mode != NO_RETRACT else 0.0,
        "retract_mode": (RetractMode.PARTIAL_RETRACT if mode == PARTIAL_RETRACT
                         else RetractMode.FULL_RETRACT),
    }


class ObjectOp(PathOp.ObjectOp):
    '''Base class for proxy objects of all turning operations.'''

    tool_needed = translate("PathTurn", "a turning tool")  # said when the job has none that suits
    supports_css = True
    uses_pass_offset = True
    uses_finish_passes = False
    uses_stock_to_leave = False
    uses_allow_grooving = False
    pass_offset_label = translate("TurnPath", "Pass Offset")
    supports_internal_mode = False
    supports_direction_control = True
    direction_tooltip = translate("TurnPath", "Cutting direction")
    limited_by_stock = False  # MaxDiameter is a limit that starts as the stock's diameter, not a size of its own

    def opFeatures(self, obj):
        '''opFeatures(obj) ... returns the OR'ed list of features used and supported by the operation.'''
        return PathOp.FeatureDiameters | PathOp.FeatureTool | PathOp.FeatureDepths | PathOp.FeatureCoolant

    @classmethod
    def optional_parameters(cls):
        """Return (property name, used by this operation) for the shared optional parameters."""
        return (("PassOffset", cls.uses_pass_offset),
                ("FinishPasses", cls.uses_finish_passes),
                ("StockToLeave", cls.uses_stock_to_leave),
                ("AllowGrooving", cls.uses_allow_grooving))

    def initOperation(self, obj):
        '''initOperation(obj)'''

        if self.uses_pass_offset:
            obj.addProperty("App::PropertyLength", "PassOffset", "Turn Path", self.pass_offset_label)
            obj.PassOffset = millimetres(1.0)
        if self.uses_finish_passes:
            obj.addProperty("App::PropertyInteger", "FinishPasses", "Turn Path",
                            translate("TurnPath", "Number of Finish Passes"))
            obj.FinishPasses = 2
        if self.uses_stock_to_leave:
            obj.addProperty("App::PropertyFloat", "StockToLeave", "Turn Path",
                            translate("TurnPath", "Distance for stock to leave uncut"))
            obj.StockToLeave = 0
        if self.uses_allow_grooving:
            obj.addProperty("App::PropertyBool", "AllowGrooving", "Turn Path",
                            translate("TurnPath", "Minimum Diameter for Operation"))
        if self.supports_internal_mode:
            self._addModeAndDirection(obj)
        self.setEditorModes(obj, self.opFeatures(obj))

    def opOnDocumentRestored(self, obj):
        super().opOnDocumentRestored(obj)
        if self.supports_css:
            ensure_turning_spindle_properties(getattr(obj, "ToolController", None), obj)
        if self.supports_internal_mode:
            self._addModeAndDirection(obj)

    def onChanged(self, obj, prop):
        parent = getattr(super(), "onChanged", None)
        if parent is not None:
            parent(obj, prop)
        if (self.supports_internal_mode and self.supports_direction_control
                and prop == "Mode" and hasattr(obj, "Direction")):
            obj.Direction = self._defaultDirection(obj).value
        if prop == "ToolController" and self.supports_css:
            ensure_turning_spindle_properties(getattr(obj, "ToolController", None), obj)

    @staticmethod
    def _defaultDirection(obj):
        internal = str(getattr(obj, "Mode", "")) == MachiningMode.INTERNAL.value
        return Direction.RADIAL if internal else Direction.NEGATIVE_Z

    def _addModeAndDirection(self, obj):
        self._addEnumeration(obj, "Mode", MachiningMode, MachiningMode.EXTERNAL,
                             translate("TurnPath", "Machining mode"))
        if self.supports_direction_control:
            self._addEnumeration(obj, "Direction", Direction, self._defaultDirection(obj),
                                 self.direction_tooltip)

    @staticmethod
    def _addEnumeration(obj, name, enum, default, tooltip):
        """Add or refresh an enumeration property whose choices are the enum values."""
        values = [member.value for member in enum]
        created = not hasattr(obj, name)
        if created:
            obj.addProperty("App::PropertyEnumeration", name, "Turn Path", tooltip)
        current = default.value if created else str(getattr(obj, name))
        if created or obj.getEnumerationsOfProperty(name) != values:
            setattr(obj, name, values)
            setattr(obj, name, current if current in values else default.value)

    def setEditorModes(self, obj, features):
        super().setEditorModes(obj, features)
        for name, used in self.optional_parameters():
            if hasattr(obj, name):
                obj.setEditorMode(name, 0 if used else 2)
        for name in ("OpStartDepth", "OpFinalDepth", "OpToolDiameter", "OpStockZMax", "OpStockZMin"):
            if hasattr(obj, name):
                obj.setEditorMode(name, 2)

    @staticmethod
    def followStockDiameter(obj, job):
        """Keep the outer limit at the stock's diameter until it is given another.

        FreeCAD takes it once, from the display mesh, where a cylinder is a little too small: on a stock exactly
        round the body it would cut the part's largest diameter off the contour.
        """
        if not hasattr(obj, "StockDiameter") or job is None or not job.Stock:
            return
        if abs(obj.MaxDiameter.Value - obj.StockDiameter) < 1e-6:
            obj.StockDiameter = PathTurnHelpers.stockDiameter(job.Stock)
            obj.MaxDiameter = obj.StockDiameter

    def execute(self, obj):
        """Compute the operation, then keep track of its cut for the operations after it: see PathTurnChain.py."""
        begun = PathTurnChain.begin(obj)
        try:
            return super().execute(obj)
        finally:
            PathTurnChain.end(obj, begun)

    def stock_before(self, obj):
        """The stock this operation starts from: the job's, less what the operations before it in the job cut."""
        from .PathTurnStockPreview import StockBefore

        try:
            return StockBefore(obj)
        except ValueError as error:
            raise RuntimeError(f"{obj.Label}: {error}") from error

    def opExecute(self, obj):
        '''opExecute(obj) ... processes all Base features
        '''
        PathLog.track()
        self.followStockDiameter(obj, PathUtils.findParentJob(obj))
        controller = getattr(obj, "ToolController", None)
        if self.supports_css:
            ensure_turning_spindle_properties(controller, obj)
        self.tool = None
        self.minDia = obj.MinDiameter.Value
        self.maxDia = obj.MaxDiameter.Value
        if (getattr(obj.Proxy, "getContainment", None) is None
                and self.minDia >= self.maxDia):
            raise RuntimeError(translate(
                'PathTurn', "Minimum diameter is equal or greater than maximum diameter"))
        bounds = PathTurnHelpers.getContainment(obj)
        radial_min, radial_max = sorted((abs(bounds.XMin), abs(bounds.XMax)))

        if not all(math.isfinite(value) for value in (
                radial_min, radial_max, bounds.ZMin, bounds.ZMax)):
            raise RuntimeError(translate('PathTurn', "Containment limits must be finite"))

        if radial_min >= radial_max:
            raise RuntimeError(translate('PathTurn', "Minimum diameter is equal or greater than maximum diameter"))

        if self.minDia < 0 or self.maxDia < 0:
            raise RuntimeError(translate('PathTurn', "Diameter values must be non-negative"))

        if bounds.ZMin >= bounds.ZMax:
            raise RuntimeError(translate('PathTurn', "Start depth is equal or less than final depth"))

        # Clear any existing gcode
        path = obj.Path
        path.Commands = []
        obj.Path = path

        if self.uses_pass_offset:
            if not math.isfinite(obj.PassOffset.Value) or obj.PassOffset.Value <= 0:
                raise RuntimeError(translate(
                    'PathTurn', "{name} must be finite and positive").format(name=self.pass_offset_label))

        self.part_outline = self.get_part_outline(obj)
        self.generate_gcode(obj)
        self._apply_spindle_mode(obj)
        self.check_rapids(obj)

    def check_rapids(self, obj):
        """Refuse a path with a rapid move through material that is still there when the move is made."""
        try:
            hits = self.stock_before(obj).rapids_through(obj, self.commandlist)
        except ValueError as error:  # a tool the stock cannot be cut with
            self.commandlist.clear()
            raise RuntimeError(f"{obj.Label}: {error}") from error
        if not hits:
            return
        for name in ("FinishProgram", "CutProgram", "GrooveProgram"):
            if hasattr(obj, name):
                setattr(obj, name, "")  # a refused operation must leave nothing to post
        self.commandlist.clear()
        (x0, z0), (x1, z1), _ = max(hits, key=lambda hit: hit[2])

        def place(x, z):
            return translate("PathTurn", "diameter {diameter}, Z {depth}").format(
                diameter=FreeCAD.Units.Quantity(2 * abs(x), FreeCAD.Units.Length).UserString,
                depth=FreeCAD.Units.Quantity(z, FreeCAD.Units.Length).UserString)

        raise RuntimeError(translate(
            "PathTurn", "{label}: a rapid move from {start} to {end} would take the insert through material that is "
            "still there. Cut it away first, with an operation before this one in the job, or change this one's "
            "limits.").format(label=obj.Label, start=place(x0, z0), end=place(x1, z1)))

    def _apply_spindle_mode(self, obj):
        """Speed and feed stay on the Tool Controller. The post and the simulator read them there
        and convert units themselves, so an operation's path carries no spindle commands."""

    def opSetDefaultValues(self, obj, job):
        obj.OpStartDepth = job.Stock.Shape.BoundBox.ZMax
        obj.OpFinalDepth = job.Stock.Shape.BoundBox.ZMin
        if self.limited_by_stock and not hasattr(obj, "StockDiameter"):
            obj.addProperty("App::PropertyFloat", "StockDiameter", "Turn Path", translate(
                "PathTurn", "The stock's diameter when Max Diameter was last taken from it"), 4)  # hidden
            obj.StockDiameter = obj.MaxDiameter.Value
            self.followStockDiameter(obj, job)
        if not self.isToolSupported(obj, getattr(obj.ToolController, "Tool", None)):
            obj.ToolController = next(
                (controller for controller in job.Tools.Group
                 if self.isToolSupported(obj, controller.Tool)), None)
            if obj.ToolController is not None and hasattr(obj, "OpToolDiameter"):
                obj.OpToolDiameter = obj.ToolController.Tool.Diameter

    def isToolSupported(self, obj, tool):
        from .PathTurnToolBit import is_drill_tool

        if is_drill_tool(tool) or getattr(tool, "ToolPost", None) not in ("Front", "Rear"):
            return False
        return getattr(tool, "Mode", None) in (None, self.required_tool_mode(obj))

    def checks_the_bar(self, obj):
        """True when the operation holds the tool's bar against the bore it works in."""
        return False

    def required_tool_mode(self, obj=None):
        """Return the tool Mode string required by this operation."""
        if self.supports_internal_mode and obj is not None:
            return MachiningMode(str(obj.Mode)).value
        return MachiningMode.EXTERNAL.value

    def opUpdateDepths(self, obj):
        obj.OpStartDepth = obj.OpStockZMax
        obj.OpFinalDepth = obj.OpStockZMin
        self.setEditorModes(obj, self.opFeatures(obj))

    def getProps(self, obj):
        parentJob = PathUtils.findParentJob(obj)

        params = {
            'hfeed': obj.ToolController.HorizFeed.Value,
            'vfeed': obj.ToolController.VertFeed.Value,
            'clearance': parentJob.SetupSheet.SafeHeightOffset.Value,
        }
        if self.uses_pass_offset:
            params['pass_offset'] = obj.PassOffset.Value
        if self.uses_finish_passes:
            params['finish_passes'] = obj.FinishPasses
        if self.uses_stock_to_leave:
            params['stock_to_leave'] = obj.StockToLeave
        if self.uses_allow_grooving:
            params['allow_grooving'] = obj.AllowGrooving
        if self.supports_internal_mode:
            params["mode"] = MachiningMode(str(obj.Mode))
            if self.supports_direction_control:
                params["direction"] = Direction(str(obj.Direction))
        return params

    def get_part_outline(self, obj):
        if self.supports_internal_mode and str(obj.Mode) == MachiningMode.INTERNAL.value:
            return PathTurnHelpers.getInternalOutline(obj, self.model)
        return PathTurnHelpers.getPartOutline(base.Shape for base in self.model)

    def generate_gcode(self, obj):
        '''
        Base function to generate gcode for the OP by writing path command to self.commandlist
        Calls operations op_generate_gcode.
        '''
        tool_mode = getattr(obj.ToolController.Tool, "Mode", None)
        required_mode = self.required_tool_mode(obj)
        if tool_mode not in (None, required_mode):
            raise RuntimeError(translate(
                "PathTurn", "This operation needs an {required} tool, but the selected tool is {mode}.").format(
                    required=required_mode, mode=tool_mode))
        if getattr(obj.ToolController.Tool, "Compensation", "Tip Tangent") != "Tip":
            from liblathe.version import __version__
            from packaging.version import Version

            if Version(__version__) < Version("0.0.8"):
                raise RuntimeError(translate(
                    "PathTurn", "Compensated tool references require LibLathe 0.0.8 or later in FreeCAD's Python environment."))
        turnTool, post = self.turning_tool(obj)
        if post == "Rear":
            from liblathe.op.base import reflect_x_segments

            outline = self.part_outline
            try:
                self.part_outline = reflect_x_segments(outline)
                self.op_generate_gcode(obj, turnTool)
            finally:
                self.part_outline = outline
        else:
            self.op_generate_gcode(obj, turnTool)

    @staticmethod
    def turning_tool(obj):
        """The operation's tool as LibLathe takes it, and its tool post."""
        from .PathTurnToolBit import post_from_parameters

        turnTool = Tool()
        post = post_from_parameters({"ToolPost": obj.ToolController.Tool.ToolPost})
        turnTool.side = ToolSide.NEAR if post == "Front" else ToolSide.FAR
        turnTool.set_tool_from_segments(
            PathTurnHelpers.getToolSegments(obj.ToolController.Tool.Shape))
        return turnTool, post

    def op_generate_gcode(self, obj, turnTool):
        '''op_generate_gcode(obj) ... overwrite to set initial default values.
        Called after the receiver has been fully created with all properties.
        Should be overwritten by subclasses.'''
        pass  # pylint: disable=unnecessary-pass
