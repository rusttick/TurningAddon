# SPDX-License-Identifier: LGPL-2.0-or-later
"""Limits of size of 60 degree screw threads, worked out from their standards.

Unified inch threads follow the formulas of ASME B1.1. ISO metric threads follow ISO 965-1 on
the basic profile of ISO 68-1; its tolerances are published as tables of preferred numbers, and
the grade 6 tables are held here with the rules that give the other grades. Nothing is looked
up in a list of finished threads, so every diameter and pitch of a standard has its limits.

A special thread, of a diameter or pitch its standard does not list, has limits too. Unified
calls it UNS and gives it the same formulas on an engagement of nine pitches. ISO 965 gives the
formulas its tables were made from, and a cell the tables lack is worked out from those.

All lengths are mm. A thread is named by its standard ("Imperial" or "Metric"), its nominal
size, by name or as a diameter, and its pitch.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

MM_PER_INCH = 25.4
STANDARDS = ("Metric", "Imperial")

# The basic profile, in pitches: from the major diameter down to the pitch and minor diameters.
TO_PITCH_DIAMETER = 0.64951905
TO_MINOR = 1.08253175
TO_BORE = 0.98  # down to a bore as usually made: the middle of class 2B's or 6H's minor diameter, not its least
ROOT_BELOW_PITCH_LINE = 0.61602540  # with the smallest root radius an external thread may have, 0.125 P


@dataclass(frozen=True)
class Limits:
    """Smallest and largest of each diameter, mm. An internal thread's major diameter has no upper limit."""

    major: tuple[float, float | None]
    pitch_diameter: tuple[float, float]
    minor: tuple[float, float]


@dataclass(frozen=True)
class Size:
    name: str
    diameter: float  # nominal, mm


class NoSuchThread(ValueError):
    """The standard has no such thread: its tables do not cover that pitch on that diameter, or that class."""


# ----------------------------------------------------------------------------- Unified (ASME B1.1)

UNIFIED_CLASSES = {False: ("1A", "2A", "3A"), True: ("1B", "2B", "3B")}
UNIFIED_TPI = (80, 72, 64, 56, 48, 44, 40, 36, 32, 28, 27, 24, 20, 18, 16, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4.5, 4)
NUMBER_SIZES = (0, 1, 2, 3, 4, 5, 6, 8, 10, 12)


def _unified_sizes() -> tuple[Size, ...]:
    sizes = [Size(f"#{number}", round((0.060 + 0.013 * number) * MM_PER_INCH, 6)) for number in NUMBER_SIZES]
    for sixteenths in range(4, 6 * 16 + 1):
        whole, part = divmod(Fraction(sixteenths, 16), 1)
        name = "-".join(str(piece) for piece in (whole, part) if piece)
        sizes.append(Size(name, round(sixteenths / 16 * MM_PER_INCH, 6)))
    return tuple(sizes)


UNIFIED_SIZES = _unified_sizes()


def _series(text: str) -> dict[str, float]:
    return {size: float(tpi) for size, tpi in (pair.split(":") for pair in text.split())}


UNC = _series(
    "#1:64 #2:56 #3:48 #4:40 #5:40 #6:32 #8:32 #10:24 #12:24 1/4:20 5/16:18 3/8:16 7/16:14 1/2:13 9/16:12 "
    "5/8:11 3/4:10 7/8:9 1:8 1-1/8:7 1-1/4:7 1-3/8:6 1-1/2:6 1-3/4:5 2:4.5 2-1/4:4.5 2-1/2:4 2-3/4:4 3:4 "
    "3-1/4:4 3-1/2:4 3-3/4:4 4:4")
UNF = _series(
    "#0:80 #1:72 #2:64 #3:56 #4:48 #5:44 #6:40 #8:36 #10:32 #12:28 1/4:28 5/16:24 3/8:24 7/16:20 1/2:20 "
    "9/16:18 5/8:18 3/4:16 7/8:14 1:12 1-1/8:12 1-1/4:12 1-3/8:12 1-1/2:12")
