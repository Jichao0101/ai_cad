"""Competing candidates share one target. Approval exposes only the verified winner."""
from dataclasses import replace
from tempfile import TemporaryDirectory
from unittest import TestCase

from ai_cad.bootstrap import assemble
from ai_cad.contracts import Task, Tool
from ai_cad.contracts.parameter import Parameter
from ai_cad.contracts.study import AreaStudy
from ai_cad.core.catalog import Binding


class StudyTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.rows = {}
        self.areas = [1000., 920., 1120.]
        self.edge = "e"
        self.bad = set()
        self.rule = AreaStudy("extend", "floor", "length", "controlled", 900., 1050., "maximize")

        def propose(payload):
            i = len(payload["observations"])
            if i >= 3:
                return {"finish": "prefer last"}
            return {"tool": "extend", "args": {"surface": "floor", "edge": "e" if not i else self.edge,
                                               "length": {"parameter": "length" + str(i)}}}

        def perform(command):
            i = len(self.rows)
            key = command["operation_id"]
            ok = i not in self.bad
            receipt = {k: command[k] for k in ("document", "session", "operation_id")}
            receipt.update(status="trial_ready" if ok else "check_failed", artifact="file" + str(i),
                           version="hash" + str(i), input_version="base", parent_version="base",
                           readback=dict(surface={"area_mm2": self.areas[i]}, passed=ok,
                                         protected_unchanged=True, reopened_consistent=True, topology_matches=ok))
            self.rows[key] = receipt
            return receipt

        tool = Tool("extend", "cad", "trial", True, ("surface:role", "edge:observed_id", "length:mm"),
                    ("artifact:observed_id",))
        operation = Binding(tool, perform, lambda *_: None, lambda cmd: self.rows[cmd["operation_id"]],
                            roles=("floor",), planned_trial=True)
        params = tuple(Parameter("length" + str(i), "base", "extend", "length", "mm", "trial",
                                 dict(actor="fixture", authorization="local", value=v))
                       for i, v in enumerate((5., 3., 8.)))
        self.task = Task("compare", "base", frozenset({"model.decide", "extend"}), 4, "1", "doc", params, self.rule)

        def service():
            return assemble(Binding(Tool("model.decide", "model", "control"), propose), operation,
                            root=tmp.name, trial_tools={"extend"}, revision="compare")

        self.service = service
        self.app = service()

    def test_winner_is_bound_to_approval_and_file(self):
        review = self.app.run(self.task)
        run = review["run_id"]
        result = review["comparison"]
        self.assertEqual(result["candidates"][2]["assessment"], "area_outside_limits")
        self.assertEqual(result["selected"]["artifact"], "file0")
        self.assertTrue(result["selected"]["trial_only"])
        with self.assertRaises(PermissionError):
            self.app.selected(run)
        self.app = self.service()
        row = self.rows[run + ":1"]
        approval = dict(wait_id=review["wait_id"], report_id=review["report_id"], accept=True, actor="fixture")
        row["version"] = "changed"
        with self.assertRaises(ValueError):
            self.app.confirm(run, **approval)
        row["version"] = "hash0"
        self.app.confirm(run, **approval)
        self.assertEqual(self.app.selected(run), result["selected"])
        row["version"] = "changed"
        with self.assertRaises(ValueError):
            self.app.selected(run)

    def test_tie_no_preference_missing_data_and_no_solution(self):
        for values, pref, expected in (
            ([1000., 1000., 1120.], "maximize", "tied_candidates"),
            ([1000., 920., 1120.], "", "preference_required"),
            ([None, 900., 1120.], "minimize", "incomplete_evidence"),
            ([899., 890., 1120.], "maximize", "no_feasible_candidate"),
        ):
            self.rows.clear()
            self.areas = values
            view = self.app.run(replace(self.task, study=replace(self.rule, preference=pref)))
            self.assertEqual(view["reason"], expected)
            self.assertNotIn("wait_id", view)
            self.assertIsNone(view["comparison"]["selected"])
            self.assertEqual(len(view["comparison"]["candidates"]), 3)

    def test_failed_geometry_does_not_win_even_when_last_or_larger(self):
        self.bad = {0, 2}
        review = self.app.run(self.task)
        self.assertEqual(review["comparison"]["selected"]["artifact"], "file1")
        self.app.confirm(review["run_id"], wait_id=review["wait_id"], report_id=review["report_id"],
                         accept=False, actor="fixture")
        with self.assertRaises(PermissionError):
            self.app.selected(review["run_id"])

    def test_cannot_compare_different_edges_or_unrelated_rules(self):
        for bad in ({"surface": "roof"}, {"variable": "edge"}, {"tool": "split"}):
            with self.assertRaises(ValueError):
                self.app.create(replace(self.task, study=replace(self.rule, **bad)))
        self.edge = "elsewhere"
        self.assertEqual(self.app.run(self.task)["reason"], "comparison_scope_changed")
        self.assertEqual(len(self.rows), 1)

    def test_invalid_evidence_and_inverted_bounds(self):
        for bad in ({"source": ""}, {"minimum_mm2": 1100.}, {"maximum_mm2": float("inf")},
                    {"preference": "arbitrary"}):
            with self.assertRaises(ValueError):
                replace(self.rule, **bad)
