# SPDX-License-Identifier: LGPL-2.0-or-later
"""Build the insert shapes that are variants of a bundled one.

Run from the repository root:

    freecadcmd Tools/make_shapes.py

The inserts share one parametric model, Iso_D.fcstd, with another corner angle and another table
of ISO sizes. The trigon has its own outline besides. The laydown threading insert is made from
Threading.fcstd, with an outline of its own. This writes each variant next to its source in
Tools/Shape/ and checks the result. Regenerate only when this script or a source changes.
SHAPES="Iso_W" in the environment rebuilds only that one.
"""

import math
import os
import re
import zipfile

import FreeCAD
import Part
import Sketcher

from PathTurnScripts import PathTurnAddonHelpers

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "Shape", "Iso_D.fcstd")


def rhombic_edge(inscribed, angle):
    """Cutting edge length of a rhombic insert, between sharp corners."""
    return inscribed / math.sin(math.radians(angle))


def trigon_edge(inscribed, angle):
    """Cutting edge length of a trigon insert, from its sharp cutting corner to the blunt one."""
    half = math.radians(angle / 2)
    return inscribed / 2 * (1 / math.tan(half) + 1 / math.tan(math.radians(120) - half))


def draw_trigon(document):
    """Replace the rhombus by a trigon: three cutting corners and three blunt ones, taking turns.

    As in the rhombus, the cutting corner is at the sketch's origin and the body points at 90
    degrees less Rotation. The sketch holds the sharp corners, each placed by two constraints that
    the Attributes drive, so any size and rotation solves. A fillet rounds the cutting corners.
    """
    sketch, pad, body = (document.getObject(name) for name in ("Sketch", "Pad", "Body"))
    for path, _ in sketch.ExpressionEngine:
        if path.startswith("Constraints"):
            sketch.setExpression(path, None)
    sketch.deleteAllGeometry()

    half = "<<Attributes>>.CornerAngle / 2"
    cutting = f"<<Attributes>>.CuttingEdgeLength / (2 * sin({half}))"  # from the centre to the corner
    blunt = f"<<Attributes>>.CuttingEdgeLength / (2 * sin(120 deg - {half}))"
    corners = []  # counter-clockwise, the cutting corner at the origin first
    for index in range(6):
        corners.append([
            f"{cutting} * {function}(90 deg - <<Attributes>>.Rotation)"
            f" + {blunt if index % 2 else cutting} * {function}({180 + 60 * index} deg - (<<Attributes>>.Rotation - 90 deg))"
            for function in ("cos", "sin")])
    points = [FreeCAD.Vector(*(sketch.evalExpression(text).Value for text in corner), 0) for corner in corners]
    for index, point in enumerate(points):
        sketch.addGeometry(Part.LineSegment(point, points[(index + 1) % 6]), False)
    for index in range(6):
        sketch.addConstraint(Sketcher.Constraint("Coincident", index, 2, (index + 1) % 6, 1))
    for index, (corner, point) in enumerate(zip(corners, points)):
        for axis, text, value in zip("XY", corner, point):
            number = sketch.addConstraint(Sketcher.Constraint("Distance" + axis, index, 1, value))
            sketch.renameConstraint(number, f"Corner{index}{axis}")
            sketch.setExpression(f".Constraints.Corner{index}{axis}", text)
    document.recompute()
    if sketch.solve() != 0 or not sketch.FullyConstrained:
        raise RuntimeError("the trigon's sketch is not fully constrained")

    reach = sketch.evalExpression(cutting).Value
    middle = pad.Shape.CenterOfMass
    names = [f"Edge{number}" for number, edge in enumerate(pad.Shape.Edges, 1)
             if abs(edge.tangentAt(edge.FirstParameter).y) > 0.999
             and abs(math.hypot(edge.CenterOfMass.x - middle.x, edge.CenterOfMass.z - middle.z) - reach) < 1e-4]
    if len(names) != 3:
        raise RuntimeError(f"{len(names)} cutting corners found, wanted 3")
    fillet = body.newObject("PartDesign::Fillet", "Fillet")
    fillet.Base = (pad, names)
    fillet.setExpression("Radius", "<<Attributes>>.SketchRadius")
    body.Tip = fillet


