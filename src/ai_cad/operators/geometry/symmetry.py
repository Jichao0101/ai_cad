"""Consistency of two explicitly paired point sets and a column line, in mm."""
from math import dist, hypot, isfinite

MM = 1e-6
DIRECTION = 1e-8


def sumprod(a, b):
    return sum(x*y for x, y in zip(a, b, strict=True))


def delta(a, b):
    return [x-y for x, y in zip(a, b, strict=True)]


def unit(v):
    if len(v) != 3 or not all(map(isfinite, v)) or hypot(*v) < MM:
        raise ValueError("Degenerate direction")
    return [x/hypot(*v) for x in v]


def oriented(v, positive):
    n = unit(v)
    sign = sumprod(n, unit(positive))
    if abs(sign) < DIRECTION:
        raise ValueError("Ambiguous orientation")
    return n if sign > 0 else [-x for x in n]


def solve(points, column, direction, positive):
    a, b, c, d = points
    n = oriented(delta(b, a), positive)
    mids, deviations = [], []
    for left, right in ((a, b), (c, d)):
        unit(delta(right, left))
        mids.append([(x+y)/2 for x, y in zip(left, right, strict=True)])
        offset = sumprod(delta(left, mids[0]), n)
        deviations.append(dist([x-2*offset*y for x, y in zip(left, n)], right))
    line = unit(delta(*mids))
    axis = unit(direction)
    shift = delta(column, mids[0])
    if (not all(map(isfinite, shift)) or max(deviations) > MM
            or abs(sumprod(shift, n)) > MM or abs(sumprod(axis, n)) > DIRECTION):
        raise ValueError("Inconsistent mirror pairs or column")
    if abs(sumprod(axis, line)) > 1-DIRECTION and dist(shift, [x*sumprod(line, shift) for x in line]) < MM:
        raise ValueError("Coincident construction lines")
    return dict(points_mm=points, column_mm=column, direction=axis, normal=n, midpoints_mm=mids,
                maximum_pair_deviation_mm=max(deviations))


def plane_errors(basis, plane):
    x, y, z = plane[3:6]
    u, v, w = plane[6:]
    n = oriented([y*w-z*v, z*u-x*w, x*v-y*u], basis["normal"])
    distance = max(abs(sumprod(delta(p, plane[:3]), n)) for p in basis["midpoints_mm"])
    return dict(plane_error_mm=distance, normal_error=dist(n, basis["normal"]), actual_normal=n)
