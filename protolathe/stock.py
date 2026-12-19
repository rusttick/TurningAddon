# SPDX-License-Identifier: LGPL-2.0-or-later
"""The stock in the section plane: where material is. Lengths are mm and x is the radius.

A stock is whatever closed outline its body has in that plane: a bar, a tube, a blank with steps and
holes. The engine that cuts it away takes convex pieces only, so an outline is given to it as its
bounding box and the pieces of that box that lie outside the outline.

What the engine has left is convex cells. `Stock` answers a planner's questions about them: how far out
the material stands at a Z, how wide its hole is there, where its front is.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable, Sequence

Polygon = list[tuple[float, float]]

SLIVER = 1e-9  # mm2: a piece smaller than this is not a piece
ON = 1e-9  # mm: this near a cell's edge is on it
NEEDLE = 1e-4  # mm: a cell thinner than this is not material
BUCKETS = 64  # stretches of Z the cells are sorted into, to find those at one Z quickly


def area(polygon: Sequence[tuple[float, float]]) -> float:
    """The area of a polygon, positive when it runs from +X toward +Z."""
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(polygon, [*polygon[1:], polygon[0]], strict=True)) / 2


def outside(outline: Sequence[tuple[float, float]]) -> tuple[Polygon, list[Polygon]]:
    """A simple closed outline as its bounding box and the convex pieces of the box that are outside it.

    The box is cut into slabs at the Z of every vertex. In a slab the outline's edges do not cross, so
    what lies between them is a trapezoid: material and air by turns, air first.
    """
    points = [(float(x), float(z)) for x, z in outline]
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()
    if len(points) < 3 or abs(area(points)) <= SLIVER:
        raise ValueError("a stock outline needs three corners and an area")
    x_low, x_high = min(x for x, _ in points), max(x for x, _ in points)
    depths = sorted({z for _, z in points})
    box = [(x_low, depths[0]), (x_high, depths[0]), (x_high, depths[-1]), (x_low, depths[-1])]
    edges = [(a, b) for a, b in zip(points, [*points[1:], points[0]], strict=True) if a[1] != b[1]]

    def at(edge, z):
        (ax, az), (bx, bz) = edge
        return ax + (bx - ax) * (z - az) / (bz - az)

    pieces = []
    for low, high in itertools.pairwise(depths):
        middle = (low + high) / 2
        crossing = sorted((edge for edge in edges if min(edge[0][1], edge[1][1]) <= low
                           and max(edge[0][1], edge[1][1]) >= high), key=lambda edge: at(edge, middle))
        if len(crossing) % 2:
            raise ValueError(f"the stock outline is not closed near Z {middle:g}")
        walls = [(x_low, x_low), *((at(edge, low), at(edge, high)) for edge in crossing), (x_high, x_high)]
        for left, right in zip(walls[0::2], walls[1::2], strict=True):
            piece = [(left[0], low), (right[0], low), (right[1], high), (left[1], high)]
            piece = [corner for index, corner in enumerate(piece) if corner != piece[index - 1]]
            if len(piece) >= 3 and abs(area(piece)) > SLIVER:
                pieces.append(piece)
    return box, pieces


def is_convex(polygon: Sequence[tuple[float, float]]) -> bool:
    """True for an outline that turns one way all round. A corner may be straight, or bent back by a rounding error."""
    points = [(float(x), float(z)) for x, z in polygon]
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()
    turns = []
    for a, b, c in zip(points, [*points[1:], points[0]], [*points[2:], *points[:2]], strict=True):
        first, second = (b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1])
        size = math.hypot(*first) * math.hypot(*second)
        if size > 0:
            turns.append((first[0] * second[1] - first[1] * second[0]) / size)
    return all(turn >= -1e-6 for turn in turns) or all(turn <= 1e-6 for turn in turns)


def convex_pieces(polygon: Sequence[tuple[float, float]]) -> list[tuple[Polygon, list[bool]]]:
    """A simple closed outline as convex pieces that share only their sides, each with which of its sides are
    the outline's own: side i runs from corner i to the next.

    The engine that cuts stock away takes outlines that bulge outward all round. A tooth with shoulders beside
    it, or an insert in its holder, is cut with as its pieces, one after the other along the same move. The
    outline is cut into triangles by its ears, and triangles are joined again wherever the two stay convex.
    """
    points = [(float(x), float(z)) for x, z in polygon]
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()
    if area(points) < 0:
        points.reverse()

    def turn(a, b, c):
        return (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])

    # Without corners that are none: a point on the line between its neighbours, or on top of the one before it.
    changed = True
    while changed and len(points) > 3:
        changed = False
        for index in range(len(points)):
            a, b, c = points[index - 1], points[index], points[(index + 1) % len(points)]
            if abs(turn(a, b, c)) <= ON * max(math.dist(a, b), math.dist(b, c), ON):
                del points[index]
                changed = True
                break
    if len(points) < 3 or abs(area(points)) <= SLIVER:
        raise ValueError("a tool outline needs three corners and an area")
    count = len(points)

    def inside(p, a, b, c, edge):
        # With `edge`, a corner on a side of the triangle counts: an ear whose new side runs through another
        # corner would leave an outline that touches itself there, and the next ear could lie outside it.
        if edge and p in (a, b, c):
            return False
        least = -ON if edge else ON
        return turn(a, b, p) > least and turn(b, c, p) > least and turn(c, a, p) > least

    left, triangles = list(range(count)), []
    while len(left) > 3:
        for edge in (True, False):  # an outline with corners in line may have no ear that touches nothing
            for place, index in enumerate(left):
                before, after = left[place - 1], left[(place + 1) % len(left)]
                a, b, c = points[before], points[index], points[after]
                if turn(a, b, c) > 0 and not any(inside(points[other], a, b, c, edge)
                                                 for other in left if other not in (before, index, after)):
                    triangles.append([before, index, after])
                    del left[place]
                    break
            else:
                continue
            break
        else:
            raise ValueError("the tool outline crosses itself")
    triangles.append(left)

    def convex(corners):
        return all(turn(points[a], points[b], points[c]) >= 0 for a, b, c in zip(
            corners, [*corners[1:], corners[0]], [*corners[2:], *corners[:2]], strict=True))

    pieces, joined = [piece for piece in triangles if abs(area([points[i] for i in piece])) > SLIVER], True
    while joined:
        joined = False
        for first, second in itertools.combinations(range(len(pieces)), 2):
            one, other = pieces[first], pieces[second]
            for place, a in enumerate(one):
                b = one[(place + 1) % len(one)]
                if b in other and other[(other.index(b) + 1) % len(other)] == a:  # the side they share
                    at = other.index(b)
                    both = [*one[place + 1:], *one[:place + 1], *[*other[at:], *other[:at]][2:]]
                    if len(set(both)) == len(both) and convex(both):
                        pieces[first] = both
                        del pieces[second]
                        joined = True
                    break
            if joined:
                break
    return [([points[i] for i in piece],
             [(piece[(place + 1) % len(piece)] - i) % count == 1 for place, i in enumerate(piece)])
            for piece in pieces]


def shrunk(polygon: Sequence[tuple[float, float]], by: float, sides: Sequence[bool] | None = None) -> Polygon:
    """A convex polygon with every side moved in by a distance; the polygon itself where that leaves nothing.

    What is left is what lies inside every moved side, so a side that the others pass over just goes: a small
    nose radius becomes a point, not a knot. With `sides`, one for each side from its corner to the next, only
    those are moved, and where that leaves nothing the answer is nothing: for a piece of a larger outline, whose
    other sides are inside it.
    """
    points = [(float(x), float(z)) for x, z in polygon]
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()
    turn = 1.0 if area(points) > 0 else -1.0
    left = list(points)
    moved = [True] * len(points) if sides is None else list(sides)
    nothing = points if sides is None else []
    for (a, b), move in zip(zip(points, [*points[1:], points[0]], strict=True), moved, strict=True):
        if not move:
            continue
        dx, dz = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dz)
        if length <= ON:
            continue
        nx, nz = -dz / length * turn, dx / length * turn  # toward the inside
        px, pz = a[0] + nx * by, a[1] + nz * by

        def depth(point, px=px, pz=pz, nx=nx, nz=nz):
            return (point[0] - px) * nx + (point[1] - pz) * nz

        kept: Polygon = []
        for c, d in zip(left, [*left[1:], left[0]], strict=True):
            inside_c, inside_d = depth(c), depth(d)
            if inside_c >= 0:
                kept.append(c)
            if (inside_c >= 0) != (inside_d >= 0):
                t = inside_c / (inside_c - inside_d)
                kept.append((c[0] + (d[0] - c[0]) * t, c[1] + (d[1] - c[1]) * t))
        left = [point for index, point in enumerate(kept) if point != kept[index - 1]]
        if len(left) < 3:
            return nothing
    return left if abs(area(left)) > SLIVER else nothing


def _thickness(cell: Sequence[tuple[float, float]]) -> float:
    """About how thick a convex cell is where it is thinnest: twice its area over half its way round."""
    around = sum(math.dist(a, b) for a, b in zip(cell, [*cell[1:], cell[0]], strict=True))
    return 4 * abs(area(cell)) / around if around > 0 else 0.0


class Stock:
    """Material as convex cells, each a list of (x, z) corners. What is not in a cell is air."""

    def __init__(self, cells: Iterable[Sequence[tuple[float, float]]]):
        self.cells = [[(float(x), float(z)) for x, z in cell] for cell in cells]
        # Where two cuts meet, the engine can leave a needle of material too thin for it to tell from none. It is none.
        self.cells = [cell for cell in self.cells if len(cell) >= 3 and _thickness(cell) > NEEDLE]
        self._boxes = [(min(x for x, _ in cell), max(x for x, _ in cell), min(z for _, z in cell), max(z for _, z in cell))
                       for cell in self.cells]
        self.back = min((box[2] for box in self._boxes), default=0.0)
        self.front = max((box[3] for box in self._boxes), default=0.0)
        self.radius = max((box[1] for box in self._boxes), default=0.0)
        self._width = max(self.front - self.back, ON) / BUCKETS
        self._buckets: list[list[int]] = [[] for _ in range(BUCKETS)]
        for index, (_, _, low, high) in enumerate(self._boxes):
            for bucket in range(self._bucket(low), self._bucket(high) + 1):
                self._buckets[bucket].append(index)

    def _bucket(self, z: float) -> int:
        return min(BUCKETS - 1, max(0, int((z - self.back) / self._width)))

    def _near(self, back: float, front: float) -> Iterable[int]:
        """The cells that reach into a stretch of Z."""
        if not self.cells or front < self.back - ON or back > self.front + ON:
            return ()
        first, last = self._bucket(back), self._bucket(front)
        found = self._buckets[first] if first == last else sorted(
            {index for bucket in self._buckets[first:last + 1] for index in bucket})
        return [index for index in found if self._boxes[index][2] <= front + ON and self._boxes[index][3] >= back - ON]

    @staticmethod
    def _cut(cell: Sequence[tuple[float, float]], axis: int, low: float, high: float) -> list[tuple[float, float]]:
        """The corners of the part of a cell between two values of one coordinate."""
        for bound, keep_above in ((low, True), (high, False)):
            kept: list[tuple[float, float]] = []
            for a, b in zip(cell, [*cell[1:], cell[0]], strict=True):
                inside_a = a[axis] >= bound - ON if keep_above else a[axis] <= bound + ON
                inside_b = b[axis] >= bound - ON if keep_above else b[axis] <= bound + ON
                if inside_a:
                    kept.append(a)
                if inside_a != inside_b and abs(b[axis] - a[axis]) > 0:
                    t = (bound - a[axis]) / (b[axis] - a[axis])
                    kept.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            cell = kept
            if not cell:
                break
        return list(cell)

    def _radii(self, back: float, front: float) -> list[tuple[float, float]]:
        """Of each cell that reaches into a stretch of Z, the smallest and largest radius it has there."""
        found = []
        for index in self._near(back, front):
            corners = self._cut(self.cells[index], 1, back, front)
            if corners:
                found.append((min(x for x, _ in corners), max(x for x, _ in corners)))
        return found

    def outer(self, back: float, front: float | None = None) -> float:
        """How far out material stands at a Z, or at most over a stretch of Z. 0 where there is none."""
        return max((high for _, high in self._radii(back, back if front is None else front)), default=0.0)

    def inner(self, back: float, front: float | None = None) -> float:
        """The radius of the hole at a Z, or of its narrowest place over a stretch of Z.

        0 where the material is solid to the axis, and infinite where there is no material at all.
        """
        return min((low for low, _ in self._radii(back, back if front is None else front)), default=math.inf)

    def face(self, low: float = 0.0, high: float = math.inf) -> float:
        """The Z of the front of the material between two radii, or minus infinity where there is none."""
        found = -math.inf
        for cell, box in zip(self.cells, self._boxes, strict=True):
            if box[0] <= high + ON and box[1] >= low - ON and box[3] > found:
                corners = self._cut(cell, 0, low, high)
                found = max([found, *(z for _, z in corners)])
        return found

    def has(self, x: float, z: float) -> bool:
        """True where there is material, its surface included."""
        for index in self._near(z, z):
            cell = self.cells[index]
            turns = [(b[0] - a[0]) * (z - a[1]) - (b[1] - a[1]) * (x - a[0])
                     for a, b in zip(cell, [*cell[1:], cell[0]], strict=True)]
            if all(turn >= -ON for turn in turns) or all(turn <= ON for turn in turns):
                return True
        return False

    def breaks(self) -> list[float]:
        """The depths where the material's outline can jump or turn."""
        return sorted({z for cell in self.cells for _, z in cell})

    def rises(self, above: float, front: float, back: float) -> tuple[float, float] | None:
        """Where material first stands above a radius, going from `front` toward the chuck as far as `back`.

        The Z at the front of the stretch between two breaks where it does, and the largest radius it has from
        there to `back`. None where it stays under.
        """
        places = sorted({front, back, *(z for z in self.breaks() if back < z < front)}, reverse=True)
        for near, far in itertools.pairwise(places):
            inside = min(1e-6, (near - far) / 4)  # not what only touches the stretch's ends
            if self.outer(far + inside, near - inside) > above:
                return near, self.outer(back, near - inside)
        return None

    @property
    def area(self) -> float:
        return sum(abs(area(cell)) for cell in self.cells)


