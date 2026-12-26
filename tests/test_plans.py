"""P3 controlled planning fixtures, no external model or CAD writes."""
import json
from tempfile import TemporaryDirectory
from unittest import TestCase

from ai_cad.bootstrap import assemble
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding


A = {"id": "A", "tool": "measure", "args": {"surface": "face"}, "expect": "gap"}
B = {"id": "B", "tool": "convert", "args": {"length": {"from": "A", "field": "gap"}}, "expect": "value"}
C = dict(B, tool="angle")


class PlanTests(TestCase):
    def run_plan(self, proposal, budget=4, measured=None):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.calls = []
        self.decisions = 0

        def decide(payload):
            self.decisions += 1
            return {"finish": "Review evidence"} if payload["observations"] else proposal

        def measure(args):
            self.calls.append("measure")
            return measured if measured is not None else {"status": "observed", "gap": 5.}

        def convert(args):
            self.calls.append("convert")
            return {"status": "observed", "value": args["length"] / 1000.}

        def write(*args):
            self.fail("Write was reached")

        template = [dict(A, args={"surface": {"input": "sheet"}}), B]
        bindings = (
            Binding(Tool("model.decide", "model", "test"), decide),
            Binding(Tool("measure", "cad", "measure", inputs=("surface:role",), outputs=("gap:mm",)),
                    measure, roles=("face",)),
            Binding(Tool("convert", "cad", "convert", inputs=("length:mm",), outputs=("value:scalar",)), convert),
            Binding(Tool("increment", "cad", "inc", inputs=("length:scalar",), outputs=("value:scalar",)), convert),
            Binding(Tool("angle", "cad", "angle", inputs=("length:deg",), outputs=("value:scalar",)), convert),
            Binding(Tool("edit", "cad", "write", True), write, write, write),
            Binding(Tool("measured_pair", "cad", "test graph", kind="workflow",
                         inputs=("sheet:role",), outputs=("value:scalar",)), None,
                    measured_at=("test:measure-convert",), recipe=json.dumps(template)),
        )
        app = assemble(*bindings, root=folder.name, trial_tools={"edit"}, revision="test-v1")
        scope = frozenset(b.tool.name for b in bindings)
        return app.run(Task("measure", "v1", scope, budget, "host", "trial"))

    def test_dynamic_and_frozen_route_identical_evidence(self):
        for proposal in ({"plan": [B, A]}, {"tool": "measured_pair", "args": {"sheet": "face"}}):
            with self.subTest(proposal=proposal):
                result = self.run_plan(proposal)
                self.assertEqual(result["outcome"], "review")
                self.assertEqual(result["remaining"], 2)
                self.assertEqual(self.decisions, 2)
                self.assertEqual(self.calls, ["measure", "convert"])
                observed = result["observations"][-1]
                self.assertEqual(observed["args"], {"length": 5.})
                self.assertEqual(observed["result"]["value"], .005)
                self.assertEqual(observed["step"]["args"], B["args"])
                self.assertEqual(observed["workflow"], proposal.get("tool", ""))

    def test_bad_late_steps_refuse_entire_plan(self):
        for problem, tail in [
            ("cycle", dict(B, args={"length": {"from": "B", "field": "value"}},
                           tool="increment")),
            ("unknown_output", dict(B, expect="not_here")),
            ("missing_dependency", dict(B, args={"length": {"from": "A", "field": "absent"}})),
            ("type_or_unit_mismatch", C),
            ("unknown_or_unauthorized_tool", dict(B, tool="unknown")),
            ("invalid_fields", dict(B, script="arbitrary")),
            ("not_read_operation", dict(B, tool="edit")),
            ("invalid_inputs", dict(B, args=dict(B["args"], threshold=2))),
            ("unverified_literal", dict(B, args={"length": 7})),
            ("unbound_role", dict(A, id="B", args={"surface": "outside"})),
        ]:
            with self.subTest(problem=problem):
                result = self.run_plan({"plan": [A, tail]})
                self.assertEqual(result["outcome"], "rejected")
                self.assertIn(problem, result["reason"])
                self.assertEqual(self.calls, [])

    def test_budget_checked_before_dispatch(self):
        self.assertEqual(self.run_plan({"plan": [A, B]}, budget=1)["reason"], "plan:over_budget")
        self.assertFalse(self.calls)

    def test_runtime_output_rechecked(self):
        for measured in ({"status": "observed"}, {"status": "observed", "gap": "5mm"}):
            result = self.run_plan({"plan": [A, B]}, measured=measured)
            self.assertEqual(result["reason"], "A:invalid_result")
            self.assertEqual(self.calls, ["measure"])

    def test_failure_returns_to_parent_skipping_remaining_operations(self):
        result = self.run_plan({"plan": [A, B]}, measured={"status": "unavailable", "reason": "no_workbench"})
        self.assertEqual(self.calls, ["measure"])
        self.assertEqual(self.decisions, 2)
        self.assertEqual(result["remaining"], 3)
        self.assertEqual(result["observations"][0]["result"]["reason"], "no_workbench")
