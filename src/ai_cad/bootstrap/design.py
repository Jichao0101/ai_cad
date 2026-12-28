"""Bind local design intake tools to one immutable file set."""
import json
import os
from ai_cad.agent.design_request import intent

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
        request = intent(self.goal,invoke)
        self.sources.verify()
        self.snapshot = dict(version=self.version,sources=self.sources.files,bindings=self.bound,
                             units="mm",frame="design_global",intent=request,run=run,
                             geometry=result["geometry"],basis=result["basis"])
        path = self.session.root/"design-input.json"
        path.write_text(json.dumps(self.snapshot,ensure_ascii=False,indent=2),encoding="utf8")
        action = request["action"]
        summary = {"inspect":"核对输入","build":"构建骨架","fill":"尽量填充",
                   "thin_baffle":"辐板减薄","clarify":"需要明确设计目标"}[action]
        return dict(run=run,report=str(path),intent=request,stopped=action!="inspect",
                    text=f"已核对 {len(self.sources.files)} 个文件、七个角色和对称基准。设计要求为{summary}。"
                         +("已完成输入检查。" if action=="inspect" else "当前只完成输入核验，尚未构建骨架。"))
