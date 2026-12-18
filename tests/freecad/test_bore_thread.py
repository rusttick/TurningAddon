# SPDX-License-Identifier: LGPL-2.0-or-later
"""Internal threads, cut on a bore of the model."""

import unittest

import FreeCAD
import Part
import Path.Main.Job as PathJob
from jobs import MACHINE, add_tool, golden, make_job, open_fixture, set_limit, shipped_machine
from Path.Post.Processor import PostProcessorFactory
from shapes import IN
from test_bore_finish import sleeve

from PathTurnScripts import PathTurnThread
from PathTurnScripts.PathTurnBore import ensure_smallest_bore
from PathTurnScripts.PathTurnThread import BORE_LANE
from protolathe.converter import events

BORE = 0.438  # in: the radius of fixture thread_id's tap-drill bore
MIDDLE = 0.9232  # in: the middle of 1-8 UNC-2B's pitch diameter, 0.9188 to 0.9276
TIP = 0.25  # mm: an insert made for 8 threads per inch inside


def bore_face(shape, radius):
    """The name of the bore of that radius, in inches."""
    return next(f"Face{index}" for index, face in enumerate(shape.Faces, 1)
                if isinstance(face.Surface, Part.Cylinder) and abs(face.Surface.Radius - radius * IN) < 1e-3)


