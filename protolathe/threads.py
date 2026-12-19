"""Threads as the control's own THREAD event, and where a thread on a diameter begins and ends.

A thread reaches the control with both its diameters: G138, the custom thread, takes the major
and the minor diameter, so the depth is the program's and not the control's. G92 gives one X
for each pass instead. G137, the standard thread, lets the control work the depth out from the
pitch and is not written. The word layout is the manual's (12.12), in the form the lathe
accepted for G137 in machine round 2 (program C4).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable
from dataclasses import dataclass

from .contour import Arc, Contour, ContourError, Point, Segment
from .machine import Machine
from .thread_limits import TO_MINOR

ON = 1e-4  # mm: a surface within this of the thread's is the thread's
THREAD_HEIGHT = 0.61343  # pitches: the depth of a 60 degree external thread, 17/24 of the sharp V
SHARP_V = math.sqrt(3) / 2  # pitches: the height of the 60 degree triangle on one pitch
G92_PLUNGE_ANGLE = 29.5  # degrees: what the control gives a G92 thread, with one spring pass and one start


def basic_minor(major: float, pitch: float) -> float:
    """The minor diameter of a 60 degree external thread of that major diameter and pitch."""
    return major - 2 * THREAD_HEIGHT * pitch


def basic_major(minor: float, pitch: float) -> float:
    """The major diameter of a 60 degree internal thread in a bore of that diameter."""
    return minor + TO_MINOR * pitch


def bluntest_tip(pitch_diameter: float, pitch: float, major: float) -> float:
    """The largest tip radius that leaves an internal thread's root clear of a bolt of that major diameter.

    A round tip meets the straight flanks 1.5 radii from the sharp point. They must be straight as
    far as the bolt's major diameter: a blunter tip leaves material where the corners of the
    bolt's crest go.
    """
    return (pitch_diameter + SHARP_V * pitch - major) / 3


def cut_diameter(pitch_diameter: float, pitch: float, tip_radius: float, internal: bool = False) -> float:
    """The diameter a 60 degree insert's tip must reach for the thread to measure that pitch diameter.

    At the pitch diameter the groove is half a pitch wide. A sharp insert gets there half a
    sharp V below it; a tip of some radius sits that radius short of the sharp point. For an
    internal thread the tip cuts outward, to a major diameter.
    """
    reach = SHARP_V * pitch - 2 * tip_radius
    return pitch_diameter + reach if internal else pitch_diameter - reach


@dataclass(frozen=True)
class Thread:
    """A straight thread. Lengths are mm; `major` and `minor` are diameters, the tip's first and last."""

    tool: int
    rpm: float
    major: float
    minor: float
    z_start: float  # where the stroke begins, run-in included
    z_end: float
    pitch: float
    passes: int
    approach: Point  # rapid here before the thread; x is the radius
    retract: Point  # and here after it
    spring_passes: int = 0
    plunge_angle: float = 29.5
    starts: int = 1
    outside: bool = True
    way_in: tuple[Point, ...] = ()  # rapids before `approach`, for a tool that has to enter a bore
    way_out: tuple[Point, ...] = ()  # and after `retract`


def _check(thread: Thread) -> None:
    if not 1 <= thread.passes <= 99:
        raise ValueError(f"a thread takes 1 to 99 passes, not {thread.passes}")
    if not 0 <= thread.spring_passes <= 99:
        raise ValueError(f"spring passes must be 0 to 99, not {thread.spring_passes}")
    if not 1 <= thread.starts <= 10:
        raise ValueError(f"a thread has 1 to 10 starts, not {thread.starts}")
    if thread.pitch <= 0 or thread.major <= 0 or thread.rpm <= 0:
        raise ValueError("thread pitch, major diameter and RPM must be positive")
    if not 0 < thread.minor < thread.major:
        raise ValueError(f"a thread's minor diameter, {thread.minor:g}, must lie under its major, {thread.major:g}")
    if thread.z_start == thread.z_end:
        raise ValueError("a thread needs a length")
    if not 0 <= thread.plunge_angle < 90:
        raise ValueError(f"plunge angle must be 0 to 90 degrees, not {thread.plunge_angle:g}")


def _signed(value: float, machine: Machine) -> str:
    text = f"{value * machine.per_mm:+.{machine.decimals}f}"
    return "+" + text[1:] if float(text) == 0 else text


def g138(thread: Thread, machine: Machine) -> str:
    """The G138 block for a thread, in the machine's units."""
    _check(thread)
    major = _signed(thread.major, machine)
    return (
        f"G138 XB{major}A ZB{_signed(thread.z_start, machine)}A XM{_signed(thread.minor, machine)}A "
        f"XE{major}A ZE{_signed(thread.z_end, machine)}A "
        f"PI{thread.pitch * machine.per_mm:.{machine.decimals}f} NP{thread.passes:02d} "
        f"SP{thread.spring_passes:02d} A{thread.plunge_angle:.3f} SI{1 if thread.outside else 0} "
        f"ST{thread.starts:02d} S{round(thread.rpm):04d} T{thread.tool:02d}")


