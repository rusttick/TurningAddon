# SPDX-License-Identifier: LGPL-2.0-or-later
"""Contours shared by the tests. Dimensions in inches, as on the machine-test drawings."""

import itertools
import math
from pathlib import Path

from protolathe.contour import Arc, Contour, Line, Point

IN = 25.4
HERE = Path(__file__).parent


def P(x: float, z: float) -> Point:
    """A point from a radius and a Z in inches."""
    return Point(x * IN, z * IN)


def quarter(start: Point, end: Point, centre: Point) -> Arc:
    """The short arc from start to end about centre, built from three points."""
    sx, sz = start.x - centre.x, start.z - centre.z
    ex, ez = end.x - centre.x, end.z - centre.z
    radius = math.hypot(sx, sz)
    scale = radius / math.hypot(sx + ex, sz + ez)
    return Arc.through(start, Point(centre.x + (sx + ex) * scale, centre.z + (sz + ez) * scale), end)


def c2_part() -> Contour:
    """Machine test C2 and fixture c2_profile: face, convex R0.2, X1.0, concave R0.2, X1.4."""
    return Contour([
        Line(P(0, 0), P(0.3, 0)),
        quarter(P(0.3, 0), P(0.5, -0.2), P(0.3, -0.2)),
        Line(P(0.5, -0.2), P(0.5, -0.7)),
        quarter(P(0.5, -0.7), P(0.7, -0.9), P(0.7, -0.7)),
        Line(P(0.7, -0.9), P(0.7, -1.2)),
    ])


def c2_path() -> Contour:
    """The C2 part with the lead-in the machine test used: feed along the axis from Z0.1."""
    return Contour([Line(P(0, 0.1), P(0, 0)), *c2_part()])


def machine_program(name: str) -> str:
    return (HERE / "machine" / name).read_bytes().decode("ascii")


def lines(*points: Point) -> list[Line]:
    return [Line(a, b) for a, b in itertools.pairwise(points)]


def thread_od_part() -> Contour:
    """Fixture thread_od: 1-8 thread blank, 45 degree relief entry, R0.03 corner, shoulder, X1.25."""
    major = 0.9905 / 2
    return Contour([
        *lines(P(0, 0), P(major - 0.07, 0), P(major, -0.07), P(major, -1.0), P(0.41, -1.0 - (major - 0.41)),
               P(0.41, -1.345)),
        quarter(P(0.41, -1.345), P(0.44, -1.375), P(0.44, -1.345)),
        *lines(P(0.44, -1.375), P(0.625, -1.375), P(0.625, -1.9))])


def bushing_inside() -> Contour:
    """Fixture bushing_bore, inside: mouth chamfer, counterbore, R0.03 floor fillet, floor, bore."""
    return Contour([
        *lines(P(0.52, 0), P(0.5, -0.02), P(0.5, -0.37)),
        quarter(P(0.5, -0.37), P(0.47, -0.4), P(0.47, -0.37)),
        *lines(P(0.47, -0.4), P(0.375, -0.4), P(0.375, -1.25))])


def ball_knob_part() -> Contour:
    """Fixture ball_knob: an R0.5 ball round to an X0.4 neck, an R0.1 fillet, a face and X1.2."""
    back = -0.5 - math.sqrt(0.5 ** 2 - 0.2 ** 2)
    return Contour([
        Arc.through(P(0, 0), P(0.5, -0.5), P(0.2, back)),
        Line(P(0.2, back), P(0.2, -1.4)),
        quarter(P(0.2, -1.4), P(0.3, -1.5), P(0.3, -1.4)),
        *lines(P(0.3, -1.5), P(0.6, -1.5), P(0.6, -1.9))])


def gap(point: Point, contour: Contour) -> float:
    """Shortest distance from a point to a contour."""
    best = math.inf
    for segment in contour:
        if isinstance(segment, Line):
            dx, dz = segment.end.x - segment.start.x, segment.end.z - segment.start.z
            along = ((point.x - segment.start.x) * dx + (point.z - segment.start.z) * dz) / (dx * dx + dz * dz)
            along = min(1.0, max(0.0, along))
            near = Point(segment.start.x + along * dx, segment.start.z + along * dz)
        else:
            turn = math.atan2(segment.centre.x - point.x, point.z - segment.centre.z)
            begin = math.atan2(segment.centre.x - segment.start.x, segment.start.z - segment.centre.z)
            swept = (begin - turn if segment.clockwise else turn - begin) % math.tau
            if swept <= segment.sweep:
                near = segment.point_at(swept)
            else:
                near = min((segment.start, segment.end), key=lambda end: math.hypot(end.x - point.x, end.z - point.z))
        best = min(best, math.hypot(near.x - point.x, near.z - point.z))
    return best


def samples(contour: Contour, each: int = 9) -> list[Point]:
    """Points along a contour: the ends of every segment and some between."""
    points = []
    for segment in contour:
        for step in range(each + 1):
            fraction = step / each
            if isinstance(segment, Line):
                points.append(Point(segment.start.x + fraction * (segment.end.x - segment.start.x),
                                    segment.start.z + fraction * (segment.end.z - segment.start.z)))
            else:
                points.append(segment.point_at(fraction * segment.sweep))
    return points
