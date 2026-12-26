"""Split one verified continuous rim and measure the actual retained sides."""
from math import dist

from ai_cad.operators.geometry.frame import ON_PLANE
from ai_cad.domain.steering_wheel.rim_trim import RULE, intervals, ratios
from ai_cad.operators.cad import Operations
from .rim_stations import GROUP, context, station_curve, verify


def prepare(ops, parent, args):
    previous, rim, curve = context(ops, parent, args, True)
    positions = {k: v["ratio"] for k, v in previous["stations"].items()}
    checked = verify(ops, rim, curve, previous["extensions"], positions)
    if not checked["passed"]:
        raise ValueError("Unverified rim stations")
    length = rim["curve_mm"]
    cuts = intervals(length, *(checked["stations"][k]["arc_from_start_mm"]
                               for k in ("twelve", "nine", "six")))
    return curve, length, cuts


def read(ops, curve, length, cuts):
    guides = {}
    for name, arcs in cuts.items():
        points = []
        errors = []
        for i, value in enumerate(ratios(name, arcs, length)):
            point = GROUP, f"{name}_Cut{i+1}"
            if not ops.current(point) or not 0 <= ops.gap(point, curve) <= ON_PLANE:
                raise ValueError("Detached cut")
            errors.append(abs(ops.ratio(point)-value)*length)
            points.append(ops.point(point))
        support = station_curve(curve, name)
        total, ends = ops.curve(support)
        if name == "twelve":
            points.insert(0, ends[:3])
            expected = arcs[0] + total - length
        elif name == "six":
            points.append(ends[6:])
            expected = total - arcs[0]
        else:
            expected = arcs[1]-arcs[0]
        split = GROUP, name+"_Guide"
        actual, samples = ops.curve(split)
        errors.extend((abs(actual-expected), dist(samples[:3], points[0]), dist(samples[6:], points[1])))
        ok = ops.current(split) and all(0 <= v <= ON_PLANE for v in errors)
        guides[name] = dict(cuts_mm=list(arcs), expected_mm=expected, length_mm=actual,
                            endpoints_mm=[samples[:3], samples[6:]], max_error_mm=max(errors), passed=bool(ok))
    return dict(rule=RULE, raw_mm=length, guides=guides, passed=all(g["passed"] for g in guides.values()))


def build(ops: Operations, parent, args):
    curve, length, cuts = prepare(ops, parent, args)
    for name, arcs in cuts.items():
        points = []
        for i, value in enumerate(ratios(name, arcs, length)):
            point = GROUP, f"{name}_Cut{i+1}"
            ops.point_on_curve(point, curve, value, name == "six")
            points.append((point, 1 if name == "twelve" or i else -1))
        ops.split((GROUP, name+"_Guide"), station_curve(curve, name), points)
    ops.update()
    return read(ops, curve, length, cuts)


def inspect(ops: Operations, parent, args, initial):
    result = read(ops, *prepare(ops, parent, args))
    for k, row in result["guides"].items():
        prior = initial["guides"][k]
        row["passed"] = row["passed"] and abs(row["length_mm"]-prior["length_mm"]) <= ON_PLANE and all(
            dist(a, b) <= ON_PLANE for a, b in zip(row["endpoints_mm"], prior["endpoints_mm"], strict=True))
    result["passed"] = initial["passed"] and all(g["passed"] for g in result["guides"].values())
    return result
