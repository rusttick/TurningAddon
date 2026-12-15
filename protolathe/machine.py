# SPDX-License-Identifier: LGPL-2.0-or-later
"""The machine profile: what the ProtoTRAK SLX does with a .CAM file.

Every setting names where its value comes from. A machine test changes a value here, not the
code that uses it.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields

MM_PER_INCH = 25.4


def _setting(default, source: str):
    return field(default=default, metadata={"source": source})


@dataclass(frozen=True)
class Machine:
    units: str = _setting("inch", "program choice; G20 and G21 both convert (round 2)")
    decimals_inch: int = _setting(4, "manual 12.12.2: the most the control reads")
    decimals_mm: int = _setting(3, "manual 12.12.2: the most the control reads")
    axis_decimals: int | None = _setting(None, "program choice; None writes all the control reads")
    feed_decimals: int | None = _setting(
        None, "program choice, for feed per rev; None writes all the control reads. Feed per "
              "minute always has one decimal, the control's resolution (manual 12.12.1)")
    limit_inch: float = _setting(99.9999, "manual 12.12.1")
    limit_mm: float = _setting(999.999, "manual 12.12.1")
    minimum_segment_inch: float = _setting(0.001, "round 2 C3; bracket in round 3 D2")
    maximum_arc_degrees: float = _setting(
        120.0, "ARC event keeps end points, radius and direction, not the centre (round 1); "
               "past 120 degrees the centre they imply moves by more than the last decimal")
    g02_is_clockwise: bool = _setting(True, "seen from above, operator at the bottom (round 1)")
    block_numbers: bool = _setting(
        True, "program choice; an event's comment field shows its block's N number (round 2)")
    block_number_start: int = _setting(10, "program choice")
    block_number_step: int = _setting(10, "program choice")
    feed_per_minute_inch: tuple[float, float] = _setting((0.1, 99.9), "manual 12.12.1")
    feed_per_rev_inch: tuple[float, float] = _setting((0.001, 0.099), "manual 12.12.1")
    feed_per_minute_mm: tuple[float, float] = _setting((2.5, 2500.0), "manual 12.12.1")
    feed_per_rev_mm: tuple[float, float] = _setting((0.025, 2.5), "manual 12.12.1")
    thread_cycle: str = _setting(
        "G138", "manual 12.12: G138 states the major and minor diameter, G92 one X a pass, and either "
                "sets the thread's depth. Neither has been loaded at the lathe: round 3 D4 and D5")
    thread_infeed_overruns: bool = _setting(
        True, "not known: whether thread passes cut at a plunge angle end beyond Z END. Assumed so, by "
              "the thread depth times the tangent of the angle, until round 3 D4 says")
    line_end: str = _setting(
        "\r\n", "manual 12.12.2 note 3 (12.12.1 also allows a line feed alone); every file the lathe "
                "has accepted ended its lines this way")

    def __post_init__(self):
        if self.units not in ("inch", "mm"):
            raise ValueError(f"units must be inch or mm, not {self.units!r}")
        if self.thread_cycle not in ("G138", "G92"):
            raise ValueError(f"a thread is written as G138 or G92, not {self.thread_cycle!r}")
        most = self.decimals_inch if self.units == "inch" else self.decimals_mm
        for name, wanted in (("axis", self.axis_decimals), ("feed", self.feed_decimals)):
            if wanted is not None and not 0 <= wanted <= most:
                raise ValueError(
                    f"{name} precision {wanted} is not possible: the ProtoTRAK reads up to {most} "
                    f"decimals in {self.units}")
        if self.block_number_start < 0 or self.block_number_step < 1:
            raise ValueError("block numbers must start at 0 or more and go up by at least 1")

    @property
    def inch(self) -> bool:
        return self.units == "inch"

    @property
    def units_word(self) -> str:
        return "G20" if self.inch else "G21"

    @property
    def per_mm(self) -> float:
        """Program units in one mm."""
        return 1 / MM_PER_INCH if self.inch else 1.0

    @property
    def decimals(self) -> int:
        """Decimals of every coordinate, arc centre and thread dimension."""
        most = self.decimals_inch if self.inch else self.decimals_mm
        return most if self.axis_decimals is None else self.axis_decimals

    @property
    def feed_per_rev_decimals(self) -> int:
        most = self.decimals_inch if self.inch else self.decimals_mm
        return most if self.feed_decimals is None else self.feed_decimals

    @property
    def limit(self) -> float:
        """Largest coordinate a block may carry, in program units."""
        return self.limit_inch if self.inch else self.limit_mm

    @property
    def minimum_segment(self) -> float:
        """Shortest segment the control's compensation accepts, in mm."""
        return self.minimum_segment_inch * MM_PER_INCH

    def feed_limits(self, per_rev: bool) -> tuple[float, float]:
        """Lowest and highest feed, in program units per rev or per minute."""
        if self.inch:
            return self.feed_per_rev_inch if per_rev else self.feed_per_minute_inch
        return self.feed_per_rev_mm if per_rev else self.feed_per_minute_mm

    @classmethod
    def sources(cls) -> dict[str, str]:
        """Where each setting's value comes from."""
        return {f.name: f.metadata["source"] for f in fields(cls)}


SLX = Machine()
