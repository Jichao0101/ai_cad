"""Check the section geometry and parent on the same candidate."""
from dataclasses import asdict

from ai_cad.operators.geometry.protection import compare_protected
from ai_cad.operators.geometry.section import verify_section
from ai_cad.operators.cad.surfaces import Surfaces


def snapshot(ops, parent):
    return {**ops.protected(), "parent:" + parent: ops.sample(None)}


def build(ops: Surfaces, command, prior, *, station):
    original = snapshot(ops, command["args"]["parent"])
    ops.intersect(station.axis, station.offset_mm)
    return {"section": ops.section(), "rule": asdict(station), "protected": original}


def inspect(ops: Surfaces, command, initial, *, station):
    if initial["rule"] != asdict(station):
        raise ValueError("Section rule changed")
    actual = ops.section()
    audit = compare_protected(initial["protected"], snapshot(ops, command["args"]["parent"]))
    unchanged = all(row["passed"] for row in audit.values())
    checks = verify_section(station, initial["section"], actual)
    return {**checks, "section": actual, "rule": asdict(station), "protected_regions": audit,
            "protected_unchanged": unchanged,
            "passed": unchanged and checks["meets_rule"] and checks["reopened_consistent"]}
