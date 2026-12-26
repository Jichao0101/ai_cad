"""Controller-level test against a controlled document with an analytic reference."""
from argparse import ArgumentParser
import json
from math import isclose
from pathlib import Path
from uuid import uuid4

from ai_cad.backends.catia.reader import Source, digest
from ai_cad.operators.geometry.roles import Role
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.geometry import geometry
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding


def close(value, target):
    if not isclose(value, target, abs_tol=1e-6, rel_tol=1e-9):
        raise ValueError(f"Analytic reference mismatch: {value} vs {target}")


def check(observations):
    fold, gap, seam = [o["result"] for o in observations]
    if not all(row["status"] == "observed" for row in (fold, gap, seam)):
        raise ValueError("Missing V5 observations")
    faces, edges = fold["faces"], fold["edges"]
    free = [e for e in edges if e["kind"] == "free"]
    joint = [e for e in edges if e["kind"] == "shared"]
    if (len(faces), len(edges), len(free), len(joint)) != (2, 7, 6, 1):
        raise ValueError("Expected two joined rectangles")
    if set(joint[0]["faces"]) != {face["id"] for face in faces}:
        raise ValueError("Shared edge is not incident to both faces")
    for measured, expected in zip(sorted(f["area_mm2"] for f in faces), (300., 800.)):
        close(measured, expected)
    close(sum(e["length_mm"] for e in free), 150.)
    close(joint[0]["length_mm"], 20.)
    positions = [joint[0][k] for k in ("start_mm", "middle_mm", "end_mm")]
    for (x, y, z), expected in zip(sorted(positions, key=lambda p: p[1]), (0., 10., 20.)):
        close(x, 40.)
        close(z, 0.)
        close(y, expected)
    close(gap["minimum_mm"], 5.)
    close(gap["delta_mm"][2], 5.)
    close(seam["minimum_mm"], 0.)
    close(seam["first_mm"][0], 40.)
    close(seam["first_mm"][2], 0.)


def scenario(request):
    actions = [("cad.topology", {"surface": "fold"}),
               ("cad.distance", {"first": "floor", "second": "roof"}),
               ("cad.distance", {"first": "floor", "second": "side"})]
    n = len(request["observations"])
    if n == len(actions):
        return {"finish": "Controlled measurements only"}
    name, args = actions[n]
    return {"tool": name, "args": args}


def observe(path, pid, exe, mode="single"):
    source = Source(pid, exe, "sheet", path, digest(path),
                    tuple(Role(s.lower(), s, ("SheetGeometry",)) for s in ("Fold", "Floor", "Roof", "Side")))
    target = path.parent / f"observation-{uuid4().hex}"
    plan = [{"id": "Fold", "tool": "cad.topology", "args": {"surface": "fold"}, "expect": "edges"},
            {"id": "Gap", "tool": "cad.distance", "args": {"first": "floor", "second": "roof"},
             "expect": "minimum_mm"},
            {"id": "Seam", "tool": "cad.distance", "args": {"first": "floor", "second": "side"},
             "expect": "minimum_mm"}]
    calls = []

    def choose(request):
        calls.append(len(request["observations"]))
        if mode == "single":
            return scenario(request)
        if request["observations"]:
            return {"finish": "Controlled measurements only"}
        if mode == "dynamic":
            return {"plan": plan}
        return {"tool": "sheet.inspect", "args": {}}

    model = Binding(Tool("model.decide", "model", "controlled test sequence"), choose)
    bindings = [model, *geometry(source)]
    if mode == "workflow":
        bindings.append(Binding(Tool("sheet.inspect", "cad", "Controlled sheet checks",
                                     kind="workflow", version="sheet-v1"), None,
                                recipe=json.dumps(plan), measured_at=("controlled:267cba6",)))
    app = assemble(*bindings, root=target)
    scope = frozenset(b.tool.name for b in bindings)
    run = app.create(Task("Measure folded sheet", source.version, scope, 4, str(pid), source.document))
    print("evidence", target.name, run, flush=True)
    catalog = [app.describe(run, name) for name in sorted(scope) if name.startswith("cad.")]
    if not all(item["available"] for item in catalog):
        raise RuntimeError([item["reason"] for item in catalog])
    view = app.advance(run)
    report = {"mode": mode, "decision_points": calls, "catalog": catalog, "task": view, "trace": app.trace(run), "pid": pid}
    (target / "readback.json").write_text(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2),
                                         encoding="utf8")
    if view["outcome"] != "review":
        raise ValueError("Measurement sequence did not finish")
    check(view["observations"])
    if calls != ([0, 1, 2, 3] if mode == "single" else [0, 3]) or view["remaining"] != 1:
        raise AssertionError("Unexpected scheduling or budget")
    source.verify()
    print("Verified 2 faces, 6 free edges, one shared edge, 5 mm gap and 0 mm contact")


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("file", type=Path)
    p.add_argument("--mode", choices=("single", "dynamic", "workflow"), default="single")
    p.add_argument("--pid", type=int, required=True)
    p.add_argument("--exe", type=Path, required=True)
    args = p.parse_args()
    observe(args.file.resolve(), args.pid, args.exe, args.mode)
