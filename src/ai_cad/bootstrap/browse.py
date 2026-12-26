"""Only expose previously observed references within the active read scope."""
from ai_cad.operators.geometry.spatial import index


class Browse:
    def __init__(self, reader):
        self.reader = reader
        self.tree = index(reader.catalog())
        self.available = {"R"}
        self.pages = set()
        self.edges = set()
        self.perimeters = {}

    def read(self, region):
        if region not in self.available:
            raise ValueError("Unobserved region")
        data = self.tree[region]
        self.available.update(x["region"] for x in data.get("regions", []))
        self.pages.update((key, 0) for key in data.get("features", {}))
        return data

    def page(self, owner, offset=0):
        if (owner, offset) not in self.pages:
            raise ValueError("Unobserved feature or cursor")
        data = self.reader.page(owner, offset)
        self.edges.update(data["edges"])
        if offset == 0 and data["next_offset"] is None:
            from copy import deepcopy
            self.perimeters[owner] = deepcopy(data["edges"])
        if data["next_offset"] is not None:
            self.pages.add((owner, data["next_offset"]))
        return data

    def closest(self, first, second):
        if not {first, second} <= self.edges:
            raise ValueError("Unobserved edge")
        return self.reader.closest(first, second)

    def near(self, owner, point, limit=8):
        from ai_cad.operators.geometry.spatial import location, nearby
        location(point, limit)
        if (owner, 0) not in self.pages:
            raise ValueError("Unobserved owner")
        rows = nearby(self.reader.cloud(owner), point, limit)
        self.edges.update(rows)
        return rows

    def union(self, regions):
        """Expand several visible branches in one turn, including leaves at unequal depths."""
        if (not isinstance(regions, (list, tuple)) or not 1 <= len(regions) <= 8
                or any(not isinstance(r, str) or r not in self.available for r in regions)
                or len(set(regions)) != len(regions)):
            raise ValueError("Expected 1 to 8 distinct observed regions")
        children, features = {}, {}
        for name in regions:
            row = self.read(name)
            for child in row.get("regions", []):
                children[child["region"]] = child
            features.update(row.get("features", {}))
        return dict(regions=list(children.values()), features=features)

    def differential(self, first, second, directory):
        """An explicit higher cost query. Match the complete perimeter before using any frame."""
        from ai_cad.backends.step.measure import fields
        pair = [key.split("E")[0] for key in (first, second)]
        if len(set(pair)) != 2 or any(key not in self.perimeters.get(owner, {})
                                     for key, owner in zip((first, second), pair)):
            raise ValueError("Observe two complete support perimeters first")
        supports = {owner: self.perimeters[owner] for owner in pair}
        if any(e["kind"] != "free" for edges in supports.values() for e in edges.values()):
            raise ValueError("Single face supports required")
        measured = self.closest(first, second)
        gap = measured["supports"]
        path, sha = self.reader.exchange(directory)
        frames, stations = fields(path, supports, {pair[0]: gap["first_mm"], pair[1]: gap["second_mm"]})
        if self.reader.exchange(directory) != (path, sha):
            raise RuntimeError("Changed exchange")
        return dict(measured=measured, edge_frames={first: frames[pair[0]][first], second: frames[pair[1]][second]},
                    closest_frames=stations, exchange_sha256=sha)
