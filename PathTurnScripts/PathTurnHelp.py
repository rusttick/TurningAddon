# SPDX-License-Identifier: LGPL-2.0-or-later
"""What the turning panels say about themselves: a tooltip for each field, and for each tab the
text and diagram at its bottom. PathTurnHelpGui.py shows them.

Text is plain, or the little HTML a Qt label takes. Diagrams are files in Gui/Resources/Diagrams.
"""

from html import escape
from typing import NamedTuple

import FreeCAD


def translate(text):
    return FreeCAD.Qt.translate("PathTurn", text)


def rich(text):
    """A tooltip's text as Qt wraps it: it breaks long lines only in rich text."""
    return "<p>" + escape(text).replace("\n", "<br>") + "</p>"


class TabHelp(NamedTuple):
    text: str
    diagram: str = ""


# ---------------------------------------------------------------------------------------------
# Fields. A key is the field's name on the panel; its label gets the same tooltip.

COMMON_FIELDS = {
    "mode": translate(
        "External cuts the outside of the part, Internal the inside of a bore.\n"
        "Changing it can change the tool: an insert made for one side is not offered for the other."),
    "stockToLeave": translate(
        "Material left on the part for a later cut, such as Turn Finish. A thickness measured square to "
        "the surface, so a diameter stays larger by twice this.\n"
        "0 cuts to the part's own size."),
    "allowGrooving": translate(
        "Off: recesses behind a shoulder, such as a thread relief, are passed over as if filled in.\n"
        "On: the tool goes down into them, as far as its shape fits. Meant for a grooving tool."),
    "smallestBore": translate(
        "The smallest bore diameter the bar fits into, from its catalogue page.\n"
        "The operation is refused where the bore leaves the bar less room than this. At 0 the bar is not "
        "checked, and the posted file says so.\n"
        "Kept on the Tool Controller, so it is the same for every operation that uses it."),
}

