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
        "On: the tool goes down into them, as far as its shape fits."),
}

FIELDS = {
    "TurnRough": {
        "mode": translate(
            "External cuts the outside of the part, Internal opens out a bore that is already there.\n"
            "Changing it can change the tool: an insert made for one side is not offered for the other."),
        "passOffset": translate(
            "The most that one pass takes, on the radius: 1 mm takes 2 mm off the diameter.\n"
            "Passes between two diameters of the part are made equal, so they are often a little lighter. Keep "
            "it at or above the insert's nose radius."),
        "allowGrooving": translate(
            "On: the insert also goes down into recesses, such as a thread relief, as far as its shape lets it. It "
            "goes in down a ramp and keeps 2 degrees behind its trailing edge.\n"
            "Off: it passes over every recess.\n"
            "A groove that has a Turn Groove operation is left to that one either way."),
    },
    "TurnFace": {
        "passOffset": translate(
            "The most that one pass takes off the end, along Z. The passes are made equal."),
        "stockToLeave": translate(
            "Material left on the face for a later cut. 0 cuts the face to its own Z."),
    },
    "TurnGroove": {
        "passOffset": translate(
            "How far apart the plunges are. No more than the insert's width; three quarters of it is usual, and "
            "what 0 stands for."),
        "stockToLeave": translate(
            "What the plunges leave on the walls and the floor for the last pass, which cleans them.\n"
            "0 leaves that pass out."),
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
            "stops at Stock to leave."),
    },
    "TurnFinish": {
        "mode": translate(
            "External cuts the part's outside, from the middle of its face over its diameters, or the faces on the "
            "Faces tab.\n"
            "Internal cuts the bore, from its mouth to its bottom or out of the back. It needs a boring bar."),
        "leadIn": translate(
            "A straight run at cutting feed before the contour, in the direction the contour starts.\n"
            "It gives the control room to take up nose radius compensation before the tool is on the part. "
            "On the front face it starts past the centre, at a negative X, and the tool is fed to it along Z from in "
            "front of the stock. Beside the part the tool comes in along X first, at feed, this far in front of the cut "
            "or a little more. It is never shorter than 0.5 mm (0.02 in)."),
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
        "peckDepth": translate("The most new depth in one step. Starts at one drill diameter."),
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
        "peckDepth": translate("The most new depth in one step, on the radius."),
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
            "How far in front of Axial Max the thread starts, in pitches. The slide needs that much travel to "
            "come up to speed, or the first threads have the wrong pitch."),
        "runOut": translate(
            "How far the thread runs past the back of the part, in pitches, where the bore goes through.\n"
            "Keep the chuck and any stock behind the part clear of it."),
    },
}

FIELDS["TurnLongThread"] = {
    **FIELDS["TurnThread"],
    "sectionLength": translate(
        "How much of the bar is turned down and threaded at a time. Shorter sections keep the cut nearer the bar "
        "that still stands, and take more tool changes."),
    "depthOfCut": translate("The depth of each roughing pass, on the radius."),
    "roughTool": translate("The insert that roughs each section. It is one of the job's turning tools."),
    "finishTool": translate(
        "The insert that finishes each section to the thread's major diameter. The same one as for roughing "
        "saves a tool change a section."),
}

LIMITS = {
    "radialMax": translate("The farthest from the spindle axis the operation works, as a radius and not a diameter."),
    "radialMin": translate("The nearest to the spindle axis the operation works, as a radius and not a diameter. "
                           "0 is the centre."),
    "axialMax": translate("The Z nearest the tailstock where the operation works. Cutting toward the chuck starts here."),
    "axialMin": translate("The Z nearest the chuck where the operation works. Nothing else keeps the tool off the jaws."),
}
LIMIT_BUTTONS = {
    "radialMax": translate("Take the largest radius of what is selected in the 3D view: a point, an edge or a face."),
    "radialMin": translate("Take the smallest radius of what is selected in the 3D view: a point, an edge or a face."),
    "axialMax": translate("Take the end nearest the tailstock of what is selected in the 3D view: a point, an edge or a "
                          "face. The number is copied: it does not follow the model."),
    "axialMin": translate("Take the end nearest the chuck of what is selected in the 3D view: a point, an edge or a "
                          "face. The number is copied: it does not follow the model."),
}
LIMIT_EXPRESSION = translate("Right-click to set an expression.")

