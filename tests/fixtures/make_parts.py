# SPDX-License-Identifier: LGPL-2.0-or-later
"""Build the example parts used by the tests.

Run from the repository root:

    freecadcmd tests/fixtures/make_parts.py

Writes one .FCStd per part next to this script, checks each part's XZ section against what
the part is meant to contain, and prints a summary. Dimensions are inches (the lathe's units);
FreeCAD stores mm. Lathe frame: X is the radius, Z is the spindle axis, the front face is at
Z 0 and the part extends toward -Z.

The files are binary and carry a new timestamp on every run. Regenerate them only when this
script changes.
"""

import math
import os
import re
import zipfile

import FreeCAD
import Part
import Sketcher

V = FreeCAD.Vector
IN = 25.4
HERE = os.path.dirname(os.path.abspath(__file__))
FIT = 1e-6  # mm; a B-spline within this of a line or circle counts as that line or circle


# ----------------------------------------------------------------------------- profile

class Profile:
    """A closed half-profile in lathe (X radius, Z) inches, drawn as lines and arcs."""

    def __init__(self, x, z):
        self.start = (x, z)
        self.at = (x, z)
        self.items = []

    def line(self, x, z):
        self.items.append(("line", self.at, (x, z)))
        self.at = (x, z)
        return self

    def arc(self, x, z, cx, cz, far=False):
        """Arc to (x, z) about centre (cx, cz): the short way round, or the long way if far."""
        self.items.append(("arc", self.at, (x, z), (cx, cz), far))
        self.at = (x, z)
        return self

    def spline(self, *points):
        """A real B-spline through the points, ending at the last one."""
        self.items.append(("spline", self.at, points))
        self.at = points[-1]
        return self

    def close(self):
        if self.at != self.start:
            self.line(*self.start)
        return self


def sketch_point(point):
    """Lathe (X, Z) inches to sketch (x, y) mm on the XZ plane."""
    return V(point[0] * IN, point[1] * IN, 0)


def add_profile(sketch, profile):
    for item in profile.items:
        if item[0] == "line":
            sketch.addGeometry(Part.LineSegment(sketch_point(item[1]), sketch_point(item[2])), False)
        elif item[0] == "arc":
            _, start, end, centre, far = item
            sx, sz = start[0] - centre[0], start[1] - centre[1]
            ex, ez = end[0] - centre[0], end[1] - centre[1]
            radius = math.hypot(sx, sz)
            mx, mz = sx + ex, sz + ez
            scale = radius / math.hypot(mx, mz) * (-1 if far else 1)
            middle = (centre[0] + mx * scale, centre[1] + mz * scale)
            sketch.addGeometry(
                Part.Arc(sketch_point(start), sketch_point(middle), sketch_point(end)), False)
        else:
            _, start, points = item
            curve = Part.BSplineCurve()
            curve.interpolate([sketch_point(start)] + [sketch_point(p) for p in points])
            sketch.addGeometry(curve, False)
    # Join coincident end points so the sketch stays a closed wire when edited.
    count = sketch.GeometryCount
    for first in range(count):
        for second in range(first + 1, count):
            for i in (1, 2):
                for j in (1, 2):
                    if sketch.getPoint(first, i).distanceToPoint(sketch.getPoint(second, j)) < 1e-7:
                        sketch.addConstraint(Sketcher.Constraint("Coincident", first, i, second, j))


# ----------------------------------------------------------------------------- features

def plane(body, role):
    return next(f for f in body.Origin.OriginFeatures if f.Role == role)


def new_body(doc):
    return doc.addObject("PartDesign::Body", "Body")


def revolve(doc, body, profile):
    sketch = body.newObject("Sketcher::SketchObject", "Profile")
    sketch.AttachmentSupport = [(plane(body, "XZ_Plane"), "")]
    sketch.MapMode = "FlatFace"
    add_profile(sketch, profile.close())
    feature = body.newObject("PartDesign::Revolution", "Revolution")
    feature.Profile = sketch
    feature.ReferenceAxis = (sketch, ["V_Axis"])
    feature.Angle = 360
    doc.recompute()
    return feature


