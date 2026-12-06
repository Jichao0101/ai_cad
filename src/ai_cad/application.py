"""本机应用服务：登记流程与任务入口；运行状态仍由既有执行器拥有。"""
import copy
import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from . import cad_session
from .steering_wheel import runtime, flow


class BusyError(RuntimeError):
    pass


def save(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


class Application:
    """一个服务独占一个串行worker。job是调用回执，state.json是建模事实。"""

    def __init__(self, root, workflows, connector_factory=None, worker_context=None):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.code_signature = runtime.execution_signature()
        self.workflows = copy.deepcopy(workflows)
        for definition in self.workflows.values():
            flow.ordered_steps(definition)
        self.connector_factory = connector_factory or cad_session.bound_connector
        self.worker_context = worker_context
        self.guard = threading.Lock()
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ai-cad")
        self.active = None
        self.closed = False
        # 重启不自动重放：CAD外部效果可能已发生。
        for path in self.root.glob("*/receipt.json"):
            receipt = runtime.read(path)
            if receipt["phase"] in {"accepted", "running"}:
                receipt.update(phase="interrupted_unknown", error="Service stopped; inspect CAD effects before continuing")
                save(path, receipt)

    def capabilities(self):
        return {name: flow.describe(definition) for name, definition in self.workflows.items()}

    def _directory(self, identity):
        if not isinstance(identity, str) or not re.fullmatch(r"[0-9a-f]{32}", identity):
            raise ValueError("Invalid task/request ID")
        return self.root / identity

    def inspect(self, task_id):
        directory = self._directory(task_id)
        task = runtime.read(directory / "task.json")
        states = list((directory / "runtime").glob("*/state.json"))
        if len(states) > 1:
            raise ValueError("Ambiguous runtime state")
        return {"task_id": task_id, "workflow": task["workflow"],
                "state": runtime.read(states[0]) if states else None}

    def model_context(self, task_id):
        """模型只接收经文件哈希核验的标量状态；业务原件路径和CAD内容留在服务端。"""
        snapshot = self.inspect(task_id)
        state = snapshot['state']
        if not state:
            return {**snapshot, 'state': None}
        folder = self._directory(task_id) / 'runtime' / state['run_id']
        for record in state['outputs'].values():
            path = (folder / record['file']).resolve()
            if not path.is_relative_to(folder.resolve()) or runtime.digest(path) != record['sha256']:
                raise ValueError('Persisted asset differs from executor state')
        result = {key: state[key] for key in ['run_id', 'revision', 'status', 'parameters', 'attempts',
                    'completed', 'recovery', 'ds_status'] if key in state}
        if state.get('check'):
            check = state['check']
            fields = {'id', 'measurement', 'actual', 'value', 'minimum', 'maximum', 'unit', 'passed', 'version'}
            result['check'] = {'step': check['step'], 'results': [
                {key: value for key, value in item.items() if key in fields}
                for item in check.get('results', [check])]}
        result['measurements'] = {name: {key: value for key, value in record['measurements'].items()
                                       if isinstance(value, (int, float))}
                                  for name, record in state['outputs'].items() if record['measurements']}
        produced = {step['output'] for step in state['flow']['steps']}
        result['saved_cad_outputs'] = [name for name, record in state['outputs'].items()
                                      if name in produced and record['file'].lower().endswith('.catpart')]
        return {'task_id': task_id, 'workflow': snapshot['workflow'], 'state': result}

    def receipt(self, request_id):
        with self.guard:
            return runtime.read(self._directory(request_id) / "receipt.json")

    def reports(self, task_id):
        snapshot = self.inspect(task_id)
        state = snapshot["state"]
        if not state:
            return []
        folder = self._directory(task_id) / "runtime" / state["run_id"]
        records = list(state.get("check_reports", {}).values())
        pending = state.get("pending_confirmation")
        if pending:
            records.append({"file": pending["report"], "sha256": pending["fingerprint"]})
        result = []
        for record in records:
            path = (folder / record["file"]).resolve()
            if not path.is_relative_to(folder.resolve()) or runtime.digest(path) != record["sha256"]:
                raise ValueError("Report asset changed")
            result.append(runtime.read(path))
        return result

    def submit(self, request):
        """相同request_id与相同内容复用回执；未知结果不发起第二次修改。"""
        if runtime.execution_signature() != self.code_signature:
            raise ValueError("Execution code changed; restart service before submitting")
        request = copy.deepcopy(request)
        request_id = request["request_id"]
        directory = self._directory(request_id)
        command = request["command"]
        if command not in {"start", "resume", "confirm", "retry", "retry_inputs"}:
            raise ValueError("Unsupported command")
        fields = {"request_id", "command"}
        fields |= {"workflow", "binding", "parameters"} if command == "start" else {"task_id", "expected_revision"}
        fields |= {"parameter_changes"} if command == "resume" else set()
        fields |= {"fingerprint", "confirmed_by"} if command == "confirm" else set()
        if set(request) != fields:
            raise ValueError("Command fields do not match contract")
        if command == "start":
            if request["workflow"] not in self.workflows:
                raise ValueError("Workflow is not registered")
            runtime.values_for(self.workflows[request["workflow"]]["parameters"], request["parameters"])
            self.connector_factory(request["binding"])
            task_id = request_id
        else:
            task_id = request["task_id"]
            self._directory(task_id)
            if type(request["expected_revision"]) is not int:
                raise ValueError("Expected revision must be an integer")
            if command == "resume" and len(request["parameter_changes"]) != 1:
                raise ValueError("Change one design parameter per call")
        with self.guard:
            if self.closed:
                raise ValueError("Service is closing")
            receipt_path = directory / "receipt.json"
            if receipt_path.exists():
                previous = runtime.read(receipt_path)
                if previous["request"] != request:
                    raise ValueError("Request ID reused with different content")
                return previous
            if self.active is not None:
                raise BusyError("CAD worker is busy")
            if command != "start":
                task = runtime.read(self._directory(task_id) / "task.json")
                previous_jobs = [runtime.read(p) for p in self.root.glob("*/receipt.json")]
                if any(j["task_id"] == task_id and j["phase"] == "interrupted_unknown" for j in previous_jobs):
                    raise ValueError("Interrupted task requires reconciliation; automatic retry is disabled")
                state = self.inspect(task_id)["state"]
                if not state or state["revision"] != request["expected_revision"]:
                    raise ValueError("Stale revision or missing runtime")
            directory.mkdir(exist_ok=False)
            if command == "start":
                task = {"workflow": request["workflow"], "binding": request["binding"],
                        "definition": self.workflows[request["workflow"]]}
                save(directory / "task.json", task)
            receipt = {"request_id": request_id, "task_id": task_id, "phase": "accepted", "request": request}
            save(receipt_path, receipt)
            self.active = request_id
            self.pool.submit(self._execute, request, task_id, task)
            return receipt

    def _execute(self, request, task_id, task):
        receipt_path = self._directory(request["request_id"]) / "receipt.json"
        receipt = runtime.read(receipt_path)
        initialized = False
        try:
            if runtime.execution_signature() != self.code_signature:
                raise ValueError("Execution code changed before worker started")
            if self.worker_context:
                self.worker_context(True)
            else:
                import pythoncom
                pythoncom.CoInitialize()
            initialized = True
            receipt["phase"] = "running"
            with self.guard:
                save(receipt_path, receipt)
            connector = self.connector_factory(task["binding"])
            with cad_session.session(connector):
                connector()  # 在任何运行产物或CAD修改前验证宿主。
                command = request["command"]
                if command == "start":
                    runtime.start(task["definition"], request["parameters"], self._directory(task_id) / "runtime")
                else:
                    state = self.inspect(task_id)["state"]
                    folder = self._directory(task_id) / "runtime" / state["run_id"]
                    revision = request["expected_revision"]
                    if command == "resume":
                        runtime.resume(folder, revision, request["parameter_changes"])
                    elif command == "confirm":
                        runtime.confirm(folder, revision, request["fingerprint"], request["confirmed_by"])
                    else:
                        getattr(runtime, command)(folder, revision)
                state = self.inspect(task_id)["state"]
                if state and state["status"] in {"waiting_confirmation", "completed"}:
                    steps = {step["id"]: step for step in state["flow"]["steps"]}
                    if state["completed"]:
                        # 最后一步可为测量报告；展示最近生成的CAD产物，不把报告当零件。
                        record = next((state["outputs"][steps[key]["output"]]
                                       for key in reversed(state["completed"])
                                       if state["outputs"][steps[key]["output"]]["file"].lower().endswith(".catpart")), None)
                        if record is not None:
                            folder = self._directory(task_id) / "runtime" / state["run_id"]
                            path = folder / record["file"]
                            if runtime.digest(path) != record["sha256"]:
                                raise ValueError("Presentation asset changed")
                            receipt["presentation"] = runtime.cad_execution.present(path)
                            if runtime.digest(path) != record["sha256"]:
                                raise ValueError("Presentation changed saved asset")
            receipt["phase"] = "returned"
        except Exception as error:
            receipt.update(phase="rejected_or_failed", error=str(error))
        finally:
            try:
                if initialized:
                    if self.worker_context:
                        self.worker_context(False)
                    else:
                        import pythoncom
                        pythoncom.CoUninitialize()
            except Exception as error:
                receipt.update(phase="rejected_or_failed", error="Worker cleanup: " + str(error))
            with self.guard:
                save(receipt_path, receipt)
                self.active = None

    def close(self):
        with self.guard:
            self.closed = True
        self.pool.shutdown(wait=True)
