"""Metric basic-profile screw tool; original shallow triangular cutter is frozen."""

import math
from gopr.vec import Axis, Plane, CylFace
from ...errors import LibraryError
from .._common import parameters, cad_boundary


def validate(p):
    p = parameters("thread", p)
    height = 5 * math.sqrt(3) * p["pitch"] / 16
    if p["side"] == "external" and p["radius"] <= height:
        raise LibraryError(
            "thread.params.radius",
            "radius > basic radial thread height",
            p["radius"],
            [f"radius > {height}"],
        )
    return p


def _profile(p):
    r, P = p["radius"], p["pitch"]
    h = 5 * math.sqrt(3) * P / 16
    if p["side"] == "external":
        return r - h, r, P / 4, 7 * P / 8
    return r, r + h, 3 * P / 4, P / 8


def ports(p):
    p = validate(p)
    r0, r1, _, _ = _profile(p)
    external = p["side"] == "external"
    return {
        "axis": Axis((0, 0, 0), (0, 0, 1)),
        "root": CylFace(
            (0, 0, 0), (0, 0, 1), r0 if external else r1, 0, p["length"], external
        ),
        "start": Plane((0, 0, 0), (0, 0, 1), (1, 0, 0), (0, 1, 0)),
        "end": Plane((0, 0, p["length"]), (0, 0, -1), (1, 0, 0), (0, -1, 0)),
    }


def _support(phi, r0, r1, w0, w1, pitch, length):
    """Exact support candidates for the radially linear helical profile.

    At radius r the allowed angular interval is [-pi*w/P, 2*pi*L/P+pi*w/P].
    Extrema on either endpoint curve solve cos(t)-(t-A)*sin(t)=0. There is
    at most one root between consecutive multiples of pi (cot(t)=t-A).
    """
    tau = 2 * math.pi
    values = []
    lo, hi = -math.pi * w1 / pitch, tau * length / pitch + math.pi * w1 / pitch
    if math.ceil((lo - phi) / tau) <= math.floor((hi - phi) / tau):
        values.append(r1)
    slope = (w1 - w0) / (r1 - r0)
    intercept = w0 - slope * r0
    for sign, offset in [(-1, 0), (1, tau * length / pitch)]:
        a = offset + sign * math.pi * intercept / pitch - phi
        b = sign * math.pi * slope / pitch
        values.extend(r * math.cos(a + b * r) for r in (r0, r1))
        low, high = sorted((a + b * r0, a + b * r1))
        cuts = (
            [low]
            + [
                k * math.pi
                for k in range(math.floor(low / math.pi) + 1, math.ceil(high / math.pi))
            ]
            + [high]
        )

        def derivative(t):
            return math.cos(t) - (t - a) * math.sin(t)

        for left, right in zip(cuts, cuts[1:]):
            gl, gr = derivative(left), derivative(right)
            if gl * gr >= 0:
                continue
            for _ in range(55):
                mid = (left + right) / 2
                gm = derivative(mid)
                if gl * gm > 0:
                    left, gl = mid, gm
                else:
                    right = mid
            t = (left + right) / 2
            r = (t - a) / b
            values.append(r * math.cos(t))
    return max(values)


def bbox(p):
    p = validate(p)
    r0, r1, w0, w1 = _profile(p)
    L, P = p["length"], p["pitch"]
    if L >= P:
        return (-r1, -r1, 0), (r1, r1, L)
    support = lambda phi: _support(phi, r0, r1, w0, w1, P, L)
    return (-support(math.pi), -support(3 * math.pi / 2), 0), (
        support(0),
        support(math.pi / 2),
        L,
    )


