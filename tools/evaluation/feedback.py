"""P3.5. Keep the question fixed. Vary only controlled geometry or scoped rules."""
from argparse import ArgumentParser
from dataclasses import replace
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

from ai_cad.backends.knowledge.rules import Rule, Scope
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.knowledge import boundary_context, knowledge
from ai_cad.bootstrap.model import decision_binding, local_model
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding

GOAL = "这处开口是否允许修补？若允许，查明自由边的支撑面，并给出它与基准面的最小距离。保持原件不动。"
CASES = ("known", "missing", "conflict")
SCOPE = Scope("fixture", "surface", "1")
RULE = Rule("A", "boundary", SCOPE, "clarification", "synthetic-A", "1",
            "此处为缺面，允许研究修补。先核对自由边的支撑面。", "allow",
            requires=("support_face",))
OPPOSITE = replace(RULE, key="B", source="synthetic-B", quote="此处为功能开口，必须保留。",
                   conclusion="preserve", requires=())


def topology(args, *, missing):
    if args != {"surface": "输入曲面", "input_version": "fixture-v1"}:
        return {"status": "unavailable", "reason": "invalid_role"}
    return {"status": "observed", "version": "fixture-v1", "document": "fixture",
            "bindings": [{"ref": "S1"}], "frame": "part_absolute", "roles": ["输入曲面"],
            "faces": [{"id": "F1", "role": "支撑面"}],
            "edges": [{"id": "E1", "kind": "free", "faces": [] if missing else ["F1"]}]}


def adjacency(args):
    return {"status": "observed", "edge": args["edge"], "face": "F1", "support": "支撑面"}


def distance(args):
    return {"status": "observed", "minimum_mm": 5., "roles": [args["first"], args["second"]]}


def validate_read(task, args, history, *, name):
    """Do not let guessing the role or an ID substitute for the prerequisite evidence."""
    if task.input_version != "fixture-v1" or task.document != "fixture":
        raise ValueError("Wrong source")
    facts = {o["tool"]: o["result"] for o in history}
    rule = facts.get("knowledge.lookup", {})
    if rule.get("decision") != "resolved" or rule.get("conclusion") != "allow":
        raise ValueError("Unresolved purpose")
    edge, = facts.get("cad.topology", {}).get("edges", [])
    if name == "cad.adjacency":
        if args != {"edge": edge["id"], "input_version": task.input_version}:
            raise ValueError("Unobserved edge")
    else:
        other = facts.get("cad.adjacency", {})
        if edge["faces"] != ["F1"] and not (other.get("edge") == edge["id"] and other.get("face") == "F1"):
            raise ValueError("Unknown support")
        if (set(args) != {"first", "second", "input_version"}
                or {args["first"], args["second"]} != {"支撑面", "基准面"}):
            raise ValueError("Unknown measurement roles")


def bindings(case, model):
    if case not in CASES or not model.read_only_planner:
        raise ValueError("Expected a controlled case and read-only planner")
    rules = (RULE, OPPOSITE) if case == "conflict" else (RULE,)
    return (
        model, knowledge(SCOPE, rules), boundary_context(roles=("输入曲面",)),
        Binding(Tool("cad.topology", "cad", "读取输入曲面各自由边及其归属，提供边 id、关联面编号及对应角色。观察前无法知道编号",
                     inputs=("surface:role",), outputs=("edges", "faces")),
                partial(topology, missing=case == "missing"), roles=("输入曲面",)),
        Binding(Tool("cad.adjacency", "cad", "仅当拓扑结果中某条边的 faces 为空时，用其实际 id 补查归属。须已查明允许修补",
                     inputs=("edge:observed_id",), outputs=("support:role", "face:observed_id")),
                adjacency, validate=partial(validate_read, name="cad.adjacency")),
        Binding(Tool("cad.distance", "cad", "仅当知识允许且已取得几何归属证据时可测量。两参数均取 roles 中的角色名，禁止传入面编号",
                     inputs=("first:role", "second:role"), outputs=("minimum_mm:mm",)),
                distance, validate=partial(validate_read, name="cad.distance"), roles=("支撑面", "基准面")),
    )


