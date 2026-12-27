"""Version-bound adapter for preview, isolated patch construction and measured review."""
from math import dist
from itertools import combinations
from ai_cad.backends.catia.reader import digest
from ai_cad.backends.step.measure import faces,bind,match
from ai_cad.backends.step.quality import profile
from ai_cad.backends.step.comparison import evaluate,part_difference,shared_seam
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.patch_settings import settings
from ai_cad.operators.geometry.transition import preview
from ai_cad.workflow.nodes.patch import Patch
from ai_cad.workflow.dynamic.surface import compile_surface, local_samples, verify_focus
from .surface import callbacks


def read_patch(ops,rails,pieces,limit):
    path,rows = ops.exchange_result(pieces)
    sha = digest(path)
    shapes = list(faces(path))
    parts = []
    for row in rows:
        face,curves = bind(shapes,{str(i):e for i,e in enumerate(row["edges"])},length_ppm=3.)
        parts.append((face,{k:v[0] for k,v in curves.items()}))
    if digest(path)!=sha:
        raise ValueError("Exchange changed")
    checks = ([evaluate(rails,parts[0])] if pieces==1 else
              [evaluate({key:rail},part) for (key,rail),part in zip(rails.items(),parts,strict=True)])
    if pieces==2:
        excluded = [next(iter(c["assignment"].values())) for c in checks]
        checks.append(dict(internal=True,**shared_seam(*parts,excluded,limit)))
    worst = {k:max(c["peak"][k] for c in checks) for k in checks[0]["peak"]}
    return dict(peak=worst,edge_residual_mm=max(c["edge_residual_mm"] for c in checks),
                exchange=path.name,sha256=sha,checks=checks,perimeters=[row["edges"] for row in rows])


def citations(actual,expected):
    """CATIA three-point correspondence, reported independently from nearest distance."""
    def triple(e):
        return [e[name] for name in ("start_mm","middle_mm","end_mm")]
    def error(edge):
        points = triple(edge)
        return min(max(map(dist,triple(expected),order)) for order in (points,points[::-1]))
    return min(map(error,actual))


