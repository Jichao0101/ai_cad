"""回环HTTP入口；任务由Application接纳，HTTP线程不调用CATIA。"""
import argparse
import sys
from . import resources
import hmac
import hashlib
import json
import secrets
import os
import threading
from functools import partial
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .application import Application, BusyError, StaleRevision, save
from . import capability_catalog, model_adapter
from .steering_wheel import runtime


def create_server(application, token, port=0):
    if not isinstance(token, str) or len(token) < 32:
        raise ValueError("Local credential must contain at least 32 characters")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # 请求可能含设计参数，不写入默认HTTP访问日志。

        def answer(self, code, value):
            payload = json.dumps(value, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def authorized(self):
            value = self.headers.get("Authorization", "")
            return hmac.compare_digest(value.encode(), ("Bearer " + token).encode())

        def dispatch(self):
            if not self.authorized():
                self.answer(401, {"error": "Local credential required"})
                return
            try:
                pieces = self.path.strip("/").split("/")
                if self.command == "GET":
                    if pieces == ["capabilities"]:
                        result = application.capabilities()
                    elif pieces == ["operations"]:
                        catalog = capability_catalog.load()
                        result = {"summary": capability_catalog.summary(catalog), "capabilities": catalog["capabilities"]}
                    elif len(pieces) == 3 and pieces[0] == 'tasks' and pieces[2] == 'review':
                        result = application.review(pieces[1])
                    elif len(pieces) == 2 and pieces[0] == "tasks":
                        result = application.inspect(pieces[1])
                    elif len(pieces) == 2 and pieces[0] == "model-context":
                        result = application.model_context(pieces[1])
                    elif len(pieces) == 2 and pieces[0] == "receipts":
                        result = application.receipt(pieces[1])
                    elif len(pieces) == 2 and pieces[0] == "reports":
                        result = application.reports(pieces[1])
                    elif len(pieces) == 2 and pieces[0] == 'proposals':
                        result = application.proposals.inspect(pieces[1])
                    else:
                        self.answer(404, {"error": "Unknown route"})
                        return
                    self.answer(200, result)
                elif self.command == "POST" and pieces in (["commands"], ['explanations'], ['proposals'], ['proposal-reviews'], ['shutdown'], ['input-selection'], ['input-catalog']):
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= 1048576:
                        raise ValueError("Invalid request length")
                    request = json.loads(self.rfile.read(length))
                    if not isinstance(request, dict):
                        raise ValueError("Request must be an object")
                    if pieces == ['shutdown']:
                        if request: raise ValueError('Shutdown does not accept task or cancellation arguments')
                        result = application.request_shutdown()
                        self.answer(202, result)
                        threading.Thread(target=self.server.shutdown, daemon=True).start()
                        return
                    action = {'commands': application.submit, 'explanations': application.explain, 'proposals': application.proposals.create,
                              'proposal-reviews': application.proposals.review, 'input-selection': application.select_inputs, 'input-catalog': application.input_catalog}[pieces[0]]
                    self.answer(202, action(request))
                else:
                    self.answer(404, {"error": "Unknown route"})
            except StaleRevision as error:
                self.answer(409, {'error': str(error), 'code': 'stale_revision'})
            except BusyError as error:
                self.answer(409, {"error": str(error)})
            except FileNotFoundError:
                self.answer(404, {"error": "Task or receipt not found"})
            except (ValueError, KeyError, TypeError) as error:
                self.answer(400, {"error": str(error)})
            except Exception:
                self.answer(500, {"error": "Service error; inspect local state"})

        do_GET = dispatch
        do_POST = dispatch

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


@contextmanager
def _service_instance():
    """同一Windows会话只允许一个服务入口，跨工作目录和安装副本互斥。"""
    import win32api
    import win32event
    import winerror
    handle = win32event.CreateMutex(None, True, r"Local\AI_CAD_LocalService")
    owned = win32api.GetLastError() != winerror.ERROR_ALREADY_EXISTS
    try:
        if not owned:
            raise BusyError("AI CAD local service is already running in this Windows session")
        yield
    finally:
        if owned:
            win32event.ReleaseMutex(handle)
        handle.Close()


def load_workflows(config_path):
    """部署配置只映射登记输入的位置；对象身份、指纹和检查规则仍由流程定义。"""
    config_path = Path(config_path).resolve(strict=True)
    config = runtime.read(config_path)
    if set(config) - {'workflows', 'input_paths'}:
        raise ValueError('Unknown deployment configuration fields')
    if getattr(sys, 'frozen', False):
        if set(config) != {'input_paths'}:
            raise ValueError('Frozen deployment accepts input path mappings only')
        workflows = json.loads(resources.embedded('workflows'))
    else:
        workflows = {name: runtime.read((config_path.parent / path).resolve())
                     for name, path in config['workflows'].items()}
    mappings = config.get('input_paths', {})
    if not isinstance(mappings, dict) or set(mappings) - set(workflows):
        raise ValueError('Input paths must refer to registered workflows')
    for name, inputs in mappings.items():
        external = workflows[name].get('external_objects', {})
        if not isinstance(inputs, dict) or set(inputs) - set(external):
            raise ValueError('Input paths must refer to registered external objects')
        for identity, path in inputs.items():
            if not isinstance(path, str) or not path.strip():
                raise ValueError('Input path must be a nonempty string')
            external[identity]['path'] = str((config_path.parent / path).resolve())
    return workflows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--task-root", type=Path, help="Persistent receipts for this installation")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument('--model-config', type=Path, help='Optional JSON: endpoint, model, api_key_env, skill')
    parser.add_argument('--allow-cloud', action='store_true')
    args = parser.parse_args()
    proposer = explainer = None
    if args.model_config:
        path = args.model_config.resolve(strict=True)
        config = runtime.read(path)
        if set(config) != {'endpoint', 'model', 'api_key_env', 'skill'}:
            raise ValueError('Model configuration requires endpoint/model/api_key_env/skill only')
        options = dict(endpoint=config['endpoint'], model=config['model'],
                           api_key=os.environ.get(config['api_key_env'], ''),
                           skill=resources.skill_text(config['skill'], path.parent), allow_cloud=args.allow_cloud)
        proposer = partial(model_adapter.propose, **options)
        explainer = partial(model_adapter.explain, **options)
    with _service_instance():
        workflows = load_workflows(args.config)
        application = Application(args.task_root or args.workspace, workflows, proposer=proposer, explainer=explainer)
        token = secrets.token_urlsafe(32)
        server = create_server(application, token, args.port)
        descriptor = args.workspace.resolve() / "connection.json"
        connection = {"url": "http://127.0.0.1:" + str(server.server_port), "token": token}
        if args.task_root:
            connection['journal_scope'] = hashlib.sha256(str(application.root).encode()).hexdigest()
        descriptor.parent.mkdir(parents=True, exist_ok=True)
        save(descriptor, connection)
        print(json.dumps({"connection_file": str(descriptor)}, ensure_ascii=False), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
            application.close()


if __name__ == "__main__":
    main()
