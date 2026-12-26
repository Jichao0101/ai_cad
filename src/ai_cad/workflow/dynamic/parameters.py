"""Resolve references only against task-owned evidence, never against planner data."""
from dataclasses import asdict

from ai_cad.contracts import RequestRejected
from ai_cad.contracts.parameter import Parameter, UNITS, number


def validate_parameters(task, catalog):
    names = set()
    for param in task.parameters:
        if not isinstance(param, Parameter):
            raise ValueError("Expected task parameter")
        param.resolve()
        binding = catalog.entries.get(param.tool)
        if (param.name in names or param.input_version != task.input_version
                or param.tool not in task.permitted or not binding
                or (binding.tool.writes and not binding.planned_trial)
                or binding.tool.backend == "model" or binding.tool.kind == "workflow"
                or f"{param.field}:{param.unit}" not in binding.tool.inputs):
            raise ValueError("Duplicate, stale or out-of-scope parameter")
        names.add(param.name)


def parameter_view(task):
    return [dict(name=p.name, tool=p.tool, field=p.field, unit=p.unit, source=p.source,
                 value=p.resolve(), usable=p.source != "reference") for p in task.parameters]


def resolve_parameter(task, step, key, ref):
    def reject(reason):
        raise RequestRejected(f"{step['id']}:{key}:{reason}")

    param = next((p for p in task.parameters if p.name == ref["parameter"]), None)
    if not param:
        reject("unknown_parameter")
    if (param.input_version != task.input_version or param.tool != step["tool"]
            or param.field != key or param.unit != step["inputs"][key]):
        reject("parameter_scope_mismatch")
    if param.source == "reference":
        reject("reference_only")
    return dict(asdict(param), value=param.resolve())


def verify_numeric(task, binding, args, state, run):
    """Recheck the exact numeric bindings before a backend sees the materialized request."""
    tool = binding.tool
    numeric = {s.partition(":")[0]: s.partition(":")[2] for s in tool.inputs
               if s.partition(":")[2] in UNITS}
    if not numeric:
        return
    step = (state or {}).get("step", {})
    if (not run or not step or step["tool"] != tool.name or step["tool_version"] != tool.version
            or state.get("run_id") != run or state.get("input_version") != task.input_version
            or set(args) != set(step["inputs"]) | {"input_version"}):
        raise RequestRejected("missing_parameter_admission")
    for key, unit in numeric.items():
        ref = step["args"].get(key)
        if not isinstance(ref, dict) or step["inputs"].get(key) != unit:
            raise RequestRejected("invalid_parameter_binding")
        if set(ref) == {"parameter"}:
            proof = resolve_parameter(task, step, key, ref)
            if proof != step.get("parameters", {}).get(key):
                raise RequestRejected("changed_parameter_basis")
            expected = proof["value"]
        elif set(ref) == {"from", "field"}:
            origin = state["results"].get(ref["from"])
            if not origin or origin.get("status") != "observed" or not any(
                    o.get("step", {}).get("id") == ref["from"] and o["result"] == origin
                    and o["step"]["outputs"].get(ref["field"]) == unit
                    for o in state["observations"][-len(state["results"]):]):
                raise RequestRejected("unverified_measurement")
            expected = origin.get(ref["field"])
        else:
            raise RequestRejected("invalid_parameter_binding")
        if not number(expected) or type(args[key]) is not type(expected) or args[key] != expected:
            raise RequestRejected("changed_parameter_value")
