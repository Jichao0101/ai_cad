"""Create section target points relative to the current associative frame."""
from math import dist

from ai_cad.operators.geometry.rim_chain import ON_PLANE, local
from ai_cad.operators.geometry.rim_placement import position, required
from .geometry import _vector
from .inventory import objects
from .local_frame import AXIS, point_positions
from .projected_gap import supports
from .rim_sections import GROUP as SECTIONS

GROUP = "RimPlacement"


def context(doc, command, workspace, role):
    args = command["args"]
    data = workspace.lookup(args["parent"])[1]["readback"]
    solution = position(data, {key: args[key] for key in required(data)})
    supports(doc, role)
    part = doc.Part
    axis = part.AxisSystems.Item(AXIS)
    if not part.IsUpToDate(axis):
        raise ValueError("Stale axis")
    frame = {k: _vector(axis, "Get"+k.upper()+"Axis", 3) for k in "xyz"}
    frame["origin_mm"] = _vector(axis, "GetOrigin", 3)
    for k, row in data["extrema"].items():
        feature = part.HybridBodies.Item(SECTIONS).HybridShapes.Item(k+"_Outer")
        point, = point_positions(doc, feature)
        x, y, z = local(frame, point)
        u, residual = (y, x) if k == "nine" else (x, y)
        if not (part.IsUpToDate(feature) and dist(point, row["point_mm"]) <= ON_PLANE
                and dist([u, z], row["uv_mm"]) <= ON_PLANE and abs(residual) <= ON_PLANE):
            raise ValueError("Stale section reference")
    return solution, part.CreateReferenceFromObject(axis), frame


def coordinates(clock, uv):
    u, v = uv
    return (0., u, v) if clock == "nine" else (u, 0., v)


def read(doc, solution, axis_ref, frame):
    part = doc.Part
    spa = doc.GetWorkbench("SPAWorkbench")
    group = part.HybridBodies.Item(GROUP)
    errors = {}
    for k, uv in solution["targets_uv_mm"].items():
        point = group.HybridShapes.Item(k+"_Center")
        m = spa.GetMeasurable(part.CreateReferenceFromObject(point))
        actual = local(frame, _vector(m, "GetPoint", 3))
        if not part.IsUpToDate(point) or point.RefAxisSystem.DisplayName != axis_ref.DisplayName:
            raise ValueError("Lost frame binding")
        errors[k] = dist(actual, coordinates(k, uv))
    return dict(solution, errors_mm=errors, passed=max(errors.values()) <= ON_PLANE)


def build(doc, command, guard, *, workspace, role):
    solution, axis_ref, frame = context(doc, command, workspace, role)
    part = doc.Part
    if any(b.Name == GROUP for b in objects(part.HybridBodies)):
        raise ValueError("Existing centers")
    guard()
    group = part.HybridBodies.Add()
    group.Name = GROUP
    for k, uv in solution["targets_uv_mm"].items():
        guard()
        point = part.HybridShapeFactory.AddNewPointCoord(*coordinates(k, uv))
        point.RefAxisSystem = axis_ref
        point.Name = k+"_Center"
        group.AppendHybridShape(point)
        part.UpdateObject(point)
    guard()
    part.Update()
    return read(doc, solution, axis_ref, frame)


def inspect(doc, command, initial, *, workspace, role):
    result = read(doc, *context(doc, command, workspace, role))
    result["passed"] = (initial["passed"] and result["passed"]
                        and initial["targets_uv_mm"] == result["targets_uv_mm"])
    return result
