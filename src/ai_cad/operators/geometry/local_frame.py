"""Local wheel datum. The bound nine-o'clock seed lies at negative Y and positive Z."""
from math import dist, hypot, isfinite

from .projected_gap import TOL
from .symmetry import DIRECTION, MM, delta, sumprod, unit


def cross(a, b):
    x, y, z = a
    i, j, k = b
    return [y*k-z*j, z*i-x*k, x*j-y*i]


def line_extent(seed, plane_point, normal, radius):
    distance = -sumprod(delta(seed, plane_point), unit(normal))
    if (not isfinite(distance) or not isfinite(radius) or distance <= TOL or abs(distance-radius) > TOL):
        raise ValueError("Expected a verified negative-Y seed")
    return distance


def expected_axes(origin, seed, normal, column):
    y, axis = unit(normal), unit(column)
    position = delta(seed, origin)
    height = sumprod(position, axis)
    if (not all(map(isfinite, position)) or abs(sumprod(y, axis)) > DIRECTION
            or abs(height) <= TOL or sumprod(position, y) >= -TOL):
        raise ValueError("Indeterminate local orientation")
    z = axis if height > 0 else [-c for c in axis]
    return unit(cross(y, z)), y, z


def assess(origin, seed, normal, column, actual_origin, actual):
    expected = expected_axes(origin, seed, normal, column)
    x, y, z = actual
    handedness = dist(cross(x, y), z)
    direction = max(dist(a, b) for a, b in zip(actual, expected, strict=True))
    orthogonality = max(abs(sumprod(x, y)), abs(sumprod(x, z)), abs(sumprod(y, z)),
                        *(abs(hypot(*axis)-1) for axis in actual))
    error = dist(origin, actual_origin)
    return dict(x=x, y=y, z=z, origin_error_mm=error, handedness_error=handedness,
                direction_error=direction, orthogonality_error=orthogonality,
                passed=(all(isfinite(v) for a in actual for v in a) and error <= MM
                        and max(direction, handedness, orthogonality) <= DIRECTION))
