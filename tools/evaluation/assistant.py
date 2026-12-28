"""Opt-in composition for generated geometry only. No user-provided files."""
from pathlib import Path
import json

from ai_cad.application.controller import Controller
from ai_cad.backends.catia.reader import digest
from ai_cad.bootstrap.assistant import Session, HOME, EXE
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Catalog, Binding
from ai_cad.core.journal import fingerprint


class StudySession(Session):
    def start(self,text):
        # Only freshly generated synthetic geometry can reach the development cloud.
        from tools.evaluation.quality import generate,Source,Role,Workspace,Planner,investigate
        from tools.evaluation.patch_runtime import decisions
        from tools.evaluation.adaptive import PATCH_GOAL,PATCH_OPTIONS
        from ai_cad.bootstrap.patch import patch_tools
        if self.input!=("study",None) or self.host.app().Documents.Count:
            raise ValueError("合成试算需要空的标准 V5 窗口。请先保存并关闭已打开的文档。")
        root=self.root
        planner=Planner(root,Path((HOME/"runs/panel-v5/qwen.path").read_text().strip()))
        self.notify("正在生成合成曲面")
        path,roles,_=generate(self.pid,EXE,root/"fixture","warp")
        source=Source(self.pid,EXE,"synthetic",path,digest(path),tuple(Role(k,k,("Geometry",)) for k in roles))
        self.ws=Workspace(source,root,roles)
        self.notify("模型正在调查边界与截面")
        edges,owners,pair,rails,refs,_,_=investigate(self.ws,planner,text)
        rows=[edges[o][k] for o,k in zip(owners,pair["edges"])]
        tools=patch_tools(self.ws,refs,rows,rails,transitions=[1,1],limit=.001)
        initial=decisions(planner,2)
        revise=decisions(planner,1)
        def model(p):
            opinion=p.get("revision",{}).get("opinion","")
            goal=PATCH_GOAL+"本轮比较两个不同方案。"+PATCH_OPTIONS+" 设计要求："+p["goal"]
            if opinion:
                goal=PATCH_GOAL+"本轮仅新增一个候选。"+PATCH_OPTIONS+" 上轮推荐构造："+json.dumps(self.previous["spec"])+" 本轮修改："+opinion
            if not opinion and any(o["tool"]=="cad.patch_trial" for o in p["observations"]):
                goal+=" 已有第一个试算结果。本次必须更改构造或至少一个实际参数，不能重复已有试算。"
            try:
                result=(revise if opinion else initial)(dict(p,goal=goal))
            except ValueError as exc:
                if "Choice budget" not in str(exc):
                    raise
                return dict(clarify="模型未提出有效的新方案，已停止试算。")
            self.notify({"cad.patch_trial":"V5 构造、重开与测量","cad.patch_compare":"对比候选曲面",
                         "cad.patch_nominate":"生成检查报告"}.get(result.get("tool"),"正在规划构造"))
            return result
        version=fingerprint([planner.model,source.version,"assistant-study-v2"])
        catalog=Catalog((*tools,Binding(Tool("model.decide","model","曲面方案",version=version),model)))
        allowed=frozenset(catalog.entries)
        self.engine=Controller(catalog,allowed,root/"state",version)
        self.run=self.engine.create(Task(text,source.version,allowed,42,str(self.pid),source.document))
        return self.present(self.engine.advance(self.run))