def g92(thread: Thread, machine: Machine) -> list[str]:
    """The blocks of a G92 thread: a rapid to its begin point, then one X for each pass.

    The passes remove equal volumes, as the control's own would. G92 carries no plunge angle,
    spring passes or starts; the control gives it 29.5 degrees, one and one, and a thread that
    asks for anything else is refused.
    """
    _check(thread)
    if not thread.outside:
        raise ValueError("G92 does not say which side a thread is on: an inside thread needs G138")
    if (thread.plunge_angle, thread.spring_passes, thread.starts) != (G92_PLUNGE_ANGLE, 1, 1):
        raise ValueError(
            "G92 cuts a thread at a 29.5 degree plunge angle with one spring pass and one start: it cannot "
            f"carry {thread.plunge_angle:g} degrees, {thread.spring_passes} and {thread.starts}")
    decimals, scale = machine.decimals, machine.per_mm
    surface, bottom = thread.major, thread.minor
    cuts = [surface + (bottom - surface) * math.sqrt(done / thread.passes) for done in range(1, thread.passes + 1)]
    words = [f"X{cut * scale:.{decimals}f}" for cut in cuts]
    begin = f"G00 X{surface * scale:.{decimals}f} Z{thread.z_start * scale:.{decimals}f}"
    first = f"G92 {words[0]} Z{thread.z_end * scale:.{decimals}f} R{0:.{decimals}f} F{thread.pitch * scale:.{decimals}f}"
    return [begin, first, *words[1:]]


def thread_blocks(thread: Thread, machine: Machine) -> list[str]:
    """The thread in the cycle the machine takes."""
    return g92(thread, machine) if machine.thread_cycle == "G92" else [g138(thread, machine)]


def flank_reach(outline: Iterable[tuple[float, float, float, float]], depth: float) -> float:
    """How far a threading insert at full depth cuts toward the chuck, measured from its reference point.

    `outline` is the insert's edges as (x0, z0, x1, z1) with the reference point at the origin, x
    up the insert and z along the spindle axis. Only what lies within `depth` of the tip is in
    the material.
    """
    reach = 0.0
    for x0, z0, x1, z1 in outline:
        if x0 > x1:
            x0, z0, x1, z1 = x1, z1, x0, z0
        if x0 > depth:
            continue
        if x1 > depth:  # the edge leaves the material: take it up to the surface
            z1 = z0 + (z1 - z0) * (depth - x0) / (x1 - x0)
        reach = max(reach, -z0, -z1)
    return reach


def tooth_height(outline: Iterable[tuple[float, float, float, float]], tip: float = 0.0) -> float | None:
    """How tall a threading insert's tooth is: from its reference point up to the lowest shoulder beside it.

    `outline` is as `flank_reach` takes it. A shoulder is an edge along the spindle axis above the tip's own
    radius; a plain tooth's is its top. None for an outline with none. A thread deeper than that has its crests
    cut by the shoulders.
    """
    found = [x0 for x0, z0, x1, z1 in outline if abs(x1 - x0) <= ON and abs(z1 - z0) > ON and x0 > tip + ON]
    return min(found, default=None)


def end_overrun(depth: float, plunge_angle: float, machine: Machine) -> float:
    """How far past Z END the control may carry the deepest passes of a thread cut at a plunge angle."""
    return depth * math.tan(math.radians(plunge_angle)) if machine.thread_infeed_overruns else 0.0


@dataclass(frozen=True)
class ThreadedLength:
    """A plain diameter to be threaded and what the part does around it. Z in mm, radii in mm.

    The diameter runs from `front` to `back`. `entry` is where the insert first meets material
    on its way in: the front of the lead-in chamfer, or of a pilot no smaller than the root.
    `relief` is where the surface behind goes under the thread's root and where it comes back
    up to it, or the part ends. `wall` is where the surface then rises above the thread's,
    behind the relief or with none, and `wall_top` the largest radius from there on.
    """

    front: float
    back: float
    entry: float
    relief: tuple[float, float] | None = None
    wall: float | None = None
    wall_top: float | None = None


def _pieces(segment: Segment, radii: Iterable[float]) -> list[tuple[Point, Point, float]]:
    """The segment cut where it passes each radius: every piece's start, end and a radius inside it."""
    whole = segment.sweep if isinstance(segment, Arc) else segment.length
    cuts = sorted(segment.travel(point) for radius in radii for point in segment.at_radius(radius))
    return [(segment.point_at(a), segment.point_at(b), segment.point_at((a + b) / 2).x)
            for a, b in itertools.pairwise([0.0, *cuts, whole])]


def _top(segment: Segment) -> float:
    """The largest radius the segment reaches."""
    top = max(segment.start.x, segment.end.x)
    if isinstance(segment, Arc):
        outermost = Point(segment.centre.x + segment.radius, segment.centre.z)
        if segment.travel(outermost) < segment.sweep:
            top = outermost.x
    return top


