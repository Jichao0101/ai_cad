import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from ai_cad.backends.knowledge.cases import enqueue
from tools.evaluation.frame_release import control_release
from tools.evaluation.frozen import checked_knowledge


class RetentionTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = dict(run="trial", report="report", input_version="version", release="pin",
                           project="test", partition="development", case="case", family="fixture",
                           origin="synthetic", evidence="trace")
        self.history = [
            {"tool": "cad.boundary", "args": {"edges": ["private"]},
             "result": {"status": "observed", "closure": "open_or_branched"}},
            {"tool": "cad.fill", "result": {"status": "check_failed", "reason": "seam_deviation",
             "readback": {"passed": False, "seam": {"limit_mm": .01, "max_deviation_mm": 5.}}}}]

    def test_queue_cannot_supply_rules_or_overwrite(self):
        release = control_release("a"*64, "b"*64)["knowledge"]
        lookup = checked_knowledge(release)
        args = {"topic": "boundary", "input_version": "v"}
        expected = lookup.implementation(args)
        key = enqueue(self.root, self.source, self.history)
        text = (self.root / "pending-cases" / (key + ".json")).read_text(encoding="utf8")
        self.assertNotIn("private", text)
        record = json.loads(text)
        self.assertEqual(record["actions"][1]["failure"], "seam_deviation")
        self.assertEqual(checked_knowledge(release).implementation(args), expected)
        with self.assertRaises(FileExistsError):
            enqueue(self.root, self.source, self.history)
        release["rules"].append(record)
        with self.assertRaises(ValueError):
            checked_knowledge(release)

    def test_holdout_or_inconsistent_result_never_written(self):
        with self.assertRaises(ValueError):
            enqueue(self.root, dict(self.source, partition="holdout"), self.history)
        self.history[-1]["result"]["readback"]["passed"] = True
        with self.assertRaises(ValueError):
            enqueue(self.root, self.source, self.history)
        self.assertFalse((self.root / "pending-cases").exists())
