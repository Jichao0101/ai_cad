"""Signed search plane derived from this trial's symmetry plane."""
from math import dist, isfinite

from ai_cad.operators.geometry.symmetry import DIRECTION, MM, delta, plane_errors, sumprod
from .geometry import _vector
from .inventory import objects
from .symmetry import GROUP, measure

SUPPORT = "B10_ReferenceDistance"
OFFSET = "ReferenceOffset"


def read(doc, source, positive, signed):
    original = measure(doc, source, positive, True)
    part = doc.Part
    group, = [g for g in objects(part.HybridBodies) if g.Name == SUPPORT]
    shape = group.HybridShapes.Item(OFFSET)
    spa = doc.GetWorkbench("SPAWorkbench")
    values = _vector(spa.GetMeasurable(part.CreateReferenceFromObject(shape)), "GetPlane", 9)
    normal = original["actual_normal"]
    basis = original["basis"]
    actual = sumprod(delta(values[:3], basis["midpoints_mm"][0]), normal)
    direction_error = dist(normal, plane_errors(basis, values)["actual_normal"])
    parameter = float(shape.OffsetValue.Value)
    ok = (original["passed"] and part.IsUpToDate(shape) and abs(actual-signed) <= MM
          and abs(parameter-abs(signed)) <= MM and direction_error <= DIRECTION)
    return dict(passed=bool(ok), symmetry=original, signed_distance_mm=actual,
                offset_mm=parameter, direction_error=direction_error, point_mm=values[:3])


def build(doc, command, guard, *, source, positive):
    signed = command["args"]["offset"]
    part = doc.Part
    if any(g.Name == SUPPORT for g in objects(part.HybridBodies)):
        raise ValueError("Existing reference plane support")
    before = measure(doc, source, positive, True)
    if not before["passed"]:
        raise ValueError("Invalid upstream symmetry")
    plane = part.HybridBodies.Item(GROUP).HybridShapes.Item("SymmetryPlane")
    guard()
    group = part.HybridBodies.Add()
    group.Name = SUPPORT
    guard()
    offset = part.HybridShapeFactory.AddNewOffset(part.CreateReferenceFromObject(plane),
                                                 abs(float(signed)), signed < 0, 0.)
    offset.Name = OFFSET
    group.AppendHybridShape(offset)
    part.UpdateObject(offset)
    distance = read(doc, source, positive, signed)["signed_distance_mm"]
    if isfinite(distance) and abs(distance+signed) <= MM:
        guard()
        offset.OffsetDirection = not bool(offset.OffsetDirection)
        part.UpdateObject(offset)
    guard()
    part.Update()
    return dict(read(doc, source, positive, signed), original=before)


def inspect(doc, command, initial, *, source, positive):
    result = read(doc, source, positive, command["args"]["offset"])
    result["protected_unchanged"] = (initial["original"]["basis"] == initial["symmetry"]["basis"]
                                     == result["symmetry"]["basis"])
    result["passed"] = (initial["passed"] and result["passed"] and result["protected_unchanged"]
                        and abs(initial["signed_distance_mm"]-result["signed_distance_mm"]) <= MM)
    return result
