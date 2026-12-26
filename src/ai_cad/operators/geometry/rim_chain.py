"""Negative-Y half rim, monotone in local X. Rank complete paths by sampled axial drift."""
from math import dist, isfinite

from .symmetry import delta, sumprod, MM

ON_PLANE = .001


def local(frame, point):
    v = delta(point, frame["origin_mm"])
    return tuple(sumprod(v, frame[k]) for k in "xyz")


def eligible(frame, edges):
    seed = local(frame, frame["seed_mm"])
    if abs(seed[0]) > ON_PLANE or seed[1] >= -ON_PLANE:
        raise ValueError("Expected a negative-Y nine-o'clock seed")
    if len({e["id"] for e in edges}) != len(edges):
        raise ValueError("Duplicate edge identity")
    records = []
    for e in edges:
        xyz = e["samples_mm"]
        if len(xyz) != 9 or not all(map(isfinite, [*xyz, e["length_mm"]])) or e["length_mm"] <= 0:
            raise ValueError("Incomplete edge samples")
        ends = [tuple(xyz[i:i+3]) for i in (0, 3, 6)]
        p, m, q = [local(frame, x) for x in ends]
        if p[0] > q[0]:
            p, q = q, p
            ends.reverse()
        if not p[0] < m[0] < q[0] or max(p[1], m[1], q[1]) > ON_PLANE:
            continue
        records.append(dict(id=e["id"], start=ends[0], end=ends[-1], length_mm=e["length_mm"],
                            first=p[0] < 0 and abs(p[1]) <= ON_PLANE,
                            last=q[0] > 0 and abs(q[1]) <= ON_PLANE,
                            order=p[0], near=p[0]-ON_PLANE <= seed[0] <= q[0]+ON_PLANE,
                            depth=max(abs(x[2]-seed[2]) for x in (p, m, q))))
    return sorted(records, key=lambda x: x["order"])


def choose(records, seed_edges):
    """Minimax on a DAG, then count all admissible paths at that cost to catch ties."""
    def paths(limit):
        best, count = {}, {}
        for row in records:
            if row["depth"] > limit:
                continue
            options = [(False, (0., []), 1)] if row["first"] else []
            for hit in (False, True):
                key = row["start"], hit
                if key in best:
                    options.append((hit, best[key], count[key]))
            for hit, (cost, path), n in options:
                anchored = hit or row["id"] in seed_edges
                key = row["end"], anchored
                dest = [key]
                if row["last"] and anchored:
                    dest.append("complete")
                for k in dest:
                    score = max(cost, row["depth"])
                    count[k] = min(2, count.get(k, 0)+n)
                    if k not in best or score < best[k][0]:
                        best[k] = score, path+[row]
        return best.get("complete"), count.get("complete", 0)

    best, _ = paths(float("inf"))
    if not best:
        raise ValueError("No connected half rim through the measured seed")
    depth, path = best
    if paths(depth+MM)[1] != 1:
        raise ValueError("Ambiguous half rim")
    return dict(edge_ids=[r["id"] for r in path], length_mm=sum(r["length_mm"] for r in path),
                start_mm=list(path[0]["start"]), end_mm=list(path[-1]["end"]),
                maximum_sampled_depth_mm=depth)


def orientation(samples, chain):
    ends = samples[:3], samples[6:]
    tips = chain["start_mm"], chain["end_mm"]
    def matches(order):
        return all(dist(p, q) <= ON_PLANE for p, q in zip(ends, order, strict=True))
    if matches(tips) == matches(tips[::-1]):
        raise ValueError("Unknown curve orientation")
    return 1 if matches(tips) else -1
