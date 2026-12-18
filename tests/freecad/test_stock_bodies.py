# SPDX-License-Identifier: LGPL-2.0-or-later
"""Any valid body can be a job's stock: the stock guide and the simulator start from its outline."""

import math
import unittest

import FreeCAD
import Part
from jobs import make_job, open_fixture

from PathTurnScripts import PathTurnFinish, PathTurnStock
from PathTurnScripts.PathTurnStockPreview import StockGuide, shape_outline, start_stock
from protolathe.stock import area

V = FreeCAD.Vector


def bar(radius=20.0, length=60.0):
    return Part.makeCylinder(radius, length, V(0, 0, -length))


def ring(inner, outer, back, front):
    return Part.makeCylinder(outer, front - back, V(0, 0, back)).cut(Part.makeCylinder(inner, front - back, V(0, 0, back)))


class OutlineTest(unittest.TestCase):
    def started(self, shape):
        outline = shape_outline(shape)
        stock = start_stock(outline)
        self.assertEqual(stock.uncertain_retentions, 0)
        return outline, stock

    def test_a_turned_body_gives_its_own_section(self):
        for name, shape, wanted in (
                ("bar", bar(), 20 * 60),
                ("tube", bar().cut(bar(8)), 12 * 60),
                ("stepped blank with a blind hole", bar().cut(ring(12, 21, -25, 0)).cut(bar(5, 15)), 1200 - 8 * 25 - 5 * 15),
                ("groove", bar().cut(ring(14, 21, -40, -30)), 1200 - 6 * 10),
                ("groove in the front face", bar().cut(ring(10, 15, -5, 0)), 1200 - 5 * 5)):
            with self.subTest(name):
                outline, stock = self.started(shape)
                self.assertAlmostEqual(abs(area(outline)), wanted, places=6)
                self.assertAlmostEqual(stock.area, wanted, places=6)

    def test_an_arc_is_chorded_inside_its_tolerance(self):
        ball = Part.makeSphere(10, V(0, 0, -10)).fuse(bar(10, 30)).removeSplitter()
        _, stock = self.started(ball)
        exact = math.pi * 100 / 4 + 10 * 20
        self.assertLess(exact - stock.area, 0.005 * math.pi * 10)  # the chords lie inside the arc
        self.assertGreater(stock.area, exact - 0.1)

    def test_a_body_that_is_not_turned_gives_what_the_lathe_meets(self):
        hexagon = Part.Face(Part.makePolygon(
            [V(20 * math.cos(math.radians(60 * i)), 20 * math.sin(math.radians(60 * i)), -60) for i in range(7)]))
        _, stock = self.started(hexagon.extrude(V(0, 0, 60)))
        self.assertAlmostEqual(stock.area, 20 * 60, places=3)  # the cylinder across its corners
        box = Part.makeBox(30, 30, 60, V(-15, -15, -60)).cut(bar(6))
        outline = shape_outline(box)
        self.assertAlmostEqual(max(x for x, _ in outline), 15 * math.sqrt(2), delta=0.05)
        self.assertEqual(min(x for x, _ in outline), 0.0)  # its hole is filled in
        self.assertAlmostEqual(start_stock(outline).area, abs(area(outline)), delta=1e-3)


class SimulatorTest(unittest.TestCase):
    def test_the_turning_profile_engine_starts_from_any_body(self):
        from PathTurnSimulation.engines.turning_profile_engine import Engine

        engine = Engine()
        engine.setStock(bar().cut(bar(8)).cut(ring(12, 21, -25, 0)))  # a tube, stepped down at the front
        self.assertAlmostEqual(engine.radius, 20.0, places=6)

        def row(z):
            return [(round(low, 6), round(high, 6)) for low, high in engine.intervals(int((z - engine.z0) / engine.dz))]

        self.assertEqual(row(-40), [(8.0, 20.0)])
        self.assertEqual(row(-10), [(8.0, 12.0)])
        engine.setStock(bar())  # a plain bar goes the way it always did
        self.assertEqual(row(-10), [(0.0, 20.0)])


class JobStockTest(unittest.TestCase):
    """A job on c2_profile whose stock is a tube with a step, drawn as a body of its own."""

    def setUp(self):
        self.document = open_fixture("c2_profile")
        self.job, self.controller = make_job(self.document)
        blank = self.document.addObject("Part::Feature", "Blank")
        # 40 across with a 10 hole, the front 5 turned down to 38
        blank.Shape = Part.makeCylinder(20, 33, V(0, 0, -31.5)).cut(Part.makeCylinder(5, 33, V(0, 0, -31.5))).cut(
            ring(19, 21, -3.5, 1.5))
        old = self.job.Stock
        self.job.Stock = blank
        self.document.removeObject(old.Name)
        self.document.recompute()

    def tearDown(self):
        FreeCAD.closeDocument(self.document.Name)

    def test_the_stock_guide_starts_from_the_body(self):
        operation = PathTurnFinish.Create("TurnFinish", parentJob=self.job)
        operation.ToolController = self.controller
        self.document.recompute()
        before, complete = StockGuide().calculate(operation, path_current=False)
        self.assertFalse(complete)
        self.assertAlmostEqual(before.area, 15 * 33 - 1 * 5, places=6)
        after, complete = StockGuide().calculate(operation)
        self.assertTrue(complete)
        self.assertLess(after.area, before.area - 100)
        # The hole is still there: nothing stands nearer the axis than its wall.
        self.assertAlmostEqual(min(min(x0, x1) for x0, _, x1, _ in after.edges()), 5.0, places=6)

    def test_the_round_stock_is_as_it_was(self):
        stock = PathTurnStock.create(self.job)
        old = self.job.Stock
        self.job.Stock = stock
        self.document.removeObject(old.Name)
        self.document.recompute()
        operation = PathTurnFinish.Create("TurnFinish", parentJob=self.job)
        operation.ToolController = self.controller
        self.document.recompute()
        before, _ = StockGuide().calculate(operation, path_current=False)
        self.assertEqual(len(before.polygons()), 1)
        self.assertAlmostEqual(before.area, stock.Radius.Value * stock.Height.Value, places=6)
