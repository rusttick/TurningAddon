# SPDX-License-Identifier: LGPL-2.0-or-later
"""The nose-centre path: where the centre of the insert's nose goes while it cuts a contour.

The offset of a line is a line and the offset of an arc is a concentric arc, so the path is as
exact as the contour. At an outside corner the nose rolls round the corner on an arc of its own
radius; in an inside corner the path stops where the nose touches both sides.

Only neighbouring segments are considered. A nose that fits every corner can still foul a
narrow feature further along; the insert reach check finds that.
"""

from __future__ import annotations

import math

from .arcs import _meet
from .contour import JOIN, Arc, Contour, ContourError, Line, Point, Segment, _view_angle, distance

TANGENT = 1e-9  # sine of the angle under which two segments count as tangent


def _shifted(segment: Segment, distance_left: float, index: int) -> Segment:
    """The segment moved sideways: to the left of travel in the lathe view, or right if negative."""
    if isinstance(segment, Line):
        dx, dz = segment.heading()
        move = (-dz * distance_left, dx * distance_left)
        return Line(Point(segment.start.x + move[0], segment.start.z + move[1]),
                    Point(segment.end.x + move[0], segment.end.z + move[1]))
    # A clockwise arc has its centre on the right of travel, so moving left grows it.
    radius = segment.radius + (distance_left if segment.clockwise else -distance_left)
    if radius <= JOIN:
        raise ContourError(
            f"segment {index + 1}, a {segment.describe()}, is an inside radius no larger than the "
            f"nose radius {abs(distance_left):.4f} mm", index)
    scale = radius / segment.radius

    def out(point: Point) -> Point:
        return Point(segment.centre.x + (point.x - segment.centre.x) * scale,
                     segment.centre.z + (point.z - segment.centre.z) * scale)
    return Arc(out(segment.start), out(segment.end), segment.centre, segment.clockwise)


def _along(segment: Segment, point: Point) -> float:
    """How far along the segment the point lies: 0 at the start, 1 at the end, beyond for outside."""
    if isinstance(segment, Line):
        dx, dz = segment.end.x - segment.start.x, segment.end.z - segment.start.z
        return ((point.x - segment.start.x) * dx + (point.z - segment.start.z) * dz) / (dx * dx + dz * dz)
    begin, here = _view_angle(segment.centre, segment.start), _view_angle(segment.centre, point)
    swept = (begin - here if segment.clockwise else here - begin) % math.tau
    if swept > (segment.sweep + math.tau) / 2:  # nearer to "just before the start" than to the end
        swept -= math.tau
    return swept / segment.sweep


def _between(segment: Segment, start: Point, end: Point) -> Segment:
    return Line(start, end) if isinstance(segment, Line) else Arc(start, end, segment.centre, segment.clockwise)


def offset(contour: Contour, distance_out: float, left: bool) -> Contour:
    """The path that stays `distance_out` (mm) from the contour, left or right of the travel.

    Left and right are as seen in the lathe view. For an OD cut toward the chuck the tool is on
    the left; for a bore cut toward the chuck it is on the right. Raises ContourError, naming
    the segment, where a nose of that radius does not fit.
    """
    if distance_out <= 0:
        raise ValueError("the offset distance must be positive")
    side = distance_out if left else -distance_out
    moved = [_shifted(segment, side, index) for index, segment in enumerate(contour)]
    starts = [segment.start for segment in moved]
    ends = [segment.end for segment in moved]
    rolls: dict[int, Arc] = {}  # corner arcs, keyed by the segment they follow
    for index in range(len(moved) - 1):
        before, after = contour[index], contour[index + 1]
        ax, az = before.heading(at_end=True)
        bx, bz = after.heading()
        turn = ax * bz - az * bx  # positive: the travel turns left in the lathe view
        if (abs(turn) <= TANGENT and ax * bx + az * bz > 0) or distance(ends[index], starts[index + 1]) <= JOIN:
            starts[index + 1] = ends[index]  # tangent, or as good as: the two offsets already meet
        elif (turn < 0) == left:
            # Turning away from the tool: an outside corner. The nose rolls round it.
            rolls[index] = Arc(ends[index], starts[index + 1], before.end, clockwise=left)
        else:
            # Turning toward the tool: an inside corner. Stop where the nose touches both sides.
            corner = _meet(moved[index], moved[index + 1], ends[index])
            if corner is None:
                raise ContourError(
                    f"the inside corner between segments {index + 1} and {index + 2} is too tight "
                    f"for a nose radius of {distance_out:.4f} mm", index)
            ends[index] = starts[index + 1] = corner
    path: list[Segment] = []
    for index, segment in enumerate(moved):
        begin, finish = _along(segment, starts[index]), _along(segment, ends[index])
        if finish - begin <= 0 or distance(starts[index], ends[index]) <= JOIN:
            raise ContourError(
                f"segment {index + 1}, a {contour[index].describe()}, is too short to reach with a "
                f"nose radius of {distance_out:.4f} mm", index)
        path.append(_between(segment, starts[index], ends[index]))
        if index in rolls:
            path.append(rolls[index])
    return Contour(path)
