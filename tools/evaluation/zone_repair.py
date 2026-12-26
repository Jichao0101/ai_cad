"""Controlled development trial. Use a reviewed synthetic release, never a holdout."""
from argparse import ArgumentParser
from dataclasses import asdict
import json
from pathlib import Path
from uuid import uuid4

from ai_cad.backends.catia.construction import feature, created, name
from ai_cad.backends.catia.geometry import signature, topology
from ai_cad.backends.catia.inventory import objects, group, open_readonly
from ai_cad.backends.catia.reader import Source, digest, _serial
from ai_cad.backends.catia.session import connect
from ai_cad.backends.catia.workspace import Workspace
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.construction import construction, boundary_check
from ai_cad.bootstrap.geometry import geometry, opening_context
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.construction import same_boundary, same_surface
from ai_cad.operators.geometry.inspection import scoped_inspections
from ai_cad.operators.geometry.protection import compare_protected
from ai_cad.operators.geometry.roles import Role
from ai_cad.operators.geometry.zone import ZoneRule
from .frozen import checked_knowledge, check_retrieval, code_identity, exclusive
from .regions import evaluate


def controlled(request, source, permit, stitch):
    history = request["observations"]
    if not history:
        return {"plan": [{"id": "rule"+str(i), "tool": "knowledge.lookup", "args": {"topic": topic},
                          "expect": "decision"} for i, (topic, _) in enumerate(permit.zones)]}
    last = history[-1]
    if stitch and last["tool"] == "cad.fill" and last["result"]["status"] == "trial_ready":
        return {"tool": "cad.stitch", "args": {"surface": permit.region, "parent": last["result"]["artifact"]}}
    if last["tool"] in ("cad.fill", "cad.stitch"):
        return {"finish": "区域试算结束，查看独立复核结果。"}
    if last["result"]["status"] != "observed":
        return {"clarify": "缺少区域依据或边界读数。"}
    if last["tool"] == "knowledge.lookup":
        return {"plan": [{"id": "observe"+str(i), "tool": "cad.topology",
                          "args": {"surface": r.role}, "expect": "edges"} for i, r in enumerate(source.roles)]}
    if last["tool"] == "cad.topology":
        return {"tool": "evidence.openings", "args": {}}
    if last["tool"] == "evidence.openings":
        try:
            edges = permit.select(history, source.version, source.document)
        except ValueError:
            return {"clarify": "当前可修改区域没有唯一且依据充分的缺面。"}
        return {"plan": [
            {"id": "trace", "tool": "cad.boundary", "args": {"edges": edges}, "expect": "closure"},
            {"id": "patch", "tool": "cad.fill", "expect": "artifact",
             "args": {"surface": permit.region, "edges": {"from": "trace", "field": "ordered"}}}]}
    return {"clarify": "尚未确认闭环。"}


def independent_audit(workspace, receipt, parent=None, *, sections=False):
    """Reopen both documents, remeasure all source roles and locate the one added feature."""
    source = workspace.source
    key = receipt["artifact"]
    if workspace.lookup(key)[1] != receipt:
        raise ValueError("Mismatched candidate receipt")
    path, _ = workspace.paths(key)
    joined = None
    if parent and (workspace.lookup(parent["artifact"])[1] != parent or receipt["parent_version"] != parent["version"]):
        raise ValueError("Unexpected fill parent")
    snapshots = []
    with _serial:
        source.verify()
        for item in (source.copy, path):
            with open_readonly(connect(source.pid, source.exe), item) as doc:
                rows = {}
                for role in workspace.protected:
                    obj = feature(source, doc, role)
                    rows[role] = {**signature(doc, obj), **topology(doc, obj)}
                groups = [group(g) for g in objects(doc.Part.HybridBodies)]
                snapshots.append((rows, groups, doc.Part.Bodies.Count))
                if item == path:
                    if parent:
                        obj = created(doc, key)
                        joined = {**signature(doc, obj), **topology(doc, obj)}
                    patch = created(doc, parent["artifact"] if parent else key)
                    addition = {**signature(doc, patch), **topology(doc, patch)}
        source.verify()
    if digest(path) != receipt["version"]:
        raise ValueError("Candidate changed during audit")
    (before, old, count), (after, new, current) = snapshots
    keys = [parent["artifact"], key] if parent else [key]
    if count != current or new[:-len(keys)] != old:
        raise ValueError("Original groups changed")
    for record, expected in zip(new[-len(keys):], keys, strict=True):
        label = name(expected)
        if sections and [o["type"] for o in record["features"]] != [
                "HybridShapeExtract", "HybridShapeExtract", "HybridShapeLoft"]:
            raise ValueError("Unexpected section or loft type")
        names = [label+"_section1", label+"_section2", label] if sections else [label]
        if (record["name"] != name(expected) or record["children"]
                or [o["name"] for o in record["features"]] != names):
            raise ValueError("Unexpected feature change")
    return before, compare_protected(before, after), addition, joined


