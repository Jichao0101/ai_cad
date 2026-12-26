from unittest import TestCase
from ai_cad.bootstrap.browse import Browse
from ai_cad.operators.geometry.spatial import index


class Reader:
    def __init__(self):
        self.calls = []

    def catalog(self):
        return {str(i): dict(center_mm=[i%5, 0, 0]) for i in range(3000)}

    def page(self, owner, offset):
        self.calls.append((owner, offset))
        return dict(edges={owner + "e": {}}, next_offset=offset+8)


class LazyTests(TestCase):
    def test_all_features_once_even_when_coincident(self):
        tree = index(Reader().catalog())
        ids = []
        for row in tree.values():
            self.assertLessEqual(len(next(iter(row.values()))), 8)
            ids.extend(row.get("features", {}))
        self.assertCountEqual(ids, Reader().catalog().keys())

    def test_no_edge_before_request(self):
        reader = Reader()
        b = Browse(reader)
        with self.assertRaises(ValueError):
            b.read("R.0")
        with self.assertRaises(ValueError):
            b.page("1")
        node = b.read("R")
        while "regions" in node:
            node = b.read(node["regions"][0]["region"])
        feature = next(iter(node["features"]))
        with self.assertRaises(ValueError):
            b.page(feature, 8)
        self.assertFalse(reader.calls)
        b.page(feature)
        b.page(feature, 8)
        self.assertEqual(reader.calls, [(feature, 0), (feature, 8)])
        with self.assertRaises(ValueError):
            b.closest(feature+"e", "unseen")
