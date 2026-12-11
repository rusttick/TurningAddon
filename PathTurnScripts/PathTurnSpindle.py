import math


RPM = "RPM"
CSS = "CSS"

METRES_PER_MINUTE = "m/min"
FEET_PER_MINUTE = "ft/min"
SURFACE_SPEED_UNITS = (METRES_PER_MINUTE, FEET_PER_MINUTE)
METRES_PER_FOOT = 0.3048


def surface_speed_shown(metres_per_minute, unit):
    """A stored surface speed (always m/min) in the unit it is shown and entered in."""
    return metres_per_minute / METRES_PER_FOOT if unit == FEET_PER_MINUTE else metres_per_minute


def surface_speed_stored(value, unit):
    """A surface speed entered in the given unit, as stored: m/min."""
    return value * METRES_PER_FOOT if unit == FEET_PER_MINUTE else value


MM_PER_INCH = 25.4


def feed_per_rev_unit(unit):
    """The feed-per-revolution unit that goes with a surface speed unit: in/rev with ft/min."""
    return "in/rev" if unit == FEET_PER_MINUTE else "mm/rev"


def feed_per_rev_shown(millimetres, unit):
    """A stored feed per revolution (always mm) in the unit that goes with the surface speed unit."""
    return millimetres / MM_PER_INCH if unit == FEET_PER_MINUTE else millimetres


def feed_per_rev_stored(value, unit):
    """A feed per revolution entered in that unit, as stored: mm."""
    return value * MM_PER_INCH if unit == FEET_PER_MINUTE else value


def spindle_commands(
        mode, supports_css, spindle_speed, surface_speed, max_rpm, machine_max_rpm=0,
        imperial_output=False):
    """Return mode commands as (G-code, parameters) pairs, validating spindle limits."""
    if mode not in (RPM, CSS):
        raise ValueError("Unknown spindle speed control mode.")
    if mode == RPM:
        return ()

    if not math.isfinite(spindle_speed) or spindle_speed <= 0:
        raise ValueError("Set a positive fixed spindle speed on the Tool Controller.")
    if machine_max_rpm and spindle_speed > machine_max_rpm:
        raise ValueError(
            "Fixed spindle speed cannot exceed the machine limit of {limit} RPM.")
    if not supports_css:
        return (("G97", {"S": spindle_speed}),)

    # FreeCAD posts write S unchanged, so m/min would be read as ft/min under G20.
    if imperial_output:
        raise ValueError(
            "Constant surface speed is not supported with imperial output. "
            "Use metric output or Fixed RPM.")
    if not math.isfinite(surface_speed) or surface_speed <= 0:
        raise ValueError("Set a positive surface speed on the Tool Controller.")
    if max_rpm <= 0:
        raise ValueError("Set a positive maximum spindle speed on the Tool Controller.")
    if machine_max_rpm and max_rpm > machine_max_rpm:
        raise ValueError(
            "Maximum spindle speed cannot exceed the machine limit of {limit} RPM.")

    return (
        ("G96", {"S": surface_speed, "D": max_rpm}),
        ("G97", {"S": spindle_speed}),
    )


def feed_per_minute_unit(unit):
    """The feed-per-minute unit that goes with a surface speed unit: in/min with ft/min."""
    return "in/min" if unit == FEET_PER_MINUTE else "mm/min"


def feed_per_minute_shown(millimetres, unit):
    """A feed per minute in mm/min, in the unit that goes with the surface speed unit."""
    return millimetres / MM_PER_INCH if unit == FEET_PER_MINUTE else millimetres


def feed_per_minute_stored(value, unit):
    """A feed per minute entered in that unit, in mm/min."""
    return value * MM_PER_INCH if unit == FEET_PER_MINUTE else value


def controller_feed_per_minute(controller):
    """The Tool Controller's feed in mm/min. FreeCAD keeps it as a speed, in mm/s."""
    value = getattr(controller, "HorizFeed", 0) or 0
    if hasattr(value, "getValueAs"):
        return float(value.getValueAs("mm/min").Value)
    return float(value)


def set_controller_feed_per_minute(controller, millimetres_per_minute):
    """Set the Tool Controller's feed, for both directions it distinguishes, from mm/min."""
    for name in ("HorizFeed", "VertFeed"):
        current = getattr(controller, name, None)
        if hasattr(current, "getValueAs"):
            setattr(controller, name, type(current)(millimetres_per_minute / 60.0, current.Unit))
        else:
            setattr(controller, name, millimetres_per_minute)


def turning_settings(controller, constant_surface_speed_allowed=True, pitch=0.0):
    """A Tool Controller's speed and feed as plain numbers: RPM, m/min, mm/min and mm/rev.

    An operation that cannot use constant surface speed runs at the fixed RPM. A thread's feed
    is its pitch, once per revolution.
    """
    def number(name):
        value = getattr(controller, name, 0) or 0
        return float(getattr(value, "Value", value))

    css = constant_surface_speed_allowed and str(getattr(controller, "TurnSpindleMode", RPM)) == CSS
    per_rev = constant_surface_speed_allowed and str(getattr(controller, "TurnFeedMode", "")) == "Per revolution"
    settings = {
        "css": css,
        "rpm": number("SpindleSpeed"),
        "surface_speed": number("TurnSurfaceSpeed"),
        "max_rpm": number("TurnMaxSpindleSpeed"),
        "per_rev": per_rev,
        "feed_per_minute": controller_feed_per_minute(controller),
        "feed_per_rev": number("TurnFeedPerRev"),
    }
    if pitch > 0:
        settings.update(per_rev=True, feed_per_rev=pitch)
    return settings


def settings_problems(settings):
    """What is still missing before these settings give a speed and a feed."""
    problems = []
    if settings["css"]:
        if settings["surface_speed"] <= 0:
            problems.append("a surface speed")
        if settings["max_rpm"] <= 0:
            problems.append("a maximum spindle speed")
    elif settings["rpm"] <= 0:
        problems.append("a spindle speed")
    if settings["per_rev"]:
        if settings["feed_per_rev"] <= 0:
            problems.append("a feed per revolution")
    elif settings["feed_per_minute"] <= 0:
        problems.append("a feed per minute")
    return problems


def rpm_at(settings, radius):
    """Spindle speed at a radius in mm. Constant surface speed speeds up toward the centre, to its limit."""
    if not settings["css"]:
        return settings["rpm"]
    if radius <= 0:
        return settings["max_rpm"]
    return min(settings["max_rpm"], settings["surface_speed"] * 1000.0 / (2 * math.pi * radius))


def feed_rate(settings, radius):
    """Feed along the path in mm/s at a radius in mm."""
    if settings["per_rev"]:
        return settings["feed_per_rev"] * rpm_at(settings, radius) / 60.0
    return settings["feed_per_minute"] / 60.0

