"""Retain controlled trials outside evaluation releases. No promotion path."""
from argparse import ArgumentParser
import json
from pathlib import Path

from ai_cad.backends.knowledge.cases import enqueue
from ai_cad.core.journal import fingerprint
from ai_cad.workflow.nodes.review import report_id
from .frozen import checked_knowledge, load_dataset, ROOT
from .inventory import digest


def snapshot(root, pin):
    spec, cases, inputs = load_dataset(root)
    manifest = json.loads((root / "frozen.json").read_text(encoding="utf8"))
    rules = checked_knowledge(spec["knowledge"])
    if (fingerprint(manifest) != pin or manifest["dataset"] != fingerprint(spec)
            or rules.tool.version != manifest["knowledge"]):
        raise ValueError("Unexpected release or knowledge edition")
    topics = {r["topic"] for r in spec["knowledge"]["rules"]}
    lookup = {topic: rules.implementation({"topic": topic, "input_version": "audit"})
              for topic in sorted(topics)}
    return fingerprint(lookup), cases, inputs


def retain(root, pin, trial, case):
    root, trial = root.resolve(strict=True), trial.resolve(strict=True)
    runs = (ROOT / "runs").resolve(strict=True)
    if not all(p.is_relative_to(runs) and len(p.relative_to(runs).parts) >= 2 for p in (root, trial)):
        raise ValueError("Expected separate development and evaluation folders in runs")
    edition, cases, inputs = snapshot(root, pin)
    item = cases[case]
    if item.partition != "development" or item.source != "synthetic":
        raise ValueError("This collector is for synthetic development controls")
    path = trial / "readback.json"
    evidence = digest(path)
    data = json.loads(path.read_text(encoding="utf8"))
    view = data["state"]
    if (data.get("controlled_decisions", data.get("controlled")) is not True
            or view["input_version"] != inputs[case][1] or view["outcome"] != "review"
            or view["run_id"] != data.get("run", data.get("task"))
            or view["report_id"] != report_id(view) or digest(path) != evidence):
        raise ValueError("Trial and reviewed source differ")
    meta = dict(run=view["run_id"], report=view["report_id"], input_version=view["input_version"],
                release=pin, project=item.project, partition=item.partition, case=case,
                family=item.family, origin=item.source, evidence=evidence, decision="control")
    key = enqueue(runs, meta, view["observations"])
    if snapshot(root, pin)[0] != edition:
        raise RuntimeError("Knowledge lookup changed during collection")
    print(key, "lookup unchanged", edition)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("trial", type=Path)
    p.add_argument("--pin", required=True)
    p.add_argument("--case", required=True)
    args = p.parse_args()
    retain(args.root, args.pin, args.trial, args.case)
