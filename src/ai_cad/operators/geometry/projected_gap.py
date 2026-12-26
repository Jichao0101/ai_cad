"""Distance consistency in millimetres. These limits are technical, not DS criteria."""
from math import dist, isfinite

from .symmetry import MM, delta, sumprod, unit

TOL = 1e-5


def select_unique(points, gaps, minimum):
    if not isfinite(minimum) or minimum <= MM:
        return None
    matches = []
    for i, (point, gap) in enumerate(zip(points, gaps, strict=True)):
        if (len(point) != 3 or not all(map(isfinite, point)) or not isfinite(gap) or gap < 0):
            return None
        if abs(gap-minimum) <= TOL and all(dist(point, points[j]) > MM for j in matches):
            matches.append(i)
    return matches[0] if len(matches) == 1 else None


def check(origin, normal, signed, start, end, gap, length, on_surface, on_plane):
    n = unit(normal)
    outward = n if signed > 0 else [-x for x in n]
    radius = sumprod(delta(start, origin), outward)
    station = sumprod(delta(end, origin), outward)
    expected = [gap*x for x in outward]
    errors = [abs(length-gap), abs(dist(start, end)-gap), on_surface, on_plane,
              abs(station-abs(signed)), dist(delta(end, start), expected)]
    if not all(isfinite(x) for x in [signed, radius, station, gap, length, *errors]):
        raise ValueError("Nonfinite gap measurement")
    return dict(radius_mm=radius, minimum_distance_mm=gap, line_length_mm=length,
                surface_point_mm=start, plane_point_mm=end, maximum_residual_mm=max(errors),
                passed=gap > MM and length > MM and radius > MM and min(errors) >= 0 and max(errors) <= TOL)
