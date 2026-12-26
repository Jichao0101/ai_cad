"""P4 controlled evaluation. The only mutable input is a private copy of the known sheet."""
from argparse import ArgumentParser
import json
import sqlite3
from contextlib import closing
from math import isclose
from pathlib import Path
from uuid import uuid4

from ai_cad.backends.catia.construction import created, measure, protections
from ai_cad.backends.catia.geometry import matching_surfaces
from ai_cad.backends.catia.inventory import open_readonly
from ai_cad.backends.catia.reader import Source, digest
from ai_cad.backends.catia.session import connect
from ai_cad.backends.catia.workspace import Workspace, clone, edit_copy
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.construction import construction
from ai_cad.bootstrap.geometry import geometry
from ai_cad.contracts import Task, Tool
from ai_cad.contracts.parameter import Parameter
from ai_cad.core.catalog import Binding
from ai_cad.operators.geometry.construction import same_surface
from ai_cad.operators.geometry.roles import Role


SHEET = "72772097012d8b0ab717acf10c901418f67a2456d8f7316c4e36017aedf62e18"


def choose(payload):
    history = payload["observations"]
    if not history:
        return {"tool": "cad.topology", "args": {"surface": "fold"}}
    last = history[-1]["result"]
    if len(history) == 1 and last["status"] == "observed":
        face, = (f for f in last["faces"] if isclose(f["area_mm2"], 800.))
        return {"tool": "cad.extract", "args": {"surface": "fold", "face": face["id"]}}
    if len(history) == 2 and last["status"] == "trial_ready":
        return {"tool": "cad.join", "args": {"surface": "side", "parent": last["artifact"]}}
    return {"finish": "Controlled readback only"}


def choose_fill(payload):
    history = payload["observations"]
    if not history:
        return {"tool": "cad.topology", "args": {"surface": "floor"}}
    if len(history) == 1:
        edges = [e["id"] for e in history[0]["result"]["edges"] if e["kind"] == "free"]
        return {"tool": "cad.fill", "args": {"surface": "floor", "edges": sorted(edges)}}
    return {"finish": "Controlled fill readback"}


def choose_extension(payload):
    history = payload["observations"]
    if not history:
        return {"tool": "cad.topology", "args": {"surface": "floor"}}
    if len(history) == 1 and history[0]["result"]["status"] == "observed":
        edge, = [e for e in history[0]["result"]["edges"] if e["kind"] == "free"
                 and all(abs(e[k][1]) < 1e-6 for k in ("start_mm", "middle_mm", "end_mm"))]
        return {"plan": [
            {"id": "extend", "tool": "cad.extrapolate", "expect": "artifact",
             "args": {"surface": "floor", "edge": edge["id"], "length": {"parameter": "allowance"}}},
            {"id": "cut", "tool": "cad.split", "expect": "artifact",
             "args": {"parent": {"from": "extend", "field": "artifact"}, "cutter": "ZX+"}},
        ]}
    return {"finish": "Controlled extrapolation and split"}


def variant(workspace, rows, extension=False):
    source = workspace.source
    base, receipt = workspace.lookup(rows[-1]["artifact"])
    target = workspace.root / ("variant-" + uuid4().hex + ".CATPart")
    clone(base, target, receipt["version"])
    print("variant", target.name, flush=True)

    def read(doc):
        shapes = [measure(doc, created(doc, row["artifact"])) for row in rows]
        return {"features": shapes, "protected": protections(workspace, doc)}

    with edit_copy(source, target, receipt["version"]) as (doc, guard):
        point, = matching_surfaces(doc, "Floor_start", ("SheetGeometry",))
        x = point[2].X
        if not isclose(float(x.Value), 0., abs_tol=1e-6):
            raise ValueError("Unexpected source coordinate")
        guard()
        x.Value = 4.
        doc.Part.Update()
        updated = read(doc)
    with open_readonly(connect(source.pid, source.exe), target) as doc:
        point, = matching_surfaces(doc, "Floor_start", ("SheetGeometry",))
        if not isclose(float(point[2].X.Value), 4., abs_tol=1e-6):
            raise ValueError("Input not persisted")
        reopened = read(doc)
    for i, row in enumerate(rows):
        initial = row["readback"]["surface"]
        original, expected = ((1000., 900.), (800., 720.))[i] if extension else ((800., 720.), (1100., 1020.))[i]
        if extension:
            y = (7.5, 10.)[i]
            for geometry in (initial, updated["features"][i], reopened["features"][i]):
                if not isclose(geometry["center_mm"][1], y, abs_tol=1e-6):
                    raise ValueError("Unexpected retained side")
        if (not all(item["features"][i][k] == initial[k] for item in (updated, reopened)
                    for k in ("feature", "faces", "shared"))
                or not isclose(initial["area_mm2"], original, abs_tol=1e-6)
                or not isclose(updated["features"][i]["area_mm2"], expected, abs_tol=1e-6)
                or not same_surface(updated["features"][i], reopened["features"][i])
                or not all(same_surface(row["before_save"]["protected"]["roof"], item["protected"]["roof"])
                           for item in (updated, reopened))):
            raise ValueError("Association or protection failed")
        workspace.lookup(row["artifact"])
    source.verify()
    return {"name": target.name, "version": digest(target), "input_x_mm": [0., 4.],
            "updated": updated, "reopened": reopened}