UNEF = _series(
    "#12:32 1/4:32 5/16:32 3/8:32 7/16:28 1/2:28 9/16:24 5/8:24 11/16:24 3/4:20 13/16:20 7/8:20 15/16:20 "
    "1:20 1-1/16:18 1-1/8:18 1-3/16:18 1-1/4:18 1-5/16:18 1-3/8:18 1-7/16:18 1-1/2:18 1-9/16:18 1-5/8:18 "
    "1-11/16:18")
# The constant-pitch series: threads per inch, and the diameters in inches each runs between.
CONSTANT_PITCH = {4: (2.5, 6), 6: (1.375, 6), 8: (1, 6), 12: (0.5, 6), 16: (0.375, 6), 20: (0.25, 3),
                  28: (0.25, 1.5), 32: (0.138, 1)}


def unified_series(size: Size, tpi: float) -> str:
    """UNC, UNF, UNEF, UN for a constant-pitch series, or UNS for a thread of no standard series."""
    if size not in UNIFIED_SIZES:
        return "UNS"
    for name, series in (("UNC", UNC), ("UNF", UNF), ("UNEF", UNEF)):
        if series.get(size.name) == tpi:
            return name
    low, high = CONSTANT_PITCH.get(tpi, (1, 0))
    return "UN" if low - 1e-9 <= size.diameter / MM_PER_INCH <= high + 1e-9 else "UNS"


def _inch(value: float, places: int = 4) -> float:
    """An inch value rounded as the standard's tables print it."""
    scale = 10 ** places
    return math.floor(value * scale + 0.5 + 1e-7) / scale


def _unified(size: Size, tpi: float, fit: str) -> Limits:
    diameter, pitch = round(size.diameter / MM_PER_INCH, 6), 1 / tpi
    series = unified_series(size, tpi)
    # Tolerances rest on an engagement of one diameter for the coarse, fine and 4, 6 and 8 thread
    # series, and of nine pitches for the others. Allowance and tolerances are rounded to four
    # places before the limits are made from them: that reproduces the printed tables to within
    # their last digit.
    engaged = diameter if series in ("UNC", "UNF") or (series == "UN" and tpi in (4, 6, 8)) else 9 * pitch
    tolerance_2a = 0.0015 * diameter ** (1 / 3) + 0.0015 * math.sqrt(engaged) + 0.015 * pitch ** (2 / 3)
    basic_pitch_diameter = _inch(diameter - TO_PITCH_DIAMETER * pitch)
    if fit in UNIFIED_CLASSES[False]:
        allowance = _inch(0.3 * tolerance_2a) if fit != "3A" else 0.0
        on_pitch = _inch(tolerance_2a * {"1A": 1.5, "2A": 1.0, "3A": 0.75}[fit])
        on_major = _inch((0.09 if fit == "1A" else 0.06) * pitch ** (2 / 3))
        major = diameter - allowance
        pitch_diameter = basic_pitch_diameter - allowance
        inches = ((major - on_major, major), (pitch_diameter - on_pitch, pitch_diameter),
                  (_inch(pitch_diameter - on_pitch - ROOT_BELOW_PITCH_LINE * pitch), _inch(major - TO_MINOR * pitch)))
    elif fit in UNIFIED_CLASSES[True]:
        on_pitch = _inch(tolerance_2a * {"1B": 1.95, "2B": 1.3, "3B": 0.975}[fit])
        small = 0.05 * pitch ** (2 / 3) + 0.03 * pitch / diameter - 0.002
        if fit == "3B":
            on_minor = min(max(small, 0.23 * pitch - 1.5 * pitch ** 2 if tpi >= 13 else 0.12 * pitch), 0.394 * pitch)
        elif diameter < 0.25:
            on_minor = min(max(small, 0.25 * pitch - 0.4 * pitch ** 2), 0.394 * pitch)
        else:
            on_minor = 0.25 * pitch - 0.4 * pitch ** 2 if tpi >= 4 else 0.15 * pitch
        # The standard's tables give an internal minor diameter to three places from 1/4 inch up,
        # but the largest of class 3B to four.
        places = 3 if diameter >= 0.25 else 4
        minor = diameter - TO_MINOR * pitch
        inches = ((diameter, None), (basic_pitch_diameter, basic_pitch_diameter + on_pitch),
                  (_inch(minor, places), _inch(minor + on_minor, 4 if fit == "3B" else places)))
    else:
        raise NoSuchThread(f"{fit} is not a class of Unified thread")
    return Limits(*(tuple(None if value is None else round(round(value, 4) * MM_PER_INCH, 6) for value in pair)
                    for pair in inches))


