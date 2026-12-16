# SPDX-License-Identifier: LGPL-2.0-or-later
"""Cutting a groove in an outside diameter with a square-ended insert.

The insert is programmed by its corner nearest the chuck, at the bottom of its edge. It has no nose
radius at the control, so these are the tool's own moves. Lengths are mm and x is the radius.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

from .contour import JOIN, Arc, Contour, ContourError, Line, Point, Segment
from .rough import GRID, Height

ON = 1e-4  # mm: a surface this close to the selected one is the same
CHORD = 0.005  # mm: how far a straight move may lie from an arc
OVERLAP = 0.05  # mm: the last sweep along the floor stops this short of where the wall pass cut it


@dataclass(frozen=True)
class Groove:
    """A groove in an outside contour. The walls run from the edges at `top` down to the floor."""

    floor: float
    top: float  # the lower of its two edges
    floor_front: float
    floor_back: float
    front_wall: tuple[Segment, ...]  # from the edge down to the floor, as the contour runs; may be empty
    back_wall: tuple[Segment, ...]  # from the floor up to the edge

    @property
    def front(self) -> float:
        """The Z where the front wall is as high as the lower edge."""
        return _where(self.front_wall, self.top, self.floor_front, max)

    @property
    def back(self) -> float:
        return _where(self.back_wall, self.top, self.floor_back, min)


def _where(wall: tuple[Segment, ...], x: float, floor: float, pick) -> float:
    places = [floor]
    for segment in wall:
        places += [point.z for point in segment.at_radius(x)]
        places += [point.z for point in (segment.start, segment.end) if point.x <= x + JOIN]
    return pick(places)


def find(contour: Contour, radius: float, front: float, back: float) -> Groove:
    """The groove whose floor is the plain diameter of that radius between two depths."""
    index = next((
        i for i, segment in enumerate(contour)
        if isinstance(segment, Line) and abs(segment.start.x - radius) <= ON and abs(segment.end.x - radius) <= ON
        and segment.start.z >= front - ON and segment.end.z <= back + ON), None)
    if index is None:
        raise ContourError("the face is not a plain diameter of the part's outside")
    floor = contour[index]
    before: list[Segment] = []
    for segment in reversed(contour.segments[:index]):
        if segment.start.x <= segment.end.x + JOIN:
            break
        before.insert(0, segment)
    after: list[Segment] = []
    for segment in contour.segments[index + 1:]:
        if segment.end.x <= segment.start.x + JOIN:
            break
        after.append(segment)
    if not before or not after:
        raise ContourError("the face has no wall on both sides, so it is not the floor of a groove")
    return Groove(floor.start.x, min(before[0].start.x, after[-1].end.x), floor.start.z, floor.end.z,
                  tuple(before), tuple(after))


def _corners(segments: tuple[Segment, ...]) -> list[Point]:
    """The points a straight-moving corner goes through to follow the segments."""
    points = [segments[0].start]
    for segment in segments:
        if isinstance(segment, Arc):
            step = 2 * math.acos(max(0.0, 1 - CHORD / segment.radius))
            count = max(1, math.ceil(segment.sweep / step))
            points += [segment.point_at(segment.sweep * n / count) for n in range(1, count)]
        points.append(segment.end)
    return points


def _below(points: list[Point], top: float) -> list[Point]:
    """The stretch of a wall, given from its edge to the floor, from the height `top` down."""
    for index, (high, low) in enumerate(itertools.pairwise(points)):
        if low.x < top - JOIN:
            if high.x <= top + JOIN:
                return points[index:]
            along = (high.x - top) / (high.x - low.x)
            return [Point(top, high.z + along * (low.z - high.z)), *points[index + 1:]]
    return points[-1:]


def plan(contour: Contour, groove: Groove, *, width: float, step: float, leave: float, stock: float,
         clear: float) -> list[tuple[bool, Point]]:
    """The moves that cut a groove: (rapid, where the insert's chuck-side corner goes).

    Overlapping plunges `step` apart, from the middle out to each wall, leave `leave` on the walls and the
    floor. Then one pass goes down the front wall and one down the back wall and along the floor.
    With no `leave` the plunges are the whole of it.
    """
    floor_width = groove.floor_front - groove.floor_back
    if width > floor_width + ON:
        raise ContourError(
            f"the insert is {width:.4f} mm wide and the groove's floor {floor_width:.4f} mm: use a narrower one")
    if not 0 < step <= width:
        raise ValueError("the step must be no more than the insert's width")
    if stock < groove.top - JOIN:
        raise ValueError("the stock is smaller than the groove's edge")
    out = stock + clear
    leave = min(leave, max(0.0, (floor_width - width) / 2))
    height = Height(contour, leave)

    def bottom(z: float) -> float:
        count = max(2, math.ceil(width / GRID))
        inside = [z + ON + (width - 2 * ON) * n / count for n in range(count + 1)]
        inside += [b for b in height.breaks() if z + ON < b < z + width - ON]
        return max([height.at(place) for place in inside])

    first, last = groove.back + leave, groove.front - leave - width
    count = max(0, math.ceil((last - first) / step - 1e-9))
    places = [first + (last - first) * n / count for n in range(count + 1)] if count else [first]
    middle = min(range(len(places)), key=lambda n: abs(places[n] + width / 2 - (groove.floor_front + groove.floor_back) / 2))
    moves: list[tuple[bool, Point]] = [(True, Point(out, places[middle]))]

    def plunge(z: float, x: float) -> None:
        moves.extend([(True, Point(out, z)), (False, Point(x, z)), (True, Point(out, z))])

    for n in [middle, *range(middle + 1, len(places)), *range(middle - 1, -1, -1)]:
        depth = bottom(places[n])
        if depth < groove.top - ON:
            plunge(places[n], max(depth, groove.floor + leave))
    if leave <= ON:
        return _tidy(moves)

    wall = _below(_corners(groove.front_wall), min(stock, groove.front_wall[0].start.x))
    moves.append((True, Point(out, wall[0].z - width)))
    moves += [(False, Point(point.x, point.z - width)) for point in wall]
    moves.append((True, Point(out, wall[-1].z - width)))
    wall = _below(_corners(groove.back_wall)[::-1], min(stock, groove.back_wall[-1].end.x))
    moves.append((True, Point(out, wall[0].z)))
    moves += [(False, point) for point in wall]
    end = groove.floor_front - width - OVERLAP
    if end > groove.floor_back + ON:
        moves.append((False, Point(groove.floor, end)))
    moves.append((True, Point(out, moves[-1][1].z)))
    return _tidy(moves)


def _tidy(moves: list[tuple[bool, Point]]) -> list[tuple[bool, Point]]:
    """The moves without those that go nowhere."""
    out: list[tuple[bool, Point]] = []
    for move in moves:
        if not out or math.hypot(out[-1][1].x - move[1].x, out[-1][1].z - move[1].z) > JOIN:
            out.append(move)
    return out
