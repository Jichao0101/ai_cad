"""Model transport tests never contact an external endpoint."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import Mock

from ai_cad.backends.model.chat import ModelFailure, local_chat, request_json
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.model import local_model
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from tools.evaluation.model_cases import run_case


@contextmanager
def loopback():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, self.headers.get("Authorization"), body))
            decision = ({"tool": "cad.distance", "args": {"first": "底面", "second": "上表面"}}
                        if len(requests) == 1 else {"finish": "最小距离 5 毫米"})
            data = {"choices": [{"message": {"content": json.dumps(decision)}}]}
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", requests
        finally:
            server.shutdown()
            thread.join()


class ModelTests(TestCase):
    def test_local_roundtrip_without_key(self):
        with loopback() as (url, calls), TemporaryDirectory() as root:
            decision = local_model("通用测试", url, "fixture")
            report = run_case(Path(root), "distance", decision)
            self.assertTrue(report["protocol_pass"])
            self.assertEqual(len(calls), 2)
            path, authorization, body = calls[-1]
            self.assertEqual(path, "/v1/chat/completions")
            self.assertIsNone(authorization)
            self.assertTrue(body["messages"][0]["content"].startswith("通用测试"))
            state = json.loads(body["messages"][1]["content"])
            self.assertEqual(state["observations"][0]["result"]["minimum_mm"], 5.)
            self.assertEqual(state["remaining"], 6)
            self.assertNotIn(root, str(state))
            self.assertNotEqual(decision.tool.version, local_model("changed", url, "fixture").tool.version)

    def test_read_only_model_refuses_trial_capabilities(self):
        decision = local_model("test", "http://127.0.0.1:1234/v1", "fixture")
        fake = Binding(Tool("modify", "cad", "test", writes=True), lambda _: {})
        with TemporaryDirectory() as root, self.assertRaises(PermissionError):
            assemble(decision, fake, root=root, trial_tools={"modify"}, revision="explicit")

    def test_only_local_endpoints(self):
        for url in ("https://example.com", "http://localhost.example.com", "file:///secret",
                    "http://user@127.0.0.1", "http://127.0.0.1/?param=1"):
            with self.assertRaises(ValueError):
                local_chat(url, "test")

    def test_response_guard_and_sanitization(self):
        for content in ('{"tool":"ok","tool":"other"}', '[1]', '{"n": NaN}', 'bad'):
            client = Mock()
            client.getresponse.return_value.status = 200
            client.getresponse.return_value.read.return_value = json.dumps(
                {"choices": [{"message": {"content": content}}]})
            with self.assertRaisesRegex(ModelFailure, "invalid_decision"):
                request_json(client, "/test", "model", [])
            client.close.assert_called_once()
        client = Mock()
        client.getresponse.return_value.status = 302
        with self.assertRaisesRegex(ModelFailure, "^model_http_302$"):
            request_json(client, "/test", "model", [])
        client.getresponse.return_value.read.assert_not_called()
