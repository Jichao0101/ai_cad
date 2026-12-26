"""Controlled inputs for provenance checks. No production dimensions or CAD writes."""
from dataclasses import replace
import json
from tempfile import TemporaryDirectory
from unittest import TestCase

from ai_cad.bootstrap import assemble
from ai_cad.contracts import RequestRejected, Task, Tool
from ai_cad.contracts.parameter import Parameter
from ai_cad.core.catalog import Binding, Catalog
from ai_cad.core.executor import Executor
from ai_cad.workflow.nodes.review import report_id


P = Parameter("span", "v1", "check", "length", "mm", "specified", {"actor": "engineer", "value": 8})
REF = {"parameter": "span"}
ACTION = {"tool": "check", "args": {"length": REF}}
FIRST = dict(ACTION, id="A", expect="result")
SECOND = dict(FIRST, id="B", args={"length": {"from": "A", "field": "result"}})
CALC = {"formula": "difference", "terms": [
    {"object": "edge.a", "measurement": "obs1", "unit": "mm", "value": 15},
    {"object": "edge.b", "measurement": "obs2", "unit": "mm", "value": 6}]}
SEARCH = {"low": 1, "high": 5, "objective": "maximize", "constraint": "clearance",
          "minimum": 2, "metric_unit": "mm", "candidates": [
              {"value": 2, "measurement": "obs1", "measured": 3},
              {"value": 4, "measurement": "obs2", "measured": 2},
              {"value": 5, "measurement": "obs3", "measured": 1}]}


class ParameterTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.calls, self.prompts = [], []
        self.proposal = ACTION

        def decide(p):
            self.prompts.append(p)
            return {"finish": "review"} if p["observations"] else self.proposal

        def check(p):
            self.calls.append(p)
            return {"status": "observed", "result": p["length"]}

        entry = Tool("check", "cad", "read", inputs=("length:mm",), outputs=("result:mm",))
        recipe = [dict(FIRST, args={"length": {"input": "span"}})]
        self.bindings = (
            Binding(Tool("model.decide", "model", "fixture"), decide),
            Binding(entry, check), Binding(replace(entry, name="other"), check),
            Binding(Tool("fixed", "cad", "fixture", kind="workflow", inputs=("span:mm",)),
                    None, measured_at=("test",), recipe=json.dumps(recipe)))
        self.app = assemble(*self.bindings, root=temp.name)
        scope = frozenset(b.tool.name for b in self.bindings)
        self.task = Task("test", "v1", scope, 4, parameters=(P,))

    def test_snapshot_and_report(self):
        parameter = replace(P, basis=P.basis.copy())
        run = self.app.create(replace(self.task, parameters=(parameter,)))
        parameter.basis["value"] = 900
        view = self.app.advance(run)
        self.assertEqual(view["outcome"], "review")
        self.assertEqual(self.calls, [{"length": 8, "input_version": "v1"}])
        self.assertNotIn("engineer", json.dumps(self.prompts))
        proof = view["observations"][0]["step"]["parameters"]["length"]
        self.assertEqual(proof["basis"]["actor"], "engineer")
        self.assertEqual(view["report_id"], report_id(view))
        proof["basis"]["actor"] = "changed"
        self.assertNotEqual(view["report_id"], report_id(view))
        self.assertEqual(self.app.query(run)["report_id"], view["report_id"])

    def test_computed_and_measured_search(self):
        for source, basis, expected in (("calculated", CALC, 9), ("searched", SEARCH, 4),
                                        ("searched", dict(SEARCH, objective="minimize"), 2)):
            self.proposal = {"tool": "fixed", "args": {"span": REF}}
            view = self.app.run(replace(self.task, parameters=(replace(P, source=source, basis=basis),)))
            self.assertEqual(self.calls[-1]["length"], expected)
            record = view["observations"][0]
            self.assertEqual(record["workflow"], "fixed")
            self.assertEqual(record["step"]["parameters"]["length"]["basis"], basis)

    def test_trial_only_follows_dependencies(self):
        trial = replace(P, source="trial", basis=dict(P.basis, authorization="approval1"))
        self.proposal = {"plan": [SECOND, FIRST]}
        view = self.app.run(replace(self.task, parameters=(trial,)))
        self.assertEqual(len(self.calls), 2)
        self.assertTrue(all(row["step"]["trial_only"] for row in view["observations"]))
        self.assertNotIn("approval1", json.dumps(self.prompts))

    def test_reject_invalid_evidence_at_creation(self):
        for p in (replace(P, input_version="other"), replace(P, unit="deg"),
                  replace(P, source="trial"), replace(P, basis=dict(P.basis, actor=" ")),
                  replace(P, basis=dict(P.basis, value=True)), replace(P, basis=dict(P.basis, value=float("nan"))),
                  replace(P, source="calculated", basis=dict(CALC, formula="script")),
                  replace(P, source="calculated", basis=dict(CALC, terms=[dict(t, unit="deg") for t in CALC["terms"]])),
                  replace(P, source="searched", basis=dict(SEARCH, minimum=10)),
                  replace(P, source="searched", basis=dict(SEARCH, high=3))):
            with self.subTest(p=p), self.assertRaises(ValueError):
                self.app.create(replace(self.task, parameters=(p,)))
        with self.assertRaises(ValueError):
            self.app.create(replace(self.task, parameters=(P, P)))
        self.assertFalse(self.calls or self.prompts)

    def test_invalid_single_and_late_requests_never_dispatch(self):
        for arg in (3, True, {"parameter": "missing"}, dict(REF, value=7), dict(REF, source="trial")):
            for self.proposal in (dict(ACTION, args={"length": arg}),
                                  {"plan": [FIRST, dict(SECOND, args={"length": arg})]}):
                self.assertEqual(self.app.run(self.task)["outcome"], "rejected")
        self.proposal = dict(ACTION, tool="other")
        self.assertIn("parameter_scope_mismatch", self.app.run(self.task)["reason"])
        self.proposal = ACTION
        old = replace(P, source="reference", basis={"reference": "sample", "value": 8})
        self.assertIn("reference_only", self.app.run(replace(self.task, parameters=(old,)))["reason"])
        self.assertFalse(self.prompts[-1]["parameters"][0]["usable"])
        self.assertFalse(self.calls)

    def test_dispatch_rechecks_materialized_value(self):
        executor = Executor(Catalog(self.bindings), self.task, run="test")
        state = dict(run_id="test", input_version="v1", remaining=3)
        with self.assertRaisesRegex(RequestRejected, "missing_parameter_admission"):
            executor("check", dict(input_version="v1", length=8), state=state)
        state.update(executor.prepare(ACTION, state))
        with self.assertRaisesRegex(RequestRejected, "changed_parameter_value"):
            executor("check", dict(input_version="v1", length=9), state=state)
        self.assertFalse(self.calls)

    def test_fixed_workflow_checks_public_and_internal_units(self):
        *tools, fixed = self.bindings
        for spec, value, problem in (
            (("span:deg",), REF, "workflow_unit_or_type_mismatch"),
            (("span:mm",), 8, "invalid_workflow_binding"),
            (("span:mm",), {"from": "A", "field": "result"}, "invalid_workflow_binding"),
            (("span:mm", "other:mm"), REF, "unused_workflow_inputs"),
        ):
            binding = replace(fixed, tool=replace(fixed.tool, inputs=spec))
            executor = Executor(Catalog((*tools, binding)), self.task, run="test")
            args = {item.partition(":")[0]: value for item in spec}
            with self.subTest(spec=spec), self.assertRaisesRegex(RequestRejected, problem):
                executor.prepare({"tool": "fixed", "args": args}, {"remaining": 2})
        self.assertFalse(self.calls)
