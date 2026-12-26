"""Development only. Generate synthetic reference rails locally; never accept user CAD files."""
from argparse import ArgumentParser
from functools import partial
from itertools import combinations
from math import dist
from http.client import HTTPSConnection
import json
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
from ai_cad.core.catalog import Binding
from ai_cad.core.journal import fingerprint
from ai_cad.backends.catia.construction import protections
from ai_cad.backends.catia.inventory import open_readonly
from ai_cad.backends.catia.session import connect
from ai_cad.backends.catia.reader import _serial
from ai_cad.operators.geometry.scene import scene, resolve, sweep, incidence, translations
from ai_cad.operators.geometry.protection import compare_protected
from ai_cad.operators.geometry.construction import same_surface
from ai_cad.operators.geometry.roles import Role
from .model_cases import read_key, request_json
from .anonymous_frame import CASES, generate, gauge
from .zone_repair import independent_audit

GOAL = "查阅 patch 工程依据并观察全部匿名自由边，识别需要修复的 A 面区域。自主选择构造对象和参数引用，从 previews 比较可行的补片，请完整引用选中项的 tool 和 args 提交一个单步 plan。supports_projecting_inside 列出落入跨距内部的支撑面投影，注意不能覆盖已有面。touches 是共边支撑面，identical_existing 是重复面。逐项比较候选与已有面的重叠和共边数，核对读回。"
RULE = ("修复多张相邻窄面围合的中央矩形缺面。缺失的各侧沿两端齐平的侧边端点止。评价候选补片是否覆盖缺面、侧边是否与现有边吻合。"
        "修补区域与现有面内部不可重叠，应尽量共享不同面的完整边。单独存在的面不参与修补。保留全部输入面。引用实际边号和点号，不能修改检查。")
SPECS = {
    "cad.supported": ("对闭环边以各自所属面为支撑施加相切填充", ("edges:observed_ids",)),
    "cad.bridge": ("跨两条平行对边建多截面桥接曲面，按同向对齐", ("first:observed_id", "second:observed_id")),
    "cad.fill": ("edges 必须完整引用 previews 中同一行的 edges（或自行证明每个端点恰出现两次），创建仅位置连续的填充面。不得覆盖既有面", ("edges:observed_ids",)),
    "cad.sweep": ("沿两实测点 start 到 end 的位移向量拉伸所选直边 edge，使用观测返回的边号、起止点号，长度由点距计算。可直接引用 previews 中同一行的 edge,start,end 三个字符串，其他字段仅供评估",
                  ("edge:observed_id", "start:observed_id", "end:observed_id")),
}


def observe(args, workspace):
    if set(args) != {"input_version"}:
        raise ValueError("Unexpected observation scope")
    src = workspace.source
    with _serial:
        src.verify()
        with open_readonly(connect(src.pid, src.exe), src.copy) as doc:
            rows = protections(workspace, doc)
        src.verify()
    view, _ = scene(rows)
    summary = incidence(view)
    for cycle in summary["cycles"]:
        cycle["duplicates"] = [r for r in cycle["owners"]
                               if set(cycle["edges"]) == {k for k, e in view["edges"].items() if e["owner"] == r}]
    spans = translations(view)
    for span in spans:
        span["shared_count"] = sum(k is not None for k in span["coincident"])
        span["args"] = {k: span[k] for k in ("edge", "start", "end")}
    return dict(view, translations=spans, **summary, status="observed", rows=rows)


def span_preview(view, first, second):
    """Rectangular test fixtures only. Report overlap evidence for both supports."""
    ea, eb = (view["edges"][i] for i in (first, second))
    if ea["owner"] == eb["owner"]:
        raise ValueError("Expected different supports")
    p, q, r, s = [view["points"][i] for i in ea["ends"] + eb["ends"]]
    if dist(p, r) > dist(p, s):
        r, s = s, r
    if (dist([x-y for x, y in zip(p, q)], [x-y for x, y in zip(r, s)]) > 1e-6
            or dist(p, r) < 1e-6 or abs(dist(q, r)**2 - dist(p, q)**2 - dist(p, r)**2) > 1e-5):
        raise ValueError("Expected aligned parallel sections")
    axis = [y-x for x, y in zip(p, r)]
    norm2 = sum(t*t for t in axis)
    owners = [ea["owner"], eb["owner"]]
    def inside(other):
        v = sum((x-y)*d for x, y, d in zip(other["middle_mm"], p, axis))
        return 1e-7 < v < norm2-1e-7
    overlap = sorted({e["owner"] for e in view["edges"].values() if e["owner"] in owners and inside(e)})
    return dict(tool="cad.bridge", args=dict(first=first, second=second),
                touches=owners, span_mm=dist(p, r), supports_projecting_inside=overlap)


