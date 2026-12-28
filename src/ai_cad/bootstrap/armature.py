"""Bind the deterministic armature stages to the same controller as dynamic trials."""
from functools import partial
import json
from pathlib import Path
from time import monotonic
from uuid import uuid4

from ai_cad.operators.cad.construction import construction
from ai_cad.backends.catia.feature_access import FeatureAccess
from ai_cad.application.controller import Controller
from ai_cad.backends.catia import native_bridge
from ai_cad.backends.catia.reader import digest
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding, Catalog
from ai_cad.core.journal import canonical, fingerprint
from ai_cad.operators.cad import sketch
from ai_cad.workflow.nodes.steering_wheel import armature
from ai_cad.workflow.nodes.steering_wheel.catia import cad_execution, cad_documents


def persist(path, value):
    temp = path.with_name(uuid4().hex + ".tmp")
    temp.write_text(canonical(value), encoding="utf8")
    temp.replace(path)


class Stage:
    """Each stage has one bounded graph, with one receipt per CAD operation."""
    def __init__(self, root, host, state, notify, *, execute=cad_execution.execute):
        self.root, self.host, self.state = Path(root).resolve(), host, state
        self.notify, self.execute = notify, execute
        self.steps = armature.remaining(state)
        if not self.steps:
            raise ValueError("已完成所有阶段。")
        self.version = fingerprint(state)
        self.token = fingerprint([self.version, self.steps])
        self.names = ["armature." + s["id"] for s in self.steps]
        members = [
            Binding(Tool("model.decide","model","按工程依赖推进"), self.next_tool, read_only_planner=True),
            Binding(Tool("armature.preview","cad","核对上游产物",outputs=("preview:observed_id",)),
                    self.preview, validate=self.before_preview)]
        for i, step in enumerate(self.steps):
            key = "parent" if i else "preview"
            tool = Tool(self.names[i], "cad", step["id"], writes=True, kind="composite",
                        inputs=(key+":observed_id",), outputs=("artifact:observed_id",),
                        effect="isolated_copy", recovery="receipt_only")
            members.append(Binding(tool,partial(self.construct, step),validate=partial(self.validate,i),
                                   query=self.query, planned_trial=True, roles=("design",),
                                   report_root=str(self.root), parent_tool=self.names[i-1] if i else "",
                                   trial_preview="" if i else "armature.preview"))
        catalog = Catalog(tuple(members))
        self.scope = frozenset(catalog.entries)
        self.controller = Controller(catalog,self.scope,self.root/"stages","armature-1")

    def run(self):
        task = Task("构建至 " + self.steps[-1]["id"], self.version, self.scope, len(self.steps)+2,
                    str(self.host.pid), self.token)
        self.run_id = self.controller.create(task)
        persist(self.root/"active.json", dict(run=self.run_id, version=self.version, stage=self.names))
        return self.controller.advance(self.run_id)

    def next_tool(self, payload):
        history = payload["observations"]
        if not history:
            return dict(tool="armature.preview",args={})
        i = len(history)-1
        latest = history[-1]["result"]
        if latest["status"] == "check_failed" or i == len(self.steps):
            return dict(finish="当前阶段检查完成")
        key = "parent" if i else "preview"
        return dict(tool=self.names[i],args={key:latest["artifact" if i else "preview"]})

    def verify(self, rows):
        for row in rows:
            path = (self.root/row["file"]).resolve(strict=True)
            if not path.is_relative_to(self.root) or digest(path) != row["sha256"]:
                raise ValueError("上游产物已变动，请核对保存结果。")

    def before_preview(self, task, args, history):
        if history or args != {"input_version": self.version} or fingerprint(self.state) != self.version:
            raise ValueError("当前阶段或输入已变化。")
        self.verify(self.state["outputs"].values())

    def preview(self, args):
        return dict(status="observed",preview=self.token,version_scope=self.version)

    def validate(self, i, task, args, history):
        if len(history)!=i+1 or task.document!=self.token or task.session!=str(self.host.pid):
            raise ValueError("任务与阶段不一致。")
        if [o["tool"] for o in history] != ["armature.preview", *self.names[:i]]:
            raise ValueError("前序工序不完整。")
        self.verify(self.state["outputs"][k] for k in self.steps[i]["inputs"].values())

    def paths(self, command):
        stem = self.root/fingerprint(command)
        return stem.with_suffix(".receipt"), stem.with_suffix(".snapshot")

    def query(self, command):
        receipt, snapshot = self.paths(command)
        if not receipt.is_file() or not snapshot.is_file():
            return {"status":"unknown"}
        reply = json.loads(receipt.read_text(encoding="utf8"))
        state = json.loads(snapshot.read_text(encoding="utf8"))
        if reply["artifact"] != fingerprint(state):
            return {"status":"unknown"}
        self.verify(state["outputs"].values())
        self.state.clear()
        self.state.update(state)
        return reply

    def construct(self, step, command):
        state = self.state
        step_id = step["id"]
        self.notify("正在构建 " + step_id)
        inputs, params, decision = armature.prepare(state, step)
        stem = self.root/(step_id+"-"+uuid4().hex)
        receipt, snapshot = self.paths(command)
        record = dict(id=stem.name,step=step_id,operation=step["operation"],parameters=params,
                      parents={k:v["sha256"] for k,v in inputs.items()},design_decision=decision,
                      operation_id=command["operation_id"],phase="in_flight",effects=[])
        persist(stem.with_suffix(".request"),record)
        start = monotonic()
        try:
            with (construction(FeatureAccess()), sketch.bind(native_bridge,self.host),
                  cad_documents.observe_effects(record["effects"].append)):
                path, measured = self.execute(self.host.app(),self.root,step,params,inputs,stem)
            self.verify(inputs.values())
            results = armature.assess(state,step,decision,measured)
        except Exception as exc:
            record.update(phase="unverified",error=str(exc))
            persist(stem.with_suffix(".request"),record)
            raise
        passed = all(x["passed"] for x in results)
        output = dict(file=path.name,sha256=digest(path),measurements=measured,
                      design_decision=decision,checks=results)
        record.update(phase="returned",file=path.name,elapsed_s=round(monotonic()-start,3),
                      sha256=output["sha256"],checks=results)
        state["executions"].append(record)
        if passed:
            state["outputs"][step["output"]] = output
            state["completed"].append(step_id)
        else:
            state["failed"] = dict(step=step_id,output=output)
        reply = {key:command[key] for key in ("session","document","operation_id")}
        reply.update(status="trial_ready" if passed else "check_failed",artifact=fingerprint(state),
                     input_version=self.version,version=output["sha256"],file=path.name,readback=dict(passed=passed,checks=results))
        persist(stem.with_suffix(".request"),record)
        persist(snapshot,state)
        persist(receipt,reply)
        persist(self.root/"current.json",state)
        return reply
