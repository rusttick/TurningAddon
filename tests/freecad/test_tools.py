# SPDX-License-Identifier: LGPL-2.0-or-later
"""The turning tools the addon ships beyond upstream's."""

import json
import math
import unittest

import FreeCAD
from jobs import add_tool, make_job, open_fixture, set_limit, turned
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


class LaydownThreadingTest(unittest.TestCase):
    """A laydown threading insert: a tooth with the insert's side face on the chuck side and shoulders beside it."""

    def setUp(self):
        self.document = open_fixture("thread_shoulder")
        self.job, _ = make_job(self.document)
        turned(self.job)

    def tearDown(self):
        FreeCAD.closeDocument(self.document.Name)

    def outline(self, bit, **parameters):
        tool = add_tool(self.job, bit=bit, number=20 + len(self.job.Tools.Group), **parameters).Tool
        segments = PathTurnAddonHelpers.getToolSegments(tool.Shape)
        return tool, segments, [(point.X, point.Z) for segment in segments for point in (segment.start, segment.end)]

    def test_the_tool_library_offers_the_catalogue_inserts(self):
        presets = {preset.values["name"]: preset.values for preset in PathTurnAdapter.tool_shape_presets()}
        for name, to_side, setback, radius in (("16ER A60 laydown", "0.9 mm", "0.7 mm", "0.06 mm"),
                                                ("16ER AG60 laydown", "1.6 mm", "1.2 mm", "0.06 mm"),
                                                ("16ER G60 laydown", "1.6 mm", "1.2 mm", "0.22 mm"),
                                                ("16ER 1.5 ISO laydown", "0.9 mm", "0.7 mm", "0.19 mm")):
            values = presets[name]
            self.assertEqual((values["ProfileDistanceX"], values["ProfileDistanceY"], values["TipRadius"]),
                             (to_side, setback, radius), name)

    def test_the_side_face_is_the_profile_distance_from_the_tip(self):
        tool, segments, points = self.outline("laydown_16er_ag60")
        self.assertTrue(PathTurnThread.is_threading_tool(tool))
        (tip,) = [segment for segment in segments if segment.bulge]
        self.assertAlmostEqual(tip.getRadius(), 0.06, places=4)
        self.assertAlmostEqual(min(x for x, _ in points), 0.03, places=3)  # the tip's arc ends just above the tip
        self.assertAlmostEqual(min(z for _, z in points), -1.6, places=4)  # nothing is nearer the chuck
        face = [x for x, z in points if abs(z + 1.6) < 1e-4]
        self.assertGreater(max(face) - min(face), 12.0)  # and it is a face, the insert's whole side
        # A partial profile's flank runs into that face, 1.59 over the tip's width: its tooth is that tall.
        self.assertAlmostEqual(min(face), (1.59 - 0.06) / math.tan(math.radians(30)) + 0.03 + 0.0145, delta=0.02)
        # On the other side a shoulder at that height, then the triangle falls away to its far corner.
        shoulder = [z for x, z in points if abs(x - min(face)) < 1e-4 and z > 0]
        self.assertGreater(max(shoulder) - min(shoulder), 3.0)
        self.assertAlmostEqual(max(z for _, z in points), -1.6 + 1.5 * 9.525, places=3)

    def test_a_full_profile_has_shoulders_at_the_depth_of_its_thread(self):
        _, _, points = self.outline("laydown_16er_15iso")
        shoulders = sorted(z for x, z in points if abs(x - 0.92) < 1e-4)
        self.assertEqual(len(shoulders), 8)  # two ends of each shoulder, each the end of two edges
        self.assertAlmostEqual(shoulders[0], -0.9, places=4)  # on the chuck side as far as the side face
        self.assertLess(shoulders[2], -0.6)
        self.assertGreater(shoulders[-1], 1.9)

    def test_a_bar_has_its_side_face_toward_the_chuck_too(self):
        _, _, points = self.outline("laydown_16er_ag60", Mode="Internal")
        self.assertAlmostEqual(min(z for _, z in points), -1.6, places=4)
        self.assertAlmostEqual(max(x for x, _ in points), -0.03, places=3)  # its tip points away from the axis

    def thread(self, bit, **parameters):
        controller = add_tool(self.job, bit=bit, number=20 + len(self.job.Tools.Group), **parameters)
        controller.SpindleSpeed = 300
        operation = PathTurnThread.Create("TurnThread", parentJob=self.job)
        operation.ToolController = controller
        operation.Proxy.addBase(operation, self.job.Model.Group[0], "Face2")  # the 1.000 diameter
        operation.Proxy.setThread(operation, "Imperial", IN / 12, fit="3A")
        return operation

    def test_a_thread_stops_farther_from_a_shoulder_than_with_a_plain_tooth(self):
        # The shoulder at Z-0.75 in stands higher than either tooth: the insert's side face is 1.6 from the tip,
        # a plain tooth 2.4 wide has its corner at 1.2.
        ends = []
        for bit, parameters in (("laydown_16er_ag60", {}), ("threading", {"Width": "2.4 mm", "TipRadius": 0.06})):
            operation = self.thread(bit, **parameters)
            operation.Proxy.execute(operation)
            self.assertAlmostEqual(operation.FinalDepth.Value, -0.75 * IN + 0.1, places=6)  # the tool goes as far with either
            ends.append(operation.Proxy.stroke(operation)[1])
        self.assertAlmostEqual(ends[0] - ends[1], 1.6 - 1.2, places=3)

    def test_it_cuts_a_thread_and_the_stock_shows_it(self):
        # The stock is cut with the outline's convex pieces: the tooth, and the body with its shoulders.
        from PathTurnScripts.PathTurnStockPreview import StockBefore, tool_pieces, tool_polygon

        operation = self.thread("laydown_16er_ag60")
        operation.Proxy.execute(operation)
        self.assertTrue(operation.Path.Commands)
        _, outline = tool_polygon(operation)
        self.assertGreater(len(tool_pieces(outline)), 1)
        after = PathTurnThread.Create("After", parentJob=self.job)  # what an operation after it starts from
        material = StockBefore(after).material
        root, face, end = operation.MinDiameter.Value / 2, 12.7, operation.Proxy.stroke(operation)[1]
        pitch = IN / 12
        self.assertAlmostEqual(material.outer(end + 3 * pitch), root, delta=0.02)  # a groove at every pitch
        self.assertAlmostEqual(material.outer(end + 3.5 * pitch), face, delta=0.02)  # and the crest between them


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


