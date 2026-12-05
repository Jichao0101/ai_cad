import ast
import copy
import json
import hashlib
import unittest
from pathlib import Path
from ai_cad import capability_catalog


class CapabilityCatalogTests(unittest.TestCase):
    def setUp(self):
        self.catalog = capability_catalog.load()
        self.root = Path(__file__).resolve().parents[1]

    def test_complete_source_mapping_and_nested_geometry(self):
        summary = capability_catalog.summary(self.catalog)
        self.assertEqual(summary["original_step_count"], 148)
        nested = {item["capability"] for item in self.catalog["requirements"] if not item["id"].isdigit()}
        self.assertEqual(nested, {"tangent_spline", "sketch_offset_curve"})
        self.assertEqual(summary["acceptance"]["engineering_check"], {"pending": 152})

    def test_missing_duplicate_and_mislinked_requirements_rejected(self):
        missing = copy.deepcopy(self.catalog)
        missing["requirements"].pop(0)
        with self.assertRaisesRegex(ValueError, "0001-0148"):
            capability_catalog.validate(missing)
        duplicate = copy.deepcopy(self.catalog)
        duplicate["requirements"].append(duplicate["requirements"][0])
        with self.assertRaisesRegex(ValueError, "Duplicate requirement"):
            capability_catalog.validate(duplicate)
        mislinked = copy.deepcopy(self.catalog)
        mislinked["capabilities"][0]["requirement_ids"].append("0148")
        with self.assertRaisesRegex(ValueError, "links disagree"):
            capability_catalog.validate(mislinked)

    def test_unscoped_acceptance_cannot_be_marked_passed(self):
        altered = copy.deepcopy(self.catalog)
        altered["requirements"][0]["acceptance"]["creation"] = {"status": "verified", "evidence": []}
        with self.assertRaisesRegex(ValueError, "scoped evidence"):
            capability_catalog.validate(altered)

    def test_references_resolve_to_real_functions_tests_and_evidence(self):
        for op in self.catalog["capabilities"]:
            for ref in op["implementation_refs"]:
                path = self.root / ref["path"]
                tree = ast.parse(path.read_text(encoding="utf-8-sig"))
                functions = {node.name for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
                self.assertIn(ref["symbol"], functions, ref)
            for test in op["tests"]:
                self.assertTrue((self.root / test["path"]).is_file(), test)
        for relative in ["migration/service-acceptance.json", "migration/armature-chain-acceptance.json"]:
            index = json.loads((self.root / relative).read_text(encoding="utf-8"))
            # 运行大文件不要求随源码发布；本机存在时必须验证索引指纹。
            evidence = self.root / index["evidence"]
            if evidence.exists():
                self.assertEqual(hashlib.sha256(evidence.read_bytes()).hexdigest(), index["sha256"])
        for requirement in self.catalog["requirements"]:
            for result in requirement["acceptance"].values():
                for relative in result["evidence"]:
                    self.assertTrue((self.root / relative).is_file())


if __name__ == "__main__":
    unittest.main()
