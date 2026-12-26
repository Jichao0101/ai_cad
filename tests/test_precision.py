from importlib.util import find_spec
from math import pi, sqrt
from unittest import TestCase, skipUnless

from ai_cad.bootstrap.local_geometry import evidence


class Evidence(TestCase):
    def test_only_bound_results_expose_geometry(self):
        rows = [dict(tool="cad.inspect", result=dict(status="observed", version_scope="v", rows={}))]
        probe = dict(status="observed", version_scope="v", edges={"E1": {}}, points={"P1": []})
        rows.append(dict(tool="cad.precision", result=probe))
        self.assertEqual(evidence(rows, "v")["edges"], {"E1"})
        probe["version_scope"] = "previous"
        self.assertFalse(evidence(rows, "v")["edges"])


@skipUnless(find_spec("OCP"), "Install the precision extra")
class Precision(TestCase):
    def test_quarter_cylinder(self):
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
        from OCP.BRepAdaptor import BRepAdaptor_Curve
        from OCP.TopAbs import TopAbs_FACE, TopAbs_EDGE
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopoDS import TopoDS
        from ai_cad.backends.step.measure import bind, differential
        r, h = 10., 3.
        cylinder = BRepPrimAPI_MakeCylinder(r, h, pi/2).Shape()
        ex = TopExp_Explorer(cylinder, TopAbs_FACE)
        shapes = []
        while ex.More():
            face = TopoDS.Face_s(ex.Current())
            scan = TopExp_Explorer(face, TopAbs_EDGE)
            curves = []
            while scan.More():
                curves.append(BRepAdaptor_Curve(TopoDS.Edge_s(scan.Current())))
                scan.Next()
            shapes.append((face, curves))
            ex.Next()
        rows = {}
        for z in (0., h):
            rows[z] = dict(start_mm=[r, 0., z], end_mm=[0., r, z], length_mm=r*pi/2,
                           middle_mm=[r/sqrt(2), r/sqrt(2), z])
        for x, y in ((r, 0.), (0., r)):
            rows[(x, y)] = dict(start_mm=[x,y,0.], end_mm=[x,y,h], middle_mm=[x,y,h/2], length_mm=h)
        face, result = bind(shapes, rows)
        data = differential(face, *result[0.])
        self.assertAlmostEqual(data["curve_curvature_per_mm"], .1)
        self.assertAlmostEqual(max(map(abs, data["principal_per_mm"])), .1)
        self.assertAlmostEqual(abs(data["normal"][0]), 1/sqrt(2))
        self.assertAlmostEqual(abs(data["tangent"][1]), 1/sqrt(2))
        with self.assertRaises(ValueError):
            bind(shapes*2, rows)
        rows[0.]["middle_mm"][2] += .02
        with self.assertRaises(ValueError):
            bind(shapes, rows)
