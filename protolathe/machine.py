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
CONTROL, FREECAD = "The control", "FreeCAD"
TOWARD_AXIS, AWAY_FROM_AXIS = "Toward the axis", "Away from the axis"


def _setting(default, source: str, label: str = "", help: str = "", known: str = "", per_post: bool = False, **limits):
    """A setting and its source. With a label the machine editor shows it; `limits` are the editor's.

    `help` says what the setting does and `known` how far its value is proven, both for a reader who
    has forgotten everything. How to find the value out is in PathTurnMachineHelp.py. One that is
    `per_post` is in the Post Process dialog too, where it can be changed for one file.
    """
    return field(default=default, metadata={
        "source": source, "label": label, "help": help, "known": known, "per_post": per_post, "limits": limits})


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
        "The shortest line or arc the file may hold. Shorter ones are joined to their neighbours, which moves the "
        "cut by less than this length.",
        "0.0003 ran and 0.0002 stopped the control, both in the air.", min=0.0001, max=0.1, decimals=4)
    feed_in_inch: float = _setting(
        1 / MM_PER_INCH, "program choice: 1 mm", "Fed approach (in)",
        "How far short of the stock a rapid move ends. The rest of the way is at cutting feed, so a bar a little "
        "larger than you said is met by a slow tool. 0.0394 is 1 mm.",
        "A choice, not a fact about the control.",
        min=0.0, max=1.0, decimals=4)
    maximum_arc_degrees: float = _setting(
        120.0, "ARC event keeps end points, radius and direction, not the centre (round 1); "
               "past 120 degrees the centre they imply moves by more than the last decimal")
    seen_from_above: bool = _setting(
        True, "G02 is clockwise and G41 left of the travel as the operator sees the part from above (rounds 1 and "
              "2). Fanuc and Haas have both the other way round")
    nose_radius_by: str = _setting(
        CONTROL, "program choice; G41 and G42 cut the programmed size: a diameter, a face, 45 and 30 degree tapers "
                 "(round 4, metal), arcs both ways (round 5, metal)",
        "Nose radius applied by", "The control: the file holds the part's own sizes with G41 or G42, and the control "
        "keeps the nose beside them. FreeCAD: the file holds the tool's path for the insert's radius, with G40. "
        "Straight cuts still read as the sizes cut if G40 follows the tool tip; tapers and arcs do not, and another "
        "insert radius needs the file posted again.",
        "G41 and G42 have cut a diameter, a face, two tapers and arcs to size. Not yet a bore.", choices=(CONTROL, FREECAD))
    g40_follows: str = _setting(
        NOSE_CENTRE, "round 3 D1, read off the DRO in the air, and other owners' reports. G41 cuts to size (round 4) and "
                     "G40 runs a nose radius deeper (round 2 C1), which says the same",
        "G40 follows", "Which point of the tool goes where the file says when compensation is off. Where "
        "FreeCAD applies the nose radius, the file holds that point's path. The radius check rests on it too: only "
        "where G40 follows the nose centre does the readout show a wrong radius. With Tool tip the check is left out "
        "of the file.",
        "Read off the display in an air run. Cuts made with G41 agree with it.", choices=(NOSE_CENTRE, TOOL_TIP))
    g40_every_pass: bool = _setting(
        False, "not needed: G41 stays on in every cut's event, and a shoulder, two arcs and a thread's diameter were cut to "
               "size without it (round 5). A POSITION event has no tool offset (manual 8.1). Haas and Fanuc ask for it "
               "(the pages are in PathTurnRough.py)",
        "G40 after every pass", "On: the rapid that ends each pass cancels the nose radius with G40. Off: one G40 "
        "after the last pass on that side, so before another tool, the other side, a groove, a thread or the end of "
        "the program. The cuts are the same. Where FreeCAD applies the nose radius it does nothing.",
        "Outside, parts have been cut to size both ways. Off has not been tried in a bore or with Turn Face.",
        per_post=True)
    block_numbers: bool = _setting(
        True, "program choice; an event's comment field shows its block's N number (round 2)")
    block_number_start: int = _setting(10, "program choice")
    block_number_step: int = _setting(10, "program choice")
    repeat_commands: bool = _setting(
        True, "program choice; the control takes G00 and G01 as modal (manual 12.12.1 and 12.12.2 note 5; "
              "round 4 cut that way)")
    repeat_axis_values: bool = _setting(
        True, "program choice; a G00 or G01 may leave out an X or Z that stays the same (manual 12.12.1; "
              "round 4 cut that way, also beside G41 and G42). The machine definition leaves them out")
    feed_per_minute_inch: tuple[float, float] = _setting((0.1, 99.9), "manual 12.12.1")
    feed_per_rev_inch: tuple[float, float] = _setting((0.001, 0.099), "manual 12.12.1")
    feed_per_minute_mm: tuple[float, float] = _setting((2.5, 2500.0), "manual 12.12.1")
    feed_per_rev_mm: tuple[float, float] = _setting((0.025, 2.5), "manual 12.12.1")
    radius_check: bool = _setting(
        False, "program choice: the radius in the tool table is the operator's to set, and nobody expects the stop. M00 "
               "stops until GO, but the readout did not show the expected numbers there (round 4)",
        "Radius check at tool changes", "After each tool change the tool goes to a point clear of the part and the "
        "program stops until GO. The readout should show the numbers in the file's header. If it does not, check the "
        "radius in the lathe's tool table.",
        "The control stops, but its readout did not show the expected numbers when this was tried, with a radius that "
        "cut to size. Do not change a radius on its word alone.")
    thread_cycle: str = _setting(
        "G138", "manual 12.12: G138 states the major and minor diameter, G92 one X a pass, and either "
                "sets the thread's depth. G138 cut a 3/4-20 UNEF-2A to size (round 5)",
        "Thread cycle", "How a thread is written. G138 gives the control the whole thread and it plans the passes. "
        "G92 lists the diameter of every pass, and cannot cut a thread in a bore.",
        "G138 has cut an outside thread to size. Not yet one in a bore. G92 has not been tried.", choices=("G138", "G92"))
    thread_infeed_overruns: bool = _setting(
        True, "not known: whether thread passes cut at a plunge angle end beyond Z END. Assumed so, by "
              "the thread depth times the tangent of the angle, until a cut thread's end is measured",
        "Thread passes run past Z END", "Passes that move in at an angle start nearer the chuck the deeper they go. "
        "On: they are taken to end nearer the chuck too, and a thread is kept that much farther from a shoulder. Off: "
        "they all end at the same Z.",
        "Not known. On is the safe choice.")
    thread_end: str = _setting(
        FADES, "a 3/4-20 ending in plain bar: the groove keeps its shape and gets shallower until it is gone (round 5)",
        "Thread ending in material",
        "What the control leaves where a thread stops with no relief to end in. It changes only what the Turn "
        "Thread panel and the file's header tell you.",
        "Seen on a 3/4-20 thread, 0.035 deep, at 1000 RPM. Not on a coarser one.", choices=(NOT_KNOWN, FADES, RING))
    thread_pull_out_inch: float = _setting(
        0.05, "manual 8.7: 0.050 from the thread. Not measured: the thread cut in round 5 was only 0.035 deep",
        "Outside threads: pull-out (in)", "How far from a pass the tool is, on the radius, while it goes back for the "
        "next one. A deeper thread may be dragged through on the way: the file's header and the Turn Thread panel then "
        "say to air run it first. It changes nothing that is cut.",
        "The manual's number. Not yet measured.", min=0.0, max=1.0, decimals=4)
    internal_pull_out_inch: float = _setting(
        0.05, "manual 8.7, and about that from the pass in an air run (round 3 D6)",
        "Inside threads: pull-out (in)", "The same in a bore. The tool is also kept this far inside the bore on its way "
        "to the thread and back, 0.05 at least, so a larger number needs a larger bore.",
        "The manual's number, and about what an air run showed.", min=0.0, max=1.0, decimals=4)
    internal_pull_out: str = _setting(
        TOWARD_AXIS, "seen in an air run (round 3 D6)", "Inside threads: pull-out direction",
        "Which way the tool moves at the end of a thread pass in a bore. Away from the axis it would hit the part, "
        "so threads in a bore are then refused. With Not known the file's header says to air run it first.",
        "Seen in an air run.",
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

    def pull_out(self, inside: bool) -> float:
        """How far a threading tool is from the last pass while it goes back, in mm."""
        return (self.internal_pull_out_inch if inside else self.thread_pull_out_inch) * MM_PER_INCH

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
        return [{"name": f.name, "known": f.metadata["known"], "type": kinds[type(f.default)], "label": f.metadata["label"], "default": f.default,
                 "help": f.metadata["help"], "per_post": f.metadata["per_post"],
                 **{name: list(value) if name == "choices" else value for name, value in f.metadata["limits"].items()}}
                for f in fields(cls) if f.metadata["label"]]

    @classmethod
    def settings_in(cls, properties: dict) -> dict:
        """Those settings as a machine definition's properties give them. Other properties are left out."""
        return {setting["name"]: properties[setting["name"]] for setting in cls.editable()
                if setting["name"] in properties}


SLX = Machine()
