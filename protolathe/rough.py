# SPDX-License-Identifier: LGPL-2.0-or-later
"""Roughing and facing, planned as the surfaces each pass leaves.

A pass is a contour of part surface, like a finishing cut: the control, or the display, puts the
nose beside it. Straight passes therefore read as the diameter or the face they cut. Lengths are mm
and x is the radius.

The part is taken as a height over Z: how far out its surface stands, with the stock to leave on it.
Where the insert's trailing edge cannot follow the surface down, the height is filled in to what it
can follow. A pass runs wherever that height is under its own and the stock stands over it: the stock is
a bar's radius, or whatever earlier operations left of it (see stock.py).
"""

from __future__ import annotations

import itertools
import math
from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass

from .contour import JOIN, Arc, Contour, Line, Point

ON = 1e-5  # mm: a height this far over a pass still counts as under it
GRID = 0.05  # mm: how finely Z is searched; the ends found are then refined
SHORTEST = 0.05  # mm: no pass has a shorter piece
WORTH_TELLING = 0.05  # mm: material left under this depth is not reported
SKIM = 0.02  # mm: stock that stands less than this over a pass is not worth the pass
NOTHING = -math.inf


@dataclass(frozen=True)
class Left:
    """Material a plan leaves beyond what it was asked to: where, and how deep at most."""

    front: float
    back: float
    depth: float


@dataclass(frozen=True)
class Pass:
    """One cut: the surface it leaves, lead and pull-off included, and whether it starts in a recess."""

    surface: Contour
    recess: bool = False


@dataclass(frozen=True)
class Plan:
    passes: tuple[Pass, ...]
    left: tuple[Left, ...] = ()


class Bar:
    """Stock that is a plain bar: the same radius at every Z. Any other stock is a stock.Stock."""

    def __init__(self, radius: float):
        self.radius = radius

    def outer(self, back: float, front: float | None = None) -> float:
        return self.radius

    def breaks(self) -> list[float]:
        return []


def _standing(stock, front: float, back: float, level: float, gap: float) -> list[tuple[float, float]]:
    """The stretches of Z between two depths, front first, where the stock stands over a level: (front, back).

    Stretches with less than `gap` of air between them are one: the tool has no room to come down there.
    """
    if isinstance(stock, Bar):
        return [(front, back)] if stock.radius > level + SKIM else []
    count = max(1, math.ceil((front - back) / GRID))
    zs = {back + (front - back) * step / count for step in range(count + 1)}
    for z in stock.breaks():
        zs.update(near for near in (z - 2 * ON, z + 2 * ON) if back < near < front)
    zs = sorted(zs)
    stands = [stock.outer(z) > level + SKIM for z in zs]

    def edge(inside: float, outside: float) -> float:
        for _ in range(24):
            middle = (inside + outside) / 2
            inside, outside = (middle, outside) if stock.outer(middle) > level + SKIM else (inside, middle)
        return inside

    found, start = [], None
    for index, over in enumerate(stands):
        if over and start is None:
            start = zs[index] if index == 0 else edge(zs[index], zs[index - 1])
        elif not over and start is not None:
            found.append((edge(zs[index - 1], zs[index]), start))
            start = None
    if start is not None:
        found.append((zs[-1], start))
    merged: list[tuple[float, float]] = []
    for stretch_front, stretch_back in reversed(found):
        if merged and merged[-1][1] - stretch_front < gap:
            stretch_front = merged.pop()[0]
        merged.append((stretch_front, stretch_back))
    return [(a, b) for a, b in merged if a - b >= SHORTEST]


def _ahead(stock, front: float, clear: float, room: float) -> float:
    """How far out the stock stands where the nose would come down in front of a Z: from `clear` to `room` before it.

    Nearer than `clear` the nose does not come. A cut that ended at that Z left its wall there, leaning forward by
    the insert's end clearance, and that is the next cut's to take.
    """
    return stock.outer(front + max(clear, 10 * ON), front + room)


