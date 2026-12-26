"""Build associative extracts from the current ZX section after target placement."""
from math import dist

from ai_cad.operators.geometry.rim_chain import ON_PLANE, local
from ai_cad.operators.geometry.section_roles import roles
from .geometry import _search, _vector
from .inventory import objects
from .local_frame import AXIS, point_positions
from .projected_gap import supports
from .rim_chain import editable
from .rim_placement import GROUP as CENTERS, SECTIONS
from .rim_stations import geometry

GROUP = "RimSectionSources"


def context(doc, command, workspace, role):
    source = workspace.lookup(command["args"]["parent"])[1]["readback"]
    supports(doc, role)
    part = doc.Part
    spa = doc.GetWorkbench("SPAWorkbench")
    ref = part.CreateReferenceFromObject
    axis = part.AxisSystems.Item(AXIS)
    frame = {k: _vector(axis, "Get"+k.upper()+"Axis", 3) for k in "xyz"}
    frame["origin_mm"] = _vector(axis, "GetOrigin", 3)
    sections = part.HybridBodies.Item(SECTIONS).HybridShapes
    curve = sections.Item("ZX_Section")
    if not source["passed"] or not part.IsUpToDate(curve) or not part.IsUpToDate(axis):
        raise ValueError("Invalid section supports")
    raw, refs = [], []
    for _, edge in _search(doc, curve, "Edge"):
        m = spa.GetMeasurable(edge)
        xyz = _vector(m, "GetPointsOnCurve", 9)
        raw.append(dict(points=[local(frame, xyz[i:i+3]) for i in (0, 3, 6)],
                        length=float(m.Length), samples=xyz))
        refs.append(edge)
    selected = {}
    used = set()
    for clock in ("twelve", "six"):
        outer = sections.Item(clock+"_Outer")
        extreme, = point_positions(doc, outer)
        center = part.HybridBodies.Item(CENTERS).HybridShapes.Item(clock+"_Center")
        uv = source["targets_uv_mm"][clock]
        xyz = _vector(spa.GetMeasurable(ref(center)), "GetPoint", 3)
        if not (part.IsUpToDate(outer) and part.IsUpToDate(center)
                and dist(local(frame, xyz), [uv[0], 0, uv[1]]) <= ON_PLANE):
            raise ValueError("Target center changed")
        m = spa.GetMeasurable(ref(outer))
        edges = [dict(e, gap=float(m.GetMinimumDistance(r))) for e, r in zip(raw, refs, strict=True)]
        ids = roles(clock, edges, local(frame, extreme), uv)
        for n, i in enumerate(ids, 1):
            if i in used:
                raise ValueError("Duplicated material edge")
            used.add(i)
            selected[f"{clock}_Source{n}"] = (raw[i], refs[i])
    return curve, selected


def read(doc, selected):
    part = doc.Part
    shapes = part.HybridBodies.Item(GROUP).HybridShapes
    rows = {}
    for name, (source, _) in selected.items():
        feature = shapes.Item(name)
        length, samples = geometry(doc, feature)
        forward = dist(samples, source["samples"])
        reverse = dist(samples[6:]+samples[3:6]+samples[:3], source["samples"])
        ok = (part.IsUpToDate(feature) and feature.PropagationType == 3
              and abs(length-source["length"]) <= ON_PLANE and min(forward, reverse) <= ON_PLANE
              and max(forward, reverse) > ON_PLANE)
        rows[name] = dict(length_mm=length, samples_mm=samples, reversed=reverse < forward,
                          parent=feature.Elem.DisplayName, passed=bool(ok))
    return dict(curves=rows, passed=all(v["passed"] for v in rows.values()))


def build(doc, command, guard, *, workspace, role):
    curve, selected = context(doc, command, workspace, role)
    part = doc.Part
    if any(group.Name == GROUP for group in objects(part.HybridBodies)):
        raise ValueError("Existing material edges")
    guard()
    group = part.HybridBodies.Add()
    group.Name = GROUP
    for name, (_, edge) in selected.items():
        guard()
        reference = part.CreateReferenceFromBRepName(editable(edge.DisplayName), curve)
        extract = part.HybridShapeFactory.AddNewExtract(reference)
        extract.PropagationType = 3
        extract.ComplementaryExtract = False
        extract.IsFederated = False
        extract.Name = name
        group.AppendHybridShape(extract)
        part.UpdateObject(extract)
    guard()
    part.Update()
    return read(doc, selected)


def inspect(doc, command, initial, *, workspace, role):
    _, selected = context(doc, command, workspace, role)
    result = read(doc, selected)
    result["passed"] = result["passed"] and initial["passed"] and all(
        row["parent"] == initial["curves"][k]["parent"]
        and dist(row["samples_mm"], initial["curves"][k]["samples_mm"]) <= ON_PLANE
        for k, row in result["curves"].items())
    return result
