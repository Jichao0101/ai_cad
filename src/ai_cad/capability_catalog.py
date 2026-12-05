"""知识树能力目录：语义需求、实现引用与验收证据分开维护。"""
import json
from collections import Counter
from importlib.resources import files


def validate(catalog):
    """拒绝遗漏、重复编号和无证据的通过声明；不据此判断CAD工程合格。"""
    if catalog["schema_version"] != 1:
        raise ValueError("Unsupported capability catalog version")
    operations = {item["id"]: item for item in catalog["capabilities"]}
    if len(operations) != len(catalog["capabilities"]):
        raise ValueError("Duplicate capability")
    requirements = {item["id"]: item for item in catalog["requirements"]}
    if len(requirements) != len(catalog["requirements"]):
        raise ValueError("Duplicate requirement")
    original = {key for key in requirements if key.isdigit()}
    expected = {str(i).zfill(4) for i in range(1, 149)}
    if original != expected or catalog["source"]["expected_original_steps"] != 148:
        raise ValueError("Knowledge tree must cover exactly original steps 0001-0148")
    for item in requirements.values():
        if item["capability"] not in operations:
            raise ValueError("Unknown capability")
        if set(item["acceptance"]) != set(catalog["acceptance_axes"]):
            raise ValueError("Missing acceptance dimension")
        for evidence in item["acceptance"].values():
            if evidence["status"] not in {"pending", "sample_verified", "verified", "not_applicable"}:
                raise ValueError("Unknown acceptance status")
            if evidence["status"] != "pending" and (not evidence.get("evidence") or not evidence.get("scope")):
                raise ValueError("Acceptance status requires scoped evidence")
    for operation in operations.values():
        linked = operation["requirement_ids"]
        expected_ids = {item["id"] for item in requirements.values() if item["capability"] == operation["id"]}
        if len(set(linked)) != len(linked) or set(linked) != expected_ids:
            raise ValueError("Capability requirement links disagree")
    return catalog


def load():
    return validate(json.loads(files("ai_cad").joinpath("capabilities.json").read_text(encoding="utf-8")))


def summary(catalog=None):
    catalog = validate(catalog) if catalog is not None else load()
    requirements = catalog["requirements"]
    return {"source": catalog["source"], "capability_count": len(catalog["capabilities"]),
            "original_step_count": sum(item["id"].isdigit() for item in requirements),
            "nested_requirement_count": sum(not item["id"].isdigit() for item in requirements),
            "acceptance": {axis: dict(Counter(item["acceptance"][axis]["status"] for item in requirements))
                           for axis in catalog["acceptance_axes"]},
            "open_issues": [item for item in catalog["issues"] if item["status"] == "open"]}
