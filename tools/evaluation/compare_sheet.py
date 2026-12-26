"""Controlled comparison of three independent extrapolations. No customer geometry."""
from argparse import ArgumentParser
import json
from math import isclose
from pathlib import Path
from uuid import uuid4

from ai_cad.backends.catia.reader import Source, digest
from ai_cad.backends.catia.session import connect
from ai_cad.backends.catia.workspace import Workspace
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.construction import construction
from ai_cad.bootstrap.geometry import geometry
from ai_cad.contracts import Task, Tool
from ai_cad.contracts.parameter import Parameter
from ai_cad.contracts.study import AreaStudy
from ai_cad.core.catalog import Binding
from ai_cad.operators.geometry.roles import Role
from .construct_sheet import SHEET, choose_extension


def exercise(path, pid, exe, infeasible=False):
    source = Source(pid, exe, "sheet", path, SHEET, (Role("floor", "Floor", ("SheetGeometry",)),
                                                  Role("roof", "Roof", ("SheetGeometry",))))
    source.verify()
    connect(pid, exe)
    root = Path("runs/p4-evaluation").resolve() / uuid4().hex
    root.mkdir(parents=True)
    workspace = Workspace(source, root, ("roof",))
    rule = AreaStudy("cad.extrapolate", "floor", "length", "controlled sheet only", 900., 1050., "maximize")
    if infeasible:
        # The fifth option would fit. It must not be dispatched after four failures.
        lengths = (7., 8., 9., 10., 5.)
    else:
        lengths = (5., 3., 8.)
    params = tuple(Parameter("option" + str(i), source.version, rule.tool, rule.variable, "mm", "trial",
                             {"actor": "fixture", "authorization": rule.source, "value": value})
                   for i, value in enumerate(lengths))

    def choose(payload):
        history = payload["observations"]
        if not history:
            return {"tool": "cad.topology", "args": {"surface": "floor"}}
        if len(history) > len(lengths):
            return {"finish": "Compare according to the authorized area study"}
        extension = choose_extension({"observations": history[:1]})["plan"][0]
        extension["args"]["length"]["parameter"] = params[len(history)-1].name
        return {"plan": [extension]}

    bindings = (Binding(Tool("model.decide", "model", "controlled alternatives"), choose),
                *[b for b in geometry(source) if b.tool.name == "cad.topology"],
                *[b for b in construction(workspace) if b.tool.name == rule.tool])
    app = assemble(*bindings, root=root, revision="p4-study-v2", trial_tools={rule.tool})
    run = app.create(Task("Compare controlled extensions", source.version, frozenset(b.tool.name for b in bindings),
                          6, str(pid), source.document, params, rule))
    print("root", root, "run", run, flush=True)
    review = app.advance(run)
    report = {"run": run, "pid": pid, "controlled_decisions": True, "review": review}
    output = root / "readback.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    if infeasible:
        records = [o for o in review["observations"] if o["tool"] == rule.tool]
        if (review["outcome"] != "stopped" or review["reason"] != "retry_limit" or "wait_id" in review
                or review["comparison"]["selected"] is not None or len(list(root.glob("*.CATPart"))) != 4
                or [r["failed_attempt"]["retries"] for r in records] != [0, 1, 2, 3]
                or app.advance(run) != review):
            raise ValueError("Trial budget was not enforced")
        for record, length in zip(records, lengths[:4], strict=True):
            _, row = workspace.lookup(record["result"]["artifact"])
            if (row["parent_version"] != SHEET or record["feedback"]["issue"] != "area_outside_limits"
                    or not isclose(row["readback"]["surface"]["area_mm2"], 800 + length * 40, abs_tol=1e-6)):
                raise ValueError("Incorrect failure evidence")
        source.verify()
        print("retry_limit", [r["area_mm2"] for r in review["comparison"]["candidates"]], digest(output))
        return
    if review["outcome"] != "review":
        raise ValueError(review["reason"])
    comparison = review["comparison"]
    rows = comparison["candidates"]
    if (len(rows) != 3 or len(list(root.glob("*.CATPart"))) != 3 or comparison["selected"] != rows[0]
            or [r["assessment"] for r in rows] != ["feasible", "feasible", "area_outside_limits"]):
        raise ValueError("Unexpected comparison")
    for row, length in zip(rows, lengths, strict=True):
        _, result = workspace.lookup(row["artifact"])
        if (result["parent_version"] != SHEET or not row["trial_only"]
                or not isclose(row["area_mm2"], 800 + length * 40, abs_tol=1e-6)
                or not isclose(result["readback"]["settings"]["length_mm"], length, abs_tol=1e-6)):
            raise ValueError("Unexpected geometry")
    # Exercise the test-only handoff. This is not a user's engineering approval.
    confirmed = app.confirm(run, wait_id=review["wait_id"], report_id=review["report_id"],
                            accept=True, actor="automated-fixture-only")
    report.update(approval=confirmed["approval"], handoff=app.selected(run))
    if report["handoff"] != rows[0]:
        raise ValueError("Unexpected handoff")
    source.verify()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    print([r["area_mm2"] for r in rows], report["handoff"]["area_mm2"], digest(output), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--infeasible", action="store_true")
    args = parser.parse_args()
    exercise(args.file.resolve(), args.pid, args.exe, args.infeasible)
