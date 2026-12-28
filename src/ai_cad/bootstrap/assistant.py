"""Development composition for a single V5 host. No client-side workflow transitions."""
from pathlib import Path
from uuid import uuid4
import json
from ai_cad.backends.catia.panel import Host, cad_thread
from ai_cad.backends.catia.reader import digest
from ai_cad.application.controller import Controller
from ai_cad.contracts import Task,Tool
from ai_cad.core.catalog import Catalog,Binding
from ai_cad.core.journal import fingerprint

HOME=Path(__file__).resolve().parents[3]
EXE=Path("D:/catia/win_b64/code/bin/CNEXT.exe")


def candidates(view):
    selected=(view.get("comparison") or {}).get("selected") or {}
    rows=[]
    for o in view["observations"][view.get("revision_start",0):]:
        if o["tool"]!="cad.patch_trial":
            continue
        result=o["result"]
        doc=result["readback"]
        key=result["artifact"]
        rows.append(dict(key=key,selected=selected.get("artifact")==key,
                         ready=result["status"]=="trial_ready",spec=doc["spec"],
                         metrics=doc.get("quality",{}).get("peak",{})))
    return rows


def comparison_text(current,previous):
    before,after=previous["metrics"],current["metrics"]
    return (f"与上轮推荐件相比，最大采样间隙变化 {after['gap_mm']-before['gap_mm']:+.6f} mm，"
            f"最大法向夹角变化 {after['normal_deg']-before['normal_deg']:+.5f}°。"
            "正值表示增大。仅本轮新件可供确认。")


class Session:
    thread_scope=staticmethod(cad_thread)

    def selection(self):
        return self.host.selected()

    def __init__(self,pid,notify):
        self.pid=pid
        self.host=Host(pid,EXE)
        self.notify=notify
        self.root=HOME/"runs"/"assistant"/uuid4().hex
        self.root.mkdir(parents=True)
        self.engine=None
        self.input=None
        self.run=None

    def read(self,text):
        mode,value=self.input
        expected="查看零件结构" if mode=="file" else ("测量曲面面积" if len(value["keys"])==1 else "测量最小距离")
        if text!=expected:
            raise ValueError("本地只读模式支持「"+expected+"」。请重新引用输入。")
        root=self.root/uuid4().hex
        root.mkdir()
        if mode=="file":
            version=digest(value)
            def observe(args):
                return dict(status="observed",**self.host.inspect(value,version,root))
        else:
            version=fingerprint(value)
            def observe(args):
                return dict(status="observed",**self.host.measure(value))
        name="cad.inventory" if mode=="file" else "cad.selection"
        def decide(payload):
            if not payload["observations"]:
                return dict(tool=name,args={})
            return dict(finish="已完成本地只读检查")
        catalog=Catalog((Binding(Tool(name,"cad","只读检查"),observe),
                         Binding(Tool("model.decide","model","本地只读指令"),decide,read_only_planner=True)))
        allowed=frozenset(catalog.entries)
        controller=Controller(catalog,allowed,root,"panel-read-v1")
        view=controller.run(Task(text,version,allowed,3,str(self.pid),mode))
        result=view["observations"][-1]["result"]
        if result["status"]!="observed":
            raise ValueError("未取得完整的几何测量结果。")
        report=root/"inspection.json"
        report.write_text(json.dumps(view,ensure_ascii=False,indent=2),encoding="utf8")
        if mode=="file":
            info=f"读取到 {result['bodies']} 个实体容器、{result['axes']} 个轴系。几何集："+("、".join(result['groups']) or "无")
        elif "minimum_mm" in result:
            info=f"两张曲面的最小距离为 {result['minimum_mm']:.6g} mm。"
        else:
            info=f"所选曲面面积为 {result['area_mm2']:.6g} mm²。"
        return dict(text=info,report=report,run=view["run_id"])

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
        version=fingerprint([planner.model,source.version,"assistant-v1"])
        catalog=Catalog((*tools,Binding(Tool("model.decide","model","曲面方案",version=version),model)))
        allowed=frozenset(catalog.entries)
        self.engine=Controller(catalog,allowed,root/"state",version)
        self.run=self.engine.create(Task(text,source.version,allowed,42,str(self.pid),source.document))
        return self.present(self.engine.advance(self.run))

    def present(self,view):
        if view!=self.engine.query(self.run):
            raise ValueError("运行状态已变化，请重新读取。")
        rows=candidates(view)
        review=view["outcome"]=="review" and bool(view.get("wait_id"))
        winner=next((r for r in rows if r["selected"] and r["ready"]),None)
        review=bool(review and winner)
        text={"accepted":"已确认本轮候选。","rejected":"本轮已结束，报告已保留。"}.get(view["outcome"],"未形成可确认的推荐件，请查看检查报告。可新建对话调整要求。")
        if review:
            text="已完成本轮试算。点击候选可在 V5 中预览，标记为推荐的方案可提交确认。"
            if view.get("revision_start"):
                text=comparison_text(winner,self.previous)
        return dict(text=text,report=self.engine.report_path(self.run),run=self.run,rows=rows,
                    stopped=view["outcome"]=="stopped",review=review,wait=view.get("wait_id"),report_id=view.get("report_id"))

    def respond(self,item,opinion=None,preview=None,accept=True):
        self.host.app()
        view=self.engine.query(self.run)
        if (item["run"]!=self.run or not item["wait"] or view.get("wait_id")!=item["wait"]
                or item["report_id"]!=view.get("report_id")):
            raise ValueError("报告已过期。")
        if preview:
            if not any(r["ready"] and r["key"]==preview for r in candidates(view)):
                raise ValueError("无效的候选版本。")
            path,_=self.ws.lookup(preview)
            self.host.preview(path)
            return
        self.host.close_preview()
        params=dict(wait_id=item["wait"],report_id=item["report_id"],actor="V5-panel")
        if opinion:
            self.previous=next(r for r in candidates(view) if r["selected"] and r["ready"])
            return self.present(self.engine.revise(self.run,opinion=opinion,**params))
        return self.present(self.engine.confirm(self.run,accept=accept,**params))

def local_tasks(pid):
    from ai_cad.application.assistant import Tasks
    return Tasks(lambda notify:Session(pid,notify),cad_thread,HOME/"runs"/"host"/str(pid),study=True)
