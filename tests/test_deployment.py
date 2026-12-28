"""Lifecycle invariants independent of local CAD and model installations."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, call, patch

from ai_cad.deployment.catia import installation
from ai_cad.deployment.catia.configuration import prepare
from clients.assistant import Client


class DeliveryTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_protect_local_and_foreign_files(self):
        for name in (".env.local", "data/ENV.local", "../file", str(self.root / "out")):
            with self.subTest(name=name), self.assertRaises(ValueError):
                installation._owned(self.root, name)

    def test_offline_model_needs_no_key_and_rejects_remote(self):
        settings = dict(mode="local", model="test", endpoint="https://example.org/v1",
                        catia=str(self.root))
        self.assertEqual(installation.model_key(self.root, settings), "")
        exe = self.root / "code/bin/CATSTART.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        with self.assertRaisesRegex(ValueError, "回环"):
            prepare(self.root, self.root/"session", settings, "")

    def test_failed_upgrade_restores_installation(self):
        old, new, data = (self.root/n for n in ("installed", "new", "profile"))
        for p in (old,new,data):
            p.mkdir()
        reg = data / "installation.json"
        reg.write_bytes(b"record")
        (old/"program").write_bytes(b"first")
        (new/"program").write_bytes(b"second")
        previous = dict(plugin_configured=False, files={"program":sha256(b"first").hexdigest()})
        files = {"program":sha256(b"second").hexdigest()}
        with self.assertRaisesRegex(RuntimeError,"incomplete"):
            with installation._replace_files(new, old, data, files, previous):
                self.assertEqual((old/"program").read_bytes(), b"second")
                reg.write_bytes(b"changed")
                raise RuntimeError("incomplete")
        self.assertEqual(reg.read_bytes(), b"record")
        self.assertEqual((old/"program").read_bytes(), b"first")

    @patch("clients.assistant.time.sleep")
    def test_slow_host_only_retries_read(self, sleep):
        client = object.__new__(Client)
        client.call = Mock(side_effect=[TimeoutError(), {"status":"review"}])
        out = client.wait({"status":"running","task":"id"}, Mock())
        self.assertEqual(out["status"],"review")
        self.assertEqual(client.call.call_args_list, [call("query", task="id")]*2)