FIELDS = {
    "TurnRough": {
        "direction": translate(
            "-Z: passes along the part, toward the chuck. The usual choice outside.\n"
            "+Z: the same passes, away from the chuck.\n"
            "Radial: straight plunges in X, stepping along Z. For facing, and for grooves. In a bore they go "
            "outward from the middle."),
        "passOffset": translate(
            "Distance from one pass to the next.\n"
            "With direction -Z or +Z it is the depth of cut on the radius: 1 mm takes 2 mm off the diameter.\n"
            "With Radial it is the step along Z, and never more than the tool's width."),
    },
    "TurnProfile": {
        "direction": translate(
            "-Z: follows the shape toward the chuck.\n"
            "+Z: follows it away from the chuck.\n"
            "Radial: outside, the shape is cut in strokes that all run toward the spindle axis. In a bore, "
            "each pass runs from the bottom out to the mouth."),
        "passOffset": translate("Distance between passes, measured square to the surface."),
        "finishPasses": translate(
            "How many passes follow the shape. The farthest out is cut first and the nearest last, which "
            "stops at Stock to leave. 0 cuts nothing."),
    },
    "TurnFinish": {
        "mode": translate(
            "External cuts the part's outside, from the middle of its face over its diameters.\n"
            "Internal cuts the bore, from its mouth to its bottom or out of the back. It needs a boring bar."),
        "leadIn": translate(
            "A straight run at cutting feed before the contour, in the direction the contour starts.\n"
            "It gives the control room to take up nose radius compensation before the tool is on the part. "
            "On a face it starts past the centre, at a negative X."),
        "leadOut": translate(
            "A straight run at cutting feed after the contour, in the direction the contour ends.\n"
            "Use it to run off the end of the part. 0 ends the cut where the contour ends. A lead-out that "
            "would cut into a shoulder is refused."),
    },
    "TurnChamfer": {
        "mode": translate("External breaks an outside corner, Internal a corner of a bore."),
        "chamferFront": translate(
            "The corner faces away from the chuck. It is where Axial Max meets the diameter, on the "
            "Containment tab."),
        "chamferBack": translate(
            "The corner faces the chuck. It is where Axial Min meets the diameter, on the Containment tab."),
        "passOffset": translate(
            "The most that one pass takes, measured square to the chamfer. A small chamfer is one pass."),
        "chamferSize": translate(
            "How far the 45 degree chamfer reaches along each of the two faces: the 1 in a 1 x 45 chamfer."),
    },
    "TurnDrill": {
        "retractionMode": translate(
            "How the hole is cleared of chips.\n"
            "None: one feed to full depth.\n"
            "Partial Retract: steps of Peck depth, backing up one drill diameter after each to break the chip.\n"
            "Full Retract: steps of Peck depth, coming out of the hole after each to clear the chips."),
        "peckDepth": translate("The most new depth in one step. Starts at one drill diameter. Not used with None."),
        "tipCompensation": translate(
            "None: the drill's point stops at Axial Min, so the hole is full size only to a little above it.\n"
            "Tool Tip: the point goes deeper by its own length, so the hole is full size down to Axial Min."),
    },
    "TurnPartoff": {
        "retractionMode": translate(
            "How the cut is cleared of chips.\n"
            "None: one feed to full depth.\n"
            "Partial Retract: steps of Peck depth, backing off one blade width after each to break the chip.\n"
            "Full Retract: steps of Peck depth, coming out of the cut after each to clear the chips."),
        "peckDepth": translate("The most new depth in one step, on the radius. Not used with None."),
    },
    "TurnThread": {
        "threadStandard": translate(
            "Imperial: Unified inch threads, such as 1-8 UNC.\n"
            "Metric: ISO threads, such as M12 x 1.75.\n"
            "Custom: you give the pitch and the depth yourself, and there is no class to hold."),
        "threadSize": translate(
            "The thread's nominal size. The one nearest the selected face is chosen for you.\n"
            "For a special thread type a diameter: inches for Imperial, mm for Metric."),
        "threadPitch": translate(
            "The standard's pitches, starting at the usual one for the face.\n"
            "For a special thread type another: threads per inch for Imperial, mm for Metric."),
        "threadClass": translate(
            "How loose or tight the thread is. 2A, 2B, 6g and 6H are the usual ones.\n"
            "The thread is cut to the middle of the class's pitch diameter. A class the face is the wrong "
            "size for is marked; it still posts, with a warning."),
        "pitch": translate("How far the thread advances in one turn of the spindle."),
        "threadMinor": translate(
            "The diameter the insert's tip is cut to: the thread's minor diameter outside, its major diameter "
            "in a bore. The selected face gives the other one."),
        "passOffset": translate(
            "Depth of each pass in the path FreeCAD draws and checks.\n"
            "It does not reach the machine: the control plans its own passes from Passes and Plunge Angle."),
        "threadPasses": translate(
            "How many passes the control takes to full depth. It divides the depth between them itself. "
            "More passes make lighter cuts."),
        "springPasses": translate(
            "Extra passes at full depth, after the last cut. They take off what the tool and the part left by "
            "bending."),
        "threadStarts": translate("Separate helices side by side. 1 for an ordinary thread."),
        "plungeAngle": translate(
            "The angle each pass moves in at.\n"
            "29.5 degrees goes down one flank, so one edge of the insert does most of the cutting.\n"
            "0 goes straight in and cuts with both."),
        "runIn": translate(
            "How far in front of the part the thread starts, in pitches. The slide needs that much travel to "
            "come up to speed, or the first threads have the wrong pitch."),
        "runOut": translate(
            "How far the thread runs past the back of the part, in pitches, where the bore goes through.\n"
            "Keep the chuck and any stock behind the part clear of it."),
        "endsInMaterial": translate(
            "Turn on when there is no relief for the thread to end in. The insert pulls straight out of solid "
            "material and the thread runs out there.\n"
            "Off, a face with no relief behind it is refused."),
    },
}

LIMITS = {
    "radialMax": translate("The farthest from the spindle axis the operation works, as a radius and not a diameter."),
    "radialMin": translate("The nearest to the spindle axis the operation works, as a radius and not a diameter. "
                           "0 is the centre."),
    "axialMax": translate("The Z nearest the tailstock where the operation works. Cutting toward the chuck starts here."),
    "axialMin": translate("The Z nearest the chuck where the operation works. Nothing else keeps the tool off the jaws."),
}
LIMIT_BUTTONS = {
    "radial": translate("Take the radius of what is selected in the 3D view: a point, an edge parallel to the axis, "
                        "or a circle or cylinder about the axis."),
    "axial": translate("Take the Z of what is selected in the 3D view: a point, or an edge or face square to the axis."),
}
LIMIT_EXPRESSION = translate("Right-click to set an expression.")

CONTAINMENT_FIELDS = {
    "showContainment": translate(
        "Draw the limits in the 3D view while this tab is open. Drag an edge to move it.\n"
        "The drawing shows where the operation may work, not that the path is safe."),
    "showStock": translate(
        "Draw the outline of the material left after this operation, while this panel is open. A guide only: "
        "thread passes are not taken off it."),
}