# ----------------------------------------------------------------------------- ISO metric (ISO 965-1)

METRIC_CLASSES = {False: ("4h", "4g6g", "6h", "6g", "8g"), True: ("5H", "6H", "7H", "6G")}
_R40 = (1.00, 1.06, 1.12, 1.18, 1.25, 1.32, 1.40, 1.50, 1.60, 1.70, 1.80, 1.90, 2.00, 2.12, 2.24, 2.36, 2.50, 2.65,
        2.80, 3.00, 3.15, 3.35, 3.55, 3.75, 4.00, 4.25, 4.50, 4.75, 5.00, 5.30, 5.60, 6.00, 6.30, 6.70, 7.10, 7.50,
        8.00, 8.50, 9.00, 9.50)
# The preferred numbers as the tables print them in whole microns.
_PRINTED = {47.5: 48, 42.5: 42, 37.5: 38, 35.5: 36, 33.5: 34, 31.5: 32, 26.5: 26, 23.6: 24, 22.4: 22, 21.2: 21}
_PREFERRED = tuple(_PRINTED.get(round(mantissa * 10 ** power, 6), round(mantissa * 10 ** power))
                   for power in (1, 2, 3) for mantissa in _R40)


def _grade(tolerance: int, steps: int) -> int:
    """A tolerance of another grade: grades lie four preferred numbers apart."""
    return _PREFERRED[_PREFERRED.index(tolerance) + steps]


METRIC_PITCHES = (0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.6, 0.7, 0.75, 0.8, 1, 1.25, 1.5, 1.75, 2, 2.5, 3, 3.5, 4,
                  4.5, 5, 5.5, 6, 8)
# Microns, by pitch: the g deviation, the grade 6 tolerance of an external major diameter, and of
# an internal minor diameter.
_G = dict(zip(METRIC_PITCHES, (17, 18, 18, 19, 19, 20, 20, 21, 22, 22, 24, 26, 28, 32, 34, 38, 42, 48, 53, 60, 63,
                               71, 75, 80, 100), strict=True))
_MAJOR_6 = dict(zip(METRIC_PITCHES, (56, 67, 75, 85, 95, 100, 106, 125, 140, 140, 150, 180, 212, 236, 265, 280, 335,
                                     375, 425, 475, 500, 530, 560, 600, 750), strict=True))
_MINOR_6 = dict(zip(METRIC_PITCHES[3:], (100, 112, 125, 140, 160, 180, 190, 200, 236, 265, 300, 335, 375, 450, 500,
                                         560, 600, 670, 710, 750, 800, 1000), strict=True))
