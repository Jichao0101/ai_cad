"""Transfer the unrounded distance to the inward side before applying the seam shift."""
from decimal import Decimal, ROUND_HALF_UP
from math import dist, sqrt

from ai_cad.contracts.parameter import number

HEIGHTS = ("nine_height", "six_height", "seam_drop")
OVERRIDE = ("twelve_u", "twelve_v")
CLOCKS = ("twelve", "nine", "six")


def required(data):
    source = data["center12"]
    if not data["passed"]:
        raise ValueError("Unverified sections")
    if source["status"] in {"circle", "ellipse"} and source["center_uv_mm"] is not None:
        return HEIGHTS
    if source["status"] not in {"inconsistent", "non_elliptic", "undersampled", "degenerate"}:
        raise ValueError("Resolve section topology first")
    return OVERRIDE + HEIGHTS


def position(data, supplied):
    fields = required(data)
    if set(supplied) != set(fields) or not all(number(x) for x in supplied.values()):
        raise ValueError("Expected explicit, finite placement inputs")
    points = {k: data["extrema"][k]["uv_mm"] for k in CLOCKS}
    trial = "twelve_u" in fields
    center = ([supplied[k] for k in OVERRIDE] if trial else data["center12"]["center_uv_mm"])
    if not points["twelve"][0] < center[0] < 0 or not center[1] > 0:
        raise ValueError("Center outside supported inward branch")
    length = dist(center, points["twelve"])
    if not number(length) or (not trial and abs(length-data["center12"]["l1_mm"]) > 1e-5):
        raise ValueError("Invalid L1")
    centers = {"twelve": center}
    for clock, sign in (("nine", -1), ("six", 1)):
        u, v = points[clock]
        height = supplied[clock+"_height"]
        dz = abs(height-v)
        if not 0 <= dz < length:
            raise ValueError("Height leaves no inward solution")
        travel = sqrt((length-dz)*(length+dz))
        if not 0 < travel < sign*u:
            raise ValueError("Center crosses origin")
        centers[clock] = [u-sign*travel, height]
    drop = supplied["seam_drop"]
    if not 0 <= drop < min(p[1] for p in centers.values()):
        raise ValueError("Invalid seam shift")

    def tenth(v):
        return float(Decimal(str(v)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))

    targets = {k: [tenth(u), tenth(Decimal(str(v))-Decimal(str(drop)))] for k, (u, v) in centers.items()}
    for k, (u, v) in targets.items():
        if not 0 < u/points[k][0] < 1 or v <= 0:
            raise ValueError("Rounded sketch placement outside supported region")
    return dict(origin="explicit" if trial else data["center12"]["method"], length_mm=length,
                centers_uv_mm=centers, drop_mm=drop, targets_uv_mm=targets)
