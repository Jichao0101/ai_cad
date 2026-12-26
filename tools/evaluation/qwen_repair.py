"""Development only. Generate synthetic reference rails locally; never accept user CAD files."""
from argparse import ArgumentParser
from dataclasses import replace
from functools import partial
from http.client import HTTPSConnection
import json
from math import dist
from pathlib import Path
from uuid import uuid4

from ai_cad.application.stages import Stage, StagePlan
from ai_cad.backends.catia.reader import Source, digest
from ai_cad.backends.catia.workspace import Workspace
from ai_cad.backends.knowledge.rules import Rule, Scope
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.knowledge import knowledge
from ai_cad.bootstrap.model import decision_binding
from ai_cad.bootstrap.surface import callbacks
from ai_cad.contracts import Task, Tool
from ai_cad.contracts.parameter import Parameter
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.openings import support_loops
from ai_cad.operators.geometry.protection import compare_protected
from ai_cad.operators.geometry.construction import same_surface
from ai_cad.operators.geometry.roles import Role
from .model_cases import read_key, request_json
from .sheet import create_sheet
from .zone_repair import independent_audit

GOAL = "修复合成 A 面的局部缺面。检索 patch 的用途和约束，观察边界，自行决定构造方法。按实测反馈调整，达到验收条件后提交审阅。"
RULE = ("合成试验允许重建一张平面补片。南边界是起始边，向 +Y 延伸，东西两侧为限界，北边界为参考，"
        "独立检具判定覆盖范围。保留全部参考面。按实际几何选用已授权操作。")
ROLES = ("West", "East", "South", "North")
METHODS = ("cad.fill", "cad.extrude_edge")
SHAPES = {"closed": (20., 0.), "open": (20., 3.), "shifted": (23., 0.)}


def boundaries(rows):
    # Synthetic input contract: use inward rails of each labelled reference strip.
    limits = {"West": (0, max), "East": (0, min), "South": (1, max), "North": (1, min)}
    edges = {}
    for role in ROLES:
        axis, extremum = limits[role]
        row = rows[role]
        free = [e for e in row["edges"] if e["kind"] == "free"]
        value = extremum(e["middle_mm"][axis] for e in free)
        edge, = [e for e in free if e["middle_mm"][axis] == value]
        edges[role] = edge
    loops = support_loops({r: dict(rows[r], edges=[edges[r]]) for r in ROLES})["loops"]
    return edges, loops


def describe(rows):
    edges, loops = boundaries(rows)
    return dict(status="observed", closed_loop_count=len(loops), loops={"loop1": loops[0]["supports"]} if len(loops) == 1 else {},
                edges={r: [e["start_mm"], e["end_mm"]] for r, e in edges.items()})


def observe(args, source):
    if set(args) != {"input_version"}:
        raise ValueError("Unexpected observation scope")
    rows = {r: source.read("topology", dict(args, surface=r)) for r in ROLES}
    return describe(rows)


def validate(task, args, history, *, method):
    facts = {o["tool"]: o["result"] for o in history}
    if (facts.get("knowledge.lookup", {}).get("decision") != "resolved"
            or "cad.inspect" not in facts or args["input_version"] != task.input_version):
        raise ValueError("Missing source evidence")
    shape = facts["cad.inspect"]
    if method == "cad.fill":
        if set(args) != {"loop", "input_version"} or args["loop"] not in shape["loops"]:
            raise ValueError("No observed closed contour")
    elif (set(args) != {"edge", "length", "input_version"} or args["edge"] != "South"
          or args["length"] <= 0):
        raise ValueError("Unbound edge or distance")


def build(ops, command, prior):
    original = ops.protected()
    edges, loops = boundaries(original)
    args = command["args"]
    if command["tool"] == "cad.fill":
        loop, = loops
        ops.fill(list(ROLES), loop["edges"])
    elif command["tool"] == "cad.extrude_edge":
        role = args["edge"]
        ops.extrude_edge(role, edges[role]["id"], (0., 1., 0.), args["length"])
    else:
        raise ValueError("Unknown action")
    return dict(surface=ops.measure(), protected=original)


def gauge(shape):
    # One analytical gauge for every trial. It sees no case, method or proposal.
    target = [(0., 0., 0.), (40., 0., 0.), (40., 20., 0.), (0., 20., 0.)]
    mids = [(20., 0., 0.), (40., 10., 0.), (20., 20., 0.), (0., 10., 0.)]
    edges = shape["edges"]
    points = [e[k] for e in edges for k in ("start_mm", "end_mm")]
    err = max(min(dist(p, v) for v in vs) for keys, vs in
              ((target, points), (mids, [e["middle_mm"] for e in edges])) for p in keys)
    return dict(max_error_mm=err, target_area_mm2=800., matched=(
        len(edges) == 4 and len(shape["faces"]) == 1 and err < .001
        and same_surface(shape, dict(area_mm2=800., center_mm=[20., 10., 0.]))))


def inspect(ops, command, initial):
    shape = ops.result()
    check = gauge(shape)
    protection = compare_protected(initial["protected"], ops.protected())
    preserved = all(x["passed"] for x in protection.values())
    consistent = same_surface(initial["surface"], shape)
    return dict(surface=ops.measure(), protected_regions=protection, protected_unchanged=preserved,
                reopened_consistent=consistent, gauge=check, matched=check["matched"],
                passed=preserved and consistent and check["matched"])


