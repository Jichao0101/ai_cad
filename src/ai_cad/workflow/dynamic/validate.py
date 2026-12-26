"""Admit reads and explicitly authorized isolated trial operations before the engineering subgraph starts."""
from graphlib import CycleError, TopologicalSorter
import re

from ai_cad.contracts import RequestRejected
from ai_cad.contracts.parameter import UNITS, number
from .parameters import resolve_parameter


def fields(spec):
    return {item.partition(":")[0]: item.partition(":")[2] for item in spec}


def compatible(kind, value):
    if kind in UNITS:
        return number(value)
    if kind == "observed_ids":
        return (isinstance(value, list) and bool(value) and all(type(v) is str and v for v in value)
                and len(set(value)) == len(value))
    if kind == "bool":
        return type(value) is bool
    if kind in ("str", "role", "observed_id"):
        return isinstance(value, str) and bool(value.strip())
    return not kind and value is not None


def reject(step, problem):
    raise RequestRejected(f"{step}:{problem}")


def compile_steps(steps, catalog, task, remaining):
    if not isinstance(steps, list) or not steps:
        reject("plan", "expected_steps")
    if len(steps) > remaining:
        reject("plan", "over_budget")
    indexed, deps = {}, {}
    for index, row in enumerate(steps):
        if type(row) is not dict or set(row) != {"id", "tool", "args", "expect"}:
            reject(index, "invalid_fields")
        key, name = row["id"], row["tool"]
        if type(key) is not str or not re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,47}", key) or key in indexed:
            reject(index, "invalid_or_duplicate_id")
        binding = catalog.entries.get(name) if type(name) is str else None
        if not binding or name not in task.permitted:
            reject(key, "unknown_or_unauthorized_tool")
        tool = binding.tool
        if (tool.writes and not binding.planned_trial) or tool.backend == "model" or tool.kind == "workflow":
            reject(key, "not_read_operation")
        if tool.writes and (not task.session or not task.document or catalog.entries["model.decide"].read_only_planner):
            reject(key, "unbound_trial")
        if binding.limitation(task):
            reject(key, "tool_unavailable")
        inputs, outputs = fields(tool.inputs), fields(tool.outputs)
        if (not isinstance(row["args"], dict) or set(row["args"]) != set(inputs)
                or {"input_version", "_context"} & inputs.keys()):
            reject(key, "invalid_inputs")
        if type(row["expect"]) is not str or row["expect"] not in outputs:
            reject(key, "unknown_output")
        if tool.writes and row["expect"] != "artifact":
            reject(key, "missing_artifact_check")
        indexed[key] = dict(row, outputs=outputs, inputs=inputs, checks=list(tool.checks), writes=tool.writes,
                            tool_version=tool.version, roles=list(binding.roles))
        deps[key] = set()
    for key, step in indexed.items():
        for field, arg in step["args"].items():
            kind = step["inputs"][field]
            if isinstance(arg, dict) and set(arg) == {"parameter"}:
                step.setdefault("parameters", {})[field] = resolve_parameter(task, step, field, arg)
            elif isinstance(arg, dict):
                if set(arg) != {"from", "field"} or not all(type(v) is str for v in arg.values()):
                    reject(key, "invalid_reference")
                if step["writes"] and kind in UNITS:
                    reject(key, "requires_task_parameter")
                producer = indexed.get(arg["from"])
                if not producer or arg["field"] not in producer["outputs"]:
                    reject(key, "missing_dependency")
                if not kind or kind != producer["outputs"][arg["field"]]:
                    reject(key, "type_or_unit_mismatch")
                deps[key].add(arg["from"])
            elif kind not in ("str", "role", "observed_id", "observed_ids") or not compatible(kind, arg):
                reject(key, "unverified_literal")
            elif kind == "role":
                roles = catalog.entries[step["tool"]].roles
                if not roles or arg not in roles:
                    reject(key, "unbound_role")
    try:
        order = list(TopologicalSorter({k: sorted(v) for k, v in deps.items()}).static_order())
    except CycleError as exc:
        reject(exc.args[1][0], "cycle")
    previous_write = None
    for key in order:
        step = indexed[key]
        if step["writes"]:
            parent = step["args"].get("parent")
            required = catalog.entries[step["tool"]].parent_tool
            if previous_write is not None:
                if (not required or required != indexed[previous_write]["tool"]
                        or parent != {"from": previous_write, "field": "artifact"}):
                    reject(key, "unrelated_trial_branch")
            elif required and (not isinstance(parent, str) or not parent):
                reject(key, "missing_upstream_trial")
            previous_write = key
        elif previous_write is not None:
            # Existing observation tools read the bound input, never a trial artifact.
            reject(key, "baseline_read_after_trial")
        if (any(p["source"] == "trial" for p in step.get("parameters", {}).values())
                or any(indexed[parent].get("trial_only") for parent in deps[key])):
            step["trial_only"] = True
    return [indexed[k] for k in order]