TOOL_FIELDS = {
    "toolController": translate(
        "The tool this operation uses, with its speeds and feeds.\n"
        "Other operations can use the same one. To give this operation settings of its own, choose Copy at "
        "the bottom of the list. The copy loses the turning speeds and feeds and Smallest bore: set them again."),
    "coolantController": translate("Kept with the operation, but the ProtoTRAK post does not write it."),
    "tcName": translate("The Tool Controller's name in the job."),
    "tcNumber": translate("The tool's number in the posted file. It must be the tool's number on the lathe."),
    "horizFeed": translate("The feed per minute. The Turning Speed and Feed tab shows the same value."),
    "vertFeed": translate("Kept equal to the horizontal feed when you set the feed on the Turning Speed and Feed tab."),
    **dict.fromkeys(
        ("leadInFeed", "leadOutFeed", "rampFeed", "noEngagementFeed", "horizRapid", "vertRapid"),
        translate("For milling. Turning operations do not use it.")),
    "spindleSpeed": translate("The fixed RPM. The Turning Speed and Feed tab shows the same value."),
    "spindleDirection": translate("Not used by the ProtoTRAK post, which always starts the spindle forward (M03)."),
}

SPEED_FIELDS = {
    "units": translate(
        "The units this tab shows and takes.\n"
        "Inch: ft/min, in/min and in/rev. Metric: m/min, mm/min and mm/rev.\n"
        "The settings themselves do not change."),
    "spindleMode": translate(
        "Fixed RPM: one speed, whatever the diameter.\n"
        "Constant Surface Speed: the spindle turns faster as the diameter gets smaller, so the metal always "
        "passes the insert at the same speed."),
    "spindleSpeed": translate("Spindle speed for Fixed RPM. Threads always use it."),
    "surfaceSpeed": translate(
        "How fast the metal passes the insert: the cutting speed on the insert's box. Used by Constant "
        "Surface Speed."),
    "maxSpindleSpeed": translate(
        "The speed Constant Surface Speed may not exceed as the diameter nears zero.\n"
        "The simulator keeps to it. A ProtoTRAK file can only state it in its header: set the same limit at "
        "the control."),
    "feedMode": translate(
        "Per minute: the same feed at any spindle speed.\n"
        "Per revolution: the feed follows the spindle, so the chip stays the same thickness."),
    "feedPerMinute": translate("How far the tool moves in a minute."),
    "feedPerRev": translate(
        "How far the tool moves in one turn of the spindle: the chip's thickness. Insert boxes give feeds this "
        "way."),
}

FACE_FIELDS = {
    "baseList": translate("The face the thread is cut on. Click it to highlight it in the 3D view."),
    "addBase": translate("Use the face selected in the 3D view, in place of the one listed."),
    "deleteBase": translate("Remove the face selected in the list."),
    "clearBase": translate("Remove the face."),
    "geometryImportList": translate("Another operation of this job, to take the face from."),
    "geometryImportButton": translate("Use the same face as the operation chosen on the left."),
}


def fields(operation):
    """The tooltips of an operation's own tab: {field: text}."""
    return {**COMMON_FIELDS, **FIELDS[operation]}


# ---------------------------------------------------------------------------------------------
# Tabs. An operation's own tab may have a variant, named after the setting that asks for it.

_TIP_CENTRE = translate(
    "<p>To post it, the tool must be positioned by the centre of its nose: Compensation at <b>Tip centre</b> "
    "on the ToolBit.</p>")