class LeftHandHoldersTest(unittest.TestCase):
    """MVJNL and MWLNL: the right-hand holders' mirror images, with the same inserts."""

    PAIRS = (("vnmg_mvjnr", "vnmg_mvjnl", "VNMG in MVJNL"), ("wnmg_mwlnr", "wnmg_mwlnl", "WNMG in MWLNL"))

    def test_the_tool_library_offers_them_with_the_right_hand_ones_insert(self):
        presets = {preset.values["name"]: preset.values for preset in PathTurnAdapter.tool_shape_presets()}
        for _, _, name in self.PAIRS:
            with self.subTest(tool=name):
                same = presets[name[:-1] + "R"]
                for field in ("EdgeLength", "TipRadius", "Thickness", "Compensation", "ToolPost"):
                    self.assertEqual(presets[name][field], same[field])

    def test_the_insert_sits_as_in_the_right_hand_holder_seen_in_a_mirror(self):
        document = open_fixture("c2_profile")
        try:
            job, _ = make_job(document)
            for number, (right, left, name) in enumerate(self.PAIRS):
                with self.subTest(tool=name):
                    edges, nose = edge_angles(add_tool(job, bit=right, number=20 + number).Tool)
                    tool = add_tool(job, bit=left, number=30 + number).Tool
                    mirrored, same_nose = edge_angles(tool)
                    for angle, wanted in zip(mirrored, sorted(180 - edge for edge in edges)):
                        self.assertAlmostEqual(angle, wanted, places=3)
                    self.assertAlmostEqual(same_nose, nose, places=4)
                    # the insert's body is on the chuck side of its nose
                    self.assertAlmostEqual(tool.Shape.BoundBox.ZMax, nose, places=3)
        finally:
            FreeCAD.closeDocument(document.Name)

    def test_the_edges_are_the_holders_angles(self):
        document = open_fixture("c2_profile")
        try:
            job, _ = make_job(document)
            # From +Z toward +X: the leading edge leans 3 or 5 degrees back from a shoulder that faces the chuck.
            for number, (bit, wanted) in enumerate((("vnmg_mvjnl", (93.0, 128.0)), ("wnmg_mwlnl", (95.0, 175.0)))):
                with self.subTest(tool=bit):
                    edges, _ = edge_angles(add_tool(job, bit=bit, number=40 + number).Tool)
                    for angle, expected in zip(edges, wanted):
                        self.assertAlmostEqual(angle, expected, places=3)
        finally:
            FreeCAD.closeDocument(document.Name)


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