CONTAINMENT_FIELDS = {
    "showContainment": translate(
        "Draw the limits in the 3D view while this tab is open. Drag an edge to move it.\n"
        "The drawing shows where the operation may work, not that the path is safe."),
    "showStock": translate(
        "Draw the outline of the material left after this operation, while this panel is open. A guide only: "
        "a thread is drawn as rings, not as a helix."),
}

TOOL_FIELDS = {
    "tool": translate("The job's tools that suit this operation. Each is a Tool Controller in the job: a tool with "
                      "its number, speed and feed."),
    "speed": translate("The spindle speed this operation is posted with. Change it with Edit Tool Controller."),
    "feed": translate("The feed this operation is posted with. Change it with Edit Tool Controller."),
    "bore": translate("The smallest bore the tool's bar fits into. The operation is refused where the bore leaves "
                      "less room. Change it with Edit Tool Controller."),
    "sharedWith": translate("These operations use the same Tool Controller, so they change with it."),
    "editTool": translate("Change the name, number, speed and feed. Every operation that uses this Tool Controller "
                          "changes."),
    "copyTool": translate(
        "Give this operation a speed and feed of its own: a second Tool Controller for the same tool and number. "
        "The other operations keep the one they have.\n"
        "The lathe sees one tool, so no tool change is posted between them."),
}

CONTROLLER_FIELDS = {
    "tcName": translate("What the job calls it. With two for one tool, say what each is for: T10 rough, T10 finish."),
    "tcNumber": translate("The tool's number on the lathe. Two Tool Controllers may share it when they are for the "
                          "same tool."),
    "smallestBore": translate(
        "The smallest bore diameter the bar fits into, from its catalogue page.\n"
        "An operation is refused where the bore leaves the bar less room than this. 0 means not known: the bar is "
        "not checked, and the posted file says so."),
}

SPEED_FIELDS = {
    "units": translate(
        "Inch: ft/min, in/min and in/rev. Metric: m/min, mm/min and mm/rev.\n"
        "Changing it converts what is shown; the settings stay the same."),
    "spindleMode": translate(
        "Fixed RPM: one speed, whatever the diameter.\n"
        "Constant Surface Speed: the spindle turns faster as the diameter gets smaller, so the metal always "
        "passes the insert at the same speed."),
    "spindleSpeed": translate("The spindle's speed at a fixed RPM. Threads are always cut at this one."),
    "surfaceSpeed": translate(
        "How fast the metal passes the insert: the cutting speed on the insert's box."),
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
    "baseList": translate("The face this operation cuts. Click it to highlight it in the 3D view."),
    "addBase": translate("Use the face selected in the 3D view."),
    "deleteBase": translate("Take the face off this operation."),
}


FACES_FIELDS = {
    "baseList": translate("The faces this operation cuts. Click one to highlight it in the 3D view. With none the whole "
                          "contour is cut."),
    "addBase": translate("Add the faces selected in the 3D view. Hold Ctrl to select several."),
    "deleteBase": translate("Take the faces marked in the list off this operation."),
    "clearBase": translate("Take all the faces off: the whole contour is cut again, the front face included."),
}


THREAD_FACE_FIELDS = {
    "baseList": translate("The faces of this thread. It is cut on the largest cylinder among them, or in a bore on the "
                          "smallest; the others only say how far the tool may go."),
    "addBase": translate("Add the faces selected in the 3D view. Hold Ctrl to select several."),
    "deleteBase": translate("Take the faces marked in the list off this operation."),
    "clearBase": translate("Take all the faces off."),
}


def face_fields(operation):
    """The tooltips of the page that holds an operation's faces."""
    if operation in ("TurnThread", "TurnLongThread"):
        return THREAD_FACE_FIELDS
    return FACES_FIELDS if operation == "TurnFinish" else FACE_FIELDS


