import ast
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory

from ai_cad.bootstrap import assemble
from ai_cad.contracts import Task, Tool
from ai_cad.core.executor import Binding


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
