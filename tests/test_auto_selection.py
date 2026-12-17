import math
import unittest

from ai_cad.auto_selection import resolve


def geometry():
    def edge(a,b,mid=None):
        return dict(length_mm=math.dist(a,b), samples_mm=[*a, *(mid or [(x+y)/2 for x,y in zip(a,b)]), *b])
    def circle(angle):
        angle = math.radians(angle)
        return (0,-10*math.sin(angle),10*math.cos(angle))
    edges = [edge(circle(a),circle(b),circle((a+b)/2)) for a,b in [(0,40),(55,125),(140,180),(180,360)]]
    for sign in (1,-1):
        pts = [(0,-8,sign*2),(0,-4,sign*2),(0,-3,sign*2),(0,-2,sign*3)]
        edges.extend(edge(a,b) for a,b in zip(pts,pts[1:]))
    curves = []
    for z in (10,-10):
        pts = [(0,0,z),(2,0,z),(3,0,z+1),(2,0,z+2),(0,0,z+3)]
        if z < 0:
            pts.append((-1,0,z+2))
        pts.append((-2,0,z+1))
        curves.extend(edge(a,b) if z>0 else edge(b,a) for a,b in zip(pts,pts[1:]+pts[:1]))
    return edges, curves


class AutomaticSelection(unittest.TestCase):
    def test_reordered_catalog(self):
        edges, curves = geometry()
        result = resolve(edges, curves)
        self.assertEqual(resolve(edges[::-1],curves[::-1]),result)
        self.assertEqual(len(result['section_selections']),10)
        self.assertEqual(result['spoke_selections']['middle']['edges'],[edges[4],edges[7]])

    def test_incomplete_or_ambiguous_geometry(self):
        edges, curves = geometry()
        for e,c in [(edges,curves[:-1]),(edges+[edges[0]],curves),(edges[:-2],curves),
                    (edges+[edges[4]],curves),([],curves)]:
            with self.assertRaises(ValueError):
                resolve(e,c)
