"""Synthetic two-piece study. The judge and the planning transcript are separate."""
import json
from pathlib import Path
from uuid import uuid4
from http.client import HTTPSConnection
from argparse import ArgumentParser

from ai_cad.agent.choices import Choices
from ai_cad.backends.catia.construction import protections, created
from ai_cad.backends.catia.inventory import open_readonly
from ai_cad.backends.catia.geometry import topology, signature
from ai_cad.backends.catia.reader import Source, digest
from ai_cad.backends.catia.session import connect
from ai_cad.backends.catia.workspace import Workspace
from ai_cad.bootstrap.surface import callbacks
from ai_cad.operators.geometry.roles import Role
from ai_cad.operators.geometry.construction import same_surface
from ai_cad.operators.geometry.protection import compare_protected
from .anonymous_frame import generate
from .model_cases import request_json, read_key

EXE = Path("D:/catia/win_b64/code/bin/CNEXT.exe")


def span(row):
    points = [e[k] for e in row["edges"] for k in ("start_mm", "middle_mm", "end_mm")]
    return [[round(min(axis), 5), round(max(axis), 5)] for axis in zip(*points)]


def uncovered(rows):
    """Measure all gaps on this rectangular fixture's midline, including distractors."""
    intervals = sorted(x for x,y,z in map(span,rows.values())
                       if y[0] <= -9.5 <= y[1] and z == [7,7])
    end = None
    result = []
    for lo,hi in intervals:
        if end is not None and lo > end:
            result.append([end,lo])
        end = hi if end is None else max(end,hi)
    return result


def rectangular(row, x0, x1):
    return (span(row) == [[x0, x1], [-19, 0], [7, 7]]
            and abs(row["area_mm2"]-19*(x1-x0)) < 1e-5)


def observe(ws, parent=None):
    path = ws.lookup(parent)[0] if parent else ws.source.copy
    ws.source.verify()
    with open_readonly(connect(ws.source.pid, EXE), path) as doc:
        rows = protections(ws, doc)
        if parent:
            obj = created(doc, parent)
            rows["current"] = {**signature(doc,obj), **topology(doc,obj)}
    return rows


def catalog(rows):
    edges = {}
    for owner, row in rows.items():
        for edge in row["edges"]:
            if edge["kind"] != "free":
                continue
            edges["E"+str(len(edges)+1)] = (owner, edge)
    return edges


def preview(rows):
    """Rectangular study only. Report all open intervals and all incident edge IDs."""
    edges = catalog(rows)
    def at(x):
        return [k for k,(_,e) in edges.items()
                if all(abs(e[p][0]-x)<1e-6 for p in ("start_mm","end_mm"))
                and min(e["start_mm"][1],e["end_mm"][1])<=-9.5<=max(e["start_mm"][1],e["end_mm"][1])]
    gaps = [dict(x=[a,b],left=at(a),right=at(b)) for a,b in uncovered(rows)]
    projections = {}
    for k,(owner,e) in edges.items():
        x = e["middle_mm"][0]
        lo,hi = span(rows[owner])[0]
        if k in at(x):
            projections[k] = [[lo,hi+d] if x>rows[owner]["center_mm"][0] else [lo-d,hi]
                              for d in (15,18)]
    return dict(gaps=gaps,extended_x_15_18=projections,
                intersects_cut="current" in rows and span(rows["current"])[0][0]<25<span(rows["current"])[0][1])


def admissible_pairs(rows):
    edges = catalog(rows)
    pairs = []
    for first in edges:
        for second in edges:
            try:
                args = prepare(dict(tool="bridge", first=first, second=second), rows)
            except ValueError:
                continue
            a,b=edges[first],edges[second]
            pairs.append(f"{first}({a[0]} X={a[1]['middle_mm'][0]:g})→{second}({b[0]} X={b[1]['middle_mm'][0]:g})")
    return pairs


def prepare(reply, rows):
    edges = catalog(rows)
    for k in ("edge","first","second"):
        if str(reply.get(k)).isdecimal():
            reply[k]="E"+str(reply[k])
    op = reply["tool"]
    if op == "cut":
        if "current" not in rows or not span(rows["current"])[0][0] < 25 < span(rows["current"])[0][1]:
            raise ValueError("当前曲面未跨过指定裁切面")
        if type(reply["side"]) is not int or reply["side"] not in (-1, 1):
            raise ValueError("side 必须为 ±1")
        return dict(side=reply["side"])
    def ref(key):
        owner,e = edges[reply[key]]
        return (None if owner=="current" else owner,e["id"])
    if op == "extend":
        if reply["length"] not in (15,18):
            raise ValueError("试验余量不在授权范围")
        return dict(edge=ref("edge"),length=float(reply["length"]))
    if op in ("bridge","sweep"):
        first,second = ref("first"),ref("second")
        a,b = [edges[reply[k]][1] for k in ("first","second")]
        if first[0]==second[0] or abs(a["length_mm"]-b["length_mm"])>1e-5:
            raise ValueError("本试验只授权不同支撑上的等长平行断面")
        delta = [y-x for x,y in zip(a["middle_mm"], b["middle_mm"])]
        if abs(delta[0])<1e-5 or abs(delta[1])+abs(delta[2])>1e-5 or abs(a["end_mm"][0]-a["start_mm"][0])>1e-5:
            raise ValueError("试验仅允许沿 X 跨越间隙、两端齐平")
        return dict(first=first,second=second,dx=delta[0])
    raise ValueError("未登记工具")


