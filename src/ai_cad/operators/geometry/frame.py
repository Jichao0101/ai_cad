"""Local coordinates shared by geometry checks."""
from .symmetry import delta, sumprod

ON_PLANE = .001


def local(frame, point):
    v = delta(point, frame["origin_mm"])
    return tuple(sumprod(v, frame[k]) for k in "xyz")