class Hollow:
    """A stock's hole seen as the outside of a part: every radius x at `span` - x, as bore.mirrored gives a contour.

    `at_least` is the radius of a hole that is there though the stock does not show it: one made by hand.
    """

    def __init__(self, stock: Stock, span: float, at_least: float = 0.0):
        self.stock, self.span, self.at_least = stock, span, at_least

    def hole(self, back: float, front: float | None = None) -> float:
        """The radius of the hole at a Z, or of its narrowest place over a stretch; infinite beyond the material."""
        found = self.stock.inner(back, front)
        return found if found == math.inf else max(found, self.at_least)

    def outer(self, back: float, front: float | None = None) -> float:
        hole = self.hole(back, front)
        return 0.0 if hole == math.inf else self.span - hole

    def breaks(self) -> list[float]:
        return self.stock.breaks()

    def narrowest(self, back: float, front: float) -> tuple[float, float]:
        """The radius of the hole where it is narrowest between two depths, and the Z nearest the front where it is."""
        radius = self.hole(back, front)
        places = sorted({back, front, *(z for z in self.stock.breaks() if back < z < front)}, reverse=True)
        for near, far in itertools.pairwise(places):
            if self.hole(far, near) <= radius + ON:
                return radius, near if self.hole(near) <= radius + ON else far
        return radius, back
