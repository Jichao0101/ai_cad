"""Independent campaign accounting. Keep development, holdout and human-directed runs separate."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import json
from pathlib import Path

from ai_cad.contracts.parameter import number
from ai_cad.core.journal import fingerprint
from .frozen import exclusive, load_dataset
from .inventory import digest
from .regions import compare, identifiers


DIRECTED = {"geometry_selection", "specified_answer", "specified_sequence"}
KINDS = DIRECTED | {"stage_confirmation", "business_clarification"}


def intervention(log, row):
    if log is None:
        return "unrecorded", []
    if (log["run"] != row["run"] or log["input_version"] != row["input_version"]
            or not log["review_ref"].strip() or not isinstance(log["events"], list)):
        raise ValueError("Unbound intervention record")
    for event in log["events"]:
        if event["kind"] not in KINDS or not event["reason"].strip():
            raise ValueError("Incomplete intervention record")
    kinds = {e["kind"] for e in log["events"]}
    return ("directed" if kinds & DIRECTED else "no_answer_supplied"), log["events"]


def totals(rows):
    counts = Counter(r["status"] for r in rows)
    measured = [r["elapsed_seconds"] for r in rows if r["elapsed_seconds"] is not None]
    events = Counter((e["kind"], e["reason"]) for r in rows for e in r["events"])
    return dict(total=len(rows), passed=counts["passed"], failed=counts["failed"], pending=counts["pending"],
                timed=len(measured), seconds=sum(measured) if measured else None,
                interventions=[dict(kind=k, reason=r, count=n) for (k, r), n in sorted(events.items())],
                unrecorded=sum(r["assistance"] == "unrecorded" for r in rows))


def group(rows, field):
    buckets = defaultdict(list)
    for row in rows:
        for key in row["categories"] if field == "categories" else [row[field]]:
            buckets[key].append(row)
    return {k: totals(v) for k, v in sorted(buckets.items())}


def aggregate(spec, pin, partition, batches):
    """One attempt per released case. Each category counts affected cases once, not individual edges."""
    selected = {r["case_id"]: r for r in spec["cases"] if r["partition"] == partition
                and r["source"] != "finished_only"}
    versions = {r["case_id"]: r["input_hash"] for r in spec["releases"]}
    mode = spec["model"]["mode"]
    if not selected or (partition == "holdout" and mode != "local"):
        raise ValueError("No eligible project group")
    indexed, runs = {}, set()
    for summary, labels, changes, logs in batches:
        project = summary["project"]
        expected = {k for k, v in selected.items() if v["project"] == project}
        if (not expected or summary["pin"] != pin or summary["partition"] != partition
                or summary["decision"] != mode or identifiers([r["case"] for r in summary["cases"]]) != expected
                or expected & indexed.keys()):
            raise ValueError("Repeated, incomplete or incompatible project observation")
        records = {}
        if logs is not None:
            if (logs["project"] != project or logs["pin"] != pin or
                    not identifiers([r["case"] for r in logs["cases"]]) <= expected):
                raise ValueError("Intervention log outside this project")
            records = {r["case"]: r for r in logs["cases"]}
        evaluations, categories = {}, {}
        if labels is not None and changes is not None:
            evaluations = {r["case"]: r for r in compare(summary, labels, changes)["cases"]}
            for case in labels["cases"]:
                values = {r.get("category", r["label"]) for r in case["regions"]}
                if not all(isinstance(v, str) and v.strip() for v in values):
                    raise ValueError("Missing category")
                categories[case["case"]] = sorted(values)
        for row in summary["cases"]:
            key = row["case"]
            seconds = row.get("elapsed_seconds")
            if (row["run"] in runs or not row["run"] or row["input_version"] != versions[key]
                    or row["source"] != selected[key]["source"]
                    or seconds is not None and (not number(seconds) or seconds < 0)):
                raise ValueError("Invalid observation identity, origin or duration")
            runs.add(row["run"])
            result = evaluations.get(key)
            assistance, events = intervention(records.get(key), row)
            status = result["status"] if result else "pending"
            if not row["observation_complete"] and status != "failed":
                status = "pending"
            indexed[key] = dict(run=row["run"], status=status, elapsed_seconds=seconds,
                                assistance=assistance, events=events, categories=categories.get(key, ["unclassified"]),
                                evaluation=result, log_ref=records.get(key, {}).get("review_ref"),
                                reason=("missing_evaluation" if result is None else "incomplete_observation"
                                        if not row["observation_complete"] else status))
    rows = []
    for key, case in selected.items():
        entry = indexed.get(key, dict(run=None, status="pending", elapsed_seconds=None,
                                     assistance="unrecorded", events=[], categories=["unclassified"],
                                     evaluation=None, log_ref=None, reason="not_observed"))
        rows.append(dict(case=key, input_version=versions[key], project=case["project"],
                         source=case["source"], **entry))
    return {"pin": pin, "decision": mode, "partition": partition, "scope": "detection_and_change_audit",
            "engineering_acceptance": "not_evaluated", "overall": totals(rows), "cases": rows,
            "by_project": group(rows, "project"), "by_source": group(rows, "source"),
            "by_category": group(rows, "categories"), "by_assistance": group(rows, "assistance"),
            "directed_cases": [r["case"] for r in rows if r["assistance"] == "directed"],
            "wrong_repairs": [{"case": r["case"], "region": area}
                              for r in rows if (ev := r["evaluation"])
                              for area in ev["outside"] + [a["id"] for a in ev["regions"] if a["wrong_repair"]]]}


def collect(root, pin, partition, batches):
    root = root.resolve(strict=True)
    spec = load_dataset(root)[0]
    frozen = json.loads((root / "frozen.json").read_text(encoding="utf8"))
    if fingerprint(frozen) != pin or frozen["dataset"] != fingerprint(spec):
        raise ValueError("Release identity changed")
    versions = {}

    def read(path):
        if path == "-":
            return None
        file = (root / path).resolve(strict=True)
        if not file.is_relative_to(root) or file.suffix.lower() != ".json":
            raise ValueError("Expected a local evaluation record")
        relative = file.relative_to(root).as_posix()
        versions.setdefault(relative, digest(file))
        return json.loads(file.read_text(encoding="utf8"))

    sources = []
    for batch in batches:
        summary, labels, changes, logs = map(read, batch)
        if summary is None or (labels is None) != (changes is None):
            raise ValueError("Supply a summary and paired evaluation records")
        parent = Path(batch[0]).parent
        for row in summary["cases"]:
            if not row["run"].isalnum() or read(parent / (row["run"] + ".json")) != row:
                raise ValueError("Observation differs from saved task")
        sources.append((summary, labels, changes, logs))
    output = aggregate(spec, pin, partition, sources)
    if any(digest(root / path) != version for path, version in versions.items()):
        raise ValueError("Records changed during evaluation")
    return dict(output, sources=versions)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--pin", required=True)
    p.add_argument("--partition", required=True, choices=("development", "holdout"))
    p.add_argument("--batch", nargs=4, action="append", required=True,
                   metavar=("SUMMARY", "ANNOTATIONS", "MEASUREMENTS", "INTERVENTIONS"))
    args = p.parse_args()
    report = collect(args.root, args.pin, args.partition, args.batch)
    exclusive(args.output, report)
    print(report["overall"])
