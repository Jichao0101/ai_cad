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
        from OCP.gp import gp_Pnt
        from ai_cad.backends.step.measure import surface_frame
        mid = surface_frame(face, gp_Pnt(r/sqrt(2), r/sqrt(2), h/2))
        self.assertAlmostEqual(max(map(abs, mid["principal_per_mm"])), .1)
        with self.assertRaises(ValueError):
            surface_frame(face, gp_Pnt(r/sqrt(2), r/sqrt(2), h+1))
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


class SpatialTrial(TestCase):
    def test_required_pair_is_scoped(self):
        from tools.evaluation.freeform import verify_inputs
        history = [dict(tool="cad.precision", result=dict(
            version_scope="v", edges={"E1": {}, "E2": {}}, points={"P1": {}, "P2": {}},
            step_derivatives={"S2": {}}))]
        verify_inputs(dict(first="E1", second="E2"), history, "v")
        with self.assertRaises(ValueError):
            verify_inputs(dict(first="E1", second="E3"), history, "v")
        with self.assertRaises(ValueError):
            verify_inputs(dict(first="E1", second="E2"), history, "old")

    def test_distinct_seams_required(self):
        from tools.evaluation.freeform import gauge
        a = dict(id="one", start_mm=[0,0,0], middle_mm=[1,0,1], end_mm=[2,0,0])
        b = dict(id="two", start_mm=[0,3,0], middle_mm=[1,3,2], end_mm=[2,3,0])
        target = dict(seam={"S1": [2,0,0,1,0,1,0,0,0], "S2": [0,3,0,1,3,2,2,3,0]})
        shape = dict(edges=[a, b], faces=[{}])
        self.assertTrue(gauge(shape, target)["matched"])
        b["middle_mm"][2] = 1
        self.assertFalse(gauge(shape, target)["matched"])

    def test_comparison_uses_only_requested_supports(self):
        from tools.evaluation.freeform import overview, focus, sample_ranges
        data = overview(sample_ranges({
            "y": dict(edges=[dict(kind="free", start_mm=[2, -1, 7], end_mm=[3, 0, 9], middle_mm=[2.4, 1, 8])]),
            "z": dict(edges=[dict(kind="free", start_mm=[2.5, 3, 7], end_mm=[4, 4, 10], middle_mm=[3, 4, 6])])}))
        self.assertEqual(data["comparisons"][0]["common_span_xyz_mm"], [.5, 0., 2])
        self.assertEqual(data["sample_ranges_xyz_mm"]["y"],
                         [[2, 3], [-1, 1], [7, 9]])
        prompt = dict(edges={"A": ["x"], "B": ["y"], "C": ["z"]}, pairs=[["A", "B"], ["C", "B"]])
        page = focus(prompt, dict(first="y", second="z"), [["z", "y"]])
        self.assertEqual(page["pairs"], [["C", "B"]])
        self.assertEqual(len(prompt["pairs"]), 2)
        with self.assertRaises(ValueError):
            focus(prompt, dict(first="y", second="x"), [["z", "y"]])

    def test_failed_attempt_keeps_arguments_but_hides_target(self):
        from tools.evaluation.qwen_geometry import project
        gauge = dict(seam_sample_errors_mm={"secret": 3.4, "other": 0.0}, matched=False)
        rb = dict(gauge=gauge, tangent_constraint_met=True, surface={"area_mm2": 15}, protected_unchanged=True)
        obs = dict(tool="cad.bridge", args={"first": "E4", "second": "E5", "input_version": "private"},
                   result=dict(status="check_failed", readback=rb))
        data = project(dict(observations=[obs], capabilities=[], remaining=2, goal="repair"), spatial=True)
        result = data["observations"][0]["result"]
        self.assertEqual(result["attempt"], {"first": "E4", "second": "E5"})
        self.assertEqual(result["gauge"], {"matched": False, "seam_errors_mm": [0., 3.4]})

    def test_citation_checks_observation_not_design_preference(self):
        from tools.evaluation.freeform import citation
        summary = dict(comparisons=[dict(first="a", second="b", common_span_xyz_mm=[0., 2., 9.])])
        claim = dict(first="b", second="a", axis="X", common_mm=9)
        self.assertTrue(citation(summary, claim))
        self.assertFalse(citation(summary, dict(claim, common_mm=0)))
        self.assertFalse(citation(summary, dict(claim, axis="Z")))
        self.assertTrue(citation(summary, dict(claim, axis="Z", second="unknown")))

    def test_alignment_ambiguity_rejected_before_cad(self):
        from unittest.mock import patch
        from tools.evaluation.qwen_geometry import references
        a = dict(role="x", id="c", start_mm=[0, 0, 0], end_mm=[1, 0, 0])
        b = dict(role="y", id="d", start_mm=[0, 2, 0], end_mm=[0, 3, 0])
        with patch("tools.evaluation.qwen_geometry.scene", return_value=({}, {"e": a, "f": b})):
            with self.assertRaises(ValueError):
                references("cad.bridge", dict(first="e", second="f"), {}, spatial=True)

    def test_pair_identity_must_match_cited_row_even_if_not_shortest(self):
        from tools.evaluation.freeform import label, selected_pair
        self.assertEqual(len(set(map(label, range(64)))), 64)
        page = dict(pairs=[["e", "x", 2.3546, 1., 0., "i", "j"], ["y", "z", 7., 0., 2., "s", "t"]])
        with self.assertRaises(ValueError):
            selected_pair(page, dict(option="B", gap_mm=2.355))
        self.assertEqual(selected_pair(page, dict(option="B", gap_mm=7))["first"], "y")
        self.assertEqual(selected_pair(page, dict(option="A", gap_mm=2.355))["second"], "x")

    def test_displacements_follow_endpoint_correspondence(self):
        from tools.evaluation.freeform import displacements
        row = dict(points={"p": [0, 0, 0], "q": [2, 0, 0], "r": [0, 1, 0], "s": [2, 1, 0]},
                   edges={"a": dict(ends=["p", "q"], middle_mm=[1, 0, 0]),
                          "b": dict(ends=["s", "r"], middle_mm=[1, 1, 3])})
        args = dict(first="a", second="b", start="p", end="r")
        history = [dict(tool="cad.precision", result=row)]
        self.assertEqual(displacements(history, args), [[0, 1, 0], [0, 1, 3], [0, 1, 0]])
        with self.assertRaises(ValueError):
            displacements(history, dict(args, end="p"))
