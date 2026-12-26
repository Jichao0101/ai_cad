"""Parent authority and branch independence. No desktop, files, or model required."""
from dataclasses import replace
from tempfile import TemporaryDirectory
from unittest import TestCase

from ai_cad.application.lineage import Design, PARENT
from ai_cad.bootstrap import assemble
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding


class ReleaseTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.rows = {}

    def branch(self, parent=None):
        def decide(request):
            if request["observations"]:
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
                            lambda cmd: self.rows[cmd["operation_id"]], planned_trial=True, parent_tool=prior)
                    for op, prior in (("first", ""), ("last", "first")))
        app = assemble(Binding(Tool("model.decide", "model", "controlled"), decide), *ops,
                       root=self.root, revision="test", trial_tools={"first", "last"}, upstream=parent)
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
