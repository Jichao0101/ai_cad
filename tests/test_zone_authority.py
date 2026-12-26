from types import SimpleNamespace
from unittest import TestCase

from ai_cad.bootstrap.construction import _validate
from ai_cad.operators.geometry.zone import ZoneRule


class ZoneAuthorityTests(TestCase):
    def setUp(self):
        self.permit = ZoneRule("A", "test", .01, "current", (("A", ("x", "y")), ("B", ("z", "w"))))
        self.rule = {"edition": "current", "decision": "resolved", "selected": ["one"],
                     "sources": [{"key": "one", "requires": [], "checks": []}],
                     "conclusion": "continuous_skin_required"}
        self.geometry = {"status": "observed", "version": "v", "frame": "part_absolute", "document": "d",
                         "loops": [{"edges": ["1","2","3"], "supports": ["x", "y"]}], "unresolved": []}
        self.history = [{"tool": "knowledge.lookup", "args": {"topic": "A"}, "result": self.rule},
                        {"tool": "evidence.openings", "result": self.geometry}]

    def test_one_authorized_gap_and_no_stale_observations(self):
        self.assertEqual(self.permit.select(self.history, "v", "d"), ["1","2","3"])
        for version, document in (("v", "other"), ("old", "d")):
            with self.assertRaises(ValueError):
                self.permit.select(self.history, version, document)
        with self.assertRaises(ValueError):
            self.permit.select(self.history + [{"tool": "cad.topology"}], "v", "d")

    def test_no_fallback_to_another_region(self):
        for conclusion in ("preserve_openings", "inspect_before_repair"):
            self.rule["conclusion"] = conclusion
            with self.assertRaises(ValueError):
                self.permit.select(self.history, "v", "d")
        self.rule["conclusion"] = "continuous_skin_required"
        self.geometry["loops"].append({"edges": ["4","5","6"], "supports": ["x","y"]})
        with self.assertRaises(ValueError):
            self.permit.select(self.history, "v", "d")

    def test_closed_wrong_edges_still_denied(self):
        other = ["7","8","9"]
        self.history.append({"tool": "cad.boundary", "result": dict(status="observed", document="d", region="A",
                             version="v", closure="closed", ordered=other)})
        with self.assertRaisesRegex(ValueError, "Wrong regional"):
            _validate(SimpleNamespace(document="d", input_version="v"),
                      dict(surface="A", input_version="v", edges=other), self.history,
                      workspace=SimpleNamespace(seam=self.permit), operation="cad.fill", allowed=("A",))
