"""Split one verified continuous rim and measure the actual retained sides."""
from math import dist

from ai_cad.operators.geometry.rim_chain import ON_PLANE
from ai_cad.operators.geometry.rim_trim import RULE, intervals, ratios
from .geometry import _vector
from .rim_stations import GROUP, context, geometry, station_curve, verify


def prepare(doc, command, workspace, role):
    previous, rim, curve = context(doc, command, workspace, role, True)
    positions = {k: v["ratio"] for k, v in previous["stations"].items()}
    checked = verify(doc, rim, curve, previous["extensions"], positions)
    if not checked["passed"]:
        raise ValueError("Unverified rim stations")
    length = rim["curve_mm"]
    cuts = intervals(length, *(checked["stations"][k]["arc_from_start_mm"]
                               for k in ("twelve", "nine", "six")))
    return doc.Part.HybridBodies.Item(GROUP), curve, length, cuts


def read(doc, group, curve, length, cuts):
    part = doc.Part
    ref = part.CreateReferenceFromObject
    spa = doc.GetWorkbench("SPAWorkbench")
    guides = {}
    for name, arcs in cuts.items():
        points = []
        errors = []
        for i, value in enumerate(ratios(name, arcs, length)):
            point = group.HybridShapes.Item(f"{name}_Cut{i+1}")
            m = spa.GetMeasurable(ref(point))
            if not part.IsUpToDate(point) or not 0 <= m.GetMinimumDistance(ref(curve)) <= ON_PLANE:
                raise ValueError("Detached cut")
            errors.append(abs(float(point.Ratio.Value)-value)*length)
            points.append(_vector(m, "GetPoint", 3))
        support = station_curve(group, curve, name)
        total, ends = geometry(doc, support)
        if name == "twelve":
            points.insert(0, ends[:3])
            expected = arcs[0] + total - length
        elif name == "six":
            points.append(ends[6:])
            expected = total - arcs[0]
        else:
            expected = arcs[1]-arcs[0]
        split = group.HybridShapes.Item(name+"_Guide")
        actual, samples = geometry(doc, split)
        errors.extend((abs(actual-expected), dist(samples[:3], points[0]), dist(samples[6:], points[1])))
        ok = part.IsUpToDate(split) and all(0 <= v <= ON_PLANE for v in errors)
        guides[name] = dict(cuts_mm=list(arcs), expected_mm=expected, length_mm=actual,
                            endpoints_mm=[samples[:3], samples[6:]], max_error_mm=max(errors), passed=bool(ok))
    return dict(rule=RULE, raw_mm=length, guides=guides, passed=all(g["passed"] for g in guides.values()))


def build(doc, command, guard, *, workspace, role):
    group, curve, length, cuts = prepare(doc, command, workspace, role)
    part = doc.Part
    factory = part.HybridShapeFactory
    ref = part.CreateReferenceFromObject
    for name, arcs in cuts.items():
        points = []
        for i, value in enumerate(ratios(name, arcs, length)):
            guard()
            point = factory.AddNewPointOnCurveFromPercent(ref(curve), value, name == "six")
            point.Name = f"{name}_Cut{i+1}"
            group.AppendHybridShape(point)
            part.UpdateObject(point)
            points.append(ref(point))
        guard()
        support = station_curve(group, curve, name)
        split = factory.AddNewHybridSplit(ref(support), points[0], 1 if name == "twelve" else -1)
        if name == "nine":
            split.AddCuttingElem(points[1], 1)
        split.Name = name+"_Guide"
        group.AppendHybridShape(split)
        part.UpdateObject(split)
    guard()
    part.Update()
    return read(doc, group, curve, length, cuts)


def inspect(doc, command, initial, *, workspace, role):
    result = read(doc, *prepare(doc, command, workspace, role))
    for k, row in result["guides"].items():
        prior = initial["guides"][k]
        row["passed"] = row["passed"] and abs(row["length_mm"]-prior["length_mm"]) <= ON_PLANE and all(
            dist(a, b) <= ON_PLANE for a, b in zip(row["endpoints_mm"], prior["endpoints_mm"], strict=True))
    result["passed"] = initial["passed"] and all(g["passed"] for g in result["guides"].values())
    return result