def references(method, args, rows):
    view, refs = scene(rows)
    if method == "cad.sweep":
        direction, length = sweep(view, args["edge"], args["start"], args["end"])
        edge = refs[args["edge"]]
        return dict(role=edge["role"], ref=edge["id"], direction=direction, length_mm=length)
    if method == "cad.bridge":
        info = span_preview(view, args["first"], args["second"])
        if info["supports_projecting_inside"]:
            raise ValueError("跨距覆盖已有支撑面 " + str(info["supports_projecting_inside"]))
        a, b = refs[args["first"]], refs[args["second"]]
        return dict(first=[a["role"], a["id"]], second=[b["role"], b["id"]],
                    orientation=1)
    loop = resolve(rows, args["edges"])
    if any(set(args["edges"]) == {k for k, e in refs.items() if e["role"] == role}
           for role in rows):
        raise ValueError("轮廓与已有面完全重复，违反保护约束。核对 previews 中所有工法的共边对象。")
    return dict(roles=[e["role"] for e in loop], refs=[e["id"] for e in loop])


def validate(task, args, history, *, method):
    facts = {o["tool"]: o["result"] for o in history}
    if (facts.get("knowledge.lookup", {}).get("decision") != "resolved"
            or "cad.inspect" not in facts or args["input_version"] != task.input_version
            or set(args) != {"input_version", *(s.split(":")[0] for s in SPECS[method][1])}):
        raise ValueError("Missing authority or geometry")
    references(method, args, facts["cad.inspect"]["rows"])


def build(ops, command, prior, *, target):
    original = ops.protected()
    method = command["tool"]
    data = references(method, command["args"], original)
    if method == "cad.sweep":
        ops.extrude_edge(data["role"], data["ref"], data["direction"], data["length_mm"])
    elif method == "cad.supported":
        ops.supported_fill(list(zip(data["roles"], data["refs"])))
    elif method == "cad.bridge":
        ops.bridge(**data)
    else:
        ops.fill(list(dict.fromkeys(data["roles"])), data["refs"])
    return dict(surface=ops.measure(), protected=original, derived=data)


def inspect(ops, command, initial, *, target):
    shape = ops.result()
    check = gauge(shape, target)
    links = ops.boundary_constraints() if target.get("tangent") else []
    linked = (not target.get("tangent") or (len(links) == len(shape["edges"]) and all(
        x["support"] and x["continuity"] == 1 for x in links)))
    protection = compare_protected(initial["protected"], ops.protected())
    preserved = all(x["passed"] for x in protection.values())
    consistent = same_surface(initial["surface"], shape)
    return dict(surface=ops.measure(), protected_regions=protection, protected_unchanged=preserved,
                reopened_consistent=consistent, gauge=check, constraints=links, tangent_constraint_met=linked, matched=linked and check["matched"],
                passed=linked and preserved and consistent and check["matched"])


def project(payload):
    rows = []
    for o in payload["observations"]:
        result = o["result"]
        data = {k: result[k] for k in ("status", "decision", "sources", "points", "edges", "point_owners", "cycles", "translations") if k in result}
        if "translations" in result:
            data["previews"] = [
                dict(tool="cad.fill", continuity="位置", args=dict(edges=c["edges"]), touches=c["owners"],
                     identical_existing=c["duplicates"]) for c in data.pop("cycles")]
            data["excluded_existing"] = [p["args"]["edges"] for p in data["previews"] if p["identical_existing"]]
            data["previews"] = [p for p in data["previews"] if not p["identical_existing"]]
            data["previews"].extend([dict(c, tool="cad.supported", continuity="与各支撑面显式相切") for c in data["previews"]])
            for first, second in combinations(data["edges"], 2):
                try:
                    data["previews"].append(span_preview(data, first, second))
                except ValueError:
                    continue
            for t in data.pop("translations"):
                data["previews"].append(dict(tool="cad.sweep", args=t["args"], length_mm=t["length_mm"],
                                             coincident=t["coincident"], touches=sorted({
                                                 data["edges"][e]["owner"] for e in t["coincident"] if e})))
        if "readback" in result:
            rb = result["readback"]
            data.update(tangent_constraint_met=rb["tangent_constraint_met"], gauge=rb["gauge"], area_mm2=rb["surface"]["area_mm2"],
                        protected_unchanged=rb["protected_unchanged"])
        rows.append(dict(tool=o["tool"], result=data, feedback=o.get("feedback")))
    return dict(goal=payload["goal"], remaining=payload["remaining"],
                observations=rows, capabilities=[
                    {k: c["contract"][k] for k in ("name", "description", "inputs", "outputs", "writes")}
                    for c in payload["capabilities"] if c["available"]])


class Patch:
    build = staticmethod(build)
    inspect = staticmethod(inspect)