# name: (corner angle, ISO letter, default size code, ISO 1832 inscribed circles in mm, edge length,
#        outline to draw or None for the rhombus, number of edges)
SHAPES = {
    "Iso_V": (35, "V", "16", (3.97, 4.76, 5.56, 6.35, 7.94, 9.525, 12.7), rhombic_edge, None, 4),
    "Iso_W": (80, "W", "08", (5.56, 6.35, 7.94, 9.525, 12.7, 15.875, 19.05), trigon_edge, draw_trigon, 6),
}


def build(name, angle, letter, default, inscribed_circles, edge_length, draw, edge_count):
    document = FreeCAD.openDocument(SOURCE)
    bag = document.getObject("PropertyBag")
    # The ISO 1832 size code is the cutting edge length in whole mm, two digits.
    sizes = [(f"{math.floor(edge_length(inscribed, angle)):02d}", inscribed) for inscribed in inscribed_circles]
    choices = [f"{code} - {inscribed:g} mm" for code, inscribed in sizes]

    status = bag.getPropertyStatus("Size15")
    bag.setExpression("CuttingEdgeLength", None)
    for old in [p for p in bag.PropertiesList if re.fullmatch(r"Size\d\d", p)]:
        bag.removeProperty(old)
    for code, inscribed in sizes:
        bag.addProperty("App::PropertyLength", "Size" + code, "ISOData", "")
        setattr(bag, "Size" + code, inscribed)
        bag.setPropertyStatus("Size" + code, status)
    expression = "Size" + sizes[-1][0]
    for index in range(len(sizes) - 2, -1, -1):
        expression = f"EdgeLength == {index} ? Size{sizes[index][0]} : ({expression})"
    bag.setExpression("CuttingEdgeLength", expression)
    bag.EdgeLength = choices
    bag.EdgeLength = next(choice for choice in choices if choice.startswith(default + " "))
    bag.setDocumentationOfProperty(
        "EdgeLength", f"ISO {letter} size code and nominal inscribed circle diameter.")
    bag.CornerAngle = angle
    document.getObject("Body").Label = f"Turn ISO {letter}"
    document.recompute()
    if draw:
        draw(document)
        document.recompute()

    check(document, bag, angle, sizes, choices, edge_count)

    path = os.path.join(HERE, "Shape", name + ".fcstd")
    if os.path.exists(path):
        os.remove(path)  # otherwise FreeCAD keeps the old file as a backup copy
    document.saveAs(path)
    FreeCAD.closeDocument(document.Name)
    scrub(path)
    print(f"ok   {name}: {angle} degree corner, sizes {' '.join(code for code, _ in sizes)}", flush=True)


def check(document, bag, angle, sizes, choices, edge_count):
    """Every size must make one valid solid: straight edges on its inscribed circle, and a nose of the corner angle."""
    body = document.getObject("Body")
    chosen = bag.EdgeLength
    for choice, (_, inscribed) in zip(choices, sizes):
        bag.EdgeLength = choice
        document.recompute()
        if (any("Invalid" in obj.State for obj in document.Objects) or len(body.Shape.Solids) != 1
                or not body.Shape.isValid()):
            raise RuntimeError(f"{choice}: the model does not recompute")
        segments = PathTurnAddonHelpers.getToolSegments(body.Shape)
        lines = [s for s in segments if not s.bulge]
        if len(lines) != edge_count:
            raise RuntimeError(f"{choice}: {len(lines)} edges, wanted {edge_count}")
        middle = body.Shape.Solids[0].CenterOfMass
        for line in lines:
            along = FreeCAD.Vector(line.end.X - line.start.X, 0, line.end.Z - line.start.Z).normalize()
            away = FreeCAD.Vector(line.start.X - middle.x, 0, line.start.Z - middle.z).cross(along).Length
            if abs(away - inscribed / 2) > 1e-4:
                raise RuntimeError(f"{choice}: an edge is {away:.4f} from the centre, wanted {inscribed / 2}")
        radius = float(str(bag.TipRadius).split(" - ")[1].split()[0])
        noses = [s for s in segments if s.bulge and abs(s.getRadius() - radius) < 1e-4]
        if not noses:
            raise RuntimeError(f"{choice}: no nose arc of radius {radius}")
        # The rounding of a corner turns by 180 degrees less its angle; the sharpest corner turns most.
        chord = max(math.hypot(s.end.X - s.start.X, s.end.Z - s.start.Z) for s in noses)
        corner = 180 - 2 * math.degrees(math.asin(chord / (2 * radius)))
        if abs(corner - angle) > 1e-3:
            raise RuntimeError(f"{choice}: corner angle {corner:.3f}, wanted {angle}")
    bag.EdgeLength = chosen
    document.recompute()


