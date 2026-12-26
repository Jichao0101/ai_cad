"""Bind a continuous half rim to current A-surface edges and the verified local axis."""
from math import dist

from ai_cad.operators.geometry.construction import same_surface
from ai_cad.operators.geometry.frame import ON_PLANE
from ai_cad.domain.steering_wheel.rim_chain import choose, eligible, orientation
from ai_cad.operators.geometry.symmetry import DIRECTION, MM
from ai_cad.operators.cad import Operations
from .references import AXIS, SEED

GROUP = "RimGuide"
RAW = "HalfRimExtract"
ORDERED = "HalfRimOriented"


def verify_frame(ops, frame):
    actual = ops.frame(AXIS)
    if (dist(actual["origin_mm"], frame["origin_mm"]) > MM
            or any(dist(actual[k], frame[k]) > DIRECTION for k in "xyz")
            or dist(ops.point(SEED), frame["seed_mm"]) > MM):
        raise ValueError("Changed axis or seed")


def context(ops, frame):
    verify_frame(ops, frame)
    if not same_surface(frame["gap"]["surface"], ops.signature):
        raise ValueError("Changed surface")


def select(ops, frame):
    edges = ops.edges(None, identities=True)
    indices = {e["id"]: i for i, e in enumerate(edges)}
    records = eligible(frame, edges)
    anchored = {r["id"] for r in records if r["near"]
                and 0 <= ops.edge_gap(None, indices[r["id"]], SEED) <= ON_PLANE}
    chain = choose(records, anchored)
    chain.update(scanned=len(edges), eligible_count=len(records),
                 seed_edges=[key for key in chain["edge_ids"] if key in anchored])
    return chain, [indices[key] for key in chain["edge_ids"]]


def measure(ops, chain, inverse):
    raw = GROUP, RAW
    curve = (GROUP, ORDERED) if inverse else raw
    length, samples = ops.curve(curve)
    gap = ops.gap(SEED, curve)
    count = ops.constraint_count(raw)
    ok = (orientation(samples, chain) == 1 and ops.current(curve) and ops.current(raw)
          and count == len(chain["edge_ids"]) and abs(length-chain["length_mm"]) <= ON_PLANE
          and 0 <= gap <= ON_PLANE)
    return dict(chain=chain, inverse=inverse, curve_mm=length, samples_mm=samples,
                constraint_count=count, seed_gap_mm=gap, passed=bool(ok))


def build(ops: Operations, parent, args):
    context(ops, parent)
    chain, indices = select(ops, parent)
    ops.create_group(GROUP, active=True)
    raw = GROUP, RAW
    ops.extract_many(raw, None, indices)
    inverse = orientation(ops.curve(raw)[1], chain) < 0
    if inverse:
        ops.inverse((GROUP, ORDERED), raw)
    ops.update()
    return measure(ops, chain, inverse)


def inspect(ops: Operations, parent, args, initial):
    frame = parent
    context(ops, frame)
    actual = measure(ops, initial["chain"], initial["inverse"])
    actual["passed"] = (initial["passed"] and actual["passed"]
                        and abs(initial["curve_mm"]-actual["curve_mm"]) <= ON_PLANE
                        and dist(initial["samples_mm"], actual["samples_mm"]) <= ON_PLANE)
    actual["frame"] = {k: frame[k] for k in ("origin_mm", "x", "y", "z", "seed_mm")}
    return actual
