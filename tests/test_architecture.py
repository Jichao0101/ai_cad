import ast
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory

from ai_cad.bootstrap import assemble
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding, Catalog


def fixture(root, action, writes=False, status="observed"):
    events = []

    def model(p):
        events.append("decision")
        return {"finish": "review"} if p["observations"] else action

    def read(p):
        events.append("effect")
        return {"status": status}

    service = assemble(Binding(Tool("model.decide", "model", "fixture"), model),
                       Binding(Tool("cad.read", "cad", "fixture", writes), read), root=root)
    return service, events


class ArchitectureTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = directory.name

    def task(self, budget=2):
        return Task("test", "v1", frozenset({"model.decide", "cad.read"}), budget)

    def test_proposal_round_trip(self):
        app, events = fixture(self.root, {"tool": "cad.read", "args": {}})
        out = app.run(self.task())
        self.assertEqual(events, ["decision", "effect", "decision"])
        self.assertEqual(out["outcome"], "review")

    def test_stop_unknown_or_spent(self):
        for status, reason in [("unknown", "unverified_effect"), ("observed", "budget")]:
            app, events = fixture(self.root, {"tool": "cad.read", "args": {}}, status=status)
            self.assertEqual(app.run(self.task(1))["reason"], reason)
            self.assertEqual(events, ["decision", "effect"])

    def test_no_write_or_rebinding(self):
        for write, args in [(True, {}), (False, {"input_version": "stale"})]:
            app, events = fixture(self.root, {"tool": "cad.read", "args": args}, writes=write)
            if write:
                with self.assertRaises(PermissionError):
                    app.run(self.task())
            else:
                self.assertEqual(app.run(self.task())["reason"], "invalid_proposal")
            self.assertNotIn("effect", events)

    def test_model_view_matches_controller_and_hides_internal_nodes(self):
        observed = []
        def propose(request):
            observed.extend(request["capabilities"])
            return {"tool": "review", "args": {}}

        read = Binding(Tool("cad.read", "cad", "read", inputs=("surface",)), lambda _: {})
        inspect = Binding(Tool("cad.inspect", "cad", "inspection", kind="composite"), lambda _: {})
        rim = Binding(Tool("rim.build", "cad", "pending graph", kind="workflow"), None)
        model = Binding(Tool("model.decide", "model", "fixture"), propose)
        scope = frozenset({"model.decide", "cad.read", "cad.inspect", "rim.build"})
        app = assemble(read, inspect, rim, model, root=self.root)
        run = app.create(Task("inspect", "v1", scope, 2))
        self.assertEqual(app.advance(run)["outcome"], "rejected")
        self.assertEqual(observed, [app.describe(run, name) for name in ("cad.inspect", "cad.read", "rim.build")])
        self.assertEqual([item["contract"]["kind"] for item in observed], ["composite", "operator", "workflow"])
        self.assertFalse(observed[-1]["available"])
        self.assertEqual(observed[-1]["reason"], "workflow_not_bound")

    def test_static_bindings_cannot_register_internal_nodes_or_inline_a_workflow(self):
        op = Binding(Tool("cad.op", "cad", "op"), lambda _: {})
        for invalid in (Tool("review", "cad", "review"), Tool("model.write", "cad", "hidden"),
                        Tool("rim", "cad", "rim", kind="workflow"),
                        Tool("patch", "cad", "multi-write", writes=True, kind="composite")):
            with self.assertRaises(ValueError):
                Catalog((Binding(invalid, lambda _: {}),))
        with self.assertRaises(ValueError):
            Catalog((op, op))
        with self.assertRaises(TypeError):
            Catalog((op,)).entries["other"] = op

    def test_boundaries(self):
        root = Path(__file__).resolve().parents[1]
        for file in list((root / "src").rglob("*.py")) + list((root / "clients").rglob("*.py")):
            source = file.read_text(encoding="utf8")
            self.assertNotIn("sys.path", source)
            self.assertNotIn("D:/ai_cad/", source.replace(chr(92), "/"))
            for node in ast.walk(ast.parse(source)):
                if not isinstance(node, (ast.Import, ast.ImportFrom)):
                    continue
                names = [node.module or ""] if isinstance(node, ast.ImportFrom) else [x.name for x in node.names]
                for name in names:
                    self.assertFalse(name.startswith(("ai_cad.steering_wheel", "ai_cad.server",
                                                      "legacy_runtime")), file)
                    if "catia" not in file.parts:
                        self.assertFalse(name.startswith(("win32com", "pythoncom")), file)
                    if "runtime" not in file.parts:
                        self.assertFalse(name.startswith("langgraph"), file)
                    if "nodes" in file.parts or "operators" in file.parts:
                        self.assertFalse(name.startswith(("ai_cad.backends", "ai_cad.bootstrap",
                                                          "ai_cad.core.executor", "ai_cad.runtime")), file)
                    if "backends" in file.parts:
                        self.assertFalse(name.startswith(("ai_cad.core.catalog", "ai_cad.runtime",
                                                          "ai_cad.agent", "ai_cad.workflow")), file)
                    if "contracts" in file.parts:
                        self.assertFalse(name.startswith("ai_cad.") and not name.startswith("ai_cad.contracts"), file)
