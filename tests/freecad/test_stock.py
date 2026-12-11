# SPDX-License-Identifier: LGPL-2.0-or-later
"""Stock that FreeCAD made slightly off the spindle axis.

In the GUI FreeCAD takes a model's bounding box from its display mesh. On a round part that box
is a few thousandths of a millimetre lopsided, and the default stock is built from it. The
addon centres such stock without asking; it still asks about stock that is really off the axis.
"""

import unittest

import FreeCAD
from jobs import make_job, open_fixture

from PathTurnScripts import PathTurnAddonHelpers as helpers


class StockAxisTest(unittest.TestCase):
    def setUp(self):
        self.document = open_fixture("c2_profile")
        self.job, _ = make_job(self.document)

    def tearDown(self):
        FreeCAD.closeDocument(self.document.Name)

    def shift_stock(self, x, y=0.0):
        stock = self.job.Stock
        placement = stock.Placement
        placement.Base = placement.Base + FreeCAD.Vector(x, y, 0)
        stock.Placement = placement
        self.document.recompute()
        return helpers.stockAxisOffset(stock)

    def test_a_few_thousandths_off_is_bounding_box_noise(self):
        offset = self.shift_stock(0.00344)  # what the GUI gives this part
        self.assertGreater(offset.Length, helpers.STOCK_AXIS_TOLERANCE)
        self.assertTrue(helpers.stockOffsetIsBoundingBoxNoise(self.job, offset))
        helpers.centreStockOnAxis(self.job.Stock)
        self.assertLess(helpers.stockAxisOffset(self.job.Stock).Length, helpers.STOCK_AXIS_TOLERANCE)

    def test_stock_moved_off_the_axis_is_still_asked_about(self):
        offset = self.shift_stock(5.0)
        self.assertFalse(helpers.stockOffsetIsBoundingBoxNoise(self.job, offset))

    def test_a_model_off_the_axis_is_still_asked_about(self):
        model = self.job.Model.Group[0]
        placement = model.Placement
        placement.Base = placement.Base + FreeCAD.Vector(0.01, 0, 0)
        model.Placement = placement
        self.document.recompute()
        offset = self.shift_stock(0.003)
        self.assertFalse(helpers.stockOffsetIsBoundingBoxNoise(self.job, offset))
