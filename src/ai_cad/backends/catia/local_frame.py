"""Native origin intersections and associative axis system on verified trial copies."""
from math import dist, isfinite

from ai_cad.operators.geometry.construction import same_surface
from ai_cad.operators.geometry.local_frame import assess, cross, expected_axes, line_extent
from ai_cad.operators.geometry.projected_gap import TOL
from ai_cad.operators.geometry.symmetry import DIRECTION, MM, oriented, sumprod
from .geometry import _vector
from .inventory import objects
from .projected_gap import supports, vertices
from .symmetry import GROUP, inputs

ORIGIN = "B10_AssociativeOrigin"
AXIS = "B10_AssociativeAxis"


def context(doc, workspace, positive, role, parent, axes):
    part = doc.Part
    ref = part.CreateReferenceFromObject
    spa = doc.GetWorkbench("SPAWorkbench")
    group, _, skin, surface = supports(doc, role)
    gap = parent["gap"] if axes else parent
    seed = group.HybridShapes.Item("ClosestSurfacePoint")
    point = _vector(spa.GetMeasurable(ref(seed)), "GetPoint", 3)
    if not same_surface(surface, gap["surface"]) or dist(point, gap["surface_point_mm"]) > MM:
        raise ValueError("Changed surface or upstream seed")
    features, basis = inputs(doc, workspace.source, positive)
    plane = part.HybridBodies.Item(GROUP).HybridShapes.Item("SymmetryPlane")
    values = _vector(spa.GetMeasurable(ref(plane)), "GetPlane", 9)
    raw = cross(values[3:6], values[6:])
    normal = oriented(raw, positive)
    if dist(normal, basis["normal"]) > DIRECTION:
        raise ValueError("Changed symmetry normal")
    radius = line_extent(point, values[:3], normal, gap["radius_mm"])
    return (plane, features[-1], skin, seed), dict(
        gap=gap, normal=normal, column=basis["direction"], span_mm=radius,
        reverse_y=sumprod(raw, normal) < 0, seed_mm=point)


def point_positions(doc, shape):
    points = []
    for p, _ in vertices(doc, shape):
        if all(dist(p, q) > MM for q in points):
            points.append(p)
    return points


def measure(doc, bound, data, axes):
    part = doc.Part
    ref = part.CreateReferenceFromObject
    spa = doc.GetWorkbench("SPAWorkbench")
    plane, column, skin, seed = bound
    shapes = part.HybridBodies.Item(ORIGIN).HybridShapes
    line, auxiliary, crossing, point = objects(shapes)
    positions = point_positions(doc, point)
    if len(positions) != 1:
        return dict(data, passed=False, reason="ambiguous_origin", point_count=len(positions))
    origin = positions[0]
    measured = spa.GetMeasurable(ref(point))
    errors = [float(measured.GetMinimumDistance(ref(x))) for x in (plane, skin, crossing)]
    limits = [float(line.BeginOffset.Value), float(line.EndOffset.Value)]
    parents = [auxiliary.First.DisplayName, auxiliary.Second.DisplayName]
    ok = (all(isfinite(e) and 0 <= e <= TOL for e in errors)
          and dist(limits, [-data["span_mm"], data["span_mm"]]) <= MM
          and parents == [ref(line).DisplayName, ref(column).DisplayName]
          and all(part.IsUpToDate(x) for x in (line, auxiliary, crossing, point)))
    result = dict(data, origin_mm=origin, support_errors_mm=errors, line_limits_mm=limits,
                  plane_parents=parents, passed=bool(ok))
    if axes:
        axis, = [a for a in objects(part.AxisSystems) if a.Name == AXIS]
        references = [axis.OriginPoint.DisplayName, axis.YAxisDirection.DisplayName, axis.ZAxisDirection.DisplayName]
        actual = [_vector(axis, "Get"+k+"Axis", 3) for k in "XYZ"]
        check = assess(origin, data["seed_mm"], data["normal"], data["column"],
                       _vector(axis, "GetOrigin", 3), actual)
        valid = (references == [ref(x).DisplayName for x in (point, plane, column)]
                 and axis.OriginType == 0 and axis.YAxisType in (0, 2) and axis.ZAxisType in (0, 2)
                 and part.IsUpToDate(axis))
        result.update(check, references=references)
        result["passed"] = bool(ok and valid and check["passed"])
    return result


def construct_origin(part, bound, data, guard):
    if any(group.Name == ORIGIN for group in objects(part.HybridBodies)):
        raise ValueError("Existing origin support")
    plane, column, skin, seed = bound
    factory, ref = part.HybridShapeFactory, part.CreateReferenceFromObject
    guard()
    group = part.HybridBodies.Add()
    group.Name = ORIGIN

    def append(shape, name):
        shape.Name = name
        group.AppendHybridShape(shape)
        part.UpdateObject(shape)
        return shape

    guard()
    direction = factory.AddNewDirection(ref(plane))
    span = data["span_mm"]
    line = append(factory.AddNewLinePtDir(ref(seed), direction, -span, span, False), "SeedNormal")
    guard()
    support = factory.AddNewPlane2Lines(ref(line), ref(column))
    # This G3 construction admits skew lines. The intersection is checked on all supports.
    support.ForbidNonCoplanarLines = False
    append(support, "AuxiliaryPlane")
    first = support
    for second, name in ((plane, "OriginLine"), (skin, "OriginPoint")):
        guard()
        feature = factory.AddNewIntersection(ref(first), ref(second))
        feature.ExtrapolateMode = False
        feature.IntersectMode = False
        first = append(feature, name)


def build(doc, command, guard, *, workspace, positive, role, axes):
    parent = workspace.lookup(command["args"]["parent"])[1]["readback"]
    bound, data = context(doc, workspace, positive, role, parent, axes)
    part = doc.Part
    if axes:
        check = measure(doc, bound, data, False)
        if not check["passed"] or dist(check["origin_mm"], parent["origin_mm"]) > MM:
            raise ValueError("Changed origin")
        if any(a.Name == AXIS for a in objects(part.AxisSystems)):
            raise ValueError("Existing axis system")
        _, _, z = expected_axes(check["origin_mm"], data["seed_mm"], data["normal"], data["column"])
        ref = part.CreateReferenceFromObject
        point = part.HybridBodies.Item(ORIGIN).HybridShapes.Item("OriginPoint")
        guard()
        axis = part.AxisSystems.Add()
        axis.Name = AXIS
        axis.Type = 0
        axis.OriginType = 0
        axis.OriginPoint = ref(point)
        axis.XAxisType = 0
        axis.YAxisType = 2 if data["reverse_y"] else 0
        axis.YAxisDirection = ref(bound[0])
        axis.ZAxisType = 0 if sumprod(z, data["column"]) > 0 else 2
        axis.ZAxisDirection = ref(bound[1])
    else:
        construct_origin(part, bound, data, guard)
    guard()
    part.Update()
    return measure(doc, bound, data, axes)


def inspect(doc, command, initial, *, workspace, positive, role, axes):
    parent = workspace.lookup(command["args"]["parent"])[1]["readback"]
    bound, data = context(doc, workspace, positive, role, parent, axes)
    actual = measure(doc, bound, data, axes)
    actual["passed"] = (initial["passed"] and actual["passed"]
                        and dist(initial["origin_mm"], actual["origin_mm"]) <= MM
                        and (not axes or all(dist(initial[k], actual[k]) <= DIRECTION for k in "xyz")))
    return actual
