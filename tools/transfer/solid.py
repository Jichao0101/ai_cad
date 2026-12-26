"""P6.4 controlled trial from an approved synthetic P6.3 surface, in its original session."""
from argparse import ArgumentParser
from dataclasses import replace
import json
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
from ai_cad.bootstrap.slab import slab_trials
from ai_cad.bootstrap.strip import Permit, strip_trials
from ai_cad.contracts import Task, Tool
from ai_cad.contracts.parameter import Parameter
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.roles import Role
from ai_cad.operators.geometry.slab import Slab
from tools.evaluation.frozen import exclusive
from . import branches
from .half import PATCHES, SCOPE


def release(folder, label, space, decide, tools, parent):
    model = Binding(Tool("model.decide", "model", "controlled branch trial"), decide)
    topology = next(b for b in geometry(space.source) if b.tool.name == "cad.topology")
    app = assemble(model, topology, *tools, root=folder / "run", upstream=parent,
                   revision=fingerprint([digest(Path(branches.__file__)), label]),
                   trial_tools={b.tool.name for b in tools if b.tool.writes})
    row = json.loads((folder / (label+"-release.json")).read_text(encoding="utf8"))
    current = app.release(row["approval"][0])
    if current.identity() != row["approval"] or not row["controlled"]:
        raise ValueError("Trial evidence changed")
    return current


def reopen(pid, exe, folder, label):
    path, = folder.glob("opening-*.CATPart")
    roles = {k: Role(k, k, ("SheetGeometry",)) for k in (*PATCHES, *branches.SUPPORTS) if k != "w"}
    raw = Source(pid, exe, "sheet", path, digest(path), tuple(roles.values()))
    base = Workspace(raw, folder / "repair", tuple(roles), branches.GAP)
    fill = next(b for b in construction(base) if b.tool.name == "cad.fill")
    common = release(folder, "repair", base, branches.repair, (boundary_check(base), fill), None)
    item = name(common.artifact)
    roles["w"] = Role("w", item, (item,))
    source = replace(raw, copy=base.lookup(common.artifact)[0], version=common.version,
                     roles=tuple(roles[k] for k in SCOPE.roles))
    scope = Scope("branch-fixture", "foam", "1")
    rules = knowledge(scope, (Rule("cut", "foam.interface", scope, "clarification", "fixture", "1",
                                  "合成试件内侧辐条与外侧轮圈相接", "inner_spoke_outer_rim"),))
    permit = Permit(SCOPE, rules.tool.version, "w", "u", "仅合成共用补面，向轮圈保留并重构至对称面")
    trial = Workspace(source, folder / label, SCOPE.roles)
    tools = (rules, half_context(source, SCOPE, rules), *strip_trials(trial, permit))
    upstream = release(folder, label, trial, branches.foam, tools, common)
    skin, receipt = trial.lookup(upstream.artifact)
    readback = receipt["readback"]
    if not readback["mirror_end_open"] or not readback["checks"]["incidence"]:
        raise ValueError("Unverified mirror end or connection")
    item = name(upstream.artifact)
    roles["skin"] = Role("skin", item, (item,))
    return (replace(source, copy=skin, version=upstream.version, roles=tuple(roles.values())),
            upstream, readback["rule"])


def decide(request):
    history = request["observations"]
    if not history:
        return {"tool": "cad.topology", "args": {"surface": "skin"}}
    if history[-1]["tool"] == "cad.topology":
        return {"plan": [
            {"id": "left", "tool": "cad.thicken", "expect": "artifact",
             "args": {"surface": "skin", "thickness": {"parameter": "test_thickness"}}},
            {"id": "right", "tool": "cad.mirror_solid", "expect": "artifact",
             "args": {"surface": "skin", "parent": {"from": "left", "field": "artifact"}}}]}
    return {"finish": "合成件实体试验结束。客户包覆间距和完整发泡工艺待核。"}


def run(pid, exe, folder, label, thickness):
    if not folder.is_relative_to(Path("runs/p6-evaluation").resolve()) or not (folder/"isolation.json").is_file():
        raise ValueError("Expected a local completed development fixture")
    source, upstream, basis = reopen(pid, exe, folder, label)
    root = folder.parent / uuid4().hex
    trial = root / "solids"
    trial.mkdir(parents=True)
    print(root, flush=True)
    rule = Slab("skin", "合成件单侧加厚，左侧实体允许整体镜像，无非对称例外，仅试验",
                source.version, tuple(basis["normal"]), basis["offset_mm"], basis["rim_end_mm"],
                basis["width_mm"], basis["tolerance_mm"], True, ())
    workspace = Workspace(source, trial, tuple(r.role for r in source.roles))
    ops = slab_trials(workspace, rule)
    model = Binding(Tool("model.decide", "model", "controlled solid trial"), decide)
    topology = next(b for b in geometry(source) if b.tool.name == "cad.topology")
    app = assemble(model, topology, *ops, root=root / "run", upstream=upstream,
                   revision=digest(Path(__file__)), trial_tools={b.tool.name for b in ops})
    param = Parameter("test_thickness", source.version, "cad.thicken", "thickness", "mm", "trial",
                      {"actor": "fixture", "authorization": rule.source, "value": thickness})
    task = Task("合成半面加厚与镜像", source.version, frozenset(b.tool.name for b in (model, topology, *ops)),
                10, str(pid), source.document, (param,))
    key = app.create(task)
    print(key, flush=True)
    view = app.advance(key)
    exclusive(root / "readback.json", dict(task=key, state=view, controlled=True, upstream=upstream.identity()))
    rows = view["observations"][1:]
    if view["outcome"] != "review" or len(rows) != 2:
        raise ValueError("Incomplete trial")
    parent = upstream.version
    for o, area in zip(rows, [400, 800], strict=True):
        r = o["result"]
        if (r["status"] != "trial_ready" or workspace.lookup(r["artifact"])[1] != r
                or r["parent_version"] != parent or abs(r["readback"]["solid"]["volume_mm3"]-area*thickness) > .001):
            raise ValueError("Failed volume or dependency check")
        print(o["tool"], r["readback"]["solid"]["volume_mm3"], r["readback"]["solid"]["minimum_mm"])
        parent = r["version"]
    upstream.verify(source.version)
    app.report_path(key)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--branch", choices=("foam6", "foam9"), required=True)
    parser.add_argument("--thickness", type=float, choices=(2.5, 3.5), required=True)
    args = parser.parse_args()
    run(args.pid, args.exe, args.folder.resolve(strict=True), args.branch, args.thickness)
