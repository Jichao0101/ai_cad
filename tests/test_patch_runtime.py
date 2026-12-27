from types import SimpleNamespace
from unittest import TestCase

from ai_cad.contracts import Tool, Task, RequestRejected
from ai_cad.core.catalog import Catalog, Binding
from ai_cad.core.executor import Executor
from ai_cad.workflow.nodes.evaluate import patch_review


class PatchAdmission(TestCase):
    def setUp(self):
        self.forecast = Binding(Tool("cad.preview", "cad", "preview", outputs=("preview:observed_id",)),
                                dict, validate=lambda *a: None)
        self.write = Binding(Tool("cad.build", "cad", "trial", kind="composite", writes=True,
                                  inputs=("preview:observed_id",), outputs=("artifact:observed_id",)),
                             self.fail, validate=lambda *a: None, query=self.fail, planned_trial=True,
                             roles=("support",), report_root="local", trial_preview="cad.preview")

    def test_requires_registered_preview(self):
        with self.assertRaisesRegex(ValueError, "Missing trial preview"):
            Catalog((self.write,))

    def test_preview_must_be_latest_unused_and_current(self):
        catalog = Catalog((self.forecast, self.write))
        task = Task("test", "v", frozenset(catalog.entries), 6, "session", "doc")
        executor = Executor(catalog, task, run="run", journal=SimpleNamespace(recorded=lambda *a: False))
        args = dict(preview="p", input_version="v")
        current = dict(tool="cad.preview", result=dict(status="observed", version_scope="v", preview="p"))
        prior = dict(tool="cad.build", args=args)
        for rows,start in [([],0), ([current],1), ([current,prior],0), ([prior,current],0),
                           ([dict(current,result=dict(current["result"],version_scope="old"))],0),
                           ([dict(current,result=dict(current["result"],preview="other"))],0)]:
            with self.subTest(rows=rows,start=start), self.assertRaises(RequestRejected):
                executor("cad.build", args, state=dict(run_id="run", remaining=2,
                                                       observations=rows, revision_start=start))

    def test_only_current_checked_result_can_reach_review(self):
        checked = dict(passed=True, protected=True, seam=dict(passed=True))
        receipt = dict(status="trial_ready", input_version="v", version="r", artifact="a",
                       operation_id="op", readback=checked)
        row = dict(tool="cad.patch_trial", result=receipt)
        state = dict(observations=[row], input_version="v")
        self.assertEqual(patch_review(state,"a")["comparison"]["engineering"], "unassessed")
        for changed in [dict(revision_start=1), dict(input_version="new"), dict(observations=[row,row])]:
            self.assertEqual(patch_review(dict(state,**changed),"a")["outcome"], "stopped")
        checked["seam"]["passed"] = False
        self.assertEqual(patch_review(state,"a")["outcome"], "stopped")


    def test_internal_join_requires_one_valid_pair(self):
        from unittest.mock import patch
        from ai_cad.backends.step import comparison
        parts = (("left", {"a":1,"b":2}), ("right", {"c":3,"d":4}))
        with patch.object(comparison,"edge_residual",return_value=0.0002), patch.object(
                comparison,"seam",return_value={"peak":{}}):
            self.assertEqual(comparison.shared_seam(*parts,["a","d"],.001)["edges"], ["b","c"])
            with self.assertRaises(ValueError):
                comparison.shared_seam(*parts,["a","d"],.0001)
            with self.assertRaises(ValueError):
                comparison.shared_seam(*parts,["a","missing"],.001)
