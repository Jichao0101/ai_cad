"""Competing candidates share one target. Approval exposes only the verified winner."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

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
        self.root = Path(tmp.name).resolve()
        self.opinions = []
        self.areas = [1000., 920., 1120.]
        self.edge = "e"
        self.bad = set()
        self.sequence = [0, 1, 2]
        self.model_calls = 0
        self.rule = AreaStudy("extend", "floor", "length", "controlled", 900., 1050., "maximize")

        def propose(payload):
            i = len(payload["observations"])
            if payload.get("revision"):
                self.opinions.append(payload["revision"])
                i -= payload["revision"]["start"]
            self.model_calls += 1
            if i >= len(self.sequence):
                return {"finish": "prefer last"}
            return {"tool": "extend", "args": {"surface": "floor", "edge": "e" if not i else self.edge,
                                               "length": {"parameter": "length" + str(self.sequence[i])}}}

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
                            roles=("floor",), planned_trial=True, report_root=str(self.root))
        params = tuple(Parameter("length" + str(i), "base", "extend", "length", "mm", "trial",
                                 dict(actor="fixture", authorization="local", value=v))
                       for i, v in enumerate((5., 3., 8., 6., 7.)))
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
            self.assertEqual(len(view["comparison"]["candidates"]), 1 if expected == "incomplete_evidence" else 3)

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

    def test_limit_counts_first_trial_and_three_retries_across_copies(self):
        self.sequence = [0, 1, 2, 3, 4]
        self.areas = [1100., 1150., 1200., 1250., 1000.]
        self.bad = {1}
        view = self.app.run(replace(self.task, budget=12))
        self.assertEqual((view["outcome"], view["reason"]), ("stopped", "retry_limit"))
        self.assertEqual(self.model_calls, 4)
        self.assertEqual(len(self.rows), 4)
        self.assertEqual([o["failed_attempt"]["retries"] for o in view["observations"]], [0, 1, 2, 3])
        self.assertIsNone(view["comparison"]["selected"])
        self.assertNotIn("wait_id", view)
        self.assertEqual(self.service().advance(view["run_id"]), view)
        self.assertEqual(len(self.rows), 4)

    def test_repeated_failed_request_stops_before_second_write(self):
        self.sequence = [0, 0]
        self.bad = {0}
        view = self.app.run(self.task)
        self.assertEqual(view["reason"], "repeat_failed_trial")
        self.assertEqual(len(self.rows), 1)
        self.assertEqual(view["refusal"]["tool"], "extend")
        self.assertNotIn("wait_id", view)

    def test_deadline_prevents_dispatch_before_or_after_planning(self):
        for times, count in (([12], 0), ([1, 2, 12], 1)):
            with patch("ai_cad.core.executor.time", side_effect=times):
                view = self.app.run(replace(self.task, deadline_unix=10.))
            self.assertEqual(view["reason"], "deadline")
            self.assertEqual(self.model_calls, count)
            self.assertFalse(self.rows)
            self.assertNotIn("wait_id", view)
        with self.assertRaises(ValueError):
            self.app.create(replace(self.task, deadline_unix=float("nan")))

    def test_revise_current_round_only_and_protect_report(self):
        self.sequence = [0]
        first = self.app.run(replace(self.task, budget=6))
        run = first["run_id"]
        original = self.app.report_path(run)
        self.sequence = [1]
        prior = dict(wait_id=first["wait_id"], report_id=first["report_id"], actor="fixture")
        changed = self.service().revise(run, **prior, opinion="缩短一点 <script>")
        self.assertEqual(changed["outcome"], "review")
        self.assertEqual(changed["remaining"], 4)
        self.assertNotEqual(first["report_id"], changed["report_id"])
        self.assertNotEqual(first["wait_id"], changed["wait_id"])
        self.assertEqual(self.opinions[-1], {"opinion": "缩短一点 <script>", "start": 1})
        self.assertEqual(len(changed["comparison"]["candidates"]), 1)
        self.assertEqual(changed["comparison"]["selected"]["artifact"], "file1")
        later = self.app.report_path(run)
        self.assertNotEqual(later, original)
        html = later.read_text(encoding="utf8")
        self.assertIn("缩短一点 &lt;script&gt;", html)
        self.assertIn("3 mm（本次试验）", html)
        self.assertIn("允许面积 900–1050 mm²", html)
        data = json.loads(later.with_suffix(".json").read_text(encoding="utf8"))
        self.assertEqual(data["review_history"][0]["report_id"], first["report_id"])
        self.assertTrue(data["records"][0]["previous_round"])
        self.assertEqual(data["records"][1]["parameters"]["length"]["source"], "trial")
        self.assertEqual(data["rule"]["source"], "controlled")
        self.assertTrue(data["unverified"])
        with self.assertRaises(ValueError):
            self.app.confirm(run, **prior, accept=True)
        data = later.read_bytes()
        later.write_bytes(b"changed")
        decision = dict(wait_id=changed["wait_id"], report_id=changed["report_id"], actor="fixture", accept=True)
        with self.assertRaises(ValueError):
            self.app.confirm(run, **decision)
        later.write_bytes(data)
        self.app.confirm(run, **decision)
        self.assertEqual(self.app.selected(run)["artifact"], "file1")
        self.assertEqual(len(self.rows), 2)
        self.app.report_path(run).write_bytes(b"modified")
        with self.assertRaises(ValueError):
            self.app.selected(run)

    def test_finish_after_rejection_cannot_reuse_prior_candidate(self):
        self.sequence = [0]
        review = self.app.run(self.task)
        self.sequence = []
        result = self.app.revise(review["run_id"], wait_id=review["wait_id"],
                                 report_id=review["report_id"], actor="fixture", opinion="adjust")
        self.assertEqual(result["reason"], "revision_missing_candidate")
        self.assertNotIn("wait_id", result)
        self.assertEqual(len(self.rows), 1)

    def test_invalid_evidence_and_inverted_bounds(self):
        for bad in ({"source": ""}, {"minimum_mm2": 1100.}, {"maximum_mm2": float("inf")},
                    {"preference": "arbitrary"}):
            with self.assertRaises(ValueError):
                replace(self.rule, **bad)
