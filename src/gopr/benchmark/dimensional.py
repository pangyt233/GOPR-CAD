"""Construction-independent B-rep checks for MHCAD300-NL.

Every predicate reads only the final solid: analytic faces (plane, cylinder,
cone, torus), point classification along lines/circles/rays, and extents.
Nothing depends on a reference model, a feature tree or a face index, and the
part may be in any pose: axes and ends are located from the geometry itself.

Argument convention: a number means "nominal, +-tol" (default LIN mm or ANG deg);
a two-element list [lo, hi] means an inclusive range. A dict with min and/or
max states only those bounds; absent bounds impose no invented design limit.
"""
from __future__ import annotations

import json
import math

import cadquery as cq
import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepGProp import BRepGProp
from OCP.BRepTools import BRepTools
from OCP.Bnd import Bnd_Box, Bnd_OBB
from OCP.GProp import GProp_GProps
from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_Torus
from OCP.TopAbs import TopAbs_IN, TopAbs_REVERSED
from OCP.BRepIntCurveSurface import BRepIntCurveSurface_Inter
from OCP.Geom import Geom_Circle, Geom_Line
from OCP.GeomAdaptor import GeomAdaptor_Curve
from OCP.gp import gp_Ax2, gp_Ax3, gp_Circ, gp_Dir, gp_Lin, gp_Pnt, gp_Trsf, gp_Vec

LIN = 0.01                      # mm, default linear tolerance
ANG = 0.1                       # deg, default angular tolerance
PAR = math.sin(math.radians(0.05))


class CheckError(Exception):
    """A required geometric entity was not found; the check fails with this reason."""


# ---------------------------------------------------------------- numbers --
def within(x, spec, tol=LIN):
    if isinstance(spec, dict):
        if not spec or set(spec) - {"min", "max"}:
            raise CheckError(f"invalid numeric bounds: {spec}")
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
               for v in spec.values()):
            raise CheckError(f"nonfinite or nonnumeric bound: {spec}")
        if "min" in spec and "max" in spec and spec["min"] > spec["max"]:
            raise CheckError(f"reversed numeric bounds: {spec}")
        return ("min" not in spec or x >= spec["min"] - 1e-9) and (
            "max" not in spec or x <= spec["max"] + 1e-9)
    if isinstance(spec, (list, tuple)):
        return spec[0] - 1e-9 <= x <= spec[1] + 1e-9
    return abs(x - spec) <= tol + 1e-9


def _v(p):
    return np.array([p.X(), p.Y(), p.Z()], dtype=float)


def _unit(a):
    return a / np.linalg.norm(a)


def line_dist(p, d, q):
    return float(np.linalg.norm(np.cross(q - p, d)))


def lines_dist(p1, d1, p2, d2):
    n = np.cross(d1, d2)
    if np.linalg.norm(n) < 1e-9:
        return line_dist(p1, d1, p2)
    return float(abs(np.dot(p2 - p1, _unit(n))))


def parallel(d1, d2):
    return np.linalg.norm(np.cross(d1, d2)) < math.sin(math.radians(ANG))


class Axis:
    def __init__(self, loc, d):
        self.d = _unit(np.asarray(d, float))
        loc = np.asarray(loc, float)
        self.p = loc - np.dot(loc, self.d) * self.d      # canonical point: foot of origin
        ref = np.array([1.0, 0, 0]) if abs(self.d[0]) < 0.9 else np.array([0, 1.0, 0])
        self.u = _unit(ref - np.dot(ref, self.d) * self.d)
        self.v = np.cross(self.d, self.u)               # (u, v, d) right-handed

    def t(self, x):
        return float(np.dot(np.asarray(x) - self.p, self.d))

    def r(self, x):
        return line_dist(self.p, self.d, np.asarray(x))

    def coaxial(self, loc, d):
        return parallel(self.d, d) and line_dist(self.p, self.d, np.asarray(loc)) <= LIN

    def point(self, t, r=0.0, theta=0.0):
        return self.p + t * self.d + r * (math.cos(theta) * self.u + math.sin(theta) * self.v)


# ------------------------------------------------------------- the part ----
class Part:
    def __init__(self, shape: cq.Shape):
        self.shape = shape
        self.faces = [self._face(f) for f in shape.Faces()]
        self._cls = BRepClass3d_SolidClassifier(shape.wrapped)
        self._mesh = None
        self._spans = {}
        self._fits = {}
        self.fallbacks = 0

    @staticmethod
    def _face(f):
        ad = BRepAdaptor_Surface(f.wrapped)
        u0, u1, v0, v1 = BRepTools.UVBounds_s(f.wrapped)
        p, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
        ad.D1((u0 + u1) / 2, (v0 + v1) / 2, p, du, dv)
        n = du.Crossed(dv)
        n = _unit(_v(n)) if n.Magnitude() > 1e-12 else np.zeros(3)
        if f.wrapped.Orientation() == TopAbs_REVERSED:
            n = -n
        rec = dict(face=f, point=_v(p), normal=n, u=(u0, u1), v=(v0, v1), type="other")
        t = ad.GetType()
        if t == GeomAbs_Plane:
            rec.update(type="plane")
        elif t == GeomAbs_Cylinder:
            c = ad.Cylinder()
            ax = c.Axis()
            rec.update(type="cyl", r=c.Radius(), loc=_v(ax.Location()), dir=_v(ax.Direction()))
        elif t == GeomAbs_Cone:
            c = ad.Cone()
            ax = c.Axis()
            rec.update(type="cone", semi=math.degrees(abs(c.SemiAngle())), loc=_v(ax.Location()),
                       dir=_v(ax.Direction()), span=abs(v1 - v0), apex=_v(c.Apex()))
        elif t == GeomAbs_Torus:
            c = ad.Torus()
            ax = c.Axis()
            rec.update(type="torus", minor=c.MinorRadius(), major=c.MajorRadius(),
                       loc=_v(ax.Location()), dir=_v(ax.Direction()))
        elif t == GeomAbs_Sphere:
            c = ad.Sphere()
            rec.update(type="sphere", r=c.Radius(), centre=_v(c.Location()))
            rec["kind"] = "ext" if np.dot(n, rec["point"] - rec["centre"]) > 0 else "int"
        if rec["type"] in ("cyl", "cone", "torus"):
            radial = rec["point"] - rec["loc"]
            radial -= np.dot(radial, rec["dir"]) * rec["dir"]
            rec["kind"] = "ext" if np.dot(n, radial) > 0 else "int"
        return rec

    # classification -------------------------------------------------------
    def inside(self, x):
        self._cls.Perform(gp_Pnt(*map(float, x)), 1e-7)
        return self._cls.State() == TopAbs_IN

    def runs(self, f, a, b, n, periodic=False):
        """IN-intervals of s in [a, b] for point function f(s); boundaries bisected."""
        s = np.linspace(a, b, n, endpoint=not periodic)
        st = [self.inside(f(x)) for x in s]
        edges = []
        m = len(s)
        for i in range(m if periodic else m - 1):
            j = (i + 1) % m
            if st[i] != st[j]:
                lo, hi = s[i], s[j] if j > i else s[j] + (b - a)
                for _ in range(26):
                    mid = (lo + hi) / 2
                    if self.inside(f(mid)) == st[i]:
                        lo = mid
                    else:
                        hi = mid
                edges.append(((lo + hi) / 2, st[i]))   # st[i] True -> leaving material
        if not edges:
            return [(a, b)] if st[0] else []
        out = []
        if periodic:
            starts = [e for e, leaving in edges if not leaving]
            ends = [e for e, leaving in edges if leaving]
            for s0 in starts:
                later = [e for e in ends if e > s0] or [e + (b - a) for e in ends]
                out.append((s0, min(later)))
            return out
        cur = a if st[0] else None
        for e, leaving in edges:
            if leaving:
                out.append((cur, e))
                cur = None
            else:
                cur = e
        if cur is not None:
            out.append((cur, b))
        return out

    def _cross(self, curve, a, b):
        inter = BRepIntCurveSurface_Inter()
        inter.Init(self.shape.wrapped, GeomAdaptor_Curve(curve, a, b), 1e-7)
        ws = []
        while inter.More():
            ws.append(inter.W())
            inter.Next()
        return sorted(ws)

    def _merge(self, cuts, a, b, point, periodic=False):
        cuts = [w for w in cuts if a + 1e-9 < w < b - 1e-9]
        knots = [a] + cuts + [b]
        ivs = []
        for x0, x1 in zip(knots[:-1], knots[1:]):
            if x1 - x0 < 1e-7:
                continue
            ivs.append([x0, x1, self.inside(point((x0 + x1) / 2))])
        out = []
        for x0, x1, st in ivs:
            if not st:
                continue
            if out and abs(out[-1][1] - x0) < 1e-7:
                out[-1][1] = x1
            else:
                out.append([x0, x1])
        if periodic and len(out) > 1 and out[0][0] <= a + 1e-7 and out[-1][1] >= b - 1e-7:
            first = out.pop(0)
            out[-1][1] = first[1] + (b - a)
        return [tuple(o) for o in out]

    def _verified(self, segs, point, a, b, periodic, n_dense):
        """Cross-check intersection-based runs at 24 sample points; fall back to dense sampling on mismatch."""
        def member(x):
            for s0, s1 in segs:
                if s0 - 1e-6 <= x <= s1 + 1e-6 or (periodic and s0 - 1e-6 <= x + (b - a) <= s1 + 1e-6):
                    return True
            return False
        for x in np.linspace(a, b, 24, endpoint=not periodic)[1:-1]:
            if self.inside(point(x)) != member(x):
                self.fallbacks += 1
                return self.runs(point, a, b, n_dense, periodic=periodic)
        return segs

    def runs_line(self, p0, d, a, b, verify=True, merge_distance=0.0):
        """IN intervals of t for p0 + t d (d unit), t in [a, b].

        Optional merge_distance is a line-event numerical resolution in mm,
        not a B-rep tolerance or a change to the scoring/classification rules.
        """
        if not math.isfinite(merge_distance) or merge_distance < 0:
            raise ValueError("merge_distance must be finite and nonnegative")
        p0, d = np.asarray(p0, float), np.asarray(d, float)
        point = lambda t: p0 + t * d
        curve = Geom_Line(gp_Lin(gp_Pnt(*p0), gp_Dir(*d)))
        cuts = self._cross(curve, a, b)
        if merge_distance > 0 and cuts:
            cuts = sorted(cuts)
            merged, first, last = [], cuts[0], cuts[0]
            for cut in cuts[1:]:
                if cut - first <= merge_distance:
                    last = cut
                else:
                    merged.append((first + last) / 2)
                    first = last = cut
            merged.append((first + last) / 2)
            cuts = merged
        segs = self._merge(cuts, a, b, point)
        return self._verified(segs, point, a, b, False, 600) if verify else segs

    def runs_circle(self, ax, t, r):
        """IN intervals of the angle on the circle of radius r at station t (angle from ax.u towards ax.v)."""
        c = ax.p + t * ax.d
        point = lambda th: ax.point(t, r, th)
        curve = Geom_Circle(gp_Circ(gp_Ax2(gp_Pnt(*c), gp_Dir(*ax.d), gp_Dir(*ax.u)), r))
        segs = self._merge(self._cross(curve, 0.0, 2 * math.pi), 0.0, 2 * math.pi, point, periodic=True)
        return self._verified(segs, point, 0.0, 2 * math.pi, True, 2880)

    # extents ---------------------------------------------------------------
    def frame_box(self, ax: Axis):
        tr = gp_Trsf()
        tr.SetTransformation(gp_Ax3(gp_Pnt(*ax.p), gp_Dir(*ax.d), gp_Dir(*ax.u)))
        local = BRepBuilderAPI_Transform(self.shape.wrapped, tr, True).Shape()
        box = Bnd_Box()
        BRepBndLib.AddOptimal_s(local, box, False, False)
        return box.Get()      # xmin, ymin, zmin, xmax, ymax, zmax in axis frame

    def span(self, ax):
        key = (tuple(np.round(ax.p, 6)), tuple(np.round(ax.d, 6)))
        if key not in self._spans:
            t = (self.mesh() - ax.p) @ ax.d
            self._spans[key] = (float(t.min()), float(t.max()))
        return self._spans[key]

    def mesh(self):
        if self._mesh is None:
            verts, _ = self.shape.tessellate(0.01, 0.3)
            self._mesh = np.array([[v.x, v.y, v.z] for v in verts])
        return self._mesh

    def max_radius(self, ax, window=None):
        m = self.mesh()
        rel = m - ax.p
        t = rel @ ax.d
        r = np.linalg.norm(rel - np.outer(t, ax.d), axis=1)
        if window:
            keep = (t >= window[0]) & (t <= window[1])
            r = r[keep]
        return float(r.max())


