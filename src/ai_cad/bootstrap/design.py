"""Bind local design intake tools to one immutable file set."""
import json
import os
from copy import deepcopy
from pathlib import Path
import stat
from uuid import uuid4

from ai_cad.backends.catia.feature_access import FeatureAccess
from ai_cad.bootstrap.armature import Stage, persist
from ai_cad.operators.cad.construction import construction
from ai_cad.workflow.nodes.steering_wheel import armature
from ai_cad.agent.design_request import intent

from ai_cad.application import armature_report
from ai_cad.application.controller import Controller
from ai_cad.backends.catia.source_set import Sources
from ai_cad.backends.model.chat import local_chat
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding, Catalog
from ai_cad.core.journal import fingerprint
from ai_cad.domain.steering_wheel.design import ROLES, bind, suggest, verify_geometry


class Design:
    def __init__(self, session, paths, goal):
        self.session = session
        self.sources = Sources(session.host,session.root,paths)
        self.goal = goal
        self.version = fingerprint(self.sources.files)
        self.catalog = Catalog((
            Binding(Tool("cad.design_objects","cad","读取多文件几何目录"),self.inventory),
            Binding(Tool("cad.design_measure","cad","核对选中角色及空间基准",kind="composite"),self.measure),
            Binding(Tool("model.decide","model","输入阶段的确定性调度"),self.next_tool,
                    read_only_planner=True)))
        self.controller = Controller(self.catalog,frozenset(self.catalog.entries),
                                     session.root/"intake","design-intake-v1")

    def inventory(self,args):
        return dict(status="observed",rows=self.sources.inventory())

    def measure(self,args):
        geometry = self.sources.measure(self.bound)
        return dict(status="observed",geometry=geometry,basis=verify_geometry(geometry))

    def next_tool(self,payload):
        if payload["observations"]:
            return dict(finish="完成本地输入检查")
        return dict(tool=self.tool,args={})

    def observe(self, name, version):
        self.tool = name
        task = Task(self.goal,version,frozenset((name,"model.decide")),3,
                    str(self.session.pid),self.version)
        view = self.controller.run(task)
        if not view["observations"]:
            raise ValueError("输入核验未完成。"+view["reason"])
        last = view["observations"][-1]
        if last["tool"]!=name or last["result"]["status"]!="observed":
            raise ValueError("未取得完整的设计对象证据。")
        return view["run_id"],last["result"]

    def prepare(self):
        self.session.notify("正在读取设计输入")
        self.run, observation = self.observe("cad.design_objects",self.version)
        self.rows = observation["rows"]
        self.token = fingerprint([self.run,self.version,self.rows])
        return self.prompt(suggest(self.rows),"请核对设计对象及共享坐标。")

    def prompt(self, choices, message):
        return dict(text=message,run=self.run,binding=self.token,roles=list(ROLES),
                    labels=[row["label"] for row in self.rows],choices=choices)

    def accept(self, choices):
        self.sources.verify()
        try:
            self.bound = bind(self.rows,choices,self.sources.files)
            self.session.notify("正在测量角色与对称基准")
            run, result = self.observe("cad.design_measure",fingerprint([self.version,self.bound]))
        except ValueError as exc:
            return self.prompt({r:i for r,i in choices.items() if r in ROLES and type(i) is int and 0<=i<len(self.rows)},str(exc))
        url = os.environ.get("AICAD2_LOCAL_URL")
        invoke = local_chat(url,os.environ.get("AICAD2_LOCAL_MODEL","")) if url else None
        self.invoke = invoke
        request = intent(self.goal,invoke)
        self.sources.verify()
        self.snapshot = dict(version=self.version,sources=self.sources.files,bindings=self.bound,
                             units="mm",frame="design_global",intent=request,run=run,
                             geometry=result["geometry"],basis=result["basis"])
        path = self.session.root/"design-input.json"
        path.write_text(json.dumps(self.snapshot,ensure_ascii=False,indent=2),encoding="utf8")
        action = request["action"]
        if action in {"build","fill"}:
            return self.build()
        summary = {"inspect":"核对输入","build":"构建骨架","fill":"尽量填充",
                   "thin_baffle":"辐板减薄","clarify":"需要明确设计目标"}[action]
        return dict(run=run,report=str(path),intent=request,stopped=action!="inspect",
                    text=f"已核对 {len(self.sources.files)} 个文件、七个角色和对称基准。设计要求为{summary}。"
                         +("已完成输入检查。" if action=="inspect" else "开始新任务时请说明构建要求，减薄操作需要已有骨架。"))

    def build(self):
        src = self.sources.files[self.bound["A面"]["source"]]
        self.root = Path(src["path"]).parent/"AI_CAD_Output"/("ai-cad-"+uuid4().hex)
        self.root.mkdir(parents=True)
        sources = Sources(self.session.host,self.root,[row["path"] for row in self.sources.files.values()])
        persist(self.root/"design-input.json", self.snapshot)
        with construction(FeatureAccess()):
            self.state = armature.plan(self.snapshot, sources, self.root, self.session.notify)
        self.state.update(task_id=self.root.name,goal=self.goal,design_bindings=self.bound,
                          design_files={k:dict(file=Path(src["path"]).name,sha256=src["sha256"],unit="mm")
                                        for k,src in self.sources.files.items()})
        persist(self.root/"plan.json", self.state)
        return self.advance()

    def advance(self):
        self.sources.verify()
        self.stage = Stage(self.root,self.session.host,self.state,self.session.notify)
        view = self.stage.run()
        run = self.stage.run_id
        self.stage.controller.report_path(run)
        report, self.hashes = armature_report.publish(self.root,self.state,view)
        if view["outcome"] != "review":
            return dict(run=run,stopped=True,report=report,
                        text="阶段检查未通过，已停止。请查看报告和最近一次测量。")
        last = self.stage.steps[-1]
        item = self.state["outputs"][last["output"]]
        if last["id"]=="switch_clearance":
            item = self.state["outputs"][last["inputs"]["first"]]
        self.candidate = self.root/item["file"]
        self.stage.verify([item])
        self.candidate.chmod(stat.S_IREAD)
        labels = {"origin":"对称基准与轴系","rim_finish":"轮圈","baffle_assembly":"辐板",
                  "switch_clearance":"骨架组合与开关间距"}
        title = labels[last["id"]]
        text = title+"已完成，请预览并查看报告。"
        if "step4_part" in self.state["outputs"]:
            metrics = self.state["outputs"]["step4_part"]["measurements"]
            gap = self.state["outputs"][last["output"]]["measurements"]["minimum_distance_mm"]
            text += f"组合体积 {metrics['volume_1_mm3']:.6f} mm³，开关包络最小距离 {gap:.6f} mm。"
        text += "本轮包含参考值，工程放行条件待核。可直接输入一项修改意见。"
        return dict(run=run,armature=title,review=True,wait=view["wait_id"],report_id=view["report_id"],
                    report=report,rows=[dict(key=item["sha256"],ready=True)],text=text)

    def respond(self, item, opinion, preview, accept):
        stage = self.stage
        view = stage.controller.query(stage.run_id)
        if (item["run"]!=stage.run_id or view["outcome"]!="review" or
                item["wait"]!=view["wait_id"] or item["report_id"]!=view["report_id"]):
            raise ValueError("报告已过期。")
        if preview:
            if preview!=item["rows"][0]["key"]:
                raise ValueError("预览目标已变化。")
            stage.verify(self.state["outputs"].values())
            self.session.host.preview(self.candidate)
            return
        updated = None
        if opinion:
            try:
                request = intent(opinion, self.invoke)
                updated = deepcopy(self.state)
                changes = request["parameters"]
                if request["action"]=="thin_baffle":
                    key = "baffle_thickness_mm"
                    current = self.state["parameters"][key]
                    target = changes.get(key, self.state["flow"]["parameters"][key]["default"])
                    if target >= current:
                        raise ValueError("没有低于当前厚度的已知可用规格，请提供本次试验厚度。")
                    changes = {key:target}
                elif request["action"]!="build":
                    raise ValueError("请指定要修改的尺寸和试验值。")
                armature.revise(updated, changes)
                updated["events"][-1]["request"] = request
            except ValueError as exc:
                return dict(item,text=str(exc)+" 当前报告仍然有效。")
        self.session.host.close_preview()
        if accept or updated:
            armature_report.verify(self.root,self.hashes)
            self.sources.verify()
            stage.verify(self.state["outputs"].values())
        result = stage.controller.confirm(stage.run_id, wait_id=item["wait"], report_id=item["report_id"],
                                          accept=accept and updated is None, actor="V5-panel")
        if updated is not None:
            self.state = updated
        self.state["events"].append(dict(event=result["outcome"],run=stage.run_id,
                                         report=item["report_id"],step=stage.steps[-1]["id"]))
        persist(self.root/"current.json",self.state)
        if not accept and updated is None:
            return dict(text="本轮已结束，已保留构造记录与报告。",run=stage.run_id)
        if armature.remaining(self.state):
            return self.advance()
        return dict(text="骨架已完成并确认。工程检查结果见报告。",run=stage.run_id,
                    report=armature_report.publish(self.root,self.state,result)[0])
