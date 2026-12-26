"""Opt-in development benchmark. Only the hash-pinned synthetic sheet is admitted."""
from argparse import ArgumentParser
from dataclasses import replace
from http.client import HTTPSConnection
import json
from pathlib import Path
from uuid import uuid4

from ai_cad.application.stages import Stage, StagePlan
from ai_cad.backends.catia.reader import Source
from ai_cad.backends.catia.workspace import Workspace
from ai_cad.backends.knowledge.rules import Rule, Scope
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.construction import construction
from ai_cad.bootstrap.geometry import geometry
from ai_cad.bootstrap.knowledge import knowledge
from ai_cad.bootstrap.model import decision_binding
from ai_cad.bootstrap.surface import callbacks
from ai_cad.contracts import Task
from ai_cad.contracts.parameter import Parameter
from ai_cad.operators.geometry.roles import Role
from ai_cad.workflow.nodes import surface
from .construct_sheet import SHEET
from .model_cases import read_key, request_json


GOAL = "按 sheet 规则试制 floor 的修边面。先核对工程依据与边界，组合构造计划。检查失败后根据实测反馈重新规划，达到目标后提交审阅。"
RULE = ("仅合成试验。选 floor 上位于 Y=0 的自由边，外推后用 ZX+ 分割。"
        "试验按余量从小到大，首件须先用最小批准余量，外推面积达到 980 mm² 才可分割。"
        "最终保留正 Y 侧，面积 800 mm²，roof 不变。")


def checked_inspect(ops, command, initial, **kwargs):
    result = surface.inspect(ops, command, initial, **kwargs)
    area = result["surface"]["area_mm2"]
    if command["tool"] == "cad.extrapolate":
        ok = area >= 980.
        issue = "外推面积低于 980 mm²"
    else:
        ok = abs(area-800.) < 1e-5 and result["surface"]["center_mm"][1] > 0
        issue = "保留侧或面积不符合目标"
    result["fixture_limit_met"] = ok
    result["passed"] &= ok
    if not ok:
        result["reason"] = issue
    return result


class CheckedSurface:
    build = staticmethod(surface.build)
    inspect = staticmethod(checked_inspect)


def guarded(binding, ws):
    apply, query = callbacks(ws, CheckedSurface, seam=None)

    def validate(task, args, history):
        binding.validate(task, args, history)
        if not any(o["tool"] == "knowledge.lookup" and o["result"].get("decision") == "resolved"
                   for o in history):
            raise ValueError("Missing sheet rule")
        if binding.tool.name == "cad.extrapolate":
            data = next(o["result"] for o in reversed(history) if o["tool"] == "cad.topology")
            edge, = [e for e in data["edges"] if e["kind"] == "free"
                     and all(abs(e[k][1]) < 1e-6 for k in ("start_mm", "middle_mm", "end_mm"))]
            first = not any(o["tool"] == binding.tool.name for o in history)
            if args["edge"] != edge["id"] or (first and args["length"] != 3.):
                raise ValueError("Outside synthetic trial scope")
    return replace(binding, implementation=apply, query=query, validate=validate)


def project(payload):
    # Only send observed fixture geometry and scalar checks, never commands or file metadata.
    result = {k: payload[k] for k in ("goal", "remaining", "parameters")}
    result["capabilities"] = [
        {k: c["contract"][k] for k in ("name", "inputs", "outputs", "writes", "description")
         if k in c["contract"]} | {"roles": c["roles"]}
        for c in payload["capabilities"] if c["available"]]
    rows = []
    for record in payload["observations"]:
        r = record["result"]
        data = {k: r[k] for k in ("status", "artifact", "decision", "conclusion", "sources") if k in r}
        if "edges" in r:
            data["edges"] = [{k: e[k] for k in ("id", "kind", "start_mm", "middle_mm", "end_mm")}
                             for e in r["edges"]]
        if "readback" in r:
            measurement = r["readback"]
            data.update({k: measurement[k] for k in ("passed", "fixture_limit_met", "reason",
                                                     "protected_unchanged") if k in measurement})
            data.update({k: measurement["surface"][k] for k in ("area_mm2", "center_mm")})
        args = dict(record["args"])
        for field, param in record.get("step", {}).get("args", {}).items():
            if isinstance(param, dict) and "parameter" in param:
                args[field] = param
        rows.append(dict(tool=record["tool"], args=args, result=data, feedback=record.get("feedback")))
    return dict(result, observations=rows)


