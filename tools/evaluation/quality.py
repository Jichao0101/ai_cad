"""Qwen on generated geometry only. Keep acceptance references outside the planner."""
from argparse import ArgumentParser
from http.client import HTTPSConnection
from itertools import product, combinations
from ai_cad.agent.choices import Choices
import json
from math import dist
from pathlib import Path
from uuid import uuid4

from ai_cad.backends.catia.inventory import open_readonly
from ai_cad.backends.catia.lazy import LazyGeometry
from ai_cad.backends.catia.reader import Source, digest
from ai_cad.backends.catia.session import connect
from ai_cad.backends.catia.workspace import Workspace
from ai_cad.backends.step.measure import faces, bind
from ai_cad.backends.step.quality import profile, section
from ai_cad.backends.step.comparison import compare, evaluate
from ai_cad.bootstrap.surface import callbacks
from ai_cad.operators.geometry.roles import Role
from ai_cad.operators.geometry.construction import same_surface
from ai_cad.operators.geometry.protection import compare_protected
from .freeform import generate, gauge
from .model_cases import read_key
from ai_cad.backends.model.chat import request_json, ModelFailure
from .multi import EXE, observe, span


def save(path, data):
    with path.open("x", encoding="utf8") as stream:
        json.dump(data,stream,ensure_ascii=False,allow_nan=False,indent=2)


def summary(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,
                      separators=(",",":"))


class Planner:
    def __init__(self,root,env):
        self.model,self.key = read_key(env)
        self.root = root
        self.calls = 0

    def ask(self,prompt):
        self.calls += 1
        try:
            answer = request_json(HTTPSConnection("dashscope.aliyuncs.com",timeout=90),
                "/compatible-mode/v1/chat/completions",self.model,
                [dict(role="user",content=prompt)],self.key)
        except ModelFailure as exc:
            if str(exc) != "invalid_decision":
                raise
            answer = {"error":"invalid_decision"}
        save(self.root/f"turn-{self.calls}.json",dict(prompt=prompt,answer=answer))
        print(answer.get("choice"),flush=True)
        return {k:v for k,v in answer.items() if k in ('choice','axis','value','gap_mm')}


def bound(shapes, edges, report=None):
    face,binding = bind(shapes,edges,length_ppm=3. if report else 0.)
    if report:
        from OCP.GCPnts import GCPnts_AbscissaPoint
        save(report,{k:dict(length_delta_mm=GCPnts_AbscissaPoint.Length_s(c,1e-8)-edges[k]["length_mm"],
                            max_residual_mm=res) for k,(c,_,res) in binding.items()})
    return face,{k:v[0] for k,v in binding.items()}


def prepare(ws):
    catalog = observe(ws)
    edges = {owner:{owner+"E"+str(i):e for i,e in enumerate(row["edges"],1)}
             for owner,row in catalog.items()}
    return edges,{k:span(v) for k,v in catalog.items()}


def query(ws,edges,owners,axis,value):
    path,sha = LazyGeometry(ws.source,("Geometry",)).exchange(ws.root)
    shapes = list(faces(path))
    if digest(path)!=sha:
        raise RuntimeError("STEP changed")
    supports = {}
    sections = {}
    frames = {}
    normal = [int(axis==k) for k in "XYZ"]
    for owner in owners:
        face,curves = bound(shapes,edges[owner])
        sections[owner] = section(face,[v*value for v in normal],normal)
        for k,c in curves.items():
            supports[k] = (face,c)
            frames[k] = profile(face,c)
    save(ws.root/"measurements.json",dict(step=sha,frames=frames,sections=sections))
    return supports,sections,frames


class Patch:
    @staticmethod
    def build(ops,command,prior):
        before = ops.protected()
        args = command["args"]
        if command["tool"]=="loft":
            ops.bridge(args["a"],args["b"],1)
        elif command["tool"]=="translate":
            d = args["delta"]
            length = dist(d,[0,0,0])
            ops.extrude_edge(*args["a"],[x/length for x in d],length)
        else:
            raise ValueError("Unsupported construction")
        return dict(before=before,surface=ops.measure())

    @staticmethod
    def inspect(ops,command,initial):
        actual = ops.result()
        kept = all(v["passed"] for v in compare_protected(initial["before"],ops.protected()).values())
        return dict(passed=kept and same_surface(initial["surface"],actual) and len(actual["faces"])==1,
                    result=actual,protected=kept)


