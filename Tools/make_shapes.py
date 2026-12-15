# SPDX-License-Identifier: LGPL-2.0-or-later
"""Build the insert shapes that are variants of a bundled one.

Run from the repository root:

    freecadcmd Tools/make_shapes.py

The inserts share one parametric model, Iso_D.fcstd, with another corner angle and another table
of ISO sizes. The trigon has its own outline besides. This writes each variant next to it in
Tools/Shape/ and checks the result. Regenerate only when this script or Iso_D.fcstd changes.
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


only = os.environ.get("SHAPES", "").split()
for shape, definition in SHAPES.items():
    if not only or shape in only:
        build(shape, *definition)
