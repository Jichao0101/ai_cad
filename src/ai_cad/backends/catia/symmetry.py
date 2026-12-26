"""Associative symmetry on a private candidate. All values come from this document."""
from math import dist

from ai_cad.operators.geometry.symmetry import DIRECTION, MM, plane_errors, solve
from .geometry import _vector, matching_surfaces
from .inventory import objects, open_readonly
from .reader import _serial
from .session import connect

GROUP = "B10_AssociativeSymmetry"
ROLES = ("first_a", "first_b", "second_a", "second_b", "column")


def inputs(doc, source, positive):
    bindings = {r.role: r for r in source.roles}
    features = []
    identities = set()
    for key in ROLES:
        role = bindings[key]
        (_, indices, feature), = matching_surfaces(doc, role.feature, role.groups)
        identities.add(indices)
        features.append(feature)
    if len(identities) != len(ROLES):
        raise ValueError("Overlapping point or axis roles")
    spa = doc.GetWorkbench("SPAWorkbench")
    ref = doc.Part.CreateReferenceFromObject
    points = [_vector(spa.GetMeasurable(ref(p)), "GetPoint", 3) for p in features[:-1]]
    axis = spa.GetMeasurable(ref(features[-1]))
    basis = solve(points, _vector(axis, "GetPointsOnCurve", 9)[:3], _vector(axis, "GetDirection", 3), positive)
    return features, basis


def observe(source, positive, args):
    if args != {"input_version": source.version}:
        raise ValueError("Invalid observation")
    with _serial:
        source.verify()
        with open_readonly(connect(source.pid, source.exe), source.copy) as doc:
            try:
                basis = inputs(doc, source, positive)[1]
            except ValueError:
                return {"status": "unavailable", "reason": "inconsistent_symmetry_inputs"}
        source.verify()
    return dict(status="observed", document=source.document, version=source.version, basis=basis)


def measure(doc, source, positive, full):
    part = doc.Part
    spa = doc.GetWorkbench("SPAWorkbench")
    ref = part.CreateReferenceFromObject
    features, basis = inputs(doc, source, positive)
    group, = [g for g in objects(part.HybridBodies) if g.Name == GROUP]
    shapes = group.HybridShapes

    def samples(obj):
        xyz = _vector(spa.GetMeasurable(ref(obj)), "GetPointsOnCurve", 9)
        return [xyz[:3], xyz[-3:]]

    def error(ends, expected):
        return min(max(map(dist, ends, order)) for order in (expected, expected[::-1]))

    checks = []
    for i in (1, 2):
        line = shapes.Item(f"PairLine{i}")
        mid = shapes.Item(f"Midpoint{i}")
        checks.append(error(samples(line), basis["points_mm"][2*i-2:2*i]))
        xyz = _vector(spa.GetMeasurable(ref(mid)), "GetPoint", 3)
        checks.append(dist(xyz, basis["midpoints_mm"][i-1]))
    result = dict(basis=basis)
    ok = shapes.Count == (6 if full else 4) and all(part.IsUpToDate(x) for x in objects(shapes))
    if full:
        center, plane = shapes.Item("MidpointLine"), shapes.Item("SymmetryPlane")
        checks.append(error(samples(center), basis["midpoints_mm"]))
        parents = [plane.First.DisplayName, plane.Second.DisplayName]
        expected = [ref(x).DisplayName for x in (center, features[-1])]
        result.update(plane_errors(basis, _vector(spa.GetMeasurable(ref(plane)), "GetPlane", 9)))
        result.update(parents=parents, expected_parents=expected)
        ok = (ok and parents == expected and result["plane_error_mm"] <= MM
              and result["normal_error"] <= DIRECTION)
    return dict(result, maximum_drift_mm=max(checks), passed=ok and max(checks) <= MM)


def build(doc, command, guard, *, source, positive, full):
    part = doc.Part
    features, basis = inputs(doc, source, positive)
    factory, ref = part.HybridShapeFactory, part.CreateReferenceFromObject
    groups = [g for g in objects(part.HybridBodies) if g.Name == GROUP]

    def append(label, create, *args):
        guard()
        feature = create(*args)
        feature.Name = label
        group.AppendHybridShape(feature)
        part.UpdateObject(feature)
        return feature

    if not full:
        if groups:
            raise ValueError("Existing symmetry group")
        guard()
        group = part.HybridBodies.Add()
        group.Name = GROUP
        for i in (1, 2):
            line = append(f"PairLine{i}", factory.AddNewLinePtPt, ref(features[2*i-2]), ref(features[2*i-1]))
            append(f"Midpoint{i}", factory.AddNewPointOnCurveFromPercent, ref(line), 0.5, False)
    else:
        group, = groups
        if not measure(doc, source, positive, False)["passed"]:
            raise ValueError("Unverified parent geometry")
        center = append("MidpointLine", factory.AddNewLinePtPt,
                        *(ref(group.HybridShapes.Item(f"Midpoint{i}")) for i in (1, 2)))
        guard()
        plane = factory.AddNewPlane2Lines(ref(center), ref(features[-1]))
        plane.ForbidNonCoplanarLines = True
        plane.Name = "SymmetryPlane"
        group.AppendHybridShape(plane)
    guard()
    part.Update()
    return dict(measure(doc, source, positive, full), original=basis)


def inspect(doc, command, initial, *, source, positive, full):
    result = measure(doc, source, positive, full)
    result["protected_unchanged"] = result["basis"] == initial["basis"] == initial["original"]
    result["passed"] = result["passed"] and initial["passed"] and result["protected_unchanged"]
    return result
