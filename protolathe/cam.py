# SPDX-License-Identifier: LGPL-2.0-or-later
"""Write .CAM files, the G-code the ProtoTRAK SLX converts into events when it opens them.

The block layout is the one the lathe accepted in machine round 2 (program C2).
"""

from __future__ import annotations

from dataclasses import dataclass

from .arcs import prepare
from .contour import Contour, Point
from .machine import SLX, Machine
from .rounding import round_contour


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
class FinishProgram:
    """One tool cutting one contour of part geometry under nose-radius compensation."""

    title: str
    tool: int
    compensation: str  # G41 or G42; G40 for a path that is already the tool's
    spindle: Spindle
    feed: Feed
    path: Contour  # everything cut at feed, lead-in included; mm, x is the radius
    retract: Point  # rapid here, compensation off, after the last cut
    notes: tuple[str, ...] = ()  # header comments, one line each


def _comment(text: str) -> str:
    text = text.replace("(", "[").replace(")", "]")
    return "(" + "".join(c if " " <= c <= "~" else "?" for c in text).strip() + ")"


def _number(value: float, decimals: int) -> str:
    text = f"{value:.{decimals}f}"
    return text[1:] if text.startswith("-") and float(text) == 0 else text


def finishing(program: FinishProgram, machine: Machine = SLX) -> str:
    """The .CAM text of a finishing program: rapid to the path's start, cut the path, retract."""
    if not 1 <= program.tool <= 99:
        raise ValueError(f"tool number must be 1 to 99, not {program.tool}")
    if program.compensation not in ("G40", "G41", "G42"):
        raise ValueError(f"compensation must be G40, G41 or G42, not {program.compensation!r}")
    if program.spindle.speed <= 0:
        raise ValueError("spindle speed must be positive")
    low, high = machine.feed_limits(program.feed.per_rev)
    if not low <= program.feed.rate <= high:
        raise ValueError(
            f"feed {program.feed.rate:g} is outside {low:g} to {high:g} {machine.units} per "
            f"{'rev' if program.feed.per_rev else 'minute'}")

    path, merged = prepare(program.path, machine.minimum_segment, machine.maximum_arc_degrees)
    rounded = round_contour(path, machine)
    decimals = machine.decimals

    def place(x: float, z: float) -> str:
        return f"X{_number(x, decimals)} Z{_number(z, decimals)}"

    def feed_word() -> str:
        places = decimals if program.feed.per_rev else 1
        return f"F{program.feed.rate:.{places}f}"

    comments = [_comment(program.title)] + [_comment(note) for note in program.notes]
    if merged:
        comments.append(_comment(
            f"{merged} SEGMENTS SHORTER THAN "
            f"{_number(machine.minimum_segment * machine.per_mm, decimals)} MERGED"))

    spindle = "G96" if program.spindle.constant_surface_speed else "G97"
    blocks = ["G98 G40", machine.units_word, f"T{program.tool} M06",
              f"{spindle} S{round(program.spindle.speed)} M03"]
    if program.feed.per_rev:
        blocks.append("G99")
    blocks.append("G00 " + place(*rounded.start))
    clockwise, counter = ("G02", "G03") if machine.g02_is_clockwise else ("G03", "G02")
    motion = {"line": "G01", "cw": clockwise, "ccw": counter}
    for index, move in enumerate(rounded.moves):
        block = f"{motion[move.kind]} {place(move.x, move.z)}"
        if move.kind != "line":
            block += f" I{_number(move.i, decimals)} K{_number(move.k, decimals)}"
        if index == 0:
            block = f"{program.compensation} {block} {feed_word()}"
        blocks.append(block)
    blocks.append("G40 G00 " + place(2 * program.retract.x * machine.per_mm, program.retract.z * machine.per_mm))
    blocks.append("M30")

    step = machine.block_number_step
    lines = comments + [f"N{(n + 1) * step} {block}" for n, block in enumerate(blocks)] + ["%"]
    text = machine.line_end.join(lines) + machine.line_end
    text.encode("ascii")  # the control reads plain ASCII
    return text
