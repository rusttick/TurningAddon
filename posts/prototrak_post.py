# SPDX-License-Identifier: LGPL-2.0-or-later
"""Post processor for the ProtoTRAK SLX lathe control: .CAM files.

A Turn Finish operation is posted from the part geometry it stored, with G41 or G42, so the
control applies the nose radius. A Turn Thread operation is posted as one G138 from its
properties. Any other turning operation (roughing, profiling, grooving, parting, drilling) is
posted as the path it computed, with G40: that path is already where the tool goes. The control
converts the file into its own events.
"""

import json

import FreeCAD
import Path
from Path.Post import PostList
from Path.Post.Processor import SCOPE_MACHINE, PostProcessor

from protolathe.cam import Feed, Finish, Passes, Spindle, program
from protolathe.contour import Contour, Point
from protolathe.machine import MM_PER_INCH, NOT_KNOWN, RING, Machine
from protolathe.threads import Thread

translate = FreeCAD.Qt.translate

POST_TYPE = "machine"
FEET_PER_METRE = 1000 / 304.8


class Prototrak(PostProcessor):
    """ProtoTRAK SLX (.CAM) post processor."""

    @classmethod
    def get_property_schema(cls):
        """What is still open about the control, for FreeCAD's machine editor: see protolathe/machine.py."""
        return [{**setting, "scope": SCOPE_MACHINE, "label": translate("CAM", setting["label"]),
                 "help": translate("CAM", setting["help"])} for setting in Machine.editable()]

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
        own events. Posts Turn Finish operations as part geometry with G41/G42, Turn Thread
        operations as G138, and any other turning operation as the path it computed, with G40.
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

        FreeCAD's Post Process dialog writes the text with the computer's own line ends, so it gets
        plain line feeds to turn into those. Anything else that asks gets carriage return and line
        feed. The control takes either.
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
                # FreeCAD's "Duplicate Commands" and "Duplicate Parameters"
                "repeat_commands": bool(self.values.get("OUTPUT_DUPLICATE_COMMANDS", True)),
                "repeat_axis_values": bool(self.values.get("OUTPUT_DOUBLES", True)),
                **Machine.settings_in(self._machine.postprocessor_properties),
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
                for line in (note,) if isinstance(note, str) else note:
                    if line not in notes:
                        notes.append(line)
            title = self._job.Label if name == "allitems" else f"{self._job.Label} - {name}"
            output.append((name, program(title, operations, machine, notes)))
        if not output:
            raise ValueError(translate("CAM", "There is no operation to post."))
        return output

    def _convert(self, operation, machine):
        """A document operation as a protolathe operation, and its line or lines for the header."""
        controller = operation.ToolController
        if controller is None:
            raise ValueError(f"{operation.Label}: no Tool Controller.")
        tool = int(controller.ToolNumber)
        if hasattr(operation, "FinishProgram"):
            return self._finish(operation, controller, tool, machine)
        if all(hasattr(operation, name) for name in ("Pitch", "Passes", "PlungeAngle", "SpringPasses")):
            return self._thread(operation, controller, tool, machine)
        if hasattr(operation, "MinDiameter") and hasattr(operation, "MaxDiameter"):
            return self._passes(operation, controller, tool, machine)
        raise ValueError(translate(
            "CAM", "{label}: the ProtoTRAK post takes turning operations only.").format(label=operation.Label))

    def _speed_and_feed(self, operation, controller, machine):
        """Spindle and feed from the Tool Controller's turning settings, and a note on the RPM limit."""
        css_allowed = getattr(getattr(operation, "Proxy", None), "supports_css", True)
        if css_allowed and str(getattr(controller, "TurnSpindleMode", "RPM")) == "CSS":
            # The Tool Controller keeps surface speed in m/min; an inch program wants ft/min.
            surface = float(controller.TurnSurfaceSpeed) * (FEET_PER_METRE if machine.inch else 1)
            spindle = Spindle(constant_surface_speed=True, speed=surface)
            limit = f", MAX RPM {int(controller.TurnMaxSpindleSpeed)} SET AT THE CONTROL"
        else:
            if float(controller.SpindleSpeed) <= 0:
                raise ValueError(translate(
                    "CAM", "{label}: set a spindle speed, or choose Constant Surface Speed. Open this Tool "
                           "Controller in the job's tree.").format(label=controller.Label))
            spindle = Spindle(constant_surface_speed=False, speed=float(controller.SpindleSpeed))
            limit = ""
        if css_allowed and str(getattr(controller, "TurnFeedMode", "Per minute")) == "Per revolution":
            per_rev = controller.TurnFeedPerRev.Value
            if per_rev <= 0:
                raise ValueError(translate(
                    "CAM", "{label}: set a feed per revolution. Open this Tool Controller in the job's "
                           "tree.").format(label=controller.Label))
            feed = Feed(per_rev=True, rate=per_rev * machine.per_mm)
        else:
            per_minute = controller.HorizFeed.getValueAs("mm/min").Value
            if per_minute <= 0:
                raise ValueError(translate(
                    "CAM", "{label}: set a feed per minute, or choose Per revolution. Open this Tool "
                           "Controller in the job's tree.").format(label=controller.Label))
            feed = Feed(per_rev=False, rate=per_minute * machine.per_mm)
        return spindle, feed, limit

    def _passes(self, operation, controller, tool, machine):
        """An operation's own path: straight rapids and feeds for the tool's reference point."""
        bit = controller.Tool
        if getattr(bit, "ToolPost", "Front") != "Front":
            raise ValueError(translate("CAM", "{label}: only a Front tool post can be posted.").format(
                label=operation.Label))
        if hasattr(bit, "Compensation") and str(bit.Compensation) != "Tip centre":
            # Under G40 the control runs the centre of the nose along the programmed path.
            raise ValueError(translate(
                "CAM", "{label}: set the tool's Compensation to 'Tip centre' and recompute. The control "
                       "follows the path with the centre of the nose.").format(label=operation.Label))
        moves, x, z = [], None, None
        for command in operation.Path.Commands:
            name = command.Name
            if name in ("G0", "G00", "G1", "G01"):
                parameters = command.Parameters
                if abs(parameters.get("Y", 0.0)) > 1e-7:
                    raise ValueError(f"{operation.Label}: the path leaves the XZ plane.")
                x, z = parameters.get("X", x), parameters.get("Z", z)
                if x is None or z is None:
                    continue  # nothing to go to yet
                if x < -1e-7:
                    raise ValueError(f"{operation.Label}: the path goes to the far side of the spindle axis.")
                moves.append((name in ("G0", "G00"), Point(x, z)))
            elif name.startswith("G") and name not in ("G18", "G21", "G40", "G90", "G94", "G95"):
                raise ValueError(translate(
                    "CAM", "{label}: its path has a {move} move, which the ProtoTRAK post cannot write.").format(
                        label=operation.Label, move=name))
        if not any(not rapid for rapid, _ in moves):
            raise ValueError(translate(
                "CAM", "{label} has nothing to post. Recompute it and clear any error first.").format(
                    label=operation.Label))
        spindle, feed, limit = self._speed_and_feed(operation, controller, machine)
        nose = 0.0  # mm; a tool with no nose to position by is programmed by its reference corner
        if hasattr(bit, "Compensation"):
            from PathTurnScripts import PathTurnAddonHelpers
            from PathTurnScripts.PathTurnFinish import nose_radius

            nose = nose_radius(PathTurnAddonHelpers.getToolSegments(bit.Shape))
            note = f"T{tool} NOSE R{nose * machine.per_mm:.{machine.decimals}f} G40, PATH IS THE NOSE CENTRE{limit}"
        else:
            note = f"T{tool} G40, PATH IS THE TOOL'S REFERENCE POINT, TABLE R 0{limit}"
        # The addon's rapids end with the reference point on the stock, the nose already in it.
        return Passes(tool=tool, spindle=spindle, feed=feed, moves=tuple(moves), feed_in=nose + machine.feed_in), note

    def _finish(self, operation, controller, tool, machine):
        if not operation.FinishProgram:
            raise ValueError(translate(
                "CAM", "{label} has nothing to post. Recompute it and clear any error first.").format(
                    label=operation.Label))
        stored = json.loads(operation.FinishProgram)
        spindle, feed, limit = self._speed_and_feed(operation, controller, machine)
        nose = stored["nose_radius"] * machine.per_mm
        cut = Finish(
            tool=tool, compensation=stored["compensation"], spindle=spindle, feed=feed,
            path=Contour.from_data(stored["path"]),
            approach=tuple(Point(*point) for point in stored["approach"]),
            retract=tuple(Point(*point) for point in stored["retract"]))
        inside = stored["compensation"] == "G42"
        note = f"T{tool} NOSE R{nose:.{machine.decimals}f} {stored['compensation']} {'ID' if inside else 'OD'}{limit}"
        return cut, [note, *([self._bar_note(controller, tool, machine)] if inside else [])]

    @staticmethod
    def _bar_note(controller, tool, machine):
        """What the header says about the bar of a tool that works in a bore."""
        from PathTurnScripts.PathTurnBore import smallest_bore

        bar = smallest_bore(controller)
        if bar <= 0:
            return f"T{tool} BAR NOT CHECKED AGAINST THE BORE"
        return f"T{tool} BAR FOR BORES FROM {bar * machine.per_mm:.{machine.decimals}f}"

    def _thread(self, operation, controller, tool, machine):
        clearance = self._job.SetupSheet.SafeHeightOffset.Value
        major, start = operation.MaxDiameter.Value, operation.StartDepth.Value
        if operation.Pitch.Value <= 0 or major <= 0:
            raise ValueError(translate(
                "CAM", "{label}: select a thread face and choose a pitch first.").format(
                    label=operation.Label))
        if not operation.Path.Commands:  # the operation's own collision check failed, or it never ran
            raise ValueError(translate(
                "CAM", "{label} has nothing to post. Recompute it and clear any error first.").format(
                    label=operation.Label))
        if float(controller.SpindleSpeed) <= 0:
            raise ValueError(translate(
                "CAM", "{label}: set a spindle speed. A thread is cut at a fixed RPM. Open this Tool "
                       "Controller in the job's tree.").format(label=controller.Label))
        try:
            spec = operation.Proxy.thread_spec(operation)
        except ValueError as error:
            raise ValueError(f"{operation.Label}: {error}") from error
        from PathTurnScripts.PathTurnThread import BORE_LANE

        inside = operation.Proxy.bore_cut(operation) if spec.inside else None
        clear = inside.at if inside else Point(major / 2 + clearance, start)
        thread = Thread(
            tool=tool, rpm=float(controller.SpindleSpeed), major=major, minor=operation.MinDiameter.Value,
            z_start=start, z_end=operation.FinalDepth.Value, pitch=operation.Pitch.Value,
            passes=int(operation.Passes), spring_passes=int(operation.SpringPasses),
            plunge_angle=float(operation.PlungeAngle), starts=int(operation.Starts), outside=inside is None,
            approach=clear, retract=clear,
            way_in=inside.way_in if inside else (), way_out=inside.way_out if inside else ())

        def number(length):
            return f"{length * machine.per_mm:.{machine.decimals}f}"

        pitch = (f"{round(MM_PER_INCH / thread.pitch, 2):g} TPI" if machine.inch else f"PITCH {number(thread.pitch)}")
        blank, cut = (thread.minor, major) if inside else (major, thread.minor)
        note = (f"T{tool} THREAD {spec.name or pitch}: {'BORE ' if inside else ''}X{number(blank)} "
                f"CUT TO X{number(cut)}")
        if spec.name:
            note += f", TIP R{number(spec.tip_radius)}"
        if getattr(operation, "EndsInMaterial", False) and not (inside and inside.past_back > 0):
            note += f", RUNS OUT AT Z{number(thread.z_end)}, NO RELIEF"
            if machine.thread_end == RING:
                note += ", A RING IS LEFT THERE"
        notes = [note]
        if spec.limits is not None:  # what the thread is gauged against
            held = spec.limits
            which, sizes = ("MINOR", held.minor) if inside else ("MAJOR", held.major)
            notes.append(f"{spec.name}: {which} {number(sizes[0])}-{number(sizes[1])}, PITCH DIAMETER "
                         f"{number(held.pitch_diameter[0])}-{number(held.pitch_diameter[1])}")
            if spec.off_size:
                notes.append(f"X{number(blank)} IS OUTSIDE THE {which} LIMITS")
            if spec.bluntest:
                notes.append(f"T{tool} TIP IS TOO BLUNT: THE BOLT NEEDS R{number(spec.bluntest)} OR LESS")
        if inside:
            if inside.past_back > 0:
                notes.append(f"T{tool} RUNS {number(inside.past_back)} PAST THE BACK OF THE PART, TO "
                             f"Z{number(thread.z_end)}. CHECK THE CHUCK")
            elif inside.floor is not None:
                notes.append(f"T{tool} END OF THE BAR NOT CHECKED AGAINST THE BORE'S FLOOR AT Z{number(inside.floor)}")
            notes.append(self._bar_note(controller, tool, machine))
            if machine.internal_pull_out == NOT_KNOWN:
                notes.append(f"T{tool} AIR RUN THIS THREAD FIRST: WHICH WAY THE TOOL PULLS OUT IS NOT PROVEN")
            elif (major - thread.minor) / 2 > BORE_LANE:
                notes.append(f"T{tool} AIR RUN THIS THREAD FIRST: IT IS DEEPER THAN THE {number(BORE_LANE)} THE TOOL "
                             "PULLS OUT")
        return thread, notes


Path.Log.setLevel(Path.Log.Level.INFO, Path.Log.thisModule())
