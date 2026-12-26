"""Read feature metadata without update, save, activation or global settings changes."""
from pathlib import Path


def objects(items):
    return [items.Item(i) for i in range(1, items.Count + 1)]


def describe(obj):
    try:
        kind = obj._oleobj_.GetTypeInfo().GetDocumentation(-1)[0]
    except Exception:
        kind = None
    return {"name": obj.Name, "type": kind}


def group(body):
    return {"name": body.Name, "features": [describe(o) for o in objects(body.HybridShapes)],
            "children": [group(o) for o in objects(body.HybridBodies)]}


def inspect_copy(app, path):
    if path.name in {d.Name for d in objects(app.Documents)}:
        raise RuntimeError("Copy already open")
    doc = app.Documents.Open(str(path))
    if Path(doc.FullName).resolve() != path.resolve():
        raise RuntimeError("Unexpected document identity; inspection stopped")
    try:
        part = doc.Part
        obs = {"document": doc.Name, "part": part.Name, "read_only": bool(doc.ReadOnly),
               "groups": [group(g) for g in objects(part.HybridBodies)],
               "bodies": [{"name": b.Name, "shapes": [describe(o) for o in objects(b.Shapes)]}
                          for b in objects(part.Bodies)],
               "axes": [describe(o) for o in objects(part.AxisSystems)],
               "planes": [part.OriginElements.PlaneXY.Name, part.OriginElements.PlaneYZ.Name,
                          part.OriginElements.PlaneZX.Name],
               "units": "unverified", "external_references": "unverified",
               "history_recovery": "unverified"}
        try:
            obs["unit_display"] = part.Parameters.Units.Item("LENGTH").Symbol
        except Exception:
            pass
        return obs
    finally:
        if Path(doc.FullName).resolve() == path.resolve() and doc.Saved:
            doc.Close()
        else:
            raise RuntimeError("Unexpected changes; review copy in V5 before continuing")
