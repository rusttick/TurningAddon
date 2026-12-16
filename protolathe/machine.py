# SPDX-License-Identifier: LGPL-2.0-or-later
"""The machine profile: what the ProtoTRAK SLX does with a .CAM file.

Every setting names where its value comes from. A machine test changes a value, not the code that
uses it. The settings still open have a label: FreeCAD's machine editor shows those, and a machine
definition that has been given a value keeps it. One that has not follows the value here.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields

MM_PER_INCH = 25.4

NOT_KNOWN = "Not known"
FADES, RING = "Fades out", "Leaves a ring"
NOSE_CENTRE, TOOL_TIP = "Nose centre", "Tool tip"
TOWARD_AXIS, AWAY_FROM_AXIS = "Toward the axis", "Away from the axis"


def _setting(default, source: str, label: str = "", help: str = "", **limits):
    """A setting and its source. With a label the machine editor shows it; `limits` are the editor's."""
    return field(default=default, metadata={"source": source, "label": label, "help": help, "limits": limits})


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
    minimum_segment_inch: float = _setting(
        0.0005, "0.0003 ran under G41 round outside corners (round 3 D2), 0.0002 failed under G40 (round 2 C3); "
                "this keeps clear of the failure", "Shortest segment (in)",
        "The shortest line or arc the control takes under nose radius compensation. Shorter ones are "
        "merged into their neighbours.", min=0.0001, max=0.1, decimals=4)
    feed_in_inch: float = _setting(
        1 / MM_PER_INCH, "program choice: 1 mm", "Fed approach (in)",
        "How far short of the material a rapid stops, beyond the nose radius. The rest is fed.",
        min=0.0, max=1.0, decimals=4)
    maximum_arc_degrees: float = _setting(
        120.0, "ARC event keeps end points, radius and direction, not the centre (round 1); "
               "past 120 degrees the centre they imply moves by more than the last decimal")
    seen_from_above: bool = _setting(
        True, "G02 is clockwise and G41 left of the travel as the operator sees the part from above (rounds 1 and "
              "2). Fanuc and Haas have both the other way round")
    g40_follows: str = _setting(
        NOSE_CENTRE, "round 3 D1, read off the DRO in the air, and other owners' reports; D3 is to prove it in metal",
        "G40 follows", "The point of the tool that goes where the file says with no compensation, when the tool table "
        "has a nose radius. With the tool's tip the radius check cannot show a wrong radius, so it is left out. "
        "Machine test D3.", choices=(NOSE_CENTRE, TOOL_TIP))
    block_numbers: bool = _setting(
        True, "program choice; an event's comment field shows its block's N number (round 2)")
    block_number_start: int = _setting(10, "program choice")
    block_number_step: int = _setting(10, "program choice")
    repeat_commands: bool = _setting(
        True, "program choice; the control takes G00 and G01 as modal (manual 12.12.1 and 12.12.2 note 5), "
              "not yet tried at the lathe")
    repeat_axis_values: bool = _setting(
        True, "program choice; a G00 or G01 may leave out an X or Z that stays the same (manual 12.12.1; "
              "AIR.CAM ran that way in round 1). The machine definition leaves them out")
    feed_per_minute_inch: tuple[float, float] = _setting((0.1, 99.9), "manual 12.12.1")
    feed_per_rev_inch: tuple[float, float] = _setting((0.001, 0.099), "manual 12.12.1")
    feed_per_minute_mm: tuple[float, float] = _setting((2.5, 2500.0), "manual 12.12.1")
    feed_per_rev_mm: tuple[float, float] = _setting((0.025, 2.5), "manual 12.12.1")
    radius_check: bool = _setting(
        True, "program choice; M00 is the manual's program stop (12.12.2), not yet tried at the lathe",
        "Radius check at tool changes", "After each tool change the tool goes to a point clear of the part and the "
        "program stops. The readout must show the numbers in the file's header: if not, the radius in the control's "
        "tool table is wrong. Press GO to carry on.")
    thread_cycle: str = _setting(
        "G138", "manual 12.12: G138 states the major and minor diameter, G92 one X a pass, and either "
                "sets the thread's depth. G138 opens, with the minor diameter it gives (round 3 D5)",
        "Thread cycle", "G138 gives the control the whole thread, and it plans the passes. G92 gives it one X "
        "for each pass, and cannot cut inside threads.", choices=("G138", "G92"))
    thread_infeed_overruns: bool = _setting(
        True, "not known: whether thread passes cut at a plunge angle end beyond Z END. Assumed so, by "
              "the thread depth times the tangent of the angle, until round 3 D4 says",
        "Thread passes run past Z END", "On: passes at a plunge angle are taken to end beyond the thread's end, by "
        "its depth times the tangent of the angle, and the thread is kept that much farther from a shoulder. "
        "Machine test D4.")
    thread_end: str = _setting(
        NOT_KNOWN, "not known: round 3 D4", "Thread ending in material",
        "What a thread with no relief ends in: a groove that fades out, or a ring of full depth all the way "
        "round. The Turn Thread panel and the posted file say so. Machine test D4.", choices=(NOT_KNOWN, FADES, RING))
    internal_pull_out: str = _setting(
        TOWARD_AXIS, "seen in an air run (round 3 D6)", "Inside threads pull out",
        "Which way the tool moves at the end of a pass in a bore. Away from the axis it would hit the part, so "
        "inside threads are then refused. Not known: the posted file says to air run it first.",
        choices=(NOT_KNOWN, TOWARD_AXIS, AWAY_FROM_AXIS))
    line_end: str = _setting(
        "\r\n", "manual 12.12.2 note 3; a line feed alone opens as well (round 3 D8)")

    def __post_init__(self):
        if self.units not in ("inch", "mm"):
            raise ValueError(f"units must be inch or mm, not {self.units!r}")
        for setting in fields(self):
            choices = setting.metadata["limits"].get("choices")
            if choices and getattr(self, setting.name) not in choices:
                raise ValueError(f"{setting.metadata['label']} is one of {', '.join(choices)}, "
                                 f"not {getattr(self, setting.name)!r}")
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

    @property
    def feed_in(self) -> float:
        """How far short of the material a rapid stops, beyond the nose radius, in mm."""
        return self.feed_in_inch * MM_PER_INCH

    def feed_limits(self, per_rev: bool) -> tuple[float, float]:
        """Lowest and highest feed, in program units per rev or per minute."""
        if self.inch:
            return self.feed_per_rev_inch if per_rev else self.feed_per_minute_inch
        return self.feed_per_rev_mm if per_rev else self.feed_per_minute_mm

    @classmethod
    def sources(cls) -> dict[str, str]:
        """Where each setting's value comes from."""
        return {f.name: f.metadata["source"] for f in fields(cls)}

    @classmethod
    def editable(cls) -> list[dict]:
        """The settings a machine definition may hold, as FreeCAD's machine editor takes them."""
        kinds = {bool: "bool", float: "float", str: "choice"}
        return [{"name": f.name, "type": kinds[type(f.default)], "label": f.metadata["label"], "default": f.default,
                 "help": f.metadata["help"],
                 **{name: list(value) if name == "choices" else value for name, value in f.metadata["limits"].items()}}
                for f in fields(cls) if f.metadata["label"]]

    @classmethod
    def settings_in(cls, properties: dict) -> dict:
        """Those settings as a machine definition's properties give them. Other properties are left out."""
        return {setting["name"]: properties[setting["name"]] for setting in cls.editable()
                if setting["name"] in properties}


SLX = Machine()
