# SPDX-License-Identifier: LGPL-2.0-or-later
"""What an insert's outline can cut: how steeply it may go down into the part, and come up out of it.

Points are (x, z) about the centre of the nose, mm: x away from the part, +z toward the tailstock.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

from .contour import Arc, Contour

FREE_ANGLE = 2.0  # degrees kept between the trailing edge and the part (Sandvik, external turning)
STEEPEST = 70.0  # degrees: the steepest way down planned for any insert
FITS = 1e-3  # mm: an outline point this far under a line still counts as on it


def _steepest(points: Sequence[tuple[float, float]], nose: float) -> float:
    """The steepest line, in degrees, that touches the nose from below with every point on or above it.

    The line climbs toward +z. 90 is a wall.
    """
    def clear(angle: float) -> bool:
        c, s = math.cos(angle), math.sin(angle)
        return all(x * c - z * s >= -nose - FITS for x, z in points)

    if clear(math.pi / 2):
        return 90.0
    low, high = 0.0, math.pi / 2
    for _ in range(50):
        middle = (low + high) / 2
        low, high = (middle, high) if clear(middle) else (low, middle)
    return math.degrees(low)


def way_down(points: Iterable[tuple[float, float]], nose: float) -> float:
    """The steepest surface, in degrees, the insert follows going down toward the chuck: its trailing edge."""
    return _steepest([*points], nose)


def way_up(points: Iterable[tuple[float, float]], nose: float) -> float:
    """The steepest surface it follows climbing toward the chuck: 90 for one that cuts square shoulders."""
    return _steepest([(x, -z) for x, z in points], nose)


def steepest_descent(contour: Contour, inside: bool = False) -> float:
    """The steepest way down, in degrees, along a contour cut toward the chuck. 0 if it only climbs."""
    worst = 0.0
    for segment in contour:
        headings = [segment.heading(), segment.heading(at_end=True)]
        if isinstance(segment, Arc):
            headings += [_heading_at(segment, step / 8) for step in range(1, 8)]
        for dx, dz in headings:
            down = dx if inside else -dx
            if down > 1e-9:
                worst = max(worst, math.degrees(math.atan2(down, max(-dz, 0.0))))
    return worst


def _heading_at(arc: Arc, part: float) -> tuple[float, float]:
    point = arc.point_at(arc.sweep * part)
    rx, rz = (point.x - arc.centre.x) / arc.radius, (point.z - arc.centre.z) / arc.radius
    ahead = arc.point_at(arc.sweep * part + 1e-6)
    dx, dz = ahead.x - point.x, ahead.z - point.z
    along = 1 if (-rz * dx + rx * dz) > 0 else -1
    return -rz * along, rx * along