class BoreThreadTest(unittest.TestCase):
    def setUp(self):
        self.document = None

    def tearDown(self):
        if self.document is not None:
            FreeCAD.closeDocument(self.document.Name)

    def thread(self, part="thread_id", radius=None, tpi=8, tip=TIP, mode="Internal", smallest_bore=0.6 * IN,
               **settings):
        """An internal 1-8 UNC-2B on a bore of a fixture or of a given solid."""
        model = None
        if isinstance(part, str):
            self.document = open_fixture(part)
        else:
            self.document = FreeCAD.newDocument("Bore")
            model = self.document.addObject("Part::Feature", "Part")
            model.Shape = part
        self.job, _ = make_job(self.document, model)
        self.job.Machine = MACHINE
        controller = add_tool(self.job, bit="threading", number=16, Mode=mode, TipRadius=tip)
        controller.SpindleSpeed = 300
        ensure_smallest_bore(controller)
        controller.TurnSmallestBore = smallest_bore
        operation = PathTurnThread.Create("TurnThread", parentJob=self.job)
        operation.ToolController = controller
        for name, value in settings.items():
            setattr(operation, name, value)
        base = self.job.Model.Group[0]
        radius = radius or (base.Shape.getElement("Face3").Surface.Radius / IN if part == "thread_id" else BORE)
        operation.Proxy.addBase(operation, base, bore_face(base.Shape, radius))
        operation.Proxy.setThread(operation, "Imperial", IN / tpi)
        return operation

    def depths(self, operation):
        operation.Proxy.execute(operation)
        return round(operation.StartDepth.Value / IN, 6), round(operation.FinalDepth.Value / IN, 6)

    def refusal(self, operation):
        with self.assertRaises(RuntimeError) as refused:
            operation.Proxy.execute(operation)
        self.assertEqual(operation.Path.Commands, [])
        return str(refused.exception)

    def post(self, operation):
        processor = PostProcessorFactory.get_post_processor(
            {"job": self.job, "operations": [operation]}, "prototrak")
        processor._machine = shipped_machine()
        ((_, text),) = processor.export2()
        return text

    def test_the_bore_is_the_minor_diameter_and_the_class_gives_the_major(self):
        operation = self.thread()
        self.assertEqual(self.depths(operation), (0.375, -1.125))  # one pitch past the back of the collar
        self.assertAlmostEqual(operation.MinDiameter.Value, 22.25, places=6)
        self.assertAlmostEqual(operation.MaxDiameter.Value / IN, MIDDLE + 0.108253 - 2 * TIP / IN, places=4)
        summary = operation.Proxy.face_summary(operation)
        self.assertIn("Bore 22.250 mm", summary)
        self.assertIn("through the part", summary)
        self.assertIn("1-8 UNC-2B: minor", summary)

    def test_the_posted_thread(self):
        operation = self.thread(SpringPasses=1)
        self.depths(operation)
        text = self.post(operation)
        self.assertEqual(text, golden("thread_id.CAM", text))
        self.assertIn("(T16 THREAD 1-8 UNC-2B: BORE X0.8760 CUT TO X1.0118, TIP R0.0098)\r\n", text)
        self.assertIn("(T16 RUNS 0.1250 PAST THE BACK OF THE PART, TO Z-1.1250. CHECK THE CHUCK)\r\n", text)
        self.assertIn("G138 XB+1.0118A ZB+0.3750A XM+0.8760A XE+1.0118A ZE-1.1250A PI0.1250 NP08 SP01 A29.500 SI0 ",
                      text)
        before, thread, after = events(text)[-3:]
        self.assertEqual((before.kind, thread.kind, after.kind), ("POSITION", "THREAD", "POSITION"))
        lane = round(0.8760 - 2 * BORE_LANE / IN, 4)
        self.assertAlmostEqual(before.end[0], lane, places=3)  # the tool waits inside the bore's diameter
        # A G00 back to there after the thread would make no event (machine test D5), so only the one aside is written.
        self.assertEqual(text.count(f"G00 X{lane:.4f}"), 1)
        self.assertGreater(after.end[0], 2.0)

    def test_the_display_passes(self):
        operation = self.thread(SpringPasses=2)
        self.depths(operation)
        feeds = [c.Parameters for c in operation.Path.Commands if c.Name == "G1"]
        radii = [feed["X"] for feed in feeds]
        self.assertEqual(radii, sorted(radii))  # outward, from the bore
        self.assertGreater(radii[0], 22.25 / 2)
        for radius in radii[-3:]:  # the last pass and two spring passes
            self.assertAlmostEqual(radius, operation.MaxDiameter.Value / 2, places=6)
        self.assertTrue(all(abs(feed["K"] - IN / 8) < 1e-9 for feed in feeds))
        rapids = [c.Parameters["X"] for c in operation.Path.Commands if c.Name == "G0" and c.Parameters["Z"] < 0]
        self.assertTrue(all(x < 22.25 / 2 for x in rapids))  # it pulls out toward the axis

    def test_the_run_out_is_a_setting(self):
        self.assertAlmostEqual(self.depths(self.thread(RunOut=2.0))[1], -1.25, places=6)

    def test_an_external_tool_is_refused(self):
        self.assertIn("Internal", self.refusal(self.thread(mode="External")))

    def test_a_job_with_only_an_internal_tool_takes_a_thread(self):
        self.document = open_fixture("thread_id")
        job = PathJob.Create("Job", [self.document.getObject("Body")], None)
        controller = add_tool(job, bit="threading", number=16, Mode="Internal", TipRadius=TIP)
        operation = PathTurnThread.Create("TurnThread", parentJob=job)  # no face yet: either side will do
        self.assertEqual(operation.ToolController, controller)
        base = job.Model.Group[0]
        operation.Proxy.addBase(operation, base, "Face4")  # the outside
        self.assertFalse(operation.Proxy.isToolSupported(operation, controller.Tool))
        operation.Base = [(base, ("Face3",))]
        self.assertTrue(operation.Proxy.isToolSupported(operation, controller.Tool))

    def test_an_external_class_is_refused(self):
        operation = self.thread()
        operation.ThreadClass = "2A"
        self.assertIn("2A is not a class for internal threads", self.refusal(operation))

    def test_a_bore_outside_the_class_is_warned_of_and_posted(self):
        operation = self.thread(sleeve((0.450, 0, -1.0), length=1.0), radius=0.450)
        self.depths(operation)
        self.assertIn("1-8 UNC-2B takes a bore of", operation.Proxy.face_summary(operation))
        self.assertIn("(X0.9000 IS OUTSIDE THE MINOR LIMITS)", self.post(operation))

    def test_a_blunt_tip_is_warned_of_and_posted(self):
        # The flanks must be straight out to the bolt's 1.0000: a tip of 0.0105 at the most.
        operation = self.thread(tip=0.4)
        self.depths(operation)
        self.assertIn("too blunt for 1-8 UNC-2B", operation.Proxy.face_summary(operation))
        self.assertIn("(T16 TIP IS TOO BLUNT: THE BOLT NEEDS R0.0105 OR LESS)", self.post(operation))

    def test_a_blind_bore_needs_a_relief_or_ends_in_material(self):
        operation = self.thread(sleeve((BORE, 0, -1.0), length=1.5))
        self.assertIn("Ends In Material", self.refusal(operation))
        operation.EndsInMaterial = True
        start, final = self.depths(operation)
        self.assertAlmostEqual(start, 0.375, places=6)
        self.assertTrue(-0.9 < final < -0.6, final)  # the insert is as wide as its whole height, down to the axis
        text = self.post(operation)
        self.assertIn(f"RUNS OUT AT Z{final:.4f}, NO RELIEF)", text)
        self.assertIn("(T16 END OF THE BAR NOT CHECKED AGAINST THE BORE'S FLOOR AT Z-1.0000)", text)
        self.assertNotIn("PAST THE BACK", text)

    def test_a_blind_bore_with_a_relief(self):
        operation = self.thread(sleeve((BORE, 0, -1.5), (0.55, -1.0, -1.5), length=2.0))
        final = self.depths(operation)[1]
        self.assertTrue(-1.25 <= final < -1.0, final)

    def test_a_typed_depth_is_checked(self):
        operation = self.thread()
        set_limit(operation, "FinalDepth", -0.5 * IN)  # in the middle of the bore, with nowhere to run out
        self.assertIn("hit the bore at the end of the thread", self.refusal(operation))
        operation.EndsInMaterial = True  # allowed to
        self.assertAlmostEqual(self.depths(operation)[1], -0.5, places=6)
        blind = self.thread(sleeve((BORE, 0, -1.0), length=1.5), EndsInMaterial=True)
        for final in (-0.98, -1.2):  # into the floor, and past it
            set_limit(blind, "FinalDepth", final * IN)
            self.refusal(blind)

    def test_a_thread_behind_a_narrower_mouth_is_refused(self):
        operation = self.thread(sleeve((0.40, 0, -1.5), (BORE, -0.5, -1.5), length=1.5))
        self.refusal(operation)

    def test_a_thread_behind_a_counterbore(self):
        operation = self.thread(sleeve((BORE, 0, -2.0), (0.7, 0, -1.0), length=2.0))
        self.assertEqual(self.depths(operation), (-0.625, -2.125))
        text = self.post(operation)
        ahead = text.split("G138")[0].split("\r\n")[-4:-1]  # in front of the part before it goes in
        # In front of the part by the clearance and by the insert's own reach toward the chuck: it crosses the face.
        self.assertTrue(ahead[0].endswith("Z0.3150") and "Z" not in ahead[1], ahead)
        self.assertTrue(ahead[2].endswith("Z-0.6250"), ahead)

    def test_the_bar_must_fit(self):
        self.assertIn("bar does not fit", self.refusal(self.thread(smallest_bore=0.83 * IN)))  # 0.826 left
        self.depths(self.thread(smallest_bore=0.82 * IN))
        operation = self.thread(smallest_bore=0)
        self.depths(operation)
        self.assertIn("(T16 BAR NOT CHECKED AGAINST THE BORE)", self.post(operation))

    def test_a_bore_too_small_for_the_insert(self):
        operation = self.thread(sleeve((0.13, 0, -0.5), length=0.5), radius=0.13, tpi=18, tip=0.05, smallest_bore=0)
        self.assertIn("the tool needs", self.refusal(operation))

    def test_a_custom_thread_is_cut_to_the_major_diameter_typed(self):
        operation = self.thread()
        operation.Proxy.setThread(operation, "Custom")
        operation.Pitch = IN / 10
        operation.MaxDiameter = 0.98 * IN
        self.depths(operation)
        text = self.post(operation)
        self.assertIn("G138 XB+0.9800A ZB+0.3000A XM+0.8760A ", text)
        self.assertIn("THREAD 10 TPI: BORE X0.8760 CUT TO X0.9800", text)

    def test_a_metric_thread(self):
        operation = self.thread(sleeve((8.5 / 2 / IN, 0, -0.5), length=0.5), radius=8.5 / 2 / IN, smallest_bore=0)
        operation.Proxy.setThread(operation, "Metric", 1.5)
        self.assertIn("M10 x 1.5-6H", operation.Proxy.face_summary(operation))

    def test_the_same_operation_goes_back_to_an_outside_face(self):
        operation = self.thread()
        base = self.job.Model.Group[0]
        operation.Base = [(base, ("Face4",))]
        self.assertFalse(operation.Proxy.is_bore(operation))
        self.assertAlmostEqual(operation.MaxDiameter.Value, 2.0 * IN, places=6)
        self.assertEqual(operation.Proxy.required_tool_mode(operation), "External")
