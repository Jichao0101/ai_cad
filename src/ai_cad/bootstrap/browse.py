"""Only expose previously observed references within the active read scope."""
from ai_cad.operators.geometry.spatial import index


class Browse:
    def __init__(self, reader):
        self.reader = reader
        self.tree = index(reader.catalog())
        self.available = {"R"}
        self.pages = set()
        self.edges = set()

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
