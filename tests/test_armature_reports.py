import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from ai_cad.application.armature_report import publish, verify
from ai_cad.workflow.nodes.steering_wheel.armature import template
from ai_cad.workflow.nodes.steering_wheel.catia import checks, design_parameters


class Reports(unittest.TestCase):
    def setup_state(self):
        flow = template()
        design_parameters.configure_design(flow,flow,{})
        flow["design_policy"]["engineering_trial"] = True
        state = dict(task_id="test",flow=flow,parameters={k:v["default"] for k,v in flow["parameters"].items()},
                     goal="测试 <不可执行>",design_bindings={},design_files={},outputs={},executions=[],events=[])
        return state

    def test_unmeasured_is_not_passed(self):
        state=self.setup_state()
        result=checks.engineering_report(dict(state,run_id="trial",revision=0))
        self.assertEqual([r["id"] for r in result["results"]], [f"Q{i:02}" for i in range(1,9)])
        self.assertEqual(result["ds_status"],"not_evaluated")
        self.assertEqual(result["passed"],0)
        self.assertEqual(result["rule_counts"]["passed"],0)
        self.assertIsNone(result["pass_rate"])

    def test_files_and_tamper(self):
        with TemporaryDirectory() as d:
            page, hashes = publish(Path(d),self.setup_state(),dict(run_id="technical",outcome="review"))
            self.assertEqual(len(hashes),4)
            verify(d,hashes)
            self.assertIn("&lt;不可执行&gt;",page.read_text(encoding="utf8"))
            self.assertTrue(page.with_suffix(".pdf").read_bytes().startswith(b"%PDF"))
            self.assertEqual(json.loads(page.with_suffix(".json").read_text(encoding="utf8"))["total"],8)
            with ZipFile(page.with_suffix(".xlsx")) as z:
                self.assertIsNone(z.testzip())
            page.write_text("changed")
            self.assertRaises(ValueError,verify,d,hashes)