def patch_tools(ws,refs,rows,rails,*,transitions,limit,atomic=False):
    """Bind the pair once per task. Never expose host references as model parameters."""
    source = ws.source
    if len(refs)!=2 or len(rails)!=2 or len(rows)!=2 or len({r[0] for r in refs})!=2:
        raise ValueError("Expected a pair of distinct scoped supports")
    if any(r[0] not in ws.protected or row["id"]!=r[1] for r,row in zip(refs,rows)):
        raise ValueError("Unexpected rail scope")
    if not 0<limit<1 or len(transitions)!=2 or any(t not in (1,-1) for t in transitions):
        raise ValueError("Missing experiment settings")
    if not all(match(rail[1], row) for rail,row in zip(rails.values(),rows)):
        raise ValueError("Measured rails differ from construction edges")
    frames = [profile(*r) for r in rails.values()]
    scope = fingerprint(["surface-transition-v2",atomic,source.version,refs,frames,transitions,limit,str(ws.root)])

    def verify(task,args,history):
        if source.unavailable(task) or args["input_version"]!=source.version:
            raise ValueError("Incorrect task")
        source.verify()

    def evidence(args):
        return dict(status="observed",scope=scope,frames=frames,edges=rows,limit_mm=limit)

    def validate(task,args,history):
        verify(task,args,history)
        if not history or history[0]["tool"]!="cad.patch_evidence" or history[0]["result"].get("scope")!=scope:
            raise ValueError("Observe current rails first")
        spec = args.get("spec")
        if not isinstance(spec,dict) or spec!=(compile_surface(spec.get("steps")) if atomic else settings(spec.get("method"),spec)):
            raise ValueError("Unspecified or unsupported settings")
        if set(args)=={"spec","input_version","preview"}:
            if args["preview"]!=fingerprint([scope,spec]):
                raise ValueError("Settings differ from preview")
        elif atomic and set(args)=={"spec","input_version","focus"}:
            trials=[o["result"] for o in history if o["tool"]=="cad.patch_trial"]
            local=local_samples(trials[-1]["readback"].get("quality",{})) if trials else []
            if local:
                verify_focus(args["focus"],local)
            elif args["focus"] is not None:
                raise ValueError("No measurement to cite")
        elif atomic or set(args)!={"spec","input_version"}:
            raise ValueError("Unexpected settings")
        if any(o["tool"]=="cad.patch_trial" and o["args"]["spec"]==spec for o in history):
            raise ValueError("Repeated trial")

    def forecast(args):
        spec = args["spec"]
        tensions = spec.get("tensions")
        if atomic and spec["steps"][-1][1]=="blend":
            *_,a,b,_,t = spec["steps"][-1]
            labels = {k:x for k,op,x,*_ in spec["steps"] if op=="extract"}
            tensions = t if labels[a]=="A" else t[::-1]
        estimate = preview(*frames,tensions or [1.,1.])
        estimate["basis"] = "blend" if tensions else "unit_reference"
        return dict(status="observed",version_scope=source.version,preview=fingerprint([scope,spec]),
                    estimate=estimate,frames=frames)

    def expanded(cmd):
        spec = cmd["args"]["spec"]
        arguments = dict(a=refs[0],b=refs[1],**spec)
        if spec["method"] in ("plan","blend"):
            arguments["transitions"] = transitions
        return dict(cmd,tool=spec["method"],args=arguments)

    class Node:
        @staticmethod
        def build(ops,command,prior):
            return Patch.build(ops,expanded(command),prior)

        @staticmethod
        def inspect(ops,command,initial):
            report = Patch.inspect(ops,expanded(command),initial)
            report["surface"] = initial["surface"]
            report["spec"] = spec = command["args"]["spec"]
            report["correspondence_mm"] = [citations(report["result"]["edges"],e) for e in rows]
            if report["passed"]:
                try:
                    report["quality"] = quality = read_patch(ops,rails,spec.get("pieces",1),limit)
                except ValueError as exc:
                    report.update(passed=False,reason=str(exc))
                    return report
                report["seam"] = dict(max_deviation_mm=quality["edge_residual_mm"],
                                      passed=quality["edge_residual_mm"]<=limit,reason="edge_sample_limit")
                report["passed"] = report["seam"]["passed"]
            return report

    def comparison(args):
        surfaces = {}
        for record in args["_context"]["observations"]:
            if record["tool"]!="cad.patch_trial" or record["result"]["status"]!="trial_ready":
                continue
            artifact = record["result"]["artifact"]
            if artifact not in args["artifacts"]:
                continue
            _,receipt=ws.lookup(artifact)
            if record["result"]!=receipt:
                raise ValueError("Changed trial evidence")
            quality=receipt["readback"]["quality"]
            path=ws.root/quality["exchange"]
            if path.resolve().parent!=ws.root or digest(path)!=quality["sha256"]:
                raise ValueError("Changed STEP evidence")
            shapes=list(faces(path))
            surfaces[artifact]=[bind(shapes,{str(i):e for i,e in enumerate(edges)},length_ppm=3.)[0]
                                for edges in quality["perimeters"]]
            if digest(path)!=quality["sha256"]:
                raise ValueError("Changed STEP evidence")
        if set(surfaces)!=set(args["artifacts"]):
            raise ValueError("Missing geometry")
        return dict(status="observed",differences=[dict(pair=[a,b],**part_difference(surfaces[a],surfaces[b]))
                    for a,b in combinations(surfaces,2)])

    def validate_compare(task,args,history):
        verify(task,args,history)
        current=[o["result"]["artifact"] for o in history
                 if o["tool"]=="cad.patch_trial" and o["result"]["status"]=="trial_ready"]
        if not current or args.get("artifacts")!=current or set(args)!={"artifacts","input_version"}:
            raise ValueError("Expected all current trials")

    def nominate(task,args,history):
        verify(task,args,history)
        if not history or history[-1]["tool"]!="cad.patch_compare" or history[-1]["result"]["status"]!="observed":
            raise ValueError("Compare current candidates first")
        eligible = []
        for record in history:
            if record["tool"]!="cad.patch_trial":
                continue
            receipt = record["result"]
            if receipt["status"]!="trial_ready":
                continue
            _,actual = ws.lookup(receipt["artifact"])
            if actual!=receipt:
                raise ValueError("Trial changed")
            eligible.append(receipt["artifact"])
        if set(args)!={"input_version","candidate"} or args["candidate"] not in eligible:
            raise ValueError("Expected verified candidate")

    apply,query = callbacks(ws,Node)
    def tool(name,desc,**kwargs):
        return Tool(name,"cad",desc,version=scope,**kwargs)
    return (
        Binding(tool("cad.patch_evidence","读取绑定支撑面及边界微分量"),evidence,validate=verify,unavailable=source.unavailable),
        Binding(tool("cad.patch_compare","比较候选面内偏差",kind="composite",inputs=("artifacts:observed_ids",)),
                comparison,validate=validate_compare,contextual=True,unavailable=source.unavailable),
        Binding(tool("cad.patch_preview","预览已选边界上的横截面形状",inputs=(("spec:patch","focus:station") if atomic else ("spec:patch",)),
                     outputs=("preview:observed_id",)),forecast,validate=validate,unavailable=source.unavailable),
        Binding(tool("cad.patch_trial","在独立副本试算曲面并读回",writes=True,kind="composite",
                     inputs=("spec:patch","preview:observed_id"),outputs=("artifact:observed_id",)),
                apply,validate=validate,query=query,unavailable=source.unavailable,
                planned_trial=True,roles=ws.protected,trial_preview="cad.patch_preview",report_root=str(ws.root)),
        Binding(tool("cad.patch_nominate","核对并提请审阅本轮候选",inputs=("candidate:observed_id",)),
                lambda args:dict(status="observed",candidate=args["candidate"]),validate=nominate,
                unavailable=source.unavailable))
