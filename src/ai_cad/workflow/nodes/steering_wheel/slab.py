"""Check the two sides of an authorized planar design surface."""
from math import dist
from ai_cad.operators.geometry.protection import compare_protected
from ai_cad.operators.geometry.slab import delta, dot
from ai_cad.operators.cad.surfaces import Solids


def measure(ops, rule, frame):
    data = ops.solid()
    points = data["vertices_mm"]
    heights = [dot(delta(p, frame["origin"]), frame["axis"]) for p in points]
    bottom, top = [], []
    end_faces = 0
    for ref, center in enumerate(data.pop("centers")):
        height = dot(delta(center, frame["origin"]), frame["axis"])
        if abs(height-min(heights)) <= rule.tolerance:
            bottom.append(ref)
        elif abs(height-max(heights)) <= rule.tolerance:
            top.append(ref)
        elif abs(rule.station(center)) <= rule.tolerance:
            # Lateral faces crossing the plane also have a center on it.
            if abs(dot(delta(center, frame["origin"]), frame["tangent"])) < rule.width/2-rule.tolerance:
                end_faces += 1
    gap, nearest = ops.nearest_faces(bottom, top)
    if abs(dist(nearest[:3], nearest[3:])-gap) > rule.tolerance:
        raise ValueError("Inconsistent opposite-face distance")
    return dict(data, minimum_mm=gap, closest_mm=nearest, internal_end_faces=end_faces)


def build(ops: Solids, command, prior, *, rule):
    original = ops.protected()
    frame = rule.frame(original[rule.surface])
    if command["tool"] == "cad.thicken":
        thickness = float(command["args"]["thickness"])
        ops.thicken(rule.surface, thickness)
    elif command["tool"] == "cad.mirror_solid" and rule.mirror:
        thickness = prior["thickness_mm"]
        left = measure(ops, rule, frame)
        if (len(left["features"]) != 1 or not ops.matches(left["features"], parent=True)
                or not all(rule.verify(left, frame, thickness, False).values())):
            raise ValueError("Unverified left body")
        ops.mirror(rule.normal, rule.offset)
    else:
        raise ValueError("Unapproved solid operation")
    return dict(protected=original, solid=measure(ops, rule, frame), thickness_mm=thickness)


def inspect(ops: Solids, command, initial, *, rule):
    current = ops.protected()
    audit = compare_protected(initial["protected"], current)
    unchanged = all(item["passed"] for item in audit.values())
    frame = rule.frame(current[rule.surface])
    actual = measure(ops, rule, frame)
    first = initial["solid"]
    thickness = initial["thickness_mm"]
    mirror = command["tool"] == "cad.mirror_solid"
    checks = rule.verify(actual, frame, thickness, mirror)
    same = (all(rule.verify(first, frame, thickness, mirror).values())
            and actual["features"] == first["features"] and ops.matches(actual["features"])
            and dist(first["center_mm"], actual["center_mm"]) <= rule.tolerance)
    return dict(solid=actual, thickness_mm=thickness, checks=checks, protected_regions=audit,
                protected_unchanged=unchanged, reopened_consistent=same,
                passed=same and unchanged and all(checks.values()), basis=rule.source,
                pending=["客户包覆空间与骨架间距", "槽、固定结构和骨架移除", "工程拔模、圆角及非对称例外"])
