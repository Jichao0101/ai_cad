"""Typed local construction graph. A plan has one isolated, measurable CAD effect."""
from math import isfinite
import re

from ai_cad.operators.geometry.patch_settings import settings


def compile_surface(plan):
    """Resolve only earlier local outputs. Canonical names prevent alias-only retries."""
    if type(plan) is not list or not 3 <= len(plan) <= 24:
        raise ValueError("Expected 3..24 construction rows")
    names, kinds, ends, deps, origins = {}, {}, {}, {}, {}
    rows = []
    points_on = {}

    def require(cond, message):
        if not cond:
            raise ValueError(f"row {len(rows)+1}: {message}")

    def ref(x, kind):
        require(type(x) is str and x in names and kinds[names[x]] == kind, f"expected preceding {kind}: {x}")
        used.add(names[x])
        return names[x]

    def refs(items, kind, lo, hi):
        require(type(items) is list and lo <= len(items) <= hi, f"expected {lo}..{hi} {kind} references")
        result = [ref(x,kind) for x in items]
        require(len(result)==len(set(result)), "repeated reference")
        return result

    def fraction(x):
        require(type(x) in (int,float) and 0<=x<=1 and isfinite(x), "expected ratio 0..1")
        return round(float(x),6)

    for row in plan:
        require(type(row) is list and len(row)>=3, "expected [id,operation,...]")
        label, op, *args = row
        require(type(label) is str and re.fullmatch("[a-zA-Z][a-zA-Z0-9_]{0,30}",label)
                and label not in ("A","B") and label not in names, "invalid or duplicate id")
        key = f"v{len(rows)}"
        used = set()
        kind = "curve"
        match (op,args):
            case ("extract",[side]):
                require(side in ("A","B") and side not in origins.values(),"expected distinct A or B")
                origins[key] = side
                ends[key] = ((side,0.),(side,1.))
                values = [side]
            case ("point",[curve,t]):
                kind = "point"
                c = ref(curve,"curve")
                t = fraction(t)
                ends[key] = ends[c][int(t)] if t in (0,1) else (c,t)
                points_on.setdefault(c,set()).add(ends[key])
                values = [c,t]
            case ("between",[a,b,t]):
                kind = "point"
                x,y = ref(a,"point"),ref(b,"point")
                t = fraction(t)
                require(ends[x]!=ends[y] and 0<t<1,"distinct points and interior ratio required")
                ends[key] = (key,t)
                values = [x,y,t]
            case ("spline",[points]):
                pts = refs(points,"point",2,12)
                require(len({ends[p] for p in pts})==len(pts),"coincident spline points")
                ends[key] = (ends[pts[0]],ends[pts[-1]])
                points_on[key] = {ends[p] for p in pts}
                values = [pts]
            case ("loft",[sections,guides]):
                kind = "surface"
                sect = refs(sections,"curve",2,8)
                rails = refs(guides,"curve",0,2)
                require(not set(sect).intersection(rails),"guide used as section")
                for g in rails:
                    require(all(any(e in ends[g] for e in ends[s]) for s in (sect[0],sect[-1])),
                            "each guide must connect first and last section endpoints")
                    require(all(set(ends[s]) & points_on.get(g,set()) for s in sect[1:-1]),
                            "guide missing intermediate section endpoint")
                if len(rails)==2:
                    require(not (set(ends[rails[0]]) & set(ends[rails[1]])), "guides share endpoints")
                values = [sect,rails]
            case ("blend",[a,b,order,tensions]):
                kind = "surface"
                x,y = ref(a,"curve"),ref(b,"curve")
                require({origins.get(x),origins.get(y)}=={"A","B"},"blend needs two extracted supports")
                opts = settings("blend",dict(continuity=order,tensions=tensions))
                values = [x,y,order,opts["tensions"]]
            case ("fill",[curves]):
                kind = "surface"
                loop = refs(curves,"curve",3,8)
                vertices = [p for c in loop for p in ends[c]]
                require(all(vertices.count(v)==2 for v in vertices) and
                        all(len(set(ends[a]) & set(ends[b]))==1 for a,b in zip(loop,loop[1:]+loop[:1])),
                        "fill requires one ordered closed perimeter")
                values = [loop]
            case ("join",[a,b]):
                require(len(rows)==len(plan)-1,"join must terminate the plan")
                kind = "surface"
                x,y = refs([a,b],"surface",2,2)
                require(len(deps[x]&deps[y])==1,"two sheets must share one construction curve")
                values = [x,y]
            case _:
                raise ValueError(f"Invalid surface operation or arity at row {len(rows)+1}")
        names[label],kinds[key],deps[key] = key,kind,used
        rows.append([key,op,*values])

    require(kind=="surface" and set(origins.values())=={"A","B"}, "output must span both supports")
    needed = {key}
    for k,*_ in reversed(rows):
        if k in needed:
            needed.update(deps[k])
    require(len(needed)==len(rows),"unused construction")
    sheets = [r for r in rows if kinds[r[0]]=="surface" and r[1]!="join"]
    if len(sheets)==2:
        require(all(sum(v in deps[r[0]] for r in sheets)==1 for v in origins),
                "each sheet must bind a different measured boundary")
        require(all(r[1]=="loft" for r in sheets),"only loft intermediates support readback")
        require(all(sum(v in deps[r[0]] for v in origins)==1 for r in sheets),
                "each sheet needs its own outer support")
    return dict(method="plan",steps=rows,pieces=len(sheets))


