"""Standard V5 development trial. All decisions and approvals are synthetic."""
from argparse import ArgumentParser
from dataclasses import replace
from pathlib import Path
from uuid import uuid4
from functools import partial

from ai_cad.application.lineage import Design
from ai_cad.bootstrap.slab import slab_trials
from ai_cad.operators.geometry.slab import Slab
from .branches import point, skeleton, foam, snapshot
from .solid import decide

from ai_cad.backends.catia.construction import name
from ai_cad.backends.catia.reader import Source, digest
from ai_cad.backends.catia.workspace import Workspace
from ai_cad.backends.knowledge.rules import Rule, Scope
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.construction import construction, boundary_check
from ai_cad.bootstrap.geometry import geometry, half_context
from ai_cad.bootstrap.knowledge import knowledge
from ai_cad.bootstrap.strip import Permit, strip_trials
from ai_cad.contracts import Task, Tool
from ai_cad.contracts.parameter import Parameter
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.roles import Role
from ai_cad.operators.geometry.seam import SeamRule, target_loop
from tools.evaluation.frozen import exclusive
from .half import PATCHES, SCOPE, generate



OPERATIONS = {"repaired": "cad.fill", "armature": "cad.join", "foam_design": "cad.join_strip",
              "foam": "cad.mirror_solid"}


def layout(width):
    half = width/2
    shapes = {"inner": (1, 5, -half, width), "low": (5, 30, -half-4, 4),
              "high": (5, 30, half, 4), "u": (30, 40, -half, width),
              "v": (-40, -30, -half, width), "q": (-30, -5, -half, width)}
    gap = SeamRule("w", "synthetic support selection", .001,
                   (("inner", point(5, 0)), ("low", point(17.5, -half)), ("u", point(30, 0)),
                    ("high", point(17.5, half))))
    return shapes, gap


def repair(request, *, gap):
    history = request["observations"]
    if not history:
        return {"plan": [{"id": "scan"+str(i), "tool": "cad.topology", "args": {"surface": role},
                          "expect": "edges"} for i, role in enumerate(gap.supports)]}
    if history[-1]["tool"] == "cad.topology":
        loop = target_loop(gap, {o["args"]["surface"]: o["result"] for o in history})
        return {"plan": [
            {"id": "trace", "tool": "cad.boundary", "args": {"edges": [e["id"] for e in loop]},
             "expect": "closure"},
            {"id": "fill", "tool": "cad.fill", "expect": "artifact",
             "args": {"surface": "w", "edges": {"from": "trace", "field": "ordered"}}}]}
    return {"finish": "共用修复面试算结束。"}


def stage(folder, label, workspace, decide, tools, expected, *, parent=None, parameters=(), stale=None):
    source = workspace.source
    model = Binding(Tool("model.decide", "model", "controlled branch trial"), decide)
    topology = next(b for b in geometry(source) if b.tool.name == "cad.topology")
    bindings = (model, topology, *tools)
    app = assemble(*bindings, root=folder / "run", upstream=parent,
                   revision=fingerprint([digest(Path(__file__)), label]),
                   trial_tools={b.tool.name for b in tools if b.tool.writes})
    run = app.create(Task(label, source.version, frozenset(b.tool.name for b in bindings),
                          30, str(source.pid), source.document, parameters))
    print(label, run, flush=True)
    view = app.advance(run)
    exclusive(folder / (label+".json"), dict(controlled=True, state=view, task=run))
    rows = [o["result"] for o in view["observations"] if o["result"].get("operation_id")]
    if view["outcome"] != "review" or len(rows) != len(expected):
        raise ValueError("Missing reviewable stage")
    baseline = source.version
    for result, area in zip(rows, expected, strict=True):
        data = result["readback"]
        actual = data["solid"]["volume_mm3"] if "solid" in data else data["surface"]["area_mm2"]
        if (result["status"] != "trial_ready" or workspace.lookup(result["artifact"])[1] != result
                or result["parent_version"] != baseline
                or abs(actual-area) > .001):
            raise ValueError("Inconsistent geometry or ancestry")
        baseline = result["version"]
    if stale:
        prior = stale.controller.query(stale.run)
        try:
            app.confirm(run, wait_id=view["wait_id"], report_id=prior["report_id"], accept=True,
                        actor="automated-fixture-only")
        except ValueError as exc:
            if str(exc) != "Stale approval" or app.query(run)["outcome"] != "review":
                raise
        else:
            raise AssertionError("Prior report approved a changed stage")
    app.confirm(run, wait_id=view["wait_id"], report_id=view["report_id"], accept=True,
                actor="automated-fixture-only")
    release = app.release(run)
    exclusive(folder / (label+"-release.json"), dict(approval=release.identity(), controlled=True,
              parent=parent.identity() if parent else None, expected_values=expected, input_version=source.version))
    return release



