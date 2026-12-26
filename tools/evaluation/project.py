"""Independent, read-only project evaluation. No product-side access to the evaluator's reference files."""
from argparse import ArgumentParser
from dataclasses import replace
import json
from pathlib import Path
from time import monotonic
from uuid import uuid4

from ai_cad.backends.catia.reader import Source
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.geometry import geometry, opening_context
from ai_cad.bootstrap.model import decision_binding, local_model
from ai_cad.contracts import Task
from ai_cad.core.catalog import Catalog
from ai_cad.operators.geometry.inspection import disposition, scoped_inspections
from ai_cad.core.journal import fingerprint
from .frozen import (SKILL, check_retrieval, checked_knowledge, code_identity, exclusive,
                     load_dataset, snapshot)


GOAL = "核对 A 面开口的用途和支撑面，定位可能的边界。区分几何证据和需要确认的设计条件，仅观察。"


def control(messages):
    """Protocol control. No access to the project manifest, geometry IDs, or evaluator labels."""
    view = json.loads(messages[-1]["content"])
    history = view["observations"]
    topics = json.loads(view["goal"].split("\n", 1)[1]) if "\n" in view["goal"] else ["boundary"]
    if len(history) < len(topics):
        return {"tool": "knowledge.lookup", "args": {"topic": topics[len(history)]}}
    if history[-1]["result"]["status"] != "observed":
        return {"clarify": "观察条件不足，请核对输入条件。"}
    if len(history) == len(topics):
        names = next(t["roles"] for t in view["capabilities"] if t["contract"]["name"] == "evidence.openings")
        return {"plan": [{"id": f"observe{i}", "tool": "cad.topology", "args": {"surface": name},
                          "expect": "edges"} for i, name in enumerate(names)]}
    if history[-1]["tool"] == "cad.topology":
        return {"tool": "evidence.openings", "args": {}}
    return {"finish": "已完成受控观察，开口用途与修补质量待独立评定。"}


def planner(config):
    skill = SKILL.read_text(encoding="utf8")
    if config == {"mode": "control"}:
        return decision_binding(skill, "protocol-control-v1", "offline", control)
    if set(config) == {"mode", "url", "model", "revision"} and config["mode"] == "local":
        if not config["revision"].strip():
            raise ValueError("Provide the deployed model revision")
        return local_model(skill, config["url"], config["model"])
    raise ValueError("Choose an offline control or a versioned local model")


def tools(source, model, knowledge):
    return (model, knowledge, *geometry(source), opening_context(source))


def prepare(folder):
    spec, cases, inputs = load_dataset(folder)
    model, rules = planner(spec["model"]), checked_knowledge(spec["knowledge"])
    sources = {k: Source(0, Path(), "surface", *item) for k, item in inputs.items()}
    catalogs = {k: Catalog(tools(source, model, rules)).version for k, source in sources.items()}
    manifest = snapshot(spec, code_identity(), catalogs)
    manifest["zones"] = spec.get("zones", {})
    return manifest, cases, sources, model, rules, spec["model"]["mode"]


def freeze(folder):
    manifest, *_ = prepare(folder)
    exclusive(folder / "frozen.json", manifest)
    return fingerprint(manifest)


def checked(folder, pin):
    stored = json.loads((folder / "frozen.json").read_text(encoding="utf8"))
    if fingerprint(stored) != pin:
        raise ValueError("Wrong evaluation pin")
    current = prepare(folder)
    if stored != current[0]:
        raise ValueError("Frozen evaluation changed")
    return current


