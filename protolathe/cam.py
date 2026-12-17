# SPDX-License-Identifier: LGPL-2.0-or-later
"""Write .CAM files, the G-code the ProtoTRAK SLX converts into events when it opens them.

A program is a list of operations, each with its own tool. The block layout is the one the
lathe accepted in machine round 2 (programs C1, C2 and C4).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import zip_longest

from .arcs import absorb_short, prepare, split_arcs
from .contour import Arc, Contour, Line, Point
from .machine import FREECAD, SLX, TOOL_TIP, Machine
from .offset import offset
from .rounding import round_contour
from .threads import Thread, thread_blocks


@dataclass(frozen=True)
class Spindle:
    """`speed` is the S word: surface speed under constant surface speed, otherwise RPM."""

    constant_surface_speed: bool
    speed: float


@dataclass(frozen=True)
class Feed:
    """`rate` is the F word, in program units per revolution or per minute."""

    per_rev: bool
    rate: float


@dataclass(frozen=True)
class Finish:
    """One tool cutting one contour of part geometry under nose-radius compensation.

    Lengths are mm and x is the radius. The tool rapids through `approach`, then to the start
    of `path`, cuts it, and rapids through `retract` with compensation off, unless the machine leaves it
    on until the last pass: see _stays_on. Those two are for the centre of the nose. `nose` is the insert's radius and `bar` says that its tip points away from the axis: both
    are for a machine where FreeCAD applies the radius, see _tool_path.
    """

    tool: int
    side: str  # which side of the travel the tool is on: left, right, or on it for a path that is already the tool's
    spindle: Spindle
    feed: Feed
    path: Contour  # everything cut at feed, lead-in included
    retract: tuple[Point, ...]
    approach: tuple[Point, ...] = ()
    check: Point | None = None  # see _radius_check
    nose: float = 0.0
    bar: bool = False


@dataclass(frozen=True)
class Passes:
    """One tool following a path that is already its own: straight rapids and feeds, compensation off.

    This is how roughing and grooving reach the control. Each move is (rapid, where to); lengths
    are mm and x is the radius. The path must start with a rapid and bring its own retracts.

    A rapid that leads into a cut stops `feed_in` short of its end and the rest is fed, so a
    path whose rapids end on the stock arrives at feed. The path's first move is left alone:
    where the tool comes from is not known.
    """

    tool: int
    spindle: Spindle
    feed: Feed
    moves: tuple[tuple[bool, Point], ...]
    feed_in: float = 0.0
    check: Point | None = None  # see _radius_check


Operation = Finish | Thread | Passes

CHECK_RUN = 2.54  # mm: the fed move that ends at the radius check's stop


def _radius_check(check: Point, motion_block: _Motion, machine: Machine, feed_word: str) -> list[str]:
    """Blocks that bring a tool just loaded to a point clear of the part and stop there.

    The control puts the centre of the nose at `check` (G40), so the tip, which the readout
    shows, is off by the radius in its tool table. The point is chosen for a round reading when
    that radius is right.
    """
    x, z = 2 * check.x * machine.per_mm, check.z * machine.per_mm
    return [motion_block("G00", x, z + CHECK_RUN * machine.per_mm),
            motion_block("G01", x, z, compensation="G40", feed=feed_word), "M00"]


SIDES = ("left", "right", "on")  # of the travel, seen from above with the operator at the bottom


def side_code(side: str, machine: Machine) -> str:
    """G41, G42 or G40 for the tool's side, as the control sees the part. G40 where FreeCAD applies the radius."""
    if side == "on" or machine.nose_radius_by == FREECAD:
        return "G40"
    return "G41" if (side == "left") == machine.seen_from_above else "G42"


def _stays_on(cut: Operation, following: Operation | None, machine: Machine) -> bool:
    """Whether compensation is left on after a cut, because the next one is the same tool's on the same side."""
    return (not machine.g40_every_pass and machine.nose_radius_by != FREECAD
            and isinstance(cut, Finish) and isinstance(following, Finish)
            and (cut.tool, cut.side) == (following.tool, following.side))