def trial(ws,tool,args):
    apply,_ = callbacks(ws,Patch)
    source = ws.source
    command = dict(operation_id=ws.root.name+":"+uuid4().hex,session=str(source.pid),
                   document=source.document,tool=tool,args=dict(args,input_version=source.version))
    receipt = apply(command)
    if not receipt["readback"]["passed"]:
        raise RuntimeError("Candidate integrity failed")
    artifact = receipt["artifact"]
    path,_ = ws.lookup(artifact)
    exchange = ws.root/(artifact+".stp")
    if exchange.exists():
        raise RuntimeError("Unexpected exchange")
    with open_readonly(connect(source.pid,source.exe),path) as doc:
        doc.ExportData(str(exchange),"stp")
    ws.lookup(artifact)
    row = receipt["readback"]["result"]
    edges = {str(i):e for i,e in enumerate(row["edges"])}
    return artifact,bound(list(faces(exchange)),edges,exchange.with_suffix(".binding.json")),row


TASK = ("设计目标：补齐两段X起止坐标都一致的起伏曲面之间的缺面。沿内缘接续，保留原有材料。"
        "有一张干扰面。比较至少两个构造结果。优先减小两侧最大接缝间隙，再比较法向和曲率差。")


def run(pid,env,case):
    root = Path("runs/quality").resolve()/uuid4().hex
    root.mkdir(parents=True)
    print(root,flush=True)
    path,roles,hidden = generate(pid,EXE,root/"fixture",case)
    src = Source(pid,EXE,"synthetic",path,digest(path),tuple(Role(r,r,("Geometry",)) for r in roles))
    ws = Workspace(src,root,roles)
    planner = Planner(root,env)
    edges,outline = prepare(ws)
    choices = Choices(src.version)
    def validate(item,reply):
        axis,value = reply["axis"],reply["value"]
        if (axis not in ("X","Y","Z") or type(value) not in (int,float)
                or not all(outline[o]["XYZ".index(axis)][0]<value<outline[o]["XYZ".index(axis)][1]
                           for o in item["owners"])):
            raise ValueError("截面必须穿过两面范围内部")
        return item["owners"],axis,value
    options = {str(i):dict(owners=pair,ranges_xyz=[outline[o] for o in pair])
               for i,pair in enumerate(combinations(edges,2),1)}
    for item in options.values():
        item["共同可切范围"] = {}
        item["各轴投影重叠长度"] = {}
        for axis,(a,b) in zip("XYZ",zip(*item["ranges_xyz"])):
            lo,hi = max(a[0],b[0]),min(a[1],b[1])
            item["各轴投影重叠长度"][axis] = max(0.,hi-lo)
            if lo<hi:
                item["共同可切范围"][axis] = [lo,hi]
    owners,axis,value = choices.choose(planner.ask,TASK+
        ' 要求X坐标投影全长重合。选择调查面组、截面轴及位置。仅返回一个JSON对象，字段choice为组编号字符串，axis取X/Y/Z，value为截面坐标mm。',
        options,validate)
    supports,sections,frames = query(ws,edges,owners,axis,value)
    print("sections",list(map(len,sections.values())),flush=True)
    if not all(sections.values()):
        raise ValueError("No joint section evidence")
    def compact(x):
        return json.loads(json.dumps(x),parse_float=lambda v:round(float(v),6))
    evidence = dict(section=sections,axis=axis,value=value,edges={})
    for k,samples in frames.items():
        e = edges[k.split("E")[0]][k]
        evidence["edges"][k] = dict(endpoints=[e["start_mm"],e["end_mm"]],
            normal=samples[2]["normal"], principal=samples[2]["principal_per_mm"])
    pairs = {}
    for a,b in product(*(edges[o] for o in owners)):
        u,v = (edges[o][k] for o,k in zip(owners,(a,b)))
        def chord(e):
            return [y-x for x,y in zip(e["start_mm"],e["end_mm"])]
        if abs(sum(x*y for x,y in zip(chord(u),chord(v))))<1e-10:
            continue
        pairs[str(len(pairs)+1)] = dict(edges=[a,b],lengths=[u["length_mm"],v["length_mm"]],
            midpoint_distance=dist(u["middle_mm"],v["middle_mm"]))
    pair = choices.choose(planner.ask,TASK+" 根据实测截交点列、法向、主曲率和边界，选择需要接续的两条边。"
        "返回JSON，choice为边对编号，只提供编号。"+summary(compact(evidence)),
        compact(pairs),lambda item,r:item)
    first,second = pair["edges"]
    rails = {k:supports[k] for k in pair["edges"]}
    def ref(o,k):
        return [o,edges[o][k]["id"]]
    references = [ref(o,k) for o,k in zip(owners,pair["edges"])]
    methods = {"1":dict(tool="loft",sections=[first,second])}
    for i,(a,b) in enumerate(((first,second),(second,first))):
        delta = [y-x for x,y in zip(edges[a.split("E")[0]][a]["middle_mm"],
                                   edges[b.split("E")[0]][b]["middle_mm"])]
        methods[str(i+2)] = dict(tool="translate",edge=a,delta=delta)
    # Check the model's own selection during construction. The hidden rails stay evaluator-only.
    requested = {"seam":{owner:sum((list(edges[owner][k][field])
                         for field in ("start_mm","middle_mm","end_mm")),[])
                         for owner,k in zip(owners,pair["edges"])}}
    results,patches,proof = {},{},{}
    for i in range(len(methods)):
        options = dict(methods)
        prompt = "选择一个未试方案。"
        if results and not any(r["rail_check"]["matched"] for r in results.values()):
            prompt = "已有试算均未贴合你所选的两条边，不能交付。请重新规划并选择未试方案。"
        elif i>=2:
            break
        spec = choices.choose(planner.ask,TASK+prompt+"若实测偏差明显，结合支撑面形状重新考虑构造原理。loft=分别提取两个截面后放样，"
            "translate=沿两边中点差矢量平移一边。返回JSON字段choice，只提供编号。"
            +summary(compact(evidence))+" 已试结果 "+summary(compact(results)),options,lambda item,r:item)
        args = (dict(a=references[0],b=references[1]) if spec["tool"]=="loft" else
                dict(a=references[pair["edges"].index(spec["edge"])],delta=spec["delta"]))
        artifact,patch,row = trial(ws,spec["tool"],args)
        key = str(i+1)
        patches[key] = patch
        proof[key] = dict(artifact=artifact,check=gauge(row,hidden))
        results[key] = dict(method=spec,rail_check=gauge(row,requested),peak=evaluate(rails,patch)["peak"])
        print(key,results[key]["peak"],flush=True)
    report = compare(rails,patches)
    save(root/"comparison.json",report)
    differences = [dict(pair=d["pair"],sampled_max_mm=d["sampled_max_mm"]) for d in report["differences"]]
    selected = choices.choose(planner.ask,TASK+" 根据实测选出一个候选。JSON choice为候选编号，禁止推断工程公差或验收。仅提交编号及读数，"
        "gap_mm填写该候选实测最大接缝间隙。面内双向采样差异仅描述候选差别。"+summary(compact(differences)),
        {k:dict(key=k,**compact(v)) for k,v in results.items()},select)
    src.verify()
    for record in proof.values():
        ws.lookup(record["artifact"])
    winner = selected["key"]
    passed = (proof[winner]["check"]["matched"] and
              results[winner]["peak"]["gap_mm"] <= min(r["peak"]["gap_mm"] for r in results.values())+1e-6)
    tradeoffs = {k:{metric:v-results[winner]["peak"][metric] for metric,v in row["peak"].items()}
                 for k,row in results.items() if k!=winner}
    save(root/"audit.json",dict(source=src.version,model=planner.model,owners=owners,pair=pair,
         candidates=proof,results=results,selected=winner,selection_check=passed,engineering="unassessed",other_minus_selected=tradeoffs,rejected=choices.rejections))
    print("selected",winner,passed,differences)
    if not passed:
        raise ValueError("Independent evaluation failed")


def select(item,reply):
    if "rail_check" in item and not item["rail_check"]["matched"]:
        raise ValueError("候选未通过所选边界采样检查")
    if type(reply.get("gap_mm")) not in (int,float) or abs(reply["gap_mm"]-item["peak"]["gap_mm"])>1e-6:
        raise ValueError("引用的间隙与候选不一致")
    return item

if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("--pid",type=int,required=True)
    parser.add_argument("--case",choices=("warp","parallel","crown"),required=True)
    parser.add_argument("--qwen-env",type=Path,required=True)
    args = parser.parse_args()
    run(args.pid,args.qwen_env,args.case)
