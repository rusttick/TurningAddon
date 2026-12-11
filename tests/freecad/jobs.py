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


def open_fixture(name):
    return FreeCAD.openDocument(os.path.join(FIXTURES, name + ".FCStd"))


def add_tool(job, bit="iso_c", number=10, **parameters):
    """Add a library ToolBit to the job and return its Tool Controller.

    The defaults make a right-hand OD turning tool: an 80 degree insert with a 0.4 mm nose,
    its body toward +X and +Z, positioned by the centre of its nose.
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
    for name, value in {"Compensation": "Tip centre", "Rotation": 45, **parameters}.items():
        setattr(tool, name, value)
    controller = PathToolController.Create(name="TC: " + tool.Label, tool=tool, toolNumber=number)
    controller.HorizFeed = 100
    controller.VertFeed = 100
    controller.SpindleSpeed = 600
    job.Proxy.addToolController(controller)
    document.recompute()
    return controller


def make_job(document, model=None):
    """A job on the document's Body (or the given object) with the default turning tool."""
    job = PathJob.Create("Job", [model or document.getObject("Body")], None)
    return job, add_tool(job)


def set_limit(operation, name, value):
    """Set a depth or diameter limit that FreeCAD otherwise drives by an expression."""
    operation.setExpression(name, None)
    setattr(operation, name, value)