OPERATIONS = {
    "TurnRough": TabHelp(translate(
        "<p>Takes the bulk of the material off in straight passes, and leaves <b>Stock to leave</b> for a "
        "later cut to remove. Passes run from the outside in, over the area the Containment tab allows.</p>")
        + _TIP_CENTRE, "rough_axial"),
    "TurnRough/Radial": TabHelp(translate(
        "<p>Takes the bulk of the material off in straight plunges, stepping toward the chuck. Use it to face "
        "the end of the stock. With a grooving tool and <b>Allow Grooving</b> it cuts grooves and thread "
        "reliefs.</p>") + _TIP_CENTRE, "rough_radial"),
    "TurnRough/Internal": TabHelp(translate(
        "<p>Opens out a bore in straight passes, from the middle outward, and leaves <b>Stock to leave</b> for a "
        "later cut to remove. The hole must already be there for the bar to enter: on the Containment tab, set "
        "Radial Min to its radius.</p>"
        "<p>Nothing here checks the bar itself against the bore.</p>") + _TIP_CENTRE),
    "TurnProfile/Internal": TabHelp(translate(
        "<p>Follows the shape of the bore in one or more passes, each nearer the wall than the last. FreeCAD "
        "works out the path for the tool's nose, in short straight moves.</p>"
        "<p>For the final size use <b>Turn Finish</b>, which posts the part's true lines and arcs and checks the "
        "bar.</p>") + _TIP_CENTRE),
    "TurnProfile": TabHelp(translate(
        "<p>Follows the shape of the part in one or more passes, each nearer than the last. FreeCAD works out "
        "the path for the tool's nose, in short straight moves.</p>"
        "<p>For the final size use <b>Turn Finish</b>, which posts the part's true lines and arcs. Turn Profile "
        "suits leaving an even layer after roughing, and finishing a groove.</p>")
        + _TIP_CENTRE, "profile"),
    "TurnFinish": TabHelp(translate(
        "<p>One pass to final size along the part's exact outside contour, toward the chuck. The file holds the "
        "part's own lines and arcs, and the control offsets them by the nose radius in <b>its</b> tool table. "
        "That radius must equal the ToolBit's TipRadius, or the part comes out the wrong size.</p>"
        "<p>It is refused where the insert cannot reach. To stop before such a place, raise Axial Min on the "
        "Containment tab.</p>"), "finish"),
    "TurnFinish/Internal": TabHelp(translate(
        "<p>One pass to final size along the bore, from its mouth toward the chuck. The tool goes in and comes "
        "out along Z. The file holds the part's own lines and arcs, and the control offsets them by the nose "
        "radius in <b>its</b> tool table, which must equal the ToolBit's TipRadius.</p>"
        "<p>The insert is checked against both sides of the bore, and the bar against <b>Smallest bore</b>. The "
        "end of the bar is not checked against the bottom.</p>"), "finish_bore"),
    "TurnChamfer": TabHelp(translate(
        "<p>Breaks one sharp corner of the model with a 45 degree chamfer. Leave the corner sharp in the model: "
        "a chamfer already drawn there is cut by Turn Finish with the rest of the contour.</p>"
        "<p>The corner is where two limits on the Containment tab meet: Axial Max for <b>Front</b> or Axial Min "
        "for <b>Back</b>, with Radial Max outside or Radial Min in a bore.</p>") + _TIP_CENTRE, "chamfer"),
    "TurnChamfer/Internal": TabHelp(translate(
        "<p>Breaks one sharp corner of a bore with a 45 degree chamfer. Leave the corner sharp in the model.</p>"
        "<p>The corner is where two limits on the Containment tab meet: Axial Max for <b>Front</b>, the bore's "
        "mouth, or Axial Min for <b>Back</b>, with Radial Min at the bore.</p>") + _TIP_CENTRE),
    "TurnDrill": TabHelp(translate(
        "<p>Drills on the spindle axis, from Axial Max to Axial Min on the Containment tab. The hole's size is "
        "the drill's. <b>Extra offset</b> decides whether Axial Min is the depth of the point or of the full "
        "diameter; the diagram shows Tool Tip.</p>"
        "<p>It is refused when the hole is deeper than the drill is long.</p>"), "drill"),
    "TurnPartoff": TabHelp(translate(
        "<p>Cuts the finished part off the stock. Axial Max on the Containment tab is the back of the part, and "
        "the blade stays on the chuck side of it. Radial Min is how deep it goes: 0 cuts right through.</p>"
        "<p>Constant Surface Speed speeds the spindle up as the blade nears the centre. Set Maximum spindle "
        "speed, or use Fixed RPM.</p>"), "partoff"),
    "TurnThread": TabHelp(translate(
        "<p>Cuts a straight thread on the outside diameter chosen on the Thread Face tab. The face gives the "
        "major diameter, the start and the end. The size, pitch and class here, with the TipRadius of the "
        "threading insert, give the depth.</p>"
        "<p>The file tells the control the thread, and the control plans the passes. Check the result with a "
        "gauge or wires.</p>"), "thread_od"),
    "TurnThread/Internal": TabHelp(translate(
        "<p>Cuts a straight thread in the bore chosen on the Thread Face tab. The bore is the minor diameter, "
        "so bore it to size first. The size, pitch and class here, with the TipRadius of the threading insert, "
        "give how far out the thread is cut.</p>"
        "<p>Where the bore goes through, the thread runs past the back of the part by <b>Run-out</b>.</p>"),
        "thread_id"),
}

