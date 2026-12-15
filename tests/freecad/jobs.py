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


def make_job(document, model=None):
    """A job on the document's Body (or the given object) with the default turning tool."""
    job = PathJob.Create("Job", [model or document.getObject("Body")], None)
    return job, add_tool(job)


def set_limit(operation, name, value):
    """Set a depth or diameter limit that FreeCAD otherwise drives by an expression."""
    operation.setExpression(name, None)
    setattr(operation, name, value)
