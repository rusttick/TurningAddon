# SPDX-License-Identifier: LGPL-2.0-or-later
"""The limit a feature of the model gives: how far in or out it reaches, and its two ends along the spindle.

A limit takes the end of the feature that faces it: Axial Min the one nearest the chuck, Radial Max the
largest radius. Sizes come from the geometry, not from the mesh it is displayed with.
"""

import math
from typing import NamedTuple

import Part

SAME = 1e-6  # mm
NEARLY_ROUND = 1e-3  # mm: a spline this close to a circle about the spindle is one; FreeCAD makes some fillets so
LIMITS = ("radialMax", "radialMin", "axialMax", "axialMin")


class Reach(NamedTuple):
    """Where a feature lies, mm. The radii are None when it is not round about the spindle."""

    inner: float | None
    outer: float | None
    back: float
    front: float


def _edge_radii(edge):
    """The smallest and largest radius along an edge, or None for one that is neither round the spindle nor in line."""
    try:
        curve = edge.Curve
    except TypeError:  # an edge shrunk to a point, at a pole
        return (0.0, 0.0) if edge.Length < SAME else None
    ends = [math.hypot(vertex.X, vertex.Y) for vertex in edge.Vertexes]
    if isinstance(curve, Part.Circle) and abs(abs(curve.Axis.z) - 1) < SAME:
        return (curve.Radius, curve.Radius) if math.hypot(curve.Center.x, curve.Center.y) < SAME else None
    box = edge.optimalBoundingBox(False, False)
    if box.ZLength < SAME and not isinstance(curve, Part.Line):
        radii = [math.hypot(point.x, point.y) for point in edge.discretize(24)]
        return (ends[0], ends[0]) if ends and max(radii) - min(radii) < NEARLY_ROUND else None
    if box.YLength < SAME and box.XMin * box.XMax >= -SAME:  # a line of the profile, in the plane it was drawn in
        across = sorted((abs(box.XMin), abs(box.XMax)))
        return across[0], across[1]
    point, along = edge.valueAt(edge.FirstParameter), edge.tangentAt(edge.FirstParameter)
    if isinstance(curve, Part.Line) and abs(point.x * along.y - point.y * along.x) < SAME * max(1.0, *ends):
        return min(ends), max(ends)  # a line that points at the spindle, or runs along it
    return None


def _face_radii(face):
    """The smallest and largest radius of a face turned about the spindle, or None for any other."""
    edges = [_edge_radii(edge) for edge in face.Edges]
    if not edges or None in edges:
        return None
    inner, outer = min(low for low, _ in edges), max(high for _, high in edges)
    if isinstance(face.Surface, Part.Plane):
        if abs(abs(face.Surface.Axis.z) - 1) > SAME:
            return None
        return (0.0 if len(face.Wires) == 1 else inner), outer
    return inner, outer


def reach(feature):
    """Where a point, edge or face of the model lies."""
    if feature.ShapeType == "Vertex":
        radius = math.hypot(feature.X, feature.Y)
        return Reach(radius, radius, feature.Z, feature.Z)
    radii = _edge_radii(feature) if feature.ShapeType == "Edge" else _face_radii(feature)
    box = feature.optimalBoundingBox(False, False)
    return Reach(*(radii or (None, None)), box.ZMin, box.ZMax)


def limit(name, feature):
    """The value a feature gives the limit of that name, mm: a radius or a Z. None when it gives none."""
    if feature.ShapeType not in ("Vertex", "Edge", "Face"):
        return None
    found = reach(feature)
    return {"radialMax": found.outer, "radialMin": found.inner,
            "axialMax": found.front, "axialMin": found.back}[name]
