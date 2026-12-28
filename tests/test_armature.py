from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from ai_cad.bootstrap.armature import Stage
from ai_cad.domain.steering_wheel import flow
from ai_cad.domain.steering_wheel.design import PARAMETERS, ROLES
from ai_cad.workflow.nodes.steering_wheel import armature


class ArmatureTests(unittest.TestCase):
    def test_contract_without_prebound_selections(self):
        spec = armature.template()
        self.assertEqual(set(spec["parameters"]), set(PARAMETERS))
        self.assertEqual({k:v["family"] for k,v in spec["input_roles"].items()}, ROLES)
        for asset in spec["external_objects"].values():
            self.assertEqual(set(asset), {"objects"})
            self.assertFalse(any(asset["objects"].values()))
        ordered = flow.ordered_steps(spec)
        self.assertEqual(len(ordered), 23)
        self.assertEqual([i for i,row in enumerate(ordered,1) if row.get("requires_confirmation")],
                         [4,16,19,23])
        self.assertNotIn("curves", ordered[7]["parameters"])
        self.assertTrue(all("edges" not in g for g in ordered[4]["parameters"]["guides"].values()))
        self.assertNotIn("anchor_endpoints", ordered[19]["parameters"]["middle"]["boundary"])

    def test_downstream_revision(self):
        spec = armature.template()
        steps = spec["steps"]
        state = dict(flow=spec,outputs={s["output"]:{} for s in steps},
                     completed=[s["id"] for s in steps], attempts=[], events=[],
                     parameter_sources={},parameters={k:v["default"] for k,v in spec["parameters"].items()})
        plan = armature.revise(state, {"first_spline_start_tension":0.9})
        self.assertEqual(plan["invalidated"], ["spoke_bridges","spoke_assembly","switch_clearance"])
        self.assertEqual(len(state["outputs"]),20)
        from ai_cad.workflow.nodes.steering_wheel.catia.design_parameters import missing_trial
        self.assertIsNone(missing_trial(state, steps[20]))
        self.assertEqual(state["parameter_sources"]["first_spline_start_tension"],"revision")
        self.assertRaises(ValueError,armature.revise,state,{"first_spline_start_tension":0.9})

    def build(self, root, fail=False):
        steps = [dict(id=k, operation="unit", output=k, inputs=inputs, parameters={},
                      requires_confirmation=(k=="second"))
                 for k, inputs in (("first",{}),("second",{"source":"first"}))]
        state = dict(flow=dict(steps=steps,parameters={}),parameters={},outputs={},
                     completed=[],executions=[])
        host = Mock(pid=10)
        def run(app,folder,step,params,inputs,stem):
            self.assertEqual(step["id"], "first" if not inputs else "second")
            path = stem.with_suffix(".CATPart")
            path.write_bytes(b"test")
            return path, {"length":1}
        if fail:
            steps[0]["checks"] = [dict(id="length", measurement="length", minimum=2,
                                       source="test",unit="mm",version="1")]
        runner = Mock(side_effect=run)
        stage = Stage(root,host,state,lambda _:None,execute=runner)
        return stage, runner

    def test_controller_review_and_receipt(self):
        with TemporaryDirectory() as root:
            stage, runner = self.build(root)
            view = stage.run()
            self.assertEqual(view["outcome"],"review")
            args = dict(wait_id=view["wait_id"],report_id=view["report_id"],accept=True,actor="test")
            with self.assertRaises(ValueError):
                stage.controller.confirm(stage.run_id,**dict(args,report_id="stale"))
            self.assertEqual(stage.controller.confirm(stage.run_id,**args)["outcome"],"accepted")
            self.assertEqual(runner.call_count,2)

    def test_changed_upstream_blocks_approval(self):
        with TemporaryDirectory() as root:
            stage, runner = self.build(root)
            view = stage.run()
            (Path(root)/stage.state["outputs"]["first"]["file"]).write_bytes(b"changed")
            with self.assertRaises(ValueError):
                stage.controller.confirm(stage.run_id,wait_id=view["wait_id"],
                                         report_id=view["report_id"],accept=True,actor="test")
            self.assertEqual(runner.call_count,2)

    def test_check_failure_stops_before_next_node(self):
        with TemporaryDirectory() as root:
            stage, runner = self.build(root,fail=True)
            self.assertEqual(stage.run()["reason"],"check_failed")
            self.assertFalse(stage.state["completed"])
            self.assertEqual(runner.call_count,1)
