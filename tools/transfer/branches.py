"""Standard V5 development trial. All decisions and approvals are synthetic."""
from argparse import ArgumentParser
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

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
from .half import PATCHES, SCOPE, generate, controlled


def point(u, v):
    return 70.-v, 35.+u, 8.


SUPPORTS = {"inner": (1, 5, -5, 10), "low": (5, 30, -9, 4), "high": (5, 30, 5, 4)}
GAP = SeamRule("w", "synthetic rectangular opening", .001,
               (("inner", point(5, 0)), ("low", point(17.5, -5)), ("u", point(30, 0)),
                ("high", point(17.5, 5))))


def repair(request):
    history = request["observations"]
    if not history:
        return {"plan": [{"id": "scan"+str(i), "tool": "cad.topology", "args": {"surface": role},
                          "expect": "edges"} for i, role in enumerate(GAP.supports)]}
    if history[-1]["tool"] == "cad.topology":
        loop = target_loop(GAP, {o["args"]["surface"]: o["result"] for o in history})
        return {"plan": [
            {"id": "trace", "tool": "cad.boundary", "args": {"edges": [e["id"] for e in loop]},
             "expect": "closure"},
            {"id": "fill", "tool": "cad.fill", "expect": "artifact",
             "args": {"surface": "w", "edges": {"from": "trace", "field": "ordered"}}}]}
    return {"finish": "共用修复面试算结束。"}


def skeleton(request):
    history = request["observations"]
    if not history:
        return {"tool": "cad.topology", "args": {"surface": "w"}}
    if len(history) == 1:
        face, = history[0]["result"]["faces"]
        return {"plan": [
            {"id": "extract", "tool": "cad.extract", "expect": "artifact",
             "args": {"surface": "w", "face": face["id"]}},
            {"id": "join", "tool": "cad.join", "expect": "artifact",
             "args": {"surface": "u", "parent": {"from": "extract", "field": "artifact"}}}]}
    return {"finish": "骨架分支局部参考面试算结束。"}


def foam(request):
    history = request["observations"]
    if history and history[-1]["tool"] == "evidence.half":
        result = history[-1]["result"]
        if result.get("decision") != "candidate":
            return {"clarify": "缺少截断依据。"}
        return {"plan": [
            {"id": "trim", "tool": "cad.trim_strip", "expect": "artifact",
             "args": {"surface": result["left"]["spoke"], "retention": {"parameter": "retained"}}},
            {"id": "extend", "tool": "cad.extend_strip", "expect": "artifact",
             "args": {"surface": result["left"]["spoke"], "parent": {"from": "trim", "field": "artifact"}}},
            {"id": "join", "tool": "cad.join_strip", "expect": "artifact",
             "args": {"surface": result["left"]["rim"], "parent": {"from": "extend", "field": "artifact"}}}]}
    if history and history[-1]["tool"].endswith("_strip"):
        return {"finish": "发泡分支局部重构试算结束。"}
    return controlled(request)


def stage(folder, label, workspace, decide, tools, expected, *, parent=None, parameters=()):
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
        if (result["status"] != "trial_ready" or workspace.lookup(result["artifact"])[1] != result
                or result["parent_version"] != baseline
                or abs(result["readback"]["surface"]["area_mm2"]-area) > .001):
            raise ValueError("Inconsistent geometry or ancestry")
        baseline = result["version"]
    app.confirm(run, wait_id=view["wait_id"], report_id=view["report_id"], accept=True,
                actor="automated-fixture-only")
    release = app.release(run)
    exclusive(folder / (label+"-release.json"), dict(approval=release.identity(), controlled=True,
              parent=parent.identity() if parent else None, areas=expected, input_version=source.version))
    return release


def snapshot(folder, labels):
    return {str(p.relative_to(folder)): digest(p) for label in labels
            for p in (folder / label).iterdir() if p.is_file()}


def run_branches(pid, exe):
    folder = Path("runs/p6-evaluation").resolve() / uuid4().hex
    folder.mkdir(parents=True)
    print(folder, flush=True)
    for key in ("repair", "skeleton", "foam6", "foam9"):
        (folder / key).mkdir()
    path = folder / ("opening-"+uuid4().hex+".CATPart")
    patches = {k: v for k, v in PATCHES.items() if k != "w"} | SUPPORTS
    generate(pid, exe, path, patches=patches, position=point, direction_xyz=(-1., 0., 0.))
    roles = {k: Role(k, k, ("SheetGeometry",)) for k in patches}
    raw = Source(pid, exe, "sheet", path, digest(path), tuple(roles.values()))
    base = Workspace(raw, folder / "repair", tuple(roles), GAP)
    fill = next(b for b in construction(base) if b.tool.name == "cad.fill")
    common = stage(folder, "repair", base, repair, (boundary_check(base), fill), [250])
    label = name(common.artifact)
    roles["w"] = Role("w", label, (label,))
    source = replace(raw, copy=base.lookup(common.artifact)[0], version=common.version,
                     roles=tuple(roles[k] for k in SCOPE.roles))
    skeleton_space = Workspace(source, folder / "skeleton", tuple(k for k in SCOPE.roles if k not in ("w", "u")))
    ops = tuple(b for b in construction(skeleton_space) if b.tool.name in ("cad.extract", "cad.join"))
    frame = stage(folder, "skeleton", skeleton_space, skeleton, ops, [250, 350], parent=common)
    protected = snapshot(folder, ("repair", "skeleton"))
    scope = Scope("branch-fixture", "foam", "1")
    rules = knowledge(scope, (Rule("cut", "foam.interface", scope, "clarification", "fixture", "1",
                                  "合成试件内侧辐条与外侧轮圈相接", "inner_spoke_outer_rim"),))
    permit = Permit(SCOPE, rules.tool.version, "w", "u", "仅合成共用补面，向轮圈保留并重构至对称面")
    foams = []
    for length in (6, 9):
        branch = "foam"+str(length)
        trial = Workspace(source, folder / branch, SCOPE.roles)
        tools = (rules, half_context(source, SCOPE, rules), *strip_trials(trial, permit))
        param = Parameter("retained", source.version, "cad.trim_strip", "retention", "mm", "trial",
                          {"actor": "fixture", "authorization": permit.authority, "value": float(length)})
        result = stage(folder, branch, trial, foam, tools, [10*length, 300, 400],
                       parent=common, parameters=(param,))
        raw.verify()
        common.verify(source.version)
        frame.verify(frame.version)
        if protected != snapshot(folder, ("repair", "skeleton")):
            raise ValueError("Independent branch changed")
        foams.append(result.identity())
    if foams[0][1] == foams[1][1] or foams[0][-1] == foams[1][-1]:
        raise ValueError("Expected a new review and artifact")
    exclusive(folder / "isolation.json", dict(controlled=True, raw=raw.version, common=common.identity(),
              skeleton=frame.identity(), foam=foams, protected=protected))
    print("verified", len(protected), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--exe", type=Path, required=True)
    args = parser.parse_args()
    run_branches(args.pid, args.exe)
