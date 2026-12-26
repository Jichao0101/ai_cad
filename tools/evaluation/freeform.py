"""Synthetic evaluation only. Reference sections and fixture transforms never enter model payloads."""
from math import dist
from pathlib import Path
import stat
from uuid import uuid4

from ai_cad.backends.catia.session import connect
from ai_cad.backends.catia.geometry import _vector


def generate(pid, exe, root, case):
    # Coordinates are fixture data, not construction settings.
    if case not in ("parallel", "warp"):
        raise ValueError("Unknown fixture")
    root.mkdir()
    path = root / (uuid4().hex+".CATPart")
    app = connect(pid, exe)
    doc = app.Documents.Add("Part")
    part = doc.Part
    body = part.HybridBodies.Add()
    body.Name = "Geometry"
    factory = part.HybridShapeFactory
    ref = part.CreateReferenceFromObject
    spa = doc.GetWorkbench("SPAWorkbench")

    def add(obj, name):
        body.AppendHybridShape(obj)
        obj.Name = name
        part.UpdateObject(obj)
        return obj

    seam = {}
    roles = ("S1", "S2", "S3")
    for role, (x, y, offset, sign) in zip(roles, (
            [(0, 18, False, 1), (66, 7, False, 1), (0, 0, False, -1)] if case == "parallel" else
            [(67, -5, False, -1), (0, 0, False, -1), (0, 24, True, 1)])):
        spline = factory.AddNewSpline()
        for index, (u, v, h, change) in enumerate([
                (0, 0, 0, 1), (10, 2, 5, -2), (25, -1, 3, 5), (38, 1, -3, 3), (48, 0, 0, -1)]):
            p = add(factory.AddNewPointCoord(float(x+u), float(y+v), float(h + (change if offset else 0))),
                    role+"_P"+str(index))
            spline.AddPoint(ref(p))
        spline.SetClosing(0)
        add(spline, role+"_guide")
        if x == 0:
            seam[role] = _vector(spa.GetMeasurable(ref(spline)), "GetPointsOnCurve", 9)
        direction = factory.AddNewDirectionByCoord(0., float(sign), 0.)
        add(factory.AddNewExtrude(ref(spline), 5., 0., direction), role)
    part.Update()
    if path.exists() or app.ActiveDocument.Name != doc.Name:
        raise RuntimeError("Fixture context changed")
    doc.SaveAs(str(path))
    if not doc.Saved or path != Path(doc.FullName):
        raise RuntimeError("Missing fixture")
    doc.Close()
    path.chmod(stat.S_IREAD)
    return path, roles, dict(seam=seam)
