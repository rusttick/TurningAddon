# SPDX-License-Identifier: LGPL-2.0-or-later
"""Threads as the control's own THREAD event, written as one G137 block.

G137 is the standard thread: the control works out the depth from the pitch and plans its own
passes. The word layout is the one the lathe accepted in machine round 2 (program C4).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

from .contour import Point
from .machine import Machine


@dataclass(frozen=True)
class Thread:
    """A straight thread. Lengths are mm; `major` is a diameter, also for an internal thread."""

    tool: int
    rpm: float
    major: float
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


def g137(thread: Thread, machine: Machine) -> str:
    """The G137 block for a thread, in the machine's units."""
    if not 1 <= thread.passes <= 99:
        raise ValueError(f"a thread takes 1 to 99 passes, not {thread.passes}")
    if not 0 <= thread.spring_passes <= 99:
        raise ValueError(f"spring passes must be 0 to 99, not {thread.spring_passes}")
    if not 1 <= thread.starts <= 10:
        raise ValueError(f"a thread has 1 to 10 starts, not {thread.starts}")
    if thread.pitch <= 0 or thread.major <= 0 or thread.rpm <= 0:
        raise ValueError("thread pitch, major diameter and RPM must be positive")
    if thread.z_start == thread.z_end:
        raise ValueError("a thread needs a length")
    if not 0 <= thread.plunge_angle < 90:
        raise ValueError(f"plunge angle must be 0 to 90 degrees, not {thread.plunge_angle:g}")
    decimals, scale = machine.decimals, machine.per_mm

    def signed(value: float) -> str:
        text = f"{value * scale:+.{decimals}f}"
        return "+" + text[1:] if float(text) == 0 else text

    major = signed(thread.major)
    return (
        f"G137 XB{major}A ZB{signed(thread.z_start)}A XE{major}A ZE{signed(thread.z_end)}A "
        f"PI{thread.pitch * scale:.{decimals}f} NP{thread.passes:02d} SP{thread.spring_passes:02d} "
        f"A{thread.plunge_angle:.3f} SI{1 if thread.outside else 0} ST{thread.starts:02d} "
        f"S{round(thread.rpm):04d} T{thread.tool:02d}")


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


def end_overrun(depth: float, plunge_angle: float, machine: Machine) -> float:
    """How far past Z END the control may carry the deepest passes of a thread cut at a plunge angle."""
    return depth * math.tan(math.radians(plunge_angle)) if machine.thread_infeed_overruns else 0.0