# Microns: the grade 6 tolerance of an external pitch diameter, by the diameter range it ends and by pitch.
_PITCH_6 = {
    1.4: {0.2: 48, 0.25: 53, 0.3: 56},
    2.8: {0.2: 50, 0.25: 56, 0.35: 63, 0.4: 67, 0.45: 71},
    5.6: {0.35: 67, 0.5: 75, 0.6: 85, 0.7: 90, 0.75: 90, 0.8: 95},
    11.2: {0.5: 85, 0.75: 100, 1: 112, 1.25: 118, 1.5: 132},
    22.4: {0.5: 90, 0.75: 106, 1: 118, 1.25: 132, 1.5: 140, 1.75: 150, 2: 160, 2.5: 170},
    45: {0.75: 112, 1: 125, 1.5: 150, 2: 170, 3: 200, 3.5: 212, 4: 224, 4.5: 236},
    90: {1.5: 160, 2: 180, 3: 212, 4: 236, 5: 250, 5.5: 265, 6: 280},
    180: {2: 190, 3: 224, 4: 250, 6: 300, 8: 335},
    355: {3: 250, 4: 280, 6: 315, 8: 355},
}
_COARSE = {1: 0.25, 1.1: 0.25, 1.2: 0.25, 1.4: 0.3, 1.6: 0.35, 1.8: 0.35, 2: 0.4, 2.2: 0.45, 2.5: 0.45, 3: 0.5,
           3.5: 0.6, 4: 0.7, 4.5: 0.75, 5: 0.8, 6: 1, 7: 1, 8: 1.25, 9: 1.25, 10: 1.5, 11: 1.5, 12: 1.75, 14: 2,
           16: 2, 18: 2.5, 20: 2.5, 22: 2.5, 24: 3, 27: 3, 30: 3.5, 33: 3.5, 36: 4, 39: 4, 42: 4.5, 45: 4.5, 48: 5,
           52: 5, 56: 5.5, 60: 5.5, 64: 6, 68: 6}
_METRIC_DIAMETERS = (
    *_COARSE, 5.5, 15, 17, 25, 26, 28, 32, 35, 38, 40, 50, 55, 58, 62, 65, 70, 72, 75, 76, 78, 80, 82, 85, 90, 95,
    *range(100, 205, 5), *range(210, 310, 10))
METRIC_SIZES = tuple(Size(f"M{diameter:g}", float(diameter)) for diameter in sorted(_METRIC_DIAMETERS))


def _preferred(microns: float) -> int:
    """The preferred number nearest a value the standard's formulas give."""
    return min(_PREFERRED, key=lambda listed: abs(listed - microns))


_RANGES = (0.99, *_PITCH_6)


def _metric(size: Size, pitch: float, fit: str, special: bool = False) -> Limits:
    diameter = size.diameter
    key = next((listed for listed in METRIC_PITCHES if abs(listed - pitch) < 1e-6), None)
    end = next((end for end in _PITCH_6 if diameter <= end + 1e-9), None)
    if end is None or diameter <= 0.99:
        raise NoSuchThread(f"ISO 965 covers diameters over 0.99 mm up to 355 mm, not {diameter:g}")
    if key in _PITCH_6[end]:
        on_pitch_6 = _PITCH_6[end][key]
    elif special and 0.2 <= pitch <= 8:
        middle = math.sqrt(_RANGES[_RANGES.index(end) - 1] * end)  # of the diameter range, geometrically
        on_pitch_6 = _preferred(90 * pitch ** 0.4 * middle ** 0.1)
    else:
        raise NoSuchThread(f"ISO 965 has no thread of pitch {pitch:g} on a diameter of {diameter:g}")
    if key is None:  # a pitch of no table: the formulas the tables were made from
        key = pitch
        deviation_g = _preferred(15 + 11 * pitch)
        on_major_6 = _preferred(180 * pitch ** (2 / 3) - 3.15 / math.sqrt(pitch))
        on_minor_6 = _preferred(433 * pitch - 190 * pitch ** 1.22 if pitch < 1 else 230 * pitch ** 0.7)
    else:
        deviation_g, on_major_6, on_minor_6 = _G[key], _MAJOR_6[key], _MINOR_6.get(key)
    pitch_diameter = round(diameter - TO_PITCH_DIAMETER * pitch, 3)
    minor = round(diameter - TO_MINOR * pitch, 3)

    def mm(*microns: int) -> float:
        return sum(microns) / 1000

    if fit in METRIC_CLASSES[False]:
        steps = {"4h": (-8, -8), "4g6g": (-8, 0), "6h": (0, 0), "6g": (0, 0), "8g": (8, 8)}[fit]
        if fit == "8g" and pitch < 0.8:
            raise NoSuchThread("ISO 965 gives grade 8 to pitches of 0.8 and over")
        deviation = -deviation_g if "g" in fit else 0
        on_pitch, on_major = _grade(on_pitch_6, steps[0]), _grade(on_major_6, steps[1])
        low = pitch_diameter + mm(deviation, -on_pitch)
        millimetres = ((diameter + mm(deviation, -on_major), diameter + mm(deviation)),
                       (low, pitch_diameter + mm(deviation)),
                       (low - ROOT_BELOW_PITCH_LINE * pitch, minor + mm(deviation)))
    elif fit in METRIC_CLASSES[True]:
        step = {"5H": -4, "6H": 0, "7H": 4, "6G": 0}[fit]
        if on_minor_6 is None or (fit == "7H" and pitch < 0.5):
            raise NoSuchThread(f"ISO 965 gives no {fit} thread a pitch of {pitch:g}")
        deviation = deviation_g if fit == "6G" else 0
        on_pitch, on_minor = _grade(_grade(on_pitch_6, 5), step), _grade(on_minor_6, step)  # internal: five on
        millimetres = ((diameter + mm(deviation), None),
                       (pitch_diameter + mm(deviation), pitch_diameter + mm(deviation, on_pitch)),
                       (minor + mm(deviation), minor + mm(deviation, on_minor)))
    else:
        raise NoSuchThread(f"{fit} is not a class of ISO metric thread held here")
    return Limits(*(tuple(None if value is None else round(value, 6) for value in pair) for pair in millimetres))


