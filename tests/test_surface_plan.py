from unittest import TestCase
from unittest.mock import Mock
from ai_cad.agent.surface import propose_surface,revise
from ai_cad.workflow.dynamic.surface import local_samples,verify_focus
from ai_cad.workflow.dynamic.surface import compile_surface, construct


RAILS = [["u","extract","A"],["v","extract","B"]]
LOFT = RAILS+[["f","loft",["u","v"],[]]]
BLEND = RAILS+[["c","blend","u","v",[2,1],[.8,1.2]]]
GUIDES = RAILS+[
    ["a","point","u",0],["b","point","v",0],["c","point","u",1],["d","point","v",1],
    ["g","spline",["a","b"]],["h","spline",["c","d"]]]


class Graph(TestCase):
    def test_reject_before_effect(self):
        for plan in [[], LOFT[::-1], LOFT+LOFT, RAILS+[["f","exec","os"]],
                     RAILS+[["k","point","v",True]]+LOFT[-1:],
                     RAILS+[["k","point","v",.1]]+LOFT[-1:],
                     RAILS+[["c","blend","u","v",[2,1],[.1,1.]]],
                     RAILS+[["c","blend","u","v",[True,1],[1.,1.]]],
                     GUIDES+[["f","fill",["u","v","g","h"]]],
                     GUIDES+[["f","loft",["u","g"],["v","h"]]],
                     RAILS+[["c","point","v",1.],["f","loft",["u","c"],[]]]]:
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                compile_surface(plan)

    def test_alias_and_parameter_normalization(self):
        self.assertEqual(compile_surface(BLEND),compile_surface(
            [["x","extract","A"],["y","extract","B"],["z","blend","x","y",[2,1],[.80000001,1.2]]]))
        self.assertNotEqual(compile_surface(BLEND),compile_surface(LOFT))

    def test_model_plan_drives_local_dependencies(self):
        for row in [["out","loft",["u","v"],["g","h"]],["out","fill",["u","g","v","h"]]]:
            ops = Mock()
            ops.extract_local.side_effect=[1,-1]
            spec = compile_surface(GUIDES+[row])
            construct(ops,spec,[["s","e"],["t","e"]],[1,1])
            ops.point_at.assert_any_call("v1",0.,True,"v3")
            self.assertEqual(ops.spline.call_count,2)
            if row[1]=="fill":
                ops.fill_curves.assert_called_once_with(["v0","v6","v1","v7"])
            else:
                ops.loft.assert_called_once_with([("v0",1),("v1",-1)],["v6","v7"],"")

    def test_two_sheets(self):
        rows = GUIDES[:-2]+[
            ["m","between","a","b",.4],["n","between","c","d",.55],["s","spline",["m","n"]],
            ["l","loft",["u","s"],[]],["r","loft",["s","v"],[]],["out","join","l","r"]]
        ops = Mock()
        ops.extract_local.return_value=1
        spec = compile_surface(rows)
        self.assertEqual(spec["pieces"],2)
        construct(ops,spec,[["s","e"],["t","e"]],[1,1])
        ops.stitch.assert_called_once_with(["sheet0","sheet1"])

    def test_local_evidence_required(self):
        sample=dict(normal_deg=.1234567891,gap_mm=0.,curvature_jump_per_mm=.1)
        seam=dict(samples=[sample]*5,left=[dict(position_mm=[1,2,3])]*5)
        evidence=local_samples(dict(checks=[dict(details={"A":seam})]))
        self.assertEqual([r["t"] for r in evidence[0]["stations"]],[.1,.3,.5,.7,.9])
        good=["A-3","normal_deg"]
        self.assertEqual(verify_focus(good,evidence),["A",.5,"normal_deg",.1234567891])
        for bad in [None,["B",*good[1:]],["A",.2,*good[2:]],good[:-1]+[1.]]:
            with self.assertRaises(ValueError):
                verify_focus(bad,evidence)
        history=[dict(settings=compile_surface(BLEND),local=evidence)]
        ask=Mock(side_effect=[dict(reason="x",steps=LOFT),dict(reason="x",steps=BLEND,focus=good),
                              dict(reason="x",steps=LOFT,focus=good)])
        self.assertEqual(propose_surface(ask,"goal",[[],[]],history),(compile_surface(LOFT),good))
        self.assertEqual(ask.call_count,3)

    def test_replace_only_tail_without_mutating_prior(self):
        history=[dict(settings=compile_surface(LOFT))]
        tail=[["end","blend","v0","v1",[2,1],[.8,1.2]]]
        self.assertEqual(revise(history,2,tail),compile_surface(BLEND))
        self.assertEqual(revise(history,2,["end","blend","A","B",[2,1],[.8,1.2]]),compile_surface(BLEND))
        self.assertEqual(history[0]["settings"],compile_surface(LOFT))
        for keep in (True,-1,3,100):
            with self.assertRaises(ValueError):
                revise(history,keep,tail)
