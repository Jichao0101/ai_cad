"""A bounded index over feature centroids, without implied topology or repair purpose."""


def index(rows, size=8):
    if not rows or type(size) is not int or size < 2:
        raise ValueError("Invalid directory")
    children = {}
    def node(ids, name):
        coords = [rows[k]["center_mm"] for k in ids]
        bounds = [[min(c), max(c)] for c in zip(*coords)]
        if len(ids) <= size:
            children[name] = {"features": {k: rows[k] for k in ids}}
        else:
            groups = [ids]
            while len(groups) < size and max(map(len, groups)) > 1:
                group = max(groups, key=len)
                groups.remove(group)
                axis = max(range(3), key=lambda i: max(rows[k]["center_mm"][i] for k in group)
                           - min(rows[k]["center_mm"][i] for k in group))
                ordered = sorted(group, key=lambda k: rows[k]["center_mm"][axis])
                mid = len(group)//2
                groups.extend([ordered[:mid], ordered[mid:]])
            children[name] = {"regions": [node(group, f"{name}.{i}") for i, group in enumerate(groups)]}
        return dict(region=name, count=len(ids), centroid_ranges_mm=bounds)
    node(list(rows), "R")
    return children



def location(point, limit):
    from math import isfinite
    if (type(limit) is not int or not 1 <= limit <= 20 or not isinstance(point, (list, tuple))
            or len(point) != 3 or any(type(x) not in (float, int) or not isfinite(x) for x in point)):
        raise ValueError("Expected a finite 3D point and 1 to 20 results")


def nearby(cloud, point, limit):
    from math import dist
    from heapq import nsmallest
    location(point, limit)
    candidates = ((min(dist(point, p) for p in positions), key)
                  for key, (_, _, positions) in cloud.items())
    return {key: dict(sample_distance_mm=d, kind=cloud[key][1], samples_mm=cloud[key][2])
            for d, key in nsmallest(limit, candidates)}


def local_spacing(rows):
    """Undirected nearest centroid pairs. Keep ties, without labelling any observation."""
    from math import dist
    pairs = {}
    for k, row in rows.items():
        distances = {j: dist(row["center_mm"], v["center_mm"]) for j,v in rows.items() if j != k}
        if distances:
            nearest = min(distances.values())
            for j, value in distances.items():
                if value == nearest:
                    pairs[tuple(sorted((k,j)))] = value
    return pairs
