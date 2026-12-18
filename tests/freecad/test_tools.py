# SPDX-License-Identifier: LGPL-2.0-or-later
"""The turning tools the addon ships beyond upstream's."""

import json
import math
import unittest

import FreeCAD
from jobs import add_tool, make_job, open_fixture, set_limit
from shapes import IN, P

from PathTurnScripts import PathTurnAddonHelpers, PathTurnFinish, PathTurnThread
from PathTurnToolLibrary import PathTurnAdapter
from protolathe.contour import Contour, distance


def edge_angles(tool):
    """Directions of the two cutting edges away from the nose, in degrees from +Z toward +X."""
    segments = PathTurnAddonHelpers.getToolSegments(tool.Shape)
    nose = next(s for s in segments if s.bulge and math.hypot(s.getCentrePoint().X, s.getCentrePoint().Z) < 1e-3)
    angles = []
    for segment in segments:
        if segment.bulge:
            continue
        for near, far in ((segment.start, segment.end), (segment.end, segment.start)):
            if min(math.hypot(near.X - end.X, near.Z - end.Z) for end in (nose.start, nose.end)) < 1e-3:
                angles.append(math.degrees(math.atan2(far.X - near.X, far.Z - near.Z)))
    return sorted(angles), nose.getRadius()


class VnmgInMvjnrTest(unittest.TestCase):
    def setUp(self):
        self.document = None

    def tearDown(self):
        if self.document:
            FreeCAD.closeDocument(self.document.Name)

    def job(self, fixture, **parameters):
        self.document = open_fixture(fixture)
        job, _first = make_job(self.document)
        controller = add_tool(job, bit="vnmg_mvjnr", number=14, **parameters)
        return job, controller

    def finish(self, job, controller, final_depth=None):
        operation = PathTurnFinish.Create("TurnFinish", parentJob=job)
        operation.ToolController = controller
        if final_depth is not None:
            set_limit(operation, "FinalDepth", final_depth * IN)
        operation.Proxy.execute(operation)
        return Contour.from_data(json.loads(operation.FinishProgram)["cuts"][0]["path"])

    def test_the_tool_library_offers_it(self):
        presets = {preset.values["name"]: preset for preset in PathTurnAdapter.tool_shape_presets()}
        self.assertIn("VNMG in MVJNR", presets)
        values = presets["VNMG in MVJNR"].values
        self.assertEqual((values["EdgeLength"], values["Compensation"]), ("16 - 9.525 mm", "Tip centre"))
        sizes = presets["VNMG in MVJNR"].fields["EdgeLength"]["choices"]
        self.assertEqual([choice.split()[0] for choice in sizes], ["06", "08", "09", "11", "13", "16", "22"])

    def test_the_insert_sits_as_it_does_in_the_holder(self):
        # MVJNR: a 93 degree holder. The leading edge clears a shoulder by 3 degrees; the 35 degree
        # insert leaves the trailing edge 52 degrees off the turned diameter.
        _, controller = self.job("c2_profile")
        (trailing, leading), nose = edge_angles(controller.Tool)
        self.assertAlmostEqual(leading, 87.0, places=3)
        self.assertAlmostEqual(trailing, 52.0, places=3)
        self.assertAlmostEqual(nose, 0.8, places=4)  # mm, a 1/32 nose

    def test_it_finishes_the_c2_profile(self):
        job, controller = self.job("c2_profile")
        path = self.finish(job, controller)
        self.assertEqual(len(path), 6)
        self.assertLess(distance(path.end, P(0.7, -1.2)), 1e-6)

    def test_it_follows_a_45_degree_relief_that_an_80_degree_insert_cannot(self):
        # The thread relief's entry descends at 45 degrees; the trailing edge has 52 to spare.
        # With a 0.4 mm nose it also fits the relief's R0.03 in corner.
        job, controller = self.job("thread_od", TipRadius="04 - 0.4 mm")
        path = self.finish(job, controller)
        self.assertEqual(len(path), 9)  # lead-in and the whole outside contour
        self.assertLess(distance(path.end, P(0.625, -1.9)), 1e-6)

    def test_its_default_nose_is_too_big_for_that_relief_corner(self):
        job, controller = self.job("thread_od")  # 0.8 mm nose against an R0.03 in (0.76 mm) corner
        with self.assertRaises(RuntimeError) as refused:
            self.finish(job, controller)
        self.assertIn("inside radius", str(refused.exception))


class CcmtInSclcrBarTest(unittest.TestCase):
    def test_the_tool_library_offers_it(self):
        presets = {preset.values["name"]: preset for preset in PathTurnAdapter.tool_shape_presets()}
        values = presets["CCMT in SCLCR bar"].values
        self.assertEqual((values["EdgeLength"], values["Compensation"]), ("06 - 6.35 mm", "Tip centre"))

    def test_the_insert_sits_as_it_does_in_the_bar(self):
        # SCLCR: a 95 degree bar. The insert clears the bore's wall and its floor by 5 degrees each.
        document = open_fixture("bushing_bore")
        try:
            job, _ = make_job(document)
            (leading, trailing), nose = edge_angles(add_tool(job, bit="ccmt_sclcr_bar", number=15).Tool)
            self.assertAlmostEqual(leading, -85.0, places=3)  # back over the floor, toward the axis
            self.assertAlmostEqual(trailing, -5.0, places=3)  # out along the wall
            self.assertAlmostEqual(nose, 0.4, places=4)  # mm, a 1/64 nose
        finally:
            FreeCAD.closeDocument(document.Name)


