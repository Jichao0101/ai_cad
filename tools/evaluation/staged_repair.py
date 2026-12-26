"""Controlled standard V5 handoff on a defect, a protected opening and an undecided region."""
from argparse import ArgumentParser
from dataclasses import replace
import json
from pathlib import Path
from uuid import uuid4

from ai_cad.application.stages import Stage, StagePlan
from ai_cad.backends.catia.construction import name
from ai_cad.backends.catia.reader import Source, digest
from ai_cad.backends.catia.workspace import Workspace
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.construction import construction, boundary_check
from ai_cad.bootstrap.geometry import geometry, opening_context
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding
from ai_cad.operators.geometry.construction import same_surface
from ai_cad.operators.geometry.inspection import scoped_inspections
from ai_cad.operators.geometry.roles import Role
from ai_cad.operators.geometry.zone import ZoneRule
from .frozen import checked_knowledge, check_retrieval, code_identity, exclusive
from .sheet import create_sheet
from .zone_repair import controlled, independent_audit


def extract(request):
    rows = request["observations"]
    if not rows:
        return {"tool": "cad.topology", "args": {"surface": "patch"}}
    if len(rows) == 1:
        face, = rows[0]["result"]["faces"]
        return {"tool": "cad.extract", "args": {"surface": "patch", "face": face["id"]}}
    return {"finish": "核对修补面的提取结果。"}


def stage(folder, plan, label, workspace, decide, extra, expected, parent=None):
    source = workspace.source
    checkpoint = plan.bind(label)
    model = Binding(Tool("model.decide", "model", "controlled fixture"), decide)
    scan, = [op for op in geometry(source) if op.tool.name == "cad.topology"]
    op, = [op for op in construction(workspace) if op.tool.name == checkpoint.stage.operation]
    bindings = (model, scan, *extra, op)
    app = assemble(*bindings, root=folder, revision=code_identity()["code"], trial_tools={op.tool.name},
                   stage=checkpoint, upstream=parent)
    task = Task("按区域依据修补并复用", source.version, frozenset(b.tool.name for b in bindings),
                30, str(source.pid), source.document)
    run = app.create(task)
    print(label, run, flush=True)
    view = app.advance(run)
    exclusive(folder / (label + ".json"), dict(controlled=True, state=view))
    if view["outcome"] != "review":
        raise ValueError("Missing review: " + view.get("reason", ""))
    history = view["observations"]
    receipt = history[-1]["result"]
    if receipt["status"] != "trial_ready" or receipt["parent_version"] != source.version:
        raise ValueError("Invalid lineage")
    _, protection, shape, _ = independent_audit(workspace, receipt)
    if (not same_surface(shape, expected) or set(protection) != set(workspace.protected)
            or not all(item["passed"] for item in protection.values())):
        raise ValueError("Unexpected patch or protected region")
    if not parent:
        rules = extra[0]
        check_retrieval(rules, history, source.version)
        evidence, = [o["result"] for o in history if o["tool"] == "evidence.openings"]
        permit = workspace.seam
        inspections = scoped_inspections(evidence, history, permit.edition, dict(permit.zones))
        decisions = {row["topic"]: row["decision"] for row in inspections}
        if len(inspections) != 3 or decisions != {"boundary.A": "defect", "boundary.B": "preserve", "boundary.C": "review"}:
            raise ValueError(f"Unexpected decisions {decisions}")
    else:
        decisions = {}
    app.report_path(run)
    app.confirm(run, wait_id=view["wait_id"], report_id=view["report_id"], accept=True,
                actor="automated-fixture-only")
    approved = app.release(run)
    exclusive(folder / (label + "-audit.json"), dict(controlled=True, selected=approved.identity(),
              geometry=shape, protected=protection, decisions=decisions,
              report=app.report_path(run).name, parent=parent.identity() if parent else None))
    print(label, shape["area_mm2"], len(protection), flush=True)
    return approved


def exercise(root, pid, exe, width):
    release = root / "release.json"
    if digest(release) != "4328324dc62adacaba8f9e210f0ee90b3386ace4da274fec5b008757cc0c4923":
        raise ValueError("Only the registered synthetic development rules are allowed")
    spec = json.loads(release.read_text(encoding="utf8"))
    folder = Path("runs/staged-repair").resolve() / uuid4().hex
    folder.mkdir(parents=True)
    print(folder, width, flush=True)
    exclusive(folder / "code.json", code_identity())
    path = create_sheet(pid, exe, folder / "input", zones=True, opening_width=width)
    source = Source(pid, exe, "surface", path, digest(path),
                    tuple(Role(r["role"], r["feature"], tuple(r["groups"])) for r in spec["roles"]["frame"]))
    source.verify()
    rules = checked_knowledge(spec["knowledge"])
    permit = ZoneRule("boundary.A", "synthetic development only", .01, rules.tool.version,
                      tuple((k, tuple(v)) for k, v in spec["zones"]["frame"].items()))
    protected = tuple(r.role for r in source.roles)
    checks = ("protected_unchanged", "reopened_consistent", "topology_matches")
    plan = StagePlan(folder.name, source.document, source.version, (
        Stage("repair", "original", "cad.fill", checks + ("reference_unchanged",), ("cad.fill",)),
        Stage("reuse", "repair", "cad.extract", checks + ("area_matches",), ("cad.extract",))))
    expected = {"area_mm2": width*20., "center_mm": [width/2, 10., 0.]}
    for label in ("repair", "reuse"):
        (folder / label).mkdir()
    base = Workspace(source, folder / "repair", protected, permit)
    approved = stage(folder, plan, "repair", base, lambda req: controlled(req, source, permit, False),
                     (rules, opening_context(source), boundary_check(base)), expected)
    patch = name(approved.artifact)
    child = replace(source, copy=base.lookup(approved.artifact)[0], version=approved.version,
                    roles=source.roles + (Role("patch", patch, (patch,)),))
    reuse = Workspace(child, folder / "reuse", protected)
    result = stage(folder, plan, "reuse", reuse, extract, (), expected, approved)
    source.verify()
    result.verify(result.version)
    exclusive(folder / "verified.json", dict(controlled=True, original=source.version, width=width,
              repair=approved.identity(), reuse=result.identity()))
    print("verified", folder, flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--width", required=True, type=float, choices=(32., 40.))
    args = parser.parse_args()
    exercise(args.root, args.pid, args.exe, args.width)