def run(pid, env):
    source = Source(pid, Path("D:/catia/win_b64/code/bin/CNEXT.exe"), "sheet",
                    Path("runs/p2-evaluation/sheet-96a0ecea73c0425e8764861844df75fa.CATPart").resolve(), SHEET,
                    tuple(Role(s.lower(), s, ("SheetGeometry",)) for s in ("Floor", "Roof")))
    source.verify()
    name, key = read_key(env)
    root = Path("runs/model-evaluation").resolve() / uuid4().hex
    root.mkdir(parents=True)
    print(root, flush=True)
    skill = Path("skills/cad_design/SKILL.md").read_text(encoding="utf8")
    calls = []

    def invoke(messages):
        context = project(json.loads(messages[-1]["content"]))
        aliases = {}
        for row in context["observations"]:
            for edge in row["result"].get("edges", []):
                alias = "E" + str(len(aliases)+1)
                aliases[alias] = edge["id"]
                edge["id"] = alias
                for field in ("start_mm", "middle_mm", "end_mm"):
                    edge[field] = dict(zip("XYZ", edge[field], strict=True))
        for row in context["observations"]:
            if "edge" in row["args"]:
                row["args"]["edge"] = next(k for k, v in aliases.items() if v == row["args"]["edge"])
        messages[-1]["content"] = json.dumps(context, ensure_ascii=False)
        reply = request_json(HTTPSConnection("dashscope.aliyuncs.com", timeout=60),
                             "/compatible-mode/v1/chat/completions", name, messages, key)
        for step in reply.get("plan", [reply]):
            args = step.get("args", {})
            if isinstance(args.get("edge"), str):
                args["edge"] = aliases.get(args["edge"], args["edge"])
        calls.append(reply)
        (root / "decisions.json").write_text(json.dumps(calls, ensure_ascii=False, indent=2), encoding="utf8")
        print("decision", len(calls), list(reply), flush=True)
        return reply

    ws = Workspace(source, root, ("roof",))
    model = decision_binding(skill, name, "qwen-synthetic-sheet", invoke, trials=True)
    scope = Scope("fixture", "sheet", "1")
    rules = knowledge(scope, (Rule("sheet", "sheet", scope, "clarification", "fixture", "1", RULE, "allow"),))
    scan, = [b for b in geometry(source) if b.tool.name == "cad.topology"]
    writes = {"cad.extrapolate", "cad.split"}
    bindings = (model, rules, replace(scan, roles=("floor",)),
                *(guarded(b, ws) for b in construction(ws, cutters=("ZX+",)) if b.tool.name in writes))
    params = tuple(Parameter(k, SHEET, "cad.extrapolate", "length", "mm", "trial",
                             {"actor": "fixture", "authorization": "controlled-sheet-only", "value": v})
                   for k, v in (("small", 3.), ("large", 5.)))
    stage = Stage("trim", "original", "cad.split",
                  ("fixture_limit_met", "protected_unchanged", "reopened_consistent", "topology_matches"),
                  tuple(sorted(writes)))
    plan = StagePlan(root.name, source.document, SHEET, (stage,))
    app = assemble(*bindings, root=root, revision="qwen-sheet-v2", trial_tools=writes, stage=plan.bind("trim"))
    task = Task(GOAL, SHEET, frozenset(b.tool.name for b in bindings), 10, str(pid), source.document, params)
    run_id = app.create(task)
    print(name, run_id, flush=True)
    state = app.advance(run_id)
    history = state["observations"]
    effects = [o for o in history if o["tool"] in writes]
    source.verify()
    for row in effects:
        if ws.lookup(row["result"]["artifact"])[1] != row["result"]:
            raise ValueError("Candidate changed")
    passed = (state["outcome"] == "review" and [o["tool"] for o in effects] ==
              ["cad.extrapolate", "cad.extrapolate", "cad.split"]
              and [o["result"]["status"] for o in effects] == ["check_failed", "trial_ready", "trial_ready"]
              and [o["args"]["length"] for o in effects[:2]] == [3., 5.]
              and effects[0]["result"]["readback"]["fixture_limit_met"] is False
              and effects[2]["args"]["parent"] == effects[1]["result"]["artifact"]
              and effects[0]["feedback"]["skipped"] and effects[0]["feedback"]["skipped"][0]["tool"] == "cad.split"
              and effects[1].get("plan_start") == effects[2].get("plan_start") is not None)
    report = dict(model=name, policy=model.tool.version, run=run_id, passed=bool(passed), state=state)
    (root / "verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print(state["outcome"], [o["tool"] for o in history], bool(passed))
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--qwen-env", type=Path, required=True)
    args = parser.parse_args()
    run(args.pid, args.qwen_env)
