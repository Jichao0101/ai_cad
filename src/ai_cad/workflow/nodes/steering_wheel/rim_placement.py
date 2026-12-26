"""Create section target points relative to the current associative frame."""
from math import dist

from ai_cad.operators.geometry.frame import ON_PLANE, local
from ai_cad.domain.steering_wheel.rim_placement import position, required
from ai_cad.operators.cad import Operations
from .references import AXIS
from .rim_sections import GROUP as SECTIONS

GROUP = "RimPlacement"


def context(ops, data, args):
    solution = position(data, {key: args[key] for key in required(data)})
    frame = ops.frame(AXIS)
    for k, row in data["extrema"].items():
        feature = SECTIONS, k+"_Outer"
        point = ops.unique_point(feature)
        x, y, z = local(frame, point)
        u, residual = (y, x) if k == "nine" else (x, y)
        if not (ops.current(feature) and dist(point, row["point_mm"]) <= ON_PLANE
                and dist([u, z], row["uv_mm"]) <= ON_PLANE and abs(residual) <= ON_PLANE):
            raise ValueError("Stale section reference")
    return solution, frame


def coordinates(clock, uv):
    u, v = uv
    return (0., u, v) if clock == "nine" else (u, 0., v)


def read(ops, solution, frame):
    errors = {}
    for k, uv in solution["targets_uv_mm"].items():
        point = GROUP, k+"_Center"
        if not ops.current(point) or not ops.uses_axis(point, AXIS):
            raise ValueError("Lost frame binding")
        errors[k] = dist(local(frame, ops.point(point)), coordinates(k, uv))
    return dict(solution, errors_mm=errors, passed=max(errors.values()) <= ON_PLANE)


def build(ops: Operations, parent, args):
    solution, frame = context(ops, parent, args)
    ops.create_group(GROUP)
    for k, uv in solution["targets_uv_mm"].items():
        ops.local_point((GROUP, k+"_Center"), AXIS, coordinates(k, uv))
    ops.update()
    return read(ops, solution, frame)


def inspect(ops: Operations, parent, args, initial):
    result = read(ops, *context(ops, parent, args))
    result["passed"] = (initial["passed"] and result["passed"]
                        and initial["targets_uv_mm"] == result["targets_uv_mm"])
    return result
