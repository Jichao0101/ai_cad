"""Parent authority and branch independence. No desktop, files, or model required."""
from dataclasses import replace
from tempfile import TemporaryDirectory
from unittest import TestCase

from ai_cad.application.lineage import Design, PARENT
from ai_cad.application.stages import Stage, StagePlan
from ai_cad.core.journal import Busy
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.model import plan_stages
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding


class ReleaseTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.rows = {}
        self.decisions = 0

    def branch(self, parent=None, *, stage=None):
        def decide(request):
            self.decisions += 1
            start = request.get("revision", {}).get("start", 0)
            if request["observations"][start:]:
                return {"finish": "review"}
            return {"plan": [
                {"id": "first", "tool": "first", "expect": "artifact", "args": {}},
                {"id": "last", "tool": "last", "expect": "artifact",
                 "args": {"parent": {"from": "first", "field": "artifact"}}}]}

        def write(cmd):
            key = cmd["operation_id"]
            base = cmd["args"]["input_version"]
            predecessor = cmd["args"].get("parent")
            self.rows[key] = dict(operation_id=key, document=cmd["document"], session=cmd["session"],
                                  artifact=key, status="trial_ready", input_version=base,
                                  version="version-"+key, readback={"passed": True},
                                  parent_version=self.rows[predecessor]["version"] if predecessor else base)
            return self.rows[key]

        ops = tuple(Binding(Tool(op, "cad", op, True, ("parent:observed_id",) if prior else (),
                                  ("artifact:observed_id",)), write, lambda *_: None,
                            lambda cmd: self.rows[cmd["operation_id"]], planned_trial=True, parent_tool=prior,
                            report_root=self.root if stage else "")
                    for op, prior in (("first", ""), ("last", "first")))
        app = assemble(Binding(Tool("model.decide", "model", "controlled"), decide), *ops,
                       root=self.root, revision="test", trial_tools={"first", "last"}, upstream=parent, stage=stage)
        return app, Task("branch", parent.version if parent else "baseline",
                         frozenset(("first", "last", "model.decide")), 4, "pid", "doc")

    def approve(self, parent=None):
        app, task = self.branch(parent)
        view = app.run(task)
        run = view["run_id"]
        with self.assertRaises(PermissionError):
            app.release(run)
        app.confirm(run, wait_id=view["wait_id"], report_id=view["report_id"], accept=True,
                    actor="automated-fixture-only")
        return app.release(run)

    def test_siblings_independent_and_common_dependency_checked(self):
        common = self.approve()
        one, two = self.approve(common), self.approve(common)
        self.rows[one.artifact]["version"] = "changed"
        with self.assertRaises(ValueError):
            one.verify(one.version)
        two.verify(two.version)
        first = next(k for k in self.rows if k.startswith(common.run) and k != common.artifact)
        self.rows[first]["version"] = "changed"
        with self.assertRaises(ValueError):
            two.verify(two.version)

    def test_changed_approval_or_input_blocks_task(self):
        parent = self.approve()
        app, task = self.branch(parent)
        with self.assertRaises(ValueError):
            app.create(replace(task, input_version="unrelated"))
        stale, _ = self.branch(replace(parent, report_id="other"))
        with self.assertRaises(ValueError):
            stale.create(task)
        run = app.create(task)
        self.rows[parent.artifact]["version"] = "changed"
        with self.assertRaises(ValueError):
            app.advance(run)
        self.assertEqual(len(self.rows), 2)

    def test_persistent_dependency_change(self):
        policy = dict.fromkeys(PARENT, "last")
        design = Design(self.root, "doc", policy)
        design.original("baseline", expected=0)
        common = self.approve()
        armature = self.approve(common)
        first = self.approve(common)
        solid = self.approve(first)
        for i, (key, result) in enumerate(zip(PARENT, (common, armature, first, solid)), 1):
            design.publish(key, result, expected=i)
        before = design.current()
        self.assertFalse(before["pending"])
        reopened = Design(self.root, "doc", policy)
        self.assertEqual(before, reopened.current())
        second = self.approve(common)
        self.assertEqual(reopened.publish("foam_design", second, expected=5), ["foam"])
        self.assertEqual(design.current()["pending"], ["foam"])
        self.assertEqual(design.require("armature", armature), armature)
        with self.assertRaises(ValueError):
            design.publish("foam", solid, expected=6)
        with self.assertRaises(ValueError):
            design.publish("foam_design", first, expected=6)
        new_common = self.approve()
        with self.assertRaises(ValueError):
            design.publish("repaired", new_common, expected=5)
        self.assertEqual(design.publish("repaired", new_common, expected=6), ["armature", "foam_design"])
        self.assertEqual(design.current()["pending"], ["armature", "foam_design", "foam"])
        with self.assertRaises(ValueError):
            design.require("armature", armature)
        with self.assertRaises(ValueError):
            design.publish("armature", armature, expected=7)
        self.assertEqual(before["active"]["original"], reopened.current()["active"]["original"])

    def test_document_and_policy(self):
        policy = dict.fromkeys(PARENT, "last")
        design = Design(self.root, "other", policy)
        design.original("baseline", expected=0)
        parent = self.approve()
        with self.assertRaises(ValueError):
            design.publish("repaired", parent, expected=1)
        with self.assertRaises(ValueError):
            Design(self.root, "other", dict(policy, foam="other")).current()

    def test_authorized_stages_follow_approved_parent_once(self):
        repair = Stage("repair", "original", "last", ("passed",), ("first", "last"))
        child = replace(repair, name="downstream", source="repair")
        for seq in (["repair"], ["downstream", "repair"], ["repair", "repair"], ["other", "downstream"]):
            with self.assertRaises(ValueError):
                StagePlan.proposed("project", "doc", "baseline", (repair, child), {"stages": seq})
        plan = plan_stages("设计", "修复并复测", "project", "doc", "baseline", (child, repair),
                           lambda _: {"stages": ["repair", "downstream"]})
        self.assertTrue(plan.dynamic)
        self.assertFalse(self.rows)
        app, task = self.branch(stage=plan.bind("repair"))
        view = app.run(task)
        self.assertEqual(view["reason"], "stage_checks_met")
        self.assertEqual(self.decisions, 1)
        blocked, other = self.branch(stage=plan.bind("downstream"))
        with self.assertRaises(PermissionError):
            blocked.run(other)
        self.assertEqual(len(self.rows), 2)
        choice = dict(wait_id=view["wait_id"], report_id=view["report_id"], accept=True, actor="fixture")
        app.confirm(view["run_id"], **choice)
        with self.assertRaises(ValueError):
            app.confirm(view["run_id"], **choice)
        parent = app.release(view["run_id"])
        changed = replace(plan, stages=(repair, replace(child, checks=("other",))))
        stale, t = self.branch(parent, stage=changed.bind("downstream"))
        with self.assertRaises(PermissionError):
            stale.run(t)
        next_app, next_task = self.branch(parent, stage=plan.bind("downstream"))
        self.assertEqual(next_app.run(next_task)["outcome"], "review")
        with self.assertRaises(Busy):
            next_app.create(next_task)
        self.assertEqual(len(self.rows), 4)

    def test_missing_mandatory_check_cannot_be_confirmed(self):
        stage = Stage("repair", "original", "last", ("protected",), ("first", "last"))
        plan = StagePlan("checks", "doc", "baseline", (stage,))
        app, task = self.branch(stage=plan.bind("repair"))
        view = app.run(task)
        with self.assertRaises(ValueError):
            app.confirm(view["run_id"], wait_id=view["wait_id"], report_id=view["report_id"],
                        accept=True, actor="fixture")
        self.assertEqual(app.query(view["run_id"])["outcome"], "review")

    def test_staged_revision_requires_fresh_report_before_reuse(self):
        repair = Stage("repair", "original", "last", ("passed",), ("first", "last"))
        plan = StagePlan("revise", "doc", "baseline", (repair, replace(repair, name="child", source="repair")))
        app, task = self.branch(stage=plan.bind("repair"))
        first = app.run(replace(task, budget=8))
        run = first["run_id"]
        old_report = app.report_path(run)
        old = dict(wait_id=first["wait_id"], report_id=first["report_id"], actor="fixture")
        revised = app.revise(run, **old, opinion="调整后重新提交")
        self.assertEqual(revised["outcome"], "review")
        self.assertNotEqual(old_report, app.report_path(run))
        self.assertTrue(old_report.is_file())
        self.assertIn("调整后重新提交", app.report_path(run).read_text(encoding="utf8"))
        with self.assertRaises(ValueError):
            app.confirm(run, **old, accept=True)
        with self.assertRaises(PermissionError):
            app.release(run)
        app.confirm(run, actor="fixture", wait_id=revised["wait_id"], report_id=revised["report_id"], accept=True)
        release = app.release(run)
        self.assertEqual(release.artifact, revised["observations"][-1]["result"]["artifact"])
        child, task = self.branch(release, stage=plan.bind("child"))
        self.assertEqual(child.run(task)["outcome"], "review")
