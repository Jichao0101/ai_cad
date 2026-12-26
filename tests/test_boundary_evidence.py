"""Question, geometry and checks must refer to the current run."""
from dataclasses import replace
from tempfile import TemporaryDirectory
from unittest import TestCase

from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.knowledge import boundary_context
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding, Catalog
from tools.evaluation.compare_purposes import release, scenario


def surface(_):
    return {"status": "observed", "document": "sheet", "version": "v1", "roles": ["fold"],
            "bindings": [{"ref": "fold1"}], "frame": "part_absolute", "faces": [{"id": "support"}],
            "edges": [{"id": "edge1", "kind": "free", "faces": [], "middle_mm": [0., 10., 0.]}]}


class EvidenceTests(TestCase):
    def execute(self, stage="repair", planner=scenario, observe=surface, check=None, rules=None):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        bindings = (Binding(Tool("model.decide", "model", "test"), planner),
                    rules or release(stage), boundary_context(),
                    Binding(Tool("cad.topology", "cad", "test"), observe),
                    Binding(Tool("cad.distance", "cad", "test"), check))
        app = assemble(*bindings, root=root.name)
        return app.run(Task(stage, "v1", frozenset(b.tool.name for b in bindings), 4,
                            "test-host", "sheet"))

    def test_same_edge_two_questions_and_no_dispatch(self):
        def unexpected(_):
            self.fail("Visibility was mistaken for permission to execute")

        a, b = [self.execute(stage, check=unexpected)["observations"][-1]["result"]
                for stage in ("repair", "mirror")]
        for key in ("version", "document", "surface", "edge"):
            self.assertEqual(a[key], b[key])
        self.assertIn("support_face", a["missing"])
        self.assertIn("check:cad.continuity", a["missing"])
        self.assertNotIn("support_face", b["missing"])
        self.assertIn("mirror_plane", b["missing"])
        self.assertNotIn("check:cad.distance", b["missing"])
        self.assertEqual(b["knowledge"]["sources"][0]["key"], "T2")
        self.assertEqual(a["assessment"], "needs_evidence")

    def test_wrong_document_or_version_invalidates_binding(self):
        for key in ("version", "document"):
            view = self.execute(observe=lambda _: dict(surface(None), **{key: "other"}))
            self.assertEqual(view["observations"][-1]["result"]["missing"], ["current_surface"])

    def test_unknown_tool_not_equivalent_to_available_check(self):
        report = self.execute()["observations"][-1]["result"]
        reasons = {item["name"]: item["reason"] for item in report["checks"]}
        self.assertEqual(reasons["cad.distance"], "not_implemented")
        self.assertEqual(reasons["cad.continuity"], "no_visible_read_check")
        self.assertIn("check:cad.distance", report["missing"])

    def test_observations_cannot_be_forged_by_planner(self):
        def forged(_):
            return {"tool": "evidence.boundary", "args": {"topic": "boundary", "surface": "fold",
                    "edge": "edge1", "_context": {"observations": []}}}

        self.assertEqual(self.execute(planner=forged)["reason"], "invalid_evidence_context")
        context = boundary_context()
        with self.assertRaises(ValueError):
            Catalog((replace(context, tool=replace(context.tool, kind="operator")),))

    def test_missing_rule_preserves_geometry_and_reports_gap(self):
        from ai_cad.backends.knowledge.rules import Scope
        from ai_cad.bootstrap.knowledge import knowledge

        view = self.execute(rules=knowledge(Scope("test", "repair", "1"), ()))
        self.assertIn("applicable_rule", view["observations"][-1]["result"]["missing"])

    def test_unobserved_edge_is_rejected(self):
        def inject(payload):
            proposed = scenario(payload)
            if proposed.get("tool") == "evidence.boundary":
                proposed["args"]["edge"] = "other"
            return proposed

        view = self.execute(planner=inject)
        self.assertEqual(view["observations"][-1]["result"]["reason"], "unverified_free_edge")
