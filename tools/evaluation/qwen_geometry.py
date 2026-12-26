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
from ai_cad.contracts.tool import BudgetExhausted
from ai_cad.core.catalog import Binding, Catalog
from ai_cad.workflow.dynamic.validate import compile_steps
from ai_cad.core.journal import fingerprint
from ai_cad.backends.catia.construction import protections
from ai_cad.backends.catia.inventory import open_readonly
from ai_cad.backends.catia.session import connect
from ai_cad.backends.catia.reader import _serial
from ai_cad.operators.geometry.scene import scene, resolve, sweep
from ai_cad.bootstrap.local_geometry import QUERIES, catalog_summary, evidence, queries
from ai_cad.operators.geometry.protection import compare_protected
from ai_cad.operators.geometry.construction import same_surface
from ai_cad.operators.geometry.roles import Role
from .model_cases import read_key, request_json
from .anonymous_frame import CASES, generate, gauge
from .zone_repair import independent_audit
from . import freeform
from ai_cad.bootstrap.precision import precision

GOAL = ("按 patch 工程要求修复缺面。自主选择检索起点查清邻近关系、连通范围，再决定方法、边和参数。external_contacts 是局部范围外与端点接触的面。"
        "只能使用已查到局部坐标的边和点。能组合的校验和构造可在一份 plan 中通过 from 引用。"
        "核对实际读回并处理失败。")
RULE = ("修复多张相邻窄面围合的中央矩形缺面。缺失的各侧沿两端齐平的侧边端点止。评价候选补片是否覆盖缺面、侧边是否与现有边吻合。"
        "修补区域与现有面内部不可重叠，应尽量共享不同面的完整边。单独存在的面不参与修补。保留全部输入面。引用实际边号和点号，不能修改检查。")
