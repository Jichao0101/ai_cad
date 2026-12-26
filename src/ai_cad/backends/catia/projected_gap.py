"""Construct and verify a nearest-point segment from a role-bound surface to a search plane."""
from math import dist

from ai_cad.operators.geometry.construction import same_surface
from ai_cad.operators.geometry.projected_gap import TOL, check, select_unique
from ai_cad.operators.geometry.symmetry import MM, sumprod, unit
from .geometry import _search, _vector, matching_surfaces, signature
from .reference_plane import OFFSET, SUPPORT, read


def supports(doc, role):
    (_, _, feature), = matching_surfaces(doc, role.feature, role.groups)
    data = signature(doc, feature)
    if role.differences(data):
        raise ValueError("Surface binding changed")
    group = doc.Part.HybridBodies.Item(SUPPORT)
    return group, group.HybridShapes.Item(OFFSET), feature, data


def vertices(doc, feature):
    spa = doc.GetWorkbench("SPAWorkbench")
    return [(_vector(spa.GetMeasurable(r), "GetPoint", 3), r)
            for _, r in _search(doc, feature, "Vertex")]


def candidate(doc, group, plane, surface):
    ref = doc.Part.CreateReferenceFromObject
    spa = doc.GetWorkbench("SPAWorkbench")
    measure = spa.GetMeasurable(ref(plane))
    gap = float(measure.GetMinimumDistance(ref(surface)))
    rows = vertices(doc, group.HybridShapes.Item("SurfaceExtremum"))
    gaps = [float(measure.GetMinimumDistance(r)) for _, r in rows]
    index = select_unique([p for p, _ in rows], gaps, gap)
    evidence = dict(minimum_distance_mm=gap, candidate_gaps_mm=gaps, candidate_count=len(rows))
    return evidence, None if index is None else rows[index]


def sense(direction, outward):
    obj = direction._oleobj_
    vector = [obj.Invoke(obj.GetIDsOfNames("Get"+k+"Val"), 0, 1, 1) for k in "XYZ"]
    dot = sumprod(unit(vector), outward)
    if abs(abs(dot)-1) > 1e-8:
        raise ValueError("Direction incompatible with search plane")
    return int(dot > 0)


def measure(doc, parent, source, positive, role):
    group, plane, surface, data = supports(doc, role)
    ref = doc.Part.CreateReferenceFromObject
    spa = doc.GetWorkbench("SPAWorkbench")
    shapes = group.HybridShapes
    signed = parent["signed_distance_mm"]
    actual = read(doc, source, positive, signed)
    evidence, found = candidate(doc, group, plane, surface)
    result = dict(evidence, surface=data, signed_distance_mm=signed, passed=False)
    if found is None:
        return dict(result, reason="no_unique_nearest_extremum")
    if not actual["passed"] or actual["symmetry"]["basis"] != parent["symmetry"]["basis"]:
        return dict(result, reason="changed_datum")
    line = shapes.Item("MinimumDistanceLine")
    extremum = shapes.Item("SurfaceExtremum")
    a, b = line.PtOrigine, line.PtExtremity
    p, q = [_vector(spa.GetMeasurable(x), "GetPoint", 3) for x in (a, b)]
    normal = actual["symmetry"]["actual_normal"]
    origin = actual["symmetry"]["basis"]["midpoints_mm"][0]
    outward = [x if signed > 0 else -x for x in normal]
    computed = check(origin, normal, signed, p, q, evidence["minimum_distance_mm"],
                     float(spa.GetMeasurable(ref(line)).Length),
                     float(spa.GetMeasurable(ref(surface)).GetMinimumDistance(a)),
                     float(spa.GetMeasurable(ref(plane)).GetMinimumDistance(b)))
    parents = [a.DisplayName, b.DisplayName]
    expected = [ref(shapes.Item(k)).DisplayName for k in ("ClosestSurfacePoint", "PlaneProjection")]
    current = (doc.Part.IsUpToDate(line) and parents == expected and dist(p, found[0]) <= MM
               and sense(extremum.Direction, outward) == extremum.ExtremumType)
    result.update(computed, parents=parents)
    result["passed"] = bool(current and computed["passed"])
    return result


def build(doc, command, guard, *, workspace, positive, role):
    parent = workspace.lookup(command["args"]["parent"])[1]["readback"]
    source = workspace.source
    group, plane, surface, original = supports(doc, role)
    if group.HybridShapes.Count != 1:
        raise ValueError("Expected a fresh search plane")
    part = doc.Part
    factory, ref = part.HybridShapeFactory, part.CreateReferenceFromObject
    signed = parent["signed_distance_mm"]
    normal = parent["symmetry"]["actual_normal"]
    outward = [x if signed > 0 else -x for x in normal]

    def append(feature, name):
        feature.Name = name
        group.AppendHybridShape(feature)
        part.UpdateObject(feature)

    guard()
    direction = factory.AddNewDirection(ref(plane))
    extremum = factory.AddNewExtremum(ref(surface), direction, sense(direction, outward))
    append(extremum, "SurfaceExtremum")
    _, chosen = candidate(doc, group, plane, surface)
    if chosen is not None:
        guard()
        vertex = factory.AddNewExtract(chosen[1])
        vertex.PropagationType = 3
        vertex.ComplementaryExtract = False
        vertex.IsFederated = False
        append(vertex, "ClosestSurfacePoint")
        guard()
        projection = factory.AddNewProject(ref(vertex), ref(plane))
        projection.Normal = True
        append(projection, "PlaneProjection")
        guard()
        append(factory.AddNewLinePtPt(ref(vertex), ref(projection)), "MinimumDistanceLine")
    guard()
    part.Update()
    return dict(measure(doc, parent, source, positive, role), original=original)


def inspect(doc, command, initial, *, workspace, positive, role):
    parent = workspace.lookup(command["args"]["parent"])[1]["readback"]
    actual = measure(doc, parent, workspace.source, positive, role)
    actual["protected_unchanged"] = all(same_surface(initial["original"], item["surface"])
                                        for item in (initial, actual))
    actual["passed"] = (initial["passed"] and actual["passed"] and actual["protected_unchanged"]
                        and all(dist(initial[k], actual[k]) <= TOL for k in ("surface_point_mm", "plane_point_mm"))
                        and abs(initial["minimum_distance_mm"]-actual["minimum_distance_mm"]) <= TOL)
    return actual