def _tool_path(cut: Finish, path: Contour, machine: Machine) -> Finish:
    """The cut as the path of the point that G40 follows: the nose's centre, or the tip, with the nose beside `path`.

    The tip is the corner of the two lines that touch the nose, toward the chuck and, but for a bar, toward
    the axis. It is the same distance from the centre everywhere, so the path keeps its lines and arcs.
    """
    if cut.nose <= 0:
        raise ValueError("FreeCAD cannot apply a nose radius that the cut does not give")
    dx = dz = 0.0
    if machine.g40_follows == TOOL_TIP:
        dx, dz = cut.nose if cut.bar else -cut.nose, -cut.nose

    def moved(point: Point) -> Point:
        return Point(point.x + dx, point.z + dz)

    beside = absorb_short(offset(path, cut.nose, left=cut.side == "left"), machine.minimum_segment)
    return replace(
        cut, side="on", approach=tuple(map(moved, cut.approach)), retract=tuple(map(moved, cut.retract)),
        path=split_arcs(Contour([
            Line(moved(item.start), moved(item.end)) if isinstance(item, Line)
            else Arc(moved(item.start), moved(item.end), moved(item.centre), item.clockwise) for item in beside]),
            machine.maximum_arc_degrees))


def _comment(text: str) -> str:
    text = text.replace("(", "[").replace(")", "]")
    return "(" + "".join(c if " " <= c <= "~" else "?" for c in text).strip() + ")"


def _number(value: float, decimals: int) -> str:
    text = f"{value:.{decimals}f}"
    return text[1:] if text.startswith("-") and float(text) == 0 else text


class _Motion:
    """Writes motion blocks, leaving out what the control still knows, if the machine is set to.

    With repeat_axis_values off that is an X or Z that stays the same, the feed and the compensation.
    An arc always gives its X and Z. With repeat_commands off it is also the G00 or G01 of a block
    that says nothing about compensation.
    """

    def __init__(self, machine: Machine):
        self.machine = machine
        self.forget()

    def forget(self) -> None:
        """Say everything again: a tool change goes home, and a thread ends where the control likes."""
        self.compensation = self.feed = None
        self.forget_place()

    def forget_place(self) -> None:
        self.code = self.x = self.z = None

    def __call__(self, code: str, x: float, z: float, compensation: str = "", feed: str = "", words: str = "") -> str:
        """The block to X (a diameter) and Z, in program units; `words` follow the coordinates.

        Empty for a rapid to where the tool already is.
        """
        decimals = self.machine.decimals
        x_word, z_word = f"X{_number(x, decimals)}", f"Z{_number(z, decimals)}"
        shown_x, shown_z, shown_code = x_word, z_word, code
        if not self.machine.repeat_axis_values:
            known = compensation == self.compensation
            self.compensation = compensation or self.compensation
            compensation = "" if known else compensation
            feed, self.feed = "" if feed == self.feed else feed, feed or self.feed
            if (x_word, z_word) == (self.x, self.z):
                if code == "G00" and not compensation:
                    return ""
            elif code in ("G00", "G01"):
                shown_x, shown_z = "" if x_word == self.x else x_word, "" if z_word == self.z else z_word
        if not self.machine.repeat_commands and code in ("G00", "G01") and code == self.code and not compensation:
            shown_code = ""
        self.code, self.x, self.z = code, x_word, z_word
        return " ".join(part for part in (compensation, shown_code, shown_x, shown_z, words, feed) if part)


def _check(operation: Operation, machine: Machine) -> None:
    if not 1 <= operation.tool <= 99:
        raise ValueError(f"tool number must be 1 to 99, not {operation.tool}")
    if isinstance(operation, Thread):
        return
    if operation.spindle.speed <= 0:
        raise ValueError("spindle speed must be positive")
    if isinstance(operation, Passes):
        if not operation.moves or not operation.moves[0][0]:
            raise ValueError("a path must start with a rapid")
        if all(rapid for rapid, _ in operation.moves):
            raise ValueError("a path needs at least one feed move")
        if operation.feed_in < 0:
            raise ValueError("the fed part of an approach cannot be negative")
    else:
        if operation.side not in SIDES:
            raise ValueError(f"the tool's side must be one of {', '.join(SIDES)}, not {operation.side!r}")
        if not operation.retract:
            raise ValueError("a cut needs somewhere to retract to")
    low, high = machine.feed_limits(operation.feed.per_rev)
    if not low <= operation.feed.rate <= high:
        raise ValueError(
            f"feed {operation.feed.rate:g} is outside {low:g} to {high:g} {machine.units} per "
            f"{'rev' if operation.feed.per_rev else 'minute'}")


