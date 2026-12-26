"""Exercise the project entry and its data boundary without COM, a server or customer files."""
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from ai_cad.backends.catia.reader import Source
from ai_cad.backends.model.chat import model_context
from ai_cad.operators.geometry.openings import support_loops, observe_openings
from tools.evaluation.frame_release import control_release
from tools.evaluation.frozen import check_retrieval, checked_knowledge, load_dataset
from tools.evaluation.inventory import digest
from tools.evaluation.project import checked, freeze, run_project


def faces():
    points = [[0, 0, 0], [2, 0, 0], [2, 2, 0], [0, 2, 0]]
    rows = {}
    for i, (a, b) in enumerate(zip(points, points[1:] + points[:1])):
        role = ("west", "east", "south", "north")[i]
        edge = {"id": role, "start_mm": a, "end_mm": b, "kind": "free", "faces": [role],
                "length_mm": 2., "middle_mm": [(x+y)/2 for x, y in zip(a, b)]}
        outer = dict(edge, id=role+"-outer", start_mm=[-2, -2, i], end_mm=[-1, -1, i])
        rows[role] = {"edges": [outer, edge], "faces": [{"id": role}]}
    return rows


class OpeningTests(TestCase):
    def test_unique_loop_and_external_edges(self):
        result = support_loops(faces())
        self.assertEqual(result["assessment"], "candidate")
        loop, = result["loops"]
        self.assertEqual(loop["perimeter_mm"], 8.)
        self.assertEqual(set(loop["edges"]), set(faces()))
        self.assertNotIn("defect", result)

    def test_missing_damaged_or_nonfree_edge_never_completes_loop(self):
        for change in ({"faces": ["foreign"]}, {"kind": "shared"}, {"start_mm": [.001, 0, 0]}):
            data = faces()
            data["west"]["edges"][1].update(change)
            self.assertFalse(support_loops(data)["loops"])
        result = observe_openings({"input_version": "v", "_context": {"observations": [], "document": "sheet"}},
                                  roles=("west", "east"))
        self.assertEqual(result["missing"], ["east", "west"])

    def test_two_loops_preserve_ambiguity(self):
        data = faces()
        for name, row in list(faces().items()):
            edge = row["edges"][1]
            for key in ("start_mm", "middle_mm", "end_mm"):
                edge[key] = [x+10 for x in edge[key]]
            edge.update(id="second"+name, faces=["second"+name])
            data["second"+name] = {"faces": [{"id": "second"+name}], "edges": [edge]}
        self.assertEqual(support_loops(data)["assessment"], "ambiguous")


class CampaignTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for name in ("inputs", "answers"):
            (self.root / name).mkdir()
        self.input = self.root / "inputs/input.CATPart"
        self.answer = self.root / "answers/reference.CATPart"
        self.input.write_bytes(b"released")
        self.answer.write_bytes(b"hidden answer")
        self.input.chmod(stat.S_IREAD)
        self.addCleanup(self.input.chmod, stat.S_IWRITE)
        self.spec = control_release(digest(self.input), digest(self.answer))
        self.spec["roles"]["frame"].pop()
        self.save()
        fake = patch("tools.evaluation.project.code_identity", return_value={"code": "test"})
        self.build = fake.start()
        self.addCleanup(fake.stop)

    def save(self):
        (self.root / "release.json").write_text(json.dumps(self.spec), encoding="utf8")

    def test_run_and_reconstruct_lookups_without_reference_access(self):
        pin = freeze(self.root)
        self.assertEqual(len(pin), 64)
        seen, messages = [], []
        from tools.evaluation.project import control

        def traced(data):
            messages.append(json.dumps(data))
            return control(data)

        def observe(source, operation, args):
            seen.append(source.copy)
            role = args["surface"]
            return dict(faces()[role], status="observed", document=source.document, version=source.version,
                        roles=[role], frame="part_absolute")

        with patch.object(Source, "unavailable", return_value=None), patch.object(Source, "read", observe), patch(
                "tools.evaluation.project.control", traced):
            summary = run_project(self.root, pin, "controlled-frame", 1, self.root / "CNEXT.exe")
        case, = summary["cases"]
        self.assertEqual(seen, [self.input]*4)
        self.assertEqual(case["retrieval"][0]["records"], ["inspect"])
        self.assertEqual(case["geometry"]["assessment"], "candidate")
        self.assertTrue(summary["observation_complete"])
        self.assertEqual(summary["engineering_acceptance"], "not_evaluated")
        self.assertTrue(messages)
        for forbidden in (digest(self.answer), digest(self.input), "hidden answer", "controlled-frame",
                          "generated-frame", "input.CATPart", "reference.CATPart", str(self.root)):
            self.assertNotIn(forbidden, "".join(messages))

    def test_aliases_do_not_modify_local_evidence_or_geometry_ids(self):
        data = {"input_version": "a"*64, "observations": [{"result": {
            "artifact": "candidate-id", "version": "b"*64, "parent_version": "a"*64, "edge": "c"*64}}]}
        projected = model_context(data)
        self.assertEqual(projected["input_version"], "input")
        self.assertEqual(projected["observations"][0]["result"]["version"], "candidate-1")
        self.assertEqual(projected["observations"][0]["result"]["edge"], "c"*64)
        self.assertEqual(data["input_version"], "a"*64)

    def test_detects_drift_and_unpinned_run(self):
        pin = freeze(self.root)
        with self.assertRaises(ValueError):
            checked(self.root, "not-the-pin")
        self.build.return_value = {"code": "changed"}
        with self.assertRaises(ValueError):
            checked(self.root, pin)
        self.build.return_value = {"code": "test"}
        self.spec["knowledge"]["rules"][0]["quote"] = "changed"
        self.save()
        with self.assertRaises(ValueError):
            checked(self.root, pin)
        with self.assertRaises(FileExistsError):
            freeze(self.root)

    def test_reject_missing_or_unsafe_release(self):
        self.spec["knowledge"]["rules"][0]["kind"] = "example"
        self.save()
        with self.assertRaises(ValueError):
            freeze(self.root)
        self.spec["knowledge"]["rules"][0]["kind"] = "clarification"
        self.save()
        self.input.chmod(stat.S_IWRITE)
        with self.assertRaises(ValueError):
            load_dataset(self.root)
        self.input.chmod(stat.S_IREAD)
        self.answer.write_bytes(b"replaced")
        with self.assertRaises(ValueError):
            load_dataset(self.root)

    def add_holdout(self):
        other = self.root / "inputs/other.CATPart"
        other.write_bytes(b"another input")
        other.chmod(stat.S_IREAD)
        self.addCleanup(other.chmod, stat.S_IWRITE)
        reference = self.root / "answers/other.CATPart"
        reference.write_bytes(b"other origin")
        self.spec["cases"].append(dict(self.spec["cases"][0], case_id="second", project="other",
                                       family="another", partition="holdout", original_hash=digest(reference)))
        self.spec["releases"].append(dict(self.spec["releases"][0], case_id="second",
                                         input_hash=digest(other), relative_file=other.name))
        self.spec["roles"]["second"] = self.spec["roles"]["frame"]
        self.save()

    def test_only_one_unseal_after_development_with_matching_pin(self):
        self.spec["model"] = {"mode": "local", "url": "http://127.0.0.1:1/v1",
                              "model": "test", "revision": "mocked"}
        self.add_holdout()
        pin = freeze(self.root)
        host = (1, self.root / "CNEXT.exe")

        def simulate(folder, source, *args):
            return {"run": "test", "input_version": source.version, "observation_complete": True}

        with patch("tools.evaluation.project.run_case", side_effect=simulate) as mocked:
            with self.assertRaisesRegex(PermissionError, "development"):
                run_project(self.root, pin, "other", *host, unseal=True)
            mocked.assert_not_called()
            run_project(self.root, pin, "controlled-frame", *host)
            result = run_project(self.root, pin, "other", *host, unseal=True)
            self.assertEqual(result["partition"], "holdout")
            with self.assertRaises(FileExistsError):
                run_project(self.root, pin, "other", *host, unseal=True)
            self.assertEqual(mocked.call_count, 2)

    def test_no_holdout_with_control(self):
        self.add_holdout()
        pin = freeze(self.root)
        for unseal in (False, True):
            with self.assertRaises(PermissionError):
                run_project(self.root, pin, "other", 1, self.root / "CNEXT.exe", unseal=unseal)
        self.assertFalse(list(self.root.glob("opened-*.json")))

    def test_retrieval_audit_rejects_added_answer(self):
        rules = checked_knowledge(self.spec["knowledge"])
        args = {"topic": "boundary"}
        result = rules.implementation(dict(args, input_version="v"))
        result["sources"].append({"key": "holdout"})
        with self.assertRaises(ValueError):
            check_retrieval(rules, [{"tool": "knowledge.lookup", "args": args, "result": result}], "v")