def fields(operation):
    """The tooltips of an operation's own tab: {field: text}."""
    return {**COMMON_FIELDS, **FIELDS[operation]}


# ---------------------------------------------------------------------------------------------
# Tabs. An operation's own tab may have a variant, named after the setting that asks for it.

_CANCEL = translate(
    "<p>In the file <b>G40</b> turns the nose radius off once, after the last pass. The ProtoTRAK does not apply the "
    "radius to rapid moves, so the passes between need none. Haas and Fanuc ask for one before the tool goes back from "
    "each pass: for such a control turn on <b>G40 after every pass</b> on the Options tab when you post, or in the "
    "machine's settings.</p>")

OPERATIONS = {
    "TurnRough": TabHelp(translate(
        "<p>Takes the bulk of the material off in straight passes toward the chuck, and leaves <b>Stock to "
        "leave</b> for Turn Finish. The end of the bar is <b>Turn Face</b>'s work.</p>"
        "<p>The file gives each pass as the diameter it cuts, and the control applies the nose radius in "
        "<b>its</b> tool table. Only the insert is checked against the part, <b>not its holder</b>.</p>") + _CANCEL,
        "rough_axial"),
    "TurnRough/Internal": TabHelp(translate(
        "<p>Opens out a bore in straight passes toward the chuck, from the middle outward, and leaves <b>Stock to "
        "leave</b> for Turn Finish. The hole must already be there for the bar to enter: drilled by an operation "
        "before this one, or the stock's own. For a hole made by hand, set Radial Min on the Containment tab to its "
        "radius.</p>"
        "<p>The file gives each pass as the diameter it cuts. The bar is checked against the <b>Smallest bore</b> "
        "of its Tool Controller. Recesses are passed over.</p>") + _CANCEL),
    "TurnFace": TabHelp(translate(
        "<p>Brings the end of the stock down to the part's face, in passes toward the centre. The file gives each "
        "pass as the Z it cuts.</p>"
        "<p>To face down to a shoulder, set Axial Min on the Containment tab to the shoulder's Z. The passes then "
        "stop short of what stands in front of it. Only the insert is checked, <b>not its holder</b>.</p>"), "face"),
    "TurnGroove": TabHelp(translate(
        "<p>Cuts the groove whose floor is chosen on the Groove Face tab: plunges from the middle out, then a pass "
        "down each wall and along the floor.</p>"
        "<p><b>At the lathe:</b> touch off the corner of the insert <b>nearest the chuck</b>, because the file's Z is "
        "for that one. Set the tool's radius to <b>0</b> in the tool table. The ToolBit's Width must be the "
        "insert's real width, or one wall is cut in the wrong place.</p>"), "groove"),
    "TurnGroove/Internal": TabHelp(translate(
        "<p>Cuts the groove in the bore whose floor is chosen on the Groove Face tab: plunges outward from the "
        "middle out, then a pass up each wall and along the floor. <b>Bore the hole first.</b> The tool goes in and "
        "comes out along Z.</p>"
        "<p>The insert is checked against both sides of the bore, and the bar against the <b>Smallest bore</b> of its "
        "Tool Controller. The end of the bar is not checked against the bottom.</p>"
        "<p><b>At the lathe:</b> touch off the corner <b>nearest the chuck</b>, and set the tool's radius to <b>0</b>. "
        "The ToolBit's Width must be the insert's real width.</p>")),
    "TurnProfile/Internal": TabHelp(translate(
        "<p>Follows the shape of the bore in one or more passes, each nearer the wall than the last. FreeCAD "
        "works out the path for the tool's nose, in short straight moves.</p>"
        "<p>For the final size use <b>Turn Finish</b>, which posts the part's true lines and arcs and checks the "
        "bar.</p>")),
    "TurnProfile": TabHelp(translate(
        "<p>Follows the shape of the part in one or more passes, each nearer than the last. FreeCAD works out "
        "the path for the tool's nose, in short straight moves.</p>"
        "<p>For the final size use <b>Turn Finish</b>, which posts the part's true lines and arcs. Turn Profile "
        "suits leaving an even layer after roughing, and finishing a groove.</p>"), "profile"),
    "TurnFinish": TabHelp(translate(
        "<p>One pass to final size along the part's exact outside contour, or only the faces on the <b>Faces</b> "
        "tab, toward the chuck. The file holds the "
        "part's own lines and arcs, and the control offsets them by the nose radius in <b>its</b> tool table. "
        "That radius must equal the ToolBit's TipRadius, or the part comes out the wrong size.</p>"
        "<p>It is refused where the insert cannot reach. To stop before such a place, raise Axial Min on the "
        "Containment tab, or select the faces that it can.</p>"), "finish"),
    "TurnFinish/Internal": TabHelp(translate(
        "<p>One pass to final size along the bore, from its mouth toward the chuck, or only the faces on the "
        "<b>Faces</b> tab. The tool goes in and comes "
        "out along Z. The file holds the part's own lines and arcs, and the control offsets them by the nose "
        "radius in <b>its</b> tool table, which must equal the ToolBit's TipRadius.</p>"
        "<p>The insert is checked against both sides of the bore, and the bar against the <b>Smallest bore</b> of "
        "its Tool Controller. The "
        "end of the bar is not checked against the bottom.</p>"), "finish_bore"),
    "TurnChamfer": TabHelp(translate(
        "<p>Breaks one sharp corner of the model with a 45 degree chamfer. Leave the corner sharp in the model: "
        "a chamfer already drawn there is cut by Turn Finish with the rest of the contour.</p>"
        "<p>The corner is where two limits on the Containment tab meet: Axial Max for <b>Front</b> or Axial Min "
        "for <b>Back</b>, with Radial Max outside or Radial Min in a bore.</p>"), "chamfer"),
    "TurnChamfer/Internal": TabHelp(translate(
        "<p>Breaks one sharp corner of a bore with a 45 degree chamfer. Leave the corner sharp in the model.</p>"
        "<p>The corner is where two limits on the Containment tab meet: Axial Max for <b>Front</b>, the bore's "
        "mouth, or Axial Min for <b>Back</b>, with Radial Min at the bore.</p>")),
    "TurnDrill": TabHelp(translate(
        "<p>Drills on the spindle axis, from Axial Max to Axial Min on the Containment tab. The hole's size is "
        "the drill's. <b>Extra offset</b> decides whether Axial Min is the depth of the point or of the full "
        "diameter; the diagram shows Tool Tip.</p>"
        "<p>It is refused when the hole is deeper than the drill is long.</p>"), "drill"),
    "TurnPartoff": TabHelp(translate(
        "<p>Cuts the finished part off the stock. Axial Max on the Containment tab is the back of the part, and "
        "the blade stays on the chuck side of it. Radial Min is how deep it goes: 0 cuts right through.</p>"
        "<p>At Constant Surface Speed the spindle speeds up as the blade nears the centre, as far as the Tool "
        "Controller's maximum.</p>"), "partoff"),
    "TurnThread": TabHelp(translate(
        "<p>Cuts a straight thread on the outside diameter chosen on the Thread Face tab. The face gives the "
        "major diameter. The size, pitch and class here, with the TipRadius of the threading insert, give the "
        "depth.</p>"
        "<p>The Containment tab says how far the tool may go: <b>Axial Min</b> is where its chuck side stops. Its "
        "tip, and so the thread, stops short of that by what the tool reaches toward the chuck. The line that starts "
        "<b>Thread face</b> says where. The thread runs out there, in a relief or in material alike.</p>"
        "<p><b>Zero the tool on its chuck side:</b> touch that side on the face of the stock and set Z to plus the "
        "tool's reach, which the file's header gives. The file is for the tool's tip.</p>"), "thread_od"),
    "TurnLongThread": TabHelp(translate(
        "<p>For a thread on a part too long and thin to turn in one go. The bar is roughed and finished one "
        "<b>Section length</b> at a time, and after each section the thread is cut from its start as far as that "
        "section, short of the bar that still stands. So what is cut is never far from bar at its full size.</p>"
        "<p>The thread is set here as in Turn Thread. The steps are operations of their own in the job, under this "
        "one in the tree: a Turn Rough and a Turn Finish for each section and a Turn Thread for each but the last. "
        "This operation is the last thread, to its end. Change the steps here, not in their own panels.</p>"
        "<p>Every one of the threads starts at the same Z and speed, and the control cuts each in the groove of the "
        "one before. <b>Do not change or override the spindle speed between the threads.</b> The threading tool is "
        "taken out and put back for every section: what it is off by along Z when it comes back, it takes off one "
        "flank.</p>"), "thread_od"),
    "TurnThread/Internal": TabHelp(translate(
        "<p>Cuts a straight thread in the bore chosen on the Thread Face tab. The bore is the minor diameter, "
        "so bore it to size first. The size, pitch and class here, with the TipRadius of the threading insert, "
        "give how far out the thread is cut.</p>"
        "<p><b>Axial Min</b> on the Containment tab is where the tool's chuck side stops; its tip stops short of "
        "that by the tool's reach. Where the bore goes through, the thread runs past the back of the part by "
        "<b>Run-out</b>, and the tool farther.</p>"),
        "thread_id"),
}

