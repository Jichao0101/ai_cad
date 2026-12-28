"""Derive a single versioned armature plan from the current seven bound roles."""
from importlib.resources import files
import json

from ai_cad.domain.steering_wheel import auto_selection, flow, input_bindings
from .catia import checks, design_parameters, input_catalog


def template():
    spec = files("ai_cad.domain.steering_wheel").joinpath("armature.json")
    return json.loads(spec.read_text(encoding="utf8"))


def plan(snapshot, sources, root, notify):
    sources.verify()
    if (snapshot["sources"] != sources.files or snapshot["units"] != "mm"
            or snapshot["frame"] != "design_global"):
        raise ValueError("输入身份、单位或坐标系已改变。")
    original = template()
    request = snapshot["intent"]
    if request["action"] not in {"build", "fill"}:
        raise ValueError("需要明确的骨架构建任务。")
    values = {k: v["default"] for k, v in original["parameters"].items()}
    for key, value in request["parameters"].items():
        flow.validate_parameter(key, original["parameters"][key], value)
        values[key] = value
    inputs = {k: dict(path=str(path.resolve()), sha256=sources.files[k]["sha256"],
                      unit="mm", coordinate_system="design_global")
              for k, path in sources.copies.items()}
    bindings = {k: dict(source=v["source"], object_path=v["path"])
                for k, v in snapshot["bindings"].items()}
    preview, _ = input_bindings.compile_workflow(original, inputs, bindings)
    notify("正在测量 A 面边界")
    surface = bindings["A面"]
    with sources.document(surface["source"]) as doc:
        edges = input_catalog.surface_edges(doc, surface["object_path"])
    notify("正在计算对称截交曲线及辐条边界")
    curves = input_catalog.section_curves(sources.host.app(), preview)
    if curves["input_snapshot"] != preview["input_snapshot"]:
        raise ValueError("截交参考已变化。")
    picks = auto_selection.resolve(edges, curves["candidates"])
    definition, primary = input_bindings.compile_workflow(original, inputs, bindings, **picks)
    basis = {"wheel_limits_mm": {}} if request["action"] == "fill" else {}
    basis.update({k: dict(basis="explicit_trial", value=value, unit=original["parameters"][k]["unit"])
                  for k, value in request["parameters"].items()})
    design_parameters.configure_design(original, definition, basis)
    definition["design_policy"]["engineering_trial"] = True
    origins = design_parameters.initial_sources(definition, request["parameters"], values)
    outputs = {}
    for name, asset in definition["external_objects"].items():
        path = sources.copies[next(k for k, v in inputs.items() if v["path"] == asset["path"])]
        outputs[name] = dict(file=str(path.resolve().relative_to(root.resolve())),
                             sha256=asset["sha256"], input_manifest=asset, measurements={})
    for step in flow.ordered_steps(definition):
        checks.rules_for(step)
    sources.verify()
    return dict(flow=definition, primary=primary, parameters=values, parameter_sources=origins,
                attempts=[values.copy()], outputs=outputs, executions=[], completed=[], events=[])

def remaining(state):
    done = set(state["completed"])
    result = []
    for step in flow.ordered_steps(state["flow"]):
        if step["id"] in done:
            continue
        result.append(step)
        if step.get("requires_confirmation"):
            break
    return result


def revise(state, changes):
    if len(changes) != 1:
        raise ValueError("每次只调整一项设计参数。")
    name, value = next(iter(changes.items()))
    schema = state["flow"]["parameters"]
    if name not in schema or value == state["parameters"][name]:
        raise ValueError("未登记该参数或取值未变化。")
    flow.validate_parameter(name, schema[name], value, state["parameters"])
    delta = flow.rebuild_plan(state["flow"], changes, state["completed"])
    state["completed"] = delta["retained"]
    for key in delta["affected_outputs"]:
        state["outputs"].pop(key, None)
    state["parameters"].update(changes)
    state["parameter_sources"][name] = "revision"
    state["attempts"].append(state["parameters"].copy())
    state["events"].append(dict(event="revision", changes=changes, **delta))
    return delta


def prepare(state, step):
    inputs = {port: state["outputs"][key] for port, key in step["inputs"].items()}
    missing = design_parameters.missing_trial(state, step)
    if missing:
        raise ValueError("需要补充参数依据 " + str(missing))
    params = flow.resolve(step["parameters"], state["parameters"])
    params, decision = design_parameters.prepare(step, params, state, inputs)
    for k, binding in decision.get("bindings", {}).items():
        if binding["origin"] == "geometry":
            state["parameters"][k] = binding["value"]
            state["parameter_sources"][k] = "geometry"
    notice = design_parameters.trial_notice(state["flow"], step)
    if notice:
        decision["engineering_trial"] = notice
    return inputs, params, decision


def assess(state, step, decision, measured):
    offsets = measured.get("q04_measurement", {})
    if offsets.get("direction_search"):
        decision["derived"].update(value_mm=offsets["signed_offsets_mm"],
                                   selected_signs=offsets["direction_search"]["selected_signs"])
    if "stations" in measured:
        design_parameters.register_stations(decision, measured["stations"])
    if "extension_solutions" in measured:
        decision["extension_solutions"] = measured["extension_solutions"]
    return checks.evaluate(step, measured, state["parameters"])
