"""Project development evidence into a separate, non-executable review queue."""
from pathlib import Path
from re import fullmatch

from ai_cad.core.journal import canonical, fingerprint


def summarize(history):
    """Keep the attempted sequence and measured conditions, excluding free text and CAD identifiers."""
    actions = []
    for row in history:
        tool = row["tool"]
        if not fullmatch(r"(?:cad|knowledge|evidence)\.[a-z_]+", tool):
            raise ValueError("Unsupported development action")
        result = row["result"]
        status = result["status"]
        if status not in ("observed", "trial_ready", "check_failed", "unavailable", "unknown"):
            raise ValueError("Unexpected outcome")
        action = dict(tool=tool, status=status)
        if status in ("trial_ready", "check_failed"):
            read = result["readback"]
            if read["passed"] is not (status == "trial_ready"):
                raise ValueError("Inconsistent trial result")
            checks = {k: read[k] for k in ("protected_unchanged", "topology_matches", "reopened_consistent",
                                          "area_matches", "meets_rule", "station_error_mm", "length_error_mm")
                      if k in read}
            if "seam" in read:
                checks.update({k: read["seam"][k] for k in ("limit_mm", "max_deviation_mm", "shared_seams")
                               if k in read["seam"]})
            action["checks"] = checks
            if status == "check_failed":
                code = result.get("reason")
                action["failure"] = code if code in ("seam_deviation", "ambiguous_seam", "different_edge_count",
                                                        "wrong_seam_owner") else "geometry_check_failed"
        if tool == "cad.boundary" and status == "observed":
            action["closure"] = result["closure"]
            if result["closure"] != "closed":
                action["failure"] = "incomplete_boundary"
        if status in ("unknown", "unavailable"):
            action["failure"] = status
        actions.append(action)
    if not actions:
        raise ValueError("No attempted plan")
    return actions


def enqueue(root: Path, source, history):
    if source["partition"] != "development" or not all(source.get(field) for field in
            ("run", "report", "input_version", "release", "project", "family", "origin", "case", "evidence")):
        raise ValueError("Only attributed development trials may be retained")
    entry = dict(status="pending_review", kind="pending", origin=source, actions=summarize(history),
                 reusable=False, engineering_acceptance="not_evaluated")
    key = fingerprint(entry)
    queue = root / "pending-cases"
    if root.resolve(strict=True) != root or queue.resolve() != queue:
        raise ValueError("Unexpected queue redirect")
    queue.mkdir(exist_ok=True)
    with (queue / (key + ".json")).open("x", encoding="utf8") as output:
        output.write(canonical(entry))
    return key
