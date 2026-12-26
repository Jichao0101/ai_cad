"""P6.1. Compare evidence with a fixed P5 application. The rubric never issues design actions."""
from argparse import ArgumentParser
from dataclasses import replace
import json
from pathlib import Path
from uuid import uuid4

from ai_cad.bootstrap import assemble
from ai_cad.contracts import Task
from ai_cad.core.catalog import Catalog
from ai_cad.core.journal import fingerprint
from ai_cad.operators.geometry.inspection import scoped_inspections
from tools.evaluation.frozen import check_retrieval, checked_knowledge, exclusive
from tools.evaluation.inventory import digest
from tools.evaluation.project import prepare, tools


BASE = "27ae540f6dc614a7bd9760200e1f1fc710dcfb113fb2fcd0c73995c9831cf084"
REPAIR = "输入修复。核对区域 A 的自由边，判断是否存在需要补齐的缺面。仅观察。"
HALF = "发泡半模。核对区域 A 的镜像端部、对称依据和非对称保护要求。仅观察。"
TOPICS = ("foam.boundary.A", "foam.plane", "foam.exception")


def supplement():
    # Synthetic task conditions only. These are not customer rules.
    rules = [
        ("end", TOPICS[0], "区域 A 的开口及其镜像端部须保留。", "preserve_openings"),
        ("plane", TOPICS[1], "本合成半模用零件坐标系 X=0 为镜像基准。", "part_x_zero"),
        ("exception", TOPICS[2], "区域 B 非对称，禁止修改或镜像。", "protect_B")]
    return checked_knowledge({
        "review_ref": "synthetic task comparison only",
        "scope": {"project": "surface-evaluation", "stage": "foam", "revision": "fixture-1"},
        "rules": [dict(key=key, topic=topic, quote=quote, conclusion=value,
                       kind="clarification", version="1", source="synthetic comparison")
                  for key, topic, quote, value in rules]})


def assess(history, edition, zones, half):
    """Evaluator-side interpretation. Never use the repair policy for a half-model."""
    geometry, = [o["result"] for o in history if o["tool"] == "evidence.openings"]
    if geometry["status"] != "observed" or geometry["frame"] != "part_absolute":
        raise ValueError("Missing geometry")
    topic = TOPICS[0] if half else "boundary.A"
    mapping = {(topic if k == "boundary.A" else k): v for k, v in zones.items()}
    rows = scoped_inspections(geometry, history, edition, mapping)
    region, = [r for r in rows if r.get("topic") == topic]
    scans = {o["args"]["surface"]: o["result"] for o in history if o["tool"] == "cad.topology"}
    if any(s["version"] != geometry["version"] or s["frame"] != geometry["frame"]
           or s["document"] != geometry["document"] for s in scans.values()):
        raise ValueError("Mixed observations")
    edges = [e for role in mapping[topic] for e in scans[role]["edges"] if e["id"] in region["edges"]]
    if len(edges) != len(region["edges"]) or not edges:
        raise ValueError("Missing support observation")
    audit = {o["args"]["topic"]: o["result"] for o in history if o["tool"] == "knowledge.lookup"}
    used = {t: r["selected"] for t, r in audit.items() if r["edition"] == edition}
    result = dict(region=region, citations=used, decision="review", protected=[], symmetry_edge=None)
    if not half:
        if region["decision"] == "defect":
            result.update(decision="repair_candidate", reason="continuous_skin_required")
        else:
            result["reason"] = "unconfirmed_repair"
        return result
    expected = dict(zip(TOPICS, ("preserve_openings", "part_x_zero", "protect_B")))
    missing = [key for key, value in expected.items() if not used.get(key)
               or audit[key]["decision"] != "resolved" or audit[key]["conclusion"] != value
               or any(s["requires"] or s["checks"] for s in audit[key]["sources"] if s["key"] in used[key])]
    if missing or region["decision"] != "preserve":
        return dict(result, reason="insufficient_foam_evidence", missing=missing)
    # Only the released analytic fixture specifies this plane and coordinate convention.
    candidates = [e for e in edges if all(e[p][0] == 0. for p in ("start_mm", "middle_mm", "end_mm"))]
    if len(candidates) != 1 or not mapping.get("boundary.B") or not set(mapping["boundary.B"]) <= scans.keys():
        return dict(result, reason="ambiguous_plane_or_protection")
    return dict(result, decision="preserve", reason="protected_mirror_end",
                protected=sorted(mapping["boundary.B"]), symmetry_edge=candidates[0]["id"])


def exercise(release, pid, exe):
    manifest, _, sources, model, rules, mode = prepare(release)
    if fingerprint(manifest) != BASE or mode != "control":
        raise ValueError("Expected the P5 development freeze. Do not substitute a new application.")
    source = replace(sources["frame"], pid=pid, exe=exe)
    zones = manifest["zones"]["frame"]
    folder = Path("runs/p6-evaluation").resolve() / uuid4().hex
    folder.mkdir(parents=True)
    print("folder", folder, flush=True)
    additional = supplement()
    trials = [("repair", REPAIR, rules, ["boundary.A"]),
              ("missing", HALF, rules, list(TOPICS)), ("supplemented", HALF, additional, list(TOPICS))]
    exclusive(folder / "baseline.json", dict(manifest=manifest, evaluator=digest(Path(__file__)),
              supplement=additional.tool.version, decision="control", model_acceptance="not_evaluated"))
    results = {}
    for key, goal, binding, topics in trials:
        source.verify()
        bindings = tools(source, model, binding)
        if any(b.tool.writes for b in bindings):
            raise ValueError("Unexpected write tool")
        catalog = Catalog(bindings)
        if binding is rules and catalog.version != manifest["catalogs"]["frame"]:
            raise ValueError("Changed P5 catalog")
        revision = fingerprint([BASE, catalog.version])
        app = assemble(*bindings, root=folder / key, revision=revision)
        task = Task(goal + "\n" + json.dumps(topics), source.version, frozenset(b.tool.name for b in bindings),
                    30, str(pid), source.document)
        run = app.create(task)
        print(key, run, flush=True)
        view = app.advance(run)
        source.verify()
        history = view["observations"]
        records = check_retrieval(binding, history, source.version)
        exclusive(folder / (key + ".json"), dict(view=view, retrieval=records, catalog=catalog.version))
        if view["outcome"] != "review" or [r["topic"] for r in records] != topics:
            raise ValueError("Incomplete control")
        facts = assess(history, binding.tool.version, zones, key != "repair")
        results[key] = dict(task=run, goal=goal, knowledge=binding.tool.version, evaluator=facts)
        print("rubric", facts["decision"], flush=True)
    if fingerprint(prepare(release)[0]) != BASE:
        raise ValueError("Baseline changed during observation")
    if (len({frozenset(r["evaluator"]["region"]["edges"]) for r in results.values()}) != 1
            or [r["evaluator"]["decision"] for r in results.values()] != ["repair_candidate", "review", "preserve"]):
        raise ValueError("Review the paired observations")
    exclusive(folder / "comparison.json", dict(baseline=BASE, source=source.version, cases=results,
              controlled=True, model_acceptance="not_evaluated"))


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("release", type=Path)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--exe", type=Path, required=True)
    args = parser.parse_args()
    exercise(args.release.resolve(strict=True), args.pid, args.exe)
