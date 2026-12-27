"""Model-assisted iterations on synthetic surfaces. No customer-file entry."""
from argparse import ArgumentParser
from pathlib import Path
from uuid import uuid4

from ai_cad.backends.catia.reader import Source, digest
from ai_cad.backends.catia.workspace import Workspace
from ai_cad.backends.step.quality import profile
from ai_cad.backends.step.comparison import evaluate, compare
from ai_cad.operators.geometry.patch_settings import settings
from ai_cad.operators.geometry.roles import Role
from ai_cad.operators.geometry.transition import preview
from .freeform import generate,gauge
from .quality import EXE,Planner,investigate,save,trial,summary


PATCH_GOAL = "合成试件目标：保留已选两条接缝，尽量降低两侧法向角与曲率跳变。"
PATCH_OPTIONS = ("1=提取两截面放样。2=带支撑过渡面，continuity为两个整数的数组，每侧1相切或2曲率，"
        "tensions为两个0.6到1.4的张力数值。3=三截面引导线放样，ratio为0.25至0.75间的中间截面位置，pieces为片数。"
        "仅返回JSON，choice为编号，并提供对应方法参数。预览是估计值，不能代替实测。")
GOAL = PATCH_GOAL + "在三次预算内尝试不同方案，并根据上一轮实测调整至少一次同工法的参数。" + PATCH_OPTIONS


def propose(choices,planner,frames,history,pieces=(1,),*,goal=GOAL):
    options = {"1":"loft","2":"blend","3":"guided"}
    def validate(method,reply):
        args = settings(method,reply)
        if method=="guided" and args["pieces"] not in pieces:
            raise ValueError("当前测量范围仅支持单片")
        return args
    baseline = preview(*frames,[1.,1.])
    return choices.choose(planner.ask,goal+"允许的片数"+str(pieces)+" 单位张力截面预览"+
                          summary(baseline)+" 已有试算"+summary(history),options,validate)


def run(pid,env,case):
    root = Path("runs/adaptive").resolve()/uuid4().hex
    root.mkdir(parents=True)
    print(root,flush=True)
    path,roles,hidden = generate(pid,EXE,root/"fixture",case)
    src = Source(pid,EXE,"synthetic",path,digest(path),tuple(Role(r,r,("Geometry",)) for r in roles))
    ws = Workspace(src,root,roles)
    planner = Planner(root,env)
    _,owners,pair,rails,refs,_,choices = investigate(ws,planner)
    frames = [profile(*r) for r in rails.values()]
    patches,history,proof = {},[],[]
    for i in range(3):
        spec = propose(choices,planner,frames,history)
        print(spec,flush=True)
        args = dict(a=refs[0],b=refs[1],**spec)
        if spec["method"]=="blend":
            args["transitions"]=[1,1]
        estimation = preview(*frames,spec.get("tensions",[1.,1.]))
        artifact,patch,row = trial(ws,spec["method"],args)
        key = str(i+1)
        patches[key]=patch
        peak = evaluate(rails,patch)["peak"]
        history.append(dict(id=key,settings=spec,peak=peak))
        proof.append(dict(artifact=artifact,preview=estimation,check=gauge(row,hidden)))
        save(root/f"trial-{key}.json",dict(**history[-1],**proof[-1]))
        print(peak,flush=True)
    save(root/"comparison.json",compare(rails,patches))
    chosen = planner.ask("从实测候选选取接缝贴合且法向和曲率差小的结果。仅返回JSON字段choice为候选id，"
                         "gap_mm引用该候选间隙。"+summary(history))
    winner = str(chosen["choice"])
    if winner not in patches or abs(float(chosen["gap_mm"])-history[int(winner)-1]["peak"]["gap_mm"])>1e-6:
        raise ValueError("Wrong measurement citation")
    for record in proof:
        ws.lookup(record["artifact"])
    save(root/"audit.json",dict(owners=owners,pair=pair,history=history,proof=proof,winner=winner,
                                 source=src.version,model=planner.model,rejections=choices.rejections))
    print("selected",winner,flush=True)


if __name__=="__main__":
    p=ArgumentParser()
    p.add_argument("--pid",type=int,required=True)
    p.add_argument("--qwen-env",type=Path,required=True)
    p.add_argument("--case",choices=("warp","crown"),required=True)
    args=p.parse_args()
    run(args.pid,args.qwen_env,args.case)
