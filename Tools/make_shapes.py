# SPDX-License-Identifier: LGPL-2.0-or-later
"""Build the insert shapes that are variants of a bundled one.

Run from the repository root:

    freecadcmd Tools/make_shapes.py

The rhombic inserts share one parametric model: Iso_D.fcstd with another corner angle and
another table of ISO sizes. This writes each variant next to it in Tools/Shape/ and checks the
result. Regenerate only when this script or Iso_D.fcstd changes.
"""

import math
import os
import re
import zipfile

import FreeCAD

from PathTurnScripts import PathTurnAddonHelpers

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, "Shape", "Iso_D.fcstd")
INSCRIBED = (3.97, 4.76, 5.56, 6.35, 7.94, 9.525, 12.7)  # mm, the ISO 1832 inscribed circles

# name: (corner angle, ISO letter, default size code)
RHOMBIC = {
    "Iso_V": (35, "V", "16"),
}


def size_code(inscribed, angle):
    """ISO 1832 size of a rhombic insert: its cutting edge length in whole mm, two digits."""
    return f"{math.floor(inscribed / math.sin(math.radians(angle))):02d}"


def build(name, angle, letter, default):
    document = FreeCAD.openDocument(SOURCE)
    bag = document.getObject("PropertyBag")
    sizes = [(size_code(inscribed, angle), inscribed) for inscribed in INSCRIBED]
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

    check(document, bag, angle, choices)

    path = os.path.join(HERE, "Shape", name + ".fcstd")
    if os.path.exists(path):
        os.remove(path)  # otherwise FreeCAD keeps the old file as a backup copy
    document.saveAs(path)
    FreeCAD.closeDocument(document.Name)
    scrub(path)
    print(f"ok   {name}: {angle} degree rhombic, sizes {' '.join(code for code, _ in sizes)}", flush=True)


def check(document, bag, angle, choices):
    """Every size must make one valid solid whose nose has the corner angle and the nose radius."""
    body = document.getObject("Body")
    chosen = bag.EdgeLength
    for choice in choices:
        bag.EdgeLength = choice
        document.recompute()
        if any("Invalid" in obj.State for obj in document.Objects) or len(body.Shape.Solids) != 1:
            raise RuntimeError(f"{choice}: the model does not recompute")
        segments = PathTurnAddonHelpers.getToolSegments(body.Shape)
        lines = sorted((s for s in segments if not s.bulge), key=lambda s: s.getLength())[-4:]
        headings = sorted(math.degrees(math.atan2(s.end.Z - s.start.Z, s.end.X - s.start.X)) % 180 for s in lines)
        corner = min(abs(a - b) for a in headings for b in headings if abs(a - b) > 1)
        corner = min(corner, 180 - corner)
        if abs(corner - angle) > 1e-3:
            raise RuntimeError(f"{choice}: corner angle {corner:.3f}, wanted {angle}")
        radius = float(str(bag.TipRadius).split(" - ")[1].split()[0])
        if not any(s.bulge and abs(s.getRadius() - radius) < 1e-4 for s in segments):
            raise RuntimeError(f"{choice}: no nose arc of radius {radius}")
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


for shape, (corner_angle, iso_letter, default_size) in RHOMBIC.items():
    build(shape, corner_angle, iso_letter, default_size)
