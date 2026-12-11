# SPDX-License-Identifier: LGPL-2.0-or-later
"""Round a contour to the control's decimals without breaking it.

Every vertex is rounded once, in program units (X as a diameter), so neighbouring blocks
share identical end points and the control's events stay connective. Each arc's centre is
then recomputed for its rounded ends, keeping the model radius.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .contour import Arc, Contour, ContourError
from .machine import Machine


@dataclass(frozen=True)
class Move:
    """One feed block. `x` is the end diameter and `z` the end Z, rounded, in program units.

    For an arc, `i` and `k` are the centre minus the rounded start, as radius and Z increments.
    """

    kind: str  # "line", "cw" or "ccw", as seen in the lathe view
    x: float
    z: float
    i: float = 0.0
    k: float = 0.0


@dataclass(frozen=True)
class RoundedContour:
    start: tuple[float, float]  # diameter, Z
    moves: tuple[Move, ...]


def _rounded(value: float, decimals: int) -> float:
    return round(value, decimals) + 0.0  # + 0.0 turns -0.0 into 0.0


def round_contour(contour: Contour, machine: Machine) -> RoundedContour:
    """Round a prepared contour (see arcs.prepare) into feed blocks for the machine."""
    scale, decimals, limit = machine.per_mm, machine.decimals, machine.limit
    largest = math.radians(machine.maximum_arc_degrees) + 1e-9

    def vertex(point) -> tuple[float, float]:
        return _rounded(2 * point.x * scale, decimals), _rounded(point.z * scale, decimals)

    def check(index: int, *values: float) -> None:
        if any(abs(value) > limit for value in values):
            raise ContourError(
                f"segment {index + 1}, a {contour[index].describe()}, needs a number beyond "
                f"{limit} {machine.units}", index)

    start = vertex(contour.start)
    check(0, *start)
    at, moves = start, []
    for index, segment in enumerate(contour):
        end = vertex(segment.end)
        if end == at:
            raise ContourError(
                f"segment {index + 1}, a {segment.describe()}, has no length after rounding", index)
        check(index, *end)
        if not isinstance(segment, Arc):
            moves.append(Move("line", *end))
        else:
            if segment.sweep > largest:
                raise ContourError(
                    f"segment {index + 1}, a {segment.describe()}, sweeps more than "
                    f"{machine.maximum_arc_degrees:g} degrees", index)
            # Work in (radius, Z) of the rounded ends. The centre lies on the perpendicular
            # bisector of the chord, at the model radius; of the two such points, the one
            # next to the model centre. A chord rounded to longer than the diameter (a half
            # circle) puts the centre on the chord.
            sx, sz, ex, ez = at[0] / 2, at[1], end[0] / 2, end[1]
            radius = segment.radius * scale
            half_x, half_z = (ex - sx) / 2, (ez - sz) / 2
            half = math.hypot(half_x, half_z)
            height = math.sqrt(max(radius * radius - half * half, 0.0))
            mid_x, mid_z = sx + half_x, sz + half_z
            normal_x, normal_z = -half_z / half, half_x / half
            model_x, model_z = segment.centre.x * scale, segment.centre.z * scale
            centre = min(
                ((mid_x + side * height * normal_x, mid_z + side * height * normal_z) for side in (1, -1)),
                key=lambda c: math.hypot(c[0] - model_x, c[1] - model_z))
            i, k = _rounded(centre[0] - sx, decimals), _rounded(centre[1] - sz, decimals)
            if i == 0 and k == 0:
                raise ContourError(
                    f"segment {index + 1}, a {segment.describe()}, has no radius after rounding", index)
            check(index, i, k)
            moves.append(Move("cw" if segment.clockwise else "ccw", *end, i, k))
        at = end
    return RoundedContour(start, tuple(moves))
