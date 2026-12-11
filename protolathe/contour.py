# SPDX-License-Identifier: LGPL-2.0-or-later
"""The lines and arcs of a turned profile.

Lathe frame, mm: x is the radius, z the spindle axis. Directions are given in the control's
view of the part: seen from above, +Z to the right and +X toward the viewer's feet.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import NamedTuple

JOIN = 1e-6  # mm: points closer than this are the same point


class Point(NamedTuple):
    x: float
    z: float


def distance(a: Point, b: Point) -> float:
    return math.hypot(a.x - b.x, a.z - b.z)


class ContourError(ValueError):
    """A contour that cannot be made into a program. `index` is the segment at fault."""

    def __init__(self, message: str, index: int | None = None):
        super().__init__(message)
        self.index = index


def _view_angle(centre: Point, point: Point) -> float:
    """Angle of the point about the centre in the lathe view, counter-clockwise from +Z."""
    return math.atan2(centre.x - point.x, point.z - centre.z)


@dataclass(frozen=True)
class Line:
    start: Point
    end: Point

    @property
    def length(self) -> float:
        return distance(self.start, self.end)

    @property
    def middle(self) -> Point:
        return Point((self.start.x + self.end.x) / 2, (self.start.z + self.end.z) / 2)

    def reversed(self) -> Line:
        return Line(self.end, self.start)

    def describe(self) -> str:
        return f"line from {_place(self.start)} to {_place(self.end)}"


@dataclass(frozen=True)
class Arc:
    """A circular arc from start to end about centre, clockwise or not in the lathe view."""

    start: Point
    end: Point
    centre: Point
    clockwise: bool

    @classmethod
    def through(cls, start: Point, middle: Point, end: Point) -> Arc:
        """The arc from start to end that passes through middle.

        Centre and direction come from the three points alone, so no CAD orientation flag can
        get the direction wrong.
        """
        ax, az = start
        bx, bz = middle
        cx, cz = end
        turn = (bx - ax) * (cz - bz) - (bz - az) * (cx - bx)
        scale = max(distance(start, middle), distance(middle, end), distance(start, end))
        if scale == 0 or abs(turn) < 1e-12 * scale * scale:
            raise ContourError(f"three points on a straight line near {_place(middle)} make no arc")
        d = 2 * (ax * (bz - cz) + bx * (cz - az) + cx * (az - bz))
        a2, b2, c2 = ax * ax + az * az, bx * bx + bz * bz, cx * cx + cz * cz
        centre = Point((a2 * (bz - cz) + b2 * (cz - az) + c2 * (az - bz)) / d,
                       (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d)
        # In the lathe view +Z is right and +X is down, so a positive turn in (x, z) is
        # counter-clockwise on the screen.
        return cls(start, end, centre, clockwise=turn < 0)

    @property
    def radius(self) -> float:
        return distance(self.centre, self.start)

    @property
    def sweep(self) -> float:
        """Angle travelled from start to end, in radians, over 0 and up to a full turn."""
        begin, finish = _view_angle(self.centre, self.start), _view_angle(self.centre, self.end)
        swept = (begin - finish if self.clockwise else finish - begin) % math.tau
        return swept if swept > 1e-12 else math.tau

    @property
    def length(self) -> float:
        return self.radius * self.sweep

    def point_at(self, swept: float) -> Point:
        """The point reached after travelling the given angle from the start."""
        begin = _view_angle(self.centre, self.start)
        angle = begin - swept if self.clockwise else begin + swept
        radius = self.radius
        return Point(self.centre.x - radius * math.sin(angle), self.centre.z + radius * math.cos(angle))

    @property
    def middle(self) -> Point:
        return self.point_at(self.sweep / 2)

    def reversed(self) -> Arc:
        return Arc(self.end, self.start, self.centre, not self.clockwise)

    def describe(self) -> str:
        return f"R{self.radius:.4f} arc from {_place(self.start)} to {_place(self.end)}"


Segment = Line | Arc


def _place(point: Point) -> str:
    return f"radius {point.x:.4f} Z{point.z:.4f} mm"


class Contour:
    """Connected lines and arcs, in cutting order."""

    def __init__(self, segments: Sequence[Segment]):
        self.segments: tuple[Segment, ...] = tuple(segments)
        if not self.segments:
            raise ContourError("a contour needs at least one line or arc")
        for index, segment in enumerate(self.segments):
            if distance(segment.start, segment.end) <= JOIN:
                raise ContourError(f"segment {index + 1} has no length at {_place(segment.start)}", index)
            if isinstance(segment, Arc) and abs(distance(segment.centre, segment.end) - segment.radius) > JOIN:
                raise ContourError(
                    f"segment {index + 1}: the ends of the {segment.describe()} are at different "
                    "distances from its centre", index)
            if index and distance(self.segments[index - 1].end, segment.start) > JOIN:
                raise ContourError(
                    f"segment {index + 1} does not start where segment {index} ends, at "
                    f"{_place(self.segments[index - 1].end)}", index)

    @property
    def start(self) -> Point:
        return self.segments[0].start

    @property
    def end(self) -> Point:
        return self.segments[-1].end

    def __len__(self) -> int:
        return len(self.segments)

    def __iter__(self) -> Iterator[Segment]:
        return iter(self.segments)

    def __getitem__(self, index: int) -> Segment:
        return self.segments[index]

    def reversed(self) -> Contour:
        return Contour([segment.reversed() for segment in reversed(self.segments)])
