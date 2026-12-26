from dataclasses import replace
from tempfile import TemporaryDirectory
from unittest import TestCase

from ai_cad.backends.knowledge.rules import Rule, Scope
from ai_cad.bootstrap.knowledge import knowledge
from ai_cad.bootstrap import assemble
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding


SCOPE = Scope("steering", "armature", "2026-11-28")
C01 = Rule("C01", "stage_review", SCOPE, "clarification", "方向盘骨架与发泡待澄清事项 §1.1",
           "2026-11-28", "保留人工确认节点", "retain_review")
GENERAL = Rule("test-sor", "stage_review", SCOPE, "signed_sor", "Synthetic requirement §1",
               "test-v1", "Automatic progression", "auto")
EXAMPLE = replace(GENERAL, key="case", kind="example", source="Synthetic precedent")
TASK = Task("确认阶段要求", "part-v1", frozenset({"model.decide", "knowledge.lookup"}), 2)


def lookup(*rows, topic="stage_review"):
    return knowledge(SCOPE, rows).implementation({"topic": topic, "input_version": "part-v1"})


class RetrievalTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = directory.name
        self.prompts = []

    def model(self, payload):
        self.prompts.append(payload)
        if payload["observations"]:
            return {"finish": "review"}
        return {"tool": "knowledge.lookup", "args": {"topic": "stage_review"}}

    def app(self, *others):
        return assemble(Binding(Tool("model.decide", "model", "fixture"), self.model),
                        *others, root=self.root)

    def test_clarification_source_and_conflict_reach_decision_node(self):
        app = self.app(knowledge(SCOPE, (GENERAL, C01, EXAMPLE)))
        result = app.run(TASK)
        answer = self.prompts[1]["observations"][0]["result"]
        self.assertEqual(result["observations"][0]["result"], answer)
        self.assertEqual(answer["selected"], ["C01"])
        self.assertEqual(answer["conflicts"], ["test-sor"])
        self.assertEqual(answer["references"], ["case"])
        self.assertEqual(answer["sources"][0]["quote"], C01.quote)
        self.assertEqual(answer["edition"], app.describe(result["run_id"], "knowledge.lookup")["contract"]["version"])

    def test_wrong_scope_pending_and_templates_do_not_set_rules(self):
        for key in ("project", "stage", "revision"):
            foreign = replace(C01, scope=replace(SCOPE, **{key: "other"}))
            answer = lookup(foreign, EXAMPLE)
            self.assertEqual(answer["decision"], "missing")
            self.assertEqual(len(answer["sources"]), 1)
            self.assertEqual(lookup(foreign, GENERAL)["selected"], [GENERAL.key])
        for kind in ("part", "video", "pending"):
            self.assertIsNone(lookup(replace(EXAMPLE, kind=kind))["conclusion"])
        self.assertEqual(lookup(C01, topic="unknown")["sources"], [])
        denied = knowledge(SCOPE, (C01,)).implementation(
            {"topic": "stage_review", "input_version": "v", "project": "other"})
        self.assertEqual(denied["status"], "unavailable")

    def test_supersession_must_be_explicit(self):
        other = replace(C01, key="test2", version="later", conclusion="auto", quote="Test only")
        conflict = lookup(C01, other, GENERAL)
        self.assertEqual(conflict["decision"], "conflict")
        self.assertFalse(conflict["selected"])
        current = replace(other, replaces=(C01.key,))
        self.assertEqual(lookup(C01, current)["selected"], ["test2"])
        self.assertEqual(lookup(C01, current)["retired"], ["C01"])
        for invalid in ((current,), (C01, C01), (current, replace(C01, replaces=("test2",)))):
            with self.assertRaises(ValueError):
                knowledge(SCOPE, invalid)

    def test_policy_pins_knowledge_by_content(self):
        run = self.app(knowledge(SCOPE, (C01, GENERAL))).create(TASK)
        self.assertEqual(self.app(knowledge(SCOPE, (GENERAL, C01))).query(run)["outcome"], "created")
        with self.assertRaises(PermissionError):
            self.app(knowledge(SCOPE, (replace(C01, quote="changed"), GENERAL))).advance(run)

    def test_catalog_states_scope_and_live_recheck(self):
        status = ["standard_host_unavailable"]
        calls = []
        available = knowledge(SCOPE, (C01,))
        measure = Binding(Tool("cad.distance", "cad", "synthetic", inputs=("first", "second"),
                               outputs=("distance_mm",), checks=("mm",)),
                          lambda args: calls.append(args) or {"status": "observed"},
                          unavailable=lambda task: status[0], measured_at=("test-host-only",))
        unbound = Binding(Tool("cad.fill", "cad", "unimplemented", True), None)
        planning = Binding(Tool("model.decide", "model", "fixture"),
                           lambda p: ({"finish": "review"} if p["observations"] else
                                      {"tool": "cad.distance", "args": {}}))
        app = assemble(planning, available, measure, unbound, root=self.root)
        run = app.create(replace(TASK, permitted=TASK.permitted | {"cad.distance"}))
        self.assertTrue(app.describe(run, "knowledge.lookup")["available"])
        self.assertFalse(app.describe(run, "knowledge.lookup")["measured_at"])
        self.assertEqual(app.describe(run, "cad.fill")["reason"], "outside_task_scope")
        self.assertFalse(app.describe(run, "unknown")["registered"])
        item = app.describe(run, "cad.distance")
        self.assertTrue(item["registered"])
        self.assertEqual(item["reason"], "standard_host_unavailable")
        self.assertEqual(item["measured_at"], ["test-host-only"])
        status[0] = None
        self.assertTrue(app.describe(run, "cad.distance")["available"])
        status[0] = "host_changed"
        self.assertEqual(app.advance(run)["observations"][0]["result"]["reason"], "host_changed")
        self.assertFalse(calls)

    def test_no_authority_leak_in_model_catalog(self):
        hidden = Binding(Tool("private", "cad", "not granted"), None)
        app = self.app(knowledge(SCOPE, (C01,)), hidden)
        app.run(TASK)
        self.assertEqual([t["contract"]["name"] for t in self.prompts[0]["capabilities"]],
                         ["knowledge.lookup"])
