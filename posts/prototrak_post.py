# SPDX-License-Identifier: LGPL-2.0-or-later
"""Post processor for the ProtoTRAK SLX lathe control: .CAM files.

Turn Rough, Turn Face and Turn Finish are posted as the part geometry they stored, with G41 or G42:
the file holds the surfaces that are cut, and the control applies the nose radius. A Turn Thread
operation is posted as one G138 from its properties. A tool with no nose radius (grooving, parting,
drilling) is posted as the path of its corner or point, with G40 and a radius of 0 in the control's
tool table. The control converts the file into its own events.
"""

import dataclasses
import json
import math

import FreeCAD
import Path
from Path.Post import PostList
from Path.Post.Processor import SCOPE_INTERNAL, SCOPE_JOB, SCOPE_MACHINE, PostProcessor

from protolathe.cam import Feed, Finish, Passes, Spindle, program, side_code
from protolathe.contour import Contour, Point
from protolathe.machine import FREECAD, MM_PER_INCH, NOSE_CENTRE, NOT_KNOWN, RING, Machine
from protolathe.threads import Thread

translate = FreeCAD.Qt.translate

POST_TYPE = "machine"
FEET_PER_METRE = 1000 / 304.8
APART = 1.0  # mm: so far from the point before a thread the move after it ends, to be a move at all