class CatalogueInsertsTest(unittest.TestCase):
    def test_the_tool_library_offers_them_with_their_catalogue_sizes(self):
        presets = {preset.values["name"]: preset.values for preset in PathTurnAdapter.tool_shape_presets()}
        cut_off, threading = presets["A2 cut-off 2.2 mm"], presets["NTK3R threading"]
        self.assertEqual((cut_off["Width"], cut_off["CornerRadius"]), ("2.2 mm", "0.2 mm"))
        self.assertEqual(threading["TipRadius"], "0.075 mm")

    def test_they_make_tools_of_those_sizes(self):
        document = open_fixture("thread_od")
        try:
            job, _ = make_job(document)
            blade = add_tool(job, bit="a2_cutoff_022", number=4).Tool
            insert = add_tool(job, bit="ntk3r", number=3).Tool
            self.assertAlmostEqual(blade.Width.Value, 2.2)
            self.assertAlmostEqual(blade.Shape.BoundBox.ZLength, 2.2, places=3)
            self.assertAlmostEqual(insert.TipRadius.Value, 0.075)
            self.assertTrue(PathTurnThread.is_threading_tool(insert))
        finally:
            FreeCAD.closeDocument(document.Name)


class WnmgInMwlnrTest(unittest.TestCase):
    def setUp(self):
        self.document = None

    def tearDown(self):
        if self.document:
            FreeCAD.closeDocument(self.document.Name)

    def tool(self, fixture):
        self.document = open_fixture(fixture)
        job, _first = make_job(self.document)
        return job, add_tool(job, bit="wnmg_mwlnr", number=16)

    def finish(self, job, controller):
        operation = PathTurnFinish.Create("TurnFinish", parentJob=job)
        operation.ToolController = controller
        operation.Proxy.execute(operation)
        return Contour.from_data(json.loads(operation.FinishProgram)["cuts"][0]["path"])

    def test_the_tool_library_offers_it(self):
        presets = {preset.values["name"]: preset for preset in PathTurnAdapter.tool_shape_presets()}
        values = presets["WNMG in MWLNR"].values
        self.assertEqual((values["EdgeLength"], values["Compensation"]), ("08 - 12.7 mm", "Tip centre"))
        sizes = presets["WNMG in MWLNR"].fields["EdgeLength"]["choices"]
        self.assertEqual([choice.split()[0] for choice in sizes], ["03", "04", "05", "06", "08", "10", "13"])

    def test_the_insert_sits_as_it_does_in_the_holder(self):
        # MWLNR: a 95 degree holder. The insert clears a shoulder and the turned diameter by 5 degrees each.
        _, controller = self.tool("c2_profile")
        (trailing, leading), nose = edge_angles(controller.Tool)
        self.assertAlmostEqual(leading, 85.0, places=3)
        self.assertAlmostEqual(trailing, 5.0, places=3)
        self.assertAlmostEqual(nose, 0.8, places=4)  # mm, a 1/32 nose

    def test_it_is_a_trigon(self):
        _, controller = self.tool("c2_profile")
        segments = PathTurnAddonHelpers.getToolSegments(controller.Tool.Shape)
        self.assertEqual([bool(s.bulge) for s in segments].count(True), 3)  # three rounded cutting corners
        self.assertEqual(len(segments), 9)  # and six edges, meeting sharp at the blunt corners

    def test_it_finishes_the_c2_profile(self):
        job, controller = self.tool("c2_profile")
        path = self.finish(job, controller)
        self.assertEqual(len(path), 6)
        self.assertLess(distance(path.end, P(0.7, -1.2)), 1e-6)


class LibraryListingTest(unittest.TestCase):
    def test_freecad_can_list_every_bundled_turning_tool(self):
        # FreeCAD lists and compares library tools from their stored parameters alone, without
        # opening the shape file. A turning ToolBit must survive that.
        import glob
        import os

        from jobs import ADDON
        from Path.Tool.toolbit import ToolBit

        from PathTurnScripts import PathTurnToolBit  # noqa: F401  (registers the turning shape, as at start-up)

        for path in sorted(glob.glob(os.path.join(ADDON, "Tools", "Bit", "*.fctb"))):
            with self.subTest(tool=os.path.basename(path)):
                with open(path, encoding="utf-8") as stream:
                    stored = json.load(stream)
                stored["parameter"]["Units"] = "Metric"  # FreeCAD adds this when it stores a ToolBit
                bit = ToolBit.from_dict(stored, shallow=True)
                self.assertEqual(bit.label, stored["name"])
                self.assertEqual(bit._tool_bit_shape.get_parameter("ToolPost")
                                 if "ToolPost" in stored["parameter"] else None,
                                 stored["parameter"].get("ToolPost"))
