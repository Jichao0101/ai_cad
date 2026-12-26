"""Build associative extracts from the current ZX section after target placement."""
from math import dist

from ai_cad.operators.geometry.frame import ON_PLANE, local
from ai_cad.domain.steering_wheel.section_roles import roles
from ai_cad.operators.cad import Operations
from .references import AXIS
from .rim_placement import GROUP as CENTERS, SECTIONS

GROUP = "RimSectionSources"
CURVE = SECTIONS, "ZX_Section"


def context(ops, source):
    frame = ops.frame(AXIS)
    if not source["passed"] or not ops.current(CURVE):
        raise ValueError("Invalid section supports")
    raw = []
    for row in ops.edges(CURVE):
        xyz = row["samples_mm"]
        raw.append(dict(points=[local(frame, xyz[i:i+3]) for i in (0, 3, 6)],
                        length=row["length_mm"], samples=xyz))
    selected = {}
    used = set()
    for clock in ("twelve", "six"):
        outer = SECTIONS, clock+"_Outer"
        extreme = ops.unique_point(outer)
        center = CENTERS, clock+"_Center"
        uv = source["targets_uv_mm"][clock]
        xyz = ops.point(center)
        if not (ops.current(outer) and ops.current(center)
                and dist(local(frame, xyz), [uv[0], 0, uv[1]]) <= ON_PLANE):
            raise ValueError("Target center changed")
        edges = [dict(e, gap=ops.edge_gap(CURVE, i, outer)) for i, e in enumerate(raw)]
        ids = roles(clock, edges, local(frame, extreme), uv)
        for n, i in enumerate(ids, 1):
            if i in used:
                raise ValueError("Duplicated material edge")
            used.add(i)
            selected[f"{clock}_Source{n}"] = (raw[i], i)
    return selected


def read(ops, selected):
    rows = {}
    for name, (source, _) in selected.items():
        feature = GROUP, name
        parent, isolated = ops.extraction(feature)
        length, samples = ops.curve(feature)
        forward = dist(samples, source["samples"])
        reverse = dist(samples[6:]+samples[3:6]+samples[:3], source["samples"])
        ok = (ops.current(feature) and isolated
              and abs(length-source["length"]) <= ON_PLANE and min(forward, reverse) <= ON_PLANE
              and max(forward, reverse) > ON_PLANE)
        rows[name] = dict(length_mm=length, samples_mm=samples, reversed=reverse < forward,
                          parent=parent, passed=bool(ok))
    return dict(curves=rows, passed=all(v["passed"] for v in rows.values()))


def build(ops: Operations, parent, args):
    selected = context(ops, parent)
    ops.create_group(GROUP)
    for name, (_, index) in selected.items():
        ops.extract((GROUP, name), CURVE, index)
    ops.update()
    return read(ops, selected)


def inspect(ops: Operations, parent, args, initial):
    selected = context(ops, parent)
    result = read(ops, selected)
    result["passed"] = result["passed"] and initial["passed"] and all(
        row["parent"] == initial["curves"][k]["parent"]
        and dist(row["samples_mm"], initial["curves"][k]["samples_mm"]) <= ON_PLANE
        for k, row in result["curves"].items())
    return result
