from unittest import TestCase

from ai_cad.domain.steering_wheel.section_roles import roles


def fixture(clock):
    sign = -1 if clock == "twelve" else 1
    points = [(20, 10), (15, 5), (10, 9)]
    if sign > 0:
        points.append((12, 14))
    points.extend([(14, 15), (16, 15), (18, 14)])
    pts = [(x*sign, 0, z) for x, z in points]
    edges = [dict(points=[a, [(x+y)/2 for x, y in zip(a,b)], b], gap=0 if pts[0] in (a,b) else 1, id=i)
             for i, (a,b) in enumerate(zip(pts, pts[1:]+pts[:1]))]
    return edges, pts[0], [15*sign,10]


class MaterialRoles(TestCase):
    def test_invariant_under_permutation_and_reversal(self):
        for clock, expected in (("twelve", [2,5,0,1,3]), ("six", [6,0,1,2,4])):
            edges, outer, center = fixture(clock)
            for _ in range(len(edges)*2):
                edges = edges[1:]+edges[:1]
                edges[0]["points"].reverse()
                self.assertEqual([edges[i]["id"] for i in roles(clock, edges, outer, center)], expected)

    def test_open_repeated_and_wrong_center(self):
        e, outer, c = fixture("twelve")
        for edges, center in ((e[:-1], c), (e+[e[0]],c), (e,[0,10])):
            with self.assertRaises(ValueError):
                roles("twelve", edges, outer, center)

    def test_changed_crown_and_ties(self):
        edges, outer, c = fixture("six")
        for height in (15, 16):
            edges[2]["points"][1][2] = height
            with self.assertRaises(ValueError):
                roles("six", edges, outer, c)