def _air(stock, front: float, clear: float, room: float, level: float) -> bool:
    """True when nothing stands over a level where the nose would come straight down in front of a Z."""
    return not isinstance(stock, Bar) and _ahead(stock, front, clear, room) <= level + SKIM


class Height:
    """The part's surface with `leave` on it, as a height over Z."""

    def __init__(self, contour: Contour, leave: float = 0.0, filled: Sequence[tuple[float, float, float]] = ()):
        self.leave = leave
        self.filled = tuple(filled)  # (back, front, height): what another operation cuts
        self.pieces: list[tuple[float, float, object]] = []  # back, front, height over Z
        self.supports: list[tuple] = []  # what a straight edge can rest on: see rays()
        points = [contour.start, *(segment.end for segment in contour)]
        for point in points:
            self._circle(point, leave, point.z - leave, point.z + leave)
            self.supports.append((point, leave, None))
        for segment in contour:
            if isinstance(segment, Arc):
                self._arc(segment)
            elif abs(segment.end.z - segment.start.z) > JOIN:
                self._line(segment)
        self.back = min(point.z for point in points) - leave
        self.front = max(point.z for point in points) + leave

    def _circle(self, centre: Point, radius: float, back: float, front: float, upper: bool = True) -> None:
        sign = 1 if upper else -1
        self.pieces.append((back, front, lambda z: centre.x + sign * math.sqrt(
            max(0.0, radius * radius - (z - centre.z) ** 2))))

    def _line(self, line: Line) -> None:
        slope = (line.end.x - line.start.x) / (line.end.z - line.start.z)
        steep = math.hypot(1.0, slope)
        back, front = sorted((line.start.z, line.end.z))
        shift, rise = -self.leave * slope / steep, self.leave * steep
        self.pieces.append((back + shift, front + shift,
                            lambda z: line.start.x + slope * (z - line.start.z) + rise))

    def _arc(self, arc: Arc) -> None:
        outward = arc.clockwise  # its centre is in the part: a convex corner
        radius = arc.radius + (self.leave if outward else -self.leave)
        if radius <= JOIN:
            return  # an inside radius the stock to leave fills
        # Only the half that faces away from the axis (outward) or toward it can be a surface seen from outside.
        ends = [0.0, arc.sweep]
        for z in (arc.centre.z - arc.radius, arc.centre.z + arc.radius):
            at = arc.travel(Point(arc.centre.x, z))
            if 1e-9 < at < arc.sweep - 1e-9:
                ends.append(at)
        for first, last in itertools.pairwise(sorted(ends)):
            middle = arc.point_at((first + last) / 2)
            if (middle.x > arc.centre.x) != outward:
                continue
            scale = radius / arc.radius
            zs = [arc.centre.z + (arc.point_at(at).z - arc.centre.z) * scale for at in (first, last)]
            self._circle(arc.centre, radius, min(zs), max(zs), upper=outward)
            if outward:
                self.supports.append((arc.centre, radius, (min(zs), max(zs))))

    def at(self, z: float) -> float:
        """How far out the surface stands at z, or minus infinity where there is no part."""
        best = NOTHING
        for back, front, height in self.pieces:
            if back - 1e-12 <= z <= front + 1e-12:
                best = max(best, height(z))
        for back, front, height in self.filled:
            if back <= z <= front:
                best = max(best, height)
        return best

    def breaks(self) -> list[float]:
        """The depths where the height can jump or turn."""
        return [z for back, front, _ in self.pieces for z in (back, front)] + [
            z for back, front, _ in self.filled for z in (back, front)]

    def rays(self, slope: float) -> list[tuple[float, float]]:
        """Where an edge climbing toward +z at `slope` rests on the surface: (z it rests at, its height at z 0)."""
        steep = math.hypot(1.0, slope)
        found = []
        for centre, radius, span in self.supports:
            touch = centre.z - radius * slope / steep
            if span is None or span[0] <= touch <= span[1]:
                found.append((touch, centre.x - slope * centre.z + radius * steep))
        found += [(back, height - slope * back) for back, _, height in self.filled]
        return found


