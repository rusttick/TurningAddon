
# Copyright (c) 2019 Daniel Wood <s.d.wood.82@gmail.com>
# SPDX-License-Identifier: LGPL-2.0-or-later
# See LICENSE for terms. This software is provided WITHOUT ANY WARRANTY.
"""Rough: straight passes toward the chuck, outside or in a bore.

Every pass is kept as the diameter it cuts, for a control that compensates the nose radius. The
passes are planned in protolathe/rough.py and checked with LibLathe.

What the machine setting G40 after every pass is for: G40 before the rapid that ends each pass. Left and right go by
the direction of travel. On a pass toward the chuck G41 keeps the nose off the part; on the way back, and on the way in
to the next pass, the same G41 would put it one nose radius closer to the part, on a control that applies it to
rapids. With the setting on each pass is its own compensated path: it starts on a fed move, ends on a rapid with G40, and both are off the part.

- Haas, Lathe Programming (2022), p. 70: a departure move "for each compensated path", equal to or greater
  than the nose radius, with the tool not in contact with the part. Page 64: always cancel before the end
  of a program.
- Fanuc 6T-Model B operator's manual (B-54024E/01), 6.4.2: a program must end in cancel mode, or the tool
  stops a radius away from its end point.
- The ProtoTRAK SLX needs none, so there the setting is off. A rapid becomes a POSITION event, which has no tool
  offset (manual 8.1), and parts cut with one G40 after the last pass came out to size.
"""

import FreeCAD
from liblathe.op.base import MachiningMode
from PathScripts import PathUtils
from PySide import QtCore

from PathTurnScripts.PathTurnBore import (
    BACK_OFF,
    check_far_side,
    check_near_wall,
    ensure_smallest_bore,
    hole_for,
    smallest_bore,
    warn_unchecked_bar,
)
from PathTurnScripts.PathTurnCuts import (
    CutsOp,
    depth_of_cut,
    insert_points,
    insert_reach,
    length,
    nose_of,
    planned,
    translate,
)
from PathTurnScripts.PathTurnFinish import CLEARANCE, straight_moves
from protolathe.bore import mirrored
from protolathe.contour import Point
from protolathe.offset import offset
from protolathe.rough import rough

__title__ = "Path Turn Rough Operation"
__author__ = "dubstar-04 (Daniel Wood)"
__url__ = "http://www.freecadweb.org"
__doc__ = "Class implementation for turning roughing operations."

STOCK_TO_LEAVE = 0.25  # mm
JUST_INSIDE = 0.01  # mm: in front of a blind bore's floor, where the hole has to be
SAME = 1e-6  # mm