# ------------------------------------------------------------ selectors ----
def _group_lines(recs):
    groups = []
    for f in recs:
        for g in groups:
            if g["axis"].coaxial(f["loc"], f["dir"]):
                g["faces"].append(f)
                break
        else:
            groups.append(dict(axis=Axis(f["loc"], f["dir"]), faces=[f]))
    return groups


def cyl_groups(P, d, kind=None):
    recs = [f for f in P.faces if f["type"] == "cyl" and within(2 * f["r"], d)
            and (kind is None or f["kind"] == kind)]
    return _group_lines(recs)


def axis_of(P, sel):
    """Resolve an axis selector to an Axis."""
    if "any" in sel:
        errs = []
        for s in sel["any"]:
            try:
                return axis_of(P, s)
            except CheckError as e:
                errs.append(str(e))
        raise CheckError("; ".join(errs))
    if "helix" in sel or "turned" in sel:       # fitted axes are slow and one part asks for them many times
        key = json.dumps(sel, sort_keys=True)
        if key not in P._fits:
            if "turned" in sel:
                P._fits[key] = _turned_axis(P, sel["turned"])
            elif sel["helix"] == "straight":
                # any inertia axis can be the coil axis (legs and loops reorder them); the true one gives the
                # narrowest radial band
                P._fits[key] = min((_revolve_fit(P, _inertia_axis(P, w), 1) for w in ("min", "mid", "max")), key=lambda t: t[0])[1]
            else:
                P._fits[key] = _helix_axis(P)
        return P._fits[key]
    if "cyl" in sel:
        groups = cyl_groups(P, sel["cyl"], sel.get("kind"))
        if not groups:
            raise CheckError(f"no {sel.get('kind', '')} cylinder of diameter {sel['cyl']}")
        g = max(groups, key=lambda g: sum(f["face"].Area() for f in g["faces"]))
        return g["axis"]
    if "cone" in sel:
        recs = [f for f in P.faces if f["type"] == "cone"]
        if not recs:
            raise CheckError("no conical face")
        f = max(recs, key=lambda f: f["face"].Area())
        return Axis(f["loc"], f["dir"])
    if "torus" in sel:
        recs = [f for f in P.faces if f["type"] == "torus" and within(f["minor"], sel["torus"])]
        if not recs:
            raise CheckError(f"no torus of minor radius {sel['torus']}")
        f = max(recs, key=lambda f: f["face"].Area())
        return Axis(f["loc"], f["dir"])
    if "flats" in sel:
        return _flats_axis(P, sel["flats"], sel.get("between", "material"))
    if "inertia" in sel:
        return _inertia_axis(P, sel["inertia"])
    if "plane" in sel:      # normal of the largest plane, however many faces it is split into
        f = _plane_groups(P)[0]
        return Axis(f["point"], f["normal"])
    raise CheckError(f"unknown axis selector {sel}")


def _plane_pairs(P, dist, between=None):
    planes = [f for f in P.faces if f["type"] == "plane"]
    buckets = {}
    for f in planes:
        n = f["normal"]
        k = n if (n[0], n[1], n[2]) > (0, 0, 0) else -n
        key = tuple(np.round(k, 3))
        buckets.setdefault(key, []).append(f)
    out = []
    for group in buckets.values():
      for i, a in enumerate(group):
        for b in group[i + 1:]:
            if np.dot(a["normal"], b["normal"]) > -1 + 1e-6:
                continue
            gap = abs(np.dot(b["point"] - a["point"], a["normal"]))
            if not within(gap, dist):
                continue
            facing = np.dot(b["point"] - a["point"], a["normal"]) > 0   # b lies on a's outward side
            kind = "void" if facing else "material"
            if between and kind != between:
                continue
            out.append((a, b, gap, kind))
    return out


def _flats_axis(P, s, between="material"):
    pairs = _plane_pairs(P, s, between)
    mids = []
    for a, b, gap, _ in pairs:
        n = a["normal"]
        c = (np.dot(a["point"], n) + np.dot(b["point"], n)) / 2
        if not any(parallel(n, m[0]) for m in mids):
            mids.append((n, c))
    if len(mids) < 2:
        raise CheckError(f"fewer than two pairs of flats {s} apart")
    (n1, c1), (n2, c2) = mids[0], mids[1]
    d = _unit(np.cross(n1, n2))
    A = np.array([n1, n2, d])
    p = np.linalg.solve(A, np.array([c1, c2, 0.0]))
    return Axis(p, d)


def _inertia_axis(P, which):
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(P.shape.wrapped, props)
    c = _v(props.CentreOfMass())
    pp = props.PrincipalProperties()
    moments = pp.Moments()
    axes = [_v(pp.FirstAxisOfInertia()), _v(pp.SecondAxisOfInertia()), _v(pp.ThirdAxisOfInertia())]
    order = np.argsort(moments)
    i = int(order[{"min": 0, "mid": 1, "max": 2}[which]])
    ax = Axis(c, axes[i])
    # recentre: circle through the outer silhouette of the projected mesh
    m = P.mesh() - ax.p
    t = m @ ax.d
    q = m - np.outer(t, ax.d)
    x, y = q @ ax.u, q @ ax.v
    r = np.hypot(x, y)
    keep = r > np.percentile(r, 90)
    A = np.c_[2 * x[keep], 2 * y[keep], np.ones(keep.sum())]
    sol = np.linalg.lstsq(A, x[keep] ** 2 + y[keep] ** 2, rcond=None)[0]
    if math.hypot(sol[0], sol[1]) < 0.05:    # uneven tessellation alone gives ~0.01 mm; keep the exact centre of mass
        return ax
    return Axis(ax.p + sol[0] * ax.u + sol[1] * ax.v, ax.d)


def _plane_groups(P):
    """Planes of the part, largest total area first; coplanar faces with the same normal count as one plane."""
    gs = []
    for f in P.faces:
        if f["type"] != "plane":
            continue
        off = float(np.dot(f["point"], f["normal"]))
        for g in gs:
            if np.dot(g["normal"], f["normal"]) > 1 - 1e-7 and abs(g["off"] - off) < 2e-3:
                g["area"] += f["face"].Area()
                break
        else:
            gs.append(dict(normal=f["normal"], point=f["point"], off=off, area=f["face"].Area()))
    if not gs:
        raise CheckError("no planar face")
    return sorted(gs, key=lambda g: -g["area"])


