"""Select five edges on each supported ZX loop by local landmarks, not CAD edge IDs."""
from math import dist, isfinite

from ai_cad.operators.geometry.frame import ON_PLANE
from .section_center import EPS, component


def roles(clock, edges, extreme, center):
    sign = {"twelve": -1, "six": 1}[clock]
    status, chain = component(edges)
    if status != "closed" or len(chain) != (6 if sign < 0 else 7):
        raise ValueError("Unsupported section topology: "+status)
    if not all(abs(y) <= ON_PLANE and sign*x > 0 and isfinite(z)
               for i, _ in chain for x, y, z in edges[i]["points"]):
        raise ValueError("Section outside expected local half-plane")

    # Canonical walk starts at the measured extreme and follows the lower branch.
    def start(pair):
        i, reverse = pair
        return edges[i]["points"][-1 if reverse else 0]

    indices = [i for i, pair in enumerate(chain) if dist(start(pair), extreme) <= ON_PLANE]
    if len(indices) != 1:
        raise ValueError("Extreme must be a unique junction")
    i = indices[0]
    ordered = chain[i:]+chain[:i]
    if start(ordered[1])[2] > extreme[2]:
        ordered = [(j, not reverse) for j, reverse in reversed(ordered)]
    vertices = [start(pair) for pair in ordered]
    if not vertices[1][2]+EPS < extreme[2] < vertices[-1][2]-EPS:
        raise ValueError("Outer junction does not distinguish both sides")

    def unique(values):
        best, second = sorted(values)[:2]
        if second-best <= EPS:
            raise ValueError("Ambiguous landmark")
        return values.index(best)

    low = unique([p[2] for p in vertices])
    inner = unique([sign*p[0] for p in vertices])
    crown = unique([-edges[j]["points"][1][2] for j, _ in ordered])
    if (low != 1 or inner != 2 or crown != len(ordered)-3
            or not sign*vertices[inner][0] < sign*center[0] < sign*extreme[0]
            or not vertices[low][2] < center[1] < vertices[crown][2]):
        raise ValueError("Section does not match the supported landmark sequence")
    # Head and tail meet at the outer extreme. The crown excludes transition fillets.
    positions = (inner, -1, 0, low, crown) if sign < 0 else (-1, 0, low, inner, crown)
    return [ordered[j][0] for j in positions]
