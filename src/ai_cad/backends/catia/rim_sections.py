"""Reuse verified construction planes to intersect the A-surface on the trimmed candidate."""
from math import dist, isfinite

from ai_cad.operators.geometry.rim_chain import ON_PLANE
from ai_cad.operators.geometry.rim_sections import CLOCKS, check_plane, section
from .geometry import _search, _vector
from .inventory import objects
from .local_frame import AXIS, ORIGIN, point_positions
from .projected_gap import supports
from .rim_chain import GROUP as RIM
from .rim_stations import geometry
from .symmetry import GROUP as DATUM

GROUP = "RimSections"


def context(doc, command, workspace, role):
    parent = workspace.lookup(command["args"]["parent"])[1]["readback"]
    part = doc.Part
    spa = doc.GetWorkbench("SPAWorkbench")
    ref = part.CreateReferenceFromObject
    axis = part.AxisSystems.Item(AXIS)
    if not part.IsUpToDate(axis) or not parent["passed"]:
        raise ValueError("Stale axis or guide")
    frame = {k: _vector(axis, "Get"+k.upper()+"Axis", 3) for k in "xyz"}
    frame["origin_mm"] = _vector(axis, "GetOrigin", 3)
    planes = {"ZX": part.HybridBodies.Item(DATUM).HybridShapes.Item("SymmetryPlane"),
              "ZY": part.HybridBodies.Item(ORIGIN).HybridShapes.Item("AuxiliaryPlane")}
    for kind, plane in planes.items():
        if not part.IsUpToDate(plane):
            raise ValueError("Outdated section support")
        check_plane(frame, kind, _vector(spa.GetMeasurable(ref(plane)), "GetPlane", 9))
    shapes = part.HybridBodies.Item(RIM).HybridShapes
    for k in CLOCKS:
        guide = shapes.Item(k+"_Guide")
        length, samples = geometry(doc, guide)
        expected = parent["guides"][k]
        if not (part.IsUpToDate(guide) and abs(length-expected["length_mm"]) <= ON_PLANE
                and dist(samples[:3]+samples[6:], sum(expected["endpoints_mm"], [])) <= ON_PLANE):
            raise ValueError("Guide changed")
    return frame, planes, supports(doc, role)[2], shapes


def read(doc, frame, planes, skin, shapes):
    part = doc.Part
    ref = part.CreateReferenceFromObject
    spa = doc.GetWorkbench("SPAWorkbench")
    group = part.HybridBodies.Item(GROUP).HybridShapes
    cuts, results = {}, {}
    for kind in planes:
        curve = group.Item(kind+"_Section")
        lengths = sorted(float(spa.GetMeasurable(r).Length) for _, r in _search(doc, curve, "Edge"))
        if not part.IsUpToDate(curve) or not lengths or not all(isfinite(v) and v > 0 for v in lengths):
            raise ValueError("Missing or invalid intersection")
        cuts[kind] = lengths
    for k, (kind, _, _) in CLOCKS.items():
        outer = group.Item(k+"_Outer")
        point, = point_positions(doc, outer)
        station = shapes.Item(k+"_Station")
        if not all(part.IsUpToDate(f) for f in (station, outer)):
            raise ValueError("Outdated extreme or guide station")
        m = spa.GetMeasurable(ref(station))
        guide_gap = float(m.GetMinimumDistance(ref(shapes.Item(k+"_Guide"))))
        curve_gap = float(spa.GetMeasurable(ref(outer)).GetMinimumDistance(ref(group.Item(kind+"_Section"))))
        results[k] = section(frame, k, point, _vector(m, "GetPoint", 3), guide_gap, curve_gap)
    return dict(edge_lengths_mm=cuts, extrema=results, passed=True)


def build(doc, command, guard, *, workspace, role):
    data = context(doc, command, workspace, role)
    frame, planes, skin, _ = data
    part = doc.Part
    ref = part.CreateReferenceFromObject
    factory = part.HybridShapeFactory
    if any(b.Name == GROUP for b in objects(part.HybridBodies)):
        raise ValueError("Existing rim sections")
    guard()
    group = part.HybridBodies.Add()
    group.Name = GROUP
    curves = {}
    for kind, plane in planes.items():
        guard()
        curve = factory.AddNewIntersection(ref(plane), ref(skin))
        curve.Name = kind+"_Section"
        group.AppendHybridShape(curve)
        part.UpdateObject(curve)
        curves[kind] = curve
    for k, (kind, i, sign) in CLOCKS.items():
        guard()
        direction = factory.AddNewDirectionByCoord(*frame["xy"[i]])
        outer = factory.AddNewExtremum(ref(curves[kind]), direction, int(sign > 0))
        outer.Name = k+"_Outer"
        group.AppendHybridShape(outer)
        part.UpdateObject(outer)
    guard()
    part.Update()
    return read(doc, *data)


def inspect(doc, command, initial, *, workspace, role):
    result = read(doc, *context(doc, command, workspace, role))
    result["passed"] = initial["passed"] and all(
        dist(v, initial["edge_lengths_mm"][k]) <= ON_PLANE for k, v in result["edge_lengths_mm"].items()
    ) and all(dist(row[field], initial["extrema"][k][field]) <= ON_PLANE
              for k, row in result["extrema"].items() for field in ("point_mm", "station_mm"))
    return result
