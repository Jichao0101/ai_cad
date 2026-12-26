"""Local wheel section axes, per design procedure V1.1 pages 15–16."""
from math import dist, isfinite

from ai_cad.operators.geometry.local_frame import cross
from ai_cad.operators.geometry.frame import ON_PLANE, local
from ai_cad.operators.geometry.symmetry import DIRECTION, delta, sumprod, unit

# (cut plane, coordinate in that plane, outward sign)
CLOCKS = {"twelve": ("ZX", 0, -1), "nine": ("ZY", 1, -1), "six": ("ZX", 0, 1)}


def check_plane(frame, kind, values):
    normal = unit(cross(values[3:6], values[6:]))
    axis = frame[{"ZX": "y", "ZY": "x"}[kind]]
    error = abs(sumprod(normal, delta(values[:3], frame["origin_mm"])))
    if not (min(dist(normal, axis), dist(normal, [-x for x in axis])) <= DIRECTION and error <= ON_PLANE):
        raise ValueError("Section plane does not match current frame")
    return error


def section(frame, name, xyz, station, guide_gap, curve_gap):
    kind, i, sign = CLOCKS[name]
    p = local(frame, xyz)
    q = local(frame, station)
    outward = sign * p[i]
    errors = (abs(p[1-i]), abs(q[1-i]), guide_gap, curve_gap)
    if not (all(map(isfinite, (*p, *q))) and all(0 <= e <= ON_PLANE for e in errors)
            and outward > 0 and 0 < sign*q[i] <= outward+ON_PLANE):
        raise ValueError("Inconsistent station, section or guide")
    return dict(plane=kind, uv_mm=[p[i], p[2]], point_mm=xyz, station_mm=station,
                plane_error_mm=errors[0], station_plane_error_mm=errors[1],
                guide_gap_mm=guide_gap, curve_gap_mm=curve_gap, station_delta_mm=dist(xyz, station))