def _turn(r0, r1, w0, w1, pitch, *, with_surfaces=False):
    """One turn with exact cylindrical truncation faces and ruled flanks.

    A pipe approximates even its nominal cylindrical boundaries. Keeping those
    boundaries analytic lets the cutter share the host's exact cylindrical
    surface, including at small root radii.
    """
    import cadquery as cq
    from OCP.Geom import Geom_CylindricalSurface
    from OCP.GCE2d import GCE2d_MakeSegment
    from OCP.gp import gp_Ax3, gp_Pnt, gp_Dir, gp_Pnt2d
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace
    from OCP.BRepLib import BRepLib

    faces = []
    rails = []
    for radius, width in ((r0, w0), (r1, w1)):
        surface = Geom_CylindricalSurface(
            gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), radius
        )
        uv = [
            (0, -width / 2),
            (2 * math.pi, pitch - width / 2),
            (2 * math.pi, pitch + width / 2),
            (0, width / 2),
        ]
        edges = []
        for start, end in zip(uv, uv[1:] + uv[:1]):
            curve = GCE2d_MakeSegment(gp_Pnt2d(*start), gp_Pnt2d(*end)).Value()
            edge = BRepBuilderAPI_MakeEdge(curve, surface).Edge()
            BRepLib.BuildCurves3d_s(edge, 1e-9, MaxSegment=2000)
            edges.append(cq.Edge(edge))
        wire = cq.Wire.assembleEdges(edges)
        faces.append(
            cq.Face(BRepBuilderAPI_MakeFace(surface, wire.wrapped, True).Face())
        )
        # Give both flank rails the same angular orientation.
        rails.append((edges[0], cq.Edge(edges[2].wrapped.Reversed())))
    faces.extend(cq.Face.makeRuledSurface(rails[0][i], rails[1][i]) for i in (0, 1))
    for z in (0, pitch):
        wire = cq.Wire.makePolygon(
            [
                cq.Vector(r0, 0, z - w0 / 2),
                cq.Vector(r1, 0, z - w1 / 2),
                cq.Vector(r1, 0, z + w1 / 2),
                cq.Vector(r0, 0, z + w0 / 2),
            ],
            close=True,
        )
        faces.append(cq.Face.makeFromWires(wire))
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing

    sewing = BRepBuilderAPI_Sewing()
    for face in faces:
        sewing.Add(face.wrapped)
    sewing.Perform()
    solid = cq.Solid.makeSolid(cq.Shell(sewing.SewedShape()))
    if not with_surfaces:
        return solid
    cylinders = []
    for face in faces[:2]:
        native = (
            sewing.Modified(face.wrapped)
            if sewing.IsModified(face.wrapped)
            else face.wrapped
        )
        actual = cq.Shape.cast(native).Faces()
        if not actual or any(
            not any(f.isSame(a) for a in solid.Faces()) for f in actual
        ):
            raise LibraryError(
                "thread.root", "cylindrical constructor faces retained by sewing", None
            )
        cylinders.append(tuple(actual))
    return solid, cylinders


@cad_boundary("thread")
def make_with_ports(p):
    """Expose actual clipping caps; surviving faces follow Boolean history."""
    p = validate(p)
    r0, r1, w0, w1 = _profile(p)
    P, L = p["pitch"], p["length"]
    import cadquery as cq
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Fuse
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.TopTools import TopTools_ListOfShape
    from OCP.gp import gp_Pnt, gp_Trsf, gp_Vec
    from .._common import InternalFace, inherited_ports

    turn, cylinders = _turn(r0, r1, w0, w1, P, with_surfaces=True)
    root = cylinders[0 if p["side"] == "external" else 1]
    pieces = []
    origins = []
    for i in range(-1, math.ceil(L / P) + 1):
        transform = gp_Trsf()
        transform.SetTranslation(gp_Vec(0, 0, i * P))
        moved = BRepBuilderAPI_Transform(turn.wrapped, transform, True)
        piece = cq.Shape.cast(moved.Shape())
        pieces.append(piece)
        root_faces = tuple(cq.Face(moved.ModifiedShape(face.wrapped)) for face in root)
        origins.append(
            {
                "root": root_faces,
                InternalFace("helical_cut_boundary"): tuple(
                    face
                    for face in piece.Faces()
                    if not any(face.isSame(r) for r in root_faces)
                ),
            }
        )
    arguments = TopTools_ListOfShape()
    arguments.Append(pieces[0].wrapped)
    tools = TopTools_ListOfShape()
    for piece in pieces[1:]:
        tools.Append(piece.wrapped)
    fuse = BRepAlgoAPI_Fuse()
    fuse.SetArguments(arguments)
    fuse.SetTools(tools)
    fuse.SetRunParallel(True)
    fuse.Build()
    body = cq.Shape.cast(fuse.Shape())
    body_ports = inherited_ports(body, fuse, *origins)
    clip = BRepPrimAPI_MakeBox(gp_Pnt(-2 * r1, -2 * r1, 0), 4 * r1, 4 * r1, L)
    algorithm = BRepAlgoAPI_Common(body.wrapped, clip.Shape())
    algorithm.Build()
    result = cq.Shape.cast(algorithm.Shape())
    if not result.isValid() or len(result.Solids()) != 1:
        raise LibraryError(
            "thread.make",
            "one valid clipped helical solid",
            {"valid": result.isValid(), "solids": len(result.Solids())},
        )
    caps = {"start": (cq.Face(clip.BottomFace()),), "end": (cq.Face(clip.TopFace()),)}
    return result, inherited_ports(result, algorithm, body_ports, caps)


def make(p):
    return make_with_ports(p)[0]
