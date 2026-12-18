# SPDX-License-Identifier: LGPL-2.0-or-later
"""From a turned solid to its exact contours.

The solid is cut with the XZ half-plane. Every edge of that section becomes one line or one
arc; a B-spline that is really a line or an arc (FreeCAD's fillets and chamfers on cones) is
recognised as such, and anything else is refused. Nothing is approximated.
"""

import math
import re

import FreeCAD
import Part

from protolathe.contour import Arc, ContourError, Line, Point
from protolathe.profile import join_same, split_loop

FIT = 1e-4  # mm: a curve within this of a line or circle is that line or circle
SYMMETRY = 1e-3  # mm: a surface that turns onto itself about Z within this is a turned surface
JOINED = 1e-4  # mm: section edges closer than this share a vertex (the kernel's vertices are that loose)
STAGE = "Turn an earlier stage of the part: a SubShapeBinder on its last turned feature."


class SectionError(ValueError):
    """The solid cannot be turned as modelled. The message names the place."""


def _length(value):
    return FreeCAD.Units.Quantity(value, FreeCAD.Units.Length).UserString


def where(x, z):
    return f"Z {_length(z)}" if x < 0.005 else f"diameter {_length(2 * x)}, Z {_length(z)}"


def is_turned(face):
    """True when the face's surface is a surface of revolution about the Z axis."""
    surface = face.Surface
    u0, u1, v0, v1 = face.ParameterRange
    try:
        for along_u, along_v in ((0.31, 0.37), (0.63, 0.71), (0.5, 0.18)):
            point = surface.value(u0 + along_u * (u1 - u0), v0 + along_v * (v1 - v0))
            for degrees in (37.0, 113.0):
                turned = FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), degrees).multVec(point)
                if surface.projectPoint(turned, "LowerDistance") > SYMMETRY:
                    return False
    except (Part.OCCError, RuntimeError, ValueError):
        return False
    return True


def _feature(shape, index, document):
    """Label of the feature that made face `index`, read from the face's mapped name, or None."""
    if document is None:
        return None
    try:
        tag = re.search(r":H(-?[0-9a-f]+)", shape.getElementMappedName(f"Face{index}"))
        made_by = abs(int(tag.group(1), 16))
    except (AttributeError, RuntimeError, ValueError, Part.OCCError):
        return None
    return next((obj.Label for obj in document.Objects if obj.ID == made_by), None)


def _check_turned(shape, document):
    for index, face in enumerate(shape.Faces, 1):
        if is_turned(face):
            continue
        centre = face.CenterOfMass
        feature = _feature(shape, index, document)
        what = f"{feature} has a face" if feature else "A face"
        raise SectionError(
            f"{what} that is not turned about the Z axis, near "
            f"{where(math.hypot(centre.x, centre.y), centre.z)}. {STAGE}")


def _segment(edge, start, end):
    """One section edge as a Line or an Arc from start to end."""
    first, last = edge.FirstParameter, edge.LastParameter
    samples = [edge.valueAt(first + (last - first) * i / 16) for i in range(17)]
    begin = FreeCAD.Vector(start.x, 0, start.z)
    if samples[-1].distanceToPoint(begin) < samples[0].distanceToPoint(begin):
        samples.reverse()
    middle = Point(samples[8].x, samples[8].z)
    curve = edge.Curve
    if isinstance(curve, Part.Line):
        return Line(start, end)
    if isinstance(curve, Part.Circle):
        return Arc.through(start, middle, end)
    chord = samples[-1] - samples[0]
    if max(point.distanceToLine(samples[0], chord) for point in samples) <= FIT:
        return Line(start, end)
    try:
        arc = Arc.through(start, middle, end)
    except ContourError:
        arc = None
    if arc and all(abs(math.hypot(p.x - arc.centre.x, p.z - arc.centre.z) - arc.radius) <= FIT for p in samples):
        return arc
    raise SectionError(
        f"The edge from {where(start.x, start.z)} to {where(end.x, end.z)} is a "
        f"{type(curve).__name__}, not a line or an arc.")


