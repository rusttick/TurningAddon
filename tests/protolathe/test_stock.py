# SPDX-License-Identifier: LGPL-2.0-or-later
import itertools

import pytest

from protolathe.stock import Hollow, Stock, area, convex_pieces, is_convex, outside, shrunk

BAR = [(0, -60), (20, -60), (20, 0), (0, 0)]
TUBE = [(8, -60), (20, -60), (20, 0), (8, 0)]
# A blank with a step at the front, a groove, a blind hole and a groove in its front face.
BLANK = [(0, -60), (20, -60), (20, -40), (14, -40), (14, -30), (20, -30), (20, -25), (12, -25), (12, 0), (10, 0),
         (10, -5), (7, -5), (7, 0), (5, 0), (5, -15), (0, -15)]
CONE = [(0, -60), (20, -60), (20, -20), (12, 0), (0, 0)]


def left(outline):
    """The area of the box less every piece outside the outline, and whether each piece is convex."""
    box, pieces = outside(outline)
    for piece in pieces:
        turns = [(b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
                 for a, b, c in zip(piece, [*piece[1:], piece[0]], [*piece[2:], *piece[:2]], strict=True)]
        assert all(turn >= -1e-9 for turn in turns) or all(turn <= 1e-9 for turn in turns)
    return abs(area(box)) - sum(abs(area(piece)) for piece in pieces)


@pytest.mark.parametrize("outline", [BAR, TUBE, BLANK, CONE])
def test_the_box_less_the_pieces_is_the_outline(outline):
    assert left(outline) == pytest.approx(abs(area(outline)), abs=1e-9)
    assert left(outline[::-1]) == pytest.approx(abs(area(outline)), abs=1e-9)  # whichever way round it is given


def test_a_bar_and_a_tube_are_their_own_box():
    assert outside(BAR) == (BAR, [])
    assert outside([*TUBE, TUBE[0]])[1] == []  # closed by repeating its first corner


def test_the_pieces_are_the_air_of_each_slab():
    _, pieces = outside(CONE)
    assert pieces == [[(20.0, -20.0), (20.0, 0.0), (12.0, 0.0)]]
    # From Z-5 to the front there is air in three places: the hole, the groove in the face, outside the step.
    _, pieces = outside(BLANK)
    assert sum(1 for piece in pieces if {z for _, z in piece} == {-5.0, 0.0}) == 3


def test_what_is_no_outline_is_refused():
    with pytest.raises(ValueError):
        outside([(0, 0), (1, 0)])
    with pytest.raises(ValueError):
        outside([(0, 0), (1, 0), (2, 0)])


def cells(outline):
    """The outline as convex cells: in each slab of Z, what lies between the pieces of air."""
    box, found = outside(outline)
    low, high = min(x for x, _ in box), max(x for x, _ in box)
    material = []
    for back, front in itertools.pairwise(sorted({z for _, z in outline})):
        air = sorted((min(x for x, z in piece if z == back), max(x for x, z in piece if z == back),
                      min(x for x, z in piece if z == front), max(x for x, z in piece if z == front))
                     for piece in found if {z for _, z in piece} == {back, front})
        edges = [(low, low), *[(a, c) for a, b, c, d in air for a, c in ((a, c), (b, d))], (high, high)]
        for left, right in zip(edges[0::2], edges[1::2], strict=True):
            if right[0] - left[0] > 1e-9 or right[1] - left[1] > 1e-9:
                material.append([(left[0], back), (right[0], back), (right[1], front), (left[1], front)])
    return material


def test_a_stock_answers_for_its_cells():
    stock = Stock(cells(BLANK))
    assert stock.area == pytest.approx(abs(area(BLANK)))
    assert (stock.back, stock.front, stock.radius) == (-60.0, 0.0, 20.0)
    # How far out it stands: the bar, the groove's floor, the step at the front.
    assert [stock.outer(z) for z in (-50, -35, -27, -10)] == [20.0, 14.0, 20.0, 12.0]
    assert stock.outer(-45, -35) == 20.0 and stock.outer(-39, -31) == 14.0
    assert stock.outer(5) == 0.0
    # Its hole: none behind Z-15, 5 in radius in front of it.
    assert stock.inner(-20) == 0.0 and stock.inner(-10) == 5.0 and stock.inner(-20, -10) == 0.0
    assert stock.inner(5) == float("inf")
    # Its front: the face, the floor of the groove in it, the bottom of the hole, the step.
    assert stock.face() == 0.0
    assert stock.face(7.5, 9.5) == -5.0
    assert stock.face(1, 4) == -15.0
    assert stock.face(13, 19) == -25.0
    assert stock.face(25, 30) == float("-inf")
    assert stock.has(6, -1) and stock.has(11, -3) and stock.has(5, -10) and not stock.has(8, -2) and not stock.has(3, -10)
    assert set(stock.breaks()) == {z for _, z in BLANK}


def test_where_material_first_stands_above_a_radius():
    stock = Stock(cells(BLANK))
    # From the front toward the chuck: the step is 12 in radius as far as Z-25, where the bar stands 20.
    assert stock.rises(12.5, 0, -60) == (-25.0, 20.0)
    assert stock.rises(12.5, 0, -24.9) is None  # not what only touches the end of the stretch
    assert stock.rises(12.5, -26, -60) == (-26.0, 20.0)  # asked from where it stands already
    # Above the groove's floor only what is behind the groove stands, and it is told from there on.
    assert stock.rises(14.5, -31, -60) == (-40.0, 20.0)
    assert stock.rises(25, 0, -60) is None
    cone = Stock(cells(CONE))
    assert cone.rises(16.0, 0, -60) == (0.0, 20.0)  # it rises between two breaks: taken at the front one


def test_a_taper_is_read_along_its_slope():
    stock = Stock(cells(CONE))
    assert stock.outer(-10) == pytest.approx(16.0)
    assert stock.outer(-15, -5) == pytest.approx(18.0)
    assert stock.face(15, 30) == pytest.approx(-7.5)
    assert Stock([]).outer(0) == 0.0 and Stock([]).face() == float("-inf")


def test_a_hole_is_seen_as_the_outside_of_a_part():
    stock = Stock(cells(BLANK))  # a hole 5 in radius from the front to Z-15, solid behind it
    hollow = Hollow(stock, 40.0)
    assert hollow.outer(-10) == 35.0 and hollow.outer(-20) == 40.0 and hollow.outer(5) == 0.0
    assert hollow.outer(-20, -10) == 40.0  # at most: where the hole is narrowest
    assert hollow.narrowest(-14.9, 0.0) == (5.0, 0.0)
    assert hollow.narrowest(-30.0, 0.0) == (0.0, -15.0)  # where the hole ends
    # A hole made by hand is there whatever the stock says, and a wider one in the stock still counts.
    by_hand = Hollow(stock, 40.0, at_least=3.0)
    assert by_hand.outer(-20) == 37.0 and by_hand.outer(-10) == 35.0 and by_hand.narrowest(-30.0, 0.0) == (3.0, -15.0)
    assert set(hollow.breaks()) == set(stock.breaks())


def test_a_polygon_is_shrunk_by_moving_its_sides_in():
    square = [(0, 0), (4, 0), (4, 4), (0, 4)]
    assert sorted(shrunk(square, 0.5)) == [(pytest.approx(x), pytest.approx(z)) for x, z in ((0.5, 0.5), (0.5, 3.5), (3.5, 0.5), (3.5, 3.5))]
    assert abs(area(shrunk(square[::-1], 0.5))) == pytest.approx(9.0)  # whichever way round
    assert shrunk(square, 2.5) == [(float(x), float(z)) for x, z in square]  # nothing would be left: as it is
    # A corner rounded with short sides, as an insert's nose is: the short sides go, and what is left is convex.
    nosed = [(0.1, 0), (4, 0), (4, 4), (0, 4), (0, 0.1), (0.03, 0.03)]
    small = shrunk(nosed, 0.5)
    assert abs(area(small)) == pytest.approx(9.0, abs=0.01)
    turns = [(b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
             for a, b, c in zip(small, [*small[1:], small[0]], [*small[2:], *small[:2]], strict=True)]
    assert all(turn >= -1e-9 for turn in turns) or all(turn <= 1e-9 for turn in turns)


def test_a_needle_of_material_is_none():
    needle = [(0.0, -10.0), (20.0, -10.0), (20.0, -10.0 + 1e-7), (0.0, -10.0 + 1e-7)]
    stock = Stock([[(0.0, -60.0), (12.0, -60.0), (12.0, 0.0), (0.0, 0.0)], needle])
    assert stock.outer(-10.0) == 12.0 and stock.outer(-11.0, -9.0) == 12.0 and stock.radius == 12.0


def test_an_outline_that_bulges_outward_all_round():
    assert is_convex(BAR) and is_convex(BAR[::-1]) and is_convex(CONE)
    assert is_convex([(0, 0), (1, 0), (2, 0), (2, 2), (0, 2)])  # a straight corner
    assert not is_convex(BLANK)
    tooth = [(0, 0), (2, 1), (2, 5), (7, 12), (15, -1.6), (2, -1.6), (2, -1)]  # a tip with a shoulder on each side
    assert not is_convex(tooth) and not is_convex(tooth[::-1])


TOOTH = [(0, 0), (2, 1), (2, 5), (7, 12), (15, -1.6), (2, -1.6), (2, -1)]  # a tip with a shoulder on each side


# A tooth whose flank, carried on, runs through the far corner of the body: a corner on the line of an ear's new side.
IN_LINE = [(0, 0), (1, 0.5), (1, 2), (4, 2), (4, -2), (1, -2), (1, -0.5)]


@pytest.mark.parametrize("outline", [BAR, CONE, BLANK, TOOTH, TOOTH[::-1], IN_LINE, IN_LINE[::-1]])
def test_an_outline_is_its_convex_pieces(outline):
    pieces = convex_pieces(outline)
    assert sum(abs(area(piece)) for piece, _ in pieces) == pytest.approx(abs(area(outline)), abs=1e-9)
    for piece, own in pieces:
        assert is_convex(piece) and len(own) == len(piece)
    # Every side of the outline is the own side of one piece, and no other side of a piece is.
    sides = {frozenset(pair) for pair in zip(outline, [*outline[1:], outline[0]], strict=True)}
    found = [frozenset((piece[i], piece[(i + 1) % len(piece)])) for piece, own in pieces for i, is_own in enumerate(own)
             if is_own]
    assert len(found) == len(set(found)) and set(found) <= sides
    if is_convex(outline):
        assert len(pieces) == 1 and all(pieces[0][1])


def test_the_pieces_of_a_tooth_are_few():
    assert len(convex_pieces(TOOTH)) <= 4
    with pytest.raises(ValueError):
        convex_pieces([(0, 0), (1, 1)])


def test_a_piece_is_shrunk_on_its_own_sides_only():
    square = [(0, 0), (4, 0), (4, 4), (0, 4)]
    assert sorted(shrunk(square, 1, [True, False, False, False])) == [(0, 1), (0, 4), (4, 1), (4, 4)]
    assert shrunk(square, 1, [False] * 4) == square
    assert shrunk(square, 3, [True, False, True, False]) == []  # nothing of it is left, and nothing is the answer
    assert shrunk(square, 3) == square  # a whole outline that small stays as it is