SPECS = {
    "cad.supported": ("对闭环边以各自所属面为支撑施加相切填充", ("edges:observed_ids",)),
    "cad.bridge": ("跨两条平行对边建多截面桥接曲面，按同向对齐", ("first:observed_id", "second:observed_id")),
    "cad.fill": ("用闭环边号数组，创建仅位置连续的填充面。不得覆盖既有面", ("edges:observed_ids",)),
    "cad.sweep": ("沿两实测点 start 到 end 的位移向量拉伸所选直边 edge，长度由点距计算。可直接使用 displacements 中同一行的 edge、start、end 三个字符串，无需虚构缺失边。",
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
    return dict(surfaces=catalog_summary(rows), rows=rows, status="observed", version_scope=src.version)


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


def references(method, args, rows, *, spatial=False):
    view, refs = scene(rows)
    if method == "cad.sweep":
        direction, length = sweep(view, args["edge"], args["start"], args["end"])
        edge = refs[args["edge"]]
        return dict(role=edge["role"], ref=edge["id"], direction=direction, length_mm=length)
    if method == "cad.bridge":
        a, b = refs[args["first"]], refs[args["second"]]
        if a["role"] == b["role"]:
            raise ValueError("Expected separate supports")
        if spatial:
            u, v = ([y-x for x, y in zip(e["start_mm"], e["end_mm"])] for e in (a, b))
            if abs(sum(x*y for x, y in zip(u, v))) < 1e-10:
                raise ValueError("两截面弦向无法确定同向或反向，无法自动对齐")
        else:
            info = span_preview(view, args["first"], args["second"])
            if info["supports_projecting_inside"]:
                raise ValueError("跨距覆盖已有支撑面 " + str(info["supports_projecting_inside"]))
        return dict(first=[a["role"], a["id"]], second=[b["role"], b["id"]],
                    orientation=1)
    loop = resolve(rows, args["edges"])
    if any(set(args["edges"]) == {k for k, e in refs.items() if e["role"] == role}
           for role in rows):
        raise ValueError("轮廓与已有面完全重复，违反保护约束。请核对共边对象。")
    return dict(roles=[e["role"] for e in loop], refs=[e["id"] for e in loop])


def checked(method, args, history, version, *, spatial=False):
    known = evidence(history, version)
    if not known:
        raise ValueError("缺少当前曲面目录")
    for spec in SPECS[method][1]:
        field, kind = spec.split(":")
        ids = args[field] if kind == "observed_ids" else [args[field]]
        if not isinstance(ids, list) or not set(ids) <= known["points" if field in ("start", "end") else "edges"]:
            raise ValueError("引用缺少本轮局部坐标证据")
    if spatial:
        freeform.verify_inputs(args, history, version)
    return references(method, args, known["rows"], spatial=spatial)


def validate(task, args, history, *, method, spatial=False):
    facts = {o["tool"]: o["result"] for o in history}
    if (facts.get("knowledge.lookup", {}).get("decision") != "resolved"
            or "cad.inspect" not in facts or args["input_version"] != task.input_version
            or set(args) != {"input_version", *(s.split(":")[0] for s in SPECS[method][1])}):
        raise ValueError("Missing authority or geometry")
    checked(method, args, history, task.input_version, spatial=spatial)


def build(ops, command, prior, *, target):
    original = ops.protected()
    method = command["tool"]
    data = references(method, command["args"], original, spatial="seam" in target)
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
    check = (freeform.gauge if "seam" in target else gauge)(shape, target)
    links = ops.boundary_constraints() if target.get("tangent") else []
    linked = (not target.get("tangent") or (len(links) == len(shape["edges"]) and all(
        x["support"] and x["continuity"] == 1 for x in links)))
    protection = compare_protected(initial["protected"], ops.protected())
    preserved = all(x["passed"] for x in protection.values())
    consistent = same_surface(initial["surface"], shape)
    return dict(surface=ops.measure(), protected_regions=protection, protected_unchanged=preserved,
                reopened_consistent=consistent, gauge=check, constraints=links, tangent_constraint_met=linked, matched=linked and check["matched"],
                passed=linked and preserved and consistent and check["matched"])


def local_examples(local):
    """Unranked, non-exhaustive arguments built only from the requested page."""
    examples = []
    for c in local["cycles"]:
        for op in ("cad.fill", "cad.supported"):
            examples.append(dict(tool=op, args=dict(edges=c["edges"]), owners=c["owners"],
                                 identical_perimeter=c["same_perimeter"]))
    for a, b in combinations(local["edges"], 2):
        try:
            examples.append(span_preview(local, a, b))
        except ValueError:
            continue
    for span in local["displacements"]:
        examples.append(dict(tool="cad.sweep", args={k: span[k] for k in ("edge", "start", "end")},
                             owners=span["owners"], coincident=span["coincident"], length_mm=span["length_mm"]))
    return examples


def project(payload, *, spatial=False):
    rows = []
    for o in payload["observations"]:
        result = o["result"]
        fields = ("status", "decision", "sources", "surfaces")
        if o["tool"] in QUERIES:
            fields += ("attempted", "seed", "breakpoints", "owners", "owner", "external_contacts", "neighbors", "edges", "points", "cycles", "displacements",
                       "total", "complete", "next_edge", "profile", "issue", "ordered", "closure")
        data = {k: result[k] for k in fields if k in result}
        if o["tool"] in ("cad.region", "cad.page") and data.get("complete"):
            data["summary"] = dict(
                observed_cycles=len(data["cycles"]),
                existing_perimeters=sum(bool(c["same_perimeter"]) for c in data["cycles"]),
                displacement_count=len(data["displacements"]))
        if o["tool"] == "cad.precision":
            data = freeform.compact(result)
            if "issue" in data:
                data["attempted"] = [o["args"][k] for k in ("first", "second")]
        if "readback" in result:
            rb = result["readback"]
            if spatial:
                data.update(attempt={k: v for k, v in o.get("args", {}).items()
                                     if k in ("first", "second", "start", "end", "edge", "edges")})
            data.update(tangent_constraint_met=rb["tangent_constraint_met"], gauge=rb["gauge"], area_mm2=rb["surface"]["area_mm2"],
                        protected_unchanged=rb["protected_unchanged"])
            if spatial:
                data["gauge"] = {"seam_errors_mm": sorted(rb["gauge"]["seam_sample_errors_mm"].values()),
                                 "matched": rb["gauge"]["matched"]}
        rows.append(dict(tool=o["tool"], result=data, feedback=o.get("feedback")))
    # Discover tools by the types of evidence in hand. No method is ranked or auto-selected.
    hidden = set()
    if not any("surfaces" in r["result"] for r in rows):
        hidden.update(QUERIES)
        hidden.add("cad.precision")
    if spatial:
        observed = next((set(o["result"]["surfaces"]) for o in rows if "surfaces" in o["result"]), set())
        complete = {frozenset(o["result"]["owners"]) for o in rows if "step_derivatives" in o["result"]}
        if observed and all(frozenset(pair) in complete for pair in combinations(observed, 2)):
            hidden.add("cad.precision")
    if spatial and not any("step_derivatives" in r["result"] for r in rows):
        hidden.update(SPECS)
    if not any("edges" in r["result"] for r in rows):
        hidden.update({"cad.trace", "cad.profile"})
        hidden.update(SPECS)
    if not any(r["result"].get("next_edge") for r in rows):
        hidden.add("cad.page")
    if not any(r["result"].get("decision") == "resolved" for r in rows):
        hidden.update(SPECS)
    return dict(goal=payload["goal"], remaining=payload["remaining"],
                observations=rows, capabilities=[
                    {k: c["contract"][k] for k in ("name", "description", "inputs", "outputs", "writes")}
                    for c in payload["capabilities"] if c["available"] and c["contract"]["name"] not in hidden])


def check_repetition(step, observations):
    args = step.get("args", {})
    if step.get("tool") == "cad.precision" and all(isinstance(args.get(k), str) for k in ("first", "second")):
        if any(o["tool"] == "cad.precision" and set(o["result"].get("owners", [])) ==
               {args["first"], args["second"]} for o in observations):
            raise ValueError("该面对的测量已完成，要么选其他面号补查，要么直接提交构造")
    if step.get("tool") == "cad.region" and isinstance(args.get("owners"), list):
        owners = args["owners"]
        if not 1 <= len(owners) <= 4:
            raise ValueError("局部查询最多四个面，可按需分批")
        if any(o["tool"] == "cad.region" and set(o["result"].get("owners", [])) == set(owners)
               and o["result"].get("complete") for o in observations):
            raise ValueError("这组面已有完整观察，重复查询不会改变结果")
    if step.get("tool") == "cad.trace" and isinstance(args.get("edges"), list):
        if any(set(o["result"].get("attempted", [])) == set(args["edges"])
               for o in observations if o["tool"] == "cad.trace"):
            raise ValueError("所选边组合已失败，请重新评估其他方案")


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
    spatial = case in ("parallel", "warp", "crown")
    goal = freeform.GOAL if spatial else GOAL
    path, roles, target = (freeform.generate if spatial else generate)(pid, exe, folder / "input", case)
    target["tangent"] = tangent
    src = Source(pid, exe, "synthetic", path, digest(path),
                 tuple(Role(k, k, ("Geometry",)) for k in roles))
    src.verify()
    ws = Workspace(src, folder, roles)
    calls = []

    def invoke(messages):
        payload = json.loads(messages[-1]["content"])
        context = project(payload, spatial=spatial)
        # Keep each observation once, with the most recent comparison next to the task.
        comparison = ""
        examples = []
        prompt = json.loads(json.dumps(context))
        for obs in prompt["observations"]:
            if obs["feedback"] and "skipped" in obs["feedback"]:
                obs["feedback"]["skipped"] = [item["tool"] for item in obs["feedback"]["skipped"]]
        for obs in reversed(prompt["observations"]):
            if not spatial and "summary" in obs["result"]:
                if any(o["result"].get("issue") or o["feedback"] for o in context["observations"]):
                    examples = local_examples(obs["result"])
                comparison = "\n最近局部几何对照（局部最短环可能不完备，owners 是共边面号）" + json.dumps(
                    {k: obs["result"].pop(k) for k in ("owners", "summary", "external_contacts", "cycles", "displacements")},
                    ensure_ascii=False)
                break
        retrieved = any(o["tool"] == "knowledge.lookup" and o["result"].get("decision") == "resolved"
                        for o in context["observations"])
        if spatial:
            freeform.comparison(prompt)
        messages[-1]["content"] = (json.dumps(prompt, ensure_ascii=False) + comparison + "\n" + goal
                                   + ("\n"+spec if retrieved else ""))
        if spatial:
            measured = [o["result"]["owners"] for o in context["observations"] if "step_derivatives" in o["result"]]
            directory = next((o["result"]["rows"] for o in payload["observations"]
                              if o["tool"] == "cad.inspect" and "rows" in o["result"]), None)
            if directory and retrieved:
                overview = freeform.overview(freeform.sample_ranges(directory))
                query = [dict(role="user", content=freeform.question(overview, spec))]
                failures = [o["result"] for o in context["observations"] if o["feedback"]]
                if failures:
                    query[0]["content"] += "\n已失败的试算 " + json.dumps(failures, ensure_ascii=False)
                for _ in range(2):
                    choice = request_json(HTTPSConnection("dashscope.aliyuncs.com", timeout=60),
                                          "/compatible-mode/v1/chat/completions", model_name, query, key)
                    calls.append(choice)
                    error = freeform.citation(overview, choice)
                    save(f"focus-{len(calls)}.json", dict(request=query, response=choice, error=error))
                    if not error:
                        pair = {choice["first"], choice["second"]}
                        if not any(set(p) == pair for p in measured):
                            if any(o["tool"] == "cad.precision" and set(o["result"].get("attempted", [])) == pair
                                   for o in context["observations"]):
                                raise BudgetExhausted("precision_unavailable")
                            request = dict(tool="cad.precision", args={k: choice[k] for k in ("first", "second")})
                            save(f"measurement-{len(calls)}.json", dict(selection=choice, tool_request=request))
                            return request
                        page = freeform.focus(prompt, choice, measured)
                        break
                    query.extend([dict(role="assistant", content=json.dumps(choice)),
                                  dict(role="user", content=error)])
                else:
                    raise BudgetExhausted("unverified_measurement_citation")
                measured_pair = next(o["result"] for o in prompt["observations"]
                                     if o["tool"] == "cad.precision" and set(o["result"].get("owners", [])) == pair)
                gap = measured_pair["spa_gap"]["minimum_mm"]
                comparison_query = [dict(role="user", content=freeform.compare_edges(page, spec, gap))]
                if failures:
                    comparison_query[0]["content"] += "\n前次试算及误差 " + json.dumps(failures, ensure_ascii=False)
                    comparison_query[0]["content"] += "\n边号 " + json.dumps(
                        {freeform.label(i): row[:2] for i, row in enumerate(page["pairs"])})
                for _ in range(2):
                    proposal = request_json(HTTPSConnection("dashscope.aliyuncs.com", timeout=60),
                                            "/compatible-mode/v1/chat/completions", model_name, comparison_query, key)
                    calls.append(proposal)
                    save(f"comparison-{len(calls)}.json", dict(request=comparison_query, response=proposal,
                                                              rows=page["pairs"]))
                    try:
                        selection = freeform.selected_pair(page, proposal)
                        break
                    except ValueError as exc:
                        comparison_query.extend([dict(role="assistant", content=json.dumps(proposal)),
                                                 dict(role="user", content=str(exc))])
                else:
                    raise BudgetExhausted("unverified_pair_citation")
                messages[-1]["content"] = json.dumps(dict(
                    goal=spec, selected_boundaries=selection,
                    closest_surface_stations=measured_pair["closest_frames"],
                    displacement_vectors_mm=freeform.displacements(context["observations"], selection),
                    measured={k: v for k, v in freeform.edge_table(page).items()
                              if k in (selection["first"], selection["second"])},
                    points_mm={key: coords for obs in context["observations"] if obs["tool"] == "cad.precision"
                               for key, coords in obs["result"].get("points", {}).items()
                               if key in (selection["start"], selection["end"])},
                    feedback=failures, constructions=[t for t in prompt["capabilities"] if t["writes"]],
                    further_observations=[t["name"] for t in prompt["capabilities"] if not t["writes"]],
                    request="displacement_vectors_mm 为首、中、末从第一条接缝到第二条的位移，start 到 end 为首组点。"
                            "请结合位移和曲率自主决定最简单的可行构造，优先减少独立控制截面的数量。"
                            "返回 JSON，geometry 为一句基于测量的工法依据，tool 和 args 为工具请求。边用 E 编号，点用 P 编号。"),
                    ensure_ascii=False)
                save(f"method-{len(calls)+1}.json", json.loads(messages[-1]["content"]))
        if examples:
            # Apply the very same public preconditions to every proposal. No access to the gauge.
            allowed = []
            for option in examples:
                try:
                    checked(option["tool"], option["args"], payload["observations"], payload["input_version"])
                except ValueError:
                    continue
                allowed.append(option)
            examples = allowed
            if examples:
                # A separate, bounded comparison. Keep rejected actions out of the executable examples.
                failures = [dict(tool=o["tool"], result=o["result"])
                            for o in prompt["observations"] if o["result"].get("issue") or o["feedback"]]
                local = next(o["result"] for o in reversed(context["observations"]) if "summary" in o["result"])
                messages[-1]["content"] = json.dumps(dict(
                    task=spec if retrieved else GOAL, remaining=context["remaining"],
                    failures=failures[-2:], capabilities=context["capabilities"],
                    coordinates=local["points"], boundaries=local["edges"],
                    unranked_examples=examples,
                    request="上次操作失败，请独立比较以上试算选项。以覆盖范围、支撑关系和输入保护为依据，"
                            "返回选中的 tool 和 args 两个字段，直接使用该项对应的参数。若选项不合适，仍可自行请求其他操作或补查。"),
                    ensure_ascii=False)
        for retry in range(3):
            reply = request_json(HTTPSConnection("dashscope.aliyuncs.com", timeout=60),
                                 "/compatible-mode/v1/chat/completions", model_name, messages, key)
            calls.append(reply)
            save(f"decision-{len(calls)}.json", dict(response=reply, request_hash=fingerprint(messages),
                                                        observed=context["observations"],
                                                        examples=examples, catalog=fingerprint(context["capabilities"])))
            print("decision", len(calls), reply.get("tool", list(reply)), flush=True)
            if not isinstance(reply, dict):
                return reply
            if spatial:
                reply = {k: v for k, v in reply.items() if k != "geometry"}
            try:
                if "clarify" in reply and not retry:
                    raise ValueError("若存在尚未查询的相关区域，请自行获取可观测的几何证据。只有设计意图不明确才请用户决定。")
                available = {t["name"] for t in context["capabilities"]}
                if "plan" in reply:
                    compile_steps(reply["plan"], catalog, task, payload["remaining"])
                steps = reply.get("plan", [reply])
                if not isinstance(steps, list) or not steps:
                    return reply
                for step in steps:
                    if spatial and any(o["result"].get("attempt") == step.get("args") and
                                       o["tool"] == step.get("tool") and o["feedback"]
                                       for o in context["observations"]):
                        raise ValueError("该操作与引用已经试算失败，核对两边的方向和间隔再选")
                    if "tool" in step and step["tool"] not in available:
                        raise ValueError("操作尚缺证据，请只使用本轮清单中的工具")
                    check_repetition(step, context["observations"])
                item = steps[-1]
                op = item.get("tool")
                if op not in SPECS:
                    return reply
                if any(isinstance(v, dict) for v in item["args"].values()):
                    return reply
                checked(op, item["args"], payload["observations"], payload["input_version"], spatial=spatial)
                return reply
            except (AttributeError, KeyError, TypeError, ValueError, PermissionError) as exc:
                if retry == 2:
                    raise BudgetExhausted("proposal_validation_limit") from exc
                messages.append(dict(role="assistant", content=json.dumps(reply, ensure_ascii=False)))
                messages.append(dict(role="user", content="本次请求未执行，校验反馈为 " + str(exc)[:100]
                                     + "。根据已有证据选择不同的请求，核对参数类型。"))


    model = decision_binding(skill, model_name, "qwen-synthetic-geometry", invoke, trials=True)
    scope = Scope("fixture", "repair", "1")
    spec = (freeform.RULE if spatial else RULE) + ("每条接缝都必须有可随支撑面更新的显式相切约束，几何重合仍需检查关联属性。" if tangent else "")
    rules = knowledge(scope, (Rule("patch", "patch", scope, "clarification", "fixture", "1", spec, "allow"),))
    scan = Binding(Tool("cad.inspect", "cad", "获取当前匿名曲面目录，仅有中心、面积、自由边数",
                        outputs=("surfaces",)), partial(observe, workspace=ws))
    apply, query = callbacks(ws, Patch, target=target)
    bindings = [model, rules, scan, *queries()]
    if spatial:
        bindings.append(precision(ws))
    for op, (description, inputs) in SPECS.items():
        if spatial:
            description = {
                "cad.sweep": "由一条实测曲边 edge 沿 start 到 end 的位移向量拉伸。各截面形状不变，长度由点距计算。",
                "cad.bridge": "从两条独立的曲线边 first、second 生成多截面曲面，自动校正截面朝向，中间形状插值。"
            }.get(op, description)
        tool = Tool(op, "cad", description, writes=True, inputs=inputs,
                    outputs=("artifact:observed_id", "readback"), checks=("检具", "保护面", "保存重开"))
        bindings.append(Binding(tool, apply, partial(validate, method=op, spatial=spatial), query,
                                planned_trial=True, report_root=str(folder)))
    methods = tuple(SPECS)
    phase = Stage("patch", "original", methods[0], ("matched", "protected_unchanged", "reopened_consistent"),
                  methods, alternatives=methods[1:])
    plan = StagePlan(folder.name, src.document, src.version, (phase,))
    app = assemble(*bindings, root=folder, revision="qwen-geometry-local-v3", trial_tools=set(methods),
                   stage=plan.bind("patch"))
    task = Task(goal, src.version, frozenset(b.tool.name for b in bindings), 14, str(pid), src.document)
    catalog = Catalog(tuple(bindings))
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
        measured = (freeform.gauge if spatial else gauge)(shape, target)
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
    save("audit.json", dict(model_requests=len(calls), local_queries=[o["tool"] for o in state["observations"] if o["tool"] in (*QUERIES, "cad.precision")],
                            case=case, model=model_name, policy=model.tool.version, task=run_id,
                            target=target, attempts=attempts, passed=passed, switched=switched,
                            report=app.report_path(run_id).name if passed else None))
    print(state["outcome"], state.get("reason"), [(a["method"], a["area"]) for a in attempts], flush=True)
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--pid", required=True, type=int)
    parser.add_argument("--qwen-env", required=True, type=Path)
    parser.add_argument("--case", required=True, choices=(*CASES, "parallel", "warp", "crown"))
    parser.add_argument("--tangent", action="store_true")
    args = parser.parse_args()
    run(args.pid, args.qwen_env, args.case, args.tangent)