def scrub(path):
    """Blank the author FreeCAD stamps from its preferences, and fail if a name or home folder is left."""
    with zipfile.ZipFile(path) as archive:
        members = [(info, archive.read(info.filename)) for info in archive.infolist()]
    stamp = re.compile(rb'(<Property name="(?:LastModifiedBy|CreatedBy|Company)"[^>]*>\s*<String value=")[^"]*(")')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for info, data in members:
            archive.writestr(info, stamp.sub(rb"\1\2", data) if info.filename == "Document.xml" else data)
    preferences = FreeCAD.ParamGet("User parameter:BaseApp/Preferences/Document")
    private = [os.path.expanduser("~"), preferences.GetString("prefAuthor"), preferences.GetString("prefCompany")]
    with zipfile.ZipFile(path) as archive:
        for member in archive.namelist():
            data = archive.read(member)
            for text in private:
                if text and text.encode() in data:
                    raise RuntimeError(f"{os.path.basename(path)} ({member}) contains '{text}'")


# ---------------------------------------------------------------------------------------------
# A laydown threading insert: a tooth ground into one corner of a triangular insert that lies flat.
#
# Seen from above, one side of the triangle faces the chuck, square to the spindle axis. The tooth's
# tip is ProfileDistanceX from that side (ISO 13399 PDX: how near the thread can come to a shoulder)
# and ProfileDistanceY behind the corner the triangle would have (PDY). Beside the tooth the insert
# has shoulders, ToothHeight above the tip: on the chuck side as far as the side face, on the other
# side until the triangle's own edge falls away. A partial-profile insert's flank runs into the side
# face, and its ToothHeight is where it does; a full-profile insert's shoulders are at the depth of
# its thread and top the crests. Dimensions and drawing: Tungaloy, TungThread catalogue, "60 degree
# thread angle" and "ISO metric" insert pages.

LAYDOWN_SOURCE = os.path.join(HERE, "Shape", "Threading.fcstd")
LAYDOWN_GAP = "0.01 mm"  # the least width of the chuck-side shoulder: the outline keeps its corners at any size
# name: (default in mm, what it is)
LAYDOWN_SIZES = {
    "ProfileDistanceX": (1.6, ("From the tip to the side of the insert that faces the chuck (ISO 13399 PDX). "
                              "The thread can come no nearer a shoulder.")),
    "ProfileDistanceY": (1.2, "How far the tip lies behind the corner the insert's triangle would have (ISO 13399 PDY)."),
    "ToothHeight": (2.75, ("From the tip up to the shoulders beside the tooth. A full-profile insert's is the depth "
                          "of its thread; a partial-profile insert's flank runs into the side face.")),
    "InscribedCircle": (9.525, "The insert's inscribed circle (IC): 9.525 mm for size 16."),
    "FullProfilePitch": (0.0, ("The one pitch a full-profile insert cuts, whose shoulders top the crests. 0 for a "
                              "partial-profile insert, which cuts a range of pitches.")),
}
# What the catalogue gives for size 16, external, right hand: PDX, PDY, tip radius, and for a full profile the pitch.
LAYDOWN_INSERTS = {
    "16ER A60": (0.9, 0.7, 0.06, None),
    "16ER AG60": (1.6, 1.2, 0.06, None),
    "16ER G60": (1.6, 1.2, 0.22, None),
    "16ER 1.5 ISO": (0.9, 0.7, 0.19, 1.5),
}
THREAD_DEPTH = 0.6134  # pitches: an ISO metric external thread, crest to root


