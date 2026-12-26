"""Fault injection at the CAD adapter boundary. No process termination and no forced closes."""
from argparse import ArgumentParser
from contextlib import closing
import json
from math import isclose
from pathlib import Path
import sqlite3
from unittest.mock import patch
from uuid import uuid4

from ai_cad.backends.catia.construction import construct
from ai_cad.backends.catia.reader import Source, digest
from ai_cad.backends.catia.session import connect
from ai_cad.backends.catia.workspace import Workspace
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.construction import construction
from ai_cad.bootstrap.geometry import geometry
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding
from ai_cad.operators.geometry.roles import Role
from .construct_sheet import SHEET, choose_fill


def records(root):
    with closing(sqlite3.connect((root / "journal.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        return {"effects": db.execute("SELECT count(*) FROM effects").fetchone()[0],
                "receipts": db.execute("SELECT count(reply) FROM effects").fetchone()[0],
                "held": db.execute("SELECT count(held_session) FROM tasks").fetchone()[0],
                "files": {p.name: digest(p) for p in root.glob("*.CATPart")}}


def exercise(path, pid, exe, fault):
    source = Source(pid, exe, "sheet", path, SHEET, (Role("floor", "Floor", ("SheetGeometry",)),
                                                  Role("roof", "Roof", ("SheetGeometry",))))
    source.verify()
    connect(pid, exe)
    root = Path("runs/p4-evaluation").resolve() / uuid4().hex
    root.mkdir(parents=True)
    workspace = Workspace(source, root, ("roof",))

    def choose(payload):
        if payload["observations"] and payload["observations"][-1]["result"]["status"] == "unavailable":
            return {"clarify": "Binding unavailable"}
        return choose_fill(payload)

    def service():
        tools = (Binding(Tool("model.decide", "model", "controlled fault"), choose),
                 *[b for b in geometry(source) if b.tool.name == "cad.topology"],
                 *[b for b in construction(workspace) if b.tool.name == "cad.fill"])
        return assemble(*tools, root=root, revision="p4-reconcile-v1", trial_tools={"cad.fill"})

    app = service()
    task = Task("Verify recovery", source.version, frozenset({"model.decide", "cad.topology", "cad.fill"}),
                4, str(pid + 1 if fault == "host" else pid), "wrong" if fault == "document" else source.document)
    run = app.create(task)
    print(fault, root.name, run, flush=True)
    result = {"run": run, "pid": pid, "injection": fault, "controlled_decisions": True}
    if fault in ("host", "document"):
        state = app.advance(run)
        if (state["observations"][0]["result"].get("reason") != "wrong_document_or_session"
                or records(root)["effects"] or records(root)["files"] or state["outcome"] != "stopped"):
            raise ValueError("Wrong binding reached CAD")
    else:
        # Before construction the private copy is open but unchanged. After save it is closed.
        target = ("ai_cad.backends.catia.construction.construct" if fault == "before"
                  else "ai_cad.backends.catia.workspace.Workspace._readback")
        interruption = ConnectionError("Simulated adapter loss")
        with patch(target, side_effect=interruption) as injected:
            try:
                app.advance(run)
            except ConnectionError as exc:
                if exc is not interruption:
                    raise
            injected.assert_called_once()
        result["pending"] = records(root)
        if (app.query(run)["outcome"] != "pending" or result["pending"]["effects"] != 1
                or result["pending"]["receipts"] or len(result["pending"]["files"]) != 1):
            raise ValueError("Missing pending effect")
        restarted = service()
        with patch("ai_cad.backends.catia.construction.construct", wraps=construct) as retry:
            state = restarted.advance(run)
            if restarted.advance(run) != state:
                raise ValueError("Unexpected replay")
            retry.assert_not_called()
        after = records(root)
        if after["files"] != result["pending"]["files"] or after["effects"] != 1:
            raise ValueError("Candidate changed during reconciliation")
        if fault == "before":
            if (state["outcome"] != "stopped" or state["reason"] != "unverified_effect"
                    or after["receipts"] or after["held"] != 1 or list(after["files"].values()) != [SHEET]):
                raise ValueError("Unknown effect was not quarantined")
        else:
            receipt = state["observations"][-1]["result"]
            if (state["outcome"] != "review" or after["receipts"] != 1 or receipt["status"] != "trial_ready"
                    or not isclose(receipt["readback"]["surface"]["area_mm2"], 800., abs_tol=1e-6)
                    or not receipt["readback"]["protected_unchanged"] or workspace.lookup(receipt["artifact"])[1] != receipt):
                raise ValueError("Readback not recovered")
    source.verify()
    result.update(final=records(root), state=state)
    output = root / "readback.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    print(state["outcome"], result["final"]["effects"], result["final"]["receipts"], digest(output), flush=True)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--fault", choices=("host", "document", "saved", "before"))
    args = parser.parse_args()
    for mode in ([args.fault] if args.fault else ("host", "document", "saved", "before")):
        exercise(args.file.resolve(), args.pid, args.exe, mode)
