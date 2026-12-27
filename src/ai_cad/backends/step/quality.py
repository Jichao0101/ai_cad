"""Sampled measurements on trimmed STEP faces in mm. No engineering tolerances."""
from math import acos, degrees, dist, isfinite, sqrt

from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepLProp import BRepLProp_SLProps
from OCP.BRepTools import BRepTools
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Dir, gp_Pln, gp_Pnt, gp_Pnt2d, gp_Vec
from OCP.TopAbs import TopAbs_IN, TopAbs_EDGE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS

from .measure import surface_frame


def count(n):
    if type(n) is not int or not 3 <= n <= 31:
        raise ValueError("Expected 3..31 samples per axis")
    return n


def interior(source, target, n=7):
    """Directed trim-aware nearest distances, grid in the source UV rectangle."""
    u0,u1,v0,v1 = BRepTools.UVBounds_s(source)
    surface = BRepAdaptor_Surface(source)
    samples = []
    for i in range(count(n)):
        for j in range(n):
            u = u0 + (i+.5)*(u1-u0)/n
            v = v0 + (j+.5)*(v1-v0)/n
            if BRepClass_FaceClassifier(source, gp_Pnt2d(u,v), 1e-8).State() != TopAbs_IN:
                continue
            point = surface.Value(u,v)
            query = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(point).Vertex(),target)
            if not query.IsDone() or not query.NbSolution() or not isfinite(query.Value()):
                raise ValueError("Distance unavailable")
            samples.append(dict(xyz=point.Coord(), nearest=query.PointOnShape2(1).Coord(),
                                distance_mm=query.Value()))
    if not samples:
        raise ValueError("No interior coverage")
    return dict(grid=n, used=len(samples), samples=samples,
                max_mm=max(s["distance_mm"] for s in samples),
                rms_mm=sqrt(sum(s["distance_mm"]**2 for s in samples)/len(samples)))


def deviation(a,b,n=7):
    ab,ba = interior(a,b,n),interior(b,a,n)
    return dict(forward=ab, reverse=ba, sampled_max_mm=max(ab["max_mm"],ba["max_mm"]))


def parameter(curve, fraction):
    length = GCPnts_AbscissaPoint.Length_s(curve,1e-8)
    start = curve.FirstParameter()
    if fraction in (0,1):
        t = curve.LastParameter() if fraction else start
    else:
        point = GCPnts_AbscissaPoint(1e-8,curve,length*fraction,start)
        if not point.IsDone():
            raise ValueError("Arc length station unavailable")
        t = point.Parameter()
    return t


def station(curve, fraction):
    t = parameter(curve,fraction)
    p,d = gp_Pnt(),gp_Vec()
    curve.D1(t,p,d)
    if d.Magnitude() < 1e-10:
        raise ValueError("Undefined direction")
    return p,gp_Dir(d)


def frame(face, curve, fraction):
    ex = TopExp_Explorer(face,TopAbs_EDGE)
    while ex.More() and not curve.Edge().IsSame(ex.Current()):
        ex.Next()
    residual = 0.
    if ex.More():
        edge = curve.Edge()
        if not BRep_Tool.SameParameter_s(edge):
            raise ValueError("Unverified edge parametrization")
        param = parameter(curve,fraction)
        uv = BRep_Tool.CurveOnSurface_s(edge,face,0.,0.).Value(param)
        u,v = uv.Coord()
        p,d = gp_Pnt(),gp_Vec()
        BRepAdaptor_Curve(edge,face).D1(param,p,d)
        t = gp_Dir(d)
        residual = p.Distance(curve.Value(param))
        if residual > BRep_Tool.Tolerance_s(edge)+1e-9:
            raise ValueError("Curve outside imported edge tolerance")
    else:
        p,t = station(curve,fraction)
        surface_frame(face,p)
        u,v = GeomAPI_ProjectPointOnSurf(p,BRep_Tool.Surface_s(face)).LowerDistanceParameters()
    s = BRepLProp_SLProps(BRepAdaptor_Surface(face),u,v,2,1e-9)
    if not s.IsNormalDefined() or not s.IsCurvatureDefined():
        raise ValueError("Undefined differential")
    normal = s.Normal()
    row = dict(position_mm=p.Coord(),normal=normal.Coord(),exchange_residual_mm=residual,
               principal_per_mm=[s.MinCurvature(),s.MaxCurvature()])
    if abs(normal.Dot(t)) > 1e-4:
        raise ValueError("Inconsistent seam tangent")
    cross = normal.Crossed(t)
    if s.IsUmbilic():
        tensor = [s.MeanCurvature(),0.,s.MeanCurvature()]
    else:
        x,y = gp_Dir(),gp_Dir()
        s.CurvatureDirections(x,y)
        def form(a,b):
            return s.MaxCurvature()*a.Dot(x)*b.Dot(x)+s.MinCurvature()*a.Dot(y)*b.Dot(y)
        tensor = [form(t,t),form(t,cross),form(cross,cross)]
    if not all(map(isfinite,tensor)):
        raise ValueError("Invalid curvature")
    return dict(**row,tangent=t.Coord(),form_per_mm=tensor)


def profile(face,curve,n=5):
    return [frame(face,curve,(i+.5)/n) for i in range(count(n))]


def angle(a,b):
    return degrees(acos(min(1.,abs(gp_Dir(*a).Dot(gp_Dir(*b))))))


def seam(left, right, n=5):
    """Pair normalized arc stations. Compare second forms in aligned local frames."""
    a,b = profile(*left,n),profile(*right,n)
    def cost(rows):
        return sum(dist(x["position_mm"],y["position_mm"]) for x,y in zip(a,rows))
    if abs(cost(b)-cost(b[::-1])) < 1e-9:
        raise ValueError("Ambiguous boundary direction")
    if cost(b)>cost(b[::-1]):
        b.reverse()
    data = []
    for x,y in zip(a,b):
        sign = 1 if gp_Dir(*x["normal"]).Dot(gp_Dir(*y["normal"])) >= 0 else -1
        # Reversing the tangent also reverses the transverse direction.
        # Reversing the normal negates the two diagonal entries only.
        dt,mixed,dc = [i-j*k for i,j,k in zip(x["form_per_mm"],y["form_per_mm"],(sign,1,sign))]
        data.append(dict(gap_mm=dist(x["position_mm"],y["position_mm"]),
                         tangent_deg=angle(x["tangent"],y["tangent"]),
                         normal_deg=angle(x["normal"],y["normal"]),
                         curvature_jump_per_mm=sqrt(dt*dt+2*mixed*mixed+dc*dc)))
    def variation(rows):
        return [angle(p["normal"],q["normal"]) for p,q in zip(rows,rows[1:])]
    return dict(normal_step_deg=[variation(a),variation(b)],samples=data,left=a,right=b,peak={k:max(row[k] for row in data) for k in data[0]})


def section(face, origin, normal, n=5):
    """Actual plane intersection. Return all segments without assuming their order."""
    count(n)
    if not all(map(isfinite,(*origin,*normal))) or sum(v*v for v in normal)<1e-16:
        raise ValueError("Invalid plane")
    cut = BRepAlgoAPI_Section(face,gp_Pln(gp_Pnt(*origin),gp_Dir(*normal)),True)
    if not cut.IsDone():
        raise ValueError("Section unavailable")
    ex = TopExp_Explorer(cut.Shape(),TopAbs_EDGE)
    rows = []
    while ex.More():
        c = BRepAdaptor_Curve(TopoDS.Edge_s(ex.Current()))
        rows.append([station(c,i/(n-1))[0].Coord() for i in range(n)])
        ex.Next()
    return rows
