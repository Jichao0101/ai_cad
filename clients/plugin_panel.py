"""CAA客户端的非模态任务面板；只使用HTTP，不连接COM或编排CAD工序。"""
import argparse
import hashlib
import json
import queue
import threading
import uuid
from pathlib import Path

if __package__:
    from .cli import call
else:
    from cli import call


class TaskClient:
    """客户端日志仅保存请求身份，建模状态始终从服务读取。超时不重发。"""

    def __init__(self, connection, binding, journal):
        self.connection = connection
        self.binding = binding
        self.journal = Path(journal)
        self.record = json.loads(self.journal.read_text(encoding="utf-8")) if self.journal.exists() else {}
        if self.record and self.record["binding"] != binding:
            raise ValueError("Client journal belongs to another host/document")
        self.snapshot = None

    def submit(self, command, **fields):
        if self.record.get("pending"):
            raise ValueError("Previous request outcome is unknown; query it before another submission")
        request = {"request_id": uuid.uuid4().hex, "command": command, **fields}
        if command == "start":
            request["binding"] = self.binding
        else:
            request["task_id"] = self.record["task_id"]
        self.record = {"binding": self.binding, "task_id": request.get("task_id", request["request_id"]),
                       "request_id": request["request_id"], "pending": True, "request": request}
        self.journal.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.journal.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.record, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.journal)
        # 请求ID在发送前落盘，网络错误后只能查询原回执，不自动重放修改。
        return call(self.connection, "POST", "/commands", request)

    def refresh(self):
        receipt = call(self.connection, "GET", "/receipts/" + self.record["request_id"])
        if receipt["phase"] in {"accepted", "running"}:
            return {"receipt": receipt, "state": None}
        if receipt["phase"] == "interrupted_unknown":
            return {"receipt": receipt, "state": None}
        self.record["pending"] = False
        temporary = self.journal.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.record, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.journal)
        if receipt["phase"] == "rejected_or_failed":
            return {"receipt": receipt, "state": None}
        self.snapshot = call(self.connection, "GET", "/tasks/" + self.record["task_id"])
        return {"receipt": receipt, **self.snapshot}

    def confirm(self, confirmed_by):
        if not self.snapshot or not self.snapshot["state"].get("pending_confirmation"):
            raise ValueError("No current confirmation report")
        state = self.snapshot["state"]
        return self.submit("confirm", expected_revision=state["revision"],
                           fingerprint=state["pending_confirmation"]["fingerprint"], confirmed_by=confirmed_by)


