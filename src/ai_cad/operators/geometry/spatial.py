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
