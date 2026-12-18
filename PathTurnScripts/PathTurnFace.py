# SPDX-License-Identifier: LGPL-2.0-or-later
"""Face: passes toward the axis that bring the stock's end down to the part's, each kept as the face it cuts."""

import math

import FreeCAD
from PathScripts import PathUtils

from PathTurnScripts.PathTurnCuts import CutsOp, depth_of_cut, nose_of, planned, translate
from protolathe.offset import offset
from protolathe.rough import SKIM, face

NOTHING_TO_FACE = ("There is no stock in front of the face to cut. Make the stock longer at the front, or lower Axial "
                   "Min to face down to a shoulder.")


class ObjectTurnFace(CutsOp):
    """Proxy class for facing."""

    pass_offset_label = translate("Depth of Cut")

    def opUpdateDepths(self, obj):
        super().opUpdateDepths(obj)
        job = PathUtils.findParentJob(obj)
        if job is not None and job.Model.Group:
            # The part's front face, which is flat: its bounding box is exact there, in the GUI as well.
            obj.OpFinalDepth = max(model.Shape.BoundBox.ZMax for model in job.Model.Group)

    def opExecute(self, obj):
        if obj.StartDepth.Value - obj.FinalDepth.Value < 1e-3:
            obj.CutProgram = obj.NotReached = ""
            raise RuntimeError(translate(NOTHING_TO_FACE))
        super().opExecute(obj)

    def op_generate_gcode(self, obj, turnTool):
        tool = turnTool.get_segmentgroup()
        nose = nose_of(tool)
        material, stock, clear, clearance = self.cuts_start(obj)
        # What is in front of the face now: an operation before this one may have cut some of it, or all.
        target, limit = obj.FinalDepth.Value + obj.StockToLeave, obj.MaxDiameter.Value / 2
        front = min(material.face(obj.MinDiameter.Value / 2, limit), obj.StartDepth.Value)
        if front - target < SKIM:
            raise RuntimeError(translate(NOTHING_TO_FACE))
        hole = material.inner(target + SKIM, front)  # a tube is faced to its hole, not to the axis
        bottom = max(obj.MinDiameter.Value / 2, hole - nose - clear if hole < math.inf else 0.0)
        plan = planned(
            face, contour=self.profile.outside, stock=min(material.outer(target + SKIM, front), limit), stock_front=front,
            target=target, depth=depth_of_cut(obj), leave=obj.StockToLeave, nose=nose, clear=clear, bottom=bottom)
        self.check_outside(tool, plan.passes, nose, left=False)
        aside = stock + nose + clear + clearance
        cuts = []
        for one in plan.passes:
            path = offset(one.surface, nose, left=False)
            retract = [(aside, path.end.z)]
            if len(one.surface) == 1:  # it ended on the axis, against the face: lift off first
                lifted = path.end.z + max(nose, clear)
                retract = [(path.end.x, lifted), (aside, lifted)]
            cuts.append((one.surface, path, [(aside, path.start.z)], retract))
        self.keep(obj, "right", nose, cuts)


def SetupProperties():
    return ["PassOffset"]


def Create(name, obj=None, parentJob=None):
    """Create(name) ... Creates and returns a TurnFace operation."""
    if obj is None:
        obj = FreeCAD.ActiveDocument.addObject("Path::FeaturePython", name)
    obj.Proxy = ObjectTurnFace(obj, name, parentJob)
    return obj
