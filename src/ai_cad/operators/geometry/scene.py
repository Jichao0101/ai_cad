"""Version-scoped, anonymous boundary references. No ranking or assignment of design purpose."""
from collections import defaultdict, deque
from math import dist, isfinite

from .construction import free_loop
from .seam import merged


def scene(rows):
    data = merged(rows)
    vertices, edges, refs = {}, {}, {}

    def point(coords):
        # Merge only identical coordinates. Rounding is reserved for the model view.
        if len(coords) != 3 or not all(map(isfinite, coords)):
            raise ValueError("Invalid coordinate")
        return vertices.setdefault(tuple(coords), f"P{len(vertices)+1}")

    for e in sorted(data["edges"], key=lambda item: item["id"]):
        if e["kind"] != "free":
            continue
        key = f"E{len(edges)+1}"
        refs[key] = e
        edges[key] = dict(owner=e["role"], ends=[point(e["start_mm"]), point(e["end_mm"])],
                          length_mm=round(e["length_mm"], 6), middle_mm=e["middle_mm"])
    return dict(points={v: list(p) for p, v in vertices.items()}, edges=edges), refs


def resolve(rows, ids):
    _, refs = scene(rows)
    try:
        loop = free_loop(merged(rows), [refs[i]["id"] for i in ids])
    except (KeyError, TypeError) as exc:
        raise ValueError("Missing boundary") from exc
    return loop


def sweep(view, edge, start, end):
    if edge not in view["edges"] or start not in view["points"] or end not in view["points"]:
        raise ValueError("Unknown geometry reference")
    points = view["points"]
    a, b = points[start], points[end]
    length = dist(a, b)
    if length < 1e-6:
        raise ValueError("Degenerate direction")
    unit = tuple((y-x)/length for x, y in zip(a, b))
    p, q = (points[i] for i in view["edges"][edge]["ends"])
    dot = sum(u*(y-x) for u, x, y in zip(unit, p, q))
    if dist(p, q)-abs(dot) < 1e-6:
        raise ValueError("Zero area sweep")
    return unit, length


def incidence(view):
    """All point incidences and shortest cycles through each edge, including face perimeters."""
    graph = defaultdict(list)
    owners = defaultdict(set)
    for key, edge in view["edges"].items():
        a, b = edge["ends"]
        graph[a].append((b, key))
        graph[b].append((a, key))
        for p in (a, b):
            owners[p].add(edge["owner"])
    loops = {}
    for key, edge in view["edges"].items():
        start, stop = edge["ends"]
        queue = deque([(start, [key])])
        visited = {start}
        while queue:
            p, path = queue.popleft()
            if p == stop:
                loops[tuple(sorted(path))] = path
                break
            for v, other in graph[p]:
                if other != key and v not in visited:
                    visited.add(v)
                    queue.append((v, path+[other]))
    return dict(point_owners={p: sorted(v) for p, v in owners.items()},
                cycles=[dict(edges=path, owners=sorted({view["edges"][k]["owner"] for k in path}))
                        for path in loops.values()])


def translations(view):
    """Enumerate edge displacements along incident segments without selecting a target."""
    points, edges = view["points"], view["edges"]
    spans = {frozenset(e["ends"]): k for k, e in edges.items()}
    candidates = {}
    for key, edge in edges.items():
        for a, b in (edge["ends"], edge["ends"][::-1]):
            for incident, side in edges.items():
                if a not in side["ends"] or side["owner"] == edge["owner"]:
                    continue
                c, = [v for v in side["ends"] if v != a]
                try:
                    unit, length = sweep(view, key, a, c)
                except ValueError:
                    continue
                target = [x+dx*length for x, dx in zip(points[b], unit)]
                opposite = next((p for p, x in points.items() if dist(x, target) < 1e-6), None)
                sides = [key, incident, spans.get(frozenset((b, opposite))),
                         spans.get(frozenset((c, opposite)))]
                candidates.setdefault((key, tuple(round(x*length, 6) for x in unit)),
                                      dict(edge=key, start=a, end=c, length_mm=length, coincident=sides))
    return list(candidates.values())
