"""Managed plan regression with in-memory effects. No CAD and no external planner."""
import json
from types import SimpleNamespace
from copy import deepcopy
from dataclasses import replace
from tempfile import TemporaryDirectory
from unittest import TestCase

from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.model import decision_binding
from ai_cad.bootstrap.upstream import candidate_readback
from ai_cad.contracts import Task, Tool
from ai_cad.contracts.parameter import Parameter
from ai_cad.core.catalog import Binding, Catalog


EXTEND = {"id": "extend", "tool": "extend", "expect": "artifact",
          "args": {"edge": "boundary", "length": {"parameter": "trial_mm"}}}
CUT = {"id": "cut", "tool": "cut", "expect": "artifact",
       "args": {"parent": {"from": "extend", "field": "artifact"}, "cutter": "plane"}}


class TrialPlanTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.events = []
        self.proposal = {"plan": [CUT, EXTEND]}
        self.valid = True
        self.failure = ""
        self.calls = 0

        def decide(payload):
            self.calls += 1
            return {"finish": "review"} if payload["observations"] else self.proposal

        def perform(request):
            self.events.append(deepcopy(request))
            status = self.failure or "trial_ready"
            return {**request, "status": status, "artifact": request["tool"] + "-result"}

        def validate(task, args, history):
            if "edge" in args and args["edge"] != "boundary":
                raise ValueError("Stale boundary")
            if "parent" in args and (not self.valid or history[-1]["result"]["artifact"] != args["parent"]):
                raise ValueError("Invalid candidate")

        def query(_):
            self.fail("No unresolved operation to reconcile")

        output = ("artifact:observed_id",)
        self.tools = (
            Binding(Tool("model.decide", "model", "fixture"), decide),
            Binding(Tool("extend", "cad", "trial", True, ("edge:observed_id", "length:mm"), output),
                    perform, validate, query, planned_trial=True),
            Binding(Tool("cut", "cad", "trial", True, ("parent:observed_id", "cutter:role"), output),
                    perform, validate, query, roles=("plane",), planned_trial=True, parent_tool="extend"),
            Binding(Tool("read", "cad", "baseline", outputs=("gap:mm",)), lambda _: {"status": "observed", "gap": 5}),
        )
        self.param = Parameter("trial_mm", "v1", "extend", "length", "mm", "trial",
                               {"actor": "fixture", "authorization": "local", "value": 5.})
        self.app = assemble(*self.tools, root=tmp.name, revision="test", trial_tools={"extend", "cut"})
        self.task = Task("test", "v1", frozenset(b.tool.name for b in self.tools), 4, "host", "doc", (self.param,))

    def test_parent_receipt_and_two_calls_one_plan(self):
        view = self.app.run(self.task)
        self.assertEqual(view["outcome"], "review")
        self.assertEqual(self.calls, 2)
        self.assertEqual([c["tool"] for c in self.events], ["extend", "cut"])
        self.assertEqual(self.events[0]["args"]["length"], 5.)
        self.assertEqual(self.events[1]["args"]["parent"], "extend-result")
        self.assertEqual([c["operation_id"] for c in self.events], [view["run_id"] + suffix for suffix in (":1", ":2")])
        self.assertTrue(all(o["step"]["trial_only"] for o in view["observations"]))
        self.assertEqual(view["remaining"], 2)

    def test_refuse_new_branch_and_unapproved_length_before_writing(self):
        read = {"id": "source", "tool": "read", "expect": "gap", "args": {}}
        for steps in (
            [EXTEND, dict(CUT, args={"parent": "unrelated", "cutter": "plane"})],
            [EXTEND, dict(EXTEND, id="second")],
            [EXTEND, dict(CUT, args=dict(CUT["args"], cutter="other"))],
            [dict(EXTEND, args=dict(EXTEND["args"], length=5))],
            [read, dict(EXTEND, args=dict(EXTEND["args"], length={"from": "source", "field": "gap"}))],
            [EXTEND, read],
        ):
            with self.subTest(steps=steps):
                self.proposal = {"plan": steps}
                self.assertEqual(self.app.run(self.task)["outcome"], "rejected")
                self.assertFalse(self.events)

    def test_invalidated_edge_and_parent_stop_at_first_consumer(self):
        self.proposal = {"plan": [dict(EXTEND, args=dict(EXTEND["args"], edge="expired")), CUT]}
        stopped = self.app.run(self.task)
        self.assertEqual(stopped["outcome"], "rejected")
        self.assertEqual(stopped["refusal"], {"at": "extend", "tool": "extend", "skipped": ["cut"]})
        self.assertFalse(stopped["queue"])
        self.assertFalse(self.events)
        self.valid = False
        self.proposal = {"plan": [EXTEND, CUT]}
        stopped = self.app.run(self.task)
        self.assertEqual(stopped["outcome"], "rejected")
        self.assertEqual(stopped["refusal"]["at"], "cut")
        self.assertEqual([c["tool"] for c in self.events], ["extend"])

    def test_check_failed_discards_tail(self):
        self.failure = "check_failed"
        view = self.app.run(self.task)
        self.assertEqual(view["reason"], "check_failed")
        self.assertEqual(view["observations"][0]["feedback"]["skipped"], [CUT])
        self.assertEqual(len(self.events), 1)

    def test_unknown_effect_cannot_dispatch_again(self):
        self.failure = "unknown"
        view = self.app.run(self.task)
        self.assertEqual(view["reason"], "unverified_effect")
        self.assertEqual(self.app.advance(view["run_id"])["outcome"], "stopped")
        self.assertEqual(len(self.events), 1)

    def test_no_implicit_authority(self):
        with self.assertRaises(ValueError):
            Catalog((replace(self.tools[1], query=None),))
        with self.assertRaises(PermissionError):
            assemble(replace(self.tools[0], read_only_planner=True), *self.tools[1:],
                     root=self.root, revision="test", trial_tools={"extend", "cut"})
        with self.assertRaises(PermissionError):
            self.app.run(replace(self.task, session=""))
        self.assertFalse(self.events)

    def test_scoped_workflow_replans_after_failed_child_and_candidate_inspection(self):
        calls, receipts = [], {}
        source = SimpleNamespace(pid="host", document="doc", version="v1")
        ws = SimpleNamespace(source=source, lookup=lambda key: (None, receipts[key]))

        def respond(messages):
            self.assertIn("授权的副本", messages[0]["content"])
            payload = json.loads(messages[-1]["content"])
            rows = payload["observations"]
            calls.append(len(rows))
            if not rows:
                return {"tool": "routine", "args": {}}
            if len(rows) == 2:
                self.assertEqual(rows[-1]["feedback"]["status"], "check_failed")
                return {"tool": "cad.candidate_readback", "args": {"artifact": rows[0]["result"]["artifact"]}}
            if len(rows) == 3:
                self.assertEqual(rows[-1]["result"]["measurement"], {"gap": 2})
                return {"tool": "alternate", "args": {"parent": rows[-1]["result"]["candidate"], "cutter": "plane"}}
            return {"finish": "review"}

        def effect(cmd):
            self.events.append(cmd["tool"])
            status = "check_failed" if cmd["tool"] == "cut" else "trial_ready"
            key = cmd["tool"] + "-result"
            receipts[key] = dict(cmd, artifact=key, status=status, version="v2", readback={"gap": 2})
            return receipts[key]

        model = decision_binding("受控测试", "substitute", "offline", respond, trials=True)
        extend, cut = [replace(x, implementation=effect, validate=lambda *_: None) for x in self.tools[1:3]]
        alternate = replace(cut, tool=replace(cut.tool, name="alternate", kind="composite"),
                            report_root=self.root)
        recipe = Binding(Tool("routine", "cad", "routine", writes=True, kind="workflow"),
                         None, recipe=json.dumps([EXTEND, CUT]), measured_at=("fixture:recipe",))
        with self.assertRaises(ValueError):
            Catalog((extend, cut, replace(recipe, tool=replace(recipe.tool, writes=False))))
        allowed = {"extend", "cut", "alternate", "routine"}
        app = assemble(model, replace(extend, report_root=self.root), replace(cut, report_root=self.root),
                       alternate, recipe, candidate_readback(ws), root=self.root, revision="r3", trial_tools=allowed)
        task = replace(self.task, permitted=frozenset(allowed | {"model.decide", "cad.candidate_readback"}), budget=8)
        with self.assertRaises(PermissionError):
            app.create(replace(task, permitted=task.permitted - {"cut"}))
        self.assertFalse(self.events)
        view = app.run(task)
        self.assertEqual(view["outcome"], "review")
        self.assertEqual(calls, [0, 2, 3, 4])
        self.assertEqual(self.events, ["extend", "cut", "alternate"])
        self.assertEqual(view["observations"][0]["workflow"], "routine")