class InsertAgainstThreadTest(unittest.TestCase):
    """An insert with shoulders cuts only the threads its tooth is for."""

    def setUp(self):
        self.document = FreeCAD.newDocument("Stud")
        self.model = self.document.addObject("Part::Feature", "Stud")
        import Part

        shank = Part.makeCylinder(11.9 / 2, 30, FreeCAD.Vector(0, 0, -30))  # an M12 blank
        self.model.Shape = shank.fuse(Part.makeCylinder(9, 10, FreeCAD.Vector(0, 0, -40))).removeSplitter()
        self.job, _ = make_job(self.document, self.model)
        turned(self.job)
        self.job.Machine = "TRAK TRL 1630SX"

    def tearDown(self):
        FreeCAD.closeDocument(self.document.Name)

    def thread(self, bit, pitch):
        controller = add_tool(self.job, bit=bit, number=20 + len(self.job.Tools.Group))
        controller.SpindleSpeed = 300
        operation = PathTurnThread.Create("TurnThread", parentJob=self.job)
        operation.ToolController = controller
        face = next(f"Face{number}" for number, face in enumerate(self.model.Shape.Faces, 1)
                    if getattr(face.Surface, "Radius", 0) and abs(face.Surface.Radius - 11.9 / 2) < 1e-6)
        operation.Base = [(self.model, [face])]
        operation.Proxy.setThread(operation, "Metric", pitch)
        return operation

    def refusal(self, operation):
        with self.assertRaises(RuntimeError) as refused:
            operation.Proxy.execute(operation)
        operation.Active = False
        return str(refused.exception)

    def test_a_full_profile_cuts_its_own_pitch_and_tops_the_crests(self):
        from jobs import shipped_machine
        from Path.Post.Processor import PostProcessorFactory

        operation = self.thread("laydown_16er_15iso", 1.5)
        operation.Proxy.execute(operation)
        height, full, leaves = operation.Proxy.tooth(operation)
        self.assertAlmostEqual(height, 0.92, places=4)
        self.assertEqual(full, 1.5)
        # Cut to a minor diameter of 10.005 for the middle of 6g, the shoulders leave 10.005 + 2 x 0.92.
        self.assertAlmostEqual(leaves, operation.MinDiameter.Value + 1.84, places=6)
        summary = operation.Proxy.face_summary(operation)
        self.assertIn("A full-profile insert: its shoulders top the crests and leave a major diameter of 11.845 mm.", summary)
        self.assertNotIn("outside the class", summary)  # M12 x 1.5-6g: 11.732 to 11.968
        processor = PostProcessorFactory.get_post_processor({"job": self.job, "operations": [operation]}, "prototrak")
        processor._machine = shipped_machine()
        ((_, text),) = processor.export2()
        self.assertIn("(T22 FULL PROFILE: ITS SHOULDERS TOP THE CRESTS AND LEAVE X0.4663)\r\n", text)
        self.assertIn("(T22 ZERO: TOUCH ITS CHUCK SIDE ON THE FACE, SET Z +0.0354)\r\n", text)  # 0.9 mm to its side face

    def test_a_full_profile_is_refused_on_another_pitch(self):
        message = self.refusal(self.thread("laydown_16er_15iso", 1.25))
        self.assertIn("is a full-profile insert for a pitch of 1.500 mm. This thread's pitch is 1.250 mm", message)

    def test_a_tooth_too_short_for_the_thread_is_refused(self):
        # The A60's tooth is 1.48 mm tall: enough for 1.75 mm of pitch, 1.07 mm deep, and not for 3 mm, 1.84 deep.
        fine = self.thread("laydown_16er_a60", 1.75)
        fine.Proxy.execute(fine)
        self.assertTrue(fine.Path.Commands)
        fine.Active = False
        message = self.refusal(self.thread("laydown_16er_a60", 3.0))
        self.assertIn("has a tooth 1.48", message)
        self.assertIn("the insert's shoulders would cut the crests away", message)
        plain = self.thread("threading", 3.0)  # a plain tooth 8 mm wide is 6.9 tall
        plain.Proxy.execute(plain)
        self.assertTrue(plain.Path.Commands)
