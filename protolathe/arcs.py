# SPDX-License-Identifier: LGPL-2.0-or-later
"""Make a contour fit the control: no arc over the largest sweep, no segment under the shortest."""

from __future__ import annotations

import itertools
import math

from .contour import JOIN, Arc, Contour, ContourError, Line, Point, Segment, distance

QUARTER = math.pi / 2
ANGLE = 1e-9  # radians: sweeps closer than this are the same


# ----------------------------------------------------------------------------- long arcs

def _quadrant_point(arc: Arc, quarter_turns: int) -> Point:
    """The point of the arc's circle at a whole number of quarter turns from +Z in the lathe view."""
    radius = arc.radius
    along_z, toward_axis = ((1, 0), (0, 1), (-1, 0), (0, -1))[quarter_turns % 4]
    return Point(arc.centre.x - radius * toward_axis, arc.centre.z + radius * along_z)


def _split(arc: Arc, largest: float) -> list[Arc]:
    """Cut one arc at quadrant points so that no piece sweeps more than `largest`."""
    sweep = arc.sweep
    if sweep <= largest + ANGLE:
        return [arc]
    close = max(ANGLE, 2 * JOIN / arc.radius)  # a cut this near an end would leave no piece
    turns = math.atan2(arc.centre.x - arc.start.x, arc.start.z - arc.centre.z) / QUARTER
    step = -1 if arc.clockwise else 1
    # Quadrant points the arc passes, as (angle swept to reach it, quarter-turn number).
    passed = []
    number = math.floor(turns) if arc.clockwise else math.ceil(turns)
    while (swept := (number - turns) * step * QUARTER) < sweep - close:
        if swept > close:
            passed.append((swept, number))
        number += step
    # The fewest cuts that keep every piece within the limit; among those, the most even.
    best = None
    for count in range(1, len(passed) + 1):
        for cuts in itertools.combinations(passed, count):
            edges = [0.0] + [swept for swept, _ in cuts] + [sweep]
            sizes = [b - a for a, b in itertools.pairwise(edges)]
            if max(sizes) <= largest + ANGLE and (best is None or min(sizes) > best[0]):
                best = (min(sizes), cuts)
        if best:
            break
    points = [arc.start] + [_quadrant_point(arc, number) for _, number in best[1]] + [arc.end]
    return [Arc(a, b, arc.centre, arc.clockwise) for a, b in itertools.pairwise(points)]


def split_arcs(contour: Contour, largest_degrees: float) -> Contour:
    """Split every arc that sweeps more than the largest angle, at quadrant points.

    The fewest cuts are made. A quadrant point is where the arc is furthest along X or Z, so
    the new vertices are dimensions a drawing would show.
    """
    if largest_degrees < 90:
        raise ValueError("the largest arc must be at least 90 degrees")
    largest = math.radians(largest_degrees)
    segments: list[Segment] = []
    for segment in contour:
        segments.extend(_split(segment, largest) if isinstance(segment, Arc) else [segment])
    return Contour(segments)


# ----------------------------------------------------------------------------- short segments

def _line_line(a: Line, b: Line) -> list[Point]:
    ax, az = a.end.x - a.start.x, a.end.z - a.start.z
    bx, bz = b.end.x - b.start.x, b.end.z - b.start.z
    cross = ax * bz - az * bx
    if abs(cross) < 1e-12 * math.hypot(ax, az) * math.hypot(bx, bz):
        return []
    t = ((b.start.x - a.start.x) * bz - (b.start.z - a.start.z) * bx) / cross
    return [Point(a.start.x + t * ax, a.start.z + t * az)]


def _line_circle(line: Line, arc: Arc) -> list[Point]:
    dx, dz = line.end.x - line.start.x, line.end.z - line.start.z
    length = math.hypot(dx, dz)
    dx, dz = dx / length, dz / length
    along = (arc.centre.x - line.start.x) * dx + (arc.centre.z - line.start.z) * dz
    foot = Point(line.start.x + along * dx, line.start.z + along * dz)
    half = arc.radius ** 2 - distance(foot, arc.centre) ** 2
    if half < -2 * arc.radius * JOIN:
        return []
    half = math.sqrt(max(half, 0.0))  # a tangent line touches at one point
    return [Point(foot.x + half * dx, foot.z + half * dz), Point(foot.x - half * dx, foot.z - half * dz)]