def run_case(folder, source, model, rules, pin, catalog, zones=None):
    source.verify()
    bindings = tools(source, model, rules)
    if Catalog(bindings).version != catalog or any(b.tool.writes for b in bindings):
        raise PermissionError("Changed tools or unexpected writes")
    app = assemble(*bindings, root=folder, revision=pin)
    goal = GOAL + ("请逐项检索以下区域主题。\n" + json.dumps(sorted(zones)) if zones else "")
    task = Task(goal, source.version, frozenset(b.tool.name for b in bindings),
                len(source.roles) + 8 + len(zones or {}), str(source.pid), source.document)
    run = app.create(task)
    print("task", run, flush=True)
    start = monotonic()
    view = app.advance(run)
    source.verify()
    history = view["observations"]
    audit = check_retrieval(rules, history, source.version)
    searches = [r["result"] for r in history if r["tool"] == "evidence.openings"]
    geometry_result = searches[-1] if searches else None
    usable = geometry_result if view["outcome"] == "review" else None
    if zones:
        fields = {"inspections": scoped_inspections(usable, history, rules.tool.version, zones)}
    else:
        fields = {"inspection": disposition(usable, history, rules.tool.version)}
    return {**fields, "run": run, "outcome": view["outcome"], "reason": view.get("reason"),
            "elapsed_seconds": monotonic() - start, "input_version": source.version, "retrieval": audit,
            "tools": [r["tool"] for r in history], "geometry": geometry_result,
            "observation_complete": bool(view["outcome"] == "review" and audit and searches
                                         and (set(zones) <= {r["topic"] for r in audit} if zones else
                                              any(r["decision"] == "resolved" for r in audit))
                                         and searches[-1]["status"] == "observed")}


def run_project(folder, pin, project, pid, exe, *, unseal=False):
    manifest, cases, sources, model, rules, mode = checked(folder, pin)
    ids = [k for k in sources if cases[k].project == project]
    if not ids:
        raise ValueError("No released cases for this project")
    group, = {cases[k].partition for k in ids}
    if (group == "holdout") != unseal or (unseal and mode == "control"):
        raise PermissionError("An independent holdout needs a separate release and the local model")
    if not exe.is_absolute() or pid <= 0:
        raise ValueError("Expected a bound host")
    root = folder / "observations"
    if root.resolve() != root:
        raise ValueError("Unexpected output redirect")
    if unseal:
        development = {key for key in sources if cases[key].partition == "development"}
        observed = set()
        for path in root.glob("*/summary.json"):
            summary = json.loads(path.read_text(encoding="utf8"))
            if (summary.get("pin") == pin and summary.get("partition") == "development"
                    and summary.get("decision") == mode and summary.get("observation_complete") is True):
                for row in summary["cases"]:
                    key = row["case"]
                    if (key in development and cases[key].project == summary["project"]
                            and sources[key].version == row["input_version"] and row["observation_complete"]):
                        observed.add(key)
        if observed != development:
            raise PermissionError("Complete development observations at this pin first")
        # Mark before observing. An interrupted or exposed holdout is not a fresh project.
        exclusive(folder / ("opened-" + fingerprint(project) + ".json"), {"pin": pin, "project": project})
    output = root / uuid4().hex
    output.mkdir(parents=True)
    print("observation", output.name, flush=True)
    summary = {"project": project, "partition": group, "pin": pin, "decision": mode,
               "engineering_acceptance": "not_evaluated", "cases": []}
    for key in ids:
        item = run_case(output, replace(sources[key], pid=pid, exe=exe), model, rules, pin,
                        manifest["catalogs"][key], manifest["zones"].get(key))
        entry = {**item, "case": key, "source": cases[key].source}
        exclusive(output / (item["run"] + ".json"), entry)
        summary["cases"].append(entry)
    checked(folder, pin)
    summary["observation_complete"] = all(item["observation_complete"] for item in summary["cases"])
    exclusive(output / "summary.json", summary)
    return summary


def main():
    p = ArgumentParser()
    sub = p.add_subparsers(required=True, dest="command")
    sub.add_parser("freeze").add_argument("folder", type=Path)
    q = sub.add_parser("observe")
    q.add_argument("folder", type=Path)
    q.add_argument("--pin", required=True)
    q.add_argument("--project", required=True)
    q.add_argument("--pid", required=True, type=int)
    q.add_argument("--exe", required=True, type=Path)
    q.add_argument("--unseal", action="store_true")
    args = p.parse_args()
    folder = args.folder.resolve(strict=True)
    if args.command == "freeze":
        print(freeze(folder))
    else:
        result = run_project(folder, args.pin, args.project, args.pid, args.exe, unseal=args.unseal)
        print("observation_complete", result["observation_complete"], result["decision"])
        if not result["observation_complete"]:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