def run(pid, env, case, tangent=False):
    model_name, key = read_key(env)
    skill = Path("skills/cad_design/SKILL.md").read_text(encoding="utf8")
    folder = Path("runs/qwen-geometry").resolve() / uuid4().hex
    folder.mkdir(parents=True)
    print(folder, case, flush=True)

    def save(file, data):
        with (folder / file).open("x", encoding="utf8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)

    exe = Path("D:/catia/win_b64/code/bin/CNEXT.exe")
    path, roles, target = generate(pid, exe, folder / "input", case)
    target["tangent"] = tangent
    src = Source(pid, exe, "synthetic", path, digest(path),
                 tuple(Role(k, k, ("Geometry",)) for k in roles))
    src.verify()
    ws = Workspace(src, folder, roles)
    calls = []

    def invoke(messages):
        payload = json.loads(messages[-1]["content"])
        context = project(payload)
        messages[-1]["content"] = json.dumps(context, ensure_ascii=False) + "\n" + GOAL + ("\n"+spec if any(o["tool"] == "knowledge.lookup" for o in context["observations"]) else "")
        observed = next((o["result"] for o in payload["observations"] if o["tool"] == "cad.inspect"), None)
        for retry in range(3):
            reply = request_json(HTTPSConnection("dashscope.aliyuncs.com", timeout=60),
                                 "/compatible-mode/v1/chat/completions", model_name, messages, key)
            calls.append(reply)
            save(f"decision-{len(calls)}.json", dict(response=reply, request_hash=fingerprint(messages),
                                                        observed=context["observations"],
                                                        catalog=fingerprint(context["capabilities"])))
            print("decision", len(calls), reply.get("tool", list(reply)), flush=True)
            if not observed or not isinstance(reply, dict):
                return reply
            try:
                item, = reply.get("plan", [reply])
                op = item.get("tool")
                if op not in SPECS:
                    return reply
                references(op, item["args"], observed["rows"])
                return reply
            except (AttributeError, KeyError, TypeError, ValueError) as exc:
                if retry == 2:
                    return reply
                messages.extend([dict(role="assistant", content=json.dumps(reply, ensure_ascii=False)),
                                 dict(role="user", content="写入前校验失败，未执行。"+str(exc)[:100]+
                                      "。重新比较全部工具与几何候选，选择符合约束的一个操作，按 plan 格式提交。")])


    model = decision_binding(skill, model_name, "qwen-synthetic-geometry", invoke, trials=True)
    scope = Scope("fixture", "repair", "1")
    spec = RULE + ("每条接缝都必须有可随支撑面更新的显式相切约束，几何重合仍需检查关联属性。" if tangent else "")
    rules = knowledge(scope, (Rule("patch", "patch", scope, "clarification", "fixture", "1", spec, "allow"),))
    scan = Binding(Tool("cad.inspect", "cad", "全部边、点、最短环与跨面邻边的可选平移。previews 的 identical_existing 是完全重复的已有面编号，重复不符合设计要求；previews 的 coincident 显示候选四边与实测边的重合情况，null 表示无对应边。无预选。",
                        outputs=("edges", "points")), partial(observe, workspace=ws))
    apply, query = callbacks(ws, Patch, target=target)
    bindings = [model, rules, scan]
    for op, (description, inputs) in SPECS.items():
        tool = Tool(op, "cad", description, writes=True, inputs=inputs,
                    outputs=("artifact:observed_id", "readback"), checks=("检具", "保护面", "保存重开"))
        bindings.append(Binding(tool, apply, partial(validate, method=op), query,
                                planned_trial=True, report_root=str(folder)))
    methods = tuple(SPECS)
    phase = Stage("patch", "original", methods[0], ("matched", "protected_unchanged", "reopened_consistent"),
                  methods, alternatives=methods[1:])
    plan = StagePlan(folder.name, src.document, src.version, (phase,))
    app = assemble(*bindings, root=folder, revision="qwen-geometry-v2", trial_tools=set(methods),
                   stage=plan.bind("patch"))
    task = Task(GOAL, src.version, frozenset(b.tool.name for b in bindings), 7, str(pid), src.document)
    run_id = app.create(task)
    print(run_id, flush=True)
    state = app.advance(run_id)
    save("state.json", state)
    attempts = []
    for row in state["observations"]:
        if row["tool"] not in methods or not row["result"].get("artifact"):
            continue
        receipt = row["result"]
        _, protection, shape, _ = independent_audit(ws, receipt, sections=row["tool"] == "cad.bridge")
        measured = gauge(shape, target)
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
                            target=target, attempts=attempts, passed=passed, switched=switched,
                            report=app.report_path(run_id).name if passed else None))
    print(state["outcome"], state.get("reason"), [(a["method"], a["area"]) for a in attempts], flush=True)
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--qwen-env", required=True, type=Path)
    parser.add_argument("--case", required=True, choices=CASES)
    parser.add_argument("--tangent", action="store_true")
    args = parser.parse_args()
    run(args.pid, args.qwen_env, args.case, args.tangent)
