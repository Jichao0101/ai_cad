from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
import json
import stat

from ai_cad.backends.catia.session import verify_host
from ai_cad.backends.catia.inventory import open_readonly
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

    def test_close_only_owned_saved_copy(self):
        path = Path("owned.CATPart").resolve()
        closed = []
        doc = SimpleNamespace(FullName=str(path), ReadOnly=True, Saved=True, Close=lambda: closed.append(1))
        app = SimpleNamespace(Documents=SimpleNamespace(Count=0, Open=lambda _: doc))
        with open_readonly(app, path):
            pass
        doc.Saved = False
        with self.assertRaises(RuntimeError):
            with open_readonly(app, path):
                pass
        doc.FullName = str(path.with_name("other.CATPart"))
        with self.assertRaises(RuntimeError):
            with open_readonly(app, path):
                self.fail("Reached unexpected document")
        self.assertEqual(closed, [1])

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
                copy.with_suffix(".metadata.json").write_text(json.dumps(dict(observed, sha256="stale")))
                with self.assertRaises(ValueError):
                    review(target, include_metadata=True)
                report.write_text(json.dumps(dict(observed, status="opening")))
                with self.assertRaises(ValueError):
                    review(target)
                report.write_text(json.dumps(observed))
                original.write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    review(target)
            finally:
                copy.chmod(stat.S_IWRITE)
