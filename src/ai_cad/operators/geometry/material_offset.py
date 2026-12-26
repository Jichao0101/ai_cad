"""Magnitude belongs to one station. Direction is determined anew on each curve."""
from math import dist, fsum

from ai_cad.contracts.parameter import number
from .local_frame import cross
from .rim_chain import ON_PLANE
from .symmetry import delta, sumprod, unit

LAYERS = ("leather", "mat", "foam")


def thickness(layers):
    if set(layers) != set(LAYERS) or not all(number(v) and v > 0 for v in layers.values()):
        raise ValueError("Expected three explicit positive material thicknesses")
    return fsum(layers.values())


def invert(samples, normal, center):
    """Predict the side by the chord. CAD readback still decides which side was built."""
    tangent = unit(delta(samples[6:], samples[:3]))
    direction = unit(cross(tangent, normal))
    target = delta(center, samples[3:6])
    projection = sumprod(target, direction)
    if not abs(projection) > ON_PLANE:
        raise ValueError("Ambiguous offset orientation")
    return projection < 0


def side(measurement, center, total):
    source, offset = measurement["first_mm"], measurement["second_mm"]
    gap = measurement["minimum_mm"]
    if not (abs(gap-total) <= ON_PLANE and abs(dist(source, offset)-gap) <= ON_PLANE):
        raise ValueError("Offset and measured separation disagree")
    # A displacement pointing through the center cannot count as an inward offset.
    direction = unit(delta(offset, source))
    ahead = sumprod(delta(center, source), direction)
    if not abs(ahead) > ON_PLANE or 0 < ahead <= gap + ON_PLANE:
        raise ValueError("Offset tangential to or beyond the center")
    return dict(toward=ahead > 0, projection_mm=ahead, **measurement)
