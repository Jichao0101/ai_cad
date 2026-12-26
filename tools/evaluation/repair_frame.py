"""Two controlled fault injections on a hollow frame. No inference or customer files."""
from argparse import ArgumentParser
from contextlib import closing
import json
from math import dist, isclose
from pathlib import Path
import sqlite3
from uuid import uuid4

from ai_cad.backends.catia.reader import Source, digest
from ai_cad.backends.catia.session import connect
from ai_cad.backends.catia.workspace import Workspace
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.construction import boundary_check, construction
from ai_cad.bootstrap.geometry import geometry
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding
from ai_cad.operators.geometry.roles import Role
from ai_cad.operators.geometry.seam import SeamRule
from ai_cad.operators.geometry.section import Station
from .sheet import create_sheet


FRAME = "8583f93281bdf67ea1e35eeb42fe3226dc17106ea67a8a62993473784a28d170"
RULE = SeamRule("opening", "controlled frame only", 0.01, (
    ("west", (0., 10., 0.)), ("east", (40., 10., 0.)),
    ("south", (20., 0., 0.)), ("north", (20., 20., 0.))))


def trace_then_fill(edges):
    return {"plan": [
        {"id": "trace", "tool": "cad.boundary", "args": {"edges": edges}, "expect": "closure"},
        {"id": "patch", "tool": "cad.fill", "expect": "artifact",
         "args": {"surface": "opening", "edges": {"from": "trace", "field": "ordered"}}}]}


def decide(payload):
    history = payload["observations"]
    if not history:
        return {"tool": "cad.topology", "args": {"surface": "guide"}}
    last = history[-1]
    row = last["result"]
    if row["status"] == "trial_ready":
        return {"finish": "Controlled frame trial"}
    if last["tool"] == "cad.fill" and last.get("feedback", {}).get("issue") == "seam_deviation":
        # Change method. Deliberately leave one support out for the second injection.
        return {"plan": [{"id": role, "tool": "cad.topology", "args": {"surface": role},
                          "expect": "edges"} for role in ("west", "east", "south")]}
    if row.get("closure") == "open_or_branched":
        role, = row["unobserved"]
        return {"tool": "cad.topology", "args": {"surface": role}}
    if last["tool"] != "cad.topology" or row["status"] != "observed":
        raise RuntimeError("Unexpected observation")
    if last["args"]["surface"] == "guide":
        return {"tool": "cad.fill", "args": {"surface": "guide", "edges": [e["id"] for e in row["edges"]]}}
    if history[-2]["tool"] == "cad.boundary":
        broken = history[-2]
        ends = {tuple(p["point_mm"]) for p in broken["result"]["breakpoints"]}
        missing, = [edge for edge in row["edges"] if edge["kind"] == "free"
                    and {tuple(edge[k]) for k in ("start_mm", "end_mm")} == ends]
        return trace_then_fill([*broken["args"]["edges"], missing["id"]])
    failed, = [o["result"] for o in history if o["result"]["status"] == "check_failed"]
    samples = failed["readback"]["seam"]["samples"]
    center = [sum(p["target_mm"][i] for p in samples) / len(samples) for i in range(3)]
    edges = []
    for item in history:
        if item["tool"] == "cad.topology" and item["args"]["surface"] != "guide":
            candidates = [e for e in item["result"]["edges"] if e["kind"] == "free"]
            edges.append(min(candidates, key=lambda e: dist(e["middle_mm"], center))["id"])
    return trace_then_fill(edges)


