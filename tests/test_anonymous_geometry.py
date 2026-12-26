from unittest import TestCase

from ai_cad.operators.geometry.scene import incidence, resolve, scene, sweep, translations


class AnonymousGeometry(TestCase):
    def setUp(self):
        self.rows = {}
        for i, (p, q) in enumerate([((1, 0, 0), (5, 0, 0)), ((1, 0, 0), (1, 3, 4)),
                                     ((5, 0, 0), (5, 3, 4))]):
            self.rows[str(i)] = dict(faces=[], edges=[dict(
                id=str(i), kind="free", start_mm=p, end_mm=q, length_mm=4 if not i else 5,
                middle_mm=[(x+y)/2 for x, y in zip(p, q)])])

    def test_distances_follow_geometry(self):
        view, _ = scene(self.rows)
        self.assertEqual(view, scene(dict(reversed(self.rows.items())))[0])
        self.assertEqual(sweep(view, "E1", "P1", "P3"), ((0., .6, .8), 5))
        self.assertEqual(len(translations(view)), 3)
        self.assertFalse(incidence(view)["cycles"])
        with self.assertRaises(ValueError):
            resolve(self.rows, ["E1", "E2", "E3"])

    def test_invalid_references(self):
        view, _ = scene(self.rows)
        for stop in ("P1", "P2", "P999"):
            with self.assertRaises(ValueError):
                sweep(view, "E1", "P1", stop)

    def test_span_reversal_preserves_projected_interference(self):
        from tools.evaluation.qwen_geometry import span_preview
        view, _ = scene(self.rows)
        self.assertEqual(span_preview(view, "E2", "E3")["supports_projecting_inside"], [])
        view["edges"]["E4"] = dict(owner="1", middle_mm=(2, 0, 0))
        for a, b in (("E2", "E3"), ("E3", "E2")):
            self.assertEqual(span_preview(view, a, b)["supports_projecting_inside"], ["1"])