_CONTAINMENT = translate(
    "<p>The box this operation may work in. <b>Radial</b> limits are radii, not diameters. <b>Axial</b> limits "
    "are Z positions: Axial Max faces the tailstock and Axial Min the chuck.</p>"
    "<p>To stop at a feature, click it in the 3D view and press the arrow beside a limit. Each limit takes the end of "
    "the feature that faces it.</p>")
_CHUCK = translate(
    "<p>Axial Min starts at the back of the stock, which is usually inside the chuck. Raise it until the tool "
    "stays clear of the jaws: nothing else checks that.</p>")

CONTAINMENT = {
    "TurnRough": _CONTAINMENT + translate(
        "<p>The limits are for the tip of the tool: it cuts up to them and no farther.</p>") + _CHUCK,
    "TurnFace": _CONTAINMENT + translate(
        "<p>Axial Min is the face to cut, and starts at the part's. Radial Min keeps the tool off something in the "
        "middle; 0 faces to the centre.</p>"),
    "TurnGroove": translate(
        "<p>The face chosen on the Groove Face tab gives all four limits, and they follow the model. <b>Radial</b> "
        "limits are radii: the groove's edge and its floor. <b>Axial</b> limits are the Z of its walls.</p>"),
    "TurnProfile": _CONTAINMENT + translate("<p>The limits hold the centre of the tool's nose.</p>") + _CHUCK,
    "TurnFinish": _CONTAINMENT + translate(
        "<p>Only what lies inside the box is cut, of the faces on the Faces tab too. With no faces there it must be one "
        "unbroken stretch: to finish on both sides of a groove, select the faces.</p>") + _CHUCK,
    "TurnChamfer": translate(
        "<p>The two limits that meet at the corner to break. <b>Radial</b> limits are radii, not diameters, and "
        "<b>axial</b> limits are Z positions. Select the corner's edge in the 3D view and press the arrows to set "
        "them both.</p>"
        "<p>Which two they are follows from Machining Mode and Chamfer Position on the Operation tab.</p>"),
    "TurnDrill": translate(
        "<p>Axial Max is where the hole starts and Axial Min how deep it goes. Both are Z positions. The drill "
        "gives the hole its diameter.</p>"),
    "TurnPartoff": translate(
        "<p><b>Axial Max</b> is the Z of the back of the finished part, and starts at the model's. The blade cuts on "
        "the chuck side of it.</p>"
        "<p>The cut runs from Radial Max in to Radial Min. Both are radii, not diameters; a Radial Min of 0 cuts "
        "right through.</p>"),
    "TurnThread": translate(
        "<p>How far the tool may go, as Z positions. They start as the front and the back of the faces on the Thread "
        "Face tab and follow the model; type a value to overrule them.</p>"
        "<p><b>Axial Min</b> is where the tool's chuck side stops. The thread ends in front of it by what the tool "
        "reaches toward the chuck from its tip. Beside a shoulder it starts out 0.1 mm in front of the shoulder. "
        "Nothing may stand above the thread face between Axial Min and the start: the operation is refused if the "
        "part or the stock does.</p>"
        "<p>The thread starts the Run-in in front of <b>Axial Max</b>.</p>"),
}

