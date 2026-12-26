"""Twelve-o'clock construction offsets on the current ZX plane, measured locally."""
from math import dist

from ai_cad.operators.geometry.local_frame import cross
from ai_cad.operators.geometry.material_offset import LAYERS, invert, side, thickness
from ai_cad.operators.geometry.rim_chain import ON_PLANE
from ai_cad.operators.geometry.symmetry import unit
from .geometry import _vector, distance
from .inventory import objects
from .projected_gap import supports
from .rim_stations import geometry
from .section_roles import CENTERS, GROUP as SOURCES
from .symmetry import GROUP as DATUM

GROUP = "TwelveMaterialOffsets"


def context(doc, command, workspace, role):
    args = command["args"]
    layers = {k: args[k] for k in LAYERS}
    upstream = workspace.lookup(args["parent"])[1]["readback"]
    supports(doc, role)
    part = doc.Part
    spa = doc.GetWorkbench("SPAWorkbench")
    ref = part.CreateReferenceFromObject
    plane = part.HybridBodies.Item(DATUM).HybridShapes.Item("SymmetryPlane")
    center = part.HybridBodies.Item(CENTERS).HybridShapes.Item("twelve_Center")
    if not upstream["passed"] or not all(part.IsUpToDate(f) for f in (plane, center)):
        raise ValueError("Stale material supports")
    vectors = _vector(spa.GetMeasurable(ref(plane)), "GetPlane", 9)
    normal = unit(cross(vectors[3:6], vectors[6:]))
    target = _vector(spa.GetMeasurable(ref(center)), "GetPoint", 3)
    sources = {}
    for i in range(1, 6):
        name = "twelve_Source"+str(i)
        source = part.HybridBodies.Item(SOURCES).HybridShapes.Item(name)
        length, samples = geometry(doc, source)
        before = upstream["curves"][name]
        if not (part.IsUpToDate(source) and abs(length-before["length_mm"]) <= ON_PLANE
                and dist(samples, before["samples_mm"]) <= ON_PLANE and source.Elem.DisplayName == before["parent"]):
            raise ValueError("Changed material edge")
        sources[name] = source, samples
    return layers, thickness(layers), plane, normal, target, sources


def read(doc, data, flipped):
    layers, total, plane, normal, target, sources = data
    part = doc.Part
    shapes = part.HybridBodies.Item(GROUP).HybridShapes
    ref = part.CreateReferenceFromObject
    rows = {}
    for name, (source, samples) in sources.items():
        feature = shapes.Item(name+"_Offset")
        observed = side(distance(doc, source, feature), target, total)
        value = float(feature.Offset.Value)
        reverse = bool(feature.InvertDirection)
        length, points = geometry(doc, feature)
        ok = (part.IsUpToDate(feature) and observed["toward"] and abs(value-total) <= ON_PLANE
              and length > ON_PLANE and reverse == (invert(samples, normal, target) ^ flipped[name])
              and feature.CurveOffseted.DisplayName == ref(source).DisplayName
              and feature.Support.DisplayName == ref(plane).DisplayName)
        rows[name] = dict(observed, offset_mm=value, reversed=reverse, length_mm=length,
                          samples_mm=points, passed=bool(ok))
    return dict(layers_mm=layers, total_mm=total, center_mm=target, flipped=flipped,
                offsets=rows, passed=all(v["passed"] for v in rows.values()))


def build(doc, command, guard, *, workspace, role):
    data = context(doc, command, workspace, role)
    _, total, plane, normal, target, sources = data
    part = doc.Part
    if any(group.Name == GROUP for group in objects(part.HybridBodies)):
        raise ValueError("Material offsets already exist")
    guard()
    group = part.HybridBodies.Add()
    group.Name = GROUP
    ref = part.CreateReferenceFromObject
    flipped = {}
    for name, (source, samples) in sources.items():
        reverse = invert(samples, normal, target)
        guard()
        curve = part.HybridShapeFactory.AddNewCurvePar(ref(source), ref(plane), total, reverse, False)
        curve.Name = name+"_Offset"
        group.AppendHybridShape(curve)
        part.UpdateObject(curve)
        flipped[name] = not side(distance(doc, source, curve), target, total)["toward"]
        if flipped[name]:
            guard()
            curve.InvertDirection = not reverse
            part.UpdateObject(curve)
    guard()
    part.Update()
    return read(doc, data, flipped)


def inspect(doc, command, initial, *, workspace, role):
    result = read(doc, context(doc, command, workspace, role), initial["flipped"])
    result["passed"] = (initial["passed"] and result["passed"]
                        and dist(result["center_mm"], initial["center_mm"]) <= ON_PLANE
                        and all(dist(row["samples_mm"], initial["offsets"][k]["samples_mm"]) <= ON_PLANE
                                for k, row in result["offsets"].items()))
    return result
