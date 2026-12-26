"""Create an associative section on an admitted repair, using the existing candidate lifecycle."""
from dataclasses import asdict
from functools import partial

from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.protection import compare_protected
from ai_cad.operators.geometry.section import verify_section
from .construction import created, name, protections
from .geometry import _vector, _numbers, topology, signature


def measure(doc, curve):
    spa = doc.GetWorkbench("SPAWorkbench")
    m = spa.GetMeasurable(doc.Part.CreateReferenceFromObject(curve))
    points = _vector(m, "GetPointsOnCurve", 9)
    return {"points_mm": [points[i:i+3] for i in (0, 3, 6)], "length_mm": _numbers([m.Length])[0]}


def snapshot(workspace, doc, parent):
    face = created(doc, parent)
    return {**protections(workspace, doc), "parent:" + parent: {**signature(doc, face), **topology(doc, face)}}


def build(doc, command, guard, *, workspace, station):
    part = doc.Part
    ref, factory = part.CreateReferenceFromObject, part.HybridShapeFactory
    parent = command["args"]["parent"]
    original = snapshot(workspace, doc, parent)
    upstream = created(doc, parent)
    origin = getattr(part.OriginElements, {"X": "PlaneYZ", "Y": "PlaneZX", "Z": "PlaneXY"}[station.axis])
    key = name(fingerprint(command))
    guard()
    group = part.HybridBodies.Add()
    group.Name = key
    guard()
    plane = factory.AddNewPlaneOffset(ref(origin), float(station.offset_mm), False)
    group.AppendHybridShape(plane)
    part.UpdateObject(plane)
    guard()
    curve = factory.AddNewIntersection(ref(upstream), ref(plane))
    group.AppendHybridShape(curve)
    curve.Name = key
    part.UpdateObject(curve)
    part.Update()
    return {"section": measure(doc, curve), "rule": asdict(station), "protected": original}


def inspect(doc, command, initial, *, workspace, station):
    if initial["rule"] != asdict(station):
        raise ValueError("Section rule changed")
    actual = measure(doc, created(doc, fingerprint(command)))
    audit = compare_protected(initial["protected"], snapshot(workspace, doc, command["args"]["parent"]))
    unchanged = all(row["passed"] for row in audit.values())
    checks = verify_section(station, initial["section"], actual)
    return {**checks, "section": actual, "rule": asdict(station), "protected_regions": audit,
            "protected_unchanged": unchanged,
            "passed": unchanged and checks["meets_rule"] and checks["reopened_consistent"]}


def apply(workspace, station, command):
    return workspace.apply(command, build=partial(build, workspace=workspace, station=station),
                           inspect=partial(inspect, workspace=workspace, station=station))
