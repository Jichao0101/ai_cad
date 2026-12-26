from math import cos, dist, hypot, pi, sin
from unittest import TestCase

from ai_cad.domain.steering_wheel.section_center import classify


def loop(height=5, shear=0, n=8, turns=1):
    def point(j):
        t = pi*j*turns/n
        return [-100-5*cos(t), 0, 30+height*sin(t)-shear*cos(t)]
    return [dict(points=[point(2*i+j) for j in range(3)], length=5, gap=0 if i == 0 else 1)
            for i in range(n)]


class SectionCenter(TestCase):
    def test_circle_scrambled(self):
        edges = loop()
        edges[3]["points"].reverse()
        result = classify(edges[::2]+edges[1::2], [-105, 30])
        self.assertEqual(result["status"], "circle")
        self.assertLess(dist(result["center_uv_mm"], [-100, 30]), 1e-8)
        self.assertAlmostEqual(result["l1_mm"], 5)

    def test_tilted_ellipse(self):
        result = classify(loop(7, 2), [-105, 28])
        self.assertEqual(result["status"], "ellipse")
        self.assertLess(dist(result["center_uv_mm"], [-100, 30]), 1e-8)
        self.assertAlmostEqual(result["l1_mm"], hypot(5, 2))

    def test_open_branch_two_matches(self):
        edges = loop()
        for candidate in (edges[:-1], edges+[edges[1]], edges+loop(4, 1)):
            result = classify(candidate, [-105, 30])
            self.assertIn(result["status"], ("open", "ambiguous"))
            self.assertIsNone(result["center_uv_mm"])

    def test_no_approximate_center(self):
        edges = loop()
        edges[1]["points"][1][2] += .002
        self.assertIsNone(classify(edges, [-105, 30])["l1_mm"])

    def test_sparse_or_multiple_turns(self):
        for e in (loop(n=3), loop(n=9, turns=2)):
            self.assertIsNone(classify(e, [-105, 30])["center_uv_mm"])

    def test_unrelated_component(self):
        edges = loop()
        extra = loop(10, 3)
        for row in extra:
            row["gap"] = 50
            for p in row["points"]:
                p[0] += 50
        self.assertEqual(classify(extra+edges, [-105, 30])["edge_count"], 8)

    def test_native_circle_one_and_three_edges(self):
        for n in (1, 3):
            edges = loop(n=n)
            for e in edges:
                e.update(circle=([-100, 0, 30], 5), length=10*pi/n)
            edges[0]["points"].reverse()
            result = classify(edges, [-105, 30])
            self.assertEqual(result["method"], "native")
            self.assertEqual(result["l1_mm"], 5)
            edges[0]["length"] -= .1
            self.assertIsNone(classify(edges, [-105, 30])["l1_mm"])
