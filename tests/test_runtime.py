"""P1. Local file effects are test doubles, never CATIA operations."""
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from ai_cad.bootstrap import assemble
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding, Catalog
from ai_cad.core.executor import Executor
from ai_cad.core.journal import Busy
from ai_cad.domain.steering_wheel.surfaces import Surface, SurfaceRole, SurfaceSet
from ai_cad.domain.steering_wheel.patch import RepairScope, inspect_boundary, fill_patch


TOOLS = frozenset({"model.decide", "inspect_boundary", "fill_patch"})
TASK = Task("repair", "v1", TOOLS, 4, "host-1", "trial-doc")


class Fixture:
    def __init__(self, folder, mode="normal"):
        self.root = Path(folder)
        self.mode = mode
        original = Surface(SurfaceRole.ORIGINAL, "input", "face1", 1)
        self.scope = RepairScope(original, "target", "trial-doc", "rule-v1")
        self.fields = SurfaceSet("input")
        self.fields.publish(original)
        self.inspection = {"surface": original.ref(), "region": "target"}
        self.calls = self.root / "effects.jsonl"
        self.queries = []

    def plan(self, request):
        history = request["observations"]
        if not history:
            return {"tool": "inspect_boundary", "args": self.inspection}
        observed = history[0]["result"]
        if len(history) == 1 or history[-1]["result"]["status"] == "check_failed":
            return {"tool": "fill_patch", "args": dict(self.inspection,
                    boundary=observed["boundary"], supports=observed["supports"], rule_version="rule-v1")}
        return {"finish": "Trial review"}

    def inspect(self, args):
        query = {k: v for k, v in args.items() if k != "input_version"}
        inspect_boundary(self.scope, self.fields, query)
        return dict(query, status="observed", boundary=["e1", "e2"], supports=["s1"],
                    unit="mm", editable=self.mode != "protected", closed=True)

    def validate(self, task, args, observations):
        if self.mode == "before":
            raise ConnectionError("Stopped before dispatch")
        if task.session != "host-1" or task.document != self.scope.candidate:
            raise PermissionError("Unbound trial")
        payload = {k: v for k, v in args.items() if k != "input_version"}
        fill_patch(self.scope, self.fields, payload, observations[0]["result"])

    def receipts(self):
        if not self.calls.exists():
            return []
        return [json.loads(line) for line in self.calls.read_text().splitlines()]

    def effect(self, request):
        reply = {k: request[k] for k in ("operation_id", "session", "document")}
        failed = self.mode == "fail-first" and not self.receipts()
        reply.update(status="check_failed" if failed else "trial_ready")
        with self.calls.open("a") as stream:
            stream.write(json.dumps(reply) + "\n")
        if self.mode == "lost":
            raise ConnectionError("Reply lost after effect")
        return reply

    def query(self, request):
        self.queries.append(request["operation_id"])
        if self.mode == "unresolved":
            return {"status": "unknown"}
        return next(row for row in self.receipts() if row["operation_id"] == request["operation_id"])

    def bindings(self):
        return (Binding(Tool("model.decide", "model", "fixture"), self.plan),
                Binding(Tool("inspect_boundary", "cad", "read"), self.inspect),
                Binding(Tool("fill_patch", "cad", "trial", True), self.effect, self.validate, self.query))

    def app(self, revision="policy1"):
        return assemble(*self.bindings(), root=self.root, trial_tools={"fill_patch"}, revision=revision)


def decision(view):
    return dict(wait_id=view["wait_id"], report_id=view["report_id"], actor="test", accept=True)


