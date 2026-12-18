# SPDX-License-Identifier: LGPL-2.0-or-later
"""Checks for a tool working inside a bore: the insert against the bore, and the bar's room.

Only the insert is modelled, so the bar is held against one number from its catalogue page, the
smallest bore it enters. The Tool Controller keeps it, for every operation that uses the tool.
"""

import re

import FreeCAD
from liblathe.base.point import Point as LathePoint
from liblathe.base.segment import Segment as LatheSegment
from liblathe.base.segmentgroup import SegmentGroup

from PathTurnScripts.PathTurnSection import where
from protolathe.bore import bar_room
from protolathe.contour import Arc

SMALLEST_BORE_PROPERTY = "TurnSmallestBore"
BACK_OFF = 0.5  # mm: how far the tool leaves the surface before it comes out of a bore
SAME = 1e-6  # mm


def translate(text):
    return FreeCAD.Qt.translate("PathTurn", text)


def _length(value):
    return FreeCAD.Units.Quantity(value, FreeCAD.Units.Length).UserString


def ensure_smallest_bore(controller):
    """Give a Tool Controller its smallest bore, unset, if it has none."""
    if controller is not None and not hasattr(controller, SMALLEST_BORE_PROPERTY):
        controller.addProperty("App::PropertyLength", SMALLEST_BORE_PROPERTY, "Turning", translate(
            "Smallest bore diameter the bar enters, from its catalogue page; 0 leaves the bar unchecked"))


def smallest_bore(controller):
    """The smallest bore the tool's bar enters, in mm; 0 when it is not known."""
    value = getattr(controller, SMALLEST_BORE_PROPERTY, 0.0)
    return float(getattr(value, "Value", value))


def _reflected(contour, span):
    """The bore's wall as LibLathe takes a part: x becomes span - x, so the wall is the solid side."""
    group = SegmentGroup()
    for item in contour:
        segment = LatheSegment(LathePoint(span - item.start.x, item.start.z), LathePoint(span - item.end.x, item.end.z))
        if isinstance(item, Arc):
            segment.setBulge(-item.sweep if item.clockwise else item.sweep)
        group.addSegment(segment)
    end = contour.end
    if end.x < 1e-6:  # a blind bore cut to its centre: give its floor a thickness
        group.addSegment(LatheSegment(LathePoint(span, end.z), LathePoint(span, end.z - span)))
    return group


def mirrored_outline(tool):
    """An insert's outline with X reversed, as an insert that cuts inward."""
    group = SegmentGroup()
    for item in tool.getSegments():
        group.addSegment(LatheSegment(
            LathePoint(-item.start.X, item.start.Z), LathePoint(-item.end.X, item.end.Z), -item.bulge))
    return group


def _sweep(contour, outline, moves, side, message):
    """Sweep an outline along moves at span - x, the near wall (side -1), or span + x, the far one (side 1)."""
    if not moves:
        return
    span = 1.0 + max(*(point.x for move in moves for point in move),
                     *(max(item.start.x, item.end.x) for item in contour))
    try:
        _reflected(contour, span).validateToolSweeps(outline, [
            (LathePoint(span + side * a.x, a.z), LathePoint(span + side * b.x, b.z)) for a, b in moves])
    except RuntimeError as error:
        failed = re.match(r"Tool sweep (\d+)", str(error))
        start = moves[int(failed.group(1))][0] if failed else moves[0][0]
        reason = str(error).split(": ", 1)[-1].split(" at origin")[0].split(":")[0]
        raise RuntimeError(message.format(place=where(start.x, start.z), reason=reason)) from error


def check_near_wall(contour, tool, moves, message):
    """Refuse moves that would take the insert into the bore's wall or floor, on the side it cuts.

    `tool` is the insert's LibLathe outline about the point the moves are given for. Moves are
    pairs of protolathe points, kept off the surface. `message` may name {place} and {reason}.
    """
    _sweep(contour, mirrored_outline(tool), list(moves), -1, message)


def check_far_side(contour, tool, moves, nose, bar):
    """Refuse moves that would take the insert or the bar into the side of the bore opposite the cut.

    `nose` is how far the insert reaches beyond the point the moves are given for, toward the
    wall it cuts, and `bar` the smallest bore the bar enters, or 0.
    """
    moves = list(moves)
    # The far side of the bore is the near one mirrored: the insert, as it is, at -x.
    _sweep(contour, tool, moves, 1, translate(
        "The insert would hit the far side of the bore near {place}: the bore is too small for it."))
    if bar > 0:
        room, place = bar_room(contour, moves, nose)
        if room < bar:
            raise RuntimeError(translate(
                "The bar does not fit: it needs a bore of {bar}, and has {room} near Z {depth}, with what it "
                "takes to back off the cut left out.").format(
                    bar=_length(bar), depth=_length(place.z), room=_length(room)))


def hole_for(obj, material, back, front, across=0.0, span=None, at_least=0.0):
    """The stock's hole as the outside of a part, once it is known to take the tool between two depths.

    The stock is what the operations before this one leave: a drilled hole, a bore already roughed, a tube's own.
    Where it is solid there is no way in, and where the hole is narrower than the bar's smallest bore, or than
    the insert is wide (`across`), the tool does not fit. `at_least` is a hole the operation itself says is there.
    """
    from protolathe.stock import Hollow

    hollow = Hollow(material, span if span is not None else 2 * material.radius + 1.0, at_least=at_least)
    narrow, where_ = hollow.narrowest(back, min(front, material.front))
    if narrow <= SAME:
        raise RuntimeError(translate(
            "{label}: there is no hole for the tool to go in through at Z {depth}: the stock is solid there. Make "
            "the hole first, with operations before this one in the job. If it is made by hand, give the job a "
            "stock that has it, or rough the bore first with Radial Min set to the radius of the hole that is "
            "already there.").format(label=obj.Label, depth=_length(where_)))
    needed = max(smallest_bore(obj.ToolController), across)
    if 2 * narrow < needed - SAME:
        raise RuntimeError(translate(
            "{label}: the hole the tool goes in through is {hole} across at Z {depth}, and the tool needs {needed}. "
            "Drill it larger, or deeper: a drill's point leaves a cone.").format(
                label=obj.Label, hole=_length(2 * narrow), depth=_length(where_), needed=_length(needed)))
    return hollow


def warn_unchecked_bar(obj, controller):
    """Say so when the bar's size is not known, so nothing checked it."""
    if smallest_bore(controller) <= 0:
        FreeCAD.Console.PrintWarning(translate(
            "{label}: the bar is not checked against the bore. Set Smallest bore in its Tool "
            "Controller, from the bar's catalogue page.\n").format(label=obj.Label))
