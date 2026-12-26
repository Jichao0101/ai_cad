from pathlib import Path

from ai_cad.contracts import Task
from ai_cad.contracts.parameter import UNITS, number
from ai_cad.contracts.study import AreaStudy
from ai_cad.workflow.nodes.review import report_id as report_fingerprint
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
        if task.deadline_unix is not None and (not number(task.deadline_unix) or task.deadline_unix <= 0):
            raise ValueError("Expected an absolute Unix deadline")
        if not task.permitted <= self._allowed or "model.decide" not in task.permitted:
            raise PermissionError("Scope exceeds application policy")
        validate_parameters(task, self._catalog)
        writes = [b for b in self._catalog.entries.values() if b.tool.writes and b.tool.name in task.permitted]
        if writes and (not task.session.strip() or not task.document.strip()
                       or any(not b.query or not b.validate or b.tool.backend != "cad" for b in writes)):
            raise PermissionError("A trial needs a bound session, document, validator and receipt query")
        if task.study is not None:
            rule = task.study
            if (not isinstance(rule, AreaStudy) or len(writes) != 1 or writes[0].tool.name != rule.tool
                    or not writes[0].planned_trial or writes[0].parent_tool or rule.surface not in writes[0].roles
                    or "surface:role" not in writes[0].tool.inputs
                    or not any(f"{rule.variable}:{unit}" in writes[0].tool.inputs for unit in UNITS)):
                raise ValueError("A comparison requires one independent trial operation with a bound variable")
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
            if response and response["accept"] and driver.task.study:
                self._verify_selection(driver.snapshot())
            result = driver.advance(response)
            if result["outcome"] in ("accepted", "rejected", "stopped"):
                self._journal.release(run)
            return result

    def _verify_selection(self, view):
        winner = view.get("comparison", {}).get("selected")
        if (not winner or view["outcome"] not in ("review", "accepted")
                or view["report_id"] != report_fingerprint(view)):
            raise ValueError("No current selection")
        command, receipt = self._journal.effect(view["run_id"], winner["operation_id"])
        binding = self._catalog.entries[command["tool"]]
        if (receipt["status"] != "trial_ready" or receipt["artifact"] != winner["artifact"]
                or receipt["version"] != winner["version"] or receipt["input_version"] != view["input_version"]
                or binding.query(command) != receipt):
            raise ValueError("Selected artifact changed")
        return dict(winner)

    def selected(self, run):
        """The only handoff from a comparison. Always recheck persisted evidence."""
        view = self.query(run)
        if view["outcome"] != "accepted":
            raise PermissionError("Selection has not been approved")
        return self._verify_selection(view)

    def advance(self, run):
        return self._advance(run)

    def confirm(self, run, *, wait_id, report_id, accept, actor):
        if type(accept) is not bool or not isinstance(actor, str) or not actor.strip():
            raise ValueError("Decision and actor required")
        return self._advance(run, dict(wait_id=wait_id, report_id=report_id, accept=accept, actor=actor))

    def run(self, task: Task) -> dict:
        return self.advance(self.create(task))
