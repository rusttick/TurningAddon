# SPDX-License-Identifier: LGPL-2.0-or-later
"""Post processor for the ProtoTRAK SLX lathe control: .CAM files.

It does not translate operation paths. A Turn Finish operation is posted from the part geometry
it stored, with G41 or G42, so the control applies the nose radius; a Turn Thread operation is
posted as one G137 from its properties. The control converts the file into its own events.
"""

import json

import FreeCAD
import Path
from Path.Post import PostList
from Path.Post.Processor import PostProcessor

from protolathe.cam import Feed, Finish, Spindle, program
from protolathe.contour import Contour, Point
from protolathe.machine import MM_PER_INCH, Machine
from protolathe.threads import Thread

translate = FreeCAD.Qt.translate

POST_TYPE = "machine"
FEET_PER_METRE = 1000 / 304.8


class Prototrak(PostProcessor):
    """ProtoTRAK SLX (.CAM) post processor."""

    def __init__(self, job):
        super().__init__(
            job=job,
            tooltip=translate("CAM", "ProtoTRAK SLX lathe control, .CAM files"),
            tooltipargs=[],
            units="Imperial",
        )

    @property
    def tooltip(self):
        return """
        ProtoTRAK SLX lathe control. Writes .CAM files, which the control converts into its
        own events. Posts Turn Finish operations as part geometry with G41/G42 and Turn Thread
        operations as G137.
        """

    @property
    def tooltipArgs(self):
        return super().tooltipArgs

    @property
    def units(self):
        return self._units

    def get_file_extension(self):
        return "CAM"  # the control converts only files with this extension

    def export(self):
        return self.export2()

    def export2(self):
        """One (name, text) pair per output file, for FreeCAD's Post Process command.

        The control's files end each line with carriage return and line feed. FreeCAD's Post
        Process dialog writes the text with the computer's own line ends, so it gets plain line
        feeds to turn into those. Anything else that asks gets the finished text.
        """
        return self.programs("\n" if getattr(self, "_dialog_handled", False) else "\r\n")

    def programs(self, line_end="\r\n"):
        """One (name, text) pair per output file, its lines ended as asked."""
        if not getattr(self, "_bundle_applied", False) and self._machine is not None:
            self.apply_configuration_bundle()
        imperial = getattr(getattr(self._machine, "output", None), "units", None)
        imperial = getattr(imperial, "value", imperial) != "metric"
        # Block numbers and precision as the machine definition, or the Post Process dialog, sets them.
        # A job with no machine gets the control's own formats.
        options = {}
        if self._machine is not None:
            options = {
                "axis_decimals": self.values.get("AXIS_PRECISION"),
                "feed_decimals": self.values.get("FEED_PRECISION"),
                "block_numbers": bool(self.values.get("OUTPUT_LINE_NUMBERS", True)),
                "block_number_start": int(self.values.get("LINE_NUMBER_START", 10)),
                "block_number_step": int(self.values.get("LINE_INCREMENT", 10)),
            }
        machine = Machine(units="inch" if imperial else "mm", line_end=line_end, **options)
        fixtures = list(getattr(self._job, "Fixtures", []) or [])
        if len(fixtures) != 1:
            # FreeCAD lists the operations once per work coordinate system; the control has none.
            raise ValueError(translate(
                "CAM", "Select exactly one work coordinate system (G54) on the job's Output tab. FreeCAD "
                       "needs one to list the operations; the ProtoTRAK file carries none."))
        sections = self._buildPostList() if self._machine is not None else PostList.buildPostList(self)
        output = []
        for name, postables in sections:
            sources = [item.source for item in postables
                       if item.item_type == "operation" and getattr(item.source, "Active", True)]
            if not sources:
                continue
            operations, notes = [], [
                ("INCH" if imperial else "MM") + ". ABS 0: X ON CENTRE, Z AT THE MODEL'S Z0"]
            for source in sources:
                operation, note = self._convert(source, machine)
                operations.append(operation)
                if note not in notes:
                    notes.append(note)
            title = self._job.Label if name == "allitems" else f"{self._job.Label} - {name}"
            output.append((name, program(title, operations, machine, notes)))
        if not output:
            raise ValueError(translate("CAM", "There is no operation to post."))
        return output

    def _convert(self, operation, machine):
        """A document operation as a protolathe operation, and its line for the header."""
        controller = operation.ToolController
        if controller is None:
            raise ValueError(f"{operation.Label}: no Tool Controller.")
        tool = int(controller.ToolNumber)
        if hasattr(operation, "FinishProgram"):
            return self._finish(operation, controller, tool, machine)
        if all(hasattr(operation, name) for name in ("Pitch", "Passes", "PlungeAngle", "SpringPasses")):
            return self._thread(operation, controller, tool, machine)
        raise ValueError(translate(
            "CAM", "{label}: the ProtoTRAK post takes Turn Finish and Turn Thread operations only.").format(
                label=operation.Label))

    def _finish(self, operation, controller, tool, machine):
        if not operation.FinishProgram:
            raise ValueError(translate(
                "CAM", "{label} has nothing to post. Recompute it and clear any error first.").format(
                    label=operation.Label))
        stored = json.loads(operation.FinishProgram)
        if str(getattr(controller, "TurnSpindleMode", "RPM")) == "CSS":
            # The Tool Controller keeps surface speed in m/min; an inch program wants ft/min.
            surface = float(controller.TurnSurfaceSpeed) * (FEET_PER_METRE if machine.inch else 1)
            spindle = Spindle(constant_surface_speed=True, speed=surface)
            limit = f", MAX RPM {int(controller.TurnMaxSpindleSpeed)} SET AT THE CONTROL"
        else:
            if float(controller.SpindleSpeed) <= 0:
                raise ValueError(translate(
                    "CAM", "{label}: set a spindle speed, or choose Constant Surface Speed, on the "
                           "Turning Speed and Feed page.").format(label=controller.Label))
            spindle = Spindle(constant_surface_speed=False, speed=float(controller.SpindleSpeed))
            limit = ""
        if str(getattr(controller, "TurnFeedMode", "Per minute")) == "Per revolution":
            per_rev = controller.TurnFeedPerRev.Value
            if per_rev <= 0:
                raise ValueError(translate(
                    "CAM", "{label}: set a feed per revolution on the Turning Speed and Feed page.").format(
                        label=controller.Label))
            feed = Feed(per_rev=True, rate=per_rev * machine.per_mm)
        else:
            per_minute = controller.HorizFeed.getValueAs("mm/min").Value
            if per_minute <= 0:
                raise ValueError(translate(
                    "CAM", "{label}: set a feed per minute, or choose Per revolution, on the Turning "
                           "Speed and Feed page.").format(label=controller.Label))
            feed = Feed(per_rev=False, rate=per_minute * machine.per_mm)
        nose = stored["nose_radius"] * machine.per_mm
        cut = Finish(
            tool=tool, compensation=stored["compensation"], spindle=spindle, feed=feed,
            path=Contour.from_data(stored["path"]),
            approach=tuple(Point(*point) for point in stored["approach"]),
            retract=tuple(Point(*point) for point in stored["retract"]))
        return cut, f"T{tool} NOSE R{nose:.{machine.decimals}f} {stored['compensation']} OD{limit}"

    def _thread(self, operation, controller, tool, machine):
        clearance = self._job.SetupSheet.SafeHeightOffset.Value
        major, start = operation.MaxDiameter.Value, operation.StartDepth.Value
        if operation.Pitch.Value <= 0 or major <= 0:
            raise ValueError(translate(
                "CAM", "{label}: choose a thread size, or set the pitch and diameters, first.").format(
                    label=operation.Label))
        if not operation.Path.Commands:  # the operation's own collision check failed, or it never ran
            raise ValueError(translate(
                "CAM", "{label} has nothing to post. Recompute it and clear any error first.").format(
                    label=operation.Label))
        clear = Point(major / 2 + clearance, start)
        if float(controller.SpindleSpeed) <= 0:
            raise ValueError(translate(
                "CAM", "{label}: set a spindle speed on the Turning Speed and Feed page. A thread is "
                       "cut at a fixed RPM.").format(label=controller.Label))
        thread = Thread(
            tool=tool, rpm=float(controller.SpindleSpeed), major=major, z_start=start,
            z_end=operation.FinalDepth.Value, pitch=operation.Pitch.Value, passes=int(operation.Passes),
            spring_passes=int(operation.SpringPasses), plunge_angle=float(operation.PlungeAngle),
            starts=int(operation.Starts), outside=True, approach=clear, retract=clear)
        pitch = thread.pitch * machine.per_mm
        size = f"{round(MM_PER_INCH / thread.pitch, 2):g} TPI" if machine.inch else f"PITCH {pitch:.{machine.decimals}f}"
        return thread, f"T{tool} THREAD X{major * machine.per_mm:.{machine.decimals}f} {size}"


Path.Log.setLevel(Path.Log.Level.INFO, Path.Log.thisModule())
