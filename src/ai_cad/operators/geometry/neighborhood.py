"""Read-only queries against one measured scene. Never weld, snap, or label a defect."""
from itertools import product
from math import dist, hypot

from .scene import incidence, translations


def _samples(view, row):
    a, b = row["ends"]
    return view["points"][a], row["middle_mm"], view["points"][b]


def nearest(view, owner, limit=6):
    """Rank other owners by minimum sampled distance, retaining separate endpoint IDs."""
    edges = view["edges"]
    selected = [k for k, v in edges.items() if v["owner"] == owner]
    if not selected or type(limit) is not int or not 1 <= limit <= 16:
        raise ValueError("Expected an observed support with free edges and a bounded limit")
    best = {}
    for k, row in edges.items():
        other = row["owner"]
        if other == owner:
            continue
        a = _samples(view, row)
        for key in selected:
            b = _samples(view, edges[key])
            d, i, j = min((dist(b[i], a[j]), i, j) for i, j in product(range(3), repeat=2))
            hit = (d, key, k, i, j)
            if other not in best or hit < best[other]:
                best[other] = hit
    return [dict(owner=s, edge=e, other=f, sample_indices=[i, j], sample_distance_mm=d)
            for s, (d, e, f, i, j) in sorted(best.items(), key=lambda pair: pair[1])[:limit]]


def profile(view, key):
    """Chord directions and circumcircle from three samples, not CAD derivatives."""
    row = view["edges"][key]
    a, m, b = _samples(view, row)
    u, v = ([q-p for p, q in zip(x, y)] for x, y in ((a, m), (m, b)))
    lengths = hypot(*u), hypot(*v), dist(a, b)
    x, y, z = u
    i, j, k = v
    cross = hypot(y*k-z*j, z*i-x*k, x*j-y*i)
    return dict(edge=key, owner=row["owner"], samples_mm=[a, m, b],
                chord_mm=lengths[2], arc_mm=row["length_mm"],
                secants=[[x/n for x in w] if n else None for n, w in zip(lengths, (u, v))],
                three_point_curvature_per_mm=(2*cross/lengths[0]/lengths[1]/lengths[2]
                                              if min(lengths) > 0 else None))


def region(view, owners, cursor=None, size=20):
    if (not 1 <= len(owners) <= 4 or len(set(owners)) != len(owners)
            or type(size) is not int or not 1 <= size <= 24):
        raise ValueError("Invalid local query")
    all_edges = view["edges"]
    if set(owners) - {r["owner"] for r in all_edges.values()}:
        raise ValueError("Unknown support or no observed free edges")
    keys = [k for k, e in all_edges.items() if e["owner"] in owners]
    begin = keys.index(cursor) if cursor is not None else 0
    page = keys[begin:begin+size]
    points = {p: view["points"][p] for k in page for p in all_edges[k]["ends"]}
    local = dict(edges={k: all_edges[k] for k in page}, points=points)
    graph = incidence(local)
    for c in graph["cycles"]:
        c["same_perimeter"] = [s for s in c["owners"] if set(c["edges"]) == {
            k for k in keys if all_edges[k]["owner"] == s}]
    complete = len(page) == len(keys)
    # Page fragments cannot prove closure. Degenerate chords still have a readable profile.
    straight = {k: e for k, e in local["edges"].items()
                if len(set(e["ends"])) == 2 and abs(profile(local, k)["chord_mm"]-e["length_mm"]) < 1e-7}
    spans = translations(dict(points=points, edges=straight)) if complete else []
    for span in spans:
        span["owners"] = sorted({all_edges[e]["owner"] for e in span["coincident"] if e})
    return dict(local, owners=owners, total=len(keys), complete=complete,
                next_edge=keys[begin+size] if begin+size < len(keys) else None,
                cycles=graph["cycles"] if complete else [],
                displacements=spans)


def connected(view, owner):
    """Walk exact point incidences; membership says nothing about design intent."""
    mapping = incidence_owners(view)
    graph = {}
    for group in mapping.values():
        for s in group:
            graph.setdefault(s, set()).update(group)
    if owner not in graph:
        raise ValueError("Unknown support")
    seen, pending = set(), [owner]
    while pending:
        s = pending.pop()
        if s not in seen:
            seen.add(s)
            pending.extend(graph[s] - seen)
    return sorted(seen)


def incidence_owners(view):
    by_point = {}
    for e in view["edges"].values():
        for p in e["ends"]:
            by_point.setdefault(p, set()).add(e["owner"])
    return by_point


def breakpoints(view, keys):
    counts = {}
    for k in keys:
        for p in view["edges"][k]["ends"]:
            counts[p] = counts.get(p, 0)+1
    return {p: dict(degree=d, incident={k: e["owner"] for k, e in view["edges"].items()
                                       if p in e["ends"]})
            for p, d in counts.items() if d != 2}
