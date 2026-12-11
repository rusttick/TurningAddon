# SPDX-License-Identifier: LGPL-2.0-or-later
"""Write .CAM files, the G-code the ProtoTRAK SLX converts into events when it opens them.

A program is a list of operations, each with its own tool. The block layout is the one the
lathe accepted in machine round 2 (programs C2 and C4).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .arcs import prepare
from .contour import Contour, Point
from .machine import SLX, Machine
from .rounding import round_contour
from .threads import Thread, g137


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
    of `path`, cuts it, and rapids through `retract` with compensation off.
    """

    tool: int
    compensation: str  # G41 or G42; G40 for a path that is already the tool's
    spindle: Spindle
    feed: Feed
    path: Contour  # everything cut at feed, lead-in included
    retract: tuple[Point, ...]
    approach: tuple[Point, ...] = ()


Operation = Finish | Thread


def _comment(text: str) -> str:
    text = text.replace("(", "[").replace(")", "]")
    return "(" + "".join(c if " " <= c <= "~" else "?" for c in text).strip() + ")"


def _number(value: float, decimals: int) -> str:
    text = f"{value:.{decimals}f}"
    return text[1:] if text.startswith("-") and float(text) == 0 else text


def _check(operation: Operation, machine: Machine) -> None:
    if not 1 <= operation.tool <= 99:
        raise ValueError(f"tool number must be 1 to 99, not {operation.tool}")
    if isinstance(operation, Thread):
        return
    if operation.compensation not in ("G40", "G41", "G42"):
        raise ValueError(f"compensation must be G40, G41 or G42, not {operation.compensation!r}")
    if operation.spindle.speed <= 0:
        raise ValueError("spindle speed must be positive")
    if not operation.retract:
        raise ValueError("a cut needs somewhere to retract to")
    low, high = machine.feed_limits(operation.feed.per_rev)
    if not low <= operation.feed.rate <= high:
        raise ValueError(
            f"feed {operation.feed.rate:g} is outside {low:g} to {high:g} {machine.units} per "
            f"{'rev' if operation.feed.per_rev else 'minute'}")


def program(title: str, operations: Sequence[Operation], machine: Machine = SLX,
            notes: Sequence[str] = ()) -> str:
    """The .CAM text of a program: a title, header notes, then each operation in order."""
    if not operations:
        raise ValueError("a program needs at least one operation")
    for operation in operations:
        _check(operation, machine)
    decimals = machine.decimals

    def place(point: Point) -> str:
        return f"X{_number(2 * point.x * machine.per_mm, decimals)} Z{_number(point.z * machine.per_mm, decimals)}"

    clockwise, counter = ("G02", "G03") if machine.g02_is_clockwise else ("G03", "G02")
    motion = {"line": "G01", "cw": clockwise, "ccw": counter}
    blocks = ["G98 G40", machine.units_word]
    tool = spindle = None
    per_rev = False
    merged = 0
    for operation in operations:
        if operation.tool != tool:
            blocks.append(f"T{operation.tool} M06")
            tool, spindle = operation.tool, None  # the tool change stops the spindle
        if isinstance(operation, Thread):
            wanted = f"G97 S{round(operation.rpm)} M03"  # a thread is cut at a fixed RPM
            if wanted != spindle:
                blocks.append(wanted)
                spindle = wanted
            blocks.append("G00 " + place(operation.approach))
            blocks.append(g137(operation, machine))
            blocks.append("G00 " + place(operation.retract))
            continue
        mode = "G96" if operation.spindle.constant_surface_speed else "G97"
        wanted = f"{mode} S{round(operation.spindle.speed)} M03"
        if wanted != spindle:
            blocks.append(wanted)
            spindle = wanted
        if operation.feed.per_rev != per_rev:
            per_rev = operation.feed.per_rev
            blocks.append("G99" if per_rev else "G98")
        path, removed = prepare(operation.path, machine.minimum_segment, machine.maximum_arc_degrees)
        merged += removed
        rounded = round_contour(path, machine)
        blocks.extend("G00 " + place(point) for point in operation.approach)
        blocks.append(f"G00 X{_number(rounded.start[0], decimals)} Z{_number(rounded.start[1], decimals)}")
        for index, move in enumerate(rounded.moves):
            block = f"{motion[move.kind]} X{_number(move.x, decimals)} Z{_number(move.z, decimals)}"
            if move.kind != "line":
                block += f" I{_number(move.i, decimals)} K{_number(move.k, decimals)}"
            if index == 0:
                places = machine.feed_per_rev_decimals if operation.feed.per_rev else 1
                block = f"{operation.compensation} {block} F{operation.feed.rate:.{places}f}"
            blocks.append(block)
        blocks.append("G40 G00 " + place(operation.retract[0]))
        blocks.extend("G00 " + place(point) for point in operation.retract[1:])
    blocks.append("M30")

    comments = [_comment(title)] + [_comment(note) for note in notes]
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
