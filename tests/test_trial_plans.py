"""Managed plan regression with in-memory effects. No CAD and no external planner."""
from copy import deepcopy
from dataclasses import replace
from tempfile import TemporaryDirectory
from unittest import TestCase

from ai_cad.bootstrap import assemble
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