def reserve_trial(choices,parent,tool,args):
    if tool == "bridge":
        # Both orders define the same paired sections in this aligned two-rail fixture.
        args = sorted([args["first"],args["second"]],key=str)
    if tool == "sweep":
        args = [args["first"],args["dx"]]
    choices.reserve(parent,tool,args)


class Trial:
    @staticmethod
    def build(ops, command, prior):
        a = command["args"]
        original = ops.protected()
        op = command["tool"]
        if op == "extend":
            ops.extrapolate(*a["edge"],a["length"])
        elif op == "cut":
            ops.split(None, [[25.,0.,0.],[25.,1.,0.],[25.,0.,1.]], a["side"])
        elif op == "bridge":
            ops.bridge(a["first"],a["second"],1)
        elif op == "sweep":
            ops.extrude_edge(*a["first"],[1. if a["dx"]>0 else -1.,0.,0.],abs(a["dx"]))
        else:
            raise ValueError(op)
        return dict(original=original, surface=ops.measure())

    @staticmethod
    def inspect(ops, command, initial):
        out = ops.result()
        kept = all(v["passed"] for v in compare_protected(initial["original"],ops.protected()).values())
        same = same_surface(initial["surface"],out)
        op = command["tool"]
        if op == "extend":
            ok = rectangular(out,9,13+command["args"]["length"])
        elif op == "cut":
            ok = rectangular(out,9,25)
        else:
            ok = bool(command["args"].get("parent") and rectangular(ops.sample(None),9,25)
                      and rectangular(out,25,44) and ops.measure()["feature"]["type"]=="HybridShapeLoft")
        return dict(passed=ok and kept and same, protected=kept, consistent=same,
                    area=out["area_mm2"], extent=span(out), complete=ok and op in ("bridge","sweep"))


GOAL = ("试验任务：沿X正向修复两个等高条带之间的空隙，所有交界截面均与Y轴平行且等长，保持所有输入不动。在副本内交付两片。"
        "第一片必须是左条带的关联延续，毛坯允许增加15或18毫米，成品保留X≤25部分，端部在X=25。"
        "第二片从第一片成品边界接到右条带内缘，要求两端均有实际截面引用。独立小面不参与。")
TOOLS = ("每次只返回一个JSON工具请求。extend参数edge和length，将整条边沿面内外法向推移（垂直于边，非沿边切线），延长原面。"
         "cut参数side为1或-1，用X=25平面分割current，保留方向由实测核对。"
         "bridge参数first和second为两条边号，以两条边作为独立截面。sweep参数first和second为边号，"
         "从第一条边平移到第二条边，仅关联第一条。tool 字段为工具名，其余参数平铺。边号请用E开头。")


def audit_chain(history, recovery):
    """A rejected command is not a CAD trial. Follow only accepted artifact links."""
    trials = [h for h in history if "artifact" in h]
    parent = None
    for trial in trials:
        if trial["parent"] != parent:
            raise ValueError("Candidate did not use the last accepted baseline")
        if not trial["failed"]:
            parent = trial["artifact"]
    if not parent or trials[-1]["failed"]:
        raise ValueError("No accepted final result")
    if recovery:
        first = trials[0]
        if not first["failed"] or first["reply"]["tool"] != "sweep":
            raise ValueError("No failed control construction")
        if not any(t["reply"]["tool"] != first["reply"]["tool"] and not t["failed"]
                   for t in trials[1:]):
            raise ValueError("No change of method")
    return parent


