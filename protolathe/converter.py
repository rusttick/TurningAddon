# SPDX-License-Identifier: LGPL-2.0-or-later
"""A model of the control's .CAM converter: which events a program becomes when it is opened.

Built from what the lathe showed in machine rounds 1 and 2. It lets desk tests check a
program the way the operator will see it, event by event.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

WORD = re.compile(r"([A-Z])([-+]?(?:\d+\.?\d*|\.\d+))")
COMMENT = re.compile(r"\(([^)]*)\)")
OFFSET = {40: "CENTER", 41: "LEFT", 42: "RIGHT"}
NOT_MODELLED = {83, 85, 92, 130, 137, 138}
COMMENT_CHARACTERS = 9


@dataclass(frozen=True)
class Event:
    number: int
    kind: str  # POSITION, TURN or ARC
    begin: tuple[float, float] | None  # X (diameter), Z; None for a POSITION
    end: tuple[float, float]
    radius: float | None  # ARC only
    direction: int | None  # ARC only: 1 clockwise, 2 counter-clockwise, seen from above
    offset: str  # CENTER, LEFT or RIGHT
    tool: int | None
    surface_speed: bool  # True: speed is a surface speed; False: RPM
    speed: float | None
    feed_per_rev: bool
    feed: float | None
    comment: str  # as the event's comment field shows it
    units: str  # inch or mm


@dataclass
class _Block:
    n: int
    motion: int | None
    words: dict[str, float]
    codes: list[int]
    text: str


def _blocks(program: str) -> list[_Block]:
    blocks = []
    for line in program.split("%")[0].splitlines():
        found = COMMENT.search(line)
        code = COMMENT.sub(" ", line).upper()
        words = [(letter, float(value)) for letter, value in WORD.findall(code)]
        if not words:
            continue  # a comment on its own is not shown anywhere
        codes = [int(value) for letter, value in words if letter == "G"]
        if NOT_MODELLED.intersection(codes):
            raise ValueError(f"cycle not modelled yet: {line.strip()}")
        blocks.append(_Block(
            n=next((int(value) for letter, value in words if letter == "N"), 0),
            motion=next((g for g in codes if g in (0, 1, 2, 3)), None),
            words={letter: value for letter, value in words if letter not in "GN"},
            codes=codes,
            text=found.group(1) if found else ""))
    return blocks


def events(program: str) -> list[Event]:
    """The events the control makes from a .CAM program.

    - G01 makes a TURN; G02 an ARC with direction 1, G03 with direction 2. An arc's radius is
      the length of (I, K), both measured from the arc's start (round 1).
    - A G00 followed by a feed makes no event: it is that event's begin point. Any other G00
      makes a POSITION (round 1).
    - G40, G41, G42 give tool offset CENTER, LEFT, RIGHT (round 2).
    - G96 S is a surface speed, G97 S an RPM; G99 F is per rev, G98 F per minute (round 2).
    - The comment field shows the block's N number (0 without one), then the block's comment,
      nine characters in all (round 2).
    """
    blocks = _blocks(program)
    moving = [i for i, block in enumerate(blocks) if block.motion is not None or
              any(letter in block.words for letter in "XZ")]
    out: list[Event] = []
    units, offset, motion = "inch", "CENTER", 0
    tool = speed = feed = None
    surface_speed = feed_per_rev = False
    x = z = None
    for index, block in enumerate(blocks):
        for g in block.codes:
            if g in (20, 21):
                units = "inch" if g == 20 else "mm"
            elif g in OFFSET:
                offset = OFFSET[g]
            elif g in (96, 97):
                surface_speed = g == 96
            elif g in (98, 99):
                feed_per_rev = g == 99
            elif g in (0, 1, 2, 3):
                motion = g
        if "T" in block.words:
            tool = int(block.words["T"])
        if "S" in block.words:
            speed = block.words["S"]
        if "F" in block.words:
            feed = block.words["F"]
        if "X" not in block.words and "Z" not in block.words:
            continue
        begin = None if x is None or z is None else (x, z)
        x, z = block.words.get("X", x), block.words.get("Z", z)
        if motion == 0:
            later = [blocks[i] for i in moving if i > index]
            if later and (later[0].motion if later[0].motion is not None else motion) != 0:
                continue
        common = {
            "number": len(out) + 1, "end": (x, z), "offset": offset, "tool": tool, "surface_speed": surface_speed,
            "speed": speed, "feed_per_rev": feed_per_rev, "feed": feed, "units": units,
            "comment": f"N{block.n} {block.text}"[:COMMENT_CHARACTERS] if block.text else f"N{block.n}"}
        if motion == 0:
            out.append(Event(kind="POSITION", begin=None, radius=None, direction=None, **common))
        elif motion == 1:
            out.append(Event(kind="TURN", begin=begin, radius=None, direction=None, **common))
        else:
            radius = math.hypot(block.words.get("I", 0.0), block.words.get("K", 0.0))
            out.append(Event(kind="ARC", begin=begin, radius=radius, direction=motion - 1, **common))
    return out


def arc_centre(event: Event) -> tuple[float, float]:
    """The centre (radius, Z) of an ARC event, as the control has to work it out.

    The event keeps its end points, radius and direction but not the centre (round 1), so the
    centre is the point at that radius from both ends, on the side the direction gives. The
    arc is taken as the short way round.
    """
    if event.kind != "ARC" or event.begin is None:
        raise ValueError("not an ARC event with a begin point")
    sx, sz, ex, ez = event.begin[0] / 2, event.begin[1], event.end[0] / 2, event.end[1]
    dx, dz = ex - sx, ez - sz
    half = math.hypot(dx, dz) / 2
    if event.radius < half:
        raise ValueError(f"event {event.number}: radius {event.radius:g} is shorter than half the chord")
    height = math.sqrt(event.radius ** 2 - half ** 2)
    side = 1 if event.direction == 1 else -1  # clockwise: the centre is right of the travel
    return ((sx + ex) / 2 + side * height * dz / (2 * half), (sz + ez) / 2 - side * height * dx / (2 * half))
