"""Compose the permitted cut, extension and join from measured inputs."""
from ai_cad.operators.cad.surfaces import Surfaces
from ai_cad.operators.geometry.protection import compare_protected
from ai_cad.domain.steering_wheel.retention import evaluate


def snapshot(ops, args):
    rows = ops.protected()
    if "parent" in args:
        rows["parent"] = ops.sample(None)
    return rows


def build(ops: Surfaces, command, prior, *, policy):
    before = snapshot(ops, command["args"])
    rule = policy.geometry(command, before, prior)
    op = command["tool"]
    if op == "cad.trim_strip":
        ops.split(rule["spoke"], policy.plane(rule), policy.orientation)
    elif op == "cad.extend_strip":
        ops.extrapolate(None, policy.terminal(rule, before["parent"]), rule["cut_mm"])
    elif op == "cad.join_strip":
        ops.join([rule["rim"]])
    else:
        raise ValueError("Unexpected strip operation")
    return {"rule": rule, "protected": before, "surface": ops.result()}


def inspect(ops: Surfaces, command, initial, *, policy):
    current = snapshot(ops, command["args"])
    actual = ops.result()
    audit = compare_protected(initial["protected"], current)
    same = compare_protected({"result": initial["surface"]}, {"result": actual})["result"]["passed"]
    unchanged = all(r["passed"] for r in audit.values())
    rule = initial["rule"]
    checks = evaluate(rule, actual, command["tool"])
    return dict(checks, rule=rule, surface=actual, protected_regions=audit, protected_unchanged=unchanged,
                reopened_consistent=same, passed=checks["passed"] and unchanged and same)
