"""A pending receipt permits only a verified readback. No modeling retry."""
from contextlib import nullcontext
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from ai_cad.backends.catia.workspace import Workspace, digest
from ai_cad.core.journal import fingerprint


class PendingReadbackTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        source = Mock(document="sheet", pid=1, roles=(), copy=root / "base.CATPart")
        source.copy.write_bytes(b"base")
        source.version = digest(source.copy)
        trials = root / "trials"
        trials.mkdir()
        self.workspace = Workspace(source, trials, ())
        self.command = dict(session="1", document="sheet", operation_id="run:2", tool="cad.fill",
                            args=dict(input_version=source.version))
        self.path, self.proof = self.workspace.paths(fingerprint(self.command))
        self.saved = self.path.with_suffix(".saved.json")
        self.path.write_bytes(b"created")
        self.path.chmod(stat.S_IREAD)
        self.record = dict(command=self.command, before_save={"a": 1}, version=digest(self.path),
                           parent_version=source.version)
        self.addCleanup(self.path.chmod, stat.S_IWRITE)

    def test_recover_once_using_only_inspection(self):
        self.saved.write_text(json.dumps(self.record), encoding="utf8")
        inspect = Mock(return_value={"passed": True})
        with patch("ai_cad.backends.catia.workspace.connect"), patch(
                "ai_cad.backends.catia.workspace.open_readonly", return_value=nullcontext("doc")) as opened:
            answer = self.workspace.reconcile(self.command, inspect=inspect)
            self.assertEqual(answer["status"], "trial_ready")
            self.assertEqual(self.workspace.reconcile(self.command, inspect=inspect), answer)
        opened.assert_called_once()
        inspect.assert_called_once_with("doc", self.command, {"a": 1})
        self.assertEqual(self.path.read_bytes(), b"created")

    def test_stale_or_partial_evidence_does_not_open_document(self):
        with patch("ai_cad.backends.catia.workspace.connect") as connect:
            for invalid in ("", "{", json.dumps(dict(self.record, version="changed")),
                            json.dumps(dict(self.record, parent_version="other")),
                            json.dumps(dict(self.record, command=dict(self.command, session="2")))):
                self.saved.write_text(invalid, encoding="utf8")
                self.assertEqual(self.workspace.reconcile(self.command, inspect=Mock())["status"], "unknown")
            self.saved.write_text(json.dumps(self.record), encoding="utf8")
            self.path.chmod(stat.S_IWRITE)
            self.assertEqual(self.workspace.reconcile(self.command, inspect=Mock())["status"], "unknown")
            connect.assert_not_called()
            self.assertFalse(self.proof.exists())

    def test_wrong_host_or_document_cannot_create_candidate(self):
        for arg in ({"session": "2"}, {"document": "other"}, {"args": {"input_version": "stale"}}):
            cmd = dict(self.command, **arg)
            with self.assertRaises(PermissionError):
                self.workspace.apply(cmd, build=Mock(), inspect=Mock())
            self.assertFalse(self.workspace.paths(fingerprint(cmd))[0].exists())
