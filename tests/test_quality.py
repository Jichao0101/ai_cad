from importlib.util import find_spec
from unittest import TestCase, skipUnless
from math import pi


@skipUnless(find_spec("OCP"),"precision extra required")
class Metrics(TestCase):
    def setUp(self):
        from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace as Face, BRepBuilderAPI_MakeEdge as Edge
        from OCP.BRepAdaptor import BRepAdaptor_Curve
        from OCP.gp import gp_Pln, gp_Pnt, gp_Dir, gp_Cylinder, gp_Ax3
        p = gp_Pnt(10,0,0)
        self.plane = Face(gp_Pln(p,gp_Dir(1,0,0)),-10,10,-10,10).Face()
        self.other = Face(gp_Pln(gp_Pnt(12,0,0),gp_Dir(-1,0,0)),-10,10,-10,10).Face()
        self.round = Face(gp_Cylinder(gp_Ax3(),10.),0.,pi/2,0.,5.).Face()
        self.a = BRepAdaptor_Curve(Edge(p,gp_Pnt(10,0,5)).Edge())
        self.b = BRepAdaptor_Curve(Edge(gp_Pnt(10,0,5),p).Edge())

    def test_deviation_and_section(self):
        from ai_cad.backends.step.quality import deviation,section
        data = deviation(self.plane,self.other,5)
        self.assertEqual(data["forward"]["used"],25)
        self.assertAlmostEqual(data["sampled_max_mm"],2.)
        self.assertAlmostEqual(data["reverse"]["rms_mm"],2.)
        curve, = section(self.round,[0,0,2],[0,0,1])
        self.assertAlmostEqual(curve[2][0],10/2**.5,places=5)
        self.assertFalse(section(self.round,[0,0,7],[0,0,1]))
        with self.assertRaises(ValueError):
            deviation(self.plane,self.other,0)

    def test_tangent_but_curvature_jump(self):
        from ai_cad.backends.step.quality import seam
        result = seam((self.plane,self.a),(self.round,self.b))["peak"]
        for key in ("gap_mm","tangent_deg","normal_deg"):
            self.assertAlmostEqual(result[key],0.)
        self.assertAlmostEqual(result["curvature_jump_per_mm"],.1)
        self.assertAlmostEqual(seam((self.round,self.a),(self.round,self.b))["peak"]["curvature_jump_per_mm"],0.)

    def test_trimmed_target_and_ambiguous_correspondence(self):
        from ai_cad.backends.step.quality import interior
        from ai_cad.backends.step.comparison import correspond
        from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
        from OCP.gp import gp_Pln,gp_Pnt,gp_Dir
        small = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(10,0,0),gp_Dir(1,0,0)),-1,1,-1,1).Face()
        self.assertGreater(interior(self.plane,small,5)["max_mm"],8)
        self.assertAlmostEqual(interior(small,self.plane,5)["max_mm"],0)
        with self.assertRaises(ValueError):
            correspond({"a":self.a},{"one":self.b,"two":self.a})

    def test_angular_discontinuity(self):
        from ai_cad.backends.step.quality import seam
        from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
        from OCP.gp import gp_Pln,gp_Pnt,gp_Dir
        tilted = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(10,0,0),gp_Dir(1,1,0)),-10,10,-10,10).Face()
        result = seam((self.plane,self.a),(tilted,self.b))
        self.assertAlmostEqual(result["peak"]["normal_deg"],45)
        self.assertAlmostEqual(result["peak"]["tangent_deg"],0)
        self.assertEqual(result["normal_step_deg"],[[0.]*4,[0.]*4])


class Selection(TestCase):
    def test_resolved_edge_aliases_and_parameter_changes(self):
        from ai_cad.agent.choices import Choices
        from tools.evaluation.multi import reserve_trial,prepare
        choices = Choices("source")
        rows = {"A":{"edges":[dict(kind="free",id="e")]}}
        for i,request in enumerate([dict(edge=1,length=15),dict(edge="E1",length=15.,note="changed")]):
            args = prepare(dict(tool="extend",**request),rows)
            if not i:
                reserve_trial(choices,None,"extend",args)
            else:
                with self.assertRaises(ValueError):
                    reserve_trial(choices,None,"extend",args)
        reserve_trial(choices,"new","extend",args)
        reserve_trial(choices,None,"extend",dict(args,length=18.))
        a,b = ("a","e"),("b","f")
        reserve_trial(choices,None,"bridge",dict(first=a,second=b))
        with self.assertRaises(ValueError):
            reserve_trial(choices,None,"bridge",dict(first=b,second=a))

    def test_repeat_removed_before_decision(self):
        from ai_cad.agent.choices import Choices
        choices = Choices("source")
        requests = []
        def ask(prompt):
            requests.append(prompt)
            return {"choice":1 if len(requests)<3 else 2}
        options = {"1":{"edge":"abc"},"2":{"edge":"def"}}
        for edge in ("abc","def"):
            self.assertEqual(choices.choose(ask,"",options,lambda item,r:item)["edge"],edge)
        self.assertNotIn("abc",requests[1])
        self.assertEqual(len(choices.rejections),1)

    @skipUnless(find_spec("OCP"),"precision extra required")
    def test_cannot_cite_another_candidate(self):
        from tools.evaluation.quality import select
        with self.assertRaises(ValueError):
            select(dict(peak=dict(gap_mm=4.5)),dict(gap_mm=0))

    @skipUnless(find_spec("OCP"),"precision extra required")
    def test_invalid_json_never_creates_a_candidate(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from unittest.mock import patch
        from ai_cad.agent.choices import Choices
        from tools.evaluation.quality import Planner,ModelFailure
        with TemporaryDirectory() as directory:
            with patch("tools.evaluation.quality.read_key",return_value=("model","")):
                planner = Planner(Path(directory),None)
            with patch("tools.evaluation.quality.request_json",side_effect=ModelFailure("invalid_decision")):
                choices = Choices("input")
                with self.assertRaises(ValueError):
                    choices.choose(planner.ask,"",{"1":{"tool":"test"}},lambda item,r:item)
                self.assertFalse(choices.used)
                self.assertEqual(planner.calls,2)

    @skipUnless(find_spec("OCP"),"precision extra required")
    def test_bad_rail_cannot_win_by_comparison(self):
        from tools.evaluation.quality import select
        with self.assertRaises(ValueError):
            select(dict(peak=dict(gap_mm=0),rail_check={"matched":False}),dict(gap_mm=0))
