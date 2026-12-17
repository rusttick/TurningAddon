# SPDX-License-Identifier: LGPL-2.0-or-later
"""What FreeCAD's machine editor says about a lathe: which of its settings count, and how to choose each.

Written for someone who has forgotten it all. What a post's own setting does, and how far its value is
proven, stands beside the value in protolathe/machine.py; how to find the value out stands here.
PathTurnMachineGui.py shows both. Diagrams are files in Gui/Resources/Diagrams.
"""

from typing import NamedTuple

import FreeCAD


def translate(text):
    return FreeCAD.Qt.translate("PathTurn", text)


class Section(NamedTuple):
    title: str
    settings: tuple  # names of settings in protolathe/machine.py


SECTIONS = (
    Section(translate("Nose radius"), ("nose_radius_by", "g40_follows", "g40_every_pass", "radius_check")),
    Section(translate("Moves"), ("feed_in_inch", "minimum_segment_inch")),
    Section(translate("Threads"), ("thread_cycle", "thread_infeed_overruns", "thread_end", "thread_pull_out_inch", "internal_pull_out_inch",
                                  "internal_pull_out")),
)

# How to choose. A lathe test is described so that it can be done from this text alone.
CHOOSE = {
    "nose_radius_by": translate(
        "With the insert's radius in the tool table, cut two bands on one bar with one tool, the same last depth of cut: "
        "one programmed with G40, one with G41. If the G41 band comes out at its programmed diameter and the G40 band "
        "two nose radii smaller, choose The control. If the G40 band comes out at its programmed diameter, choose "
        "FreeCAD here and Tool tip under G40 follows: the two go together. If neither does, cut nothing until you "
        "know why."),
    "g40_follows": translate(
        "A band cut with G40, a radius in the tool table, settles it: at its programmed diameter it is Tool tip, two "
        "nose radii smaller Nose centre. Without a cut: "
        "with no part in the chuck, air run one G40 cut twice: first with the tool's radius at 0 in the tool table, "
        "then at 0.25. If the readout ends 0.5 lower in X and 0.25 lower in Z the second time, choose Nose centre. "
        "If it ends the same, choose Tool tip."),
    "g40_every_pass": translate(
        "Turn it on for a Fanuc or a Haas: their manuals ask for it. To try another control with it off, air run a file "
        "of two passes with no part. Both cuts must show the same tool offset, LEFT or RIGHT, in the control's event list, and the "
        "readout must be the same each time the tool is back at one point. If not, turn it on again. To change it "
        "for one file only, use the Options tab of the Post Process dialog."),
    "radius_check": translate(
        "Leave it off: setting the radius is the operator's job, and an unexpected stop is in the way. Before turning "
        "it on, air run one such file with a radius you know is right, and see that the readout agrees at the stop."),
    "feed_in_inch": translate(
        "Raise it for rough or sawn stock, or when you are not sure of its size. Lower it to spend less time cutting "
        "air. Recompute Turn Rough, Turn Face and Turn Groove afterwards."),
    "minimum_segment_inch": translate(
        "Raise it to 0.001 if the control stops with Warning 5664, tool compensation failed. Leave it otherwise."),
    "thread_cycle": translate(
        "Leave G138 unless the control refuses to open the file. It needs the control's Advanced Features option."),
    "thread_infeed_overruns": translate(
        "Cut a thread that stops in plain bar, and measure from the end of the bar to the last tool mark. If that is "
        "Z END and half the groove's width, turn it off. If it is farther, leave it on."),
    "thread_end": translate(
        "Cut a thread that stops in plain bar and look at its end. If the groove gets shallower and vanishes, choose "
        "Fades out. If it runs all the way round at full depth, choose Leaves a ring."),
    "thread_pull_out_inch": translate(
        "Air run a thread deeper than 0.05 on the radius, with no part. On the last pass read X on the readout while "
        "the tool goes back along Z. Take the thread's minor diameter from it and halve the rest. Round down."),
    "internal_pull_out_inch": translate(
        "Air run a thread in a bore, with no part. On the last pass read X on the readout while the tool goes back "
        "along Z. Take it from the thread's major diameter and halve the rest. Round down."),
    "internal_pull_out": translate(
        "Air run a thread in a bore and watch X on the readout at the end of a pass. If it gets smaller, choose Toward "
        "the axis."),
}

DIAGRAMS = {"g40_follows": "machine_g40", "thread_infeed_overruns": "machine_thread_end"}

