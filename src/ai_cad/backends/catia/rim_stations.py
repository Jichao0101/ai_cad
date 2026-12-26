"""Extend both ends independently, then measure associative clock stations in the local frame."""
from math import dist

from ai_cad.operators.geometry.rim_chain import ON_PLANE, local
from ai_cad.operators.geometry.rim_stations import ENDS, RESIDUAL, STATIONS, crossing, locate, projection
from ai_cad.operators.geometry.symmetry import DIRECTION, MM
from .geometry import _vector
from .local_frame import AXIS
from .projected_gap import supports, vertices
from .rim_chain import GROUP, ORDERED, RAW, measure


def context(doc, command, workspace, role, stations):
    previous = workspace.lookup(command["args"]["parent"])[1]["readback"]
    rim = previous["rim"] if stations else previous
    frame = rim["frame"]
    part = doc.Part
    axis = part.AxisSystems.Item(AXIS)
    shapes = part.HybridBodies.Item(GROUP).HybridShapes
    curve = shapes.Item(ORDERED if rim["inverse"] else RAW)
    seed = supports(doc, role)[0].HybridShapes.Item("ClosestSurfacePoint")
    spa = doc.GetWorkbench("SPAWorkbench")
    point = spa.GetMeasurable(part.CreateReferenceFromObject(seed))
    verified = measure(doc, rim["chain"], rim["inverse"], point)
    if (not verified["passed"] or not part.IsUpToDate(axis)
            or dist(_vector(point, "GetPoint", 3), frame["seed_mm"]) > MM
            or dist(_vector(axis, "GetOrigin", 3), frame["origin_mm"]) > MM
            or any(dist(_vector(axis, "Get"+k.upper()+"Axis", 3), frame[k]) > DIRECTION for k in "xyz")):
        raise ValueError("Changed rim or station frame")
    return previous, rim, curve


def geometry(doc, feature):
    m = doc.GetWorkbench("SPAWorkbench").GetMeasurable(doc.Part.CreateReferenceFromObject(feature))
    return float(m.Length), _vector(m, "GetPointsOnCurve", 9)


def extend(doc, guard, group, curve, frame, name):
    part = doc.Part
    tip = 0 if name == "twelve" else 6
    start = geometry(doc, curve)[1][tip:tip+3]
    boundary, = [r for p, r in vertices(doc, curve) if dist(p, start) <= RESIDUAL]
    feature = None

    def probe(length):
        nonlocal feature
        guard()
        if feature is None:
            ref = part.CreateReferenceFromObject(curve)
            feature = part.HybridShapeFactory.AddNewExtrapolLength(boundary, ref, length)
            feature.ContinuityType = 1
            feature.SetAssemble(True)
            feature.Name = name+"_Extended"
            group.AppendHybridShape(feature)
        else:
            feature.GetLength(1).Value = length
        part.UpdateObject(feature)
        return local(frame, geometry(doc, feature)[1][tip:tip+3])[1]

    return crossing(local(frame, start)[1], probe)


def read_extensions(doc, rim, trials):
    shapes = doc.Part.HybridBodies.Item(GROUP).HybridShapes
    result = {}
    for name in ENDS:
        feature = shapes.Item(name+"_Extended")
        length, samples = geometry(doc, feature)
        tip = 0 if name == "twelve" else 6
        opposite = 6-tip
        end = local(rim["frame"], samples[tip:tip+3])[1]
        amount = float(feature.GetLength(1).Value)
        expected = trials[name]
        ok = (doc.Part.IsUpToDate(feature) and end > ON_PLANE
              and abs(amount-expected["length_mm"]) <= MM and abs(end-expected["signed_end_mm"]) <= RESIDUAL
              and abs(length-rim["curve_mm"]-amount) <= ON_PLANE
              and dist(samples[opposite:opposite+3], rim["samples_mm"][opposite:opposite+3]) <= ON_PLANE)
        result[name] = dict(expected, actual_mm=amount, end_mm=end, curve_mm=length, passed=bool(ok))
    return result


def station_curve(group, curve, name):
    return curve if name == "nine" else group.HybridShapes.Item(name+"_Extended")