class Reachable:
    """A height with the places the insert cannot follow filled in, down toward the chuck and up from it."""

    def __init__(self, height: Height, down: float, up: float = 90.0, ramp: float = 0.0,
                 solid: tuple[float, float] | None = None):
        """`down` and `up` are the steepest surfaces it follows, in degrees; down 0 stays out of every recess.

        `ramp` is how steeply it goes into material that stands in front of where it may start:
        `solid`, that material's (back, height).
        """
        self.height = height
        self.down = math.tan(math.radians(down))
        self.ramp = math.tan(math.radians(max(down, ramp)))
        self._down = [(touch, level, self.down) for touch, level in height.rays(self.down)]
        if solid is not None:
            self._down.append((solid[0], solid[1] - self.ramp * solid[0], self.ramp))
        self._up = []
        if up < 90.0 - 1e-6:
            self.up = math.tan(math.radians(up))
            self._up = height.rays(-self.up)

    def at(self, z: float) -> float:
        best = self.height.at(z)
        for touch, level, slope in self._down:
            if z < touch:
                best = max(best, level + slope * z)
        for touch, level in self._up:
            if z > touch:
                best = max(best, level - self.up * z)
        return best


def _runs(reach: Reachable, zs: Sequence[float], heights: Sequence[float], level: float) -> list[tuple[float, float]]:
    """The stretches of Z, front first, where the height is under a level: (front, back)."""
    def edge(inside: float, outside: float) -> float:
        for _ in range(40):
            middle = (inside + outside) / 2
            inside, outside = (middle, outside) if reach.at(middle) <= level + ON else (inside, middle)
        return inside

    runs, start = [], None
    for index, height in enumerate(heights):
        under = height <= level + ON
        if under and start is None:
            start = zs[index] if index == 0 else edge(zs[index], zs[index - 1])
        elif not under and start is not None:
            runs.append((edge(zs[index - 1], zs[index]), start))
            start = None
    if start is not None:
        runs.append((zs[-1], start))
    return [(front, back) for front, back in reversed(runs)]


def _grid(height: Height, back: float, front: float) -> list[float]:
    count = max(2, math.ceil((front - back) / GRID))
    zs = {back + (front - back) * step / count for step in range(count + 1)}
    for z in height.breaks():
        zs.update(near for near in (z - 2 * ON, z, z + 2 * ON) if back < near < front)
    return sorted(zs)


def levels(wanted: Sequence[float], top: float, bottom: float, depth: float) -> list[float]:
    """The heights to cut, outermost first: every wanted one, with even steps no deeper than `depth` between."""
    marks = sorted({round(height, 6) for height in wanted if bottom + ON < height < top - ON}, reverse=True)
    out, at = [], top
    for mark in marks:
        if at - mark < SHORTEST and out:
            continue  # two sizes this close are one pass
        count = max(1, math.ceil((at - mark) / depth - 1e-9))
        out += [at - (at - mark) * step / count for step in range(1, count + 1)]
        at = mark
    return out