class RuntimeTests(TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.fx = Fixture(work.name)
        self.app = self.fx.app()

    def child(self, mode, run):
        subprocess.run([sys.executable, "-B", __file__, str(self.fx.root), mode, run],
                       check=True, timeout=30, capture_output=True, text=True)

    def test_controller_readback_shares_wait(self):
        from tools.evaluation.offline_graph import start
        from tools.evaluation.read_status import read_status
        review = start(self.app, TASK)
        run = review["run_id"]
        panel = read_status(self.fx.app(), run)
        for key in ("run_id", "input_version", "outcome", "wait_id", "report_id"):
            self.assertEqual(panel[key], review[key])
        self.app.confirm(run, **decision(review))
        self.assertNotIn("wait_id", read_status(self.fx.app(), run))
        self.assertEqual(len(self.fx.receipts()), 1)

    def test_interrupted_at_dispatch_boundary(self):
        run = self.app.create(TASK)
        self.child("before", run)
        self.assertEqual(self.app.query(run)["outcome"], "pending")
        self.assertFalse(self.fx.receipts())
        self.assertEqual(self.fx.app().advance(run)["outcome"], "review")
        self.assertEqual(len(self.fx.receipts()), 1)
        self.assertFalse(self.fx.queries)

    def test_restart_before_dispatch_review_and_stale_approval(self):
        run = self.app.create(TASK)
        self.assertEqual(self.fx.app().query(run)["outcome"], "created")
        with self.assertRaises(Busy):
            self.fx.app().create(TASK)
        self.child("normal", run)
        view = self.app.query(run)
        self.assertEqual(view["outcome"], "review")
        self.assertEqual(self.fx.app().advance(run), view)
        self.assertEqual([o["tool"] for o in view["observations"]], ["inspect_boundary", "fill_patch"])
        self.assertEqual(view["remaining"], 2)
        self.assertIn(["engineering"], [s["next"] for s in self.app.trace(run)])
        reply = decision(view)
        for invalid in ("report_id", "wait_id"):
            with self.assertRaises(ValueError):
                self.app.confirm(run, **dict(reply, **{invalid: "stale"}))
        with self.assertRaises(Busy):
            self.app.create(TASK)
        self.assertEqual(self.fx.app().confirm(run, **reply)["outcome"], "accepted")
        with self.assertRaises(ValueError):
            self.app.confirm(run, **reply)
        self.assertEqual(len(self.fx.receipts()), 1)
        self.assertNotEqual(self.fx.app().create(TASK), run)

    def test_lost_reply_reconnect_query_only(self):
        run = self.app.create(TASK)
        self.child("lost", run)
        self.assertEqual(self.app.query(run)["outcome"], "pending")
        self.fx.validate = lambda *_: self.fail("Revalidating a dispatched operation")
        view = self.fx.app().advance(run)
        self.assertEqual(view["outcome"], "review")
        self.assertEqual(self.fx.queries, [run + ":2"])
        self.assertEqual(len(self.fx.receipts()), 1)
        self.assertEqual(self.app.confirm(run, **dict(decision(view), accept=False))["outcome"], "rejected")

    def test_deadline_does_not_prevent_reconciliation(self):
        run = self.app.create(replace(TASK, deadline_unix=10.))
        self.fx.mode = "lost"
        with patch("ai_cad.core.executor.time", return_value=1.), self.assertRaises(ConnectionError):
            self.app.advance(run)
        with patch("ai_cad.core.executor.time", return_value=11.):
            view = self.fx.app().advance(run)
        self.assertEqual(view["reason"], "deadline")
        self.assertEqual(self.fx.queries, [run + ":2"])
        self.assertEqual(len(self.fx.receipts()), 1)
        self.assertEqual(view["observations"][-1]["result"]["status"], "trial_ready")
        self.assertNotIn("wait_id", view)

    def test_unknown_effect_quarantined(self):
        run = self.app.create(TASK)
        self.child("lost", run)
        self.fx.mode = "unresolved"
        result = self.fx.app().advance(run)
        self.assertEqual(result["reason"], "unverified_effect")
        self.assertEqual(self.app.advance(run)["outcome"], "stopped")
        with self.assertRaises(Busy):
            self.app.create(TASK)
        self.assertEqual(len(self.fx.receipts()), 1)

    def test_actor_cannot_bypass_authority(self):
        with self.assertRaises(PermissionError):
            Executor(Catalog(self.fx.bindings()), TASK)("fill_patch", {"input_version": "v1"})
        run = self.app.create(replace(TASK, document="wrong"))
        with self.assertRaises(PermissionError):
            self.fx.app("policy2").advance(run)
        rejected = self.app.advance(run)
        self.assertEqual(rejected["outcome"], "rejected")
        self.assertEqual(self.app.query(run), rejected)
        self.assertNotEqual(self.app.create(TASK), run)
        self.assertEqual(self.app.advance(run), rejected)
        self.assertFalse(self.fx.receipts())

    def test_protection(self):
        self.fx.mode = "protected"
        self.assertEqual(self.app.run(TASK)["reason"], "invalid_binding")
        self.app.create(TASK)
        self.assertFalse(self.fx.receipts())

    def test_rejected_plan_releases_session(self):
        for plan in ({"tool": "unlisted", "args": {}}, {"invalid": True}):
            self.fx.plan = lambda _: plan
            self.assertEqual(self.fx.app().run(TASK)["outcome"], "rejected")
        self.assertFalse(self.fx.receipts())
        self.app.create(TASK)

    def test_failed_trial_cannot_be_approved_after_observations(self):
        self.fx.mode = "fail-first"
        propose = self.fx.plan

        def premature_finish(payload):
            n = len(payload["observations"])
            if n == 2:
                return {"tool": "inspect_boundary", "args": self.fx.inspection}
            return propose(payload) if n < 2 else {"finish": "OK"}

        self.fx.plan = premature_finish
        view = self.fx.app().run(TASK)
        self.assertEqual((view["outcome"], view["reason"]), ("stopped", "check_failed"))
        self.assertNotIn("wait_id", view)
        self.assertEqual(len(self.fx.receipts()), 1)

    def test_failure_feedback_budget_shared(self):
        self.fx.mode = "fail-first"
        result = self.app.run(TASK)
        self.assertEqual([x["status"] for x in self.fx.receipts()], ["check_failed", "trial_ready"])
        self.assertEqual(result["remaining"], 1)
        self.assertEqual(result["outcome"], "review")

    def test_stop_before_effect(self):
        view = self.app.run(replace(TASK, budget=1))
        self.assertEqual(view["reason"], "budget")
        self.assertFalse(self.fx.receipts())


if __name__ == "__main__":
    root, mode, run = sys.argv[1:]
    try:
        Fixture(root, mode).app().advance(run)
    except ConnectionError:
        if mode not in ("lost", "before"):
            raise
    else:
        if mode in ("lost", "before"):
            raise AssertionError("Fault did not fire")
