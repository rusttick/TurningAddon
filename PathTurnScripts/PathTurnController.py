# SPDX-License-Identifier: LGPL-2.0-or-later
"""What a Tool Controller means to turning: who uses it, which of its settings count, and copies of it.

The job keeps a Tool Controller once for all the operations that use it. Its turning settings are
properties the addon adds to FreeCAD's, so FreeCAD's own copy leaves them behind; copy() does not.
"""

from typing import NamedTuple

import FreeCAD
import Path.Tool.Controller as PathToolController

from PathTurnScripts.PathTurnBase import (
    FEED_MODE_PROPERTY,
    FEED_PER_REV,
    FEED_PER_REV_PROPERTY,
    MAX_SPINDLE_SPEED_PROPERTY,
    SPINDLE_MODE_CSS,
    SPINDLE_MODE_PROPERTY,
    SURFACE_SPEED_PROPERTY,
    SURFACE_SPEED_UNIT_PROPERTY,
    ObjectOp,
    ensure_turning_spindle_properties,
)
from PathTurnScripts.PathTurnBore import SMALLEST_BORE_PROPERTY, ensure_smallest_bore, smallest_bore
from PathTurnScripts.PathTurnSpindle import (
    FEET_PER_MINUTE,
    controller_feed_per_minute,
    feed_per_minute_shown,
    feed_per_minute_unit,
    feed_per_rev_shown,
    feed_per_rev_unit,
    surface_speed_shown,
)
from PathTurnScripts.PathTurnToolBit import is_drill_tool

TURNING_PROPERTIES = (
    SPINDLE_MODE_PROPERTY, SURFACE_SPEED_PROPERTY, SURFACE_SPEED_UNIT_PROPERTY, FEED_MODE_PROPERTY,
    FEED_PER_REV_PROPERTY, MAX_SPINDLE_SPEED_PROPERTY, SMALLEST_BORE_PROPERTY)


def translate(text):
    return FreeCAD.Qt.translate("PathTurn", text)


def _number(value):
    """A property's value as a number; a length reads back as a quantity."""
    return float(getattr(value, "Value", value) or 0)


class Needs(NamedTuple):
    """Which speed and feed settings count for a Tool Controller."""

    surface_speed: bool  # something can run at constant surface speed
    fixed_rpm: bool  # something always runs at the fixed RPM, whatever the mode
    feed: bool  # something feeds at the Tool Controller's feed; a thread feeds at its pitch


def operations(controller):
    """The operations that use the Tool Controller, in the order the document made them."""
    users = []
    for obj in controller.InList:
        if getattr(obj, "ToolController", None) == controller and obj not in users:
            users.append(obj)
    return sorted(users, key=lambda obj: obj.ID)


def is_turning(controller):
    """True for a tool the addon made, or one a turning operation uses."""
    tool = getattr(controller, "Tool", None)
    return (hasattr(tool, "ToolPost") or getattr(tool, "ToolKind", None) == "Drill"
            or any(isinstance(getattr(user, "Proxy", None), ObjectOp) for user in operations(controller)))


def needs(controller):
    """What the operations using it need; for a tool not used yet, what its kind is for."""
    proxies = [user.Proxy for user in operations(controller) if isinstance(user.Proxy, ObjectOp)]
    if proxies:
        surface = [proxy.supports_css for proxy in proxies]
        feeds = [not getattr(proxy, "feed_is_pitch", False) for proxy in proxies]
        return Needs(any(surface), not all(surface), any(feeds))
    threads = hasattr(controller.Tool, "ProfileAngle")
    fixed = threads or is_drill_tool(controller.Tool)
    return Needs(not fixed, fixed, not threads)


def works_in_bores(controller):
    """True when the tool is on a bar: it is made for inside, points that way, or is used there."""
    tool = controller.Tool
    if is_drill_tool(tool):
        return False
    if smallest_bore(controller) > 0 or getattr(tool, "Mode", None) == "Internal":
        return True
    if any(user.Proxy.checks_the_bar(user) for user in operations(controller) if isinstance(user.Proxy, ObjectOp)):
        return True
    if getattr(tool, "Mode", None) == "External" or not hasattr(tool, "Compensation"):
        return False
    box = tool.Shape.BoundBox
    return (box.XMin + box.XMax) * (-1 if getattr(tool, "ToolPost", "Front") == "Rear" else 1) < -1e-3


def copy(controller, job, label):
    """A second Tool Controller for the same tool and number, with all the settings of the first."""
    new = PathToolController.copyTC(controller, job)
    copy_turning_settings(controller, new)
    new.Label = label
    return new


def copy_turning_settings(source, target):
    """Give `target` the turning settings of `source`, if it has any."""
    held = [name for name in TURNING_PROPERTIES if hasattr(source, name)]
    if not held:
        return
    ensure_turning_spindle_properties(target, target)
    if SMALLEST_BORE_PROPERTY in held:
        ensure_smallest_bore(target)
    for name in held:
        value = getattr(source, name)
        setattr(target, name, str(value) if source.getTypeIdOfProperty(name) == "App::PropertyEnumeration" else value)


def describe_speed(controller, operation):
    """The spindle speed an operation runs at, in a line."""
    if _constant_surface_speed(controller, operation):
        unit = str(getattr(controller, SURFACE_SPEED_UNIT_PROPERTY))
        speed = surface_speed_shown(_number(getattr(controller, SURFACE_SPEED_PROPERTY)), unit)
        return translate("{speed} {unit}, up to {limit} RPM").format(
            speed=f"{speed:.4g}", unit=unit, limit=int(getattr(controller, MAX_SPINDLE_SPEED_PROPERTY)))
    return translate("{speed} RPM").format(speed=f"{_number(controller.SpindleSpeed):.0f}")