def evaluate(folder, raw, width, design, prior):
    root = folder / str(width)
    for key in OPERATIONS:
        (root / key).mkdir(parents=True)
    shapes, gap = layout(width)
    roles = {r.role: r for r in raw.roles if r.role not in shapes}
    roles.update({k: Role(k, k+str(width), ("SheetGeometry",)) for k in shapes})
    source = replace(raw, roles=tuple(roles.values()))
    base = Workspace(source, root / "repaired", tuple(roles), gap)
    fill = next(b for b in construction(base) if b.tool.name == "cad.fill")
    accepted = {}
    invalidated = []
    for key in OPERATIONS:
        view = design.current()
        if key != "repaired" and key not in view["pending"]:
            raise ValueError("Missing invalidation")
        args = dict(stale=prior.get(key))
        if key == "repaired":
            result = stage(root, key, base, partial(repair, gap=gap), (boundary_check(base), fill),
                           [25*width], **args)
            item = name(result.artifact)
            roles["w"] = Role("w", item, (item,))
            source = replace(source, copy=base.lookup(result.artifact)[0], version=result.version,
                             roles=tuple(roles[k] for k in SCOPE.roles))
        elif key == "armature":
            args["parent"] = design.require("repaired", accepted["repaired"])
            arm = Workspace(source, root / key, tuple(k for k in SCOPE.roles if k not in ("w", "u")))
            ops = tuple(b for b in construction(arm) if b.tool.name in ("cad.extract", "cad.join"))
            result = stage(root, key, arm, skeleton, ops, [25*width, 35*width], **args)
        elif key == "foam_design":
            args["parent"] = design.require("repaired", accepted["repaired"])
            scope = Scope("revision", "foam", "1")
            rules = knowledge(scope, (Rule("cut", "foam.interface", scope, "clarification", "fixture", "1",
                                          "合成件内侧辐条与外侧轮圈相接", "inner_spoke_outer_rim"),))
            permit = Permit(SCOPE, rules.tool.version, "w", "u", "合成件左侧保留靠轮圈端并重构至对称面")
            trial = Workspace(source, root / key, SCOPE.roles)
            tools = (rules, half_context(source, SCOPE, rules), *strip_trials(trial, permit))
            param = Parameter("retained", source.version, "cad.trim_strip", "retention", "mm", "trial",
                              {"actor": "fixture", "authorization": permit.authority, "value": 6.})
            result = stage(root, key, trial, foam, tools, [6*width, 30*width, 40*width], parameters=(param,), **args)
            skin, receipt = trial.lookup(result.artifact)
            basis = receipt["readback"]["rule"]
            item = name(result.artifact)
            roles["skin"] = Role("skin", item, (item,))
            source = replace(source, copy=skin, version=result.version, roles=tuple(roles.values()))
        else:
            args["parent"] = design.require("foam_design", accepted["foam_design"])
            rule = Slab("skin", "合成件左侧单侧加厚，整体镜像，无非对称例外", source.version,
                        tuple(basis["normal"]), basis["offset_mm"], basis["rim_end_mm"],
                        basis["width_mm"], basis["tolerance_mm"], True, ())
            space = Workspace(source, root / key, tuple(roles))
            param = Parameter("test_thickness", source.version, "cad.thicken", "thickness", "mm", "trial",
                              {"actor": "fixture", "authorization": rule.source, "value": 2.5})
            result = stage(root, key, space, decide, slab_trials(space, rule),
                           [100*width, 200*width], parameters=(param,), **args)
        changed = design.publish(key, result, expected=view["revision"])
        if key == "repaired" and prior:
            invalidated = changed
            if set(changed) != {"armature", "foam_design", "foam"}:
                raise ValueError("Wrong downstream set")
            for role, previous in prior.items():
                try:
                    design.require(role, previous)
                except ValueError as exc:
                    if str(exc) != "Approval no longer current":
                        raise
                else:
                    raise AssertionError("Old release still current")
            exclusive(root / "pending.json", design.current())
        accepted[key] = result
    raw.verify()
    exclusive(root / "current.json", dict(state=design.current(), invalidated=invalidated))
    return accepted


def main(pid, exe):
    folder = Path("runs/p6-evaluation").resolve() / uuid4().hex
    folder.mkdir(parents=True)
    print(folder, flush=True)
    path = folder / ("width-"+uuid4().hex+".CATPart")
    fixed = {k: v for k, v in PATCHES.items() if k not in SCOPE.candidates}
    patches = dict(fixed)
    for width in (10, 12):
        patches.update({k+str(width): v for k, v in layout(width)[0].items()})
    generate(pid, exe, path, patches=patches, position=point, direction_xyz=(-1., 0., 0.))
    raw = Source(pid, exe, "sheet", path, digest(path), tuple(Role(k, k, ("SheetGeometry",)) for k in fixed))
    design = Design(folder, raw.document, OPERATIONS)
    design.original(raw.version, expected=0)
    prior = evaluate(folder, raw, 10, design, {})
    stored = snapshot(folder / "10", OPERATIONS)
    before = design.current()
    design = Design(folder, raw.document, OPERATIONS)
    latest = evaluate(folder, raw, 12, design, prior)
    after = design.current()
    if (before["active"]["original"] != after["active"]["original"] or after["pending"]
            or stored != snapshot(folder / "10", OPERATIONS)):
        raise ValueError("Unrelated changes")
    for key, result in latest.items():
        design.require(key, result)
    exclusive(folder / "comparison.json", dict(before=before, after=after, history=stored, controlled=True))
    print("verified", after["revision"], len(stored), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--exe", type=Path, required=True)
    args = parser.parse_args()
    main(args.pid, args.exe)