class ObjectTurnRough(CutsOp):
    '''Proxy class for turning roughing operations.'''

    supports_internal_mode = True
    uses_allow_grooving = True
    pass_offset_label = QtCore.QCoreApplication.translate("TurnPath", "Depth of Cut")

    def initOperation(self, obj):
        super().initOperation(obj)
        obj.StockToLeave = STOCK_TO_LEAVE
        obj.AllowGrooving = True

    @staticmethod
    def _internal(obj):
        return str(obj.Mode) == MachiningMode.INTERNAL.value

    def checks_the_bar(self, obj):
        return self._internal(obj)

    def hole_by_hand(self, obj):
        """The hole a bore is roughed from when no operation made it: (radius, back, front), or None.

        Radial Min says it is there. It is taken off the stock before this operation, for this one and the ones
        after it, as far in as this operation goes.
        """
        radius = obj.MinDiameter.Value / 2
        if not self._internal(obj) or radius <= 0:
            return None
        return radius, obj.FinalDepth.Value, obj.StartDepth.Value

    def op_generate_gcode(self, obj, turnTool):
        tool = turnTool.get_segmentgroup()
        if self._internal(obj):
            self._bore(obj, tool)
        else:
            self._outside(obj, tool)

    def _outside(self, obj, tool):
        nose = nose_of(tool)
        down, up = insert_reach(tool, nose)
        material, stock, clear, clearance = self.cuts_start(obj)
        grooves = self._grooves(obj, inside=False)
        plan = planned(
            rough, contour=self.profile.outside, stock=material, stock_front=material.front, back=obj.FinalDepth.Value,
            front=obj.StartDepth.Value, top=obj.MaxDiameter.Value / 2, bottom=obj.MinDiameter.Value / 2,
            depth=depth_of_cut(obj), leave=obj.StockToLeave, nose=nose, clear=clear,
            down=down if obj.AllowGrooving else 0.0, up=up, ramp=down, grooves=grooves)
        if not plan.passes and plan.left and obj.StartDepth.Value < material.front - SAME:
            raise RuntimeError(translate(
                "The insert cannot get down to what is to be cut: material stands in front of Axial Max, and this "
                "insert cannot go down behind it. Move Axial Max forward, to where an operation before this one "
                "has cut or to the front of the stock."))
        self.check_outside(tool, plan.passes, nose, left=True)
        aside = stock + nose + clear + clearance
        cuts = []
        for one in plan.passes:
            path = offset(one.surface, nose, left=True)
            cuts.append((one.surface, path, [(aside, path.start.z)], [(aside, path.end.z)]))
        self.keep(obj, "left", nose, cuts, plan.left)
        self._tell(obj, plan.left)

    def _bore(self, obj, tool):
        """The same passes in a bore: planned on its mirror image, where the wall is the outside of a part."""
        inside = self.profile.inside
        if inside is None:
            raise RuntimeError(translate(
                "The model has no bore open at the front. Set Mode to External, or model the bore."))
        nose = nose_of(tool)
        _, up = insert_reach(tool, nose, inside=True)
        material, stock, clear, clearance = self.cuts_start(obj)
        stock_front = material.front
        span = 2 * stock
        # The hole the bar goes in through: what the operations before this one left of the stock, a drilled hole
        # or a tube's own. Radial Min is for a hole made by hand, which the stock then has too: see hole_by_hand.
        bottom = max(obj.FinalDepth.Value, min(point.z for item in inside for point in (item.start, item.end)))
        across = [x for x, _ in insert_points(tool, inside=True)]
        hollow = hole_for(obj, material, bottom + JUST_INSIDE, min(obj.StartDepth.Value, stock_front),
                          across=max(across) - min(across), span=span, at_least=obj.MinDiameter.Value / 2)
        plan = planned(
            rough, contour=mirrored(inside, span), stock=hollow, stock_front=stock_front,
            back=obj.FinalDepth.Value, front=obj.StartDepth.Value, bottom=span - obj.MaxDiameter.Value / 2,
            depth=depth_of_cut(obj), leave=obj.StockToLeave, nose=nose, clear=clear, down=0.0, up=up, come_down=False,
            grooves=[(back, front, span - radius) for back, front, radius in self._grooves(obj, inside=True)])
        if any(one.recess for one in plan.passes):
            raise RuntimeError(translate("Roughing a bore must start at its mouth. Check Axial Max."))
        z_safe = stock_front + nose + clear + clearance
        aside = (stock + nose + clear + clearance, z_safe)
        cuts, moves = [], []
        for one in plan.passes:
            surface = mirrored(one.surface, span)
            leg = surface[-1]
            lane = leg.start.x - max(nose, BACK_OFF) - BACK_OFF  # off the wall by enough to end compensation
            surface = type(surface)([*surface.segments[:-1], type(leg)(leg.start, Point(lane, leg.start.z))])
            path, held = offset(surface, nose, left=False), offset(surface, nose + CLEARANCE, left=False)
            moves += [(Point(held.start.x, z_safe), held.start), *((a, b) for a, b, _ in straight_moves(held)),
                      (held.end, Point(held.end.x, z_safe))]
            cuts.append((surface, path, [(path.start.x, z_safe)], [(path.end.x, z_safe)]))
        if cuts:
            cuts[0][2].insert(0, aside)
            cuts[-1][3].append(aside)
            ensure_smallest_bore(obj.ToolController)
            check_near_wall(inside, tool, moves, translate(
                "The insert would hit the bore near {place} ({reason}). Check the tool's rotation."))
            check_far_side(inside, tool, moves, nose, smallest_bore(obj.ToolController))
            warn_unchecked_bar(obj, obj.ToolController)
        self.keep(obj, "right", nose, cuts, plan.left)
        self._tell(obj, plan.left)

    @staticmethod
    def _grooves(obj, inside):
        """The grooves the job's Turn Groove operations cut on that side, as (back, front, radius of the edge)."""
        from PathTurnScripts.PathTurnGroove import ObjectTurnGroove

        job, found = PathUtils.findParentJob(obj), []
        for other in job.Operations.Group:
            if isinstance(getattr(other, "Proxy", None), ObjectTurnGroove) and getattr(other, "Active", True):
                try:
                    place = other.Proxy.place(other)
                except (ValueError, RuntimeError):
                    continue  # that operation says what is wrong with it
                if place is not None and (place.inside is not None) == inside:
                    found.append((place.groove.back, place.groove.front, place.radius(place.groove.top)))
        return found

    @staticmethod
    def _tell(obj, left):
        """Say where the insert leaves more than it was asked to."""
        if not left:
            return
        places = "; ".join(translate("Z {front} to {back}").format(front=length(one.front), back=length(one.back))
                           for one in left)
        obj.NotReached = places
        FreeCAD.Console.PrintWarning(translate("{label}: material is left at {places}.\n").format(
            label=obj.Label, places=places))


def earlier_roughing(obj, mode):
    """The Turn Rough operations before this one in the job that cut that side and will be posted."""
    found = []
    for other in PathUtils.findParentJob(obj).Operations.Group:
        if other == obj:
            break
        if (isinstance(getattr(other, "Proxy", None), ObjectTurnRough) and getattr(other, "Active", True)
                and str(other.Mode) == mode and other.CutProgram):
            found.append(other)
    return found


def left_by_roughing(obj, mode):
    """The most those leave on the part, mm."""
    return max((other.StockToLeave for other in earlier_roughing(obj, mode)), default=0.0)


def SetupProperties():
    return ["Mode", "PassOffset", "AllowGrooving"]


def Create(name, obj=None, parentJob=None):
    '''Create(name) ... Creates and returns a TurnRough operation.'''
    if obj is None:
        obj = FreeCAD.ActiveDocument.addObject("Path::FeaturePython", name)
    obj.Proxy = ObjectTurnRough(obj, name, parentJob)
    return obj
