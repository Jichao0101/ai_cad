"""Rotated synthetic evidence, separate from customer data and production decisions."""
from argparse import ArgumentParser
from dataclasses import asdict
from math import dist
from pathlib import Path
import stat
from uuid import uuid4

from ai_cad.backends.catia.reader import Source, digest
from ai_cad.backends.catia.session import connect
from ai_cad.backends.knowledge.rules import Rule, Scope
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.geometry import geometry, half_context
from ai_cad.bootstrap.knowledge import knowledge
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.domain.steering_wheel.half import HalfScope
from ai_cad.operators.geometry.roles import Role
from tools.evaluation.frozen import exclusive


PATCHES = {"l1": (8, 12, 20, 4), "r1": (-12, -8, 20, 4),
           "l2": (18, 22, -24, 4), "r2": (-22, -18, -24, 4),
           "u": (30, 40, -5, 10), "q": (-30, -5, -5, 10),
           "v": (-40, -30, -5, 10), "w": (5, 30, -5, 10)}
SCOPE = HalfScope("rotated synthetic fixture only", .001, (("l1", "r1"), ("l2", "r2")),
                  ("u", "q", "v", "w"), ())


def point(u, v):
    return (70 + .6*u - .8*v, -35 + .8*u + .6*v, 8.)


def generate(pid, exe, path, *, patches=PATCHES, position=point, direction_xyz=(-.8, .6, 0.)):
    app = connect(pid, exe)
    doc = app.Documents.Add("Part")
    part = doc.Part
    group = part.HybridBodies.Add()
    group.Name = "SheetGeometry"
    factory = part.HybridShapeFactory
    ref = part.CreateReferenceFromObject

    def append(shape, name):
        group.AppendHybridShape(shape)
        shape.Name = name
        part.UpdateObject(shape)
        return shape

    for name, (a, b, v, width) in patches.items():
        p = append(factory.AddNewPointCoord(*position(a, v)), name + "_start")
        q = append(factory.AddNewPointCoord(*position(b, v)), name + "_end")
        line = append(factory.AddNewLinePtPt(ref(p), ref(q)), name + "_rail")
        direction = factory.AddNewDirectionByCoord(*direction_xyz)
        append(factory.AddNewExtrude(ref(line), float(width), 0., direction), name)
    part.Update()
    if path.exists() or app.ActiveDocument.Name != doc.Name:
        raise RuntimeError("Document or destination changed")
    doc.SaveAs(str(path))
    if not doc.Saved or Path(doc.FullName).resolve() != path:
        raise RuntimeError("Inspect saved fixture before continuing")
    doc.Close()
    path.chmod(stat.S_IREAD)


def controlled(request):
    rows = request["observations"]
    if not rows:
        return {"tool": "knowledge.lookup", "args": {"topic": "foam.interface"}}
    if rows[-1]["tool"] == "knowledge.lookup":
        return {"plan": [{"id": "scan"+str(i), "tool": "cad.topology",
                          "args": {"surface": role}, "expect": "edges"}
                         for i, role in enumerate(SCOPE.roles)]}
    if rows[-1]["tool"] == "cad.topology":
        return {"tool": "evidence.half", "args": {}}
    return {"finish": "只读检查结束，候选边界待审阅。"}


def check(result):
    if (result.get("decision") != "candidate" or dist(result["normal_toward_left"], [.6, .8, 0]) > 1e-6
            or abs(result["offset_mm"] - 14) > .001):
        raise ValueError("Plane mismatch: " + str(result.get("reason")))
    for side, spoke, rim, midpoint in (("left", "w", "u", [88, -11, 8]), ("right", "q", "v", [52, -59, 8])):
        row = result[side]
        if (row["spoke"] != spoke or row["rim"] != rim or abs(row["station_mm"]-30) > .001
                or dist(row["point_mm"], midpoint) > .001):
            raise ValueError("Incorrect association")


def main():
    parser = ArgumentParser()
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--input", type=Path)
    args = parser.parse_args()
    folder = Path("runs/p6-evaluation").resolve() / uuid4().hex
    folder.mkdir(parents=True)
    print(folder, flush=True)
    path = folder / ("half-" + uuid4().hex + ".CATPart")
    if args.input:
        path = args.input.resolve(strict=True)
        if (not path.is_relative_to(folder.parent) or not path.match("half-*.CATPart")
                or path.stat().st_mode & stat.S_IWRITE):
            raise ValueError("Expected a read-only test fixture")
    else:
        generate(args.pid, args.exe, path)
    source = Source(args.pid, args.exe, "sheet", path, digest(path),
                    tuple(Role(k, k, ("SheetGeometry",)) for k in SCOPE.roles))
    scope = Scope("synthetic-half", "foam", "1")
    rules = knowledge(scope, (Rule("cut", "foam.interface", scope, "clarification", "fixture", "1",
                                   "合成试件内侧辐条与外侧轮圈相接", "inner_spoke_outer_rim"),))
    model = Binding(Tool("model.decide", "model", "controlled half trial"), controlled)
    bindings = (model, rules, next(b for b in geometry(source) if b.tool.name == "cad.topology"),
                half_context(source, SCOPE, rules))
    revision = fingerprint([digest(Path(__file__)), source.version, bindings[-1].tool.version])
    app = assemble(*bindings, root=folder / "run", revision=revision)
    run = app.create(Task("合成半模只读观察", source.version, frozenset(b.tool.name for b in bindings),
                          30, str(args.pid), source.document))
    view = app.advance(run)
    exclusive(folder / "readback.json", dict(task=run, state=view, controlled=True, scope=asdict(SCOPE),
                                              fixture=path.name, version=source.version))
    source.verify()
    rows = view["observations"]
    if view["outcome"] != "review" or not rows or rows[-1]["tool"] != "evidence.half":
        raise ValueError("Incomplete trial: " + view["outcome"])
    result = rows[-1]["result"]
    check(result)
    print(run, result["normal_toward_left"], result["offset_mm"], result["left"]["station_mm"])


if __name__ == "__main__":
    main()
