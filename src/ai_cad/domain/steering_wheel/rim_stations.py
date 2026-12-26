"""Solve technical overtravel and measured station positions without specifying design cuts."""
from math import isfinite

from ai_cad.operators.geometry.frame import ON_PLANE

RESIDUAL = 1e-5
ENDS = ("twelve", "six")
STATIONS = (*ENDS, "nine")


def crossing(start, probe):
    """Only for half rims whose two tips have already reached the symmetry plane tolerance."""
    if not isfinite(start) or abs(start) > ON_PLANE:
        raise ValueError("Tip outside supported half-rim scope")
    trace = []
    previous = 0., start
    # Begin with a half-step larger than V5 endpoint tolerance, then double at most ten times.
    for exponent in range(1, 12):
        length = ON_PLANE * 2**exponent
        value = probe(length)
        change = value-previous[1]
        if not isfinite(value) or not 0 < change <= length-previous[0]+ON_PLANE:
            raise ValueError("Invalid endpoint travel")
        trace.append([length, value])
        if previous[0] and previous[1] > 0 and value > ON_PLANE:
            return dict(length_mm=length, signed_start_mm=start, signed_end_mm=value, trace=trace)
        previous = length, value
    raise ValueError("No stable overtravel in bounded search")


def locate(length, name, sample):
    """Locate the first crossing from the selected tip. Ratios are numerical probes only."""
    if name not in STATIONS or not isfinite(length) or length <= ON_PLANE:
        raise ValueError("Invalid station or curve")
    def valid(a, b):
        return 0 < b[1]-a[1] <= (b[0]-a[0])*length+ON_PLANE
    # Nine uses the full X projection. End stations need only a local inward bracket.
    stop = 1. if name == "nine" else .125
    pairs = [(r, sample(r)) for r in (stop*i/4 for i in range(5))]
    if (not pairs[0][1] < 0 < pairs[-1][1]
            or not all(valid(a, b) for a, b in zip(pairs, pairs[1:]))):
        raise ValueError("Missing or nonmonotone station bracket")
    lo, hi = next((a, b) for a, b in zip(pairs, pairs[1:]) if a[1] <= 0 <= b[1])
    for _ in range(20):
        ratio = lo[0] - lo[1]*(hi[0]-lo[0])/(hi[1]-lo[1])
        current = ratio, sample(ratio)
        if abs(current[1]) <= RESIDUAL:
            return ratio
        if not valid(lo, current) or not valid(current, hi):
            raise ValueError("Unstable projection")
        if current[1] < 0:
            lo = current
        else:
            hi = current
    raise ValueError("Station did not converge")


def projection(name, point):
    x, y, _ = point
    if name == "nine":
        return x, -y
    if name in ENDS:
        return -y, -x if name == "twelve" else x
    raise ValueError("Unknown station")