class Prototrak(PostProcessor):
    """ProtoTRAK SLX (.CAM) post processor."""

    turning_settings = True  # the machine editor explains this post's settings: see PathTurnMachineGui.py

    @classmethod
    def get_common_property_schema(cls):
        """FreeCAD's settings for every post. This one reads none of them, so the machine editor does not show them."""
        return [{**setting, "scope": SCOPE_INTERNAL} if setting.get("scope", SCOPE_MACHINE) == SCOPE_MACHINE else setting
                for setting in super().get_common_property_schema()]

    @classmethod
    def get_property_schema(cls):
        """What may differ from one control to another, for FreeCAD's machine editor: see protolathe/machine.py.

        A setting with scope job is on the Post Process dialog's Options tab as well, for one file.
        """
        return [{**setting, "scope": SCOPE_JOB if setting["per_post"] else SCOPE_MACHINE,
                 "label": translate("CAM", setting["label"]), "help": translate("CAM", setting["help"])}
                for setting in Machine.editable()]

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
        own events. Posts Turn Rough, Turn Face and Turn Finish as part geometry with G41/G42,
        Turn Thread as G138, and tools with no nose radius as the path of their corner, with G40.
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
            self._refuse_out_of_date(sources)
            check, reads = self._radius_check(machine)
            checked = False
            for source in sources:
                converted, note = self._convert(source, machine)
                if isinstance(converted, (Finish, Passes, Thread)):
                    converted = [converted]
                if check is not None and not isinstance(converted[0], Thread) and not self._is_drill(source):
                    at = self._check_point(source, check)
                    converted = [dataclasses.replace(one, check=at) for one in converted]
                    checked = True
                operations += converted
                for line in (note,) if isinstance(note, str) else note:
                    if line not in notes:
                        notes.append(line)
            notes.insert(1, self._stock_note(sources[0], machine))  # once every operation is known to have a path
            if machine.radius_check and machine.g40_follows != NOSE_CENTRE:
                notes.insert(1, "NO STOP CHECKS R: G40 FOLLOWS THE TIP ON THIS CONTROL. CHECK " + (
                    "THE INSERT'S OWN R" if machine.nose_radius_by == FREECAD else "THE TOOL TABLE"))
            if checked:
                notes.insert(1, f"AT EACH M00 STOP THE DRO MUST READ {reads}. IF NOT, CHECK R IN THE TOOL TABLE")
            title = self._job.Label if name == "allitems" else f"{self._job.Label} - {name}"
            output.append((name, program(title, operations, machine, notes)))
        if not output:
            raise ValueError(translate("CAM", "There is no operation to post."))
        return output

    def _refuse_out_of_date(self, sources):
        """Refuse an operation computed for a stock that the job no longer gives it: see PathTurnChain.py."""
        from PathTurnScripts import PathTurnChain
        from PathTurnScripts.PathTurnBase import ObjectOp

        for source in sources:
            # One with no path is refused further on, for what is wrong with it.
            if isinstance(getattr(source, "Proxy", None), ObjectOp) and source.Path.Commands:
                reason = PathTurnChain.out_of_date(source, self._job)
                if reason:
                    raise ValueError(translate(
                        "CAM", "{reason} Its path is for a stock that is no longer what it starts from. Recompute "
                               "the job, then post it again.").format(reason=reason[0].upper() + reason[1:]))

    def _stock_note(self, first, machine):
        """What the header says of the stock the program starts from: the first operation's, as it finds it."""
        from PathTurnScripts.PathTurnStockPreview import StockBefore

        try:
            material = StockBefore(first, self._job).material
        except ValueError as error:
            raise ValueError(f"{first.Label}: {error}") from error

        def number(length):  # the stock is known to about 0.005 mm: a decimal fewer than a size that is cut
            return f"{length * machine.per_mm:.{max(machine.decimals - 1, 0)}f}"

        note = f"STOCK AT THE START: X{number(2 * material.radius)} ACROSS, ITS END AT Z{number(material.front)}"
        hole = material.inner(material.front - 0.01)
        if 0 < hole < math.inf:
            note += f", A HOLE X{number(2 * hole)} IN IT"
        return note

    def _radius_check(self, machine):
        """Where every tool's tip stops to be checked, (radius, Z) in mm, and how the readout shows it."""
        if not machine.radius_check or machine.g40_follows != NOSE_CENTRE:
            return None, ""  # a readout that shows the tip reads the same whatever radius the table holds
        stock = self._job.Stock.Shape.BoundBox
        # An inch clear of the stock on both sides, at a round number, whichever tool is in.
        room, round_to = (1.0, 0.5) if machine.inch else (25.0, 10.0)
        diameter = math.ceil((2 * stock.XMax * machine.per_mm + 2 * room) / round_to) * round_to
        z = math.ceil((stock.ZMax * machine.per_mm + room) / round_to) * round_to
        decimals = machine.decimals
        return Point(diameter / 2 / machine.per_mm, z / machine.per_mm), f"X{diameter:.{decimals}f} Z{z:.{decimals}f}"

    @staticmethod
    def _side(stored):
        """The tool's side of the travel in a stored program. The first version named the SLX's own code for it."""
        return stored.get("side") or {"G41": "left", "G42": "right"}[stored["compensation"]]

    @staticmethod
    def _is_drill(operation):
        from PathTurnScripts.PathTurnToolBit import is_drill_tool

        return is_drill_tool(getattr(operation.ToolController, "Tool", None))

    @staticmethod
    def _check_point(operation, tip):
        """Where the centre of the nose is when the tool's tip is at `tip`."""
        from PathTurnScripts.PathTurnAddonHelpers import getToolSegments
        from PathTurnScripts.PathTurnFinish import nose_radius

        bit = operation.ToolController.Tool
        if not hasattr(bit, "Compensation"):
            return tip  # no nose radius
        segments = getToolSegments(bit.Shape)
        nose = nose_radius(segments)
        inside = str(getattr(operation, "Mode", "")) == "Internal"  # a bar's tip points away from the axis
        return Point(tip.x + (-nose if inside else nose), tip.z + nose)

    def _convert(self, operation, machine):
        """A document operation as protolathe operations, and its line or lines for the header."""
        controller = operation.ToolController
        if controller is None:
            raise ValueError(f"{operation.Label}: no Tool Controller.")
        tool = int(controller.ToolNumber)
        if hasattr(operation, "FinishProgram"):
            return self._finish(operation, controller, tool, machine)
        if hasattr(operation, "CutProgram"):
            return self._cuts(operation, controller, tool, machine)
        if hasattr(operation, "GrooveProgram"):
            return self._groove(operation, controller, tool, machine)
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
        if hasattr(bit, "Compensation"):
            raise ValueError(translate(
                "CAM", "{label}: this kind of operation is not posted for a tool with a nose radius, because its "
                       "numbers would not be the sizes that are cut. Use Turn Rough, Turn Face or Turn "
                       "Finish.").format(label=operation.Label))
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
        note = f"T{tool} G40, PATH IS THE TOOL'S REFERENCE POINT, TABLE R 0{limit}"
        # The addon's rapids end with the reference point on the stock.
        return Passes(tool=tool, spindle=spindle, feed=feed, moves=tuple(moves), feed_in=machine.feed_in), note

    @staticmethod
    def _path_note(tool, machine):
        """What the header says about the numbers of a cut where FreeCAD applies the nose radius."""
        if machine.nose_radius_by != FREECAD:
            return []
        what = ("THE NOSE'S CENTRE FOR THAT R, NOT THE SIZES CUT" if machine.g40_follows == NOSE_CENTRE
                else "THE TOOL'S TIP FOR THAT R: TAPERS AND ARCS ARE NOT THE PART'S")
        return [f"T{tool} THE FILE HOLDS THE PATH OF {what}. ANOTHER R: POST AGAIN"]

    def _cuts(self, operation, controller, tool, machine):
        """Turn Rough and Turn Face: every pass as the surface it leaves."""
        if not operation.CutProgram:
            raise ValueError(translate(
                "CAM", "{label} has nothing to post. Recompute it and clear any error first.").format(
                    label=operation.Label))
        stored = json.loads(operation.CutProgram)
        spindle, feed, limit = self._speed_and_feed(operation, controller, machine)
        inside = str(getattr(operation, "Mode", "")) == "Internal"
        cuts = [Finish(
            tool=tool, side=self._side(stored), spindle=spindle, feed=feed,
            path=Contour.from_data(cut["path"]), approach=tuple(Point(*point) for point in cut["approach"]),
            retract=tuple(Point(*point) for point in cut["retract"]), nose=stored["nose_radius"], bar=inside)
            for cut in stored["cuts"]]

        def number(length):
            return f"{length * machine.per_mm:.{machine.decimals}f}"

        side = "FACE" if not hasattr(operation, "Mode") else "ID" if inside else "OD"
        notes = [f"T{tool} NOSE R{number(stored['nose_radius'])} {side_code(self._side(stored), machine)} {side}{limit}",
                 *self._path_note(tool, machine)]
        if inside:
            notes.append(self._bar_note(controller, tool, machine))
        if hasattr(operation, "Mode") and operation.StockToLeave > 0:
            notes.append(f"T{tool} ROUGHING LEAVES {number(operation.StockToLeave)} ON EVERY SURFACE")
        notes += [f"T{tool} CANNOT REACH Z{number(front)} TO Z{number(back)}: MORE IS LEFT THERE"
                  for front, back in stored["left"]]
        return cuts, notes

    def _groove(self, operation, controller, tool, machine):
        """Turn Groove: the moves of the insert's corner nearest the chuck."""
        if not operation.GrooveProgram:
            raise ValueError(translate(
                "CAM", "{label} has nothing to post. Recompute it and clear any error first.").format(
                    label=operation.Label))
        stored = json.loads(operation.GrooveProgram)
        spindle, feed, limit = self._speed_and_feed(operation, controller, machine)

        def number(length):
            return f"{length * machine.per_mm:.{machine.decimals}f}"

        notes = [
            f"T{tool} GROOVING G40, TABLE R 0{limit}",
            f"T{tool} Z IS FOR THE INSERT'S CORNER NEAREST THE CHUCK: TOUCH OFF THAT ONE",
            f"T{tool} INSERT {number(stored['width'])} WIDE. GROOVE FLOOR X{number(2 * stored['floor'])}",
            f"T{tool} GROOVE WALLS FROM Z{number(stored['front'])} TO Z{number(stored['back'])}"]
        if stored.get("inside"):
            notes += [f"T{tool} THE GROOVE IS IN THE BORE: BORE THAT FIRST", self._bar_note(controller, tool, machine)]
        moves = tuple((rapid, Point(x, z)) for rapid, x, z in stored["moves"])
        return Passes(tool=tool, spindle=spindle, feed=feed, moves=moves), notes

    def _finish(self, operation, controller, tool, machine):
        if not operation.FinishProgram:
            raise ValueError(translate(
                "CAM", "{label} has nothing to post. Recompute it and clear any error first.").format(
                    label=operation.Label))
        stored = json.loads(operation.FinishProgram)
        spindle, feed, limit = self._speed_and_feed(operation, controller, machine)
        nose, side = stored["nose_radius"] * machine.per_mm, self._side(stored)
        inside = str(getattr(operation, "Mode", "")) == "Internal"
        cuts = [Finish(
            tool=tool, side=side, spindle=spindle, feed=feed, path=Contour.from_data(cut["path"]),
            approach=tuple(Point(*point) for point in cut["approach"]),
            retract=tuple(Point(*point) for point in cut["retract"]), nose=stored["nose_radius"], bar=inside)
            for cut in stored.get("cuts") or [stored]]  # before version 3 there was one cut
        note = (f"T{tool} NOSE R{nose:.{machine.decimals}f} {side_code(side, machine)} "
                f"{'ID' if inside else 'OD'}{limit}")
        return cuts, [note, *self._path_note(tool, machine), *([self._bar_note(controller, tool, machine)] if inside else [])]

    @staticmethod
    def _bar_note(controller, tool, machine):
        """What the header says about the bar of a tool that works in a bore."""
        from PathTurnScripts.PathTurnBore import smallest_bore

        bar = smallest_bore(controller)
        if bar <= 0:
            return f"T{tool} BAR NOT CHECKED AGAINST THE BORE"
        return f"T{tool} BAR FOR BORES FROM {bar * machine.per_mm:.{machine.decimals}f}"

    def _around_to_thread(self, clear, clearance):
        """Rapids to a thread on the outside, from in front of the stock and beside it; away from it they run backward.

        After the cycle the tool is at the major diameter, and a G00 back to where it was before the thread makes no
        event. So the move straight out ends farther out than `clear`, or the next move would start from the thread.
        """
        stock = self._job.Stock.Shape.optimalBoundingBox(False, False)
        aside, z_safe = max(stock.XMax + clearance, clear.x + APART), stock.ZMax + clearance
        beside = Point(aside, clear.z)
        return (Point(aside, z_safe), beside) if clear.z < z_safe else (beside,)

    def _thread(self, operation, controller, tool, machine):
        clearance = self._job.SetupSheet.SafeHeightOffset.Value
        major = operation.MaxDiameter.Value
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
            start, end = operation.Proxy.stroke(operation)  # of the tip: the tool itself goes on to Axial Min
        except ValueError as error:
            raise ValueError(f"{operation.Label}: {error}") from error
        inside = operation.Proxy.bore_cut(operation) if spec.inside else None
        clear = inside.at if inside else Point(major / 2 + clearance, start)
        around = self._around_to_thread(clear, clearance) if inside is None else ()
        thread = Thread(
            tool=tool, rpm=float(controller.SpindleSpeed), major=major, minor=operation.MinDiameter.Value,
            z_start=start, z_end=end, pitch=operation.Pitch.Value,
            passes=int(operation.Passes), spring_passes=int(operation.SpringPasses),
            plunge_angle=float(operation.PlungeAngle), starts=int(operation.Starts), outside=inside is None,
            approach=clear, retract=clear,
            way_in=inside.way_in if inside else around, way_out=inside.way_out if inside else tuple(reversed(around)))

        def number(length):
            return f"{length * machine.per_mm:.{machine.decimals}f}"

        pitch = (f"{round(MM_PER_INCH / thread.pitch, 2):g} TPI" if machine.inch else f"PITCH {number(thread.pitch)}")
        blank, cut = (thread.minor, major) if inside else (major, thread.minor)
        note = (f"T{tool} THREAD {spec.name or pitch}: {'BORE ' if inside else ''}X{number(blank)} "
                f"CUT TO X{number(cut)}")
        if spec.name:
            note += f", TIP R{number(spec.tip_radius)}"
        if operation.Proxy.ends_in_material(operation):
            note += f", RUNS OUT AT Z{number(thread.z_end)}, NO RELIEF"
            if machine.thread_end == RING:
                note += ", A RING IS LEFT THERE"
        # The file is for the tool's tip. Touched on the face of the stock, the tool's chuck side is at Z0 and
        # its tip that far in front of it.
        reach = operation.Proxy.reach(operation, spec.inside)
        limit = number(operation.Proxy.limits(operation)[1])
        # Once for the tool, however many threads it cuts; how far it goes, for each of them.
        notes = [note, f"T{tool} ZERO: TOUCH ITS CHUCK SIDE ON THE FACE, SET Z +{number(reach)}",
                 f"T{tool} GOES AS FAR AS Z{limit}"]
        _, full, leaves = operation.Proxy.tooth(operation)
        if full > 0:
            notes.append(f"T{tool} FULL PROFILE: ITS SHOULDERS TOP THE CRESTS AND LEAVE X{number(leaves)}")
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
                notes.append(f"T{tool} GOES {number(inside.past_back)} PAST THE BACK OF THE PART, TO "
                             f"Z{limit}. CHECK THE CHUCK")
            elif inside.floor is not None:
                notes.append(f"T{tool} END OF THE BAR NOT CHECKED AGAINST THE BORE'S FLOOR AT Z{number(inside.floor)}")
            notes.append(self._bar_note(controller, tool, machine))
        pulled = machine.pull_out(inside=inside is not None)
        if inside and machine.internal_pull_out == NOT_KNOWN:
            notes.append(f"T{tool} AIR RUN THIS THREAD FIRST: WHICH WAY THE TOOL PULLS OUT IS NOT PROVEN")
        elif (major - thread.minor) / 2 > pulled + 1e-6:
            notes.append(f"T{tool} AIR RUN THIS THREAD FIRST: IT IS DEEPER THAN THE {number(pulled)} THE TOOL PULLS OUT")
        return thread, notes


Path.Log.setLevel(Path.Log.Level.INFO, Path.Log.thisModule())