# ----------------------------------------------------------------------------- lookups

def sizes(standard: str) -> tuple[Size, ...]:
    """The nominal sizes of a standard, smallest first."""
    if standard == "Imperial":
        return UNIFIED_SIZES
    if standard == "Metric":
        return METRIC_SIZES
    raise ValueError(f"Unknown thread standard: {standard}")


def classes(standard: str, internal: bool = False) -> tuple[str, ...]:
    """The classes of a standard's external or internal threads, loosest fit last."""
    sizes(standard)
    return (UNIFIED_CLASSES if standard == "Imperial" else METRIC_CLASSES)[internal]


def default_class(standard: str, internal: bool = False) -> str:
    """The class a drawing means when it names none."""
    sizes(standard)
    return {("Imperial", False): "2A", ("Imperial", True): "2B", ("Metric", False): "6g", ("Metric", True): "6H"}[
        standard, internal]


def pitches(standard: str) -> list[tuple[float, float | None]]:
    """A standard's pitches, finest first, as (pitch in mm, threads per inch or None)."""
    sizes(standard)
    if standard == "Imperial":
        return [(MM_PER_INCH / tpi, tpi) for tpi in UNIFIED_TPI]
    return [(pitch, None) for pitch in METRIC_PITCHES]


def size_of(standard: str, size: str | float) -> tuple[Size, bool]:
    """A nominal size from its name or its diameter in mm, and whether it is a special one.

    A diameter that is a listed size's is that size. Any other is a special size, named as a
    drawing would: 0.8000 for a Unified thread, M13 for a metric one.
    """
    listed = sizes(standard)
    if isinstance(size, str):
        found = next((known for known in listed if known.name == size), None)
        if found is None:
            raise NoSuchThread(f"{size} is not a size of {standard} thread")
        return found, False
    if size <= 0:
        raise NoSuchThread("a thread needs a diameter")
    found = next((known for known in listed if abs(known.diameter - size) < 1e-4), None)
    if found is not None:
        return found, False
    name = f"{size / MM_PER_INCH:.4f}" if standard == "Imperial" else f"M{round(size, 3):g}"
    return Size(name, float(size)), True