def _circle_circle(a: Arc, b: Arc) -> list[Point]:
    apart = distance(a.centre, b.centre)
    if apart == 0 or apart > a.radius + b.radius + JOIN or apart < abs(a.radius - b.radius) - JOIN:
        return []
    along = (apart ** 2 + a.radius ** 2 - b.radius ** 2) / (2 * apart)
    half = math.sqrt(max(a.radius ** 2 - along ** 2, 0.0))
    ux, uz = (b.centre.x - a.centre.x) / apart, (b.centre.z - a.centre.z) / apart
    foot = Point(a.centre.x + along * ux, a.centre.z + along * uz)
    return [Point(foot.x - half * uz, foot.z + half * ux), Point(foot.x + half * uz, foot.z - half * ux)]


def _meet(before: Segment, after: Segment, near: Point) -> Point | None:
    """Where the two segments, each extended along its own line or circle, meet nearest to `near`."""
    if isinstance(before, Line) and isinstance(after, Line):
        points = _line_line(before, after)
    elif isinstance(before, Line):
        points = _line_circle(before, after)
    elif isinstance(after, Line):
        points = _line_circle(after, before)
    else:
        points = _circle_circle(before, after)
    return min(points, key=lambda point: distance(point, near), default=None)


def _with_end(segment: Segment, end: Point) -> Segment:
    return Line(segment.start, end) if isinstance(segment, Line) else Arc(
        segment.start, end, segment.centre, segment.clockwise)


def _with_start(segment: Segment, start: Point) -> Segment:
    return Line(start, segment.end) if isinstance(segment, Line) else Arc(
        start, segment.end, segment.centre, segment.clockwise)


def merge_short(contour: Contour, minimum: float) -> tuple[Contour, int]:
    """Remove every segment shorter than `minimum` (mm). Returns the contour and how many went.

    A short segment between two others is replaced by extending its neighbours, each along its
    own line or circle, to where they meet: a tiny corner break becomes the sharp corner, and
    the neighbours keep their diameters and radii. A short segment at either end is dropped.
    Refused when the neighbours do not meet within `minimum` of the short segment.
    """
    segments = list(contour)
    removed = 0
    while True:
        index = next((i for i, s in enumerate(segments) if s.length < minimum * (1 - 1e-9)), None)
        if index is None:
            return Contour(segments), removed
        short = segments[index]
        if len(segments) == 1:
            raise ContourError(f"the only segment, a {short.describe()}, is shorter than {minimum:.4f} mm", 0)
        if index == 0 or index == len(segments) - 1:
            del segments[index]
        else:
            before, after = segments[index - 1], segments[index + 1]
            corner = _meet(before, after, short.middle)
            if corner is None or distance(corner, short.middle) > minimum:
                raise ContourError(
                    f"segment {index + 1}, a {short.describe()}, is shorter than {minimum:.4f} mm "
                    "and its neighbours do not meet close by", index)
            segments[index - 1:index + 2] = [_with_end(before, corner), _with_start(after, corner)]
        removed += 1


def absorb_short(path: Contour, minimum: float) -> Contour:
    """A tool's path with no segment shorter than `minimum` (mm): its neighbours meet where its middle was.

    For the slivers a path beside a contour has where two segments are not quite tangent. Their neighbours
    need not meet if carried on, so `merge_short` cannot take them out. The path moves by under half the
    minimum, and its two ends stay.
    """
    def between(segment: Segment, start: Point, end: Point) -> Segment:
        if isinstance(segment, Line) or (start == segment.start and end == segment.end):
            return Line(start, end) if isinstance(segment, Line) else segment
        try:
            return Arc.through(start, segment.middle, end)
        except ContourError:
            return Line(start, end)

    segments = list(path)
    while len(segments) > 1:
        index = min(range(len(segments)), key=lambda i: segments[i].length)
        short = segments[index]
        if short.length >= minimum * (1 - 1e-9):
            break
        at = short.start if index == 0 else short.end if index == len(segments) - 1 else short.middle
        if index > 0:
            before = segments[index - 1]
            segments[index - 1] = between(before, before.start, at)
        if index < len(segments) - 1:
            after = segments[index + 1]
            segments[index + 1] = between(after, at, after.end)
        del segments[index]
    return Contour(segments)


def prepare(contour: Contour, minimum: float, largest_degrees: float) -> tuple[Contour, int]:
    """Split long arcs, then remove short segments. Returns the contour and how many were removed."""
    return merge_short(split_arcs(contour, largest_degrees), minimum)
