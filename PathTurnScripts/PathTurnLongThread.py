# SPDX-License-Identifier: LGPL-2.0-or-later
"""Turn Long Thread: an outside thread on a part too long and thin to turn in one go, cut a section at a time.

The bar is roughed and finished one section long and the thread is cut that far; then the next section, and
the thread again from its start. What is cut is never far from bar that still stands at its full size.

FreeCAD gives an operation one tool, and this takes three. So the operation is the thread itself, cut to its
end as Turn Thread cuts it, and the steps before that are operations of their own, which it keeps in the job
just before itself: for each section a Turn Rough and a Turn Finish between two depths, and for each but the
last a Turn Thread that ends in material, short of the bar. `sync` makes them what the settings ask for. The
operation refuses to run while they are not.

Every one of those threads has the thread's own start, spindle speed and passes, so the control cuts it in the
groove of the one before: see SLX.md, section 6.
"""

from dataclasses import dataclass, field

import FreeCAD
import Path
from PathScripts import PathUtils

from protolathe.threads import sections

from . import PathTurnAddonHelpers as helpers
from . import PathTurnBase, PathTurnFinish, PathTurnRough, PathTurnThread
from .PathTurnFinish import nose_radius

SAME = 1e-6  # mm
NEAR_ENOUGH = 1e-3  # mm
LEAST_THREAD = 3.0  # pitches: a section adds at least this much thread
STEPS = {"Rough": PathTurnRough, "Finish": PathTurnFinish, "Thread": PathTurnThread}
PROXIES = {"Rough": PathTurnRough.ObjectTurnRough, "Finish": PathTurnFinish.ObjectTurnFinish,
           "Thread": PathTurnThread.ObjectTurnThread}
COPIED = ("Passes", "SpringPasses", "Starts", "PlungeAngle", "RunIn")  # a partial thread's, from the thread's own


def translate(text):
    return FreeCAD.Qt.translate("PathTurn", text)


def _length(value):
    return FreeCAD.Units.Quantity(value, FreeCAD.Units.Length).UserString


def _number(held):
    return getattr(held, "Value", held)


def kind_of(operation):
    """Rough, Finish or Thread for one of the steps' operations; None for anything else."""
    return next((kind for kind, proxy in PROXIES.items() if type(getattr(operation, "Proxy", None)) is proxy), None)


def turns(tool):
    """True for an insert that Turn Rough and Turn Finish take on the outside."""
    return (hasattr(tool, "Compensation") and getattr(tool, "ToolPost", None) in ("Front", "Rear")
            and getattr(tool, "Mode", None) in (None, "External"))


@dataclass(frozen=True)
class Step:
    """One operation before the thread: what it is, its tool, its two depths and its other settings."""

    kind: str
    section: int  # from 1
    controller: object
    start: float | None  # None for the operation's own: the front of the stock
    final: float
    settings: dict = field(default_factory=dict)


