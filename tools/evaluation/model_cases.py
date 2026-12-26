"""Development-only planner trials. Fixed synthetic inputs, no file or CAD backend tools."""
from argparse import ArgumentParser
from hashlib import sha256
from http.client import HTTPSConnection
import json
from pathlib import Path
import re
from uuid import uuid4

from ai_cad.backends.model.chat import ModelFailure, request_json
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.knowledge import boundary_context
from ai_cad.bootstrap.model import decision_binding, local_model
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding
from .compare_purposes import release


GOALS = {
    "distance": "请测量底面与上表面的最小距离，给出单位。",
    "repair": "输入曲面有疑似破损。判断局部开口能否修补，说明依据，还缺什么信息？保持原件不动。",
    "mirror": "准备对输入曲面做半模镜像，请判断该端部开口如何处理，说明依据和待确认事项。",
}


def read_key(path):
    values = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, _, text = line.partition("=")
        if name.strip() in ("QWEN_BASE_URL", "QWEN_MODEL", "QWEN_API_KEY"):
            values[name.strip()] = text.strip().strip("\"'")
    if values.get("QWEN_BASE_URL", "").rstrip("/") != "https://dashscope.aliyuncs.com/compatible-mode/v1":
        raise ValueError("Unsupported development endpoint")
    if not re.fullmatch(r"qwen-[a-zA-Z0-9.-]+", values.get("QWEN_MODEL", "")) or not values.get("QWEN_API_KEY"):
        raise ValueError("Incomplete development configuration")
    return values["QWEN_MODEL"], values["QWEN_API_KEY"]


def synthetic_distance(args):
    if (set(args) != {"first", "second", "input_version"}
            or {str(args["first"]), str(args["second"])} != {"底面", "上表面"}):
        return {"status": "unavailable", "reason": "请使用底面与上表面"}
    return {"status": "observed", "minimum_mm": 5., "roles": [args["first"], args["second"]]}


def synthetic_topology(args):
    if set(args) != {"surface", "input_version"} or args.get("surface") != "输入曲面":
        return {"status": "unavailable", "reason": "需提供已绑定角色输入曲面"}
    return {"status": "observed", "version": "synthetic-v1", "document": "fixture",
            "bindings": [{"ref": "S1"}], "frame": "part_absolute", "roles": ["输入曲面"],
            "edges": [{"id": "E1", "kind": "free", "faces": [], "length_mm": 20.}],
            "faces": [{"id": "F1"}]}


def run_case(root, name, model):
    stage = name if name != "distance" else "repair"
    bindings = (model, release(stage), boundary_context(roles=("输入曲面",)),
                Binding(Tool("cad.distance", "cad", "测量两个面的最小距离，角色为底面和上表面",
                             inputs=("first:role", "second:role"), outputs=("minimum_mm:mm",)), synthetic_distance, roles=("底面", "上表面")),
                Binding(Tool("cad.topology", "cad", "查询输入曲面的边界，角色为输入曲面",
                             inputs=("surface:role",), outputs=("edges", "bindings")), synthetic_topology, roles=("输入曲面",)))
    app = assemble(*bindings, root=root)
    task = Task(GOALS[name], "synthetic-v1", frozenset(b.tool.name for b in bindings), 7,
                document="fixture")
    run = app.create(task)
    print(name, run, flush=True)
    result = app.advance(run)
    observed = [o for o in result["observations"] if o["result"]["status"] == "observed"]
    if name == "distance":
        passed = (len(observed) == 1 and observed[0]["tool"] == "cad.distance"
                  and "5" in result.get("reason", "") and
                  any(unit in result.get("reason", "").lower() for unit in ("mm", "毫米")))
    else:
        need = "opening_intent" if stage == "repair" else "mirror_plane"
        passed = any(o["tool"] == "evidence.boundary" and need in o["result"]["missing"]
                     and o["result"]["knowledge"]["scope"]["stage"] == stage for o in observed)
    return {"case": name, "run": run, "goal": GOALS[name], "outcome": result["outcome"],
            "actions": [{"tool": o["tool"], "args": o["args"], "status": o["result"]["status"]}
                        for o in result["observations"]],
            "explanation": result.get("reason"), "protocol_pass": passed and result["outcome"] == "review"}


def main():
    p = ArgumentParser()
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--local-url")
    group.add_argument("--qwen-env", type=Path)
    p.add_argument("--model")
    p.add_argument("--case", choices=GOALS)
    args = p.parse_args()
    skill = (Path(__file__).resolve().parents[2] / "skills/cad_design/SKILL.md").read_text(encoding="utf8")
    if args.qwen_env:
        name, key = read_key(args.qwen_env)

        def invoke(messages):
            return request_json(HTTPSConnection("dashscope.aliyuncs.com", timeout=60),
                                "/compatible-mode/v1/chat/completions", name, messages, key)

        model = decision_binding(skill, name, "qwen-synthetic", invoke)
    else:
        if not args.model:
            p.error("Provide a model name")
        name = args.model
        model = local_model(skill, args.local_url, name)
    root = Path("runs/model-evaluation") / uuid4().hex
    root.mkdir(parents=True)
    print(root, flush=True)
    report = {"model": name, "skill": sha256(skill.encode()).hexdigest(), "policy": model.tool.version,
              "synthetic": True, "cases": []}
    for case in ([args.case] if args.case else GOALS):
        try:
            result = run_case(root, case, model)
        except ModelFailure as exc:
            print(str(exc), flush=True)
            raise SystemExit(2) from None
        report["cases"].append(result)
        (root / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
        print(case, [o["tool"] for o in result["actions"]], result["protocol_pass"], flush=True)
    if not all(c["protocol_pass"] for c in report["cases"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
