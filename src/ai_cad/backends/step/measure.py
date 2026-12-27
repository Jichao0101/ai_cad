"""Local STEP differential geometry. No support names or engineering classifications."""
from math import dist, isfinite
from OCP.STEPControl import STEPControl_Reader
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepLProp import BRepLProp_CLProps, BRepLProp_SLProps
from OCP.TopAbs import TopAbs_FACE, TopAbs_EDGE, TopAbs_IN, TopAbs_ON
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.gp import gp_Dir, gp_Pnt, gp_Pnt2d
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


def match(curve, row, *, length_ppm=0.):
    a = curve.Value(curve.FirstParameter()).Coord()
    b = curve.Value(curve.LastParameter()).Coord()
    x, y = row["start_mm"], row["end_mm"]
    residual = min(max(dist(a, x), dist(b, y)), max(dist(a, y), dist(b, x)))
    if residual > MATCH_MM or dist(a, b) < MATCH_MM:
        return
    length = GCPnts_AbscissaPoint.Length_s(curve, 1e-8)
    if not 0 <= length_ppm <= 5:
        raise ValueError("Unsupported length tolerance")
    if abs(length-row["length_mm"]) > MATCH_MM + length_ppm*1e-6*length:
        return
    ext = Extrema_ExtPC(gp_Pnt(*row["middle_mm"]), curve)
    if not ext.IsDone():
        return
    hits = [i for i in range(1, ext.NbExt()+1) if ext.SquareDistance(i) <= MATCH_MM**2]
    if len(hits) == 1:
        i = hits[0]
        return (ext.Point(i).Parameter(), max(residual, ext.SquareDistance(i)**.5,
                                              abs(length-row["length_mm"])))


def bind(shapes, edges, *, length_ppm=0.):
    """Require a unique face and a bijection over the entire measured perimeter."""
    matches = []
    for face, curves in shapes:
        if not edges or len(edges) != len(curves):
            continue
        bindings = {}
        for key, row in edges.items():
            hits = [(i, hit) for i, c in enumerate(curves) if (hit := match(c, row, length_ppm=length_ppm))]
            if len(hits) != 1:
                break
            bindings[key] = hits[0]
        if len({v[0] for v in bindings.values()}) == len(edges):
            matches.append((face, {k: (curves[i], *hit) for k, (i, hit) in bindings.items()}))
    if len(matches) != 1:
        raise ValueError("Ambiguous or missing STEP perimeter")
    return matches[0]


def surface_frame(face, point):
    nearest = GeomAPI_ProjectPointOnSurf(point, BRep_Tool.Surface_s(face))
    if (not nearest.IsDone() or nearest.NbPoints() < 1 or nearest.LowerDistance() > MATCH_MM
            or sum(nearest.Distance(i) <= MATCH_MM for i in range(1, nearest.NbPoints()+1)) != 1):
        raise ValueError("Surface station not uniquely established")
    u, v = nearest.LowerDistanceParameters()
    state = BRepClass_FaceClassifier(face, gp_Pnt2d(u, v), 1e-8).State()
    if state not in (TopAbs_ON, TopAbs_IN):
        raise ValueError("Station outside trimmed support")
    s = BRepLProp_SLProps(BRepAdaptor_Surface(face), u, v, 2, 1e-9)
    if not (s.IsNormalDefined() and s.IsCurvatureDefined()):
        raise ValueError("Surface derivatives undefined")
    normal = s.Normal().Coord()
    principal = [s.MinCurvature(), s.MaxCurvature()]
    if not all(map(isfinite, [*normal, *principal, nearest.LowerDistance()])):
        raise ValueError("Nonfinite surface measurement")
    return dict(position_mm=point.Coord(), normal=normal, principal_per_mm=principal,
                exchange_residual_mm=nearest.LowerDistance())


def differential(face, curve, parameter, residual):
    frame = surface_frame(face, curve.Value(parameter))
    c = BRepLProp_CLProps(curve, parameter, 2, 1e-9)
    if not c.IsTangentDefined():
        raise ValueError("Undefined tangent")
    t = gp_Dir()
    c.Tangent(t)
    dot = t.Dot(gp_Dir(*frame["normal"]))
    if not all(map(isfinite, [c.Curvature(), dot])) or abs(dot) > 1e-5:
        raise ValueError("Inconsistent local frame")
    frame.update(tangent=t.Coord(), curve_curvature_per_mm=c.Curvature(),
                 exchange_residual_mm=max(residual, frame["exchange_residual_mm"]))
    return frame


def fields(path, supports, stations):
    shapes = list(faces(path))
    result, closest = {}, {}
    for owner, edges in supports.items():
        face, bindings = bind(shapes, edges)
        result[owner] = {key: differential(face, *args) for key, args in bindings.items()}
        closest[owner] = surface_frame(face, gp_Pnt(*stations[owner]))
    return result, closest
