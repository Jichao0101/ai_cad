"""Local perimeter-only reconstruction in private V5 copies. No model or network."""
from argparse import ArgumentParser
import json
from itertools import permutations
from math import dist
from pathlib import Path
from uuid import uuid4

from ai_cad.backends.catia.reader import Source
from ai_cad.backends.catia.workspace import Workspace
from ai_cad.bootstrap.surface import callbacks
from ai_cad.operators.geometry.construction import free_loop, same_boundary, same_surface
from ai_cad.operators.geometry.protection import compare_protected
from ai_cad.operators.geometry.roles import Role


def deviation(expected, actual):
    """Minimize the worst three-sample mismatch over all four-edge pairings."""
    if len(expected) != 4 or len(actual) != 4:
        return {"edge_count": len(actual)}
    def pair(a,b):
        ends = min(max(dist(a["start_mm"],b[i]),dist(a["end_mm"],b[j]))
                   for i,j in (("start_mm","end_mm"),("end_mm","start_mm")))
        return max(ends,dist(a["middle_mm"],b["middle_mm"])), abs(a["length_mm"]-b["length_mm"])
    def errors(order):
        rows = [pair(a,b) for a,b in zip(expected,order)]
        return tuple(map(max,zip(*rows)))
    point,length = min(map(errors,permutations(actual)))
    return dict(edge_count=4, max_sample_mm=point, max_length_delta_mm=length)


class PerimeterTrial:
    @staticmethod
    def build(ops, command, prior):
        original = ops.protected()
        row = original["patch"]
        if len(row["faces"]) != 1 or len(row["edges"]) != 4:
            raise ValueError("Outside the four-edge fixture")
        loop = free_loop(row, [edge["id"] for edge in row["edges"]])
        if command["tool"]=="masked":
            labels = []
            for i,e in enumerate(loop):
                labels.append("border"+str(i))
                ops.detached_edge("patch",e["id"],labels[-1])
            ops.fill_curves(labels)
            # No interior reference or support supplied to the construction above.
            coords = [e[k][0] for e in loop for k in ("start_mm","middle_mm","end_mm")]
            offsets = [min(coords)+r*(max(coords)-min(coords)) for r in (.35,.5,.65)]
            distances = [ops.section_distances("patch","X",x,i) for i,x in enumerate(offsets)]
            return dict(original=original,surface=ops.measure(),sections=distances,offsets=offsets)
        ops.fill(["patch"], [edge["id"] for edge in loop])
        return dict(original=original, surface=ops.measure())

    @staticmethod
    def inspect(ops, command, initial):
        original = initial["original"]
        expected = original["patch"]
        result = ops.result()
        kept = compare_protected(original, ops.protected())["patch"]["passed"]
        consistent = same_surface(initial["surface"], result)
        boundary = same_boundary(expected["edges"], result["edges"])
        return dict(sections_mm=initial.get("sections"),passed=kept and consistent and boundary and len(result["faces"]) == 1,
                    deviations=deviation(expected["edges"], result["edges"]),
                    protected=kept, consistent=consistent, sampled_boundary=boundary,
                    area_original_mm2=expected["area_mm2"], area_fill_mm2=result["area_mm2"],
                    center_difference_mm=dist(expected["center_mm"], result["center_mm"]),
                    customer_acceptance="pending")


def run(pid, case, review=None, masked=False):
    path = Path("runs/p0-evaluation").resolve() / f"case-{case:02}.CATPart"
    info = json.loads(path.with_suffix(".json").read_text(encoding="utf-8-sig"))
    group = info["groups"][0]
    child = group["children"][0]
    if (group["name"], child["name"]) != ("输入", "方向盘A面集合"):
        raise ValueError("Unexpected fixture")
    role = Role("patch", child["features"][0]["name"], (group["name"], child["name"]))
    src = Source(pid, Path("D:/catia/win_b64/code/bin/CNEXT.exe"), path.name,
                 path, info["sha256"], (role,))
    src.verify()
    base = Path("runs/perimeter").resolve()
    if review:
        from ai_cad.backends.catia.construction import created
        from ai_cad.backends.catia.geometry import topology
        from ai_cad.backends.catia.inventory import open_readonly
        from ai_cad.backends.catia.session import connect
        from uuid import UUID
        root = base / UUID(review).hex
        if root.resolve() != root:
            raise ValueError("Unexpected review location")
        candidate, = root.glob("*.CATPart")
        ws = Workspace(src,root,("patch",))
        path, receipt = ws.lookup(candidate.stem)
        expected = receipt["before_save"]["original"]["patch"]["edges"]
        with open_readonly(connect(pid,src.exe),path) as doc:
            row = topology(doc,created(doc,candidate.stem))
        ws.lookup(candidate.stem)
        src.verify()
        report = dict(version=receipt["version"],**deviation(expected,row["edges"]))
        with (root / ("comparison-"+uuid4().hex+".json")).open("x") as stream:
            json.dump(report,stream)
        print(report)
        return
    root = base / uuid4().hex
    root.mkdir(parents=True)
    print(root, flush=True)
    ws = Workspace(src, root, ("patch",))
    apply, _ = callbacks(ws, PerimeterTrial)
    receipt = apply(dict(operation_id=root.name+":0", session=str(pid), document=src.document,
                         tool="masked" if masked else "cad.fill", args=dict(input_version=src.version, feature=role.feature)))
    ws.lookup(receipt["artifact"])
    src.verify()
    print(receipt["readback"])
    if not receipt["readback"]["passed"]:
        raise RuntimeError("Check sampled perimeter and isolated artifact")


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("--pid", type=int, required=True)
    p.add_argument("--case", type=int, choices=(3, 4), required=True)
    p.add_argument("--review")
    p.add_argument("--masked",action="store_true")
    options = p.parse_args()
    run(options.pid, options.case, options.review, options.masked)
