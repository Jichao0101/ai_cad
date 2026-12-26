from unittest import TestCase

from ai_cad.operators.geometry.inspection import disposition
from tools.evaluation.frame_release import control_release
from tools.evaluation.frozen import checked_knowledge
from tools.evaluation.regions import compare, evaluate


class RegionTests(TestCase):
    def setUp(self):
        self.base = {"input_version": "source", "case": "area"}
        self.geometry = {"status": "observed", "version": "source", "assessment": "candidate",
                         "loops": [{"edges": ["a", "b", "c"]}], "unresolved": []}
        self.case = dict(self.base, geometry=self.geometry, run="test", observation_complete=True)
        self.reference = dict(self.base, review_ref="fixture annotation", regions=[
            {"id": "area", "edges": ["b", "c", "a"], "label": "defect", "editable": True}])
        self.changes = dict(self.base, run="test", checked=["area"], changed=[], evidence="fixture inspection")

    def predict(self, intent, **kwargs):
        rules = control_release("a"*64, "b"*64)["knowledge"]
        rules["rules"][0].update(conclusion=intent, **kwargs)
        binding = checked_knowledge(rules)
        args = {"topic": "boundary", "input_version": "source"}
        history = [{"tool": "knowledge.lookup", "args": args, "result": binding.implementation(args)}]
        self.case["inspection"] = disposition(self.geometry, history, binding.tool.version)

    def score(self):
        return evaluate(self.case, self.reference, self.changes)

    def test_same_geometry_distinct_scope(self):
        for intent, label, expected, status in (
                ("continuous_skin_required", "defect", "hit", "passed"),
                ("preserve_openings", "intentional", "preserved", "passed"),
                ("inspect_before_repair", "insufficient", "review", "pending"),
                ("preserve_openings", "defect", "miss", "failed"),
                ("continuous_skin_required", "intentional", "false_positive", "failed"),
                ("continuous_skin_required", "healthy", "false_positive", "failed"),
                ("continuous_skin_required", "insufficient", "unsupported", "failed")):
            with self.subTest(intent=intent, label=label):
                self.predict(intent)
                self.reference["regions"][0]["label"] = label
                result = self.score()
                self.assertEqual(result["regions"][0]["detection"], expected)
                self.assertEqual(result["status"], status)

    def test_protected_healthy_area_and_outside_change_fail_whole_case(self):
        self.predict("continuous_skin_required")
        self.reference["regions"].append({"id": "kept", "label": "healthy", "edges": [], "editable": False})
        self.assertEqual(self.score()["status"], "pending")
        self.changes["checked"].append("kept")
        self.assertEqual(self.score()["status"], "passed")
        self.changes["changed"].append("kept")
        self.assertTrue(self.score()["regions"][1]["wrong_repair"])
        self.assertEqual(self.score()["status"], "failed")
        self.changes.update(checked=["kept", "area", "outside"], changed=["outside"])
        self.assertEqual(self.score()["outside"], ["outside"])
        self.assertEqual(self.score()["status"], "failed")

    def test_wrong_location_is_both_missed_and_unmatched(self):
        self.predict("continuous_skin_required")
        self.reference["regions"][0]["edges"] = ["d", "e", "f"]
        result = self.score()
        self.assertTrue(result["unmatched_alarm"])
        self.assertEqual(result["regions"][0]["detection"], "miss")

    def test_conditional_rule_and_damaged_geometry_require_review(self):
        self.predict("continuous_skin_required", requires=["clearance"])
        self.assertEqual(self.case["inspection"]["decision"], "review")
        self.geometry.update(assessment="no_proven_loop", loops=[])
        self.predict("continuous_skin_required")
        self.assertEqual(self.case["inspection"]["decision"], "review")
        self.reference["regions"][0].update(label="healthy", edges=[])
        self.assertEqual(self.score()["status"], "pending")

    def test_reject_incomplete_or_stale_evaluation(self):
        self.predict("continuous_skin_required")
        common = {"project": "one", "pin": "fixed"}
        summary = dict(common, partition="development", decision="control", cases=[self.case])
        refs, measured = dict(common, cases=[self.reference]), dict(common, cases=[self.changes])
        result = compare(summary, refs, measured)
        self.assertEqual(result["counts"]["hit"], 1)
        self.assertEqual(result["engineering_acceptance"], "not_evaluated")
        for override in ({"cases": []}, {"pin": "stale"}, {"cases": [dict(self.changes, run="old")]},
                         {"cases": [dict(self.changes, input_version="old")]}):
            with self.assertRaises(ValueError):
                compare(summary, refs, dict(measured, **override))
