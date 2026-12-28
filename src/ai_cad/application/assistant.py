"""Single-host mailbox. The controller remains authoritative for CAD approvals."""
from copy import deepcopy
import json
from pathlib import Path
from queue import Queue
from threading import RLock, Thread
import traceback
from uuid import uuid4


class Tasks:
    def __init__(self, factory, thread_scope, folder, study=False, alive=lambda: True):
        self.factory = factory
        self.alive = alive
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.study = study
        self.lock = RLock()
        self.jobs = Queue()
        self.session = None
        self.view = dict(task=None, status="idle", messages=[], study=study)
        latest = folder / "latest.json"
        if latest.exists():
            previous = json.loads(latest.read_text(encoding="utf8"))
            self.view = previous
            self.view["study"] = study
            if previous["status"] in {"running", "review","binding"}:
                # A new process has no live Controller or authorisation for old writes.
                self.view["messages"].append(dict(
                    stopped=True, text="服务已重启。原任务已隔离，请核对报告和 V5 产物。未重新执行或确认。"))
                self._store(status="isolated", progress="")
        self.busy = False
        Thread(target=self._worker, args=(thread_scope,), daemon=True).start()

    def _store(self, **changes):
        with self.lock:
            self.view.update(changes)
            path = self.folder / "latest.json"
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.view, default=str, ensure_ascii=False), encoding="utf8")
            tmp.replace(path)

    def _progress(self, text):
        self._store(progress=text)

    def request(self, action, **data):
        with self.lock:
            v = self.view
            if action == "query":
                task = data.get("task")
                if task and task != v["task"]:
                    raise ValueError("任务已切换，请重新连接。")
                return deepcopy(v)
            if self.busy or not self.alive():
                raise ValueError("任务进行中或宿主已变化。")
            if action == "selection":
                if v["status"] in {"review","binding"}:
                    raise ValueError("当前有待确认任务。")
                reply = Queue()
                self.busy = True
                self.jobs.put((action, {}, reply))
            else:
                if action == "create":
                    if v["status"] in {"review","binding"} or data.get("previous") != v["task"]:
                        raise ValueError("当前任务已变化，请刷新。")
                    mode, value = data["mode"], data.get("value")
                    if mode == "study":
                        if not self.study or value is not None or set(data)-{"mode","text","previous","value"}:
                            raise ValueError("仅开发环境支持合成试算。")
                    elif mode == "design":
                        if not isinstance(value,list) or not value:
                            raise ValueError("请添加设计文件。")
                    elif mode == "file":
                        path = Path(value).resolve(strict=True)
                        if path.suffix.lower() != ".catpart" or not path.is_file():
                            raise ValueError("请选择 CATPart 文件。")
                        data["value"] = path
                    elif mode != "selection" or not isinstance(value, dict):
                        raise ValueError("无效的输入类型。")
                elif action == "bind":
                    if (v["status"]!="binding" or data.get("task")!=v["task"] or
                            data.get("binding")!=v["messages"][-1]["binding"]):
                        raise ValueError("选区版本已过期。")
                    if data.get("shared_mm") is not True or not isinstance(data.get("choices"),dict):
                        raise ValueError("请核对角色、毫米单位及共享坐标。")
                    output = data.get("output_directory")
                    if output is not None:
                        if not isinstance(output,str) or not Path(output).is_absolute() or not Path(output).is_dir():
                            raise ValueError("请选择已有的输出目录。")
                        data["output_directory"] = Path(output).resolve(strict=True)
                elif action == "abandon":
                    if v["status"]!="binding" or data.get("task")!=v["task"]:
                        raise ValueError("当前没有待选择输入。")
                    self._store(status="abandoned",progress="")
                    return deepcopy(self.view)
                elif action in {"preview","revise","confirm","reject"}:
                    if v["status"] != "review" or data.get("task") != v["task"]:
                        raise ValueError("当前任务未在等待确认。")
                    item = v["messages"][-1]
                    if any(not item.get(k) or data.get(k) != item[k] for k in ("report_id","wait","run")):
                        raise ValueError("报告已过期。")
                    if action == "preview" and not any(
                        r["key"] == data.get("key") and r["ready"] for r in item["rows"]
                    ):
                        raise ValueError("无效的候选。")
                    data["item"] = item
                else:
                    raise ValueError("未知指令。")
                if action in ("create","revise"):
                    if not isinstance(data.get("text"),str) or not data["text"].strip():
                        raise ValueError("请输入要求。")
                    if action == "create":
                        if v["task"]:
                            (self.folder/(v["task"]+".json")).write_text(
                                json.dumps(v, default=str, ensure_ascii=False), encoding="utf8")
                        self.view = dict(task=uuid4().hex, mode=mode, study=self.study, messages=[])
                    self.view["messages"].append(dict(user=data["text"]))
                self._store(status="running", progress="正在处理", action=action)
                self.busy = True
                self.jobs.put((action, data, None))
                return deepcopy(self.view)
        result = reply.get(timeout=30)
        if isinstance(result, Exception):
            raise result
        return result

    def _worker(self, scope):
        with scope():
            while True:
                action, data, reply = self.jobs.get()
                try:
                    if not self.alive():
                        raise ValueError("宿主已退出。")
                    if action == "selection":
                        result = self.factory(self._progress).selection()
                    elif action == "create":
                        self.session = self.factory(self._progress)
                        self._store(artifacts=str(self.session.root))
                        self.session.input = (data["mode"], data.get("value"))
                        if data["mode"]=="design":
                            result = self.session.prepare_design(data["value"],data["text"])
                        else:
                            execute = self.session.start if data["mode"] == "study" else self.session.read
                            result = execute(data["text"])
                    elif action=="bind":
                        result = self.session.design.accept(data["choices"], data.get("output_directory"))
                    else:
                        result = self.session.respond(
                            data["item"], opinion=data["text"] if action=="revise" else None,
                            preview=data.get("key") if action=="preview" else None,
                            accept=action=="confirm")
                    if not self.alive():
                        raise ValueError("宿主已退出，需核实实际产物。")
                    with self.lock:
                        if reply is None:
                            if result is not None:
                                self.view["messages"].append(result)
                            last = self.view["messages"][-1]
                            status = "review" if last.get("review") else ("stopped" if last.get("stopped") else "done")
                            if last.get("binding"):
                                status = "binding"
                            self._store(status=status, progress="")
                        self.busy = False
                except Exception as exc:
                    with (self.folder/"errors.log").open("a",encoding="utf8") as log:
                        traceback.print_exc(file=log)
                    msg = str(exc) if isinstance(exc,ValueError) else type(exc).__name__+" · 请核对 V5 及任务记录"
                    result = ValueError(msg)
                    with self.lock:
                        self.busy = False
                        if reply is None:
                            if action=="preview" and self.alive():
                                self._store(status="review",progress=msg)
                            else:
                                self.view["messages"].append(dict(text=msg,stopped=True))
                                self._store(status="stopped",progress="")
                if reply is not None:
                    reply.put(result)