def construct(ops, spec, references, transitions):
    """Run a validated graph without passing user strings to COM dispatch."""
    sides, signs = {}, {}
    sheets = []
    for key,op,*args in spec["steps"]:
        if op=="extract":
            side = int(args[0]=="B")
            sides[key] = side
            signs[key] = ops.extract_local(*references[side],key)
        elif op=="point":
            curve,t = args
            ops.point_at(curve,t,signs.get(curve,1)<0,key)
        elif op=="between":
            ops.between(*args,key)
        elif op=="spline":
            ops.spline(*args,key)
        elif op=="loft":
            sections,guides = args
            label = ""
            if spec["pieces"]==2:
                label = "sheet"+str(next(sides[c] for c in sections+guides if c in sides))
                sheets.append(label)
            ops.loft([(c,signs.get(c,1)) for c in sections],guides,label)
        elif op=="join":
            ops.stitch(sheets)
        elif op=="fill":
            ops.fill_curves(*args)
        elif op=="blend":
            a,b,order,tensions = args
            ops.local_blend([a,b],[references[sides[c]][0] for c in (a,b)],signs[a]*signs[b],
                            order,tensions,[transitions[sides[c]] for c in (a,b)])
        else:
            raise ValueError("Unknown construction command")



def local_samples(quality):
    local = []
    for check in quality.get("checks",[]):
        seams = {"internal":check} if check.get("internal") else check["details"]
        for label,seam in seams.items():
            local.append(dict(edge=label,stations=[
                dict(id=f"{label}-{i+1}",t=round((i+.5)/len(seam["samples"]),4),xyz=frame["position_mm"],**sample)
                for i,(frame,sample) in enumerate(zip(seam["left"],seam["samples"],strict=True))]))
    return local


def verify_focus(citation, local):
    if isinstance(citation,list) and len(citation)==2:
        identifier,metric=citation
        if metric in ("normal_deg","gap_mm","curvature_jump_per_mm"):
            for row in local:
                for station in row["stations"]:
                    if station["id"]==identifier:
                        return [row["edge"],station["t"],metric,station[metric]]
    raise ValueError("focus must identify a station from the previous measurement")


def revise(history,keep,rows):
    """Resolve only explicit prior output IDs, with no repair of model-generated operands."""
    prior = history[-1]["settings"]["steps"] if history else []
    if type(keep) is not int or keep<0 or (keep and keep>=len(prior)):
        raise ValueError("Invalid retained prefix length")
    if not isinstance(rows,list) or not rows or not all(isinstance(row,list) for row in rows):
        raise ValueError("steps must be a non-empty array of operation rows")
    return compile_surface(prior[:keep]+rows)