def _fed_in(moves: Sequence[tuple[bool, Point]], distance: float) -> list[tuple[bool, Point]]:
    """The moves with the last `distance` of each rapid that leads into a cut fed instead.

    A rapid no longer than that is fed whole. When the cut carries straight on from the rapid,
    the rapid just ends earlier and the cut starts there: no block is added.
    """
    if distance <= 0:
        return list(moves)
    # Without the feeds that go nowhere: once a rapid ends earlier, they would no longer be idle.
    moves = [move for index, move in enumerate(moves) if move[0] or index == 0 or move[1] != moves[index - 1][1]]
    out: list[tuple[bool, Point]] = []
    for index, (rapid, end) in enumerate(moves):
        if not (rapid and out and index + 1 < len(moves) and not moves[index + 1][0]):
            out.append((rapid, end))
            continue
        cut = moves[index + 1][1]
        start = out[-1][1]
        dx, dz = end.x - start.x, end.z - start.z
        length = math.hypot(dx, dz)
        if length <= distance:
            out.append((False, end))
            continue
        out.append((True, Point(end.x - dx / length * distance, end.z - dz / length * distance)))
        ex, ez = cut.x - end.x, cut.z - end.z
        straight_on = abs(dx * ez - dz * ex) <= 1e-9 * length * math.hypot(ex, ez) and dx * ex + dz * ez > 0
        if not straight_on:
            out.append((False, end))
    return out


def _thinned(start: tuple[float, float], run: list[tuple[float, float]],
             minimum: float) -> tuple[list[tuple[float, float]], int]:
    """A run of feed moves with no segment shorter than `minimum`, and how many vertices went.

    Points are rounded (diameter, Z) in program units. A vertex too close to the one before it
    is dropped, which moves the path by less than half the minimum; the end of the run is kept.
    A run shorter than the minimum from end to end is dropped whole. A move that goes nowhere
    is not counted.
    """
    def apart(a: tuple[float, float], b: tuple[float, float]) -> float:
        return math.hypot((a[0] - b[0]) / 2, a[1] - b[1])

    kept, dropped = [start], 0
    for index, point in enumerate(run):
        distance = apart(kept[-1], point)
        if distance == 0:
            continue
        if distance < minimum and index < len(run) - 1:
            dropped += 1
            continue
        kept.append(point)
    while len(kept) > 2 and apart(kept[-2], kept[-1]) < minimum:
        del kept[-2]
        dropped += 1
    if len(kept) == 2 and apart(kept[0], kept[1]) < minimum:
        return [], dropped + 1
    return kept[1:], dropped


