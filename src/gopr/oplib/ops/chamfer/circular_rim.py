"""Exact equal-setback bevel for a complete planar/conical circular rim.

OCC's rolling chamfer may produce unoriented faces where a circular rim touches
polygon sides. This construction removes the same local conical wedge and
retains Boolean history. It is not applicable to partial arcs, tooth edges,
nonconical flanks, unequal setbacks, or an unspecified measurement plane.
"""

import math
from ...errors import LibraryError


def algorithm(part, selections, p):
    if p["angle"] != 45:
        return None
    import cadquery as cq
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface

    groups = []
    for selection in selections:
        if isinstance(selection, (tuple, list)):
            return None
        edge = selection
        if edge.geomType() != "CIRCLE":
            return None
        adjacent = [
            face for face in part.Faces() if any(edge.isSame(e) for e in face.Edges())
        ]
        planes = [face for face in adjacent if face.geomType() == "PLANE"]
        cones = [face for face in adjacent if face.geomType() == "CONE"]
        if len(adjacent) != 2 or len(planes) != 1 or len(cones) != 1:
            return None
        circle = BRepAdaptor_Curve(edge.wrapped).Circle()
        point = circle.Location()
        center = cq.Vector(point.X(), point.Y(), point.Z())
        radius = circle.Radius()
        radial = (edge.positionAt(0.5) - center).normalized()
        if cones[0].normalAt(edge.positionAt(0.5)).dot(radial) <= 0:
            return None
        inward = planes[0].normalAt().multiply(-1)
        cone = BRepAdaptor_Surface(cones[0].wrapped).Cone()
        apex = cone.Apex()
        axis = cone.Axis().Direction()
        axis = cq.Vector(axis.X(), axis.Y(), axis.Z())
        apex = cq.Vector(apex.X(), apex.Y(), apex.Z())
        if abs(abs(axis.dot(inward)) - 1) > 1e-7:
            return None
        axial = (center - apex).dot(axis)
        slope = (
            math.copysign(1, axial) * axis.dot(inward) * math.tan(abs(cone.SemiAngle()))
        )
        if slope <= 0:
            return None  # only convex expanding flanks into the part
        beta = math.atan(1 / slope)
        depth = p["c"] * math.sin(beta)
        available = max(
            (vertex.Center() - center).dot(inward) for vertex in cones[0].Vertices()
        )
        if p["c"] >= radius or depth >= available - 1e-7:
            return None
        group = next(
            (
                g
                for g in groups
                if (g["center"] - center).Length < 1e-7
                and abs(g["radius"] - radius) < 1e-7
                and (g["inward"] - inward).Length < 1e-7
            ),
            None,
        )
        if group is None:
            group = dict(
                center=center, radius=radius, inward=inward, beta=beta, edges=[]
            )
            groups.append(group)
        if abs(group["beta"] - beta) > 1e-7:
            return None
        if any(edge.isSame(old) for old in group["edges"]):
            return None
        group["edges"].append(edge)
    if not groups:
        return None
    for group in groups:
        if (
            abs(sum(e.Length() for e in group["edges"]) - 2 * math.pi * group["radius"])
            > 1e-6
        ):
            return None
    return CircularRim(part, groups, p["c"])


class CircularRim:
    """Native-algorithm protocol consumed by build.finish_modifier."""

    def __init__(self, part, groups, c):
        self.part = part
        self.groups = groups
        self.c = c
        self.done = False

    def Build(self):
        import cadquery as cq
        from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCP.BRepTools import BRepTools_History

        self.history = BRepTools_History()
        current = self.part
        for group in self.groups:
            c = self.c
            R = group["radius"]
            beta = group["beta"]
            center = group["center"]
            axis = group["inward"]
            depth = c * math.sin(beta)
            outer = R + c * math.cos(beta)
            cone = cq.Solid.makeCone(R - c, outer, depth, center, axis)
            coneface = next(face for face in cone.Faces() if face.geomType() == "CONE")
            cylinder = cq.Solid.makeCylinder(outer, depth, center, axis)
            tool_builder = BRepAlgoAPI_Cut(cylinder.wrapped, cone.wrapped)
            tool_builder.Build()
            if not tool_builder.IsDone():
                raise LibraryError(
                    "chamfer.rim", "completed local wedge construction", None
                )
            tool = cq.Shape.cast(tool_builder.Shape())
            tool_faces = [
                face
                for face in tool.Faces()
                if face.isSame(coneface)
                or any(
                    face.wrapped.IsSame(target)
                    for target in tool_builder.Modified(coneface.wrapped)
                )
            ]
            if not tool_faces:
                raise LibraryError(
                    "chamfer.rim.source", "constructor history for wedge surface", None
                )
            cut = BRepAlgoAPI_Cut(current.wrapped, tool.wrapped)
            cut.Build()
            if not cut.IsDone():
                raise LibraryError("chamfer.rim", "completed equal-setback cut", None)
            result = cq.Shape.cast(cut.Shape())
            if not result.isValid() or len(result.Solids()) != 1:
                raise LibraryError("chamfer.rim", "one valid solid", None)
            if current.Volume() - result.Volume() <= 0:
                raise LibraryError(
                    "chamfer.rim", "positive material removal at selected rim", None
                )
            self.history.Merge(cut.History())
            generated = []
            for face in tool_faces:
                candidates = [
                    face.wrapped,
                    *cut.Modified(face.wrapped),
                    *cut.Generated(face.wrapped),
                ]
                for out in result.Faces():
                    if any(
                        out.wrapped.IsSame(target) for target in candidates
                    ) and not any(out.isSame(old) for old in generated):
                        generated.append(out)
            if not generated:
                raise LibraryError(
                    "chamfer.rim.source", "Boolean history for bevel faces", None
                )
            for edge in group["edges"]:
                for face in generated:
                    self.history.AddGenerated(edge.wrapped, face.wrapped)
            current = result
        self.result = current
        self.done = True

    def IsDone(self):
        return self.done

    def Shape(self):
        return self.result.wrapped

    def Modified(self, shape):
        return self.history.Modified(shape)

    def Generated(self, shape):
        return self.history.Generated(shape)

    def IsDeleted(self, shape):
        return self.history.IsRemoved(shape)
