"""Extend both ends independently, then measure associative clock stations in the local frame."""
from math import dist

from ai_cad.operators.geometry.frame import ON_PLANE, local
from ai_cad.domain.steering_wheel.rim_stations import ENDS, RESIDUAL, STATIONS, crossing, locate, projection
from ai_cad.operators.geometry.symmetry import MM
from ai_cad.operators.cad import Operations
from .rim_chain import GROUP, ORDERED, RAW, measure, verify_frame


def context(ops, parent, args, stations):
    rim = parent["rim"] if stations else parent
    verify_frame(ops, rim["frame"])
    if not measure(ops, rim["chain"], rim["inverse"])["passed"]:
        raise ValueError("Changed rim")
    return parent, rim, (GROUP, ORDERED if rim["inverse"] else RAW)


def extend(ops, curve, frame, name):
    tip = 0 if name == "twelve" else 6
    start = ops.curve(curve)[1][tip:tip+3]
    feature = GROUP, name+"_Extended"
    created = False

    def probe(length):
        nonlocal created
        if not created:
            ops.extrapolate(feature, curve, start, RESIDUAL, length)
            created = True
        else:
            ops.set_extension(feature, length)
        return local(frame, ops.curve(feature)[1][tip:tip+3])[1]

    return crossing(local(frame, start)[1], probe)


def read_extensions(ops, rim, trials):
    result = {}
    for name in ENDS:
        feature = GROUP, name+"_Extended"
        length, samples = ops.curve(feature)
        tip = 0 if name == "twelve" else 6
        opposite = 6-tip
        end = local(rim["frame"], samples[tip:tip+3])[1]
        amount = ops.extension(feature)
        expected = trials[name]
        ok = (ops.current(feature) and end > ON_PLANE
              and abs(amount-expected["length_mm"]) <= MM and abs(end-expected["signed_end_mm"]) <= RESIDUAL
              and abs(length-rim["curve_mm"]-amount) <= ON_PLANE
              and dist(samples[opposite:opposite+3], rim["samples_mm"][opposite:opposite+3]) <= ON_PLANE)
        result[name] = dict(expected, actual_mm=amount, end_mm=end, curve_mm=length, passed=bool(ok))
    return result


def station_curve(curve, name):
    return curve if name == "nine" else (GROUP, name+"_Extended")


def place(ops, curve, frame, name):
    length, samples = ops.curve(curve)
    reverse = name == "six"
    point = GROUP, name+"_Station"
    ops.point_on_curve(point, curve, .5, reverse, update=False)

    def sample(ratio):
        if ratio in (0., 1.):
            xyz = samples[:3] if ratio == int(reverse) else samples[6:]
        else:
            ops.set_ratio(point, ratio)
            xyz = ops.point(point)
        return projection(name, local(frame, xyz))[0]

    return locate(length, name, sample)


def read_stations(ops, curve, rim, ratios):
    frame = rim["frame"]
    results = {}
    for name in STATIONS:
        point = GROUP, name+"_Station"
        support = station_curve(curve, name)
        xyz = ops.point(point)
        ratio = ops.ratio(point)
        residual, radius = projection(name, local(frame, xyz))
        length = ops.curve(support)[0]
        gap = ops.gap(point, support)
        position = length * ratio - (length-rim["curve_mm"])
        if name == "six":
            position = rim["curve_mm"] - position
        ok = (ops.current(point) and 0 < ratio < 1 and abs(ratio-ratios[name])*length <= RESIDUAL
              and abs(residual) <= RESIDUAL and radius > RESIDUAL and 0 <= gap <= ON_PLANE
              and (name != "nine" or dist(xyz, frame["seed_mm"]) <= ON_PLANE))
        results[name] = dict(point_mm=xyz, ratio=ratio, residual_mm=residual, radius_mm=radius,
                             curve_gap_mm=gap, arc_from_start_mm=position, passed=bool(ok))
    return results


def verify(ops, rim, curve, trials, ratios):
    extensions = read_extensions(ops, rim, trials)
    result = dict(rim=rim, extensions=extensions, passed=all(x["passed"] for x in extensions.values()))
    if ratios:
        rows = read_stations(ops, curve, rim, ratios)
        a, b, c = (rows[k]["arc_from_start_mm"] for k in ("twelve", "nine", "six"))
        result.update(stations=rows, passed=result["passed"] and a < b < c and all(x["passed"] for x in rows.values()))
    return result


def build(ops: Operations, parent, args, *, stations):
    previous, rim, curve = context(ops, parent, args, stations)

    ratios = {}
    if stations:
        trials = previous["extensions"]
        if not verify(ops, rim, curve, trials, {})["passed"]:
            raise ValueError("Missing verified overtravel")
        for name in STATIONS:
            ratios[name] = place(ops, station_curve(curve, name), rim["frame"], name)
    else:
        trials = {name: extend(ops, curve, rim["frame"], name) for name in ENDS}
    ops.update()
    return verify(ops, rim, curve, trials, ratios)


def inspect(ops: Operations, parent, args, initial, stations):
    _, rim, curve = context(ops, parent, args, stations)
    rows = initial.get("stations", {})
    actual = verify(ops, rim, curve, initial["extensions"], {k: v["ratio"] for k, v in rows.items()})
    actual["passed"] = (initial["passed"] and actual["passed"] and all(
        dist(v["point_mm"], actual["stations"][k]["point_mm"]) <= RESIDUAL for k, v in rows.items()))
    return actual
