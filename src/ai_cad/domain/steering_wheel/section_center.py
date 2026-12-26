"""Recover the closed ZX component incident to the measured negative-X extremum."""
from math import atan2, dist, hypot, isfinite, remainder, sqrt, tau

from ai_cad.operators.geometry.frame import ON_PLANE

# Numerical consistency of curve reads, not a design allowance for approximating a profile.
EPS = 1e-5


def component(edges):
    """Walk the unique incident component, independent of edge enumeration and orientation."""
    hits = {i for i, edge in enumerate(edges) if 0 <= edge["gap"] <= ON_PLANE}
    if not hits:
        return "missing", []
    start = min(hits)
    chain = [(start, False)]
    seen = {start}
    while True:
        i, backward = chain[-1]
        end = 0 if backward else -1
        point = edges[i]["points"][end]
        adjacent = [(j, k) for j, edge in enumerate(edges) for k in (0, -1)
                    if (j, k) != (i, end) and dist(edge["points"][k], point) <= EPS]
        if not adjacent:
            return "open", []
        if len(adjacent) != 1:
            return "ambiguous", []
        j, k = adjacent[0]
        if j in seen:
            if (j, k) != (start, 0) or not hits <= seen:
                return "ambiguous", []
            return "closed", chain
        seen.add(j)
        chain.append((j, k == -1))


def coefficients(points):
    # In coordinates relative to the leftmost point the tangent is vertical.
    # Solve a*x² + 2*b*x*y + c*y² = x using three independent constraints.
    rows = [[x*x, 2*x*y, y*y, x] for x, y in points]
    for col in range(3):
        pivot = max(range(col, len(rows)), key=lambda j: abs(rows[j][col]))
        if abs(rows[pivot][col]) < 1e-10:
            return None
        rows[col], rows[pivot] = rows[pivot], rows[col]
        scale = rows[col][col]
        rows[col] = [v/scale for v in rows[col]]
        for j, row in enumerate(rows):
            if j != col:
                rows[j] = [v-row[col]*t for v, t in zip(row, rows[col])]
    return tuple(row[-1] for row in rows[:3])


def native_circle(arcs, extreme):
    """Read a circle only if common center, signed arc traversal and full coverage agree."""
    if not all("circle" in edge for edge, _ in arcs):
        return None
    (x, y, z), radius = arcs[0][0]["circle"]
    if not (radius > EPS and x+radius < 0 and abs(y) <= EPS
            and dist([x-radius, z], extreme) <= ON_PLANE):
        return None
    sweeps = []
    for edge, reverse in arcs:
        center, r = edge["circle"]
        if not (dist(center, [x, y, z]) <= EPS and abs(r-radius) <= EPS):
            return None
        points = edge["points"][::-1] if reverse else edge["points"]
        angles = []
        for a, b, c in points:
            if not (abs(b) <= EPS and abs(hypot(a-x, c-z)-radius) <= EPS):
                return None
            angles.append(atan2(c-z, a-x))
        sweep = edge["length"]/radius
        if not 0 < sweep <= tau+EPS/radius:
            return None
        choices = [sign*sweep for sign in (1, -1) if all(
            abs(remainder(angle-angles[0]-sign*sweep*i/2, tau))*radius <= EPS
            for i, angle in enumerate(angles[1:], 1))]
        if not choices:
            return None
        sweeps.append(choices[0])
    if abs(abs(sum(sweeps))-tau)*radius > EPS or min(sweeps)*max(sweeps) < 0:
        return None
    return [x, z]


def classify(edges, extreme):
    status, chain = component(edges)
    result = dict(status=status, edge_count=len(chain), center_uv_mm=None, l1_mm=None)
    if status != "closed":
        return result
    points = []
    for i, reverse in chain:
        segment = edges[i]["points"]
        points.extend((segment[::-1] if reverse else segment)[:-1])
    result.update(samples=len(points), perimeter_mm=sum(edges[i]["length"] for i, _ in chain))
    center = native_circle([(edges[i], reverse) for i, reverse in chain], extreme)
    if center is not None:
        return dict(result, status="circle", method="native", center_uv_mm=center, l1_mm=dist(center, extreme))
    if len(points) < 12:
        return dict(result, status="undersampled")
    u, v = extreme
    if not all(x < 0 and abs(y) <= ON_PLANE and isfinite(z) for x, y, z in points):
        return dict(result, status="wrong_region")
    offsets = [(x-u, z-v) for x, _, z in points]
    abc = coefficients(offsets)
    if abc is None:
        return dict(result, status="degenerate")
    a, b, c = abc
    det = a*c-b*b
    if not (a > 0 and c > 0 and det > 0):
        return dict(result, status="non_elliptic")
    dx, dz = c/(2*det), -b/(2*det)
    center = [u+dx, v+dz]
    errors, angles = [], []
    for x, z in offsets:
        x, z = x-dx, z-dz
        scale = (a*x*x+2*b*x*z+c*z*z)/(dx/2)
        if not scale > 0:
            return dict(result, status="degenerate")
        errors.append(abs(1-1/sqrt(scale))*hypot(x, z))
        angles.append(atan2(z, x))
    result["max_radial_error_mm"] = max(errors)
    if max(errors) > EPS:
        return dict(result, status="inconsistent")
    steps = [remainder(q-p, tau) for p, q in zip(angles, angles[1:]+angles[:1])]
    if not ((min(steps) > 0 or max(steps) < 0) and abs(abs(sum(steps))-tau) < 1e-8):
        return dict(result, status="coverage")
    if not u < center[0] < 0:
        return dict(result, status="wrong_region")
    l1 = hypot(dx, dz)
    circular = max(abs(hypot(x-dx, z-dz)-l1) for x, z in offsets) <= EPS
    return dict(result, method="samples", status="circle" if circular else "ellipse", center_uv_mm=center, l1_mm=l1)
