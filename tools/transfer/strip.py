"""Reconstruction on the pinned, synthetic P6.2 fixture only."""
from argparse import ArgumentParser
from pathlib import Path
from uuid import uuid4

from ai_cad.backends.catia.workspace import Workspace
from ai_cad.backends.catia.reader import Source, digest
from ai_cad.backends.knowledge.rules import Rule, Scope
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.geometry import geometry, half_context
from ai_cad.bootstrap.knowledge import knowledge
from ai_cad.bootstrap.strip import Permit, strip_trials
from ai_cad.contracts import Task, Tool
from ai_cad.contracts.parameter import Parameter
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.roles import Role
from tools.evaluation.frozen import exclusive
from .half import SCOPE, controlled, check


FIXTURE = "905b3d6fb59854d42ef30defa73a68682418c170e453e8470b273c7ec01fe55d"


def choose(request):
    history = request["observations"]
    if history and history[-1]["tool"] == "evidence.half":
        result = history[-1]["result"]
        check(result)
        spoke, rim = result["left"]["spoke"], result["left"]["rim"]
        return {"plan": [
            {"id": "trim", "tool": "cad.trim_strip", "expect": "artifact",
             "args": {"surface": spoke, "retention": {"parameter": "retained"}}},
            {"id": "extend", "tool": "cad.extend_strip", "expect": "artifact",
             "args": {"surface": spoke, "parent": {"from": "trim", "field": "artifact"}}},
            {"id": "join", "tool": "cad.join_strip", "expect": "artifact",
             "args": {"surface": rim, "parent": {"from": "extend", "field": "artifact"}}}]}
    if history and history[-1]["tool"] in {"cad.trim_strip", "cad.extend_strip", "cad.join_strip"}:
        return {"finish": "左侧试算已停止，请核对截断、重构和连接的实际读回结果。"}
    return controlled(request)


def run_trial(pid, exe, path, retained):
    source = Source(pid, exe, "sheet", path, FIXTURE, tuple(Role(k, k, ("SheetGeometry",)) for k in SCOPE.roles))
    source.verify()
    folder = Path("runs/p6-evaluation").resolve() / uuid4().hex
    trial = folder / "foam"
    trial.mkdir(parents=True)
    print(folder, flush=True)
    workspace = Workspace(source, trial, SCOPE.roles)
    scope = Scope("synthetic-half", "foam", "1")
    rules = knowledge(scope, (Rule("cut", "foam.interface", scope, "clarification", "fixture", "1",
                                   "合成试件内侧辐条与外侧轮圈相接", "inner_spoke_outer_rim"),))
    permit = Permit(SCOPE, rules.tool.version, "w", "u", "仅合成件左侧，保留靠轮圈一侧，重构至对称面")
    operations = strip_trials(workspace, permit)
    model = Binding(Tool("model.decide", "model", "controlled strip reconstruction"), choose)
    bindings = (model, rules, next(b for b in geometry(source) if b.tool.name == "cad.topology"),
                half_context(source, SCOPE, rules), *operations)
    revision = fingerprint([digest(Path(__file__)), source.version, operations[0].tool.version])
    app = assemble(*bindings, root=folder / "run", revision=revision, trial_tools={b.tool.name for b in operations})
    param = Parameter("retained", FIXTURE, "cad.trim_strip", "retention", "mm", "trial",
                      {"actor": "fixture", "authorization": permit.authority, "value": retained})
    run = app.create(Task("合成件左侧截断与重构", FIXTURE, frozenset(b.tool.name for b in bindings),
                          30, str(pid), source.document, (param,)))
    print(run, flush=True)
    view = app.advance(run)
    exclusive(folder / "readback.json", dict(task=run, state=view, controlled=True, retained_mm=retained))
    source.verify()
    rows = view["observations"][10:]
    print(view["outcome"], [(r["tool"], r["result"].get("status")) for r in rows])
    if view["outcome"] != "review" or len(rows) != 3:
        raise ValueError("Trial incomplete")
    parent = FIXTURE
    for row, area in zip(rows, (retained*10, 300, 400), strict=True):
        result = row["result"]
        if (result["status"] != "trial_ready" or workspace.lookup(result["artifact"])[1] != result
                or result["parent_version"] != parent or abs(result["readback"]["surface"]["area_mm2"]-area) > .001):
            raise ValueError("Unexpected reconstructed strip")
        parent = result["version"]
    return folder


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--retain", type=float, choices=(6., 9.), required=True)
    args = parser.parse_args()
    run_trial(args.pid, args.exe, args.input.resolve(strict=True), args.retain)