POST_INTRO = translate(
    "<p>How <b>your control</b> behaves. The addon's own values are for a ProtoTRAK SLX on a TRAK TRL 1630SX: for that "
    "lathe leave them alone until a test shows something else. For another control go through them one by one.</p>"
    "<p>A setting you have not changed follows the addon when it is updated. One you have changed stays as you set it, "
    "and is marked. After a change recompute the job and post it again.</p>")

MACHINE_INTRO = translate(
    "<p>For a lathe with this post only the <b>Name</b> counts on this tab: a job finds its machine by it, so after "
    "renaming choose the machine again in each job.</p>"
    "<p><b>Leave Type alone.</b> FreeCAD shows every saved lathe as Custom Machine, which is right, and choosing a "
    "type starts the axes again from nothing.</p>"
    "<p>The axis limits are for the record. Nothing checks a program against them: set the lathe's own soft limits. "
    "What describes the control is on the <b>Postprocessor</b> and <b>Options</b> tabs.</p>")

TOOLHEADS_INTRO = translate(
    "<p>Keep one toolhead, the spindle. Its <b>Min RPM</b> and <b>Max RPM</b> count: Max RPM is the limit a new tool "
    "starts with for constant surface speed, and FreeCAD warns before posting a fixed speed outside the two.</p>"
    "<p>The file cannot tell the control the limit. Set the same maximum at the lathe. The rest of this tab is for "
    "the record.</p>")

OPTIONS_INTRO = translate(
    "<p>What the posted file looks like. Only the options this post uses are shown: it writes its own header and "
    "comments, so FreeCAD's other options do nothing here.</p>")

# (section, field) as FreeCAD's options page names them. A field that is not here does nothing and is hidden.
# The text is shown under the field.
OPTIONS = {
    ("main", "units"): translate(
        "The units of the posted file. The control switches to them when it opens it. "
        "Imperial: G20, inches. Metric: G21, millimetres. For Metric also set both precisions below to 3 or less."),
    ("formatting", "line_numbers"): translate(
        "Number the blocks: N10, N20, N30. The control shows a block's number in its event's comment, so an event can "
        "be found in the printed file. Leave it on."),
    ("formatting", "line_number_start"): translate("The first block's number."),
    ("formatting", "line_increment"): translate("How much each block's number goes up by."),
    ("precision", "axis"): translate(
        "Decimals of every X, Z, I and K. The control reads 4 in inches and 3 in millimetres, and the post refuses "
        "more. Fewer make the cut coarser."),
    ("precision", "feed"): translate(
        "Decimals of a feed per revolution: 4 for inches, 3 for millimetres. A feed per minute always has one."),
    ("duplicates", "commands"): translate(
        "On: every move says G00 or G01. Off: only where it changes, for a shorter file. "
        "The events at the control are the same. Off has cut parts."),
    ("duplicates", "parameters"): translate(
        "On: every move gives both X and Z, and every cut its feed and compensation. Off: what stays the same is left "
        "out, which is easier to read. The events at the control are the same. Off has "
        "cut parts."),
}

MACHINE_FIELDS = {
    "name_edit": translate("The job's Machine list shows this name, and the job keeps it."),
    "manufacturer_edit": translate("For the record."),
    "description_edit": translate("For the record. Shown as the machine's description in FreeCAD's lists."),
    "units_combo": translate(
        "The units this window shows lengths in. The posted file's units are on the Options tab."),
    "type_combo": translate(
        "FreeCAD shows every saved lathe as Custom Machine. Choosing a type replaces the axes below with new ones. X is "
        "the cross slide, across the spindle; Z the carriage, along it."),
}

TOOLHEAD_FIELDS = {
    "max_rpm": translate(
        "The spindle's highest speed. A new tool's limit for constant surface speed starts here, and FreeCAD warns "
        "before posting a faster fixed speed. Set the same limit at the control: the file cannot."),
    "min_rpm": translate("The spindle's lowest speed. FreeCAD warns before posting a slower fixed speed."),
    "max_power_kw": translate("For the record. 1 HP is 0.746 kW."),
    "name": translate("For the record."),
}

AXIS_FIELDS = {
    "min": translate("The slide's travel, for the record. No program is checked against it."),
    "max": translate("The slide's travel, for the record. No program is checked against it."),
    "max_velocity": translate("The slide's rapid speed, for the record."),
    **{name: translate("How FreeCAD puts a mill's axes together. Leave it as the template has it.")
       for name in ("role", "parent", "sequence", "direction", "origin_x", "origin_y", "origin_z")},
}
