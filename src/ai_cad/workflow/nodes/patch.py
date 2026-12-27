"""Build one isolated patch. Preserve all protected input features on readback."""
from ai_cad.workflow.dynamic.surface import construct
from math import dist,isclose
from ai_cad.operators.geometry.construction import same_surface
from ai_cad.operators.geometry.protection import compare_protected


def guided(ops,a,b,ratio,pieces):
    if (type(ratio) not in (int,float) or not 0<ratio<1
            or type(pieces) is not int or pieces not in (1,2)):
        raise ValueError("Invalid section ratio or patch count")
    alignment = ops.rails(a,b)
    for i in range(5):
        ops.point_at("left",i/4,False,f"a{i}")
        ops.point_at("right",i/4,alignment<0,f"b{i}")
        ops.between(f"a{i}",f"b{i}",ratio,f"m{i}")
    ops.spline([f"m{i}" for i in range(5)],"middle")
    sections = [("left",1),("middle",1),("right",alignment)]
    for j in range(pieces):
        letters = "amb" if pieces==1 else ("am","mb")[j]
        guides = []
        for i in (0,4):
            label = f"guide{j}_{i}"
            ops.spline([k+str(i) for k in letters],label)
            guides.append(label)
        ops.loft(sections if pieces==1 else sections[j:j+2],guides,
                 "" if pieces==1 else f"sheet{j}")
    if pieces==2:
        ops.stitch(["sheet0","sheet1"])


class Patch:
    @staticmethod
    def build(ops,command,prior):
        before = ops.protected()
        args = command["args"]
        if command["tool"]=="plan":
            construct(ops,args,[args["a"],args["b"]],args["transitions"])
        elif command["tool"]=="loft":
            ops.bridge(args["a"],args["b"],1)
        elif command["tool"]=="guided":
            guided(ops,args["a"],args["b"],args["ratio"],args["pieces"])
        elif command["tool"]=="blend":
            ops.blend(args["a"],args["b"],args["continuity"],args["tensions"],args["transitions"])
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
        settings = {}
        verified = True
        if command["tool"]=="plan" and command["args"]["steps"][-1][1]=="blend":
            *_,a,b,order,tensions = command["args"]["steps"][-1]
            sides = {k:int(t=="B") for k,op,t,*_ in command["args"]["steps"] if op=="extract"}
            command = dict(tool="blend",args=dict(continuity=order,tensions=tensions,
                transitions=[command["args"]["transitions"][sides[c]] for c in (a,b)]))
        if command["tool"]=="blend":
            settings = ops.blend_settings()
            verified = all(all(isclose(a,b,abs_tol=1e-8) for a,b in zip(values,command["args"][k],strict=True))
                           for k,values in settings.items())
        return dict(passed=kept and verified and same_surface(initial["surface"],actual) and len(actual["faces"])==command["args"].get("pieces",1),
                    result=actual,protected=kept,settings=settings)