def threaded_length(outside: Contour, radius: float, front: float, back: float, root: float) -> ThreadedLength:
    """The plain diameter of the outside contour that holds a cylinder face, and what lies behind it.

    The face has the given radius and runs from Z `front` to Z `back`; `root` is the radius of
    the thread's root. Behind the face the surface may drop into a relief, deeper than the
    root, or stand up as a wall. A step that is neither ends the search: the thread has no
    relief.
    """
    index = next((
        i for i, segment in enumerate(outside)
        if not isinstance(segment, Arc) and segment.start.z > segment.end.z
        and abs(segment.start.x - radius) <= ON and abs(segment.end.x - radius) <= ON
        and segment.start.z >= front - ON and segment.end.z <= back + ON), None)
    if index is None:
        raise ContourError("the face is not a plain diameter of the part's outside contour")
    line, behind = outside[index], outside.segments[index + 1:]
    in_front = [piece for segment in outside.segments[:index] for piece in _pieces(segment, (root, radius))]
    entry = line.start.z
    for start, end, x in reversed(in_front):
        if not root <= x <= radius + ON:
            break
        entry = max(entry, start.z, end.z)
    found = {"front": line.start.z, "back": line.end.z, "entry": entry}
    entered = left = None
    for position, segment in enumerate(behind):
        for start, end, x in _pieces(segment, (root, radius)):
            if x > radius + ON:
                top = max(_top(later) for later in behind[position:])
                relief = None if entered is None else (entered, left)
                return ThreadedLength(**found, relief=relief, wall=start.z, wall_top=top)
            if entered is None:
                if x < root:
                    entered = start.z
                elif end.x >= start.x:  # a land between the surface and the root: no relief
                    return ThreadedLength(**found)
            elif left is None and x >= root:
                left = start.z
    if entered is None:
        return ThreadedLength(**found)
    return ThreadedLength(**found, relief=(entered, outside.end.z if left is None else left))


def stroke(length: ThreadedLength, run_in: float, room: float = 0.0) -> tuple[float, float]:
    """Z BEGIN and Z END of the thread on a threaded length.

    The stroke begins `run_in` before the insert meets material. It ends in the middle of a
    relief, or `run_in` into one wider than twice that: a reduced shank. With no relief it ends
    where the plain diameter ends. Either way it stays `room` short of a wall.
    """
    begin = length.entry + run_in
    if length.relief is not None:
        entry, far = length.relief
        end = entry - min(run_in, (entry - far) / 2)
    else:
        end = length.back
    return begin, end if length.wall is None else max(end, length.wall + room)


def standing(contour: Contour, radius: float, back: float, front: float) -> tuple[float, float] | None:
    """Where a contour stands above a radius between two depths.

    The Z nearest the front where the contour is farther from the axis than `radius`, and the largest radius it
    has between the two depths. None where it stays at the radius or under it.
    """
    found = None
    for segment in contour:
        for start, end, x in _pieces(segment, (radius + ON,)):
            if x <= radius + ON:
                continue
            low, high = sorted((start.z, end.z))
            if isinstance(segment, Arc):  # an arc may bulge along the axis between its ends
                swept = [segment.point_at(segment.travel(start) + (segment.travel(end) - segment.travel(start)) * i / 8).z
                         for i in range(9)]
                low, high = min(low, *swept), max(high, *swept)
            if high < back - ON or low > front + ON:
                continue
            top = max(start.x, end.x, x)
            at = min(high, front)
            found = (at, top) if found is None else (max(found[0], at), max(found[1], top))
    return found


@dataclass(frozen=True)
class Section:
    """One step of a long thread: the bar is turned down from `front` to `back`, then the thread is cut from its
    start to `thread_end`. The last section's is None: there the thread is cut to its own end."""

    front: float
    back: float
    thread_end: float | None = None


def sections(front: float, back: float, length: float, clearance: float, least: float = 0.0) -> list[Section]:
    """A blank from Z `front` to Z `back` in sections of that length, so that the bar still standing behind each
    holds the part while it is turned and threaded.

    A rest shorter than a quarter of a section goes to the last one. After every section but the last the thread
    is cut to `clearance` short of the section's back, where the bar stands. A section must add at least `least`
    of thread.
    """
    if length <= 0:
        raise ValueError("a section needs a length")
    if clearance < 0 or least < 0:
        raise ValueError("a clearance cannot be negative")
    total = front - back
    if total <= 0:
        raise ValueError("the blank has no length")
    count = int(total / length + 1e-9)
    if total - count * length >= length / 4 or count == 0:
        count += 1
    if count > 1 and length - clearance < least:
        raise ValueError(
            f"a section of {length:g} adds no thread: the insert stops {clearance:g} short of the bar that still "
            f"stands, and a cut is worth {least:g} at least")
    ends = [front - index * length for index in range(1, count)]
    return [Section(start, end, None if end == back else end + clearance)
            for start, end in itertools.pairwise([front, *ends, back])]
