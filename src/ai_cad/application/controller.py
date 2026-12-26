from pathlib import Path

from ai_cad.contracts import Task
from ai_cad.core.catalog import Catalog
from ai_cad.core.executor import Executor
from ai_cad.core.journal import Journal, fingerprint
from ai_cad.runtime.checkpoint import open_graph
from ai_cad.workflow.dynamic.parameters import validate_parameters


class Controller:
    def __init__(self, catalog: Catalog, allowed: frozenset[str],
                 root: Path, revision: str):
        self._catalog = catalog
        self._allowed = allowed
        self._journal = Journal(root)
        self._policy = fingerprint({"revision": revision, "allowed": sorted(allowed),
                                    "catalog": catalog.version})

    def create(self, task: Task) -> str:
        if not task.goal.strip() or not task.input_version.strip():
            raise ValueError("Missing goal or input version")
        if type(task.budget) is not int or task.budget <= 0:
            raise ValueError("Expected a positive action budget")
        if not task.permitted <= self._allowed or "model.decide" not in task.permitted:
            raise PermissionError("Scope exceeds application policy")
        validate_parameters(task, self._catalog)
        writes = [b for b in self._catalog.entries.values() if b.tool.writes and b.tool.name in task.permitted]
        if writes and (not task.session.strip() or not task.document.strip()
                       or any(not b.query or not b.validate or b.tool.backend != "cad" for b in writes)):
            raise PermissionError("A trial needs a bound session, document, validator and receipt query")
        return self._journal.create(task, self._policy, bool(writes))

    def describe(self, run, name):
        task = self._journal.read(run, self._policy)
        return self._catalog.describe(task, name)

    def _graph(self, run):
        task = self._journal.read(run, self._policy)
        executor = Executor(self._catalog, task, run=run, journal=self._journal)
        return open_graph(self._journal.root, run, task, executor)

    def query(self, run):
        with self._graph(run) as driver:
            return driver.snapshot()

    def trace(self, run):
        with self._graph(run) as driver:
            return driver.trace()

    def _advance(self, run, response=None):
        with self._journal.driver(run), self._graph(run) as driver:
            result = driver.advance(response)
            if result["outcome"] in ("accepted", "rejected", "stopped"):
                self._journal.release(run)
            return result

    def advance(self, run):
        return self._advance(run)

    def confirm(self, run, *, wait_id, report_id, accept, actor):
        if type(accept) is not bool or not isinstance(actor, str) or not actor.strip():
            raise ValueError("Decision and actor required")
        return self._advance(run, dict(wait_id=wait_id, report_id=report_id, accept=accept, actor=actor))

    def run(self, task: Task) -> dict:
        return self.advance(self.create(task))