def score(root, folder, workspace, history, run):
    source, permit = workspace.source, workspace.seam
    receipt = history[-1]["result"]
    parent = history[-2]["result"] if history[-1]["tool"] == "cad.stitch" else None
    before, protection, patch, joined = independent_audit(workspace, receipt, parent)
    labels = root / "answers/labels.json"
    if digest(labels) != "c28b9d034aa7401df1ff1b13ed47e072ef4f73ccbbb348e572e896d90fa26e56":
        raise ValueError("Expected the original synthetic annotations")
    ref, = json.loads(labels.read_text(encoding="utf8"))["cases"]
    # Compare the new surface against independently located analytical input boundaries.
    edges = {e["id"]: e for row in before.values() for e in row["edges"]}
    matched = [region["id"] for region in ref["regions"] if region["edges"] and
               same_boundary([edges[k] for k in region["edges"]], patch["edges"])]
    if joined:
        seams = [e for e in joined["edges"] if e["kind"] == "shared"]
        if (len(joined["faces"]) != 5 or not same_boundary(seams, patch["edges"])
                or not same_surface(joined, {"area_mm2": 1400., "center_mm": [20., 10., 0.]})
                or any(len(set(edge["faces"])) != 2 for edge in seams)):
            raise ValueError("Independent assembly checks failed")
    changed = set(matched if len(matched) == 1 else ["outside"])
    changed.update(k[0].upper() for k, item in protection.items() if not item["passed"])
    observed, = [o["result"] for o in history if o["tool"] == "evidence.openings"]
    base = dict(run=run, case="frame", input_version=source.version)
    audit = dict(base, checked=sorted(set("ABCD") | changed), changed=sorted(changed),
                 evidence="Independent readback of both CATParts, role topology and added patch")
    inspections = scoped_inspections(observed, history, permit.edition, dict(permit.zones))
    result = evaluate(dict(base, geometry=observed, inspections=inspections, observation_complete=True), ref, audit)
    shape_ok = same_surface(patch, {"area_mm2": 800., "center_mm": [20., 10., 0.]})
    exclusive(folder / "independent.json", dict(result, measurements=audit, patch=patch, joined=joined, shape_ok=shape_ok,
              protection=protection, inspections=inspections, candidate=receipt["version"]))
    if (result["status"] != "pending" or changed != {"A"} or not shape_ok or not receipt["readback"]["passed"]
            or not all(item["passed"] for item in protection.values())
            or [r["detection"] for r in result["regions"]] != ["hit", "preserved", "review", "no_alarm"]):
        raise ValueError("Check regional results")
    print("changed", sorted(changed), "protected", len(protection), result["status"], flush=True)


def exercise(root, pid, exe, stitch=False):
    release = root / "release.json"
    if digest(release) != "4328324dc62adacaba8f9e210f0ee90b3386ace4da274fec5b008757cc0c4923":
        raise ValueError("Use the registered synthetic development release")
    spec = json.loads(release.read_text(encoding="utf8"))
    item, = spec["releases"]
    source = Source(pid, exe, "surface", root / "inputs" / item["relative_file"], item["input_hash"],
                    tuple(Role(r["role"], r["feature"], tuple(r["groups"])) for r in spec["roles"]["frame"]))
    source.verify()
    rules = checked_knowledge(spec["knowledge"])
    permit = ZoneRule("boundary.A", "synthetic development only", .01, rules.tool.version,
                      tuple((k, tuple(v)) for k, v in spec["zones"]["frame"].items()))
    folder = Path("runs/p5-evaluation").resolve() / uuid4().hex
    folder.mkdir()
    workspace = Workspace(source, folder, tuple(r.role for r in source.roles), permit)
    model = Binding(Tool("model.decide", "model", "controlled regional trial"),
                    lambda request: controlled(request, source, permit, stitch))
    writes = {"cad.fill", "cad.stitch"} if stitch else {"cad.fill"}
    tools = [b for b in construction(workspace) if b.tool.name in writes]
    bindings = (model, rules, next(b for b in geometry(source) if b.tool.name == "cad.topology"), opening_context(source), boundary_check(workspace), *tools)
    version = dict(code=code_identity(), release=digest(release), authority=asdict(permit), writes=sorted(writes))
    exclusive(folder / "version.json", version)
    app = assemble(*bindings, root=folder, revision=fingerprint(version), trial_tools=writes)
    run = app.create(Task("区域补面开发验证", source.version, frozenset(b.tool.name for b in bindings),
                          30, str(pid), source.document))
    print("folder", folder, "task", run, flush=True)
    view = app.advance(run)
    history = view["observations"]
    print(view["outcome"], view.get("reason"), len(history), flush=True)
    exclusive(folder / "readback.json", dict(task=run, state=view, controlled=True,
              retrieval=check_retrieval(rules, history, source.version)))
    if (view["outcome"] != "review" or history[-1]["tool"] != ("cad.stitch" if stitch else "cad.fill")
            or history[-1]["result"]["status"] != "trial_ready" or len(list(folder.glob("*.CATPart"))) != len(writes)):
        raise ValueError("No unique ready candidate")
    score(root, folder, workspace, history, run)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--stitch", action="store_true")
    args = parser.parse_args()
    exercise(args.root.resolve(strict=True), args.pid, args.exe, args.stitch)