def program(title: str, operations: Sequence[Operation], machine: Machine = SLX,
            notes: Sequence[str] = ()) -> str:
    """The .CAM text of a program: a title, header notes, then each operation in order."""
    if not operations:
        raise ValueError("a program needs at least one operation")
    for operation in operations:
        _check(operation, machine)
    decimals = machine.decimals
    motion_block = _Motion(machine)

    def rapid_to(point: Point, compensation: str = "") -> str:
        return motion_block("G00", 2 * point.x * machine.per_mm, point.z * machine.per_mm, compensation)

    clockwise, counter = ("G02", "G03") if machine.seen_from_above else ("G03", "G02")
    motion = {"line": "G01", "cw": clockwise, "ccw": counter}
    short = not machine.repeat_axis_values
    tool = spindle = None
    # The feed's unit is said once, so a short program starts with the one it needs first.
    per_rev = short and next((one.feed.per_rev for one in operations if not isinstance(one, Thread)), False)
    blocks = ["G99 G40" if per_rev else "G98 G40", machine.units_word]
    merged = 0
    left_on = False
    for operation, following in zip_longest(operations, operations[1:]):
        stays_on = _stays_on(operation, following, machine)
        left_on = left_on or stays_on
        loaded = operation.tool != tool
        if loaded or not short:
            motion_block.forget()
        if loaded:
            blocks.append(f"T{operation.tool} M06")
            tool, spindle = operation.tool, None  # the tool change stops the spindle
        if isinstance(operation, Thread):
            wanted = f"G97 S{round(operation.rpm)} M03"  # a thread is cut at a fixed RPM
            if wanted != spindle:
                blocks.append(wanted)
                spindle = wanted
            blocks.extend(rapid_to(point) for point in (*operation.way_in, operation.approach))
            blocks.extend(thread_blocks(operation, machine))
            motion_block.forget()
            out = [operation.retract, *operation.way_out]
            if short and machine.thread_cycle == "G138" and operation.retract == operation.approach:
                del out[0]  # the cycle ends there, and the control makes no event of it (round 3 D5)
            blocks.extend(rapid_to(point) for point in out)
            motion_block.forget()
            continue
        mode = "G96" if operation.spindle.constant_surface_speed else "G97"
        wanted = f"{mode} S{round(operation.spindle.speed)} M03"
        if wanted != spindle:
            blocks.append(wanted)
            spindle = wanted
        if operation.feed.per_rev != per_rev:
            per_rev = operation.feed.per_rev
            motion_block.feed = None
            blocks.append("G99" if per_rev else "G98")
        feed_word = f"F{operation.feed.rate:.{machine.feed_per_rev_decimals if per_rev else 1}f}"
        if loaded and operation.check is not None:
            blocks += _radius_check(operation.check, motion_block, machine, feed_word)
            motion_block.forget_place()
        if isinstance(operation, Passes):
            at, fed, index = None, False, 0
            moves = [(rapid, (round(2 * point.x * machine.per_mm, decimals) + 0.0,
                              round(point.z * machine.per_mm, decimals) + 0.0))
                     for rapid, point in _fed_in(operation.moves, operation.feed_in)]
            while index < len(moves):
                rapid, point = moves[index]
                if rapid:
                    if point != at:
                        blocks.append(motion_block("G00", *point))
                        at = point
                    index += 1
                    continue
                run = []
                while index < len(moves) and not moves[index][0]:
                    run.append(moves[index][1])
                    index += 1
                run, removed = _thinned(at, run, machine.minimum_segment * machine.per_mm)
                merged += removed
                for point in run:
                    blocks.append(motion_block("G01", *point) if fed else
                                  motion_block("G01", *point, compensation="G40", feed=feed_word))
                    at, fed = point, True
            continue
        path, removed = prepare(operation.path, machine.minimum_segment, machine.maximum_arc_degrees)
        merged += removed
        if machine.nose_radius_by == FREECAD and operation.side != "on":
            operation = _tool_path(operation, path, machine)
            path = operation.path
        rounded = round_contour(path, machine)
        blocks.extend(rapid_to(point) for point in operation.approach)
        blocks.append(motion_block("G00", *rounded.start))
        for index, move in enumerate(rounded.moves):
            words = [] if move.kind == "line" else [f"I{_number(move.i, decimals)}", f"K{_number(move.k, decimals)}"]
            blocks.append(motion_block(motion[move.kind], move.x, move.z, words=" ".join(words),
                                       feed=feed_word if index == 0 else "",
                                       compensation=side_code(operation.side, machine) if index == 0 else ""))
        blocks.append(rapid_to(operation.retract[0], compensation="" if stays_on else "G40"))
        blocks.extend(rapid_to(point) for point in operation.retract[1:])
    blocks = [block for block in blocks if block]
    blocks.append("M30")

    comments = [_comment(title)] + [_comment(note) for note in notes]
    if left_on:
        comments.append(_comment("NO G40 BETWEEN PASSES: AIR RUN THIS FILE FIRST"))
    if merged:
        comments.append(_comment(
            f"{merged} SEGMENTS SHORTER THAN "
            f"{_number(machine.minimum_segment * machine.per_mm, decimals)} MERGED"))
    if machine.block_numbers:
        start, step = machine.block_number_start, machine.block_number_step
        blocks = [f"N{start + n * step} {block}" for n, block in enumerate(blocks)]
    lines = [*comments, *blocks, "%"]
    text = machine.line_end.join(lines) + machine.line_end
    text.encode("ascii")  # the control reads plain ASCII
    return text