def main():
    import tkinter as tk
    from tkinter import ttk, filedialog
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--connection", type=Path, required=True)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--document", required=True)
    parser.add_argument("--journals", type=Path, required=True)
    parser.add_argument("--auto-confirm-technical", action="store_true")
    args = parser.parse_args()
    connection = json.loads(args.connection.read_text(encoding="utf-8"))
    binding = {"pid": args.pid, "document": args.document}
    identity = hashlib.sha256(json.dumps([binding, connection["url"]], sort_keys=True).encode()).hexdigest()[:20]
    client = TaskClient(connection, binding, args.journals / (identity + ".json"))
    window = tk.Tk(); window.title("AI CAD — 本地设计任务"); window.geometry("850x740")
    ttk.Label(window, text="宿主 PID：" + str(args.pid) + "    目标：" + args.document, wraplength=750).pack(anchor="w", padx=12, pady=8)
    row = ttk.Frame(window); row.pack(fill="x", padx=12)
    ttk.Label(row, text="登记流程").pack(side="left")
    workflow = ttk.Combobox(row, state="readonly", width=30); workflow.pack(side="left", padx=8)
    ttk.Label(window, text="设计输入：选择登记资产的位置，留空沿用服务配置；不等同支持任意新设计件。").pack(anchor="w", padx=12, pady=(8, 0))
    input_frame = ttk.Frame(window); input_frame.pack(fill="x", padx=12)
    input_paths = {}; capabilities = {}
    output_row = ttk.Frame(window); output_row.pack(fill="x", padx=12, pady=4)
    ttk.Label(output_row, text="输出目录").pack(side="left")
    output_directory = tk.StringVar()
    ttk.Entry(output_row, textvariable=output_directory).pack(side="left", fill="x", expand=True, padx=6)
    def choose_output():
        selected = filedialog.askdirectory(parent=window, title="选择任务产物目录", mustexist=True)
        if selected: output_directory.set(selected)
    ttk.Button(output_row, text="选择目录", command=choose_output).pack(side="left")
    ttk.Label(window, text="输出目录留空使用服务工作区；所选目录下为每个任务新建独立子目录。").pack(anchor="w", padx=12)
    def show_inputs(event=None):
        for child in input_frame.winfo_children(): child.destroy()
        input_paths.clear()
        for identity in capabilities.get(workflow.get(), {}).get('required_inputs', []):
            row = ttk.Frame(input_frame); row.pack(fill="x", pady=2)
            value = tk.StringVar(); input_paths[identity] = value
            ttk.Label(row, text=identity, width=20).pack(side="left")
            ttk.Entry(row, textvariable=value).pack(side="left", fill="x", expand=True, padx=6)
            def choose_input(target=value):
                selected = filedialog.askopenfilename(parent=window, title="选择登记CATPart", filetypes=[("CATIA Part", "*.CATPart")])
                if selected: target.set(selected)
            ttk.Button(row, text="选择文件", command=choose_input).pack(side="left")
    workflow.bind('<<ComboboxSelected>>', show_inputs)
    ttk.Label(window, text='参数 JSON（开始任务为初始参数，改参时只填写一个参数）').pack(anchor="w", padx=12, pady=(10, 0))
    parameters = tk.Text(window, height=3); parameters.insert("1.0", "{}"); parameters.pack(fill="x", padx=12)
    buttons = ttk.Frame(window); buttons.pack(fill="x", padx=12, pady=8)
    status = tk.StringVar(value="正在连接本机服务")
    ttk.Label(window, textvariable=status).pack(anchor="w", padx=12)
    report = tk.Text(window, wrap="word"); report.pack(fill="both", expand=True, padx=12, pady=8)
    results = queue.Queue(); busy = False
    controls = []

    def launch(action):
        nonlocal busy
        if busy: return
        busy = True
        for control in controls: control.config(state="disabled")
        def work():
            try: results.put((True, action()))
            except Exception as error: results.put((False, str(error)))
        threading.Thread(target=work, daemon=True).start()

    def poll():
        if client.record: launch(client.refresh)

    def submit(change=False):
        try:
            values = json.loads(parameters.get("1.0", "end"))
            if not isinstance(values, dict): raise ValueError("参数应为JSON对象")
            if change:
                if not client.snapshot: raise ValueError("先查询当前任务")
                revision = client.snapshot["state"]["revision"]
                launch(lambda: client.submit("resume", expected_revision=revision, parameter_changes=values))
            else:
                selected = workflow.get()
                # Tk变量仅在界面线程读取；后台线程只提交固定请求快照。
                locations = {key: value.get().strip() for key, value in input_paths.items() if value.get().strip()}
                destination = output_directory.get().strip()
                fields = {'input_paths': locations}
                if destination: fields['output_directory'] = destination
                launch(lambda: client.submit("start", workflow=selected, parameters=values, **fields))
        except Exception as error: status.set(str(error))

    def reports():
        launch(lambda: {"reports": call(connection, "GET", "/reports/" + client.record["task_id"])})

    for label, action in [("开始新任务", lambda: submit()), ("查询状态", poll),
                          ("单参修改并继续", lambda: submit(True)),
                          ("确认当前报告", lambda: launch(lambda: client.confirm("plugin-user-confirmation"))),
                          ("读取检查报告", reports)]:
        control = ttk.Button(buttons, text=label, command=action); control.pack(side="left", padx=3); controls.append(control)

    def receive():
        nonlocal busy
        try: ok, value = results.get_nowait()
        except queue.Empty: window.after(100, receive); return
        busy = False
        for control in controls: control.config(state="normal")
        if not ok:
            status.set("请求未完成：" + value + "；可查询原请求，勿重复建模")
        elif "capabilities" in value:
            capabilities.update(value['capabilities'])
            workflow["values"] = list(value["capabilities"])
            workflow.set("reference_generated_armature" if "reference_generated_armature" in value["capabilities"] else next(iter(value["capabilities"])))
            show_inputs()
            status.set("服务已连接；参数与检查由登记流程约束")
            if client.record: window.after(200, poll)
        elif "reports" in value:
            report.delete("1.0", "end"); report.insert("end", json.dumps(value, ensure_ascii=False, indent=2))
        elif "phase" in value:
            status.set("任务请求已接纳"); window.after(500, poll)
        else:
            state = value.get("state")
            if state:
                status.set(state["status"] + "    revision=" + str(state["revision"]) + "    DS=" + state.get("ds_status", "not_evaluated"))
                shown = {key: state[key] for key in ["run_id", "parameters", "completed", "check", "error", "recovery", "pending_confirmation"] if key in state}
                shown["measurements"] = {key: entry.get("measurements", {}) for key, entry in state.get("outputs", {}).items()}
                shown['output_directory'] = value.get('runtime_root')
                report.delete("1.0", "end"); report.insert("end", json.dumps(shown, ensure_ascii=False, indent=2))
                if state["status"] == "waiting_confirmation" and args.auto_confirm_technical:
                    launch(lambda: client.confirm("user-authorized-automatic-technical-confirmation"))
            else:
                status.set(value["receipt"]["phase"])
                report.delete("1.0", "end"); report.insert("end", json.dumps(value["receipt"], ensure_ascii=False, indent=2))
                if value["receipt"]["phase"] in {"accepted", "running"}: window.after(1000, poll)
        window.after(100, receive)

    launch(lambda: {"capabilities": call(connection, "GET", "/capabilities")})
    window.after(100, receive)
    window.mainloop()


if __name__ == "__main__":
    main()
