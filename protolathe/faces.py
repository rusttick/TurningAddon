# SPDX-License-Identifier: LGPL-2.0-or-later
"""Cutting some faces of a part and leaving their neighbours alone.

Everything here is for the outside of a part cut toward the chuck, the tool on the left of the travel.
A bore is worked out on its mirror image: see bore.mirrored. Lengths are mm and x is the radius.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

from .contour import Arc, Contour, ContourError, Line, Point, Segment, distance
from .profile import join_same

TOUCH = 1e-6  # mm: a nose this far into a surface still only touches it
STEPS = 400  # places tried along a segment for the first one where the nose fits
LEVEL = 1e-4  # a heading's x no larger than this runs along the spindle
TOUCHDOWN = 0.05  # mm: the straight the nose lands on before an arc; compensation needs some length there


def runs(contour: Contour, wanted: Iterable[bool]) -> list[Contour]:
    """The wanted segments of a contour, neighbours together."""
    out: list[list[Segment]] = []
    before = False
    for segment, want in zip(contour, wanted, strict=True):
        if want and before:
            out[-1].append(segment)
        elif want:
            out.append([segment])
        before = want
    return [Contour(run) for run in out]


def _gap(point: Point, segment: Segment) -> float:
    """The shortest distance from a point to a segment."""
    if isinstance(segment, Line):
        dx, dz = segment.heading()
        along = (point.x - segment.start.x) * dx + (point.z - segment.start.z) * dz
        return distance(point, segment.point_at(min(segment.length, max(0.0, along))))
    if distance(point, segment.centre) <= TOUCH:
        return segment.radius
    if segment.travel(point) <= segment.sweep:
        return abs(distance(point, segment.centre) - segment.radius)
    return min(distance(point, segment.start), distance(point, segment.end))


def _nose(segment: Segment, travelled: float, nose: float) -> Point:
    """Where the centre of the nose is when it touches the segment there."""
    point = segment.point_at(travelled)
    if isinstance(segment, Line):
        dx, dz = segment.heading()
        left = (-dz, dx)
    else:  # a clockwise arc has its centre on the right of the travel
        out = 1 if segment.clockwise else -1
        left = (out * (point.x - segment.centre.x) / segment.radius, out * (point.z - segment.centre.z) / segment.radius)
    return Point(point.x + nose * left[0], point.z + nose * left[1])


def _first_fit(segment: Segment, part: Contour, nose: float) -> float | None:
    """How far along the segment the nose first fits without cutting into the part, or None."""
    def fits(travelled: float) -> bool:
        centre = _nose(segment, travelled, nose)
        return all(_gap(centre, other) >= nose - TOUCH for other in part)

    whole = segment.sweep if isinstance(segment, Arc) else segment.length
    if fits(0.0):
        return 0.0
    found = next((step for step in range(1, STEPS + 1) if fits(whole * step / STEPS)), None)
    if found is None:
        return None
    low, high = whole * (found - 1) / STEPS, whole * found / STEPS
    for _ in range(60):
        middle = (low + high) / 2
        low, high = (low, middle) if fits(middle) else (middle, high)
    return high


def _from(segment: Segment, travelled: float) -> Segment:
    start = segment.point_at(travelled)
    return Line(start, segment.end) if isinstance(segment, Line) else Arc(
        start, segment.end, segment.centre, segment.clockwise)


def _start_fitted(cut: Contour, part: Contour, nose: float) -> Contour:
    travelled = _first_fit(cut[0], part, nose)
    while travelled is None and len(cut) > 1 and len(join_same(cut.segments[:2])) == 1:
        cut = Contour(cut.segments[1:])  # one surface in two faces: the nose fits on it farther along
        travelled = _first_fit(cut[0], part, nose)
    whole = cut[0].sweep if isinstance(cut[0], Arc) else cut[0].length
    if travelled is None or whole - travelled <= TOUCH:
        raise ContourError(
            f"a nose radius of {nose:.4f} mm does not fit on the {cut[0].describe()} beside its neighbours")
    return cut if travelled == 0 else Contour([_from(cut[0], travelled), *cut.segments[1:]])


def fitted(cut: Contour, part: Contour, nose: float) -> Contour:
    """The cut without what the nose cannot touch at its two ends for the part's other surfaces.

    Beside a wall that is not cut, the nose stops where it touches the wall. `part` is the whole contour the
    cut is a stretch of.
    """
    cut = _start_fitted(cut, part, nose)

    # The other end is the same question on the part turned end for end, the tool still on the left.
    def flip(contour: Contour) -> Contour:
        def turned(point: Point) -> Point:
            return Point(point.x, -point.z)
        return Contour([
            Line(turned(item.start), turned(item.end)) if isinstance(item, Line)
            else Arc(turned(item.start), turned(item.end), turned(item.centre), not item.clockwise)
            for item in contour.reversed()])

    return flip(_start_fitted(flip(cut), flip(part), nose))


def led_in_from_the_front(cut: Contour, nose: float, lead: float, clear: float) -> Contour:
    """A cut that starts at the front of the part, with a way in that starts at Z `clear`, in front of everything.

    The tool is fed straight in along the spindle, past the end of the part, and turns onto the line or tangent the
    cut starts on, so that the nose touches that line `lead` before the cut. A rapid straight onto the line would put
    the nose in the part on a control that brings the nose's centre to the point a rapid names.
    """
    (hx, hz), start = cut[0].heading(), cut.start
    back = nose * math.tan(math.atan2(max(hx, 0.0), -hz) / 2) + lead
    corner = Point(start.x - back * hx, start.z - back * hz)
    top = Point(corner.x, max(clear, corner.z + nose))
    return Contour(join_same([Line(top, corner), Line(corner, start), *cut]))


def led_in(cut: Contour, nose: float, lead: float, room: float, furthest: float = math.inf) -> Contour:
    """The cut with a way in that starts clear of the part, neighbours joined where they are one line.

    The tool is fed straight in along X, `lead` in front of where the cut starts, beginning `room` short of the
    line it then follows to the cut. A cut that climbs is reached along the spindle, so nothing before it is cut
    below its own size. One that runs level or goes down is reached along its own direction. `furthest` is the
    largest radius the way in may start from.
    """
    run, straight = lead + 2 * nose, 0.0
    if isinstance(cut[0], Arc) and cut[0].heading()[0] > LEVEL:
        # Land on the arc's tangent instead: over so little it is the arc, to a thousandth of a millimetre.
        straight = min(TOUCHDOWN, cut[0].length / 4)
        cut = Contour([_from(cut[0], straight / cut[0].radius), *cut.segments[1:]])
    (hx, hz), start = cut[0].heading(), cut.start
    if hx > LEVEL:
        # Where the two lines meet for the nose, tangent to both, to touch the cut first at its start.
        back = nose * math.tan(math.atan2(hx, -hz) / 2) + straight
        corner = Point(start.x - back * hx, start.z - back * hz)
        top = Point(corner.x, max(start.z, corner.z) + run)
        way = [Line(top, corner), Line(corner, start)]
    else:
        top = Point(start.x - run * hx, start.z - run * hz)
        way = [Line(top, start)]
    outer = Point(min(top.x + nose + room, furthest), top.z)
    return Contour(join_same([Line(outer, top), *way, *cut]))
