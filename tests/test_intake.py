from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
import json
import stat

from ai_cad.backends.catia.session import verify_host
from tools.evaluation.inventory import prepare
from tools.evaluation.verify import review


class IntakeTests(TestCase):
    def test_host(self):
        exe = Path("CNEXT.exe").resolve()
        app = SimpleNamespace(Caption="CATIA V5", FullName=str(exe))
        verify_host(7, exe, [(7, exe)], app)
        for processes in ([], [(8, exe)], [(7, exe), (9, exe)]):
            with self.assertRaises(RuntimeError):
                verify_host(7, exe, processes, app)
        app.Caption += " Student"
        with self.assertRaises(RuntimeError):
            verify_host(7, exe, [(7, exe)], app)

    def test_evidence(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "source"
            source.mkdir()
            original = source / "file.CATPart"
            original.write_bytes(b"fixture only")
            target = Path(folder) / "eval"
            prepare(source, target)
            copy = target / "case-01.CATPart"
            try:
                meta = json.loads((target / "manifest.json").read_text())[0]
                observed = dict(document=copy.name, status="observed", axes=[], groups=[],
                                sha256=meta["sha256"], original_unchanged=True,
                                copy_unchanged=True, read_only=True)
                report = copy.with_suffix(".json")
                report.write_text(json.dumps(observed))
                self.assertEqual(review(target)[0]["source"], "evaluation_only")
                report.write_text(json.dumps(dict(observed, status="opening")))
                with self.assertRaises(ValueError):
                    review(target)
                report.write_text(json.dumps(observed))
                original.write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    review(target)
            finally:
                copy.chmod(stat.S_IWRITE)