CONTAINMENT["TurnLongThread"] = CONTAINMENT["TurnThread"]


def operation_tab(operation, variant=""):
    """The help of an operation's own tab, for the setting it is at if that has its own."""
    return OPERATIONS.get(f"{operation}/{variant}", OPERATIONS[operation])


def containment_tab(operation):
    # The drill's two limits and the parting blade's are on the diagrams of their own tabs.
    diagram = {"TurnDrill": "drill", "TurnPartoff": "partoff", "TurnChamfer": "chamfer",
               "TurnThread": "", "TurnLongThread": "", "TurnGroove": "groove",
               "TurnFace": "face"}.get(operation, "containment")
    return TabHelp(CONTAINMENT[operation], diagram)


def controller_editor(needs):
    """The help of the Tool Controller editor, for what its operations need: see PathTurnController.Needs."""
    if not needs.feed:
        return TabHelp(translate(
            "<p>A thread advances one pitch per turn of the spindle, so it has no feed to set. Keep the speed low "
            "enough for the slide to follow: RPM times pitch is how far it moves in a minute.</p>"))
    if not needs.surface_speed:
        return TabHelp(translate(
            "<p>A drill on the spindle axis turns at a fixed speed. Work it out from the drill's diameter.</p>"))
    return TabHelp(translate(
        "<p>An insert's box gives a surface speed and a feed per revolution. <b>Constant Surface Speed</b> with "
        "<b>Per revolution</b> takes both as they are and suits most turning. <b>Fixed RPM</b> suits a cut at "
        "one diameter.</p>"), "surface_speed")


