"""Bind the layer stack and project the resulting curves onto the twelve-o'clock ZX sketch."""
from math import dist

from ai_cad.domain.steering_wheel.material_stack import LAYERS, NAMES, side, thickness
from ai_cad.operators.geometry.frame import ON_PLANE
from ai_cad.operators.geometry.projection import compare
from ai_cad.operators.cad import Operations
from .references import AXIS, PLANE
from .material_offset import GROUP, SOURCES, CENTER

SKETCH = GROUP, "TwelveSection"
PREFIX = "Rim12_"


def sketch_frame(ops):
    frame = ops.frame(AXIS)
    return frame["origin_mm"] + frame["x"] + frame["z"]


def bind(ops, expected):
    layers = expected["layers_mm"]
    total = thickness(layers)
    if not expected["passed"] or ops.has_parameter_prefix(PREFIX):
        raise ValueError("Invalid material source or duplicate parameters")
    for name in NAMES:
        curve = GROUP, name+"_Offset"
        length, samples = ops.curve(curve)
        previous = expected["offsets"][name]
        amount, _, linked = ops.offset_state(curve, (SOURCES, name), PLANE)
        if not (linked and abs(amount-total) <= ON_PLANE and ops.current(curve)
                and abs(length-previous["length_mm"]) <= ON_PLANE
                and dist(samples, previous["samples_mm"]) <= ON_PLANE):
            raise ValueError("Changed material offset")
    terms = [ops.dimension(PREFIX+k, layers[k]) for k in LAYERS]
    for name in NAMES:
        ops.link_offset((GROUP, name+"_Offset"), PREFIX+name, " + ".join(terms))
    ops.update()


def project(ops):
    projections = []
    for i, name in enumerate(NAMES, 1):
        curve = GROUP, name+"_Offset"
        ops.point_on_curve((GROUP, name+"_Mid"), curve, .5, False)
        projections.append((curve, 100+i))
    ops.project_curves(SKETCH, PLANE, sketch_frame(ops), projections)
    ops.update()


def read(ops, layers):
    if dist(ops.sketch_frame(SKETCH), sketch_frame(ops)) > 1e-6:
        raise ValueError("Changed section frame")
    actual = {k: ops.length_value(PREFIX+k) for k in LAYERS}
    total = thickness(actual)
    if not all(abs(actual[k]-layers[k]) <= 1e-6 for k in LAYERS):
        raise ValueError("Changed layer input")
    target = ops.point(CENTER)
    rows = {}
    for i, name in enumerate(NAMES, 1):
        curve = GROUP, name+"_Offset"
        source = SOURCES, name
        mid = GROUP, name+"_Mid"
        if not ops.current(mid) or abs(ops.ratio(mid)-.5) > 1e-8:
            raise ValueError("Stale mid-curve reference")
        projected_length, projected, gap, construction = ops.projection(SKETCH, 100+i, mid)
        length, xyz = ops.curve(curve)
        check = compare(length, xyz, projected_length, projected, max(gap, ops.gap(mid, curve)), ON_PLANE)
        formula, inputs = ops.formula(curve)
        observed = side(ops.closest(source, curve), target, total)
        amount, _, linked = ops.offset_state(curve, source, PLANE)
        ok = (ops.current(curve) and linked and observed["toward"] and formula == PREFIX+name
              and inputs == [PREFIX+k for k in LAYERS]
              and abs(amount-total) <= 1e-6 and construction and check["passed"])
        rows[name] = dict(check, samples_mm=projected, length_mm=projected_length,
                          formula=formula, inputs=inputs, report_id=100+i,
                          minimum_mm=observed["minimum_mm"], passed=bool(ok))
    return dict(layers_mm=actual, total_mm=total, projections=rows, passed=all(r["passed"] for r in rows.values()))


def build(ops: Operations, parent, args):
    bind(ops, parent)
    project(ops)
    return read(ops, parent["layers_mm"])


def inspect(ops: Operations, parent, args, initial):
    result = read(ops, parent["layers_mm"])
    result["passed"] = initial["passed"] and result["passed"] and all(
        dist(v["samples_mm"], initial["projections"][k]["samples_mm"]) <= ON_PLANE
        for k, v in result["projections"].items())
    return result
