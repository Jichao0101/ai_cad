"""Version-scoped read tools over a measured scene. Raw rows remain local."""
from functools import partial

from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from ai_cad.operators.geometry.neighborhood import breakpoints, connected, nearest, profile, region
from ai_cad.operators.geometry.scene import resolve, scene


QUERIES = {
    "cad.component": ("从任一面 owner 展开精确共点的连通分量，返回面号列表，孤立面返回自身。",
                      ("owner:observed_id",), ("owners:observed_ids",)),
    "cad.near": ("按一个曲面编号查询邻近面、边对及三点采样最小距离，不代表实际最小间隙",
                 ("owner:observed_id",), ("neighbors",)),
    "cad.region": ("按 1–4 个面 ID 查看局部数据。edges 为字典，需先查看结果再选具体边号数组，禁止把字典当数组传递。cycles 包括已有周界，same_perimeter 表示重复面。"
                   "displacements 是邻边位移，coincident 为四侧重合边号，空值表示未匹配。",
                   ("owners:observed_ids",), ("edges", "points", "cycles", "displacements")),
    "cad.page": ("从 next_edge 继续查相同曲面集合", ("owners:observed_ids", "cursor:observed_id"), ("edges", "points")),
    "cad.profile": ("查一条边的所属面、起中终点、弦方向及三点拟合曲率，非解析导数",
                    ("edge:observed_id",), ("profile",)),
    "cad.trace": ("检查并排序一组已观察的边，返回可引用的闭环或失败原因",
                  ("edges:observed_ids",), ("ordered:observed_ids", "closure")),
}


def catalog_summary(rows):
    return {s: dict(area_mm2=r["area_mm2"], center_mm=r["center_mm"],
                    free_count=sum(e["kind"] == "free" for e in r["edges"]))
            for s, r in rows.items()}


def evidence(history, version):
    observed = {}
    for event in history:
        row = event["result"]
        if row.get("version_scope") != version or row.get("status") != "observed":
            continue
        if event["tool"] == "cad.inspect":
            observed = {"rows": row["rows"], "edges": set(), "points": set()}
        elif observed and event["tool"] in ("cad.region", "cad.page", "cad.precision") and "edges" in row:
            observed["edges"].update(row["edges"])
            observed["points"].update(row["points"])
    return observed


def read(args, *, operation):
    version = args["input_version"]
    history = args["_context"]["observations"]
    facts = evidence(history, version)
    failure = dict(status="observed")
    if operation == "cad.trace":
        failure.update(closure="unverified", ordered=[])
    if not facts:
        return dict(failure, issue="需要当前输入的曲面目录")
    view, refs = scene(facts["rows"])
    result = dict(status="observed", version_scope=version)
    try:
        if operation == "cad.component":
            owners = connected(view, args["owner"])
            result.update(seed=args["owner"], owners=owners)

        elif operation == "cad.near":
            result.update(owner=args["owner"], neighbors=nearest(view, args["owner"]))
        elif operation in ("cad.region", "cad.page"):
            owners = args["owners"]
            if not isinstance(owners, list) or (operation == "cad.page" and not args.get("cursor")):
                raise ValueError("Expected a surface list")
            if operation == "cad.page" and not any(
                    e["tool"] in ("cad.region", "cad.page") and e["result"].get("version_scope") == version
                    and e["result"].get("owners") == owners and e["result"].get("next_edge") == args["cursor"]
                    for e in history):
                raise ValueError("Unknown cursor")
            result.update(region(view, owners, args.get("cursor")))
            result["external_contacts"] = sorted({e["owner"] for e in view["edges"].values()
                                                  if e["owner"] not in owners and set(e["ends"]) & result["points"].keys()})
        elif operation == "cad.profile":
            result.update(profile=profile(view, args["edge"]))
        elif operation == "cad.trace":
            if not set(args["edges"]) <= facts["edges"]:
                raise ValueError("Missing local edge observation")
            failure["breakpoints"] = breakpoints(view, args["edges"])
            failure["attempted"] = args["edges"]
            index = {e["id"]: k for k, e in refs.items()}
            loop = resolve(facts["rows"], args["edges"])
            result.update(ordered=[index[e["id"]] for e in loop], closure="closed")
        else:
            raise ValueError("Unknown query")
    except (KeyError, ValueError, TypeError) as exc:
        return dict(failure, issue=str(exc)[:100])
    return result


def queries():
    return tuple(Binding(Tool(name, "cad", description, kind="composite", inputs=inputs,
                              outputs=outputs, **({"proceed_when": ("closure", "closed")}
                                                  if name == "cad.trace" else {})),
                         partial(read, operation=name), contextual=True)
                 for name, (description, inputs, outputs) in QUERIES.items())
