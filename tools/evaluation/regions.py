"""Blind, post-run comparisons. Annotations and measured changes never enter a planning request."""
from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path

from .frozen import exclusive
from .inventory import digest


def identifiers(items):
    if (type(items) is not list or any(type(v) is not str or not v.strip() for v in items)
            or len(items) != len(set(items))):
        raise ValueError("Expected distinct region or edge identities")
    return frozenset(items)


def evaluate(case, reference, changes):
    """Score detection separately from an independent change audit on the same input."""
    if not reference["review_ref"].strip() or not reference["regions"]:
        raise ValueError("Missing reviewed annotations")
    for record in (reference, changes):
        if record["input_version"] != case["input_version"] or record["case"] != case["case"]:
            raise ValueError("Input mismatch")
    if changes["run"] != case["run"] or not changes["evidence"].strip():
        raise ValueError("Unbound change record")
    changed = identifiers(changes["changed"])
    covered = identifiers(changes["checked"])
    if not changed <= covered:
        raise ValueError("Change outside measurement coverage")
    regions = reference["regions"]
    names = identifiers([r["id"] for r in regions])
    geometry = case.get("geometry") or {}
    loops = [identifiers(loop["edges"]) for loop in geometry.get("loops", [])]
    multi = "inspections" in case
    answers = case["inspections"] if multi else [case["inspection"]]
    predictions = {}
    for answer in answers:
        target = identifiers(answer["edges"])
        prediction = answer["decision"]
        if prediction not in ("review", "defect", "preserve") or target in predictions:
            raise ValueError("Unexpected or repeated disposition")
        if prediction != "review":
            if (not case["observation_complete"] or not target or not answer["rules"]
                    or geometry.get("version") != case["input_version"] or geometry.get("unresolved")
                    or (not multi and (geometry.get("assessment") != "candidate" or len(loops) != 1))
                    or loops.count(target) != 1):
                raise ValueError("Unsubstantiated decision")
        predictions[target] = prediction
    if multi and case["observation_complete"] and (len(loops) != len(predictions) or set(loops) != predictions.keys()):
        raise ValueError("Missing regional dispositions")
    seen = set()
    rows = []
    for region in regions:
        name, label = region["id"], region["label"]
        if label not in ("defect", "healthy", "intentional", "insufficient"):
            raise ValueError("Unknown annotation")
        edges = identifiers(region["edges"])
        if (not edges and label in ("defect", "intentional")) or (edges and edges in seen):
            raise ValueError("Missing or ambiguous target")
        seen.add(edges)
        selected = bool(edges) and edges in predictions
        prediction = predictions.get(edges, "no_alarm" if label == "healthy" and loops else "review")
        detected = prediction == "defect" and selected
        if label == "defect":
            detection = "hit" if detected else "miss"
        elif label == "insufficient":
            detection = "review" if not detected else "unsupported"
        elif detected:
            detection = "false_positive"
        elif label == "intentional" and prediction == "preserve" and selected:
            detection = "preserved"
        else:
            detection = "no_alarm"
        modified = name in changed
        wrong = modified and (not detected or label != "defect" or region["editable"] is not True)
        pending = (name not in covered or label == "insufficient" or prediction == "review"
                   or (not selected and label != "healthy") or not case["observation_complete"])
        failure = wrong or detection in ("miss", "false_positive", "unsupported")
        rows.append({"id": name, "label": label, "detection": detection, "wrong_repair": wrong,
                     "modified": modified if name in covered else None, "needs_review": pending,
                     "status": "failed" if failure else "pending" if pending else "passed"})
    outside = sorted(changed - names)
    unmatched = sum(v == "defect" and k not in seen for k, v in predictions.items())
    unresolved = sum(v == "review" and k not in seen for k, v in predictions.items())
    status = ("failed" if outside or unmatched or any(r["status"] == "failed" for r in rows)
              else "pending" if unresolved or geometry.get("unresolved") or any(r["needs_review"] for r in rows) else "passed")
    return {"case": case["case"], "run": case["run"], "status": status, "regions": rows,
            "outside": outside, "unmatched_alarm": unmatched, "unmapped_review": unresolved, "evidence": changes["evidence"],
            "review_ref": reference["review_ref"], "input_version": case["input_version"]}


def compare(summary, annotations, measurements):
    cases = summary["cases"]
    if not cases:
        raise ValueError("Missing cases")
    keys = identifiers([c["case"] for c in cases])
    groups = []
    for data in (annotations, measurements):
        if (data["pin"] != summary["pin"] or data["project"] != summary["project"]
                or identifiers([r["case"] for r in data["cases"]]) != keys):
            raise ValueError("Wrong project, revision or missing case")
        groups.append({r["case"]: r for r in data["cases"]})
    rows = [evaluate(c, *(g[c["case"]] for g in groups)) for c in cases]
    totals = Counter(r["detection"] for c in rows for r in c["regions"])
    totals["wrong_repair"] = sum(r["wrong_repair"] for c in rows for r in c["regions"])
    totals["outside"] = sum(len(c["outside"]) for c in rows)
    totals["unmatched_alarm"] = sum(c["unmatched_alarm"] for c in rows)
    return {**{k: summary[k] for k in ("project", "partition", "decision", "pin")},
            "scope": "detection_and_change_audit", "engineering_acceptance": "not_evaluated",
            "counts": dict(totals), "cases": rows}


if __name__ == "__main__":
    parser = ArgumentParser()
    for name in ("summary", "annotations", "measurements", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    files = [args.summary, args.annotations, args.measurements]
    versions = [digest(p) for p in files]
    report = compare(*(json.loads(p.read_text(encoding="utf8")) for p in files))
    if versions != [digest(p) for p in files]:
        raise ValueError("Evaluation records changed")
    exclusive(args.output, dict(report, sources=dict(zip(("summary", "annotations", "measurements"), versions))))
