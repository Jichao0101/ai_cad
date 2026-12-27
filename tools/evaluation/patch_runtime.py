"""Run generated-only Qwen trials through the application journal and LangGraph."""
from argparse import ArgumentParser
from pathlib import Path
from uuid import uuid4
from ai_cad.agent.choices import Choices
from ai_cad.application.controller import Controller
from ai_cad.bootstrap.patch import patch_tools
from ai_cad.contracts import Task,Tool
from ai_cad.core.catalog import Binding,Catalog
from ai_cad.core.journal import fingerprint
from .freeform import gauge
from .adaptive import GOAL,propose
from .quality import EXE,Source,Role,digest,Workspace,Planner,generate,investigate,summary,save


from ai_cad.agent.surface import propose_surface
from ai_cad.workflow.dynamic.surface import local_samples

OBJECTIVE = "仅生成连接两条完整空间曲线的开放曲面，保持原边，降低接缝法向角及曲率差。"
STUDY = OBJECTIVE + "三轮试算，比较不同的构造步骤并进行一次参数优化。自主选择操作和参数。"


def decisions(planner,budget,atomic=False):
    def decide(payload):
        observations=payload["observations"][payload.get("revision",{}).get("start",0):]
        if not observations:
            return dict(tool="cad.patch_evidence",args={})
        if observations[-1]["result"]["status"]=="unavailable":
            return dict(clarify="当前无法获取几何证据")
        frames=observations[0]["result"]["frames"]
        estimates={o["result"]["preview"]:o["result"]["estimate"] for o in observations
                   if o["tool"]=="cad.patch_preview" and o["result"]["status"]=="observed"}
        trial_rows=[o for o in observations if o["tool"]=="cad.patch_trial"]
        choices=Choices(payload["input_version"])
        history=[]
        eligible={}
        for i,row in enumerate(trial_rows,1):
            result=row["result"]
            spec=row["args"]["spec"]
            choices.remember(spec)
            checked=result["readback"]
            item=dict(id=str(i),settings=spec,estimate=estimates[row["args"]["preview"]],status=result["status"],
                      peak=checked.get("quality",{}).get("peak"),reason=checked.get("reason"))
            item["distance_to_edge_mm"]=checked.get("quality",{}).get("edge_residual_mm")
            if atomic:
                item["local"]=local_samples(checked.get("quality",{}))
            history.append(item)
            if result["status"]=="trial_ready":
                eligible[str(i)]=result["artifact"]
        if observations and observations[-1]["tool"]=="cad.patch_preview":
            last=observations[-1]
            if last["result"]["status"]!="observed":
                return dict(clarify="没有可用预览")
            return dict(tool="cad.patch_trial",args=dict(spec=last["args"]["spec"],preview=last["result"]["preview"]))
        if len(history)<budget:
            if atomic:
                goal=OBJECTIVE if not history else payload["goal"]
                if history:
                    goal+=f" 已完成{len(history)}次。请根据最近一次各站的实际数据改动，本轮只需提交一种改动。"
                try:
                    def record(row):
                        save(planner.root/f"admission-{planner.calls}.json",dict(round=len(history)+1,**row))
                    spec,citation=propose_surface(planner.ask,goal,frames,history,record=record)
                except ValueError as exc:
                    return dict(clarify=str(exc))
            else:
                spec=propose(choices,planner,frames,history,pieces=(1,2),goal=payload["goal"])
            return dict(tool="cad.patch_preview",args=dict(spec=spec,focus=citation) if atomic else dict(spec=spec))
        if not eligible:
            return dict(finish="没有合格候选")
        if observations[-1]["tool"]!="cad.patch_compare":
            return dict(tool="cad.patch_compare",args=dict(artifacts=list(eligible.values())))
        labels={v:k for k,v in eligible.items()}
        differences=[dict(pair=[labels[key] for key in row["pair"]],sampled_max_mm=row["sampled_max_mm"])
                     for row in observations[-1]["result"]["differences"]]
        selected=choices.choose(planner.ask,"根据实测比较已读回曲面。优先降低法向夹角与曲率差，"
                "仅返回JSON choice为候选编号。候选之间的面内差异"+summary(differences),{key:history[int(key)-1] for key in eligible},lambda item,r:item)
        return dict(tool="cad.patch_nominate",args=dict(candidate=eligible[selected["id"]]))
    return decide


def run(pid,env,case,diverse=False,atomic=False):
    goal = GOAL + ("本次试验需要在三次中比较至少两类不同工法，并对其中一类调整参数。工法和顺序由你决定。" if diverse else "")
    if atomic:
        goal=STUDY
    root=Path("runs/patch-runtime").resolve()/uuid4().hex
    root.mkdir(parents=True)
    print(root,flush=True)
    path,roles,hidden=generate(pid,EXE,root/"fixture",case)
    source=Source(pid,EXE,"synthetic",path,digest(path),tuple(Role(k,k,("Geometry",)) for k in roles))
    ws=Workspace(source,root,roles)
    planner=Planner(root,env)
    objective = "在已有曲面之间补齐缺失的面，保留原材料，尽量使接缝平顺。"
    edges,owners,pair,rails,refs,evidence,_=investigate(ws,planner,objective)
    save(root/"investigation.json",dict(objective=objective,pair=pair,evidence=evidence))
    rows=[edges[o][k] for o,k in zip(owners,pair["edges"])]
    tools=patch_tools(ws,refs,rows,rails,transitions=[1,1],limit=.001,atomic=atomic)
    version=fingerprint([planner.model,goal,"patch-study-v1"])
    model=Binding(Tool("model.decide","model","合成件曲面试算",version=version),
                  decisions(planner,3,atomic))
    catalog=Catalog((*tools,model))
    allowed=frozenset(catalog.entries)
    app=Controller(catalog,allowed,root/"state",version)
    run_id=app.create(Task(goal,source.version,allowed,10,str(pid),source.document))
    print(run_id,flush=True)
    state=app.advance(run_id)
    review=app.query(run_id)
    print(state["outcome"],state.get("reason"),flush=True)
    if state!=review:
        raise RuntimeError("Checkpoint differs from execution state")
    if state["outcome"] in ("stopped","rejected"):
        save(root/"stop.json",dict(run=run_id,outcome=state["outcome"],reason=state.get("reason"),
             trials=[dict(artifact=o["result"].get("artifact"),status=o["result"]["status"])
                     for o in state["observations"] if o["tool"]=="cad.patch_trial"]))
        raise SystemExit(2)
    if state["outcome"]!="review" or not review.get("wait_id"):
        raise RuntimeError("Review checkpoint not reached")
    selected=state["comparison"]["selected"]
    controls={}
    for candidate in state["comparison"]["candidates"]:
        key=candidate["artifact"]
        _,receipt=ws.lookup(key)
        controls[key]=gauge(receipt["readback"]["result"],hidden)
    save(root/"single-face-control.json",controls)
    save(root/"review.json",dict(run=run_id,selected=selected,report=str(app.report_path(run_id)),
                                 pair=pair,model=planner.model,trace=app.trace(run_id)))
    print("waiting",selected["artifact"])


if __name__=="__main__":
    p=ArgumentParser()
    p.add_argument("--pid",type=int,required=True)
    p.add_argument("--qwen-env",type=Path,required=True)
    p.add_argument("--case",choices=("warp","crown"),required=True)
    p.add_argument("--diverse",action="store_true")
    p.add_argument("--atomic",action="store_true")
    args=p.parse_args()
    run(args.pid,args.qwen_env,args.case,args.diverse,args.atomic)