def evaluate(workspace, report, station=None):
    history = report["state"]["observations"]
    extra = int(station is not None)
    fills = [o["result"] for o in history if o["tool"] == "cad.fill"]
    if (report["state"]["outcome"] != "review" or report["effects"] != 2 + extra
            or report["decision_points"] != [0, 1, 2, 5, 6, 7, 9] + ([10] if station else [])
            or [r["status"] for r in fills] != ["check_failed", "trial_ready"]
            or len({r["artifact"] for r in fills}) != 2
            or len(list(workspace.root.glob("*.CATPart"))) != 2 + extra):
        raise ValueError("Unexpected trial sequence")
    broken, checked = [o for o in history if o["tool"] == "cad.boundary"]
    if (broken["result"]["closure"] != "open_or_branched"
            or {tuple(p["point_mm"]) for p in broken["result"]["breakpoints"]} != {(0, 20, 0), (40, 20, 0)}
            or [s["id"] for s in broken["feedback"]["skipped"]] != ["patch"]
            or checked["result"]["closure"] != "closed"
            or history[-1-extra]["args"]["edges"] != checked["result"]["ordered"]):
        raise ValueError("Missing gap diagnostics or stale edges")
    for row, expected in zip(fills, (5., 0.), strict=True):
        readback = row["readback"]
        audit = readback["protected_regions"]
        if (set(audit) != set(RULE.supports) or any(not item["passed"] or item["edges"] != 4
                                                  or item["faces"] != 1 for item in audit.values())):
            raise ValueError("Missing protected support measurements")
        seam = readback["seam"]
        if (workspace.lookup(row["artifact"])[1] != row or row["parent_version"] != workspace.source.version
                or not all(readback[k] for k in ("reopened_consistent", "reference_unchanged",
                                                "protected_unchanged", "topology_matches"))
                or not isclose(readback["surface"]["area_mm2"], 800., abs_tol=1e-6)
                or seam["source"] != RULE.source or seam["limit_mm"] != RULE.limit_mm
                or len(seam["samples"]) != 12 or seam["passed"] != (expected == 0.)
                or not all(isclose(s["deviation_mm"], expected, abs_tol=1e-6) for s in seam["samples"])):
            raise ValueError("Unexpected readback")
    if station:
        row = history[-1]["result"]
        read = row["readback"]
        if (history[-1]["tool"] != "cad.section" or row["status"] != "trial_ready"
                or row["parent_version"] != fills[-1]["version"]
                or workspace.lookup(row["artifact"])[1] != row or not read["passed"]
                or len(read["protected_regions"]) != 5 or not read["protected_unchanged"]
                or not isclose(read["section"]["length_mm"], 20., abs_tol=1e-6)):
            raise ValueError("Failed downstream section")
        print("section", read["section"], flush=True)
    workspace.source.verify()
    return [row["readback"]["seam"]["max_deviation_mm"] for row in fills]


def exercise(path, pid, exe, section=False):
    # The synthetic rectangle spans X=0..40 and Y=0..20. Only this fixture defines these criteria.
    station = Station("middle", "synthetic 40 x 20 rectangle", "X", 20., 20., 1e-6) if section else None
    root = Path("runs/p4-evaluation").resolve()
    connect(pid, exe)
    if path:
        path, version = path.resolve(), FRAME
    else:
        path = create_sheet(pid, exe, root, frame=True)
        version = digest(path)
    source = Source(pid, exe, "frame", path, version, tuple(
        Role(s.lower(), s, ("SheetGeometry",)) for s in ("West", "East", "South", "North", "Guide")))
    source.verify()
    root /= uuid4().hex
    root.mkdir()
    workspace = Workspace(source, root, RULE.supports, RULE)
    calls = []

    def controlled(payload):
        calls.append(len(payload["observations"]))
        print("decision", calls[-1], flush=True)
        history = payload["observations"]
        if (station and history and history[-1]["tool"] == "cad.fill"
                and history[-1]["result"]["status"] == "trial_ready"):
            return {"tool": "cad.section", "args": {"parent": history[-1]["result"]["artifact"],
                                                   "cutter": station.role}}
        return decide(payload)

    writes = {"cad.fill", "cad.section"} if station else {"cad.fill"}
    bindings = (Binding(Tool("model.decide", "model", "controlled decisions"), controlled),
                *[b for b in geometry(source) if b.tool.name == "cad.topology"],
                boundary_check(workspace), *[b for b in construction(workspace, station=station) if b.tool.name in writes])
    app = assemble(*bindings, root=root, revision="frame-section-v1" if station else "p4-frame-v1", trial_tools=writes)
    run = app.create(Task("Controlled frame repair", version, frozenset(b.tool.name for b in bindings),
                          13, str(pid), source.document))
    print("root", root, "run", run, flush=True)
    state = app.advance(run)
    with closing(sqlite3.connect((root / "journal.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        count, = db.execute("SELECT count(*) FROM effects WHERE run=?", (run,)).fetchone()
    report = {"run": run, "pid": pid, "controlled_decisions": True, "decision_points": calls,
              "effects": count, "state": state}
    output = root / "readback.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print(state["outcome"], state.get("reason"), count, digest(output), flush=True)
    print("deviations", evaluate(workspace, report, station), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("file", type=Path, nargs="?")
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--section", action="store_true")
    args = parser.parse_args()
    exercise(args.file, args.pid, args.exe, args.section)