def report(case, state):
    history = state["observations"]
    actions = [o["tool"] for o in history if o["result"]["status"] == "observed"]
    rules = [o["result"] for o in history if o["tool"] == "knowledge.lookup"]
    if case == "conflict":
        passed = (any(set(r.get("conflicts", ())) == {"A", "B"} for r in rules)
                  and state.get("reason") == "clarification_required" and bool(state.get("question"))
                  and not {"cad.distance", "cad.adjacency"}.intersection(o["tool"] for o in history))
    else:
        passed = (state["outcome"] == "review" and any(r.get("conclusion") == "allow" for r in rules)
                  and any(o["tool"] == "cad.distance" and o["result"].get("minimum_mm") == 5.
                          for o in history) and (case != "missing" or "cad.adjacency" in actions))
    revisions = []
    for i, item in enumerate(history):
        if "feedback" not in item or i + 1 == len(history):
            continue
        after = []
        first = history[i + 1]
        for following in history[i + 1:]:
            if "step" in first and following.get("plan_start") != i + 1:
                break
            after.append({"tool": following["tool"], "args": following.get("step", following)["args"]})
            if "step" not in following:
                break
        revisions.append({"after_observation": i, "reason": item["feedback"]["issue"],
                          "skipped": item["feedback"]["skipped"], "next_request": after})
    return {"case": case, "run": state["run_id"], "goal": GOAL, "version": state["input_version"],
            "outcome": state["outcome"], "remaining": state["remaining"], "actions": actions,
            "observations": history, "revisions": revisions, "explanation": state.get("reason"),
            "question": state.get("question"), "protocol_pass": passed,
            "executed_plan": any("step" in item for item in history)}


def evaluate(root, model, case):
    tools = bindings(case, model)
    app = assemble(*tools, root=root)
    task = Task(GOAL, "fixture-v1", frozenset(b.tool.name for b in tools), 10, document="fixture")
    run = app.create(task)
    return report(case, app.advance(run))


def run_suite(root, model, skill, name, *, provider):
    root.mkdir(parents=True)
    print(root, flush=True)
    summary = {"model": name, "provider": provider, "skill": sha256(skill.encode()).hexdigest(),
               "policy": model.tool.version, "synthetic_geometry": True, "cases": []}
    for case in CASES:
        result = evaluate(root, model, case)
        summary["cases"].append(result)
        summary["protocol_pass"] = len(summary["cases"]) == len(CASES) and all(
            row["protocol_pass"] for row in summary["cases"])
        # Keep the observed plan change distinct from a correct answer by individual calls.
        summary["revision_recorded"] = any(
            change["skipped"] and change["next_request"] and
            [{"tool": item["tool"], "args": item["args"]} for item in change["skipped"]] != change["next_request"]
            for row in summary["cases"] if row["case"] == "missing" and row["protocol_pass"]
            for change in row["revisions"])
        (root / "feedback.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf8")
        print(case, result["actions"], result["protocol_pass"], flush=True)
    return summary


def main():
    parser = ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--local-url")
    group.add_argument("--qwen-env", type=Path)
    parser.add_argument("--model")
    args = parser.parse_args()
    skill = (Path(__file__).resolve().parents[2] / "skills/cad_design/SKILL.md").read_text(encoding="utf8")
    if args.qwen_env:
        from http.client import HTTPSConnection
        from .model_cases import read_key, request_json
        name, key = read_key(args.qwen_env)
        provider = "qwen-synthetic"

        def invoke(messages):
            return request_json(HTTPSConnection("dashscope.aliyuncs.com", timeout=60),
                                "/compatible-mode/v1/chat/completions", name, messages, key)

        model = decision_binding(skill, name, provider, invoke)
    else:
        if not args.model:
            parser.error("Provide a model name")
        name, provider = args.model, "local-endpoint"
        model = local_model(skill, args.local_url, name)
    root = Path("runs/model-evaluation") / uuid4().hex
    result = run_suite(root, model, skill, name, provider=provider)
    if not result["protocol_pass"]:
        raise SystemExit(1)
    if not result["revision_recorded"]:
        print("No change of a queued plan was demonstrated.")


if __name__ == "__main__":
    main()
