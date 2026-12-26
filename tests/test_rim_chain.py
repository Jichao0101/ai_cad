import unittest
from math import dist

from ai_cad.domain.steering_wheel.rim_chain import choose, eligible, orientation


def edge(key, a, b, depth=0):
    mid = [(x+y)/2 for x, y in zip(a, b)]
    mid[2] += depth
    return dict(id=key, length_mm=dist(a, b), samples_mm=[*a, *mid, *b])


class HalfRim(unittest.TestCase):
    def setUp(self):
        self.frame = dict(origin_mm=[0, 0, 0], seed_mm=[0, -3, 1],
                          x=[1, 0, 0], y=[0, 1, 0], z=[0, 0, 1])
        a, b, c, d = [-2, 0, 1], [-.1, -3, 1], [.1, -3, 1], [2, 0, 1]
        self.edges = [edge("c", d, c), edge("a", a, b), edge("short", b, c)]
        self.branch = edge("other", b, c)

    def test_direction_and_short_edge(self):
        chain = choose(eligible(self.frame, self.edges), {"short"})
        self.assertEqual(chain["edge_ids"], ["a", "short", "c"])
        self.assertEqual(orientation([2, 0, 1, 0, -3, 1, -2, 0, 1], chain), -1)

    def test_missing_connector_or_unbound_seed(self):
        for edges, hits in ((self.edges[:2], {"a"}), (self.edges, set())):
            with self.assertRaises(ValueError):
                choose(eligible(self.frame, edges), hits)

    def test_tie_and_depth(self):
        edges = self.edges+[self.branch]
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            choose(eligible(self.frame, edges), {"short", "other"})
        self.branch["samples_mm"][5] += .5
        self.assertEqual(choose(eligible(self.frame, edges), {"short", "other"})["edge_ids"][1], "short")

    def test_split_reversed_and_transformed(self):
        edges = self.edges[:2]+[edge("b1", [-.1, -3, 1], [0, -3, 1]),
                               edge("b2", [0, -3, 1], [.1, -3, 1])]
        for row in edges:
            points = row["samples_mm"]
            row["samples_mm"] = [v for x, y, z in zip(*[iter(points)]*3) for v in (7-y, 3+x, 5+z)]
        frame = dict(self.frame, x=[0, 1, 0], y=[-1, 0, 0], origin_mm=[7, 3, 5], seed_mm=[10, 3, 6])
        self.assertEqual(choose(eligible(frame, edges), {"b1", "b2"})["edge_ids"], ["a", "b1", "b2", "c"])

    def test_gap_is_not_snapped(self):
        self.edges[-1]["samples_mm"][0] += .0001
        with self.assertRaises(ValueError):
            choose(eligible(self.frame, self.edges), {"short"})