def edge_at(feature, x, z):
    """Name of the circular edge of the feature at lathe (X radius, Z) inches."""
    for index, edge in enumerate(feature.Shape.Edges, 1):
        curve = edge.Curve
        if (isinstance(curve, Part.Circle) and abs(curve.Radius - x * IN) < 1e-6
                and abs(curve.Center.z - z * IN) < 1e-6 and abs(abs(curve.Axis.z) - 1) < 1e-9):
            return f"Edge{index}"
    raise ValueError(f"no circular edge at X{x} Z{z}")


def fillet(doc, body, base, radius, *corners):
    feature = body.newObject("PartDesign::Fillet", "Fillet")
    feature.Base = (base, [edge_at(base, x, z) for x, z in corners])
    feature.Radius = radius * IN
    doc.recompute()
    return feature


def chamfer(doc, body, base, size, *corners):
    feature = body.newObject("PartDesign::Chamfer", "Chamfer")
    feature.Base = (base, [edge_at(base, x, z) for x, z in corners])
    feature.Size = size * IN
    doc.recompute()
    return feature


# ----------------------------------------------------------------------------- parts

def c2_profile(doc):
    """The contour of machine test C2: a convex and a concave R0.2 between three diameters."""
    profile = (Profile(0, 0).line(0.3, 0).arc(0.5, -0.2, 0.3, -0.2).line(0.5, -0.7)
               .arc(0.7, -0.9, 0.7, -0.7).line(0.7, -1.2).line(0, -1.2))
    revolve(doc, new_body(doc), profile)


def cone_dressups(doc):
    """Tapers with PartDesign fillets and chamfers, which FreeCAD stores as B-splines."""
    body = new_body(doc)
    profile = (Profile(0, 0).line(0.25, 0).line(0.5, -0.6).line(0.5, -1.0).line(0.75, -1.0)
               .line(0.75, -1.6).line(0.9, -1.9).line(0.9, -2.3).line(0, -2.3))
    base = revolve(doc, body, profile)
    base = fillet(doc, body, base, 0.06, (0.5, -0.6))        # cone to cylinder, convex
    base = fillet(doc, body, base, 0.05, (0.75, -1.6))       # cylinder to cone, concave
    base = fillet(doc, body, base, 0.05, (0.5, -1.0))        # cylinder to shoulder, concave
    base = chamfer(doc, body, base, 0.03, (0.9, -1.9))       # cone to cylinder
    chamfer(doc, body, base, 0.03, (0.75, -1.0), (0.25, 0))  # shoulder to cylinder, face to cone


def bushing_bore(doc):
    """A bushing: chamfered OD, through bore, counterbore with a filleted floor."""
    profile = (Profile(0.52, 0).line(0.72, 0).line(0.75, -0.03).line(0.75, -1.22)
               .line(0.72, -1.25).line(0.375, -1.25).line(0.375, -0.4).line(0.47, -0.4)
               .arc(0.5, -0.37, 0.47, -0.37).line(0.5, -0.02))
    revolve(doc, new_body(doc), profile)


def thread_od(doc):
    """A 1-8 UNC 2A stud: thread blank at 0.9905, lead-in chamfer, relief three pitches wide, shoulder."""
    major = 0.9905 / 2
    profile = (Profile(0, 0).line(major - 0.07, 0).line(major, -0.07).line(major, -1.0)
               .line(0.41, -1.0 - (major - 0.41)).line(0.41, -1.345).arc(0.44, -1.375, 0.44, -1.345)
               .line(0.625, -1.375).line(0.625, -1.9).line(0, -1.9))
    revolve(doc, new_body(doc), profile)


def thread_shoulder(doc):
    """A 1.000 diameter 0.75 long up to a square shoulder at 1.300, with no relief: machine test D3's part."""
    profile = Profile(0, 0).line(0.5, 0).line(0.5, -0.75).line(0.65, -0.75).line(0.65, -1.2).line(0, -1.2)
    revolve(doc, new_body(doc), profile)