class ObjectTurnLongThread(PathTurnThread.ObjectTurnThread):
    """The thread, and the keeper of the steps that turn and thread the sections before it."""

    def initOperation(self, obj):
        super().initOperation(obj)
        self._addSectionProperties(obj)

    def opOnDocumentRestored(self, obj):
        super().opOnDocumentRestored(obj)
        self._addSectionProperties(obj)

    @staticmethod
    def _addSectionProperties(obj):
        for name, default, tip in (
                ("SectionLength", 25.0, "How much of the bar is turned down and threaded at a time"),
                ("SectionClearance", 0.0, "How far a partial thread stops from its section's end; 0: what the insert needs"),
                ("DepthOfCut", 1.0, "Depth of cut of the roughing passes")):
            if not hasattr(obj, name):
                obj.addProperty("App::PropertyLength", name, "Sections", FreeCAD.Qt.translate("PathTurn", tip))
                setattr(obj, name, PathTurnBase.millimetres(default))
        for name, tip in (("RoughController", "The Tool Controller that roughs the sections"),
                          ("FinishController", "The Tool Controller that finishes the sections")):
            if not hasattr(obj, name):
                obj.addProperty("App::PropertyLink", name, "Sections", FreeCAD.Qt.translate("PathTurn", tip))
        if not hasattr(obj, "Sections"):
            obj.addProperty("App::PropertyLinkList", "Sections", "Sections", FreeCAD.Qt.translate(
                "PathTurn", "The operations that turn and thread the sections, in the job just before this one"))
            obj.setEditorMode("Sections", 1)

    def opSetDefaultValues(self, obj, job):
        super().opSetDefaultValues(obj, job)
        inserts = self.turning_controllers(obj, job)
        if inserts:
            obj.RoughController = obj.RoughController or inserts[0]
            obj.FinishController = obj.FinishController or inserts[0]

    @staticmethod
    def turning_controllers(obj, job=None):
        """The job's Tool Controllers that can rough and finish the sections."""
        job = job or PathUtils.findParentJob(obj)
        return [controller for controller in job.Tools.Group if turns(controller.Tool)] if job else []

    @staticmethod
    def _nose(controller):
        """The nose radius of a turning insert's Tool Controller; ValueError when it is not positioned by its nose."""
        try:
            return round(nose_radius(helpers.getToolSegments(controller.Tool.Shape)), 6)
        except RuntimeError as error:
            raise ValueError(f"T{controller.ToolNumber}: {error}") from error

    def clearance(self, obj):
        """How far a partial thread stops from the end of its section, and what the insert's outline needs.

        The bar stands at the end of a section, and the turning inserts leave a corner as wide as their nose in
        front of it. What the threading insert needs is its room from a shoulder as high as the stock, measured
        from that corner. A typed clearance replaces it, and may not be less.
        """
        found = self.thread_length(obj)
        corner = max((self._nose(controller) for controller in (obj.RoughController, obj.FinishController)
                      if controller is not None and turns(controller.Tool)), default=0.0)
        needed = self.room_from(obj, found.face, helpers.getStock(obj).XMax) + corner
        typed = obj.SectionClearance.Value
        if 0 < typed < needed - NEAR_ENOUGH:
            raise ValueError(translate(
                "Clearance, {typed}, is less than the insert's outline needs from bar that stands as high as the "
                "stock: {needed}.").format(typed=_length(typed), needed=_length(needed)))
        return (typed if typed > 0 else needed), needed

    def plan(self, obj):
        """The sections, front to back. ValueError says what is missing or cannot be."""
        found = self.thread_length(obj)
        if found is None:
            raise ValueError(translate("Select the face to thread, on the Thread Face page."))
        if found.face.inside:
            raise ValueError(translate("Turn Long Thread cuts outside threads. In a bore, use Turn Thread."))
        if obj.Pitch.Value <= 0:
            raise ValueError(translate("Choose the thread's pitch."))
        if getattr(obj, "ToolController", None) is None:
            raise ValueError(translate("Choose the threading tool, on the Tool tab."))
        length, least = obj.SectionLength.Value, LEAST_THREAD * obj.Pitch.Value
        if length <= 0:
            raise ValueError(translate("Set Section Length."))
        clearance, _ = self.clearance(obj)
        try:
            return sections(found.face.front, found.face.back, length, clearance, least)
        except ValueError as error:
            raise ValueError(translate(
                "Section Length, {length}, is too short. Each partial thread stops {clearance} short of the bar "
                "that still stands, and a section must add {least} of thread.").format(
                    length=_length(length), clearance=_length(clearance), least=_length(least))) from error

    def stroke_start(self, obj):
        """Where the thread's stroke begins: typed, or what the face gives. Every partial thread begins there too."""
        if "StartDepth" not in dict(obj.ExpressionEngine):
            return obj.StartDepth.Value
        depths = self.face_depths(obj)
        if depths is None:
            raise ValueError(translate("Choose the thread's pitch."))
        return depths[0]

    def steps(self, obj):
        """The operations before the thread, in order. ValueError says what is missing or cannot be."""
        plan = self.plan(obj)
        rough, finish = obj.RoughController, obj.FinishController
        if rough is None or finish is None:
            raise ValueError(translate(
                "Choose the tools that rough and finish the sections. The job needs a turning insert: add one with "
                "the Turning Tool Library."))
        for controller in (rough, finish):
            if not turns(controller.Tool):
                raise ValueError(translate("T{number}, {tool}, is not an insert for turning the outside.").format(
                    number=controller.ToolNumber, tool=controller.Tool.Label))
        nose = self._nose(finish)
        # Where the thread face ends at a shoulder of the part, the last finishing cut goes up it. Anywhere else a
        # section ends in bar that still stands, and roughing stops with the insert's tip there: the finishing
        # insert's tip must stop there too, which is its nose's centre one radius short.
        found = self.thread_length(obj).length
        shoulder = found.relief is None and found.wall is not None and abs(found.wall - found.back) <= NEAR_ENOUGH
        start = self.stroke_start(obj)
        thread = {name: _number(getattr(obj, name)) for name in COPIED}
        thread.update(ThreadStandard=str(obj.ThreadStandard), ThreadSize=obj.ThreadSize, ThreadClass=obj.ThreadClass,
                      Pitch=obj.Pitch.Value, EndsInMaterial=True)
        if thread["ThreadStandard"] == "Custom":
            thread["MinDiameter"] = obj.MinDiameter.Value
        steps = []
        for number, one in enumerate(plan, 1):
            front = None if number == 1 else one.front
            at_shoulder = shoulder and number == len(plan)
            steps.append(Step("Rough", number, rough, front, one.back, {"PassOffset": obj.DepthOfCut.Value}))
            steps.append(Step("Finish", number, finish, front, one.back if at_shoulder else one.back + nose))
            if one.thread_end is not None:
                steps.append(Step("Thread", number, obj.ToolController, start, one.thread_end, thread))
        return steps

    def _settle(self, obj, child, step, write):
        """Whether a step's operation differs from what is asked of it; with `write`, make it that."""
        differs = False

        def put(name, value, typed=False):
            nonlocal differs
            held = getattr(child, name)
            bound = typed and name in dict(child.ExpressionEngine)
            number = _number(held)
            same = abs(number - value) <= SAME if isinstance(value, float) else str(number) == str(value)
            if isinstance(value, bool):
                same = bool(number) == value
            if same and not bound:
                return
            differs = True
            if write:
                if bound:
                    child.setExpression(name, None)
                setattr(child, name, value)

        if child.ToolController != step.controller:
            differs = True
            if write:
                child.ToolController = step.controller
        if step.kind == "Thread":
            if self._picked(child) != self._picked(obj):
                differs = True
                if write:
                    child.Base = obj.Base
            named = ("ThreadStandard", "ThreadSize", "ThreadClass")
            asked = step.settings
            if (any(str(getattr(child, name)) != asked[name] for name in named)
                    or abs(child.Pitch.Value - asked["Pitch"]) > SAME):
                differs = True
                if write:
                    child.Proxy.setThread(child, asked["ThreadStandard"], asked["Pitch"], asked["ThreadSize"],
                                          asked["ThreadClass"])
            for name, value in asked.items():
                if name not in (*named, "Pitch"):
                    put(name, value, typed=name == "MinDiameter")
            if write:
                child.Proxy.diameters_from_face(child)
        else:
            for name, value in step.settings.items():
                put(name, value)
        if step.start is not None:
            put("StartDepth", step.start, typed=True)
        put("FinalDepth", step.final, typed=True)
        return differs

    def _create(self, obj, job, step):
        name = f"{obj.Name}_{step.kind}{step.section}"
        child = obj.Document.addObject("Path::FeaturePython", name)
        STEPS[step.kind].Create(name, child, job)
        child.Label = f"{obj.Label} {step.section} {step.kind}"
        if FreeCAD.GuiUp:
            from . import PathTurnLongThreadGui

            PathTurnLongThreadGui.show_step(child, step.kind)
        return child

    @staticmethod
    def _remove(obj, job, stale):
        group = [operation for operation in job.Operations.Group if operation not in stale]
        if group != job.Operations.Group:
            job.Operations.Group = group
        for operation in stale:
            obj.Document.removeObject(operation.Name)

    def sync(self, obj):
        """Make the steps before the thread what the settings ask for, in the job just before this operation.

        A step that is there already is kept and set right; one too many is deleted. Returns the operations.
        ValueError says what is missing or cannot be, and leaves the job as it is.
        """
        job = PathUtils.findParentJob(obj)
        if job is None:
            raise ValueError(translate("Turn Long Thread needs a job."))
        self.diameters_from_face(obj)
        steps = self.steps(obj)
        kept = [child for child in obj.Sections if child is not None]
        kinds = [kind_of(child) for child in kept]
        same = next((index for index, step in enumerate(steps)
                     if index >= len(kept) or kinds[index] != step.kind), len(steps))
        stale, kept = kept[same:], kept[:same]
        if stale:
            obj.Sections = kept
            self._remove(obj, job, stale)
        children = []
        for index, step in enumerate(steps):
            child = kept[index] if index < len(kept) else self._create(obj, job, step)
            self._settle(obj, child, step, write=True)
            children.append(child)
        if list(obj.Sections) != children:
            obj.Sections = children
        self._order(obj, job, children)
        return children

    @staticmethod
    def _order(obj, job, children):
        """Put the steps in the job in their order, where the first of them is, or just before this operation."""
        group = list(job.Operations.Group)
        first = min((group.index(child) for child in children if child in group), default=None)
        others = [operation for operation in group if operation not in children]
        before = sum(1 for operation in group[:first] if operation not in children) if first is not None else None
        at = min(before if before is not None else len(others), others.index(obj))
        ordered = [*others[:at], *children, *others[at:]]
        if ordered != group:
            job.Operations.Group = ordered

    def out_of_step(self, obj):
        """Why the steps in the job are not what the settings ask for, in a few words; empty when they are."""
        try:
            steps = self.steps(obj)
        except ValueError as error:
            return str(error)
        children = list(obj.Sections)
        if [kind_of(child) for child in children] != [step.kind for step in steps]:
            return translate("it has {have} steps in the job and its settings ask for {want}").format(
                have=len(children), want=len(steps))
        job = PathUtils.findParentJob(obj)
        group = list(job.Operations.Group)
        places = [group.index(child) if child in group else -1 for child in children] + [group.index(obj)]
        if -1 in places or places != sorted(places):
            return translate("its steps are not in the job in their order, before it")
        for child, step in zip(children, steps, strict=True):
            if not getattr(child, "Active", True):
                return translate("{step} is switched off").format(step=child.Label)
            if self._settle(obj, child, step, write=False):
                return translate("{step} is not set as it asks").format(step=child.Label)
        return ""

    def summary(self, obj):
        """What the sections are, in a line for the task panel; or what is missing."""
        try:
            plan = self.plan(obj)
            clearance, needed = self.clearance(obj)
        except (ValueError, RuntimeError) as error:
            return str(error)
        if len(plan) == 1:
            return translate("One section: the thread face is no longer than Section Length. Turn Rough, Turn "
                             "Finish, then the thread.")
        text = translate(
            "{count} sections. The bar is turned to Z {backs}, each time followed by the thread: to Z {ends}, then "
            "to its end. A partial thread stops {clearance} short of its section's end, where the bar still stands").format(
                count=len(plan), backs=", Z ".join(_length(one.back) for one in plan),
                ends=", Z ".join(_length(one.thread_end) for one in plan[:-1]), clearance=_length(clearance))
        text += (translate(": what the insert's outline needs. Its holder is not checked.") if clearance <= needed + SAME
                 else translate("; the insert's outline needs {needed}. Its holder is not checked.").format(
                     needed=_length(needed)))
        changes = 3 if obj.RoughController != obj.FinishController else 2
        return text + " " + translate("{changes} tool changes.").format(changes=changes * len(plan))

    def opExecute(self, obj):
        obj.Path = Path.Path()  # a refused thread must leave nothing to post
        self._check_face(obj)
        reason = self.out_of_step(obj)
        if reason:
            raise RuntimeError(translate(
                "{label}: {reason}. Open it and press OK to set up its sections again.").format(
                    label=obj.Label, reason=reason))
        super().opExecute(obj)


def SetupProperties():
    return [*PathTurnThread.SetupProperties(), "SectionLength", "SectionClearance", "DepthOfCut"]


def Create(name, obj=None, parentJob=None):
    if obj is None:
        obj = FreeCAD.ActiveDocument.addObject("Path::FeaturePython", name)
    obj.Proxy = ObjectTurnLongThread(obj, name, parentJob)
    return obj