def _revolve_fit(P, a0, nbins, sectors=24):
    """Refine a0 to the axis about which the part reads most evenly: in each of nbins slices along the axis, the
    largest radius per azimuth sector should not depend on the azimuth. Mass and surface sampling do not enter, so a
    helical ridge, a split or a cross slot pulls it far less than the inertia axis. Returns (radial band, Axis)."""
    from scipy.optimize import minimize
    m = P.mesh()
    m = m[::max(1, len(m) // 20000)]
    rel = m - a0.p
    reach = float(np.linalg.norm(rel - np.outer(rel @ a0.d, a0.d), axis=1).max())

    def frame(x):
        return a0.p + x[2] * a0.u + x[3] * a0.v, _unit(a0.d + x[0] * a0.u + x[1] * a0.v)

    def cost(x):
        if max(abs(x[0]), abs(x[1])) > 0.35 or max(abs(x[2]), abs(x[3])) > 0.5 * reach:
            return 1e6      # far from the part every radius is alike
        p, d = frame(x)
        q = m - p
        t = q @ d
        w = q - np.outer(t, d)
        r = np.linalg.norm(w, axis=1)
        ia = ((np.arctan2(w @ a0.v, w @ a0.u) + math.pi) / (2 * math.pi) * sectors).astype(int) % sectors
        ib = np.clip(((t - t.min()) / (np.ptp(t) + 1e-9) * nbins).astype(int), 0, nbins - 1)
        M = np.full((nbins, sectors), -1.0)
        np.maximum.at(M, (ib, ia), r)
        rows = M[(M >= 0).sum(axis=1) >= 0.6 * sectors]
        if not len(rows):
            return 1e5
        # mean absolute deviation: a leg tip or a head corner fills a few sectors and must not pull the fit
        return float(np.mean([np.abs(row[row >= 0] - np.median(row[row >= 0])).mean() for row in rows]))

    x, scale = np.zeros(4), np.array([0.03, 0.03, 0.05 * reach, 0.05 * reach])
    # the cost is a max per sector, not smooth: restart the simplex until a round gains nothing (a fixed three
    # rounds left posed washers 0.1 mm off)
    best = cost(x)
    for k in range(10):
        simplex = np.vstack([x] + [x + scale[i] * np.eye(4)[i] for i in range(4)])
        x = minimize(cost, x, method="Nelder-Mead", options=dict(xatol=1e-6, fatol=1e-8, maxiter=1500, initial_simplex=simplex)).x
        c = cost(x)
        if k >= 2 and c > best - 1e-6:
            break
        best = min(best, c)
        scale = scale / 2

    p, d = frame(x)
    if nbins == 1:
        # polish: the outermost points (the outside diameter of a coil or washer) lie on one cylinder about the true
        # axis; a smooth least-squares cylinder fit there gets out of the few-degree local minima the sector cost
        # leaves on randomly posed coils
        from scipy.optimize import least_squares
        for thr in (0.6, 0.2, 0.08, 0.08):
            q = m - p
            r = np.linalg.norm(q - np.outer(q @ d, d), axis=1)
            sel = m[r >= r.max() - thr]
            if len(sel) < 30:
                break
            u = _unit(np.cross(d, [1.0, 0, 0] if abs(d[0]) < 0.9 else [0, 1.0, 0]))
            v = np.cross(d, u)

            def res(y):
                dd = _unit(d + y[0] * u + y[1] * v)
                pp = p + y[2] * u + y[3] * v
                w = sel - pp
                return np.linalg.norm(w - np.outer(w @ dd, dd), axis=1) - y[4]
            y = least_squares(res, [0, 0, 0, 0, float(r.max())]).x
            if max(abs(y[0]), abs(y[1])) > 0.2:
                break
            p, d = p + y[2] * u + y[3] * v, _unit(d + y[0] * u + y[1] * v)
    q = m - p
    r = np.linalg.norm(q - np.outer(q @ d, d), axis=1)
    return float(r.max() - r.min()), Axis(p, d), float(cost(x))


def _turned_axis(P, which):
    """Axis of a turned part with a thread or a cut head, where the inertia axis tilts: slices of about a sixteenth."""
    ax = _revolve_fit(P, _inertia_axis(P, which), 16)[1]
    # The sector cost is a max per sector and can stall a few degrees off on short parts. A turned part almost always
    # carries an analytic face of revolution or an end face square to its axis: snap to the largest one that the fit
    # already nearly agrees with (within 3 degrees; a surface of revolution also within 0.15 of the reach).
    m = P.mesh()
    rel = m - ax.p
    t = rel @ ax.d
    reach = float(np.linalg.norm(rel - np.outer(t, ax.d), axis=1).max())
    c = ax.p + float(np.median(t)) * ax.d
    cos3 = math.cos(math.radians(3.0))
    rev, pl = [], []
    for f in P.faces:
        if f["type"] in ("cyl", "cone", "torus") and abs(np.dot(f["dir"], ax.d)) > cos3:
            w = c - f["loc"]
            if np.linalg.norm(w - np.dot(w, f["dir"]) * f["dir"]) < max(0.5, 0.15 * reach):
                rev.append((f["face"].Area(), f))
        elif f["type"] == "plane" and abs(np.dot(f["normal"], ax.d)) > cos3:
            pl.append((f["face"].Area(), f))
    if rev:
        f = max(rev, key=lambda a: a[0])[1]
        d = f["dir"] if np.dot(f["dir"], ax.d) > 0 else -f["dir"]
        return Axis(f["loc"] + np.dot(c - f["loc"], f["dir"]) * f["dir"], _unit(d))
    if pl:
        n = max(pl, key=lambda a: a[0])[1]["normal"]
        return Axis(ax.p, _unit(n if np.dot(n, ax.d) > 0 else -n))
    return ax


def _helix_axis(P):
    """Axis of a coiled tube: start from the minimum-inertia axis, then minimise the spread of radial distances."""
    from scipy.optimize import minimize
    m = P.mesh()
    m = m[::max(1, len(m) // 20000)]

    def solve(a0):
        def frame(x):
            d = _unit(a0.d + x[0] * a0.u + x[1] * a0.v)
            p = a0.p + x[2] * a0.u + x[3] * a0.v
            return p, d

        def radii(x, pts):
            # radial distance less its linear trend along the axis, so a conical or volute coil fits as well
            p, d = frame(x)
            rel = pts - p
            t = rel @ d
            r = np.linalg.norm(rel - np.outer(t, d), axis=1)
            return r - np.polyval(np.polyfit(t, r, 1), t)

        def fit(x, pts, scale):
            # the default start simplex is 0.00025 wide, too small to leave a poor inertia axis
            simplex = np.vstack([x] + [x + scale[i] * np.eye(4)[i] for i in range(4)])
            return minimize(lambda v: float(np.std(radii(v, pts))), x, method="Nelder-Mead",
                            options=dict(xatol=1e-6, fatol=1e-9, maxiter=2000, initial_simplex=simplex)).x

        scale = np.array([0.02, 0.02, 0.5, 0.5])
        x = fit(np.zeros(4), m, scale)
        # All points of the tube fit a cylinder only on average, and an uneven sample or a part turn pulls that fit
        # off the axis. Points on the outer crest share one radius on the true axis, whatever the sampling.
        for _ in range(3):
            r = radii(x, m)
            crest = m[r >= r.max() - 0.05 * (r.max() - r.min())]
            scale = scale / 2
            x = fit(x, crest, scale)
        r = radii(x, m)
        return float(np.std(r[r >= r.max() - 0.05 * (r.max() - r.min())])), r.max() - r.min(), Axis(*frame(x))

    # either inertia axis can be the coil axis: a flat single coil has it as the maximum. The true axis gives the
    # narrowest radial band.
    return min((solve(_inertia_axis(P, w)) for w in ("min", "max")), key=lambda t: t[1])[2]


def end_of(P, ax, sel):
    """Axial coordinate of the part end selected by {'near': <axis/cyl selector>} or 'min'/'max'."""
    lo, hi = P.span(ax)
    if sel in ("min", "max"):
        return lo if sel == "min" else hi
    if sel == "light":      # the end farther from the centre of mass: the shank end of an eye bolt
        props = GProp_GProps()
        BRepGProp.VolumeProperties_s(P.shape.wrapped, props)
        c = ax.t(_v(props.CentreOfMass()))
        return lo if c - lo > hi - c else hi
    if sel in ("thin", "thick"):        # the end with the smaller / larger outside radius (taper pins, cones)
        # mesh vertices undersample a shallow dome near its apex; exact rays 1 in from each end fill that gap (the
        # second largest of 12, as one ray can hit a spurious far point on an imported helical spline face)
        R = P.max_radius(ax)
        ths = np.linspace(0, 2 * math.pi, 12, endpoint=False)
        ray = lambda t: sorted(_outer_r(P, ax, t, th, R) for th in ths)[-2]
        r_lo = max(P.max_radius(ax, (lo, lo + 1.0)), ray(lo + 1.0))
        r_hi = max(P.max_radius(ax, (hi - 1.0, hi)), ray(hi - 1.0))
        thin = lo if r_lo < r_hi else hi
        return thin if sel == "thin" else (hi if thin == lo else lo)
    key = "near" if "near" in sel else "far"
    ref = sel[key]
    if "flats" in ref or "pair" in ref:
        if "flats" in ref:
            fs = [f for f in P.faces if f["type"] == "plane" and abs(np.dot(f["normal"], ax.d)) < 1e-3
                  and within(abs(np.dot(f["point"] - ax.p, f["normal"])), ref["flats"] / 2 if not isinstance(ref["flats"], list) else [ref["flats"][0] / 2, ref["flats"][1] / 2])]
        else:
            fs = [f for pr in _plane_pairs(P, ref["pair"], "void") for f in pr[:2]]
        if not fs:
            raise CheckError(f"end selector found no faces for {ref}")
        ts = [ax.t(np.array(v.toTuple())) for f in fs for v in f["face"].Vertices()]
        c = (max(ts) + min(ts)) / 2
        near = lo if abs(c - lo) < abs(c - hi) else hi
        return near if key == "near" else (hi if near == lo else lo)
    groups = cyl_groups(P, ref["cyl"], ref.get("kind"))
    groups = [g for g in groups if g["axis"].coaxial(ax.p, ax.d)] or groups
    if not groups:
        raise CheckError(f"end selector found no cylinder {sel[key]}")
    ts = [ax.t(f["point"]) for g in groups for f in g["faces"]]
    c = sum(ts) / len(ts)
    near = lo if abs(c - lo) < abs(c - hi) else hi
    return near if key == "near" else (hi if near == lo else lo)


def _station(P, ax, at):
    lo, hi = P.span(ax)
    if "frac" in at:
        return lo + at["frac"] * (hi - lo)
    e = end_of(P, ax, at["end"])
    return e + (at["dist"] if e == lo else -at["dist"])


def _cyl_interval(ax, f):
    s = 1.0 if np.dot(f["dir"], ax.d) > 0 else -1.0
    base = ax.t(f["loc"])
    a, b = base + s * f["v"][0], base + s * f["v"][1]
    return min(a, b), max(a, b)


# ----------------------------------------------------------- predicates ----
def p_solid(P):
    n = len(P.shape.Solids())
    ok = n == 1 and BRepCheck_Analyzer(P.shape.wrapped).IsValid()
    return ok, f"{n} solid(s), valid={BRepCheck_Analyzer(P.shape.wrapped).IsValid()}"


def p_cyl(P, d, kind=None, axis=None, through=False, count=None, length=None):
    groups = cyl_groups(P, d, kind)
    if axis is not None:
        A = axis_of(P, axis)
        groups = [g for g in groups if g["axis"].coaxial(A.p, A.d)]
    if not groups:
        return False, f"no matching cylinder d={d} kind={kind}"
    if count is not None and len(groups) != count:
        return False, f"{len(groups)} distinct axes, expected {count}"
    for g in groups:
        ax = g["axis"]
        if length is not None:
            iv = [_cyl_interval(ax, f) for f in g["faces"]]
            L = max(b for _, b in iv) - min(a for a, _ in iv)
            if not within(L, length):
                return False, f"axial length {L:.4f}, expected {length}"
        if through:
            lo, hi = P.span(ax)
            ins = P.runs_line(ax.p, ax.d, lo - 1, hi + 1)
            if ins:
                return False, f"axis line meets material over {ins[0]}"
    return True, f"{len(groups)} axis group(s)"


def p_end_cyl(P, axis, d, end, length, kind="int"):
    """Seat depth from the entry, with contiguous split faces and a conical lead-in.

    A far shoulder alone is insufficient. The selected cylindrical seat must
    reach this end directly or through a widening, coaxial entry cone.
    """
    A = axis_of(P, axis)
    lo, hi = P.span(A)
    e = end_of(P, A, end)
    sign = 1 if abs(e - lo) <= LIN else -1
    found = []
    for g in cyl_groups(P, d, kind):
        if not g["axis"].coaxial(A.p, A.d):
            continue
        by_radius = {}
        for f in g["faces"]:
            key = next((r for r in by_radius if abs(r - f["r"]) <= 1e-7), f["r"])
            pair = sorted(sign * (t - e) for t in _cyl_interval(A, f))
            by_radius.setdefault(key, []).append(pair)
        for radius, intervals in by_radius.items():
            merged = []
            for a, b in sorted(intervals):
                if merged and a <= merged[-1][1] + 1e-7:
                    merged[-1][1] = max(merged[-1][1], b)
                else:
                    merged.append([a, b])
            for a, b in merged:
                opens = abs(a) <= LIN
                if not opens and kind == "int":
                    for f in _coaxial_faces(P, A, "cone"):
                        if f["kind"] != "int":
                            continue
                        ts = sorted(sign * (A.t(np.array(v.toTuple())) - e) for v in f["face"].Vertices())
                        if not ts or abs(ts[0]) > LIN or abs(ts[-1] - a) > LIN:
                            continue
                        apex = A.t(f["apex"])
                        slope = math.tan(math.radians(f["semi"]))
                        entry_r = abs(e - apex) * slope
                        seat_r = abs(e + sign * a - apex) * slope
                        if abs(seat_r - radius) <= LIN and entry_r >= radius - LIN:
                            opens = True
                            break
                if opens:
                    found.append(b)
    return any(within(v, length) for v in found), f"seat depths from entry {found}, expected {length}"


def p_blind_passage(P, axis, d, end, head_flats, radial_d):
    """A coaxial blind passage from an end, below the head and open to a cross hole.

    No preferred depth or minimum flow area is inferred. The axial cylinder must
    start at the selected end, terminate before the head's observed underside,
    overlap a radial hole by positive length, and have a clear centreline to that
    overlap. Diameter, head and radial position are independently checked too.
    """
    A = axis_of(P, axis)
    lo, hi = P.span(A)
    tip = end_of(P, A, end)
    sign = 1 if abs(tip - lo) <= LIN else -1
    head_start = hi - lo - _flats_height(P, A, head_flats)
    axial = [g for g in cyl_groups(P, d, "int") if g["axis"].coaxial(A.p, A.d)]
    radial = [g for g in cyl_groups(P, radial_d, "int")
              if abs(np.dot(g["axis"].d, A.d)) < math.sin(math.radians(ANG))
              and lines_dist(g["axis"].p, g["axis"].d, A.p, A.d) <= LIN]
    for g in axial:
        distances = [sign * (t - tip) for f in g["faces"] for t in _cyl_interval(A, f)]
        start, depth = min(distances), max(distances)
        if abs(start) > LIN or not 0 < depth < head_start - 1e-7:
            continue
        for hgroup in radial:
            h = hgroup["axis"]
            w = h.p - A.p
            b = float(np.dot(h.d, A.d))
            station = float((np.dot(w, A.d) - b * np.dot(w, h.d)) / (1 - b * b))
            centre = sign * (station - tip)
            # Actual centreline overlap, not the cross-hole's far-edge depth.
            a, z = max(0.0, centre - radial_d / 2), min(depth, centre + radial_d / 2)
            if z - a <= 1e-7:
                continue
            target = tip + sign * ((a + z) / 2)
            bottom, head = tip + sign * depth, tip + sign * head_start
            closure = P.runs_line(A.p, A.d, min(bottom, head), max(bottom, head))
            if (any(v - u > 1e-7 for u, v in closure)
                    and not P.runs_line(A.p, A.d, min(tip, target), max(tip, target))):
                return True, f"passage depth {depth:.4f} < head {head_start:.4f}; cross-hole overlap {z-a:.4f}; axial closure {closure}"
    return False, "no end-open blind passage terminating before the head and connected to the cross hole"


def _flats_height(P, ax, s):
    ts = []
    for f in P.faces:
        if f["type"] != "plane" or abs(np.dot(f["normal"], ax.d)) > 1e-3:
            continue
        if within(abs(np.dot(f["point"] - ax.p, f["normal"])), s / 2 if not isinstance(s, list) else [s[0] / 2, s[1] / 2]):
            ts += [ax.t(np.array(v.toTuple())) for v in f["face"].Vertices()]
    if not ts:
        raise CheckError(f"no flats at s={s}")
    return max(ts) - min(ts)


def _longest_segment(P, ax, r):
    lo, hi = P.span(ax)
    best = 0.0
    for th in (0.0, 2.0944, 4.1888):
        segs = P.runs_line(ax.point(0.0, r, th), ax.d, lo - 0.5, hi + 0.5)
        best = max([best] + [b - a for a, b in segs])
    return best


def p_extent(P, axis, value, minus_flats=None, minus_seg_r=None):
    ax = axis_of(P, axis)
    lo, hi = P.span(ax)
    L = hi - lo
    if minus_flats is not None:
        L -= _flats_height(P, ax, minus_flats)
    if minus_seg_r is not None:
        L -= _longest_segment(P, ax, minus_seg_r)
    return within(L, value), f"extent {L:.4f}"


def p_od(P, axis, value, which="max", window=None):
    ax = axis_of(P, axis)
    win = None
    if window is not None:
        lo, hi = P.span(ax)
        e = end_of(P, ax, window["end"])
        win = (e, e + window["len"]) if e == lo else (e - window["len"], e)
    if which == "min":
        m = P.mesh() - ax.p
        t = m @ ax.d
        r = np.linalg.norm(m - np.outer(t, ax.d), axis=1)
        D = 2 * float(r.min())
    else:
        D = 2 * P.max_radius(ax, win)
    # about a fitted coil axis the mesh reading carries the fit's residual tilt: 0.05 as in p_spring
    fitted = isinstance(axis, dict) and ("helix" in axis or "turned" in axis)
    return within(D, value, 0.05 if fitted else max(LIN, 0.01)), f"{which} diameter {D:.4f}"


def _full_ring(P, ax, t, r, n=None):
    segs = P.runs_circle(ax, t, r)
    return len(segs) == 1 and segs[0][1] - segs[0][0] >= 2 * math.pi - 1e-6


def p_root(P, axis, value, at=None):
    """Diameter of the outermost fully-material circle (root of teeth/notches)."""
    ax = axis_of(P, axis)
    t = _station(P, ax, at or {"frac": 0.5})
    R = P.max_radius(ax)
    rs = np.linspace(0.02 * R, R * 0.999, 200)
    full = [_full_ring(P, ax, t, r) for r in rs]
    idx = [i for i, f in enumerate(full) if f]
    if not idx:
        return False, "no fully-material circle"
    k = idx[-1]
    lo, hi = rs[k], rs[min(k + 1, len(rs) - 1)]
    for _ in range(30):
        mid = (lo + hi) / 2
        if _full_ring(P, ax, t, mid):
            lo = mid
        else:
            hi = mid
    D = 2 * lo
    return within(D, value, 0.02), f"root diameter {D:.4f}"


def _coaxial_faces(P, ax, typ):
    return [f for f in P.faces if f["type"] == typ and ax.coaxial(f["loc"], f["dir"])]


def p_cone(P, axis, semi=None, count=1, kind=None, offset=None):
    ax = axis_of(P, axis)
    fs = [f for f in _coaxial_faces(P, ax, "cone") if (semi is None or within(f["semi"], semi, ANG))
          and (kind is None or f["kind"] == kind)]
    if offset is not None:
        best = None
        for i, a in enumerate(fs):
            for b in fs[i + 1:]:
                if abs(a["semi"] - b["semi"]) > ANG:
                    continue
                gap = abs(ax.t(a["apex"]) - ax.t(b["apex"])) * math.sin(math.radians(a["semi"]))
                if best is None or abs(gap - (offset if not isinstance(offset, list) else offset[0])) < abs(best - (offset if not isinstance(offset, list) else offset[0])):
                    best = gap
        if best is None:
            return False, "no pair of parallel coaxial cones"
        return within(best, offset), f"normal distance between parallel cones {best:.4f}"
    return len(fs) >= count, f"{len(fs)} coaxial cone(s) with semi-angle {semi}"


def p_cone_end(P, axis, semi, end, d):
    """Nominal cone end diameter, independent of the actual chamfered end radius."""
    ax = axis_of(P, axis)
    measured = []
    for f in _coaxial_faces(P, ax, "cone"):
        if not within(f["semi"], semi, ANG):
            continue
        diameter_at = lambda t: 2 * abs(t - ax.t(f["apex"])) * math.tan(math.radians(f["semi"]))
        if end in ("thin", "thick"):
            ends = [diameter_at(t) for t in P.span(ax)]
            diameter = min(ends) if end == "thin" else max(ends)
        else:
            diameter = diameter_at(end_of(P, ax, end))
        measured.append(diameter)
        if within(diameter, d):
            return True, f"nominal cone diameter {diameter:.4f} at {end} end"
    return False, f"no nominal cone diameter {d} at {end} end; measured {measured}"


def p_chamfer(P, axis, size, count=1, semi=45.0, ends=None, kind=None, exclude_semi=None):
    """Conical edge breaks. None size/semi means the prompt leaves that choice open.

    ends='both' requires at least one local cone touching each axial end. A body
    taper spanning both ends is not counted as its own end chamfer. Existing
    callers without ends retain their previous predicate semantics.
    """
    ax = axis_of(P, axis)
    found, touched = [], set()
    if ends not in (None, "both"):
        raise CheckError(f"invalid chamfer ends: {ends}")
    limits = P.span(ax) if ends is not None else None
    for f in _coaxial_faces(P, ax, "cone"):
        if kind is not None and f["kind"] != kind:
            continue
        if exclude_semi is not None and within(f["semi"], exclude_semi, ANG):
            continue
        if semi is not None and not within(f["semi"], semi, 0.5):
            continue
        radial = f["span"] * math.sin(math.radians(f["semi"]))
        if size is not None and not within(radial, size):
            continue
        if ends is not None and radial <= 1e-7:
            continue
        if ends is not None:
            stations = [ax.t(np.array(v.toTuple())) for v in f["face"].Vertices()]
            if not stations:
                continue
            local_ends = {i for i, e in enumerate(limits)
                          if min(abs(t - e) for t in stations) <= LIN}
            if len(local_ends) != 1:
                continue
            touched.update(local_ends)
        found.append(round(radial, 4))
    ok = len(found) >= count and (ends is None or touched == {0, 1})
    return ok, f"{len(found)} chamfer cone(s), radial spans {found}; ends={sorted(touched)}"


def p_torus(P, axis, r, count=1, major=None, station=None, end=None, perp=None, bottom_d=None):
    if perp is not None:
        A = axis_of(P, perp)
        fs = [f for f in P.faces if f["type"] == "torus" and within(f["minor"], r)
              and abs(np.dot(f["dir"], A.d)) < math.sin(math.radians(ANG))
              and lines_dist(f["loc"], f["dir"], A.p, A.d) <= LIN]
    else:
        ax = axis_of(P, axis)
        fs = [f for f in _coaxial_faces(P, ax, "torus") if within(f["minor"], r)]
    if major is not None:
        fs = [f for f in fs if within(f["major"], major)]
    if bottom_d is not None:        # diameter at the bottom of a round groove: 2 (major - minor)
        fs = [f for f in fs if within(2 * (f["major"] - f["minor"]), bottom_d)]
    if station is not None:
        ax = axis_of(P, axis)
        e = end_of(P, ax, end)
        fs = [f for f in fs if within(abs(ax.t(f["loc"]) - e), station)]
    return len(fs) >= count, f"{len(fs)} torus face(s) minor={r} major={major}"


def p_holes(P, d, count, axis=None, pcd=None, equal=False, through=False):
    groups = cyl_groups(P, d, "int")
    if axis is not None:
        A = axis_of(P, axis)
        groups = [g for g in groups if parallel(g["axis"].d, A.d) and not g["axis"].coaxial(A.p, A.d)]
    if len(groups) != count:
        return False, f"{len(groups)} holes of d={d}, expected {count}"
    if pcd is not None:
        rs = [A.r(g["axis"].p) for g in groups]
        if not all(within(2 * r, pcd) for r in rs):
            return False, f"hole circle diameters {[round(2 * r, 4) for r in rs]}"
    if equal and count > 1:
        angs = sorted(math.atan2(np.dot(g["axis"].p - A.p, A.v), np.dot(g["axis"].p - A.p, A.u)) for g in groups)
        gaps = [(angs[(i + 1) % count] - angs[i]) % (2 * math.pi) for i in range(count)]
        if max(abs(math.degrees(gp) - 360 / count) for gp in gaps) > ANG:
            return False, f"unequal spacing {[round(math.degrees(gp), 3) for gp in gaps]}"
    if through:
        for g in groups:
            ax = g["axis"]
            lo, hi = P.span(ax)
            if P.runs_line(ax.p, ax.d, lo - 1, hi + 1):
                return False, "a hole axis meets material (not through)"
    return True, f"{len(groups)} holes"


def p_radial_hole(P, d, axis, count=1, through=None, station=None, end=None, align_floor=None, sides=None):
    """Radial holes of diameter d on the axis.

    station/end: every hole's distance from that end; end "nearest" = from each hole's nearer end, "any" = all
    from the same end, either one.  align_floor: hole axes along the normal of a keyseat floor at that
    distance.  sides: the angles (deg) between each hole's direction and that floor's outward normal."""
    if end == "any":
        res = [p_radial_hole(P, d, axis, count, through, station, e, align_floor, sides) for e in ("min", "max")]
        return any(ok for ok, _ in res), " | ".join(x for _, x in res)
    A = axis_of(P, axis)
    groups = [g for g in cyl_groups(P, d, "int")
              if abs(np.dot(g["axis"].d, A.d)) < math.sin(math.radians(ANG))
              and lines_dist(g["axis"].p, g["axis"].d, A.p, A.d) <= LIN]
    if len(groups) != count:
        return False, f"{len(groups)} radial holes d={d}, expected {count}"
    lo, hi = P.span(A)
    angs = []
    for g in groups:
        h = g["axis"]
        w0 = h.p - A.p
        b = np.dot(h.d, A.d)
        tA = (np.dot(w0, A.d) - b * np.dot(w0, h.d)) / (1 - b * b)
        if station is not None:
            dist = min(abs(tA - lo), abs(tA - hi)) if end == "nearest" else abs(tA - end_of(P, A, end))
            if not within(dist, station):
                return False, f"hole station {dist:.4f} from end, expected {station}"
        if through is not None:
            hlo, hhi = P.span(h)
            segs = P.runs_line(h.p, h.d, hlo - 1, hhi + 1)
            if through and segs:
                return False, "hole axis meets material (not through)"
        if align_floor is not None:
            fl = _floors(P, A, align_floor, None)
            if not fl:
                return False, "no keyseat floor at that distance"
            nf = fl[0]["normal"] * (1 if np.dot(fl[0]["point"] - A.p, fl[0]["normal"]) > 0 else -1)
            if sides is None:
                if not any(parallel(h.d, f["normal"]) for f in fl):
                    return False, "hole axis not aligned with the keyseat floor normal"
            else:
                # the hole's side: where its wall lies along its own axis, measured from the main axis
                ts = [float(np.dot(np.array(v.toTuple()) - A.p, h.d)) for f in g["faces"] for v in f["face"].Vertices()]
                v = h.d if np.mean(ts) > 0 else -h.d
                angs.append(math.degrees(math.acos(max(-1.0, min(1.0, float(np.dot(v, nf)))))))
    if sides is not None:
        got, want = sorted(angs), sorted(sides)
        if len(got) != len(want) or any(abs(x - y) > 1.0 for x, y in zip(got, want)):
            return False, f"hole directions {[round(x, 2) for x in got]} deg from the keyseat, expected {want}"
    return True, f"{len(groups)} radial hole(s)"


def p_pair(P, dist, between=None, normal_perp=None, normal_par=None, count=1, concentric_with=None):
    """Pairs of opposed parallel planes `dist` apart; concentric_with: the pair shares its mid-plane with a
    pair that far apart (a centred feature)."""
    pairs = _plane_pairs(P, dist, between)
    if concentric_with is not None:
        others = _plane_pairs(P, concentric_with)
        def mid(pr):
            n = pr[0]["normal"]
            return n, (np.dot(pr[0]["point"], n) + np.dot(pr[1]["point"], n)) / 2
        def same(a, b):
            (na, ca), (nb, cb) = mid(a), mid(b)
            if not parallel(na, nb):
                return False
            return abs(ca - (cb if np.dot(na, nb) > 0 else -cb)) <= LIN
        pairs = [pr for pr in pairs if any(same(pr, o) for o in others)]
    if normal_perp is not None:
        A = axis_of(P, normal_perp)
        pairs = [p for p in pairs if abs(np.dot(p[0]["normal"], A.d)) < 1e-3]
    if normal_par is not None:
        A = axis_of(P, normal_par)
        pairs = [p for p in pairs if parallel(p[0]["normal"], A.d)]
    # count distinct plane pairs: canonical normal direction and mid-plane offset (independent of face order)
    uniq = []
    for a, b, gap, kind in pairs:
        n = a["normal"] if tuple(a["normal"]) > (0, 0, 0) else -a["normal"]
        mid = (np.dot(a["point"], n) + np.dot(b["point"], n)) / 2
        key = (tuple(np.round(n, 4)), round(float(mid), 3))
        if key not in uniq:
            uniq.append(key)
    return len(uniq) >= count, f"{len(uniq)} plane pair(s) at {dist} ({between or 'any'})"


def p_polygon(P, axis, n, s, between="material", height=None):
    ax = axis_of(P, axis)
    want_out = between == "material"
    fs = []
    for f in P.faces:
        if f["type"] != "plane" or abs(np.dot(f["normal"], ax.d)) > 1e-3:
            continue
        dist = abs(np.dot(f["point"] - ax.p, f["normal"]))
        outward = np.dot(f["point"] - ax.p, f["normal"]) > 0
        if within(dist, s / 2 if not isinstance(s, list) else [s[0] / 2, s[1] / 2]) and outward == want_out:
            fs.append(f)
    az = []
    for f in fs:
        a = math.degrees(math.atan2(np.dot(f["normal"], ax.v), np.dot(f["normal"], ax.u))) % 360
        if not any(min(abs(a - b), 360 - abs(a - b)) < 0.5 for b in az):
            az.append(a)
    if len(az) != n:
        return False, f"{len(az)} flat directions at s={s}, expected {n}"
    az.sort()
    gaps = [(az[(i + 1) % n] - az[i]) % 360 for i in range(n)]
    if max(abs(g - 360 / n) for g in gaps) > 0.2:
        return False, f"flats not regular: {gaps}"
    if height is not None:
        ts = []
        for f in fs:
            vs = f["face"].Vertices()
            ts += [ax.t(_v(gp_Pnt(*v.toTuple()))) for v in vs]
        h = max(ts) - min(ts)
        if not within(h, height):
            return False, f"flat height {h:.4f}, expected {height}"
    return True, f"{n}-sided at s={s}"


def p_obb(P, dims, tol=LIN, axis=None):
    """Box dimensions in the frame of the two largest mutually perpendicular planar faces.

    axis: use this axis as the first direction, for a coil whose only planes are the wire ends."""
    planes = _plane_groups(P)
    verts, _ = P.shape.tessellate(0.002, 0.05)
    fine = np.array([[v.x, v.y, v.z] for v in verts])
    n1 = axis_of(P, axis).d if axis is not None else planes[0]["normal"]
    n2 = next((_unit(f["normal"] - np.dot(f["normal"], n1) * n1) for f in planes
               if abs(np.dot(f["normal"], n1)) < (0.1 if axis is not None else 1e-3)), None)
    if n2 is None:
        # curved outline (an elliptic plate) or a coil seen along its parallel legs: the smallest-area rectangle
        # around the outline projected along n1 (an inertia axis tilts with the legs). On the coarse mesh the hull of
        # an ellipse has long edges near the ends and the rectangle tilts by 1-2 degrees: use the fine tessellation.
        from scipy.spatial import ConvexHull
        e1 = _unit(np.cross(n1, [1.0, 0, 0] if abs(n1[0]) < 0.9 else [0, 1.0, 0]))
        e2 = np.cross(n1, e1)
        m = fine
        q = np.c_[m @ e1, m @ e2]
        h = q[ConvexHull(q).vertices]
        best = None
        for i in range(len(h)):
            d = h[(i + 1) % len(h)] - h[i]
            if np.hypot(*d) < 1e-9:
                continue
            d = d / np.hypot(*d)
            nrm = np.array([-d[1], d[0]])
            area = np.ptp(h @ d) * np.ptp(h @ nrm)
            if best is None or area < best[0]:
                best = (area, d)
        if best is None:
            raise CheckError("no second planar direction")
        n2 = _unit(best[1][0] * e1 + best[1][1] * e2)
    n3 = np.cross(n1, n2)
    m = fine
    got = sorted(float((m @ n).max() - (m @ n).min()) for n in (n1, n2, n3))
    want = sorted(dims, key=lambda x: x if not isinstance(x, list) else x[0])
    ok = all(within(g, w, tol) for g, w in zip(got, want))
    return ok, f"box {[round(g, 4) for g in got]}"


def p_ring(P, axis, r, count, kind="material", at=None, width=None, width_unit="deg", equal=False):
    """Material or void arcs on a circle; at={"either": dist} / {"both": dist}: one / both ends must match;
    width_unit "deg", "mm" (arc) or "chord" (straight width)."""
    ax = axis_of(P, axis)
    if at and ("either" in at or "both" in at):
        dist = at.get("either", at.get("both"))
        res = [p_ring(P, axis, r, count, kind, {"end": e, "dist": dist}, width, width_unit, equal)
               for e in ("min", "max")]
        ok = any(x for x, _ in res) if "either" in at else all(x for x, _ in res)
        return ok, " | ".join(d for _, d in res)
    t = _station(P, ax, at or {"frac": 0.5})
    segs = P.runs_circle(ax, t, r)
    if kind == "void":
        bounds = sorted(segs)
        if not bounds:
            segs = [(0.0, 2 * math.pi)]
        elif len(bounds) == 1 and bounds[0][1] - bounds[0][0] >= 2 * math.pi - 1e-9:
            segs = []
        else:
            segs = [(bounds[i][1], bounds[(i + 1) % len(bounds)][0] + (2 * math.pi if i + 1 == len(bounds) else 0))
                    for i in range(len(bounds))]
    if len(segs) != count:
        return False, f"{len(segs)} {kind} segments on r={r}, expected {count}"
    if width is not None:
        ws = [((b - a) * (180 / math.pi) if width_unit == "deg" else
               2 * r * math.sin((b - a) / 2) if width_unit == "chord" else (b - a) * r) for a, b in segs]
        if not all(within(w, width, ANG if width_unit == "deg" else 0.02) for w in ws):
            return False, f"segment widths {[round(w, 4) for w in ws]} {width_unit}"
    if equal and count > 1:
        cs = sorted(((a + b) / 2) % (2 * math.pi) for a, b in segs)
        gaps = [math.degrees((cs[(i + 1) % count] - cs[i]) % (2 * math.pi)) for i in range(count)]
        tol = ANG if equal is True else float(equal)      # a number = tolerance in deg (helical thread voids)
        if max(abs(g - 360 / count) for g in gaps) > tol:
            return False, f"unequal spacing {[round(g, 3) for g in gaps]}"
    return True, f"{len(segs)} {kind} segments"


def p_ring_depth(P, axis, r, count, depth, tol=0.05):
    """Recesses on one end face: `count` voids on the circle r at depth - tol from that end, and a full
    material circle at depth + tol from the same end (construction-independent recess depth)."""
    ax = axis_of(P, axis)
    out = []
    for e in ("min", "max"):
        v = p_ring(P, axis, r, count, "void", {"end": e, "dist": depth - tol})[0]
        m = _full_ring(P, ax, _station(P, ax, {"end": e, "dist": depth + tol}), r)
        if v and m:
            return True, f"{count} recesses {depth} deep at the {e} end"
        out.append(f"{e}: voids={v} full-below={m}")
    return False, "; ".join(out)


def p_floor(P, axis, depth, end=None):
    """A planar face square to the axis at `depth` from an end (end None: either end)."""
    ax = axis_of(P, axis)
    lo, hi = P.span(ax)
    ends = [end_of(P, ax, end)] if end is not None else [lo, hi]
    seen = set()
    for f in P.faces:
        if f["type"] != "plane" or not parallel(f["normal"], ax.d):
            continue
        t = ax.t(f["point"])
        if min(abs(t - lo), abs(t - hi)) < 1e-6:      # the end faces themselves are not floors
            continue
        seen.add(round(t, 3))
        if any(within(abs(t - e), depth) for e in ends):
            return True, f"face at {depth} from an end"
    return False, f"no square face at {depth} from the end (stations {sorted(seen)[:8]})"


def _ray(ax, th):
    return math.cos(th) * ax.u + math.sin(th) * ax.v


def _outer_r(P, ax, t, th, R):
    segs = P.runs_line(ax.p + t * ax.d, _ray(ax, th), 0.0, R + 1.0)
    return segs[-1][1] if segs else 0.0


def p_cam(P, axis, base_r, rise, over=180.0, checks=(0, 45, 90, 135, 180), tol=0.05):
    ax = axis_of(P, axis)
    t = _station(P, ax, {"frac": 0.5})
    R = P.max_radius(ax)
    ths = np.linspace(0, 2 * math.pi, 720, endpoint=False)
    rr = [_outer_r(P, ax, t, th, R) for th in ths]
    k = int(np.argmin(rr))
    th0 = ths[k]
    # the base of a uniform-rise cam is a cusp, and the 0.5-degree grid alone misplaces it by up to 0.25 degrees
    # (0.05 mm on a 35 mm rise over 180): intersect straight-line fits of r(theta) on either side
    side = [np.radians(np.arange(2, 10.5, 0.5)) * s for s in (-1, 1)]
    fits = [np.polyfit(d, [_outer_r(P, ax, t, th0 + x, R) for x in d], 1) for d in side]
    (b1, a1), (b2, a2) = fits
    if b1 < -1e-3 and b2 > 1e-3:
        dx = (a1 - a2) / (b2 - b1)
        if abs(dx) < math.radians(1):
            th0 += dx
    errs = []
    for sgn in (1, -1):
        for phi in checks:
            th = th0 + sgn * math.radians(phi)
            want = base_r + rise * min(phi, over) / over
            got = _outer_r(P, ax, t, th, R)
            errs.append(abs(got - want))
    return max(errs) <= tol, f"max radius error {max(errs):.4f}"


def _floors(P, A, dist, outward):
    out = []
    for f in P.faces:
        if f["type"] != "plane" or abs(np.dot(f["normal"], A.d)) > 1e-3:
            continue
        rel = np.dot(f["point"] - A.p, f["normal"])
        if not within(abs(rel), dist):
            continue
        if outward is not None and (rel > 0) != outward:
            continue
        out.append(f)
    return out


def p_keyseat(P, axis, b, floor, kind="shaft", length=None, station=None, end=None, open_ends=False):
    A = axis_of(P, axis)
    floors = _floors(P, A, floor, kind == "shaft")
    if not floors:
        return False, f"no {kind} keyseat floor at {floor} from the axis"
    f = floors[0]
    n = f["normal"]
    # side walls: square to the floor and the axis, and straddling the axis (centred keyseat)
    side = [p for p in _plane_pairs(P, b, "void")
            if abs(np.dot(p[0]["normal"], n)) < 1e-3 and abs(np.dot(p[0]["normal"], A.d)) < 1e-3
            and abs(abs(np.dot(p[0]["point"] - A.p, p[0]["normal"])) - p[2] / 2) <= 0.02]
    if not side:
        return False, f"no keyseat side walls {b} apart"
    if length is not None:
        a, c = side[0][0], side[0][1]
        mid = (np.dot(a["point"], a["normal"]) + np.dot(c["point"], a["normal"])) / 2
        base = f["point"] + (mid - np.dot(f["point"], a["normal"])) * a["normal"]
        sgn = 1.0 if kind == "shaft" else -1.0
        base = base + (0.05 * n if open_ends else
                       sgn * 0.05 * n * (1 if np.dot(base - A.p, n) * sgn >= 0 else -1))
        lo, hi = P.span(A)
        b0 = base - A.t(base) * A.d
        segs = P.runs_line(b0, A.d, lo - 1, hi + 1)
        voids, prev = [], lo - 1
        for s0, s1 in segs:
            if s0 > prev:
                voids.append(s0 - prev)
            prev = s1
        gaps, prev = [], None
        for s0, s1 in segs:
            if prev is not None:
                gaps.append((prev, s0))
            prev = s1
        if open_ends:
            # Clip to the observed floor's own axial support, never count exterior
            # space beyond a short keyseat as usable length.
            ft = [A.t(np.array(v.toTuple())) for v in f["face"].Vertices()]
            flo, fhi = max(lo, min(ft)), min(hi, max(ft))
            gaps, cursor = [], flo
            for a0, a1 in segs:
                if a1 <= flo or a0 >= fhi:
                    continue
                a0, a1 = max(a0, flo), min(a1, fhi)
                if a0 > cursor:
                    gaps.append((cursor, a0))
                cursor = max(cursor, a1)
            if cursor < fhi:
                gaps.append((cursor, fhi))
        if not gaps:
            return False, "keyseat void not found along its centreline"
        g = max(gaps, key=lambda g: g[1] - g[0])
        L = g[1] - g[0]
        if not within(L, length, 0.02):
            return False, f"keyseat length {L:.4f}, expected {length}"
        if station is not None:
            e = end_of(P, A, end)
            c = abs((g[0] + g[1]) / 2 - e)
            if not within(c, station, 0.05 if not isinstance(station, list) else 0):
                return False, f"keyseat centre {c:.4f} from end, expected {station}"
    return True, f"keyseat b={b} floor={floor}"


def p_groove(P, axis, width, d=None, station=None, end=None, kind="ext", depth=None):
    """Rectangular groove: a coaxial root cylinder (diameter d, axial width), kind int = groove in a bore.

    depth: the groove root lies `depth` below a coaxial cylinder of the same kind (root + 2 depth for ext)."""
    ax = axis_of(P, axis)
    cyls = [f for f in _coaxial_faces(P, ax, "cyl") if f["kind"] == kind]
    for f in cyls:
        if d is not None and not within(2 * f["r"], d):
            continue
        a, b = _cyl_interval(ax, f)
        if not within(b - a, width):
            continue
        if station is not None:
            e = end_of(P, ax, end)
            if not within(abs((a + b) / 2 - e), station):
                continue
        if depth is not None:
            sgn = 1 if kind == "ext" else -1
            dep = [sgn * (g["r"] - f["r"]) for g in cyls]
            if not any(within(x, depth) for x in dep):
                continue
        return True, f"groove root d={2 * f['r']:.4f} width {b - a:.4f}"
    return False, f"no groove root d={d} width {width} depth {depth}"


def _line_segments(P, ax, r, th, lo, hi, n=None):
    return P.runs_line(ax.point(0.0, r, th), ax.d, lo, hi)


def p_thread(P, axis, kind, d, p, hand="RH", length=None, at_end=None):
    ax = axis_of(P, axis)
    lo, hi = P.span(ax)
    r = (d - 0.649519 * p) / 2           # pitch radius
    n = int((hi - lo) / p * 24) + 100
    segs0 = _line_segments(P, ax, r, 0.0, lo - 0.5, hi + 0.5, n)
    short = [s for s in segs0 if (s[1] - s[0]) < 0.95 * p]
    if len(short) < 3:
        return False, f"no periodic thread material at pitch radius ({len(segs0)} segments)"
    # a segment cut off by an end face has a shifted centre, and on a short thread those are half of the sample
    width = float(np.median([b - a for a, b in short]))
    whole = [s for s in short if s[1] - s[0] >= 0.8 * width]
    if len(whole) < 2:
        whole = short
    centres = np.array([(a + b) / 2 for a, b in whole])
    diffs = np.diff(centres)
    per = float(np.median(diffs))
    if not within(per, p, 0.01):
        return False, f"measured pitch {per:.4f}"
    # the thread is the longest chain at this pitch; a head or a slot can add short segments elsewhere on the line
    chains = [[whole[0]]]
    for a, b in zip(whole, whole[1:]):
        if abs((b[0] + b[1]) / 2 - (a[0] + a[1]) / 2 - per) <= 0.2 * per:
            chains[-1].append(b)
        else:
            chains.append([b])
    chain = max(chains, key=len)
    centres = np.array([(a + b) / 2 for a, b in chain])
    i, j = short.index(chain[0]), short.index(chain[-1])
    zone = (short[i - 1][0] if i > 0 and chain[0][0] - short[i - 1][1] < per else chain[0][0],
            short[j + 1][1] if j + 1 < len(short) and short[j + 1][0] - chain[-1][1] < per else chain[-1][1])
    # the zone is read at one azimuth, where the thread run-out falls anywhere within a pitch
    if isinstance(length, (int, float, list, tuple)):
        span = list(length) if isinstance(length, (list, tuple)) else [length, length]
        length = [span[0] - 0.5 * p, span[1] + 0.5 * p]
    if length is not None and not within(zone[1] - zone[0], length):
        return False, f"thread zone length {zone[1] - zone[0]:.3f}, expected {length}"
    if at_end is not None:
        e = end_of(P, ax, at_end)
        if min(abs(zone[0] - e), abs(zone[1] - e)) > 1.5 * p:
            return False, "thread does not run to the specified end"
    segs90 = _line_segments(P, ax, r, math.pi / 2, zone[0], zone[1], n)
    c90 = np.array([(a + b) / 2 for a, b in segs90 if 0.8 * width <= (b - a) < 0.95 * p])
    if len(c90) == 0:
        return False, "no thread material at 90 degrees"
    k = len(centres) // 2
    shift = ((c90[np.argmin(abs(c90 - centres[k]))] - centres[k]) / per) % 1.0
    got = "RH" if abs(shift - 0.25) < 0.08 else ("LH" if abs(shift - 0.75) < 0.08 else f"?{shift:.2f}")
    if got != hand:
        return False, f"handedness {got}"
    win = (zone[0] + p, zone[1] - p)
    if kind == "ext":
        ts = np.arange(win[0], win[1], p / 12)
        # crest radius: the largest value that at least three rays agree on (within 0.02 mm); scattered spurious
        # intersections on imported helical spline faces do not repeat, the crest flat does
        # sample two pitches at the middle of the zone: at its start a posed part can put the head in the window
        k0 = max(0, len(ts) // 2 - 12)
        # on a posed part one ray can repeat a spurious far hit at several stations: the crest must also be met by
        # at least two of the three rays
        vals = sorted((_outer_r(P, ax, t, th, d / 2 + 0.5), th) for t in ts[k0:k0 + 24] for th in (0.0, 2.1, 4.2))
        agreed = [v for v, _ in vals if sum(1 for w, _ in vals if v - 0.02 <= w <= v) >= 3
                  and len({th for w, th in vals if v - 0.02 <= w <= v}) >= 2]
        R = agreed[-1] if agreed else vals[-3][0]
        if not within(2 * R, [d - 0.3, d + 0.05]):
            return False, f"major diameter {2 * R:.4f}"
    else:
        d1 = d - 1.082532 * p
        ths = np.linspace(0, 2 * math.pi, 6, endpoint=False)
        ts = np.linspace(win[0], win[1], 4)
        firsts = []
        for t in ts:
            for th in ths:
                segs = P.runs_line(ax.p + t * ax.d, _ray(ax, th), d1 / 2 - 1.0, d / 2 + 1.0)
                if segs:
                    firsts.append(segs[0][0])
        if not firsts:
            return False, "no thread material found around the hole"
        rin = sorted(firsts)[min(2, len(firsts) - 1)]
        if not within(2 * rin, [d1 - 0.01, d1 + 0.4]):
            return False, f"minor diameter {2 * rin:.4f}"
    return True, f"{kind} thread pitch {per:.4f} {got}, zone {zone[1] - zone[0]:.3f}"


def p_spring(P, axis, wire=None, od=None, coils=None, length=None, hand=None):
    ax = axis_of(P, axis)
    lo, hi = P.span(ax)
    D = 2 * P.max_radius(ax)
    if od is not None and not within(D, od, 0.05):      # read from the mesh about a fitted axis
        return False, f"outside diameter {D:.4f}"
    m = P.mesh() - ax.p
    tt = m @ ax.d
    rmin = float(np.linalg.norm(m - np.outer(tt, ax.d), axis=1).min())
    Rm = (D / 2 + rmin) / 2
    segs = _line_segments(P, ax, Rm, 0.0, lo - 0.5, hi + 0.5, 6000)
    if len(segs) < 3:
        return False, "no coils found at the mean radius"
    c = np.array([(a + b) / 2 for a, b in segs])
    pitch = float(np.median(np.diff(c)))
    L = hi - lo
    if length is not None and not within(L, length, 0.02):
        return False, f"free length {L:.4f}"
    w_meas = None
    t0 = c[len(c) // 2]
    rs = P.runs_line(ax.p + t0 * ax.d, ax.u, 0.0, D)
    for a, b in rs:
        if a < Rm < b:
            w_meas = b - a
    if w_meas is None or (wire is not None and not within(w_meas, wire, 0.02)):
        return False, f"wire diameter {w_meas}"
    n_tot = (L - w_meas) / pitch
    if coils is not None and not within(n_tot, coils, 0.25):
        return False, f"total coils {n_tot:.3f}"
    segs90 = _line_segments(P, ax, Rm, math.pi / 2, lo - 0.5, hi + 0.5, 6000)
    c90 = np.array([(a + b) / 2 for a, b in segs90])
    k = len(c) // 2
    shift = ((c90[np.argmin(abs(c90 - c[k]))] - c[k]) / pitch) % 1.0
    got = "RH" if abs(shift - 0.25) < 0.08 else ("LH" if abs(shift - 0.75) < 0.08 else f"?{shift:.2f}")
    if hand is not None and got != hand:
        return False, f"handedness {got}"
    return True, f"OD {D:.3f}, wire {w_meas:.3f}, pitch {pitch:.3f}, coils {n_tot:.2f}, {got}"


def p_radial_planes(P, axis, count):
    ax = axis_of(P, axis)
    az = []
    for f in P.faces:
        if f["type"] != "plane" or abs(np.dot(f["normal"], ax.d)) > 1e-3:
            continue
        if abs(np.dot(f["point"] - ax.p, f["normal"])) > LIN:
            continue
        a = math.degrees(math.atan2(np.dot(f["normal"], ax.v), np.dot(f["normal"], ax.u))) % 360
        if not any(min(abs(a - b), 360 - abs(a - b)) < 0.05 for b in az):
            az.append(a)
    return len(az) == count, f"{len(az)} planar faces containing the axis"


def p_axial(P, axis, end=None, first_void=None, segment=None, gap=None, r=0.0, theta=0.0, count=None, pitch=None,
            margin_min=None, trim=0):
    """Material/void lengths on a line parallel to the axis at radius r.

    first_void: void met first when entering from `end`; segment: longest material run
    (max over three azimuths); gap: every interior void run (count: how many; pitch: distance between
    consecutive void centres). margin_min: minimum distance from either end face to
    the nearest void centre, e.g. ISO 4183 datum-groove end distance f. trim: leave out that many gaps at each end
    (a helical score runs out somewhere on the line, so its first and last gap may be part-width).
    """
    ax = axis_of(P, axis)
    lo, hi = P.span(ax)
    if segment is not None:
        L = _longest_segment(P, ax, r)
        return within(L, segment), f"longest material run {L:.4f}"
    segs = P.runs_line(ax.point(0.0, r, theta), ax.d, lo, hi)
    if not segs:
        return False, "no material on the line"
    if gap is not None:
        segs = segs[trim:len(segs) - trim]
        gaps = [segs[i + 1][0] - segs[i][1] for i in range(len(segs) - 1)]
        ok = bool(gaps) and all(within(g, gap) for g in gaps)
        if count is not None and len(gaps) != count:
            ok = False
        cs = [(segs[i + 1][0] + segs[i][1]) / 2 for i in range(len(segs) - 1)]
        if pitch is not None:
            ok = ok and len(cs) > 1 and all(within(b - a, pitch) for a, b in zip(cs, cs[1:]))
        detail = f"interior gaps {[round(g, 4) for g in gaps]}"
        if margin_min is not None:
            margins = [cs[0] - lo, hi - cs[-1]] if cs else []
            ok = ok and bool(margins) and all(m + 1e-9 >= margin_min for m in margins)
            detail += f"; end-to-centre margins {[round(m, 4) for m in margins]}"
        return ok, detail
    e = end_of(P, ax, end)
    v = segs[0][0] - lo if e == lo else hi - segs[-1][1]
    return within(v, first_void), f"void from the end {v:.4f}"


def p_radius_at(P, axis, at, value):
    """Outer radius (second-largest of 24 rays) at a station; at={"both": dist} checks both ends."""
    if "both" in at:
        res = [p_radius_at(P, axis, {"end": e, "dist": at["both"]}, value) for e in ("min", "max")]
        return all(ok for ok, _ in res), " | ".join(d for _, d in res)
    ax = axis_of(P, axis)
    t = _station(P, ax, at)
    R = P.max_radius(ax)
    r = sorted(_outer_r(P, ax, t, th, R) for th in np.linspace(0, 2 * math.pi, 24, endpoint=False))[-2]
    return within(r, value), f"outer radius {r:.4f} at the station"


def p_shoulder(P, axis, d_small, d_large, station, end, allowance=2.0):
    """Planar step face between two coaxial diameters, located from an end."""
    ax = axis_of(P, axis)
    e = end_of(P, ax, end)
    for f in P.faces:
        if f["type"] != "plane" or not parallel(f["normal"], ax.d):
            continue
        rs = [ax.r(np.array(v.toTuple())) for v in f["face"].Vertices()]
        if not rs or not within(2 * max(rs), d_large):
            continue
        if not (d_small - 0.02 <= 2 * min(rs) <= d_small + 2 * allowance):
            continue
        st = abs(ax.t(f["point"]) - e)
        if within(st, station):
            return True, f"shoulder at {st:.4f}"
    return False, f"no {d_small}/{d_large} shoulder at {station} from the end"


def p_thread_core(P, axis, kind, d, p, length=None, at_end=None, step=0.5, lengths=None):
    """Construction-neutral thread check: a section of the nominal thread size, modelled or cosmetic.

    ext: per station the outer diameter (second-largest of 16 rays) must lie in [d - 0.3, d + 0.05],
         which a crest of a modelled thread and a plain major-diameter cylinder both satisfy.
    int: per station the bore diameter (second-smallest of 16 rays) must lie between the basic minor
         diameter and the tap drill (d - p) + 0.15.
    The longest run of such stations is the threadable section; pitch and hand are not judged here.
    lengths: one range per separate threaded section (e.g. both ends of a stud), matched in sorted order.
    """
    ax = axis_of(P, axis)
    lo, hi = P.span(ax)
    ths = np.linspace(0, 2 * math.pi, 16, endpoint=False)
    reach = d / 2 + 2.0
    if kind == "ext":
        band = (d - 0.3, d + 0.05)
    else:
        band = (d - 1.082532 * p - 0.03, d - p + 0.15)
    ts = np.arange(lo + step / 2, hi, step)
    vals = []
    for t in ts:
        rs = []
        for th in ths:
            # Resolve nearly coincident radial events at 1e-5 mm, 100 times
            # below 0.001 mm task precision; do not alter the diameter bands.
            segs = P.runs_line(ax.p + t * ax.d, _ray(ax, th), 0.0, reach, verify=False,
                               merge_distance=1e-5)
            if kind == "ext":
                rs.append(segs[-1][1] if segs else 0.0)
            else:
                rs.append(segs[0][0] if segs else math.inf)
        rs.sort()
        vals.append(2 * (rs[-2] if kind == "ext" else rs[1]))
    ok = [band[0] <= v <= band[1] for v in vals]
    for i in range(1, len(ok) - 1):     # a lone station lost to a ray on a helical spline face is not a thread end
        ok[i] = ok[i] or (ok[i - 1] and ok[i + 1])
    runs, start = [], None
    for i, flag in enumerate(ok + [False]):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            runs.append((start, i - 1))
            start = None
    runs = [r for r in runs if (r[1] - r[0] + 1) * step >= max(2 * p, 2.0)]    # ignore slivers, e.g. on a chamfer cone
    if not runs:
        return False, f"no section of thread size {kind} M{d} (diameters seen {sorted(set(round(v, 2) for v in vals))[:6]})"
    if at_end is not None:
        e = end_of(P, ax, at_end)
        runs = [r for r in runs if min(abs(ts[r[0]] - e), abs(ts[r[1]] - e)) <= 1.5 * p + step]
        if not runs:
            return False, "no thread-size section reaches the specified end"
    if lengths is not None:
        got = sorted((r[1] - r[0] + 1) * step for r in runs)
        want = sorted(lengths, key=lambda x: x[0] if isinstance(x, list) else x)
        ok = len(got) == len(want) and all(within(g, w, step) for g, w in zip(got, want))
        return ok, f"thread-size sections {got} long, expected {want}"
    i0, i1 = max(runs, key=lambda r: r[1] - r[0])
    L = min((i1 - i0 + 1) * step, hi - lo)      # stations round up by as much as one step
    dmed = float(np.median(vals[i0:i1 + 1]))
    if length is not None and not within(L, length, step):
        return False, f"thread-size section {L:.2f} long, expected {length}"
    return True, f"thread-size section {L:.2f} long, diameter {dmed:.3f}"


def p_sphere(P, d, kind="ext", axis=None, count=1):
    fs = [f for f in P.faces if f["type"] == "sphere" and within(2 * f["r"], d) and f["kind"] == kind]
    if axis is not None:
        A = axis_of(P, axis)
        fs = [f for f in fs if A.r(f["centre"]) <= LIN]
    return len(fs) >= count, f"{len(fs)} spherical face(s) d={d}"


def p_hole_spacing(P, d, dists, count=None, axis=None, ends=None):
    """Parallel holes of diameter d: every pairwise axis distance matches one of `dists`, and each occurs.

    ends: for a straight row, the distances [first, last] from the outer holes to the part's ends along the row."""
    groups = cyl_groups(P, d, "int")
    if axis is not None:
        A = axis_of(P, axis)
        groups = [g for g in groups if parallel(g["axis"].d, A.d) and not g["axis"].coaxial(A.p, A.d)]
    if count is not None and len(groups) != count:
        return False, f"{len(groups)} holes of d={d}, expected {count}"
    got = [line_dist(a["axis"].p, a["axis"].d, b["axis"].p) for i, a in enumerate(groups) for b in groups[i + 1:]]
    unmatched = [round(x, 4) for x in got if not any(within(x, w) for w in dists)]
    missing = [w for w in dists if not any(within(x, w) for x in got)]
    msg = f"pairwise distances {sorted(round(x, 4) for x in got)}"
    if ends is not None and len(groups) > 1:
        h = groups[0]["axis"]
        row = groups[1]["axis"].p - h.p
        row = _unit(row - np.dot(row, h.d) * h.d)
        xs = sorted(float(np.dot(g["axis"].p, row)) for g in groups)
        m = P.mesh() @ row
        off = sorted([xs[0] - float(m.min()), float(m.max()) - xs[-1]])
        if not all(within(o, w) for o, w in zip(off, sorted(ends))):
            return False, msg + f"; end offsets {[round(o, 4) for o in off]}"
    return not unmatched and not missing, msg


def p_axis_plane(P, axis, value, largest=False, length=None, to_end=None, count=None):
    """A planar face parallel to the axis at distance `value` from it (largest=True: the largest such face).

    length: the face's extent along the axis; to_end: the face reaches that end of the part;
    count: at least this many distinct planes at that distance."""
    A = axis_of(P, axis)
    fs = [f for f in P.faces if f["type"] == "plane" and abs(np.dot(f["normal"], A.d)) < 1e-3]
    if largest and fs:
        fs = [max(fs, key=lambda f: f["face"].Area())]
    fs = [f for f in fs if within(abs(np.dot(f["point"] - A.p, f["normal"])), value)]
    if not fs:
        return False, f"no planar face parallel to the axis at {value}"
    if count is not None:
        planes = []
        for f in fs:
            key = (tuple(np.round(f["normal"], 4)), round(float(np.dot(f["point"], f["normal"])), 3))
            if key not in planes:
                planes.append(key)
        if len(planes) < count:
            return False, f"{len(planes)} planes at {value} from the axis, expected {count}"
    msgs = []
    for f in fs:
        ts = [A.t(np.array(v.toTuple())) for v in f["face"].Vertices()]
        L = max(ts) - min(ts)
        if length is not None and not within(L, length):
            msgs.append(f"face length {L:.4f}")
            continue
        if to_end is not None:
            lo, hi = P.span(A)
            es = [lo, hi] if to_end == "either" else [end_of(P, A, to_end)]
            if all(min(abs(max(ts) - e), abs(min(ts) - e)) > 0.02 for e in es):
                msgs.append("face does not reach the end")
                continue
        return True, f"plane at {value} from the axis, length {L:.4f}"
    return False, "; ".join(msgs)


def p_incline(P, axis, angle, count, span=None, length=None, centred=False):
    """Planar faces whose normals make `angle` deg with the axis direction (e.g. the flanks of a V).

    span: distance across the outermost vertices of those faces (V width at the top);
    length: their extent along the V line; centred: the V's mid-line lies mid-way across the part."""
    A = axis_of(P, axis)
    fs = [f for f in P.faces if f["type"] == "plane"
          and within(math.degrees(math.acos(min(1.0, abs(float(np.dot(f["normal"], A.d)))))), angle, ANG)]
    uniq = []       # one plane may be split into several faces; rounding keys would split it again in some poses
    for f in fs:
        off = float(np.dot(f["point"], f["normal"]))
        if not any(np.dot(n, f["normal"]) > 1 - 1e-7 and abs(o - off) < 2e-3 for n, o in uniq):
            uniq.append((f["normal"], off))
    if len(uniq) != count:
        return False, f"{len(uniq)} faces at {angle} deg, expected {count}"
    w = fs[0]["normal"] - np.dot(fs[0]["normal"], A.d) * A.d
    w = _unit(w)
    line = np.cross(A.d, w)
    pts = np.array([v.toTuple() for f in fs for v in f["face"].Vertices()])
    xs = pts @ w
    if span is not None and not within(float(xs.max() - xs.min()), span):
        return False, f"span across the inclined faces {float(xs.max() - xs.min()):.4f}"
    if length is not None:
        ls = pts @ line
        if not within(float(ls.max() - ls.min()), length):
            return False, f"inclined faces {float(ls.max() - ls.min()):.4f} long"
    if centred:
        m = P.mesh() @ w
        if abs((xs.max() + xs.min()) / 2 - (m.max() + m.min()) / 2) > LIN:
            return False, "inclined faces not centred across the part"
    return True, f"{len(uniq)} faces at {angle} deg"


PREDICATES = {
    "thread_core": p_thread_core,
    "shoulder": p_shoulder,
    "radial_planes": p_radial_planes, "axial": p_axial, "radius_at": p_radius_at,
    "solid": p_solid, "cyl": p_cyl, "extent": p_extent, "od": p_od, "root": p_root,
    "end_cyl": p_end_cyl, "cone_end": p_cone_end, "blind_passage": p_blind_passage, "cone": p_cone, "chamfer": p_chamfer, "torus": p_torus, "holes": p_holes,
    "radial_hole": p_radial_hole, "pair": p_pair, "polygon": p_polygon, "obb": p_obb,
    "ring": p_ring, "cam": p_cam, "keyseat": p_keyseat, "groove": p_groove,
    "thread": p_thread, "spring": p_spring,
    "ring_depth": p_ring_depth, "floor": p_floor,
    "sphere": p_sphere, "hole_spacing": p_hole_spacing, "axis_plane": p_axis_plane, "incline": p_incline,
}


def run_check(P: Part, check: dict):
    args = dict(check.get("args", {}))
    try:
        ok, detail = PREDICATES[check["pred"]](P, **args)
    except CheckError as e:
        ok, detail = False, f"not found: {e}"
    return dict(id=check["id"], ok=bool(ok), detail=detail)


def evaluate(shape: cq.Shape, checks: list):
    P = Part(shape)
    return [run_check(P, c) for c in checks]