def thread_id(doc):
    """A collar with a 1-8 UNC 2B PartDesign Hole on the axis: threaded, thread not modelled."""
    body = new_body(doc)
    profile = (Profile(0, 0).line(0.97, 0).line(1.0, -0.03).line(1.0, -0.97).line(0.97, -1.0)
               .line(0, -1.0))
    blank = revolve(doc, body, profile)
    sketch = body.newObject("Sketcher::SketchObject", "HoleCentre")
    sketch.AttachmentSupport = [(plane(body, "XY_Plane"), "")]
    sketch.MapMode = "FlatFace"
    sketch.addGeometry(Part.Circle(V(0, 0, 0), V(0, 0, 1), 0.25 * IN), False)
    hole = body.newObject("PartDesign::Hole", "Hole")
    hole.Profile = sketch
    hole.Threaded = True
    hole.ModelThread = False
    hole.ThreadType = "UNC"
    hole.ThreadSize = "1"
    hole.ThreadClass = "2B"
    hole.DepthType = "ThroughAll"
    doc.recompute()
    if hole.Shape.Volume > blank.Shape.Volume - 1:
        hole.Reversed = not hole.Reversed
        doc.recompute()


def ball_knob(doc):
    """A ball on a neck: one arc of 156 degrees that passes its equator and descends."""
    back = -0.5 - math.sqrt(0.5 ** 2 - 0.2 ** 2)
    profile = (Profile(0, 0).arc(0.2, back, 0, -0.5).line(0.2, -1.4)
               .arc(0.3, -1.5, 0.3, -1.4).line(0.6, -1.5).line(0.6, -1.9).line(0, -1.9))
    revolve(doc, new_body(doc), profile)


def tight_fillet(doc):
    """A shoulder with a concave R0.010 fillet, smaller than any insert's nose radius."""
    profile = (Profile(0, 0).line(0.4, 0).line(0.4, -0.5).arc(0.41, -0.51, 0.41, -0.5)
               .line(0.6, -0.51).line(0.6, -1.0).line(0, -1.0))
    revolve(doc, new_body(doc), profile)


def spline_profile(doc):
    """A profile with a real B-spline. Not a line or an arc: must be refused."""
    profile = (Profile(0, 0).line(0.3, 0).line(0.3, -0.2)
               .spline((0.36, -0.45), (0.52, -0.7), (0.6, -1.0)).line(0.6, -1.4).line(0, -1.4))
    revolve(doc, new_body(doc), profile)


def cross_hole(doc):
    """A stepped shaft with a hole drilled across it, in the section plane."""
    body = new_body(doc)
    profile = (Profile(0, 0).line(0.4, 0).line(0.4, -0.5).line(0.6, -0.5).line(0.6, -1.2)
               .line(0, -1.2))
    revolve(doc, body, profile)
    sketch = body.newObject("Sketcher::SketchObject", "CrossHole")
    sketch.AttachmentSupport = [(plane(body, "YZ_Plane"), "")]
    sketch.MapMode = "FlatFace"
    sketch.addGeometry(Part.Circle(V(0, -0.85 * IN, 0), V(0, 0, 1), 0.1 * IN), False)
    pocket = body.newObject("PartDesign::Pocket", "Pocket")
    pocket.Profile = sketch
    pocket.Type = "ThroughAll"
    pocket.SideType = "Symmetric"
    doc.recompute()


# name, builder, expected section edges {kind: count}, expected faces in the section
PARTS = (
    ("c2_profile", c2_profile, {"line": 5, "arc": 2}, 1),
    ("cone_dressups", cone_dressups, {"line": 11, "arc": 1, "spline-arc": 2, "spline-line": 1}, 1),
    ("bushing_bore", bushing_bore, {"line": 9, "arc": 1}, 1),
    ("thread_od", thread_od, {"line": 9, "arc": 1}, 1),
    ("thread_shoulder", thread_shoulder, {"line": 6}, 1),
    ("thread_id", thread_id, {"line": 6}, 1),
    ("ball_knob", ball_knob, {"line": 5, "arc": 2}, 1),
    ("tight_fillet", tight_fillet, {"line": 6, "arc": 1}, 1),
    ("spline_profile", spline_profile, {"line": 5, "spline": 1}, 1),
    ("cross_hole", cross_hole, {"line": 10}, 2),
)