def tool_tab(shared=False):
    """The help of the Tool tab. `shared`: other operations use the tool too, so it can be copied."""
    text = translate(
        "<p>The tool and the speeds this operation is posted with. They are kept in the job as a <b>Tool "
        "Controller</b>, which several operations can share; it is also in the job's tree, under Tools.</p>")
    if shared:
        text += translate(
            "<p>To rough and finish with one insert at different speeds, press <b>Copy for This Operation</b>.</p>")
    return TabHelp(text)


def face_tab(operation="TurnThread"):
    """The help of the page that holds an operation's face or faces."""
    if operation == "TurnFinish":
        return TabHelp(translate(
            "<p>Select the faces to cut in the 3D view and press <b>Add Faces</b>. Those are cut and no others. "
            "With none here the whole contour is cut, the front face included.</p>"
            "<p>Neighbouring faces are cut in one go. The others are each a cut of their own, with the tool going "
            "out and round between them.</p>"
            "<p>Beside a shoulder that is not selected the cut stops where the nose touches it. Roughing should have "
            "been there first: a rapid through material that is still there is refused.</p>"), "finish")
    if operation == "TurnGroove":
        return TabHelp(translate(
            "<p>Select the floor of the groove in the 3D view, the diameter at its bottom, and press <b>Use "
            "Selected Face</b>. The floor gives the groove its size, its walls and its depth.</p>"
            "<p>The groove must be modelled, with a wall on both sides, in an outside diameter or in a bore. One "
            "operation cuts one groove. After adding it, recompute Turn Rough: it then leaves this groove alone.</p>"), "groove")
    return TabHelp(translate(
        "<p>A thread is cut on a plain cylinder of the model: an outside diameter, or a bore. Select it in the 3D "
        "view and press <b>Add Faces</b>. The model stays plain: a helix is never modelled.</p>"
        "<p>The faces give the limits. To let the tool run on into a relief, add the relief's faces as well: the "
        "thread stays on the largest cylinder, or in a bore on the smallest, and the others only stretch how far the "
        "tool may go. With the cylinder alone the tool stops at its end, and the thread a tool's reach in front of "
        "that.</p>"), "thread_face")
