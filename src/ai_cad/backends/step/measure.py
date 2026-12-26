"""Local STEP differential geometry. No support names or engineering classifications."""
from math import dist, isfinite
from OCP.STEPControl import STEPControl_Reader
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepLProp import BRepLProp_CLProps, BRepLProp_SLProps
from OCP.TopAbs import TopAbs_FACE, TopAbs_EDGE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.gp import gp_Dir, gp_Pnt
from OCP.IFSelect import IFSelect_RetDone
from OCP.Extrema import Extrema_ExtPC
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf

# Exchange consistency checks in mm. These are not design or seam limits.
MATCH_MM = 1e-4


def faces(path):
    reader = STEPControl_Reader()
    if reader.ReadFile(str(path)) != IFSelect_RetDone or not reader.TransferRoots():
        raise ValueError("STEP transfer failed")
    shape = reader.OneShape()
    ex = TopExp_Explorer(shape, TopAbs_FACE)
    while ex.More():
        face = TopoDS.Face_s(ex.Current())
        edges = []
        scan = TopExp_Explorer(face, TopAbs_EDGE)
        while scan.More():
            edges.append(BRepAdaptor_Curve(TopoDS.Edge_s(scan.Current())))
            scan.Next()
        yield face, edges
        ex.Next()


def match(curve, row):
    a = curve.Value(curve.FirstParameter()).Coord()
    b = curve.Value(curve.LastParameter()).Coord()
    x, y = row["start_mm"], row["end_mm"]
    residual = min(max(dist(a, x), dist(b, y)), max(dist(a, y), dist(b, x)))
    if residual > MATCH_MM or dist(a, b) < MATCH_MM:
        return
    length = GCPnts_AbscissaPoint.Length_s(curve, 1e-8)
    if abs(length-row["length_mm"]) > MATCH_MM:
        return
    ext = Extrema_ExtPC(gp_Pnt(*row["middle_mm"]), curve)
    if not ext.IsDone():
        return
    hits = [i for i in range(1, ext.NbExt()+1) if ext.SquareDistance(i) <= MATCH_MM**2]
    if len(hits) == 1:
        i = hits[0]
        return (ext.Point(i).Parameter(), max(residual, ext.SquareDistance(i)**.5,
                                              abs(length-row["length_mm"])))


def bind(shapes, edges):
    """Require a unique face and a bijection over the entire measured perimeter."""
    matches = []
    for face, curves in shapes:
        if not edges or len(edges) != len(curves):
            continue
        bindings = {}
        for key, row in edges.items():
            hits = [(i, hit) for i, c in enumerate(curves) if (hit := match(c, row))]
            if len(hits) != 1:
                break
            bindings[key] = hits[0]
        if len({v[0] for v in bindings.values()}) == len(edges):
            matches.append((face, {k: (curves[i], *hit) for k, (i, hit) in bindings.items()}))
    if len(matches) != 1:
        raise ValueError("Ambiguous or missing STEP perimeter")
    return matches[0]


def differential(face, curve, parameter, residual):
    point = curve.Value(parameter)
    nearest = GeomAPI_ProjectPointOnSurf(point, BRep_Tool.Surface_s(face))
    if (not nearest.IsDone() or nearest.NbPoints() < 1 or nearest.LowerDistance() > MATCH_MM
            or sum(nearest.Distance(i) <= MATCH_MM for i in range(1, nearest.NbPoints()+1)) != 1):
        raise ValueError("Surface station not uniquely established")
    u, v = nearest.LowerDistanceParameters()
    s = BRepLProp_SLProps(BRepAdaptor_Surface(face), u, v, 2, 1e-9)
    c = BRepLProp_CLProps(curve, parameter, 2, 1e-9)
    if not (c.IsTangentDefined() and s.IsNormalDefined() and s.IsCurvatureDefined()):
        raise ValueError("Undefined derivatives")
    t = gp_Dir()
    c.Tangent(t)
    n = s.Normal()
    curvatures = [s.MinCurvature(), s.MaxCurvature()]
    if not all(map(isfinite, [*curvatures, c.Curvature(), t.Dot(n)])) or abs(t.Dot(n)) > 1e-5:
        raise ValueError("Inconsistent local frame")
    return dict(position_mm=point.Coord(), tangent=t.Coord(), normal=n.Coord(),
                curve_curvature_per_mm=c.Curvature(), principal_per_mm=curvatures,
                exchange_residual_mm=max(residual, nearest.LowerDistance()))


def fields(path, supports):
    shapes = list(faces(path))
    result = {}
    for owner, edges in supports.items():
        face, bindings = bind(shapes, edges)
        result[owner] = {key: differential(face, *args) for key, args in bindings.items()}
    return result