def laydown_corners():
    """The outline's sharp corners as (height above the tip, along the axis) expressions; the chuck is at minus.

    The tip's own corner is sharp here and rounded afterwards, so it lies under the rounded tip.
    """
    a = "<<Attributes>>."
    half = f"{a}ProfileAngle / 2"
    side = f"({a}ToolPost == {a}Mode ? 1 : -1)"  # the sketch is turned half round for a bore or a rear post
    sharp = f"-{a}TipRadius * (1 / sin({half}) - 1)"
    height = f"min({a}ToothHeight; {sharp} + ({a}ProfileDistanceX - {LAYDOWN_GAP}) / tan({half}))"
    flank = f"(({height}) - ({sharp})) * tan({half})"
    corner = f"-{a}ProfileDistanceY"  # the corner the triangle would have
    edge = f"{a}InscribedCircle * sqrt(3)"
    chuck = f"-{a}ProfileDistanceX"
    return [
        (sharp, None),
        (height, flank),
        (height, f"{chuck} + (({height}) - ({corner})) / tan(30 deg)"),
        (f"{corner} + {edge} / 2", f"{chuck} + 1.5 * {a}InscribedCircle"),
        (f"{corner} + {edge}", chuck),
        (height, chuck),
        (height, f"-({flank})"),
    ], side


def build_laydown(name="Threading_Laydown"):
    document = FreeCAD.openDocument(LAYDOWN_SOURCE)
    bag, sketch, pad, body = (document.getObject(n) for n in ("Attributes", "Profile", "Blank", "Body"))
    status = bag.getPropertyStatus("Width")
    for path, _ in list(sketch.ExpressionEngine):
        if path.startswith(".Constraints"):
            sketch.setExpression(path, None)
    sketch.deleteAllGeometry()
    for path in ("Diameter", "CheckWidth", "CheckRadius"):
        bag.setExpression(path, None)
    for old in ("Width", "CheckWidth"):
        bag.removeProperty(old)
    for size, (default, text) in LAYDOWN_SIZES.items():
        bag.addProperty("App::PropertyLength", size, "Shape", text)
        setattr(bag, size, default)
        bag.setPropertyStatus(size, status)
    bag.TipRadius = 0.06
    bag.setDocumentationOfProperty("TipRadius", "Radius of the tooth's tip (ISO 13399 RE).")
    bag.setDocumentationOfProperty("Diameter", "CAM diameter derived from the inscribed circle.")
    bag.setExpression("Diameter", "InscribedCircle")
    bag.setExpression("CheckRadius", "TipRadius > 0 mm ? (2 * TipRadius < ProfileDistanceX ? 1 : 0) : 0")
    for check, text, rule in (
            ("CheckDistance", ("The tip must lie inside the insert: both profile distances positive, and "
                              "smaller than the inscribed circle."),
             ("ProfileDistanceX > 0 mm ? (ProfileDistanceY > 0 mm ? (ProfileDistanceX < InscribedCircle ? "
             "(ProfileDistanceY < InscribedCircle ? 1 : 0) : 0) : 0) : 0")),
            ("CheckHeight", "The tooth must stand above its tip's radius.", "ToothHeight > TipRadius")):
        bag.addProperty("App::PropertyBool", check, "Validation", text)
        bag.setPropertyStatus(check, bag.getPropertyStatus("CheckAngle"))
        bag.setExpression(check, rule)
    body.Label = "Turn Threading Laydown"
    document.recompute()

    corners, side = laydown_corners()
    texts = [(x, "0 mm" if y is None else f"{side} * ({y})") for x, y in corners]
    points = [FreeCAD.Vector(*(sketch.evalExpression(text).Value for text in corner), 0) for corner in texts]
    for index, point in enumerate(points):
        sketch.addGeometry(Part.LineSegment(point, points[(index + 1) % len(points)]), False)
    for index in range(len(points)):
        sketch.addConstraint(Sketcher.Constraint("Coincident", index, 2, (index + 1) % len(points), 1))
    for index, (corner, point) in enumerate(zip(texts, points)):
        for axis, text, value in zip("XY", corner, point):
            if index == 0 and axis == "Y":
                sketch.addConstraint(Sketcher.Constraint("PointOnObject", 0, 1, -1))  # the tip is on the tool's own axis
                continue
            number = sketch.addConstraint(Sketcher.Constraint("Distance" + axis, index, 1, value))
            sketch.renameConstraint(number, f"Corner{index}{axis}")
            sketch.setExpression(f".Constraints.Corner{index}{axis}", text)
    document.recompute()
    if sketch.solve() != 0 or not sketch.FullyConstrained:
        raise RuntimeError("the laydown insert's sketch is not fully constrained")

    tip = points[0]
    names = [f"Edge{number}" for number, edge in enumerate(pad.Shape.Edges, 1)
             if abs(edge.tangentAt(edge.FirstParameter).y) > 0.999
             and math.hypot(edge.CenterOfMass.x - tip.x, edge.CenterOfMass.z - tip.y) < 1e-6]
    if len(names) != 1:
        raise RuntimeError(f"{len(names)} edges found at the tip, wanted 1")
    fillet = body.newObject("PartDesign::Fillet", "Tip")
    fillet.Base = (pad, names)
    fillet.setExpression("Radius", "<<Attributes>>.TipRadius")
    body.Tip = fillet
    document.recompute()

    check_laydown(document, bag, body)
    path = os.path.join(HERE, "Shape", name + ".fcstd")
    if os.path.exists(path):
        os.remove(path)
    document.saveAs(path)
    FreeCAD.closeDocument(document.Name)
    scrub(path)
    print(f"ok   {name}: {' , '.join(LAYDOWN_INSERTS)}", flush=True)


