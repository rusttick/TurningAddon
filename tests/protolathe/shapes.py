# SPDX-License-Identifier: LGPL-2.0-or-later
"""Contours shared by the tests. Dimensions in inches, as on the machine-test drawings."""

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