_CONTAINMENT = translate(
    "<p>The box this operation may work in. <b>Radial</b> limits are radii, not diameters. <b>Axial</b> limits "
    "are Z positions: Axial Max faces the tailstock and Axial Min the chuck.</p>")
_CHUCK = translate(
    "<p>Axial Min starts at the back of the stock, which is usually inside the chuck. Raise it until the tool "
    "stays clear of the jaws: nothing else checks that.</p>")

CONTAINMENT = {
    "TurnRough": _CONTAINMENT + translate(
        "<p>The limits hold the centre of the tool's nose. For facing, lower Axial Max or raise Axial Min to "
        "keep to the end of the part.</p>") + _CHUCK,
    "TurnProfile": _CONTAINMENT + translate("<p>The limits hold the centre of the tool's nose.</p>") + _CHUCK,
    "TurnFinish": _CONTAINMENT + translate(
        "<p>Only the part of the contour inside the box is cut, and it must be one unbroken stretch. To finish "
        "past a groove, use a second Turn Finish with its own limits.</p>") + _CHUCK,
    "TurnChamfer": _CONTAINMENT + translate(
        "<p>Only two limits are used: the ones that meet at the corner to break. Select the corner's edge in the 3D "
        "view and press the arrows to set them. The other two follow from Chamfer Size.</p>"),
    "TurnDrill": translate(
        "<p>Axial Max is where the hole starts and Axial Min how deep it goes. Both are Z positions. The radial "
        "limits are the drill's own and cannot be set.</p>"),
    "TurnPartoff": _CONTAINMENT + translate(
        "<p><b>Axial Max</b> is the back of the finished part and starts at the model's. Axial Min follows from "
        "the width of the blade. The cut runs from Radial Max in to Radial Min; 0 cuts right through.</p>"),
    "TurnThread": _CONTAINMENT + translate(
        "<p>The face on the Thread Face tab sets all four, and they follow the model. Axial Max includes the "
        "run-in and Axial Min is where the thread ends. Type an axial limit only to overrule the face.</p>"),
}

_SPEED = translate(
    "<p>The speed and feed the file is posted with. They belong to the <b>Tool Controller</b>, not to this "
    "operation: a change here changes every operation that uses the same one.</p>")


def operation_tab(operation, variant=""):
    """The help of an operation's own tab, for the setting it is at if that has its own."""
    return OPERATIONS.get(f"{operation}/{variant}", OPERATIONS[operation])


def containment_tab(operation):
    # The drill's two limits and the parting blade's are on the diagrams of their own tabs.
    diagram = {"TurnDrill": "drill", "TurnPartoff": "partoff", "TurnChamfer": "chamfer"}.get(operation, "containment")
    return TabHelp(CONTAINMENT[operation], diagram)


def speed_tab(operation):
    if operation == "TurnThread":
        return TabHelp(_SPEED + translate(
            "<p>A thread is cut at a fixed RPM and advances one pitch per turn, so it has no feed to set. Keep the "
            "speed low enough for the slide to follow: RPM times pitch is its feed per minute.</p>"))
    if operation == "TurnDrill":
        return TabHelp(_SPEED + translate(
            "<p>A drill on the axis turns at a fixed RPM: Constant Surface Speed has no diameter to go by.</p>"))
    return TabHelp(_SPEED + translate(
        "<p>An insert's box gives a surface speed and a feed per revolution. <b>Constant Surface Speed</b> with "
        "<b>Per revolution</b> takes both as they are and suits most turning. <b>Fixed RPM</b> suits a cut at "
        "one diameter.</p>"), "surface_speed")


def tool_tab():
    return TabHelp(translate(
        "<p>The tool for this operation. Everything below the first two fields belongs to the <b>Tool "
        "Controller</b>, which the job keeps once for all operations that use it: a change here changes them all. "
        "For separate settings choose <b>Copy</b> at the bottom of the Tool controller list, then set the copy's "
        "turning speed and feed, and Smallest bore for a bar: they are not copied.</p>"
        "<p>Set speeds and feeds on the Turning Speed and Feed tab instead. It shows the same values in turning "
        "units, and most of the feeds here are for milling.</p>"))


def face_tab():
    return TabHelp(translate(
        "<p>A thread is cut on one plain cylinder of the model: an outside diameter, or a bore. Select it in the "
        "3D view and press <b>Add</b>. Do not model the helix.</p>"
        "<p>The thread needs somewhere to end. Model a relief behind it, deeper than the thread, or turn on Ends "
        "In Material on the Operation tab. A bore that goes right through needs neither.</p>"), "thread_face")