def laydown_tooth_height(distance, radius, pitch, angle=60.0):
    """A catalogue insert's ToothHeight in mm: the depth of a full profile's thread, else where the flank meets the side."""
    if pitch:
        return THREAD_DEPTH * pitch
    half = math.radians(angle / 2)
    return distance / math.tan(half) - radius * (1 / math.sin(half) - 1)


def check_laydown(document, bag, body):
    """Every catalogue insert must make one valid solid with its tip, its side face and its shoulders where they belong."""
    kept = {name: getattr(bag, name) for name in ("TipRadius", "Mode", "ToolPost", *LAYDOWN_SIZES)}
    for label, (distance, setback, radius, pitch) in LAYDOWN_INSERTS.items():
        height = laydown_tooth_height(distance, radius, pitch)
        for mode, post in (("External", "Front"), ("Internal", "Front"), ("External", "Rear")):
            bag.ProfileDistanceX, bag.ProfileDistanceY, bag.TipRadius, bag.ToothHeight = distance, setback, radius, height
            bag.Mode, bag.ToolPost = mode, post
            document.recompute()
            if (any("Invalid" in obj.State for obj in document.Objects) or len(body.Shape.Solids) != 1
                    or not body.Shape.isValid()):
                raise RuntimeError(f"{label}, {mode}, {post}: the model does not recompute")
            if not all(getattr(bag, name) for name in bag.PropertiesList if bag.getGroupOfProperty(name) == "Validation"):
                raise RuntimeError(f"{label}: a check of its sizes fails")
            segments = PathTurnAddonHelpers.getToolSegments(body.Shape)
            up = 1 if mode == "External" and post == "Front" else -1  # which way the insert's body lies from its tip
            points = [(up * point.X, point.Z) for segment in segments for point in (segment.start, segment.end)]
            tips = [s for s in segments if s.bulge]
            if len(tips) != 1 or abs(tips[0].getRadius() - radius) > 1e-4:
                raise RuntimeError(f"{label}: no single tip of radius {radius}")
            lowest = min(x for x, _ in points)
            box = tips[0].Boundbox()
            if abs(min(up * box.XMin, up * box.XMax)) > 1e-4 and abs(lowest) > 2 * radius:
                raise RuntimeError(f"{label}: the tip is not at the tool's reference point")
            if abs(min(z for _, z in points) + distance) > 1e-4:
                raise RuntimeError(f"{label}, {mode}, {post}: the side face is not {distance} from the tip toward the chuck")
            shoulders = sorted(z for x, z in points if abs(x - min(height, laydown_tooth_height(distance, radius, None))) < 0.02)
            if len(shoulders) < 4 or shoulders[-1] < distance:
                raise RuntimeError(f"{label}: no shoulder beside the tooth at {height:.3f}")
            if len(segments) != 8:  # the tip, two flanks, two shoulders, the side face and the triangle's two far edges
                raise RuntimeError(f"{label}: {len(segments)} edges, wanted 8")
    for name, value in kept.items():
        setattr(bag, name, value)
    document.recompute()


OTHERS = {"Threading_Laydown": build_laydown}

only = os.environ.get("SHAPES", "").split()
for shape, definition in SHAPES.items():
    if not only or shape in only:
        build(shape, *definition)
for shape, make in OTHERS.items():
    if not only or shape in only:
        make()
