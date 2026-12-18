# SPDX-License-Identifier: LGPL-2.0-or-later
"""Build a CAM job with a turning tool, as the tool library would, without the GUI."""

import json
import os

import FreeCAD
import Path.Main.Job as PathJob
import Path.Tool.Controller as PathToolController

from PathTurnScripts import PathTurnToolBit

ADDON = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, os.pardir)
FIXTURES = os.path.join(ADDON, "tests", "fixtures")
GOLDEN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden")
MACHINE = "TRAK TRL 1630SX"


def golden(name, text):
    """The committed program of that name. With UPDATE_GOLDEN set, `text` replaces it first.

    `text` must be the finished program, each line ended with carriage return and line feed.
    """
    path = os.path.join(GOLDEN, name)
    if os.environ.get("UPDATE_GOLDEN"):
        if text.count("\r\n") != text.count("\n"):
            raise ValueError("a golden file takes the finished text, with the control's line ends")
        with open(path, "w", encoding="ascii", newline="") as stream:
            stream.write(text)
    with open(path, encoding="ascii", newline="") as stream:
        return stream.read()


def shipped_machine():
    """The machine definition in this repository, whatever copy the user has saved from it."""
    from Machine.models.machine import MachineFactory

    return MachineFactory.load_configuration(os.path.join(ADDON, "machines", "TRAK_TRL_1630SX.fcm"))


def machine_with(**settings):
    """Give every job the shipped machine with those settings: patch(*machine_with(...)) as a context."""
    machine = shipped_machine()
    machine.postprocessor_properties.update(settings)
    return "PathTurnScripts.PathTurnBase.job_machine", lambda obj: machine


def open_fixture(name):
    return FreeCAD.openDocument(os.path.join(FIXTURES, name + ".FCStd"))


def add_tool(job, bit="iso_c", number=10, **parameters):
    """Add a bundled ToolBit to the job and return its Tool Controller.

    The default is a right-hand OD turning tool: the 80 degree ISO C insert with a 0.4 mm nose,
    turned so its body points toward +X and +Z and positioned by the centre of its nose. Other
    bits come as their file defines them.
    """
    document = job.Document
    with open(os.path.join(ADDON, "Tools", "Bit", bit + ".fctb"), encoding="utf-8") as stream:
        attributes = json.load(stream)
    shape_path = os.path.join(ADDON, "Tools", "Shape", attributes["shape"])
    staging = FreeCAD.newDocument("TurningToolStaging", hidden=True)
    try:
        FreeCAD.setActiveDocument(staging.Name)
        staged = PathTurnToolBit.create_tool(shape_path, attributes, staging)
        staging.recompute()
        FreeCAD.setActiveDocument(document.Name)
        tool = document.copyObject(staged, True)
    finally:
        FreeCAD.closeDocument(staging.Name)
        FreeCAD.setActiveDocument(document.Name)
    if bit == "iso_c":  # as bundled it points at the chuck and is positioned by its tip tangent
        parameters = {"Compensation": "Tip centre", "Rotation": 45, **parameters}
    for name, value in parameters.items():
        setattr(tool, name, value)
    controller = PathToolController.Create(name="TC: " + tool.Label, tool=tool, toolNumber=number)
    controller.HorizFeed = 100
    controller.VertFeed = 100
    controller.SpindleSpeed = 600
    job.Proxy.addToolController(controller)
    document.recompute()
    return controller


def bore_the_stock(job):
    """Give the job a bar that has the model's bore in it already, if the model has one. True when it did.

    FreeCAD's box round the model stands for a solid bar. An operation in a bore starts from a hole that is
    there, so a job that only finishes, grooves or threads a bore needs a stock with the hole in it: here the bar
    the box stands for, with the bore as modelled.
    """
    import Part

    from PathTurnScripts.PathTurnSection import SectionError, turned_profile

    model = job.Model.Group[0].Shape
    try:
        inside = turned_profile(model).inside
    except SectionError:
        return False
    if inside is None:
        return False
    box, part = job.Stock.Shape.optimalBoundingBox(False, False), model.optimalBoundingBox(False, False)
    bar = Part.makeCylinder(min(box.XLength, box.YLength) / 2, box.ZLength, FreeCAD.Vector(0, 0, box.ZMin))
    widest = max(max(item.start.x, item.end.x) for item in inside)
    air = Part.makeCylinder(widest, part.ZLength, FreeCAD.Vector(0, 0, part.ZMin)).cut(model)
    if part.ZMax < box.ZMax:  # and through whatever the bar has in front of the part
        air = air.fuse(Part.makeCylinder(inside.start.x, box.ZMax - part.ZMax, FreeCAD.Vector(0, 0, part.ZMax)))
    if abs(inside.end.z - part.ZMin) < 1e-6 and part.ZMin > box.ZMin:  # a through bore: out of the back as well
        air = air.fuse(Part.makeCylinder(inside.end.x, part.ZMin - box.ZMin, FreeCAD.Vector(0, 0, box.ZMin)))
    blank = job.Document.addObject("Part::Feature", "Blank")
    blank.Shape = bar.cut(air).removeSplitter()
    old, job.Stock = job.Stock, blank
    job.Document.removeObject(old.Name)
    job.Document.recompute()
    return True


def turned(job):
    """Give the job the stock of a part that is turned already: the model itself, on the bar it is to be parted from.

    For a test of what is done last, a thread or a groove. The bar behind the part fills the stock's box there.
    """
    import Part

    model = job.Model.Group[0].Shape
    box, part = job.Stock.Shape.optimalBoundingBox(False, False), model.optimalBoundingBox(False, False)
    shape = model
    if part.ZMin - box.ZMin > 1e-6:
        behind = Part.makeCylinder(min(box.XLength, box.YLength) / 2, part.ZMin - box.ZMin, FreeCAD.Vector(0, 0, box.ZMin))
        shape = model.fuse(behind).removeSplitter()
    blank = job.Document.addObject("Part::Feature", "Blank")
    blank.Shape = shape
    old, job.Stock = job.Stock, blank
    job.Document.removeObject(old.Name)
    job.Document.recompute()


def solid_bar(job):
    """Give the job a solid bar that fills its stock's box, whatever stock it has."""
    import Part

    box = job.Stock.Shape.optimalBoundingBox(False, False)
    blank = job.Document.addObject("Part::Feature", "Bar")
    blank.Shape = Part.makeCylinder(min(box.XLength, box.YLength) / 2, box.ZLength, FreeCAD.Vector(0, 0, box.ZMin))
    old, job.Stock = job.Stock, blank
    job.Document.removeObject(old.Name)
    job.Document.recompute()


def make_job(document, model=None, bar=False):
    """A job on the document's Body (or the given object) with the default turning tool.

    A model with a bore gets a stock that has the bore already, unless a solid `bar` is asked for.
    """
    job = PathJob.Create("Job", [model or document.getObject("Body")], None)
    if not bar:
        bore_the_stock(job)
    return job, add_tool(job)


def set_limit(operation, name, value):
    """Set a depth or diameter limit that FreeCAD otherwise drives by an expression."""
    operation.setExpression(name, None)
    setattr(operation, name, value)