def project(payload):
    rows = []
    for o in payload["observations"]:
        result = o["result"]
        data = {k: result[k] for k in ("status", "decision", "sources", "edges", "loops", "closed_loop_count") if k in result}
        if "readback" in result:
            rb = result["readback"]
            data.update(gauge=rb["gauge"], area_mm2=rb["surface"]["area_mm2"],
                        protected_unchanged=rb["protected_unchanged"])
        rows.append(dict(tool=o["tool"], result=data, feedback=o.get("feedback")))
    return dict(goal=payload["goal"], remaining=payload["remaining"], parameters=payload["parameters"],
                observations=rows, capabilities=[
                    {k: c["contract"][k] for k in ("name", "description", "inputs", "outputs", "writes")}
                    for c in payload["capabilities"] if c["available"]])


class Patch:
    build = staticmethod(build)
    inspect = staticmethod(inspect)


def run(pid, env, case):
    model_name, key = read_key(env)
    skill = Path("skills/cad_design/SKILL.md").read_text(encoding="utf8")
    folder = Path("runs/qwen-repair").resolve() / uuid4().hex
    folder.mkdir(parents=True)
    print(folder, case, flush=True)

    def save(file, data):
        with (folder / file).open("x", encoding="utf8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)

    exe = Path("D:/catia/win_b64/code/bin/CNEXT.exe")
    depth, gap = SHAPES[case]
    path = create_sheet(pid, exe, folder / "input", frame=True, frame_depth=depth, rail_gap=gap)
    roles = (*ROLES, "Guide")
    src = Source(pid, exe, "synthetic", path, digest(path),
                 tuple(Role(k, k, ("SheetGeometry",)) for k in roles))
    src.verify()
    ws = Workspace(src, folder, roles)
    calls = []

    def invoke(messages):
        context = project(json.loads(messages[-1]["content"]))
        messages[-1]["content"] = json.dumps(context, ensure_ascii=False)
        reply = request_json(HTTPSConnection("dashscope.aliyuncs.com", timeout=60),
                             "/compatible-mode/v1/chat/completions", model_name, messages, key)
        calls.append(reply)
        save(f"decision-{len(calls)}.json", dict(response=reply, request_hash=fingerprint(messages),
                                                    observed=context["observations"],
                                                    catalog=fingerprint(context["capabilities"])))
        print("decision", len(calls), reply.get("tool", list(reply)), flush=True)
        return reply

    model = decision_binding(skill, model_name, "qwen-synthetic-repair", invoke, trials=True)
    scope = Scope("fixture", "repair", "1")
    rules = knowledge(scope, (Rule("patch", "patch", scope, "clarification", "fixture", "1", RULE, "allow"),))
    scan = Binding(Tool("cad.inspect", "cad", "观察参考边端点 XYZ 毫米和闭合轮廓，返回可引用编号",
                        outputs=("edges", "loops", "closed_loop_count")), partial(observe, source=src))
    apply, query = callbacks(ws, Patch)
    bindings = [model, rules, scan]
    for op, description, inputs in (
            ("cad.fill", "根据完整闭合轮廓生成填充面。loop 必须是观测结果 loops 字典中的已有键，不能自行组合边名", ("loop:observed_id",)),
            ("cad.extrude_edge", "从起始边 South 沿 +Y 拉伸生成面，长度引用授权参数",
             ("edge:observed_id", "length:mm"))):
        tool = Tool(op, "cad", description, writes=True, inputs=inputs,
                    outputs=("artifact:observed_id", "readback"), checks=("检具", "保护面", "保存重开"))
        bindings.append(Binding(tool, apply, partial(validate, method=op), query,
                                planned_trial=True, report_root=str(folder)))
    parameter = Parameter("span", src.version, "cad.extrude_edge", "length", "mm", "trial",
                          {"actor": "fixture", "authorization": "synthetic-only", "value": 20.})
    phase = Stage("patch", "original", METHODS[0], ("matched", "protected_unchanged", "reopened_consistent"),
                  METHODS, alternatives=METHODS[1:])
    plan = StagePlan(folder.name, src.document, src.version, (phase,))
    app = assemble(*bindings, root=folder, revision="qwen-repair-v1", trial_tools=set(METHODS),
                   stage=plan.bind("patch"))
    task = Task(GOAL, src.version, frozenset(b.tool.name for b in bindings), 7, str(pid), src.document, (parameter,))
    run_id = app.create(task)
    print(run_id, flush=True)
    state = app.advance(run_id)
    save("state.json", state)
    attempts = []
    for row in state["observations"]:
        if row["tool"] not in METHODS:
            continue
        receipt = row["result"]
        _, protection, shape, _ = independent_audit(ws, receipt)
        measured = gauge(shape)
        if (not all(v["passed"] for v in protection.values()) or len(protection) != len(roles)
                or measured != receipt["readback"]["gauge"] or receipt["parent_version"] != src.version):
            raise ValueError("Independent measurement or baseline mismatch")
        attempts.append(dict(method=row["tool"], status=receipt["status"], area=shape["area_mm2"],
                             gauge=measured, artifact=receipt["artifact"], feedback=row.get("feedback")))
    src.verify()
    passed = bool(state["outcome"] == "review" and state["reason"] == "stage_checks_met"
                  and attempts and attempts[-1]["gauge"]["matched"])
    switched = (passed and len(attempts) > 1 and attempts[-2]["status"] == "check_failed"
                and attempts[-2]["method"] != attempts[-1]["method"])
    save("audit.json", dict(case=case, model=model_name, policy=model.tool.version, task=run_id,
                            attempts=attempts, passed=passed, switched=switched,
                            report=app.report_path(run_id).name if passed else None))
    print(state["outcome"], state.get("reason"), [(a["method"], a["area"]) for a in attempts], flush=True)
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--qwen-env", required=True, type=Path)
    parser.add_argument("--case", required=True, choices=SHAPES)
    args = parser.parse_args()
    run(args.pid, args.qwen_env, args.case)
