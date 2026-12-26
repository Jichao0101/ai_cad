"""Twelve-o'clock construction offsets on the current ZX plane, measured locally."""
from math import dist

from ai_cad.operators.geometry.local_frame import cross
from ai_cad.domain.steering_wheel.material_stack import LAYERS, NAMES, thickness, side
from ai_cad.operators.geometry.offset import invert
from ai_cad.operators.geometry.frame import ON_PLANE
from ai_cad.operators.geometry.symmetry import unit
from ai_cad.operators.cad import Operations
from ai_cad.operators.cad.offset_curve import offset_curve
from .references import PLANE
from .section_roles import CENTERS, GROUP as SOURCES

GROUP = "TwelveMaterialOffsets"
CENTER = CENTERS, "twelve_Center"


def context(ops, upstream, args):
    layers = {k: args[k] for k in LAYERS}
    total = thickness(layers)
    if not upstream["passed"] or not all(ops.current(f) for f in (PLANE, CENTER)):
        raise ValueError("Stale material supports")
    vectors = ops.plane(PLANE)
    normal = unit(cross(vectors[3:6], vectors[6:]))
    target = ops.point(CENTER)
    sources = {}
    for name in NAMES:
        source = SOURCES, name
        length, samples = ops.curve(source)
        before = upstream["curves"][name]
        parent, isolated = ops.extraction(source)
        if not (ops.current(source) and isolated and abs(length-before["length_mm"]) <= ON_PLANE
                and dist(samples, before["samples_mm"]) <= ON_PLANE and parent == before["parent"]):
            raise ValueError("Changed material edge")
        sources[name] = source, samples
    return layers, total, normal, target, sources


def read(ops, data, flipped):
    layers, total, normal, target, sources = data
    rows = {}
    for name, (source, samples) in sources.items():
        feature = GROUP, name+"_Offset"
        observed = side(ops.closest(source, feature), target, total)
        value, reverse, linked = ops.offset_state(feature, source, PLANE)
        length, points = ops.curve(feature)
        ok = (ops.current(feature) and observed["toward"] and abs(value-total) <= ON_PLANE
              and length > ON_PLANE and reverse == (invert(samples, normal, target) ^ flipped[name]) and linked)
        rows[name] = dict(observed, offset_mm=value, reversed=reverse, length_mm=length,
                          samples_mm=points, passed=bool(ok))
    return dict(layers_mm=layers, total_mm=total, center_mm=target, flipped=flipped,
                offsets=rows, passed=all(v["passed"] for v in rows.values()))


def build(ops: Operations, parent, args):
    data = context(ops, parent, args)
    _, total, normal, target, sources = data
    ops.create_group(GROUP)
    flipped = {}
    for name, (source, samples) in sources.items():
        reverse = invert(samples, normal, target)
        dest = GROUP, name+"_Offset"
        offset_curve(ops, dest, source, PLANE, total, reverse)
        flipped[name] = not side(ops.closest(source, dest), target, total)["toward"]
        if flipped[name]:
            ops.reverse_offset(dest, not reverse)
    ops.update()
    return read(ops, data, flipped)


def inspect(ops: Operations, parent, args, initial):
    result = read(ops, context(ops, parent, args), initial["flipped"])
    result["passed"] = (initial["passed"] and result["passed"]
                        and dist(result["center_mm"], initial["center_mm"]) <= ON_PLANE
                        and all(dist(row["samples_mm"], initial["offsets"][k]["samples_mm"]) <= ON_PLANE
                                for k, row in result["offsets"].items()))
    return result
