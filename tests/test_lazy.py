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

    def test_spatial_search_retains_only_observed_edges(self):
        reader = Reader()
        reader.cloud = lambda k: {str(i): ("identity", "free", [[i, 0, 0]]) for i in range(64)}
        b = Browse(reader)
        node = b.read("R")
        while "regions" in node:
            node = b.read(node["regions"][0]["region"])
        owner = next(iter(node["features"]))
        self.assertEqual(list(b.near(owner, [54.6, 0, 0], 2)), ["55", "54"])
        self.assertEqual(b.edges, {"54", "55"})
        for point in ([1, 2], [float("nan"), 0, 1]):
            with self.assertRaises(ValueError):
                b.near(owner, point)

    def test_multiple_branches(self):
        b = Browse(Reader())
        b.read("R")
        previous = b.available.copy()
        with self.assertRaises(ValueError):
            b.union(["R.1", "R.0.0"])
        self.assertEqual(previous, b.available)
        names = ["R.0", "R.1"]
        leaves = set()
        while names:
            row = b.union(names)
            leaves.update(row["features"])
            names = [r["region"] for r in row["regions"] if r["region"].endswith(".0")]
        self.assertTrue(leaves)
        self.assertEqual({k for k, _ in b.pages}, leaves)

    def test_spacing_does_not_label_or_drop_ties(self):
        from ai_cad.operators.geometry.spatial import local_spacing
        rows = {str(i): dict(center_mm=[i,0,0]) for i in (0,1,2,7)}
        self.assertEqual(local_spacing(rows), {("0","1"):1, ("1","2"):1, ("2","7"):5})

    def test_exchange_reused_and_change_rejected(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from unittest.mock import Mock
        from ai_cad.backends.catia.lazy import LazyGeometry
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            reader = LazyGeometry(Mock(), ("Scope",))
            doc = Mock(ReadOnly=True)
            doc.ExportData.side_effect = lambda p, _: Path(p).write_bytes(b"shape")
            reader._read = lambda callback: callback(doc, None)
            path, version = reader.exchange(root)
            self.assertEqual(reader.exchange(root), (path, version))
            path.write_bytes(b"changed")
            with self.assertRaises(RuntimeError):
                reader.exchange(root)
            self.assertEqual(doc.ExportData.call_count, 1)