def rough(contour: Contour, *, stock, stock_front: float, back: float, depth: float, leave: float,
          nose: float, clear: float, down: float, up: float = 90.0, ramp: float = 0.0, bottom: float = 0.0,
          top: float | None = None, front: float | None = None, grooves: Sequence[tuple[float, float, float]] = (),
          come_down: bool = True) -> Plan:
    """Passes toward the chuck, outermost first, that bring the stock down to `leave` over the contour.

    `stock` is a bar's radius, or the stock as earlier operations left it, and `stock_front` its face. A pass
    runs only where stock stands over it. Where there is air in front of that, down to the pass, the tool is fed
    straight down there from outside the stock; with `come_down` off, as in a bore, it cuts the air from the
    front instead. The tip keeps to `back`, `bottom`, `top` and
    `front`. Every plain diameter gets a pass of its own at its size and `leave`; between them the
    steps are even and no deeper than `depth`. `clear` is how far from the stock a pass starts. `down`
    and `up` are what the insert follows, in degrees, clearance included; down 0 stays out of recesses.
    `ramp` is what it can go down at, recesses or not, to start behind material at `front`.
    `grooves` are stretches another operation cuts: (back, front, radius of the edge). A pass in a recess is fed
    in from outside the stock and right out again.
    """
    stock = Bar(float(stock)) if isinstance(stock, (int, float)) else stock
    # The bar goes on behind the part, at the part's last size: no pass goes down there.
    behind = (min(back, contour.end.z) - 1.0, contour.end.z, contour.end.x + leave)
    # A groove another operation cuts is passed over as if filled up to its edge, the allowance on it too.
    closed = [(low, high, edge + leave) for low, high, edge in grooves]
    height = Height(contour, leave, [*closed, behind])
    open_front = front is None or front >= stock_front - JOIN
    end = height.front + nose if open_front else min(front, height.front + nose)
    highest = stock.outer(min(back, end), max(end, stock_front))
    top = highest if top is None else min(top, highest)
    room = 2 * nose + clear + SHORTEST  # of air down to a level, for the nose to come down in front of a cut
    # What stands in front of where the tip may start, for the insert to come down through: the bar, or what an
    # operation before this one left of it there.
    reach = Reachable(height, down, up, ramp, None if open_front else (front, min(top, _ahead(stock, front, clear, room))))
    zs = _grid(height, back, end)
    heights = [reach.at(z) for z in zs]
    face = contour.start.z + leave
    wanted = [segment.start.x + leave for segment in contour
              if isinstance(segment, Line) and abs(segment.end.x - segment.start.x) <= JOIN]
    lowest = min((value for z, value in zip(zs, heights, strict=True) if z <= face - ON and value > NOTHING),
                 default=top)
    wanted.append(lowest + ON if lowest > bottom else bottom + 2 * ON)
    passes, blocked = [], []
    before = top
    away = highest + nose + clear  # the surface the nose is beside when it is clear of the stock
    for level in levels(wanted, top, bottom, depth):
        for whole_front, whole_back in _runs(reach, zs, heights, level):
            standing = _standing(stock, whole_front, whole_back, level, room)
            if standing and not come_down:
                standing = [(whole_front, standing[-1][1])]
            for run_front, run_back in standing:
                # The wall at its end stands as high as the pass before it cut, or as the stock does there.
                wall = min(before, stock.outer(run_back, min(run_front, run_back + 2 * nose)))
                leg = Point(level + max(nose, wall - level) + clear, run_back)
                at_the_front = open_front and whole_front >= end - ON and run_front >= min(whole_front, stock_front) - GRID
                if not at_the_front and _air(stock, run_front, clear, room, level):
                    # Air in front of it, down to this level: cut by an operation before this one, inside this
                    # one's limits or in front of them. The nose is fed down there from outside the stock, `clear`
                    # in front of the material, and out again at the end: no rapid ends near a surface.
                    down = run_front + 2 * nose + clear
                    corners = [Point(away, down), Point(level, down), Point(level, run_back), leg]
                    passes.append(Pass(Contour([Line(a, b) for a, b in itertools.pairwise(corners)]), recess=True))
                    continue
                if at_the_front:
                    if run_back >= contour.start.z - ON:
                        continue  # only the stock in front of the part's face: facing's work
                    begin = Point(level, stock_front + nose + clear)
                    surface = Contour([Line(begin, Point(level, run_back)), Line(Point(level, run_back), leg)])
                    passes.append(Pass(surface))
                    continue
                surface = _recess_pass(level, run_front, run_back, before, nose, away, reach.ramp)
                if surface is None:
                    blocked.append(Left(run_front, run_back, 0.0))
                else:
                    passes.append(Pass(surface, recess=True))
        before = level
    return Plan(tuple(passes), _left(height, reach, zs, heights, top, face, blocked))