def nearest_size(standard: str, diameter: float, pitch: float = 0.0, internal: bool = False) -> Size:
    """The listed size nearest a diameter: what a turned blank, or a bore, most likely is for.

    A bore is smaller than its thread by the depth of the profile, so its size depends on the
    pitch in mm. With none given it is taken as a coarse thread's.
    """
    if not internal:
        return min(sizes(standard), key=lambda size: abs(size.diameter - diameter))
    if pitch > 0:
        return min(sizes(standard), key=lambda size: abs(size.diameter - TO_BORE * pitch - diameter))
    return _nearest_coarse(standard, diameter, internal)[0]


def limits(standard: str, size: str | float, pitch: float, fit: str) -> Limits:
    """The limits of size of a thread: its size, by name or diameter, its pitch in mm and its class."""
    nominal, _ = size_of(standard, size)
    if pitch <= 0:
        raise NoSuchThread("a thread needs a pitch")
    if standard == "Imperial":
        return _unified(nominal, round(MM_PER_INCH / pitch, 4), fit)
    return _metric(nominal, pitch, fit, special=True)


def is_special(standard: str, size: str | float, pitch: float) -> bool:
    """True for a thread of a diameter or pitch its standard does not list for it."""
    nominal, special = size_of(standard, size)
    if standard == "Imperial":
        return special or unified_series(nominal, round(MM_PER_INCH / pitch, 4)) == "UNS"
    end = next((end for end in _PITCH_6 if nominal.diameter <= end + 1e-9), None)
    return special or end is None or not any(abs(listed - pitch) < 1e-6 for listed in _PITCH_6[end])


def designation(standard: str, size: str | float, pitch: float) -> str:
    """A thread's name on a drawing: 7/16-20 UNF, M10 x 1.5, 0.8000-20 UNS."""
    nominal, _ = size_of(standard, size)
    if standard == "Metric":
        return f"{nominal.name} x {pitch:g}"
    tpi = round(MM_PER_INCH / pitch, 4)
    return f"{nominal.name}-{tpi:g} {unified_series(nominal, tpi)}"


def _nearest_coarse(standard: str, diameter: float, internal: bool) -> tuple[Size, float]:
    """The coarse thread, as (size, pitch), whose blank or bore is nearest a diameter."""
    coarse = ({size: MM_PER_INCH / tpi for size, tpi in {**UNF, **UNC}.items()} if standard == "Imperial"
              else {f"M{size:g}": pitch for size, pitch in _COARSE.items()})
    return min(((size, coarse[size.name]) for size in sizes(standard) if size.name in coarse),
               key=lambda thread: abs(thread[0].diameter - (TO_BORE * thread[1] if internal else 0) - diameter))


def usual_pitch(standard: str, diameter: float, internal: bool = False) -> float:
    """The coarse pitch, in mm, of the standard's size nearest a blank's or a bore's diameter."""
    return _nearest_coarse(standard, diameter, internal)[1]


def blanks(diameter: float, pitch: float, internal: bool = False) -> list[tuple[str, list[str]]]:
    """The threads of that pitch a turned or bored diameter is a blank for: (designation, classes).

    A blank for an external thread lies within a class's major limits; a bore for an internal
    thread within its minor limits.
    """
    found = []
    for standard in STANDARDS:
        if not any(abs(listed - pitch) < 1e-6 for listed, _ in pitches(standard)):
            continue
        for size in sizes(standard):
            if abs(size.diameter - diameter) > 0.2 * size.diameter + 1 or is_special(standard, size.name, pitch):
                continue
            fits = []
            for fit in classes(standard, internal):
                try:
                    held = limits(standard, size.name, pitch, fit)
                except NoSuchThread:
                    continue
                low, high = held.minor if internal else held.major
                if low - 1e-6 <= diameter <= high + 1e-6:
                    fits.append(fit)
            if fits:
                found.append((designation(standard, size.name, pitch), fits))
    return found
