"""Evaluation side only. These dimensions and transforms never go into the model prompt."""
from math import dist
from random import Random
import stat
from uuid import uuid4

from ai_cad.backends.catia.session import connect
from ai_cad.operators.geometry.construction import same_surface


CASES = {
    "e": (31., 19., (1., 0., 0.), (0., 1., 0.), None, 9),
    "a": (38., 17., (1., 0., 0.), (0., 1., 0.), True, 37),
    "b": (42., 24., (0., 1., 0.), (-1., 0., 0.), False, 62),
    "c": (34., 15., (1., 0., 0.), (0., .8, .6), False, 85),
    "d": (48., 25., (1., 0., 0.), (0., .8, .6), True, 17),
}


def generate(pid, exe, root, case):
    w, h, u, v, closed, seed = CASES[case]

    def at(x, y):
        return [round(k+x*a+y*b, 8) for k, a, b in zip((13., -19., 7.), u, v)]

    strips = [(-4, 0, 0, h), (w, w+4, 0, h), (0, w, -4, 0), (w+12, w+26, 9, 14)]
    if closed is None:
        strips.pop(2)
    if closed:
        strips.append((0, w, h, h+4))
    Random(seed).shuffle(strips)
    roles = tuple(f"S{i+1}" for i in range(len(strips)))
    root.mkdir()
    path = root / (uuid4().hex+".CATPart")
    app = connect(pid, exe)
    doc = app.Documents.Add("Part")
    part = doc.Part
    body = part.HybridBodies.Add()
    body.Name = "Geometry"
    factory, ref = part.HybridShapeFactory, part.CreateReferenceFromObject

    def add(shape, label):
        body.AppendHybridShape(shape)
        shape.Name = label
        part.UpdateObject(shape)
        return shape

    for role, (x, b, y, t) in zip(roles, strips):
        a1 = add(factory.AddNewPointCoord(*at(x, y)), role+"_1")
        a2 = add(factory.AddNewPointCoord(*at(b, y)), role+"_2")
        edge = add(factory.AddNewLinePtPt(ref(a1), ref(a2)), role+"_3")
        add(factory.AddNewExtrude(ref(edge), float(t-y), 0., factory.AddNewDirectionByCoord(*v)), role)
    part.Update()
    if path.exists() or app.ActiveDocument.Name != doc.Name:
        raise RuntimeError("Fixture context changed")
    doc.SaveAs(str(path))
    if not doc.Saved or path != type(path)(doc.FullName):
        raise RuntimeError("Missing fixture")
    doc.Close()
    path.chmod(stat.S_IREAD)
    return path, roles, dict(area_mm2=w*h, center_mm=at(w/2, h/2),
                             corners=[at(0, 0), at(w, 0), at(w, h), at(0, h)])


def gauge(shape, target):
    pts = target["corners"]
    mids = [[(a+b)/2 for a, b in zip(p, q)] for p, q in zip(pts, pts[1:]+pts[:1])]
    edges = shape["edges"]
    ends = [e[k] for e in edges for k in ("start_mm", "end_mm")]
    err = max(min(dist(p, v) for v in vs) for keys, vs in
              ((pts, ends), (mids, [e["middle_mm"] for e in edges])) for p in keys)
    return dict(max_error_mm=err, matched=(len(edges) == 4 and len(shape["faces"]) == 1
                                           and err < .001 and same_surface(shape, target)))
