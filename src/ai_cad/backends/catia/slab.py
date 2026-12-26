"""Isolated thick-surface and mirror features for an authorized planar strip."""
from functools import partial
from math import dist

from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.protection import compare_protected
from ai_cad.operators.geometry.slab import delta, dot
from .construction import feature, name, protections
from .geometry import _numbers, _search, _vector
from .inventory import objects


def measure(doc, rule, frame):
    part = doc.Part
    body = part.MainBody
    spa = doc.GetWorkbench("SPAWorkbench")
    m = spa.GetMeasurable(part.CreateReferenceFromObject(body))
    volume, area = _numbers([m.Volume, m.Area])
    points = []
    for _, ref in _search(doc, body, "Edge"):
        values = _vector(spa.GetMeasurable(ref), "GetPointsOnCurve", 9)
        points.extend([values[:3], values[6:]])
    heights = [dot(delta(p, frame["origin"]), frame["axis"]) for p in points]
    bottom, top = [], []
    end_faces = 0
    for _, ref in _search(doc, body, "Face"):
        face = spa.GetMeasurable(ref)
        center = _vector(face, "GetCOG", 3)
        height = dot(delta(center, frame["origin"]), frame["axis"])
        if abs(height-min(heights)) <= rule.tolerance:
            bottom.append(ref)
        elif abs(height-max(heights)) <= rule.tolerance:
            top.append(ref)
        elif abs(rule.station(center)) <= rule.tolerance:
            # Lateral faces crossing the plane also have a center on it.
            if abs(dot(delta(center, frame["origin"]), frame["tangent"])) < rule.width/2-rule.tolerance:
                end_faces += 1
    gap, pair = min(((float(spa.GetMeasurable(a).GetMinimumDistance(b)), (a, b))
                     for a in bottom for b in top), key=lambda item: item[0])
    a, b = pair
    nearest = _vector(spa.GetMeasurable(a), "GetMinimumDistancePoints", 9, b._oleobj_, used=6)
    if abs(dist(nearest[:3], nearest[3:])-gap) > rule.tolerance:
        raise ValueError("Inconsistent opposite-face distance")
    thick = body.Shapes.Item(1)
    return dict(volume_mm3=volume*1e9, area_mm2=area*1e6, center_mm=_vector(m, "GetCOG", 3),
                vertices_mm=points, minimum_mm=gap, closest_mm=nearest, internal_end_faces=end_faces,
                top_mm=float(thick.TopOffset.Value), bottom_mm=float(thick.BotOffset.Value),
                features=[s.Name for s in objects(body.Shapes)])


def build(doc, command, guard, *, workspace, rule):
    args = command["args"]
    original = protections(workspace, doc)
    frame = rule.frame(original[rule.surface])
    part = doc.Part
    body = part.MainBody
    label = name(fingerprint(command))
    ref = part.CreateReferenceFromObject
    if part.Bodies.Count != 1:
        raise ValueError("Expected an isolated single-body document")
    if command["tool"] == "cad.thicken":
        if body.Shapes.Count:
            raise ValueError("Thickening requires an empty solid body")
        sheet = feature(workspace.source, doc, rule.surface)
        thickness = float(args["thickness"])
        guard()
        part.InWorkObject = body
        shape = part.ShapeFactory.AddNewThickSurface(ref(sheet), 0, thickness, 0.)
    elif command["tool"] == "cad.mirror_solid" and rule.mirror:
        receipt = workspace.lookup(args["parent"])[1]
        thickness = receipt["readback"]["thickness_mm"]
        left = measure(doc, rule, frame)
        if (left["features"] != [name(args["parent"])]
                or not all(rule.verify(left, frame, thickness, False).values())):
            raise ValueError("Unverified left body")
        guard()
        group = part.HybridBodies.Add()
        group.Name = label + "_datum"
        plane = part.HybridShapeFactory.AddNewPlaneEquation(*rule.normal, float(rule.offset))
        group.AppendHybridShape(plane)
        plane.Name = label + "_plane"
        part.UpdateObject(plane)
        guard()
        part.InWorkObject = body
        shape = part.ShapeFactory.AddNewMirror(ref(plane))
    else:
        raise ValueError("Unapproved solid operation")
    guard()
    shape.Name = label
    part.Update()
    return dict(protected=original, solid=measure(doc, rule, frame), thickness_mm=thickness)


def inspect(doc, command, initial, *, workspace, rule):
    current = protections(workspace, doc)
    audit = compare_protected(initial["protected"], current)
    unchanged = all(item["passed"] for item in audit.values())
    frame = rule.frame(current[rule.surface])
    actual = measure(doc, rule, frame)
    first = initial["solid"]
    thickness = initial["thickness_mm"]
    mirror = command["tool"] == "cad.mirror_solid"
    checks = rule.verify(actual, frame, thickness, mirror)
    same = (all(rule.verify(first, frame, thickness, mirror).values())
            and actual["features"] == first["features"] and actual["features"][-1] == name(fingerprint(command))
            and dist(first["center_mm"], actual["center_mm"]) <= rule.tolerance)
    return dict(solid=actual, thickness_mm=thickness, checks=checks, protected_regions=audit,
                protected_unchanged=unchanged, reopened_consistent=same,
                passed=same and unchanged and all(checks.values()), basis=rule.source,
                pending=["客户包覆空间与骨架间距", "槽、固定结构和骨架移除", "工程拔模、圆角及非对称例外"])


def apply(workspace, rule, command):
    return workspace.apply(command, build=partial(build, workspace=workspace, rule=rule),
                           inspect=partial(inspect, workspace=workspace, rule=rule))
