"""Measurements at observed seams. No business tolerances or fallback normals."""
from math import acos, degrees, dist, hypot


def normal(frame):
    x, y, z, a, b, c = frame[3:]
    v = (y*c-z*b, z*a-x*c, x*b-y*a)
    if hypot(*v) < 1e-10:
        raise ValueError("Invalid plane")
    return tuple(i/hypot(*v) for i in v)


def compare(edge, adjacent, plane, support):
    def samples(e):
        return [e[k] for k in ("start_mm", "middle_mm", "end_mm")]
    a, b = samples(edge), samples(adjacent)
    gap = min(max(map(dist, a, seq)) for seq in (b, b[::-1]))
    angle = None
    if plane and support:
        cosine = abs(sum(x*y for x, y in zip(normal(plane), normal(support))))
        angle = degrees(acos(min(1., cosine)))
    return dict(sample_gap_mm=gap, tangent_angle_deg=angle,
                plane_curvature_difference_per_mm=0. if angle is not None else None)
