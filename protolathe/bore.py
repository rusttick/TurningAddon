# SPDX-License-Identifier: LGPL-2.0-or-later
"""Working inside a bore: where a thread in it ends, how the tool gets out, and whether its bar fits.

The tool cuts on the side of the bore the outside of a part would be cut on, X positive, with
its bar reaching back past the axis and out of the mouth. Lengths are mm and x is the radius.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable
from dataclasses import replace

from .contour import JOIN, Arc, Contour, ContourError, Line, Point, Segment, distance
from .threads import ON, ThreadedLength, stroke, threaded_length


def _innermost(segment: Segment) -> Point:
    """The point of the segment nearest the axis."""
    points = [segment.start, segment.end]
    if isinstance(segment, Arc):
        inner = Point(segment.centre.x - segment.radius, segment.centre.z)
        if segment.travel(inner) < segment.sweep:
            points.append(inner)
    return min(points)


def _at_depth(segment: Segment, z: float) -> list[Point]:
    """Where the segment passes through a depth."""
    if isinstance(segment, Arc):
        reach = segment.radius ** 2 - (z - segment.centre.z) ** 2
        if reach < 0:
            return []
        found = [Point(segment.centre.x + side * math.sqrt(reach), z) for side in (-1, 1)]
        return [point for point in found if segment.travel(point) < segment.sweep]
    before, after = segment.start.z - z, segment.end.z - z
    if before * after >= 0:
        return []
    along = before / (before - after)
    return [Point(segment.start.x + along * (segment.end.x - segment.start.x), z)]


def narrowest(contour: Contour, z: float, z_from: float = math.inf) -> float:
    """The smallest radius of a bore down to the depth z, from its mouth or from another depth.

    Infinite where there is no bore, in front of the mouth.
    """
    points = [point for segment in contour for point in (
        segment.start, segment.end, _innermost(segment), *_at_depth(segment, z),
        *(_at_depth(segment, z_from) if z_from < math.inf else ()))]
    return min((point.x for point in points if z <= point.z <= z_from), default=math.inf)


def way_out(path: Contour, gap: float, z_safe: float) -> list[Point]:
    """Rapids from the end of a cut in a bore to `z_safe`, in front of the part.

    `path` is where the nose centre went, cut toward the chuck. The tool first moves `gap`
    straight off the surface it ended on, then to a radius that clears everything it cut by
    that much, then out along Z.
    """
    dx, dz = path[-1].heading(at_end=True)
    off = Point(path.end.x + dz * gap, path.end.z - dx * gap)  # to the right of the travel: the bore's side
    before = [_innermost(segment).x for segment in path.segments[:-1]]
    if abs(dz) >= abs(dx):  # ended on a wall; after a floor the tool is already inside that wall's radius
        before.append(_innermost(path[-1]).x)
    lane = min([off.x, *(x - gap for x in before)])
    points = [path.end]
    for point in (off, Point(lane, off.z), Point(lane, z_safe)):
        if distance(points[-1], point) > JOIN:
            points.append(point)
    return points[1:]


def bar_room(contour: Contour, moves: Iterable[tuple[Point, Point]], nose: float) -> tuple[float, Point]:
    """The widest bar that gets through every move, and where it is tightest.

    The bar is measured across, from the cutting tip to its far side, which is what a holder's
    smallest bore allows for. The far side of the bore is the near one mirrored, so at the
    centre of the nose x the room is x + nose + the narrowest radius between there and the mouth.
    """
    best, place = math.inf, Point(0.0, 0.0)
    for start, end in moves:
        z = min(start.z, end.z)
        room = min(start.x, end.x) + nose + narrowest(contour, z)
        if room < best:
            best, place = room, Point(min(start.x, end.x), z)
    return best, place


def mirrored(contour: Contour, span: float) -> Contour:
    """The contour with each radius x at span - x: a bore becomes the outside of a part."""
    def flip(point: Point) -> Point:
        return Point(span - point.x, point.z)

    return Contour([
        Line(flip(item.start), flip(item.end)) if isinstance(item, Line)
        else Arc(flip(item.start), flip(item.end), flip(item.centre), not item.clockwise) for item in contour])


def bored_length(inside: Contour, radius: float, front: float, back: float,
                 root: float) -> tuple[ThreadedLength, float | None]:
    """What `threaded_length` says of a face in a bore, and where the bore leaves the part.

    `root` is the radius of the thread's root, outside the face's. A relief is a groove deeper
    than that, a wall a step or a floor nearer the axis, and `wall_top` the smallest radius from
    there on. The second value is the Z of the back
    of the part when nothing behind the face is narrower than it, or None.
    """
    span = max(_outermost(segment) for segment in inside) + root
    try:
        length = threaded_length(mirrored(inside, span), span - radius, front, back, span - root)
    except ContourError as error:
        raise ContourError("the face is not a plain diameter of the bore open at the part's front") from error
    if length.wall_top is not None:
        length = replace(length, wall_top=span - length.wall_top)
    behind = [point.x for segment in inside for point in (segment.start, segment.end, _innermost(segment))
              if point.z <= length.back + ON]
    return length, inside.end.z if min(behind) >= radius - ON else None


def _outermost(segment: Segment) -> float:
    if isinstance(segment, Arc):
        return segment.centre.x + segment.radius
    return max(segment.start.x, segment.end.x)


def bored_stroke(length: ThreadedLength, leaves: float | None, run_in: float, run_out: float,
                 room: float = 0.0) -> tuple[float, float]:
    """Z BEGIN and Z END of the thread in a bore that leaves the part at Z `leaves`, or in a blind one.

    A bore that leaves the part is threaded right through, `run_out` past the back, unless a
    relief at least that wide comes first. Otherwise the thread ends as one on the outside does.
    """
    begin, end = stroke(length, run_in, room)
    wide = length.relief is not None and length.relief[0] - length.relief[1] >= run_out
    if leaves is not None and not wide:
        end = leaves - run_out
    return begin, end


def threaded_bore(inside: Contour, radius: float, z_low: float, z_high: float) -> Contour:
    """The bore with everything inside `radius` taken away between two depths, as a thread's tip leaves it."""
    out: list[Segment] = []

    def join(point: Point) -> None:
        if out and distance(out[-1].end, point) > JOIN:
            out.append(Line(out[-1].end, point))

    for segment in inside:
        whole = segment.sweep if isinstance(segment, Arc) else segment.length
        crossings = [*_at_depth(segment, z_low), *_at_depth(segment, z_high), *segment.at_radius(radius)]
        cuts = [0.0, *sorted(cut for cut in map(segment.travel, crossings) if 1e-9 < cut < whole - 1e-9), whole]
        for first, last in itertools.pairwise(cuts):
            start = segment.start if first == 0 else segment.point_at(first)
            end = segment.end if last == whole else segment.point_at(last)
            middle = segment.point_at((first + last) / 2)
            if middle.x < radius and z_low <= middle.z <= z_high:
                start, end = Point(radius, start.z), Point(radius, end.z)
                piece: Segment = Line(start, end)
            elif isinstance(segment, Arc):
                piece = Arc(start, end, segment.centre, segment.clockwise)
            else:
                piece = Line(start, end)
            join(start)
            if distance(start, end) > JOIN:
                out.append(piece)
    return Contour(out)
