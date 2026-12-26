"""Estimate orientation from the chord and plane normal."""
from .frame import ON_PLANE
from .local_frame import cross
from .symmetry import delta, sumprod, unit


def invert(samples, normal, center):
    """Predict the side by the chord. CAD readback still decides which side was built."""
    tangent = unit(delta(samples[6:], samples[:3]))
    direction = unit(cross(tangent, normal))
    target = delta(center, samples[3:6])
    projection = sumprod(target, direction)
    if not abs(projection) > ON_PLANE:
        raise ValueError("Ambiguous offset orientation")
    return projection < 0
