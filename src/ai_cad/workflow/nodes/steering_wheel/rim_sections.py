"""Reuse verified construction planes to intersect the A-surface on the trimmed candidate."""
from math import dist, isfinite

from ai_cad.operators.geometry.frame import ON_PLANE, local
from ai_cad.domain.steering_wheel.section_center import EPS, classify
from ai_cad.domain.steering_wheel.rim_sections import CLOCKS, check_plane, section
from ai_cad.operators.cad import Operations
from .references import AXIS, PLANE, ORIGIN
from .rim_chain import GROUP as RIM

GROUP = "RimSections"
PLANES = {"ZX": PLANE, "ZY": (ORIGIN, "AuxiliaryPlane")}


def context(ops, parent):
    frame = ops.frame(AXIS)
    if not parent["passed"]:
        raise ValueError("Stale guide")
    for kind, plane in PLANES.items():
        if not ops.current(plane):
            raise ValueError("Outdated section support")
        check_plane(frame, kind, ops.plane(plane))
    for k in CLOCKS:
        guide = RIM, k+"_Guide"
        length, samples = ops.curve(guide)
        expected = parent["guides"][k]
        if not (ops.current(guide) and abs(length-expected["length_mm"]) <= ON_PLANE
                and dist(samples[:3]+samples[6:], sum(expected["endpoints_mm"], [])) <= ON_PLANE):
            raise ValueError("Guide changed")
    return frame


def profile(ops, frame, extreme):
    curve = GROUP, "ZX_Section"
    edges = []
    for row in ops.edges(curve):
        pts = row["samples_mm"]
        samples = [local(frame, pts[i:i+3]) for i in (0, 3, 6)]
        gap = ops.edge_gap(curve, row["id"], (GROUP, "twelve_Outer"))
        if not isfinite(gap) or gap < 0:
            raise ValueError("Invalid edge distance")
        edge = dict(points=samples, length=row["length_mm"], gap=gap)
        edges.append(edge)
        if all(p[0] < 0 for p in samples):
            circle = ops.circle(curve, row["id"])
            if circle and isfinite(circle[1]) and circle[1] > EPS:
                edge["circle"] = local(frame, circle[0]), circle[1]
    return classify(edges, extreme)


def read(ops, frame):
    cuts, results = {}, {}
    for kind in PLANES:
        curve = GROUP, kind+"_Section"
        lengths = sorted(ops.edge_lengths(curve))
        if not ops.current(curve) or not lengths or not all(isfinite(v) and v > 0 for v in lengths):
            raise ValueError("Missing or invalid intersection")
        cuts[kind] = lengths
    for k, (kind, _, _) in CLOCKS.items():
        outer = GROUP, k+"_Outer"
        station = RIM, k+"_Station"
        if not all(ops.current(f) for f in (station, outer)):
            raise ValueError("Outdated extreme or guide station")
        results[k] = section(frame, k, ops.unique_point(outer), ops.point(station),
                             ops.gap(station, (RIM, k+"_Guide")), ops.gap(outer, (GROUP, kind+"_Section")))
    center = profile(ops, frame, results["twelve"]["uv_mm"])
    return dict(edge_lengths_mm=cuts, extrema=results, center12=center, passed=True)


def build(ops: Operations, parent, args):
    frame = context(ops, parent)
    ops.create_group(GROUP)
    for kind, plane in PLANES.items():
        ops.intersect((GROUP, kind+"_Section"), plane, None)
    for k, (kind, i, sign) in CLOCKS.items():
        ops.extremum((GROUP, k+"_Outer"), (GROUP, kind+"_Section"), frame["xy"[i]], sign > 0)
    ops.update()
    return read(ops, frame)


def inspect(ops: Operations, parent, args, initial):
    result = read(ops, context(ops, parent))
    before, after = initial["center12"], result["center12"]
    stable = all(before.get(k) == after.get(k) for k in ("status", "method", "edge_count", "samples"))
    if stable and before["edge_count"]:
        stable = abs(before["perimeter_mm"]-after["perimeter_mm"]) <= EPS
    if stable and before["center_uv_mm"] is not None:
        stable = (dist(before["center_uv_mm"], after["center_uv_mm"]) <= EPS
                  and abs(before["l1_mm"]-after["l1_mm"]) <= EPS)
    result["passed"] = stable and initial["passed"] and all(
        dist(v, initial["edge_lengths_mm"][k]) <= ON_PLANE for k, v in result["edge_lengths_mm"].items()
    ) and all(dist(row[field], initial["extrema"][k][field]) <= ON_PLANE
              for k, row in result["extrema"].items() for field in ("point_mm", "station_mm"))
    return result
