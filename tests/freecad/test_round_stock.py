# SPDX-License-Identifier: LGPL-2.0-or-later
"""The stock a lathe job starts with: a cylinder exactly round the body, until it is given a size."""

import math
import os
import tempfile
import unittest
from unittest.mock import patch

import FreeCAD
import Part
import Path.Main.Job as PathJob
import Path.Main.Stock as PathStock
from jobs import FIXTURES, add_tool, open_fixture, set_limit, shipped_machine
from shapes import IN

from PathTurnScripts import PathTurnAddonHelpers as helpers
from PathTurnScripts import PathTurnFace, PathTurnFinish, PathTurnRough, PathTurnStock


def lathe(*_):
    return shipped_machine()


class RoundStockTest(unittest.TestCase):
    def setUp(self):
        self.documents = []
        patcher = patch.object(PathJob.ObjectJob, "getMachine", lathe)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        for document in self.documents:
            FreeCAD.closeDocument(document.Name)

    def bar(self, radius=10.0, length=30.0):
        """A job on a plain bar whose size can be changed."""
        document = FreeCAD.newDocument("Bar")
        self.documents.append(document)
        bar = document.addObject("Part::Cylinder", "Bar")
        bar.Radius, bar.Height, bar.Placement.Base = radius, length, FreeCAD.Vector(0, 0, -length)
        document.recompute()
        return bar, PathJob.Create("Job", [bar], None)

    def round(self, **size):
        bar, job = self.bar(**size)
        self.assertTrue(PathTurnStock.give_round_stock(job))
        job.Document.recompute()
        return bar, job

    def check(self, stock, radius, back, front):
        box = stock.Shape.optimalBoundingBox(False, False)
        self.assertAlmostEqual(stock.Radius.Value, radius, places=6)
        for got, want in ((box.XMax, radius), (box.XMin, -radius), (box.YMax, radius), (box.ZMin, back), (box.ZMax, front)):
            self.assertAlmostEqual(got, want, places=5)

    def test_it_fits_every_fixture(self):
        for name in sorted(entry[:-6] for entry in os.listdir(FIXTURES) if entry.endswith(".FCStd")):
            with self.subTest(part=name):
                document = open_fixture(name)
                self.documents.append(document)
                body = document.getObject("Body")
                job = PathJob.Create("Job", [body], None)
                self.assertTrue(PathTurnStock.give_round_stock(job))
                box, stock = body.Shape.optimalBoundingBox(False, False), job.Stock
                self.check(stock, box.XMax, box.ZMin, box.ZMax)
                self.assertLess(helpers.stockAxisOffset(stock).Length, helpers.STOCK_AXIS_TOLERANCE)
                self.assertLess(body.Shape.cut(stock.Shape).Volume, 1e-3)
                self.assertEqual(PathStock.StockType.FromStock(stock), PathStock.StockType.CreateCylinder)

    def test_corners_count(self):
        document = FreeCAD.newDocument("Square")
        self.documents.append(document)
        part = document.addObject("Part::Feature", "Square")
        part.Shape = Part.makeBox(10, 10, 5, FreeCAD.Vector(-5, -5, 0))
        self.assertAlmostEqual(PathTurnStock.round_body([part])[0], 5 * math.sqrt(2))

    def test_it_follows_the_body(self):
        bar, job = self.round()
        self.check(job.Stock, 10, -30, 0)
        bar.Radius, bar.Height = 12, 40
        job.Document.recompute()
        self.check(job.Stock, 12, -30, 10)

    def test_a_typed_radius_stays_and_the_length_follows(self):
        bar, job = self.round()
        job.Stock.Radius = 0.45 * IN
        bar.Radius, bar.Height = 9, 40
        job.Document.recompute()
        self.check(job.Stock, 0.45 * IN, -30, 10)

    def test_a_typed_length_stays_and_the_radius_follows(self):
        bar, job = self.round()
        job.Stock.Height = 31  # 1 mm to face off
        bar.Radius, bar.Height = 12, 25
        job.Document.recompute()
        self.check(job.Stock, 12, -30, 1)

    def test_a_typed_size_stays_when_the_body_comes_to_it(self):
        bar, job = self.round()
        job.Stock.Radius = 12
        for radius in (12, 9):
            bar.Radius = radius
            job.Document.recompute()
            self.check(job.Stock, 12, -30, 0)

    def test_a_moved_stock_stays(self):
        bar, job = self.round()
        job.Stock.Placement = FreeCAD.Placement(FreeCAD.Vector(0, 0, -29), FreeCAD.Rotation())
        job.Document.recompute()
        bar.Height = 25
        job.Document.recompute()
        self.check(job.Stock, 10, -29, 1)

    def test_moved_with_the_body_it_still_follows(self):
        # What the job editor does when it sets the origin: both are moved, then recomputed.
        bar, job = self.round()
        for moved in (job.Model.Group[0], job.Stock):
            moved.Placement = FreeCAD.Placement(FreeCAD.Vector(0, 0, 5), FreeCAD.Rotation()).multiply(moved.Placement)
        job.Document.recompute()
        back = job.Stock.Shape.BoundBox.ZMin
        bar.Height = 35
        job.Document.recompute()
        self.check(job.Stock, 10, back, back + 35)

    def test_undo_brings_following_back(self):
        bar, job = self.round()
        job.Document.UndoMode = 1
        job.Document.openTransaction("Radius")
        job.Stock.Radius = 15
        job.Document.commitTransaction()
        job.Document.undo()
        bar.Radius = 11
        job.Document.recompute()
        self.check(job.Stock, 11, -30, 0)

    def test_it_survives_a_file(self):
        _, job = self.round()
        job.Stock.Height = 31
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "bar.FCStd")
            job.Document.saveAs(path)
            FreeCAD.closeDocument(self.documents.pop().Name)
            document = FreeCAD.openDocument(path)
            self.documents.append(document)
            document.Bar.Radius, document.Bar.Height = 12, 50
            document.recompute()
            self.check(document.Job.Stock, 12, -30, 1)

    def test_the_choices_it_leaves_alone(self):
        def allowance(job):
            job.Stock.ExtZpos = 2

        def another(job):
            old, job.Stock = job.Stock, PathStock.CreateBox(job)
            job.Document.removeObject(old.Name)

        def moved(job):
            job.Stock.Placement.Base = FreeCAD.Vector(-10, -10, -20)

        def in_use(job):
            job.Operations.addObject(job.Document.addObject("Path::Feature", "Op"))

        for change in (allowance, another, moved, in_use):
            with self.subTest(change.__name__):
                _, job = self.bar()
                change(job)
                stock = job.Stock
                self.assertFalse(PathTurnStock.give_round_stock(job))
                self.assertEqual(job.Stock, stock)

    def test_once_only(self):
        _, job = self.round()
        old, job.Stock = job.Stock, PathStock.CreateFromBase(job)  # the default box, chosen in the job editor
        job.Document.removeObject(old.Name)
        self.assertFalse(PathTurnStock.give_round_stock(job))

    def test_a_default_stock_set_in_preferences_is_kept(self):
        _, job = self.bar()
        with patch("Path.Preferences.defaultStockTemplate", lambda: '{"version": 1, "create": "FromBase"}'):
            self.assertFalse(PathTurnStock.give_round_stock(job))

    def made(self, machine="", lathes=False, **bar):
        """A job made as FreeCAD's GUI makes one, with that one machine saved, or several of which all are lathes or not."""
        with patch.object(PathJob.ObjectJob, "setupStock", PathTurnStock.before_stock(PathJob.ObjectJob.setupStock)), \
                patch.object(PathTurnStock, "only_machine", lambda: machine), \
                patch.object(PathTurnStock, "only_lathes", lambda: lathes):
            return self.bar(**bar)[1]

    def test_a_new_job_gets_the_only_machine_and_its_round_stock(self):
        job = self.made("TRAK TRL 1630SX", lathes=True)  # setUp makes any named machine the shipped lathe
        self.assertEqual(job.Machine, "TRAK TRL 1630SX")
        self.assertIsInstance(job.Stock.Proxy, PathTurnStock.StockRoundBody)
        self.assertEqual(job.Stock.Label, "Stock")
        self.assertEqual(len([obj for obj in job.Document.Objects if obj.Name.startswith("Stock")]), 1)  # no box first
        job.Document.recompute()
        self.check(job.Stock, 10.0, -30.0, 0.0)
        self.assertFalse(PathTurnStock.give_round_stock(job))  # it has had it: a box chosen later stays
        self.assertTrue(job.TurnStockGiven)

    def test_several_lathes_give_the_stock_and_leave_the_machine_to_be_chosen(self):
        with patch.object(PathJob.ObjectJob, "getMachine", lambda _: None):
            job = self.made(lathes=True)
        self.assertEqual(job.Machine, "")
        self.assertIsInstance(job.Stock.Proxy, PathTurnStock.StockRoundBody)

    def test_a_mill_among_them_leaves_the_job_as_freecad_makes_it(self):
        with patch.object(PathJob.ObjectJob, "getMachine", lambda _: None):
            job = self.made()
        self.assertEqual(job.Machine, "")
        self.assertIsInstance(job.Stock.Proxy, PathStock.StockFromBase)

    def test_the_only_machine_is_chosen_though_it_is_a_mill(self):
        from types import SimpleNamespace

        mill = SimpleNamespace(linear_axes={"X": 1, "Y": 1, "Z": 1})
        with patch.object(PathJob.ObjectJob, "getMachine", lambda _: mill):
            job = self.made("Some mill")
        self.assertEqual(job.Machine, "Some mill")
        self.assertIsInstance(job.Stock.Proxy, PathStock.StockFromBase)

    def test_a_default_stock_in_the_preferences_is_freecads_to_make(self):
        with patch("Path.Preferences.defaultStockTemplate", lambda: '{"version": 1, "create": "FromBase"}'):
            job = self.made("TRAK TRL 1630SX", lathes=True)
        self.assertEqual(job.Machine, "TRAK TRL 1630SX")
        self.assertIsInstance(job.Stock.Proxy, PathStock.StockFromBase)

    def test_trouble_with_the_machines_does_not_stop_a_job_being_made(self):
        def broken():
            raise RuntimeError("no machines to be had")

        with patch.object(PathJob.ObjectJob, "setupStock", PathTurnStock.before_stock(PathJob.ObjectJob.setupStock)), \
                patch.object(PathTurnStock, "only_machine", broken):
            _, job = self.bar()
        self.assertIsInstance(job.Stock.Proxy, PathStock.StockFromBase)

    def test_only_lathes_goes_by_the_machines_that_are_saved(self):
        from types import SimpleNamespace

        from Machine.models.machine import MachineFactory

        machines = {"lathe.fcm": shipped_machine(), "mill.fcm": SimpleNamespace(linear_axes={"X": 1, "Y": 1, "Z": 1})}

        def saved(*names):
            return patch.object(MachineFactory, "list_configuration_files", lambda: [(name, name) for name in names])

        with patch.object(MachineFactory, "load_configuration", lambda name: machines[name]):
            for names, wanted in (((), False), (("lathe.fcm",), True), (("lathe.fcm", "mill.fcm"), False),
                                  (("lathe.fcm", "gone.fcm"), False)):  # one that cannot be read: nothing is known
                with self.subTest(names), saved(*names):
                    self.assertEqual(PathTurnStock.only_lathes(), wanted)
            for names, wanted in (((), ""), (("mill.fcm",), "mill.fcm"), (("lathe.fcm", "mill.fcm"), "")):
                with self.subTest(names), saved(*names):
                    self.assertEqual(PathTurnStock.only_machine(), wanted)  # the name the job editor lists it by

    def test_a_mill_keeps_its_box_and_a_turning_tool_makes_a_lathe_job(self):
        with patch.object(PathJob.ObjectJob, "getMachine", lambda _: None):
            _, job = self.bar()
            self.assertFalse(PathTurnStock.give_round_stock(job))
            add_tool(job)
            self.assertTrue(PathTurnStock.give_round_stock(job))

    def test_freecads_own_cylinder_fits_in_a_lathe_job(self):
        original = PathStock.CreateCylinder
        self.addCleanup(setattr, PathStock, "CreateCylinder", original)
        PathTurnStock.install()
        _, job = self.bar()
        self.assertAlmostEqual(PathStock.CreateCylinder(job, axis="Z").Radius.Value, 10)
        self.assertAlmostEqual(PathStock.CreateCylinder(job, 20, 50).Radius.Value, 20)
        with patch.object(PathJob.ObjectJob, "getMachine", lambda _: None):
            self.assertAlmostEqual(PathStock.CreateCylinder(job, axis="Z").Radius.Value, 10 * math.sqrt(2), places=2)

    def test_an_operation_goes_out_to_the_stock_until_it_has_a_limit(self):
        bar, job = self.round(radius=0.44 * IN)
        tool = add_tool(job, bit="vnmg_mvjnr", number=2)
        finish = PathTurnFinish.Create("Finish", parentJob=job)
        finish.ToolController = tool
        self.assertAlmostEqual(finish.MaxDiameter.Value, 0.88 * IN, places=6)
        bar.Radius = 12
        job.Document.recompute()
        finish.Proxy.execute(finish)
        self.assertAlmostEqual(finish.MaxDiameter.Value, 24, places=6)
        finish.MaxDiameter = 24.5
        bar.Radius = 12.1
        job.Document.recompute()
        finish.Proxy.execute(finish)
        self.assertAlmostEqual(finish.MaxDiameter.Value, 24.5, places=6)

    def test_operations_cut_from_it(self):
        document = open_fixture("c2_profile")
        self.documents.append(document)
        job = PathJob.Create("Job", [document.Body], None)
        PathTurnStock.give_round_stock(job)
        tool = add_tool(job, bit="vnmg_mvjnr", number=2)
        for module in (PathTurnRough, PathTurnFinish):
            operation = module.Create(module.__name__.split(".")[-1], parentJob=job)
            operation.ToolController = tool
            set_limit(operation, "FinalDepth", -1.1 * IN)
            operation.Proxy.execute(operation)
            self.assertTrue([command for command in operation.Path.Commands if command.Name == "G1"])
        face = PathTurnFace.Create("Face", parentJob=job)
        face.ToolController = tool
        job.Operations.Group = [face, *job.Operations.Group[:-1]]  # facing comes first: the others cut the front away
        with self.assertRaisesRegex(RuntimeError, "no stock in front"):  # exactly round the body
            document.recompute()
            face.Proxy.execute(face)
        job.Stock.Height = job.Stock.Height.Value + 1
        document.recompute()
        face.Proxy.execute(face)
        self.assertTrue([command for command in face.Path.Commands if command.Name == "G1"])