# ----------------------------------------------------------------------------- checks

def classify(edge):
    """Return line, arc, or for a B-spline: spline-line, spline-arc or spline."""
    curve = edge.Curve
    if isinstance(curve, Part.Line):
        return "line"
    if isinstance(curve, Part.Circle):
        return "arc"
    first, last = edge.FirstParameter, edge.LastParameter
    samples = [edge.valueAt(first + (last - first) * i / 16) for i in range(17)]
    chord = samples[-1] - samples[0]
    if max(p.distanceToLine(samples[0], chord) for p in samples) < FIT:
        return "spline-line"
    try:
        circle = Part.Circle(samples[0], samples[8], samples[16])
    except Part.OCCError:
        return "spline"
    if max(abs(p.distanceToPoint(circle.Center) - circle.Radius) for p in samples) < FIT:
        return "spline-arc"
    return "spline"


def section(shape):
    """Cut the solid with the XZ half-plane, X >= 0, as the addon will."""
    box = shape.BoundBox
    half_plane = Part.makePlane(
        box.ZLength + 2, box.XMax + 1, V(0, 0, box.ZMin - 1), V(0, 1, 0))
    return shape.common(half_plane)


def save(doc, name):
    doc.CreatedBy = ""
    doc.Company = ""
    doc.Comment = ""
    doc.License = "LGPL-2.0-or-later"
    doc.LicenseURL = ""
    path = os.path.join(HERE, name + ".FCStd")
    if os.path.exists(path):
        os.remove(path)  # otherwise FreeCAD keeps the old file as a backup copy
    doc.saveAs(path)
    # FreeCAD stamps the author from its preferences while saving, so blank it in the file.
    with zipfile.ZipFile(path) as archive:
        members = [(info, archive.read(info.filename)) for info in archive.infolist()]
    stamp = re.compile(rb'(<Property name="LastModifiedBy"[^>]*>\s*<String value=")[^"]*(")')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for info, data in members:
            if info.filename == "Document.xml":
                data = stamp.sub(rb"\1\2", data)
            archive.writestr(info, data)
    # The file must not carry the name, company or home folder of whoever built it.
    preferences = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Document")
    private = [os.path.expanduser("~"), preferences.GetString("prefAuthor"),
               preferences.GetString("prefCompany")]
    with zipfile.ZipFile(path) as archive:
        for member in archive.namelist():
            data = archive.read(member)
            for text in private:
                if text and text.encode() in data:
                    raise RuntimeError(f"{name}.FCStd ({member}) contains '{text}'")
    return path


def main():
    failures = []
    only = os.environ.get("PARTS", "").split()  # PARTS="name name" rebuilds just those
    for name, build, expected, expected_faces in PARTS:
        if only and name not in only:
            continue
        doc = FreeCAD.newDocument(name)
        build(doc)
        doc.recompute()
        body = doc.getObject("Body")
        shape = body.Shape
        cut = section(shape)
        kinds = {}
        for edge in cut.Edges:
            kind = classify(edge)
            kinds[kind] = kinds.get(kind, 0) + 1
        ok = (shape.isValid() and len(shape.Solids) == 1 and kinds == expected
              and len(cut.Faces) == expected_faces
              and all("Invalid" not in o.State and "Error" not in o.State for o in doc.Objects))
        save(doc, name)
        FreeCAD.closeDocument(doc.Name)
        print(f"{'ok  ' if ok else 'FAIL'} {name:16s} faces {len(cut.Faces)}  "
              + "  ".join(f"{kind} {count}" for kind, count in sorted(kinds.items())), flush=True)
        if not ok:
            failures.append(f"{name}: expected {expected}, {expected_faces} face(s)")
    if failures:
        print("fixture check failed:\n  " + "\n  ".join(failures), flush=True)
        raise SystemExit(1)


main()
