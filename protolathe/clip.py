# SPDX-License-Identifier: LGPL-2.0-or-later
"""Cut a contour down to an operation's limits: a radius range and a Z range."""

from __future__ import annotations

import itertools
import math

from .contour import JOIN, Arc, Contour, ContourError, Line, Point, Segment, _view_angle, distance

EDGE = 1e-6  # mm: a point this far outside a limit still counts as on it


def _crossings(segment: Segment, limits: tuple[float, float, float, float]) -> list[float]:
    """Where the segment crosses a limit, as fractions of its length strictly between 0 and 1."""
    x_min, x_max, z_min, z_max = limits
    found = []
    if isinstance(segment, Line):
        for start, end, values in ((segment.start.x, segment.end.x, (x_min, x_max)),
                                   (segment.start.z, segment.end.z, (z_min, z_max))):
            if abs(end - start) > JOIN:
                found.extend((value - start) / (end - start) for value in values)
    else:
        radius, begin, sweep = segment.radius, _view_angle(segment.centre, segment.start), segment.sweep
        angles = []
        for value in (x_min, x_max):  # x = centre.x - radius * sin(angle)
            sine = (segment.centre.x - value) / radius
            if abs(sine) <= 1:
                angles.extend((math.asin(sine), math.pi - math.asin(sine)))
        for value in (z_min, z_max):  # z = centre.z + radius * cos(angle)
            cosine = (value - segment.centre.z) / radius
            if abs(cosine) <= 1:
                angles.extend((math.acos(cosine), -math.acos(cosine)))
        for angle in angles:
            swept = (begin - angle if segment.clockwise else angle - begin) % math.tau
            found.append(swept / sweep)
    close = 2 * EDGE / segment.length  # a limit that close to an end leaves the segment whole
    return sorted({fraction for fraction in found if close < fraction < 1 - close})


def _point(segment: Segment, fraction: float) -> Point:
    if isinstance(segment, Line):
        return Point(segment.start.x + fraction * (segment.end.x - segment.start.x),
                     segment.start.z + fraction * (segment.end.z - segment.start.z))
    return segment.point_at(fraction * segment.sweep)


def stretches(contour: Contour, x_min: float, x_max: float, z_min: float, z_max: float) -> list[Contour]:
    """Every stretch of the contour inside the limits (radius x and Z, mm; the limits included), in order."""
    limits = (x_min, x_max, z_min, z_max)

    def inside(point: Point) -> bool:
        return x_min - EDGE <= point.x <= x_max + EDGE and z_min - EDGE <= point.z <= z_max + EDGE

    runs: list[list[Segment]] = []
    joined = False  # the last piece kept ends where the next piece starts
    for segment in contour:
        fractions = [0.0, *_crossings(segment, limits), 1.0]
        for first, last in itertools.pairwise(fractions):
            if not inside(_point(segment, (first + last) / 2)):
                joined = False
                continue
            start = segment.start if first == 0 else _point(segment, first)
            end = segment.end if last == 1 else _point(segment, last)
            if distance(start, end) <= JOIN:
                continue
            piece = Line(start, end) if isinstance(segment, Line) else Arc(
                start, end, segment.centre, segment.clockwise)
            if joined:
                runs[-1].append(piece)
            else:
                runs.append([piece])
            joined = True
    return [Contour(run) for run in runs]


def clip(contour: Contour, x_min: float, x_max: float, z_min: float, z_max: float) -> Contour:
    """The one stretch of the contour inside the limits.

    The limits must leave one connected stretch: it is cut in one pass. Raises ContourError when
    nothing is left or when the contour leaves the limits and comes back.
    """
    runs = stretches(contour, x_min, x_max, z_min, z_max)
    if not runs:
        raise ContourError("the limits leave nothing of the contour to cut")
    if len(runs) > 1:
        gap = runs[0].end
        raise ContourError(
            f"the limits leave {len(runs)} separate stretches of the contour; the first ends at "
            f"radius {gap.x:.4f} Z{gap.z:.4f} mm")
    return runs[0]


def without_undercut_end(contour: Contour, z_min: float, outside: bool) -> Contour:
    """The contour less a last face that lies on the depth limit and looks toward the chuck.

    A limit set at the edge of a square relief touches the relief's near wall. A tool cutting
    toward the chuck cannot face that wall: the cut ends at the edge.
    """
    last = contour[-1]
    if len(contour) > 1 and isinstance(last, Line) and max(
            abs(last.start.z - z_min), abs(last.end.z - z_min)) <= EDGE and (last.end.x < last.start.x) == outside:
        return Contour(contour.segments[:-1])
    return contour
