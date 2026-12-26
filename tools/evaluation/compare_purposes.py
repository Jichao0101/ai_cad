"""Compare two synthetic engineering questions about one real V5 edge, with no write authority."""
from argparse import ArgumentParser
import json
from pathlib import Path
from uuid import uuid4

from ai_cad.backends.catia.reader import Source, digest
from ai_cad.backends.knowledge.rules import Rule, Scope
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.geometry import geometry
from ai_cad.bootstrap.knowledge import boundary_context, knowledge
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding
from ai_cad.operators.geometry.roles import Role


def release(stage):
    scope = Scope("synthetic-sheet", stage, "p2.5")
    if stage == "repair":
        rule = Rule("T1", "boundary", scope, "clarification", "Controlled fixture T1", "1",
                    "修复前查明开口用途、允许区域、支撑面和接缝要求。", "inspect_before_repair",
                    requires=("opening_intent", "editable_region", "support_face", "seam_criterion"),
                    checks=("cad.distance", "cad.continuity"))
    elif stage == "mirror":
        rule = Rule("T2", "boundary", scope, "clarification", "Controlled fixture T2", "1",
                    "保留半模端部，核对镜像基准及非对称区域。", "preserve_for_mirror",
                    requires=("mirror_plane", "asymmetric_regions"), checks=("cad.distance",))
    else:
        raise ValueError("Invalid fixture stage")
    return knowledge(scope, (rule,))


def scenario(request):
    history = request["observations"]
    if not history:
        return {"tool": "knowledge.lookup", "args": {"topic": "boundary"}}
    if len(history) == 1:
        return {"tool": "cad.topology", "args": {"surface": "fold"}}
    if len(history) == 2:
        # The evaluation selects the same known control edge in both tasks.
        edge, = [e for e in history[-1]["result"]["edges"]
                 if e["kind"] == "free" and e["middle_mm"] == [0., 10., 0.]]
        return {"tool": "evidence.boundary", "args": {"topic": "boundary", "surface": "fold",
                                                       "edge": edge["id"]}}
    return {"finish": "Evidence only"}


def compare(path, pid, exe):
    source = Source(pid, exe, "sheet", path, digest(path),
                    (Role("fold", "Fold", ("SheetGeometry",)),))
    folder = path.parent / ("purpose-" + uuid4().hex)
    folder.mkdir()
    print("evidence", folder.name, flush=True)
    reports = {}
    for stage in ("repair", "mirror"):
        bindings = (Binding(Tool("model.decide", "model", "controlled query"), scenario),
                    release(stage), *geometry(source), boundary_context())
        app = assemble(*bindings, root=folder)
        task = Task(stage, source.version, frozenset(b.tool.name for b in bindings), 4,
                    str(pid), source.document)
        result = app.run(task)
        (folder / (stage + ".json")).write_text(json.dumps(result, ensure_ascii=False, allow_nan=False,
                                                          indent=2), encoding="utf8")
        report = result["observations"][-1]["result"]
        if (result["outcome"] != "review" or report.get("assessment") != "needs_evidence"
                or not any(t["name"] == "cad.distance" and t["available"] for t in report["checks"])
                or report["knowledge"]["scope"]["stage"] != stage):
            raise ValueError("Missing scoped evidence")
        print(stage, report["missing"], flush=True)
        reports[stage] = report
    a, b = reports.values()
    if (any(a[key] != b[key] for key in ("version", "surface", "edge", "frame"))
            or "opening_intent" not in a["missing"] or "mirror_plane" not in b["missing"]
            or a["knowledge"]["conclusion"] == b["knowledge"]["conclusion"]):
        raise ValueError("Role comparison failed")
    source.verify()
    print("Matched edge", a["edge"]["id"], "unchanged", source.version, flush=True)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("file", type=Path)
    p.add_argument("--pid", type=int, required=True)
    p.add_argument("--exe", type=Path, required=True)
    args = p.parse_args()
    compare(args.file.resolve(), args.pid, args.exe)