def place(doc, guard, group, curve, frame, name):
    part = doc.Part
    ref = part.CreateReferenceFromObject
    spa = doc.GetWorkbench("SPAWorkbench")
    length, samples = geometry(doc, curve)
    reverse = name == "six"
    guard()
    point = part.HybridShapeFactory.AddNewPointOnCurveFromPercent(ref(curve), .5, reverse)
    point.Name = name+"_Station"
    group.AppendHybridShape(point)

    def sample(ratio):
        if ratio in (0., 1.):
            xyz = samples[:3] if ratio == int(reverse) else samples[6:]
        else:
            guard()
            point.Ratio.Value = ratio
            part.UpdateObject(point)
            xyz = _vector(spa.GetMeasurable(ref(point)), "GetPoint", 3)
        return projection(name, local(frame, xyz))[0]

    return locate(length, name, sample)


def read_stations(doc, group, curve, rim, ratios):
    part = doc.Part
    ref = part.CreateReferenceFromObject
    spa = doc.GetWorkbench("SPAWorkbench")
    frame = rim["frame"]
    results = {}
    for name in STATIONS:
        point = group.HybridShapes.Item(name+"_Station")
        support = station_curve(group, curve, name)
        m = spa.GetMeasurable(ref(point))
        xyz = _vector(m, "GetPoint", 3)
        ratio = float(point.Ratio.Value)
        residual, radius = projection(name, local(frame, xyz))
        length = float(spa.GetMeasurable(ref(support)).Length)
        gap = float(m.GetMinimumDistance(ref(support)))
        position = length * ratio - (length-rim["curve_mm"])
        if name == "six":
            position = rim["curve_mm"] - position
        ok = (part.IsUpToDate(point) and 0 < ratio < 1 and abs(ratio-ratios[name])*length <= RESIDUAL
              and abs(residual) <= RESIDUAL and radius > RESIDUAL and 0 <= gap <= ON_PLANE
              and (name != "nine" or dist(xyz, frame["seed_mm"]) <= ON_PLANE))
        results[name] = dict(point_mm=xyz, ratio=ratio, residual_mm=residual, radius_mm=radius,
                             curve_gap_mm=gap, arc_from_start_mm=position, passed=bool(ok))
    return results


def verify(doc, rim, curve, trials, ratios):
    extensions = read_extensions(doc, rim, trials)
    result = dict(rim=rim, extensions=extensions, passed=all(x["passed"] for x in extensions.values()))
    if ratios:
        group = doc.Part.HybridBodies.Item(GROUP)
        rows = read_stations(doc, group, curve, rim, ratios)
        a, b, c = (rows[k]["arc_from_start_mm"] for k in ("twelve", "nine", "six"))
        result.update(stations=rows, passed=result["passed"] and a < b < c and all(x["passed"] for x in rows.values()))
    return result


def build(doc, command, guard, *, workspace, role, stations):
    previous, rim, curve = context(doc, command, workspace, role, stations)
    group = doc.Part.HybridBodies.Item(GROUP)
    ratios = {}
    if stations:
        trials = previous["extensions"]
        if not verify(doc, rim, curve, trials, {})["passed"]:
            raise ValueError("Missing verified overtravel")
        for name in STATIONS:
            ratios[name] = place(doc, guard, group, station_curve(group, curve, name), rim["frame"], name)
    else:
        trials = {name: extend(doc, guard, group, curve, rim["frame"], name) for name in ENDS}
    guard()
    doc.Part.Update()
    return verify(doc, rim, curve, trials, ratios)


def inspect(doc, command, initial, *, workspace, role, stations):
    _, rim, curve = context(doc, command, workspace, role, stations)
    rows = initial.get("stations", {})
    actual = verify(doc, rim, curve, initial["extensions"], {k: v["ratio"] for k, v in rows.items()})
    actual["passed"] = (initial["passed"] and actual["passed"] and all(
        dist(v["point_mm"], actual["stations"][k]["point_mm"]) <= RESIDUAL for k, v in rows.items()))
    return actual
