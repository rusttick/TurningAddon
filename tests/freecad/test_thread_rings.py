# SPDX-License-Identifier: LGPL-2.0-or-later
"""Threads in the simulator and the stock guide: rings of the right depth, in the right places."""

import unittest

import FreeCAD
import Part
from jobs import add_tool, make_job, open_fixture, turned
from shapes import IN

from PathTurnScripts import PathTurnThread
from PathTurnScripts.PathTurnStockPreview import StockGuide
from PathTurnSimulation.engines import dexel_engine, turning_profile_engine

PITCH = IN / 8


class ThreadRingsTest(unittest.TestCase):
    def setUp(self):
        self.document = None

    def tearDown(self):
        if self.document:
            FreeCAD.closeDocument(self.document.Name)

    def thread(self, fixture, diameter, mode="External", tip=0.4):
        """A 1-8 thread on the fixture's face, its stock a plain cylinder."""
        self.document = open_fixture(fixture)
        job, _ = make_job(self.document)
        body = job.Model.Group[0]
        box = body.Shape.BoundBox
        stock = self.document.addObject("Part::Cylinder", "Bar")
        stock.Radius, stock.Height = box.XMax + 1, box.ZLength + 1
        stock.Placement.Base.z = box.ZMin
        if mode == "Internal":  # a thread in a bore is cut in a hole that is there: the fixture's own
            self.document.recompute()
            bored = self.document.addObject("Part::Feature", "Bored")
            hole = Part.makeCylinder(diameter * IN / 2, box.ZLength + 1, FreeCAD.Vector(0, 0, box.ZMin))
            bored.Shape = stock.Shape.cut(hole)
            self.document.removeObject(stock.Name)
            stock = bored
        job.Stock = stock
        if mode == "External":
            turned(job)  # the thread's blank, turned to size on that bar
        controller = add_tool(job, bit="threading", number=12, Mode=mode, TipRadius=tip)
        operation = PathTurnThread.Create("TurnThread", parentJob=job)
        operation.ToolController = controller
        face = next(f"Face{number}" for number, face in enumerate(body.Shape.Faces, 1)
                    if isinstance(face.Surface, Part.Cylinder)
                    and abs(2 * face.Surface.Radius - diameter * IN) < 0.01)
        operation.Base = [(body, [face])]
        operation.Proxy.setThread(operation, "Imperial", PITCH)
        self.document.recompute()
        self.assertTrue(operation.Path.Commands)
        return operation

    def cut(self, engine, operation, blank):
        """Play the operation's path on a blank, as the simulator does."""
        engine.setStock(blank)
        engine.setTurningTool(operation.ToolController.Tool.Shape)
        engine.setOperation(1)
        engine.setThread((operation.Pitch.Value, operation.Proxy.stroke(operation)[1]))
        x = z = None
        for command in operation.Path.Commands:
            x, z = command.Parameters.get("X", x), command.Parameters.get("Z", z)
            if x is not None and z is not None:
                engine.processPosition(FreeCAD.Placement(FreeCAD.Vector(x, 0, z), FreeCAD.Rotation()))
        return engine

    @staticmethod
    def surface(engine, z, inner=False):
        row = int((z - engine.z0) / engine.dz)
        edges = engine.intervals(row)
        return edges[0][0] if inner else edges[-1][1]

    def blank(self, operation, length=40.0):
        return Part.makeCylinder(operation.MaxDiameter.Value / 2, length, FreeCAD.Vector(0, 0, -length))

    def test_an_outside_thread_has_its_diameters_and_its_class(self):
        operation = self.thread("thread_od", 0.9905)
        engine = self.cut(turning_profile_engine.Engine(), operation, self.blank(operation))
        end, root = operation.Proxy.stroke(operation)[1], operation.MinDiameter.Value / 2
        for turns in (1, 2, 5):  # a ring at every pitch from the end of the thread
            self.assertAlmostEqual(self.surface(engine, end + turns * PITCH), root, places=2)
            crest = self.surface(engine, end + (turns + 0.5) * PITCH)
            self.assertAlmostEqual(crest, operation.MaxDiameter.Value / 2, places=3)
        # On the pitch diameter a ridge is as wide as a groove: half the length is above it.
        radii = sorted(self.surface(engine, end + PITCH * (2 + index / 400)) for index in range(800))
        low, high = operation.Proxy.thread_spec(operation).limits.pitch_diameter
        self.assertTrue(low < 2 * radii[400] < high, 2 * radii[400] / IN)

    def test_an_inside_thread_is_cut_outward_from_the_bore(self):
        operation = self.thread("thread_id", 0.876, mode="Internal", tip=0.25)
        bore = operation.MinDiameter.Value / 2
        engine = turning_profile_engine.Engine()
        engine.setStock(Part.makeCylinder(bore + 8, 40, FreeCAD.Vector(0, 0, -40)))
        engine.setProfile([(0, 0), (bore, 0), (bore, 1), (0, 1)])
        engine.setOperation(1)
        engine.cut((0, 1), (0, -42))
        stock, engine.setStock = engine, lambda _: None  # keep the bored blank
        self.cut(stock, operation, None)
        inside = operation.Proxy.stroke(operation)[1] + 4 * PITCH
        self.assertAlmostEqual(self.surface(stock, inside, inner=True), operation.MaxDiameter.Value / 2, places=2)
        self.assertAlmostEqual(self.surface(stock, inside + PITCH / 2, inner=True), bore, places=3)

    def test_a_turning_cut_after_a_thread_sweeps_again(self):
        operation = self.thread("thread_od", 0.9905)
        engine = self.cut(turning_profile_engine.Engine(), operation, self.blank(operation))
        engine.setThread(None)
        engine.setOperation(2)
        radius = operation.MinDiameter.Value / 2 - 1
        for z in (5, -20):
            engine.processPosition(FreeCAD.Placement(FreeCAD.Vector(radius, 0, z), FreeCAD.Rotation()))
        for z in (-3.0, -4.3, -10.1):
            self.assertLessEqual(self.surface(engine, z), radius + 1e-3)

    def test_which_engines_cut_threads(self):
        # The simulator leaves a thread's moves out for an engine without setThread, and says so.
        self.assertTrue(hasattr(turning_profile_engine.Engine(), "setThread"))
        self.assertFalse(hasattr(dexel_engine.Engine(), "setThread"))

    def test_the_stock_guide_shows_the_rings(self):
        operation = self.thread("thread_od", 0.9905)
        stock, complete = StockGuide().calculate(operation)
        self.assertTrue(complete)
        root = operation.MinDiameter.Value / 2
        end = operation.Proxy.stroke(operation)[1]
        deepest = [z for x0, z0, x1, z1 in stock.edges() for x, z in ((x0, z0), (x1, z1))
                   if abs(x - root) < 0.01 and z > end - PITCH / 2]
        grooves = sorted({round((z - end) / PITCH) for z in deepest})
        self.assertEqual(grooves[:6], [0, 1, 2, 3, 4, 5])  # a ring at every pitch from where the tip stops
