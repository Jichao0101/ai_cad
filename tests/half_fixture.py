"""An asymmetric translated and rotated test fixture for the half and strip contracts."""
from math import dist

from ai_cad.domain.steering_wheel.half import HalfScope


PATCHES = {"l1": (8, 12, 20, 4), "r1": (-12, -8, 20, 4),
           "l2": (18, 22, -24, 4), "r2": (-22, -18, -24, 4),
           "u": (30, 40, -5, 10), "q": (-30, -5, -5, 10),
           "v": (-40, -30, -5, 10), "w": (5, 30, -5, 10)}
SCOPE = HalfScope("rotated synthetic fixture only", .001, (("l1", "r1"), ("l2", "r2")),
                  ("u", "q", "v", "w"), ())


def point(u, v):
    return (70 + .6*u - .8*v, -35 + .8*u + .6*v, 8.)


def check(result):
    if (result.get("decision") != "candidate" or dist(result["normal_toward_left"], [.6, .8, 0]) > 1e-6
            or abs(result["offset_mm"] - 14) > .001):
        raise ValueError("Plane mismatch: " + str(result.get("reason")))
    for side, spoke, rim, midpoint in (("left", "w", "u", [88, -11, 8]), ("right", "q", "v", [52, -59, 8])):
        row = result[side]
        if (row["spoke"] != spoke or row["rim"] != rim or abs(row["station_mm"]-30) > .001
                or dist(row["point_mm"], midpoint) > .001):
            raise ValueError("Incorrect association")