def exercise(path, pid, exe, fill=False, extension=False, stale=False):
    extension = extension or stale
    source = Source(pid, exe, "sheet", path, SHEET, tuple(
        Role(s.lower(), s, ("SheetGeometry",)) for s in ("Fold", "Floor", "Side", "Roof")))
    source.verify()
    connect(pid, exe)
    root = Path("runs/p4-evaluation").resolve() / uuid4().hex
    root.mkdir(parents=True)
    print("root", root, flush=True)
    workspace = Workspace(source, root, ("roof",))
    operations = construction(workspace, cutters=("ZX+",) if extension else ())
    calls = []
    strategy = choose_extension if extension else choose_fill if fill else choose

    def decision(request):
        calls.append(len(request["observations"]))
        choice = strategy(request)
        if stale and "plan" in choice:
            choice["plan"][0]["args"]["edge"] = "expired-reference"
        return choice

    bindings = (Binding(Tool("model.decide", "model", "controlled sequence"), decision), *geometry(source), *operations)
    app = assemble(*bindings, root=root, revision="p4-test-v2", trial_tools={b.tool.name for b in operations})
    params = (Parameter("allowance", source.version, "cad.extrapolate", "length", "mm", "trial",
                        {"actor": "fixture", "authorization": "controlled-sheet-only", "value": 5.}),) if extension else ()
    run = app.create(Task("Verify associative surfaces", source.version,
                          frozenset(b.tool.name for b in bindings), 4, str(pid), source.document, params))
    print("run", run, flush=True)
    state = app.advance(run)
    rows = [o["result"] for o in state["observations"][1:]]
    report = {"run": run, "pid": pid, "controlled_decisions": True, "decision_points": calls, "state": state}
    output = root / "readback.json"
    if stale:
        with closing(sqlite3.connect((root / "journal.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
            count, = db.execute("SELECT count(*) FROM effects WHERE run=?", (run,)).fetchone()
        candidates = len(list(root.glob("*.CATPart")))
        source.verify()
        report.update(effect_claims=count, candidates=candidates)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
        if (state["outcome"] != "rejected" or state.get("reason") != "invalid_binding" or count or candidates
                or state.get("refusal") != {"at": "extend", "tool": "cad.extrapolate", "skipped": ["cut"]}
                or calls != [0, 1] or len(state["observations"]) != 1
                or state["observations"][0]["result"]["status"] != "observed"):
            raise ValueError("Stale boundary was not refused before dispatch")
        print("Rejected before extension", count, candidates, digest(output), flush=True)
        return
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print("outcome", state["outcome"], [r["status"] for r in rows], flush=True)
    if (state["outcome"] != "review" or len(rows) != (1 if fill else 2)
            or not all(r["status"] == "trial_ready" for r in rows)
            or (not fill and rows[1]["parent_version"] != rows[0]["version"])):
        raise ValueError("No verified trial")
    if extension and (calls != [0, 1, 3] or not all(o["step"].get("trial_only") for o in state["observations"][1:])):
        raise ValueError("Unexpected model re-entry or missing trial lineage")
    report["variant"] = variant(workspace, rows, extension)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print("areas", [r["readback"]["surface"]["area_mm2"] for r in rows],
          [f["area_mm2"] for f in report["variant"]["reopened"]["features"]], digest(output), flush=True)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("file", type=Path)
    p.add_argument("--pid", type=int, required=True)
    p.add_argument("--exe", type=Path, required=True)
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--fill", action="store_true")
    modes.add_argument("--extension", action="store_true")
    modes.add_argument("--stale-edge", action="store_true")
    args = p.parse_args()
    exercise(args.file.resolve(), args.pid, args.exe, args.fill, args.extension, args.stale_edge)
