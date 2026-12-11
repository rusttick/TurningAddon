# SPDX-License-Identifier: LGPL-2.0-or-later
"""The closed outline of a turned part's half section, and the contours cut from it.

The outline is the boundary of the material in the half-plane X >= 0: the part's surfaces,
plus a stretch of the spindle axis where the part is solid there.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .contour import JOIN, Arc, Contour, ContourError, Line, Point, Segment, distance

FIT = 1e-4  # mm: neighbours within this of one line or circle are joined


@dataclass(frozen=True)
class Profile:
    """The two contours a lathe can reach from the front of the part.

    `outside` runs from the innermost point of the front face, out and along the OD, to the
    outermost point of the back. `inside` runs from that same front point down the bore to its
    bottom or to the back; it is None for a part with no bore.
    """

    outside: Contour
    inside: Contour | None


def _joined(a: Segment, b: Segment, fit: float) -> Segment | None:
    """One segment for two neighbours on the same line or circle, or None.

    The joined segment runs from a's start to b's end; the point where the two met, and the
    middle of each, must lie within `fit` of it.
    """
    if isinstance(a, Line) and isinstance(b, Line):
        dx, dz = b.end.x - a.start.x, b.end.z - a.start.z
        length = math.hypot(dx, dz)
        along = ((a.end.x - a.start.x) * dx + (a.end.z - a.start.z) * dz) / length if length else 0.0
        off = abs((a.end.x - a.start.x) * dz - (a.end.z - a.start.z) * dx) / length if length else 0.0
        return Line(a.start, b.end) if 0 < along < length and off <= fit else None
    if isinstance(a, Arc) and isinstance(b, Arc) and a.clockwise == b.clockwise and a.sweep + b.sweep < 6.2:
        try:
            whole = Arc.through(a.start, a.end, b.end)
        except ContourError:
            return None
        on_it = all(abs(distance(point, whole.centre) - whole.radius) <= fit for point in (a.middle, b.middle))
        return whole if on_it and whole.clockwise == a.clockwise else None
    return None


def join_same(segments: Sequence[Segment], closed: bool = False, fit: float = FIT) -> list[Segment]:
    """Join neighbours that lie on the same line or the same circle: one model edge, one segment.

    CAD kernels cut edges at seams and where features meet. With `closed`, the last segment is
    a neighbour of the first.
    """
    segments = list(segments)
    if closed and len(segments) > 1:
        # Start the walk at a real corner, so a pair split across the ends is joined too.
        corner = next((i for i in range(len(segments)) if _joined(segments[i - 1], segments[i], fit) is None), None)
        if corner is None:
            raise ContourError("the outline is a single line or circle")
        segments = segments[corner:] + segments[:corner]
    out: list[Segment] = []
    for segment in segments:
        joined = _joined(out[-1], segment, fit) if out else None
        if joined is None:
            out.append(segment)
        else:
            out[-1] = joined
    return out


def _on_axis(segment: Segment) -> bool:
    return isinstance(segment, Line) and abs(segment.start.x) <= JOIN and abs(segment.end.x) <= JOIN


def split_loop(loop: Sequence[Segment]) -> Profile:
    """Divide a closed outline into the outside and inside contours, both starting at the front."""
    loop = list(loop)
    count = len(loop)
    if count < 3:
        raise ContourError("an outline needs at least three segments")
    for index, segment in enumerate(loop):
        if distance(loop[index - 1].end, segment.start) > JOIN:
            raise ContourError(f"the outline is open before segment {index + 1}", index)

    starts = [segment.start for segment in loop]
    front = max(point.z for point in starts)
    back = min(point.z for point in starts)

    def corner(z: float, pick) -> int:
        return pick((i for i in range(count) if abs(starts[i].z - z) <= JOIN), key=lambda i: starts[i].x)

    front_inner, back_outer, back_inner = corner(front, min), corner(back, max), corner(back, min)

    # Two ways round from the front inner corner to the back outer corner.
    forward = [loop[(front_inner + i) % count] for i in range((back_outer - front_inner) % count)]
    backward = [loop[(front_inner - 1 - i) % count].reversed() for i in range((front_inner - back_outer) % count)]

    def passes(path: list[Segment], point: Point) -> bool:
        return any(distance(segment.end, point) <= JOIN for segment in path[:-1])

    inner_point = starts[back_inner]
    if back_inner != back_outer:
        outside, other = (backward, forward) if passes(forward, inner_point) else (forward, backward)
    else:  # the back is a single point: the outside is the way round that reaches further out
        reach = [max((max(s.start.x, s.end.x) for s in path), default=0.0) for path in (forward, backward)]
        outside, other = (forward, backward) if reach[0] >= reach[1] else (backward, forward)
    if not outside:
        raise ContourError("the outline has no outside contour")

    inside: list[Segment] = []
    for segment in other:
        if _on_axis(segment) or distance(segment.start, inner_point) <= JOIN:
            break
        inside.append(segment)
    return Profile(Contour(outside), Contour(inside) if inside else None)
