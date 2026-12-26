from unittest import TestCase

from ai_cad.operators.geometry.inspection import scoped_inspections
from tools.evaluation.regions import evaluate


class ZoneTests(TestCase):
    def setUp(self):
        self.loops = [{"supports": [p+"1", p+"2"], "edges": [p+s for s in "abcd"]} for p in "ABC"]
        self.zones = {"boundary."+p: row["supports"] for p, row in zip("ABC", self.loops)}
        self.geometry = dict(status="observed", assessment="ambiguous", version="v",
                             loops=self.loops, unresolved=[])
        self.history = [{"tool": "knowledge.lookup", "args": {"topic": "boundary."+p},
                         "result": {"edition": "version", "decision": "resolved", "selected": [p],
                                    "sources": [{"key": p, "requires": [], "checks": []}],
                                    "conclusion": value}}
                        for p, value in zip("AB", ["continuous_skin_required", "preserve_openings"])]

    def inspect(self):
        return scoped_inspections(self.geometry, self.history, "version", self.zones)

    def test_missing_rule_does_not_use_another_zones_rule(self):
        rows = self.inspect()
        self.assertEqual([r["decision"] for r in rows], ["defect", "preserve", "review"])
        self.assertEqual(rows[-1]["edges"], self.loops[-1]["edges"])
        self.geometry["loops"].reverse()
        self.assertEqual(self.inspect(), rows[::-1])

    def test_ambiguous_scope_and_crossing_require_review(self):
        self.zones["other"] = ["A1", "A2"]
        self.loops[1]["supports"] = ["A1", "B2"]
        self.assertTrue(all(row["decision"] == "review" for row in self.inspect()))

    def test_independent_measurements_and_missing_answer(self):
        base = {"case": "fixture", "input_version": "v"}
        case = dict(base, run="r", observation_complete=True, geometry=self.geometry, inspections=self.inspect())
        regions = [{"id": p, "edges": loop["edges"], "label": label, "editable": p == "A"}
                   for p, loop, label in zip("ABC", self.loops, ["defect", "intentional", "insufficient"])]
        ref = dict(base, review_ref="fixture", regions=regions)
        audit = dict(base, run="r", checked=list("ABC"), changed=["A"], evidence="simulated")
        row = evaluate(case, ref, audit)
        self.assertEqual(row["status"], "pending")
        self.assertEqual([r["detection"] for r in row["regions"]], ["hit", "preserved", "review"])
        audit["changed"].append("B")
        self.assertEqual(evaluate(case, ref, audit)["status"], "failed")
        case["inspections"].pop()
        with self.assertRaises(ValueError):
            evaluate(case, ref, audit)
