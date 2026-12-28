"""Shared client protocol for the conversational panel and CLI."""
from pathlib import Path
from http.client import HTTPConnection
import os
import subprocess
import sys
import json
import time

from ai_cad.contracts.endpoint import identity, directory

FROZEN = getattr(sys, "frozen", False)
HOME = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parents[1]


class Client:
    def __init__(self,pid,launch=False):
        self.key = identity(pid)
        self.endpoint = directory(self.key)/"endpoint.json"
        if launch:
            try:
                self.call("query")
                return
            except (OSError,ConnectionError):
                pass
            launch_args = ["service"] if FROZEN else ["-E","-s","-B","-X","utf8","-m","ai_cad.bootstrap.service"]
            subprocess.Popen([sys.executable,*launch_args,str(pid),self.key],
                             env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT":"1"} if FROZEN else None,
                             cwd=HOME,creationflags=subprocess.CREATE_NO_WINDOW,
                             stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            for _ in range(100):
                time.sleep(.2)
                try:
                    self.call("query")
                    return
                except OSError:
                    continue
            raise ConnectionError("未连接标准 V5 服务，请核对宿主和启动记录。")

    def call(self,action,**fields):
        target=json.loads(self.endpoint.read_text(encoding="utf8"))
        if target["host"]!=self.key:
            raise ValueError("服务身份已改变。")
        conn=HTTPConnection("127.0.0.1",target["port"],timeout=35 if action=="selection" else 5)
        try:
            body=json.dumps(dict(action=action,host=self.key,**fields),default=str).encode()
            conn.request("POST","/task",body,{"Authorization":target["authorization"]})
            response=conn.getresponse()
            if response.status!=200:
                raise ConnectionError("本机连接已失效。")
            data=json.load(response)
        finally:
            conn.close()
        if "error" in data:
            raise ValueError(data["error"])
        if data["host"]!=self.key or data["service"]!=target["service"]:
            raise ValueError("本机服务已更换。")
        return data["result"]

    def wait(self, view, notify):
        while view["status"] == "running":
            notify(view)
            time.sleep(.45)
            # A long V5 update can delay a poll. Repeat only the read for this task.
            for attempt in range(3):
                try:
                    view = self.call("query",task=view["task"])
                    break
                except TimeoutError:
                    if attempt == 2:
                        raise
                    time.sleep(1)
        return view

    def review(self, action, task, item, **args):
        return self.call(action,task=task,**{k:item[k] for k in ("run","wait","report_id")},**args)
