"""Same prompt and model substitute. Only the evidence changes across cases."""
import json
from uuid import uuid4
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from ai_cad.bootstrap.model import decision_binding
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding, Catalog
from tools.evaluation.feedback import CASES, GOAL, evaluate, run_suite


SKILL = (Path(__file__).resolve().parents[1] / "skills/cad_design/SKILL.md").read_text(encoding="utf8")


def plan(messages):
    payload = json.loads(messages[-1]["content"])
    history = payload["observations"]
    if not history:
        return {"plan": [
            {"id": "rule", "tool": "knowledge.lookup", "args": {"topic": "boundary"}, "expect": "sources"},
            {"id": "shape", "tool": "cad.topology", "args": {"surface": "输入曲面"}, "expect": "edges"}]}
    if history[-1]["result"].get("decision") == "conflict":
        return {"clarify": "请确认此处是功能开口还是允许修补的缺面？"}
    if history[-1]["tool"] == "cad.distance":
        return {"finish": "允许研究修补，支撑面距基准面 5 mm。"}
    edge = history[1]["result"]["edges"][0]["id"]
    if "feedback" in history[-1]:
        return {"plan": [
            {"id": "owner", "tool": "cad.adjacency", "args": {"edge": edge}, "expect": "support"},
            {"id": "gap", "tool": "cad.distance", "expect": "minimum_mm",
             "args": {"first": {"from": "owner", "field": "support"}, "second": "基准面"}}]}
    return {"plan": [
        {"id": "collect", "tool": "evidence.boundary", "expect": "edge",
         "args": {"surface": "输入曲面", "topic": "boundary", "edge": edge}},
        {"id": "gap", "tool": "cad.distance", "expect": "minimum_mm",
         "args": {"first": "支撑面", "second": "基准面"}}]}


class FeedbackTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        self.messages = []

    def run_case(self, case, decide=plan):
        def invoke(messages):
            self.messages.append(messages)
            return decide(messages)
        return evaluate(self.root, decision_binding(SKILL, "fixture", "test", invoke), case)

    def test_same_prompt_different_evidence(self):
        known, missing, conflict = [self.run_case(case) for case in CASES]
        self.assertEqual(len({p[0]["content"] for p in self.messages}), 1)
        payloads = [json.loads(p[1]["content"]) for p in self.messages]
        self.assertTrue(all(p["goal"] == GOAL for p in payloads))
        self.assertTrue(all(r["protocol_pass"] for r in (known, missing, conflict)))
        self.assertEqual(known["actions"], ["knowledge.lookup", "cad.topology", "evidence.boundary", "cad.distance"])
        self.assertEqual(known["remaining"], 6)
        self.assertEqual(known["revisions"], [])
        self.assertEqual(missing["actions"], known["actions"][:-1] + ["cad.adjacency", "cad.distance"])
        self.assertEqual(missing["remaining"], 5)
        row = missing["observations"][2]
        self.assertEqual(row["feedback"]["at"], "collect")
        self.assertEqual(row["result"]["missing"], ["support_face"])
        self.assertTrue(any(p["observations"] and p["observations"][-1] == row for p in payloads))
        revision, = missing["revisions"]
        self.assertEqual(revision["skipped"][0]["args"]["first"], "支撑面")
        self.assertEqual(revision["next_request"][1]["args"]["first"], {"from": "owner", "field": "support"})
        self.assertEqual(conflict["outcome"], "stopped")
        self.assertIn("功能开口", conflict["question"])
        self.assertEqual(conflict["actions"], ["knowledge.lookup"])
        self.assertEqual(conflict["remaining"], 9)
        self.assertEqual(conflict["observations"][0]["feedback"]["skipped"][0]["id"], "shape")

    def test_wrong_answer_and_guessing_do_not_count(self):
        def guess(messages):
            if len(json.loads(messages[1]["content"])["observations"]) == 2:
                return {"tool": "cad.distance", "args": {"first": "支撑面", "second": "基准面"}}
            return plan(messages)
        self.assertFalse(self.run_case("known", lambda _: {"finish": "5 mm"})["protocol_pass"])
        self.assertFalse(self.run_case("conflict", lambda _: {"clarify": "哪种用途？"})["protocol_pass"])
        result = self.run_case("missing", guess)
        self.assertEqual(result["outcome"], "rejected")
        self.assertFalse(result["protocol_pass"])
        self.assertEqual(result["actions"], ["knowledge.lookup", "cad.topology"])

    def test_policy_must_use_a_declared_output(self):
        with self.assertRaises(ValueError):
            Catalog((Binding(Tool("cad.test", "cad", "fixture", outputs=("value",),
                                  proceed_when=("hidden", "ok")), lambda _: {}),))


if __name__ == "__main__":
    model = decision_binding(SKILL, "fixture", "test", plan)
    root = Path("runs/model-evaluation") / ("fixture-" + uuid4().hex)
    summary = run_suite(root, model, SKILL, "fixture", provider="scripted-test-double")
    if not (summary["protocol_pass"] and summary["revision_recorded"]):
        raise SystemExit(1)
    from hashlib import sha256
    print("feedback.json", sha256((root / "feedback.json").read_bytes()).hexdigest())