def _loop(wire):
    """The wire's edges as connected segments, in order round the outline."""
    ends = []
    for edge in wire.OrderedEdges:
        if edge.isClosed():
            raise SectionError("The section has a closed circle with nothing joined to it.")
        a, b = edge.valueAt(edge.FirstParameter), edge.valueAt(edge.LastParameter)
        if max(abs(a.y), abs(b.y)) > JOINED:
            raise SectionError("The section left the XZ plane.")
        ends.append((edge, Point(a.x, a.z), Point(b.x, b.z)))
    if len(ends) < 3:
        raise SectionError("The section has fewer than three edges.")

    def near(p, q):
        return math.hypot(p.x - q.x, p.z - q.z) <= JOINED

    # Direct each edge so that it starts where the one before it ends.
    _, a, b = ends[0]
    at = b if near(b, ends[1][1]) or near(b, ends[1][2]) else a
    segments = []
    for index, (edge, a, b) in enumerate(ends):
        if index == 0:
            start, end = (a, b) if at is b else (b, a)
        elif near(a, at):
            start, end = at, b
        elif near(b, at):
            start, end = at, a
        else:
            raise SectionError(f"The section is open near {where(at.x, at.z)}.")
        segments.append(_segment(edge, start, end))
        at = end
    if not near(at, segments[0].start):
        raise SectionError(f"The section is open near {where(at.x, at.z)}.")
    segments[-1] = _segment(ends[-1][0], segments[-1].start, segments[0].start)
    return segments


def turned_outline(shape, chord=0.005):
    """The whole section of a turned solid, holes and steps included, as (radius, z) points round it.

    For a stock, which may be any turned body: its curves are followed in chords, none farther than `chord` from
    its curve, so nothing has to be a line or an arc. SectionError when the body is not one valid solid turned
    about the Z axis, or when its section is not one outline: a body with a closed cavity in it.
    """
    if shape.isNull() or not shape.isValid() or len(shape.Solids) != 1:
        raise SectionError("Turning needs one valid solid.")
    if not all(is_turned(face) for face in shape.Faces):
        raise SectionError("The body is not turned about the Z axis.")
    box = shape.BoundBox
    reach = math.hypot(max(abs(box.XMin), abs(box.XMax)), max(abs(box.YMin), abs(box.YMax))) + 1
    half_plane = Part.makePlane(
        box.ZLength + 2, reach, FreeCAD.Vector(0, 0, box.ZMin - 1), FreeCAD.Vector(0, 1, 0))
    section = shape.common(half_plane)
    if len(section.Faces) != 1 or len(section.Faces[0].Wires) != 1:
        raise SectionError("The body's section is not one outline.")
    edges = [[(max(point.x, 0.0), point.z) for point in edge.discretize(Deflection=chord)]
             for edge in section.Faces[0].OuterWire.OrderedEdges]
    if len(edges) > 1:  # the first is turned to end where the second begins, and each after it to follow on
        first, second = edges[0], edges[1]
        if min(math.dist(first[0], second[0]), math.dist(first[0], second[-1])) < min(
                math.dist(first[-1], second[0]), math.dist(first[-1], second[-1])):
            first.reverse()
    points = []
    for found in edges:
        if points and math.dist(found[-1], points[-1]) < math.dist(found[0], points[-1]):
            found.reverse()
        points += [point for point in found if not points or math.dist(point, points[-1]) > JOINED]
    if len(points) > 2 and math.dist(points[0], points[-1]) <= JOINED:
        points.pop()
    return points


def turned_profile(shape, document=None, joined=True):
    """The outside and inside contours of a turned solid, as a protolathe Profile.

    Neighbours on one line or circle are one segment, unless `joined` is off: then every segment lies on
    one face of the solid.

    The solid must be one valid solid, turned about the Z axis: every face a surface of
    revolution about it. Give the document to have a refusal name the feature at fault.
    """
    if shape.isNull() or not shape.isValid() or len(shape.Solids) != 1:
        raise SectionError("Turning needs one valid solid.")
    _check_turned(shape, document)
    box = shape.BoundBox
    reach = math.hypot(max(abs(box.XMin), abs(box.XMax)), max(abs(box.YMin), abs(box.YMax))) + 1
    half_plane = Part.makePlane(
        box.ZLength + 2, reach, FreeCAD.Vector(0, 0, box.ZMin - 1), FreeCAD.Vector(0, 1, 0))
    section = shape.common(half_plane)
    if len(section.Faces) != 1 or len(section.Faces[0].Wires) != 1:
        raise SectionError(
            f"The section is in {len(section.Faces)} pieces with "
            f"{sum(len(face.Wires) for face in section.Faces)} outlines; a turned part has one of each.")
    try:
        loop = _loop(section.Faces[0].OuterWire)
        return split_loop(join_same(loop, closed=True) if joined else loop)
    except ContourError as error:
        raise SectionError(str(error)) from error


def lies_on(segment, face):
    """True when a segment of the shape's unjoined profile is the section of that face.

    The face is asked at its own side of the spindle axis, so one that does not go all the way round counts.
    """
    middle, centre = segment.middle, face.CenterOfMass
    angle = math.atan2(centre.y, centre.x)
    point = Part.Vertex(middle.x * math.cos(angle), middle.x * math.sin(angle), middle.z)
    return point.distToShape(face)[0] <= 2 * FIT