def _recess_pass(level: float, front: float, back: float, before: float, nose: float, away: float,
                 slope: float) -> Contour | None:
    """A pass that goes down a ramp into a recess, along it and straight out, or None where the nose has no room."""
    if slope <= 0:
        return None
    angle = math.atan(slope)
    # The nose stops short of an inside corner by its radius times the tangent of half the turn.
    onto, off = nose * math.tan((math.pi / 2 - angle) / 2), nose * math.tan(angle / 2)
    rise = max(before - level, (onto + off + 2 * SHORTEST) * math.sin(angle))
    if front - back < off + nose + SHORTEST or away - level - rise < onto + SHORTEST:
        return None
    ramp = Point(level + rise, front + rise / slope)
    corners = [Point(away, ramp.z), ramp, Point(level, front), Point(level, back), Point(away, back)]
    return Contour([Line(a, b) for a, b in itertools.pairwise(corners)])


def _left(height: Height, reach: Reachable, zs: Sequence[float], heights: Sequence[float], top: float, face: float,
          blocked: Sequence[Left]) -> tuple[Left, ...]:
    """Where the plan leaves more than it was asked to, because the insert does not reach or does not fit."""
    found: list[Left] = []
    start = depth = None
    for z, value in [*zip(zs, heights, strict=True), (math.inf, NOTHING)]:
        surface = height.at(z) if z < math.inf else NOTHING
        over = min(value, top) - surface if surface > NOTHING and z <= face else 0.0
        if over > WORTH_TELLING:
            start, depth = (z, over) if start is None else (start, max(depth, over))
            last = z
        elif start is not None:
            found.append(Left(last, start, depth))
            start = None
    for stretch in blocked:
        if not any(known.back - GRID <= stretch.back and stretch.front <= known.front + GRID for known in found):
            found.append(stretch)
    merged: list[Left] = []
    for item in sorted(found, key=lambda left: -left.front):
        if merged and item.front >= merged[-1].back - GRID:
            last_one = merged.pop()
            item = Left(last_one.front, min(item.back, last_one.back), max(item.depth, last_one.depth))
        merged.append(item)
    return tuple(merged)


def face(contour: Contour, *, stock: float, stock_front: float, target: float, depth: float, leave: float,
         nose: float, clear: float, bottom: float = 0.0) -> Plan:
    """Passes toward the axis, frontmost first, that bring the stock's face down to the depth `target`.

    `stock` is the largest radius of the stock that is in front of `target`, and `stock_front` its face.

    Each is a face at its own Z, in even steps no deeper than `depth`, cut to the axis. Where the part
    stands in front of that face, or at the radius `bottom`, the pass stops short of it and comes out
    along Z.
    """
    if stock_front - target <= ON:
        return Plan(())
    height = Height(contour, leave)
    count = max(1, math.ceil((stock_front - target) / depth - 1e-9))
    start = stock + nose + clear
    zs = _grid(height, min(target, height.back), height.front)
    heights = [height.at(z) for z in zs]
    passes = []
    for step in range(1, count + 1):
        z = stock_front - (stock_front - target) * step / count
        ahead = heights[bisect_left(zs, z + ON):]
        stop = max(max(ahead, default=NOTHING), bottom)
        corner = Point(max(stop, 0.0), z)
        if start - corner.x < nose + clear + SHORTEST:
            continue  # the part is as wide as the stock here
        surface = [Line(Point(start, z), corner)]
        if stop > ON:
            surface.append(Line(corner, Point(stop, z + max(nose, (stock_front - target) / count) + clear)))
        passes.append(Pass(Contour(surface)))
    return Plan(tuple(passes))
