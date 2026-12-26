"""Read feature metadata without update, save, activation or global settings changes."""
from contextlib import contextmanager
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


@contextmanager
def open_readonly(app, path):
    if path.name in {d.Name for d in objects(app.Documents)}:
        raise RuntimeError("Copy already open")
    doc = app.Documents.Open(str(path))
    if Path(doc.FullName).resolve() != path.resolve():
        raise RuntimeError("Unexpected document identity; inspection stopped")
    try:
        if not doc.ReadOnly:
            raise RuntimeError("CATIA did not enforce read-only access")
        yield doc
    finally:
        if Path(doc.FullName).resolve() == path.resolve() and doc.Saved:
            doc.Close()
        else:
            raise RuntimeError("Unexpected changes; review copy in V5 before continuing")


def inspect_copy(app, path):
    with open_readonly(app, path) as doc:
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
        return obs


def axis_frame(axis):
    """Read coordinates via Automation arrays, retaining any unsupported field as unknown."""
    import pythoncom
    from win32com.client import VARIANT, dynamic
    obj = dynamic.Dispatch(axis._oleobj_)
    obj._FlagAsMethod("GetOrigin", "GetXAxis", "GetYAxis", "GetZAxis")
    frame = describe(axis)
    for method in ("GetOrigin", "GetXAxis", "GetYAxis", "GetZAxis"):
        out = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, [None] * 3)
        try:
            getattr(obj, method)(out)
            frame[method] = [float(x) for x in out.value]
        except Exception as ex:
            frame[method] = {"unverified": type(ex).__name__}
    return frame


def supplement(app, path, observation):
    """Measure only metadata not covered by the intake, without reading every A-surface again."""
    existing = {d.Name for d in objects(app.Documents)}
    with open_readonly(app, path) as doc:
        part = doc.Part
        result = {"axes": [axis_frame(a) for a in objects(part.AxisSystems)],
                  "new_related_documents": sorted({d.Name for d in objects(app.Documents)}
                                                  - existing - {doc.Name}),
                  "external_reference_audit": "partial",
                  "relations_count": part.Relations.Count,
                  "length_display_samples": [], "output_supports": []}
        try:
            mm = part.Parameters.Units.Item("mm")
            result["conversion"] = {"symbol": mm.Symbol, "magnitude": mm.Magnitude,
                                    "one_in_mks": float(mm.ConvertToMKS(1.0)),
                                    "one_in_storage": float(mm.ConvertToStorageUnit(1.0))}
        except Exception as ex:
            result["conversion"] = {"unverified": str(ex)}
        params = part.Parameters
        for index in range(1, min(params.Count, 100) + 1):
            p = params.Item(index)
            try:
                text = p.ValueAsString()
            except Exception:
                continue
            if text.lower().strip().endswith(("mm", "cm", "in", "毫米")):
                result["length_display_samples"].append(text)
                if len(result["length_display_samples"]) == 3:
                    break
        def inspect_outputs(group_info, container):
            for info in group_info:
                group = container.HybridBodies.Item(info["name"])
                if "处理后" in info["name"] or "修复" in info["name"]:
                    for obj in objects(group.HybridShapes):
                        row = describe(obj)
                        try:
                            row["direct_parameter_count"] = part.Parameters.SubList(obj, False).Count
                        except Exception:
                            row["direct_parameter_count"] = None
                        result["output_supports"].append(row)
                inspect_outputs(info["children"], group)
        inspect_outputs(observation["groups"], part)
        return result