def run(pid, env, recovery=False):
    root=Path("runs/multi").resolve()/uuid4().hex
    root.mkdir(parents=True)
    print(root, flush=True)
    path, roles, _ = generate(pid,EXE,root/"input","e")
    source=Source(pid,EXE,"synthetic",path,digest(path),tuple(Role(k,k,("Geometry",)) for k in roles))
    ws=Workspace(source,root,roles)
    model, credential=read_key(env)
    apply,_=callbacks(ws,Trial)
    parent=None
    history=[]
    choices=Choices(source.version)
    for i in range(12):
        rows=observe(ws,parent)
        edges=catalog(rows)
        table=""
        for owner,row in reversed(list(rows.items())):
            table+=f"\n{owner} 实测 X,Y,Z范围 {span(row)}。自由边如下：\n"
            for k,(surface,e) in edges.items():
                if surface==owner:
                    delta=[round(a-b,5) for a,b in zip(e["middle_mm"],row["center_mm"])]
                    table+=f"{k} 从{e['start_mm']} 到{e['end_mm']} 向外参考向量{delta}\n"
        if (recovery and not any("area" in h for h in history)) or (history and "error" in history[-1]):
            table+="\n可用截面组合及其实际起止位置（bridge或sweep）：\n"+"\n".join(admissible_pairs(rows))
        table+="\n已通过的成果："+str([h["extent"] for h in history if not h["failed"]])
        failed = [h["reply"] for h in history if h["failed"] and h["parent"]==parent and "artifact" in h]
        if failed:
            table+="\n当前版本已实测失败，不再可用的请求："+json.dumps(failed,ensure_ascii=False)
        if history and history[-1]["failed"]:
            table+="\n最近一次失败："+str(history[-1]["reply"])+"。请更换选择，勿重复。"
        goal=GOAL
        if recovery and not any("area" in h for h in history):
            goal+=" 本次回归试验要求首轮先试算由一条截面平移一次覆盖整个缺口的候选，核验其局限。"
        if not (recovery and not any("area" in h for h in history)):
            if not parent:
                goal+=" 当前未交付任何成果。当前验收目标是左条带的关联毛坯，须保留原始左端，且右端超过X=25。最终两片之间存在依赖。"
            elif rectangular(rows["current"],9,25):
                goal+=f" 当前第一片已完成。第二片不存在。Y=-9.5处沿X未覆盖的区间为{uncovered(rows)}，空隙以外不得重叠。请按区间端点坐标核对边号。"
            else:
                goal+=" 当前第一片的毛坯已生成，仍有多余部分。"
        table+="\n几何预览：各空隙两端的实际边号、各竖边外推15或18后的X范围、current是否跨越裁切面："+json.dumps(preview(rows))
        prompt=TOOLS+"\n先前试算"+json.dumps([{k:v for k,v in h.items() if k not in ("parent","artifact")} for h in history[-2:]],ensure_ascii=False)+"\n最新观测："+table+"\n"+goal+"\ncurrent是最近通过的中间成果。先核对几何预览中区间和两端编号，避免与已有材料重叠，在JSON中附带plan字符串，用不超过60字写出剩余构造计划，并返回计划的首个工具及参数。"
        reply=request_json(HTTPSConnection("dashscope.aliyuncs.com",timeout=90),
                           "/compatible-mode/v1/chat/completions",model,[dict(role="user",content=prompt)],credential)
        (root/f"request-{i}.json").write_text(json.dumps(dict(prompt=prompt,reply=reply)))
        reply.pop("reason",None)
        reply.pop("plan",None)
        print(reply,flush=True)
        try:
            args=prepare(reply,rows)
            reserve_trial(choices,parent,reply["tool"],args)
        except (TypeError,KeyError,ValueError) as exc:
            history.append(dict(reply=reply,parent=parent,failed=True,error=str(exc)))
            continue
        args["input_version"]=source.version
        if parent:
            args["parent"]=parent
        command=dict(operation_id=f"{root.name}:{i}",tool=reply["tool"],args=args,
                     session=str(pid),document=source.document)
        receipt=apply(command)
        checks=receipt["readback"]
        print(checks,flush=True)
        if not checks["consistent"] or not checks["protected"]:
            raise RuntimeError("Inconsistent candidate")
        passed=checks["passed"]
        history.append(dict(reply=reply,failed=not passed,artifact=receipt["artifact"],parent=parent,area=checks["area"],extent=checks["extent"],
                            result="已接受本次中间结果" if passed else "本次范围与设计不符，已撤回。对照实测X范围和所需起止位置，重新选取。"))
        if passed:
            parent=receipt["artifact"]
        if passed and checks["complete"]:
            if audit_chain(history,recovery) != parent:
                raise ValueError("Unexpected final artifact")
            result=observe(ws,parent)
            if not rectangular(result["current"],25,44):
                raise ValueError("Final re-open mismatch")
            (root/"audit.json").write_text(json.dumps(dict(history=history,model=model,artifact=parent,
                                                           baseline=source.version,review=True)))
            return
    raise RuntimeError("Decision limit reached")


if __name__=="__main__":
    p=ArgumentParser()
    p.add_argument("--pid",type=int,required=True)
    p.add_argument("--qwen-env",type=Path,required=True)
    p.add_argument("--recovery",action="store_true")
    options=p.parse_args()
    run(options.pid,options.qwen_env,options.recovery)
