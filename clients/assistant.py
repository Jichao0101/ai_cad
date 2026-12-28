"""Shared client protocol for the conversational panel and CLI."""
from pathlib import Path
import time

HOME = Path(__file__).resolve().parents[1]


class Client:
    def __init__(self,pid):
        from ai_cad.bootstrap.assistant import local_tasks
        self.call = local_tasks(pid).request

    def wait(self, view, notify):
        while view["status"] == "running":
            notify(view)
            time.sleep(.45)
            view = self.call("query",task=view["task"])
        return view

    def review(self, action, task, item, **args):
        return self.call(action,task=task,**{k:item[k] for k in ("run","wait","report_id")},**args)