def describe_feed(controller, operation):
    """The feed an operation runs at, in a line."""
    if getattr(operation.Proxy, "feed_is_pitch", False):
        return translate("one pitch per revolution")
    unit = str(getattr(controller, SURFACE_SPEED_UNIT_PROPERTY, FEET_PER_MINUTE))
    if _feed_per_revolution(controller, operation):
        feed = feed_per_rev_shown(_number(getattr(controller, FEED_PER_REV_PROPERTY)), unit)
        return f"{feed:.3g} {feed_per_rev_unit(unit)}"
    return f"{feed_per_minute_shown(controller_feed_per_minute(controller), unit):.4g} {feed_per_minute_unit(unit)}"


def _constant_surface_speed(controller, operation):
    return operation.Proxy.supports_css and str(
        getattr(controller, SPINDLE_MODE_PROPERTY, "")) == SPINDLE_MODE_CSS


def _feed_per_revolution(controller, operation):
    return operation.Proxy.supports_css and str(getattr(controller, FEED_MODE_PROPERTY, "")) == FEED_PER_REV


def problems(controller, operation):
    """What stands between this tool and a posted program, a sentence each."""
    found, tool = [], controller.Tool
    if _constant_surface_speed(controller, operation):
        if _number(getattr(controller, SURFACE_SPEED_PROPERTY)) <= 0:
            found.append(translate("No surface speed is set."))
        if _number(getattr(controller, MAX_SPINDLE_SPEED_PROPERTY)) <= 0:
            found.append(translate("No maximum spindle speed is set."))
    elif _number(controller.SpindleSpeed) <= 0:
        found.append(translate("No spindle speed is set."))
    if not getattr(operation.Proxy, "feed_is_pitch", False):
        feed = (_number(getattr(controller, FEED_PER_REV_PROPERTY)) if _feed_per_revolution(controller, operation)
                else controller_feed_per_minute(controller))
        if feed <= 0:
            found.append(translate("No feed is set."))
    if getattr(tool, "ToolPost", "Front") != "Front":
        found.append(translate("The tool is in the Rear tool post. Only the Front one can be posted."))
    if hasattr(tool, "Compensation") and str(tool.Compensation) != "Tip centre":
        found.append(translate(
            "The tool is not positioned by the centre of its nose, so it cannot be posted. Set Compensation to "
            "Tip centre in the properties of {tool}.").format(tool=tool.Label))
    if operation.Proxy.checks_the_bar(operation) and smallest_bore(controller) <= 0:
        found.append(translate("No smallest bore is set, so the bar is not checked against the bore."))
    return found


def advice(controller, operation):
    """What is worth changing though it posts, a sentence each."""
    from PathTurnScripts.PathTurnAddonHelpers import getToolSegments
    from PathTurnScripts.PathTurnFinish import nose_radius

    depth = getattr(operation, "PassOffset", None)
    if not getattr(operation.Proxy, "posts_surfaces", False) or depth is None:
        return []
    try:
        nose = nose_radius(getToolSegments(controller.Tool.Shape))
    except (AttributeError, RuntimeError):
        return []
    if nose <= depth.Value + 1e-6:
        return []
    return [translate(
        "The nose radius, {nose}, is larger than the depth of cut. The insert then pushes the part away more than it "
        "cuts. Take deeper passes, or use a smaller nose.").format(
            nose=FreeCAD.Units.Quantity(nose, FreeCAD.Units.Length).UserString)]


def asked_before_posting(warnings, critical):
    """FreeCAD's warnings about a job, without the one that it was never posted: for the dialog that posts it."""
    never = FreeCAD.Qt.translate("CAM_Sanity", "The Job has not been post-processed")
    return [one for one in warnings if one.get("Note") != never], [one for one in critical if one.get("Note") != never]


def check_before_posting():
    """Have FreeCAD's check before posting judge a turning tool by the settings its operations use.

    FreeCAD warns of any Tool Controller whose spindle speed or feed per minute is zero. Turning may
    use neither: a surface speed and a feed per revolution take their place, and a thread has no
    feed. For a turning tool those two warnings give way to problems(), for each operation.
    """
    from Path.Main.Sanity.Sanity import CAMSanity

    if getattr(CAMSanity, "_turning_check", False):
        return
    CAMSanity._turning_check = True
    native = CAMSanity._toolData

    def tool_data(self):
        data = native(self)
        warnings = data["squawkData"]
        for controller in filter(is_turning, self.job.Tools.Group):
            not_asked = {
                FreeCAD.Qt.translate("CAM_Sanity", text).format(controller.Label)
                for text in ("Tool Controller '{}' has no feedrate", "Tool Controller '{}' has no spindlespeed")}
            warnings[:] = [warning for warning in warnings if not warning or warning["Note"] not in not_asked]
            for operation in operations(controller):
                if isinstance(getattr(operation, "Proxy", None), ObjectOp) and getattr(operation, "Active", True):
                    warnings.extend(
                        self.squawk("CAMSanity", f"{operation.Label}, {controller.Label}: {text}", squawkType="WARNING")
                        for text in problems(controller, operation))
        return data

    CAMSanity._toolData = tool_data
