from dataclasses import dataclass, field
from pathlib import Path

from ai_cad.application.stages import StageBinding
from ai_cad.application.report import selection, stage_files
from ai_cad.contracts import Task
from ai_cad.contracts.parameter import UNITS, number
from ai_cad.contracts.study import AreaStudy
from ai_cad.workflow.nodes.review import report_id as report_fingerprint
from ai_cad.core.catalog import Catalog
from ai_cad.core.executor import Executor
from ai_cad.core.journal import Journal, fingerprint
from ai_cad.runtime.checkpoint import open_graph
from ai_cad.workflow.dynamic.parameters import validate_parameters


@dataclass(frozen=True)
class ApprovedInput:
    """Pinned parent selection. Keep the authority local, never in model arguments."""
    run: str
    report_id: str
    artifact: str
    version: str
    controller: "Controller" = field(repr=False, compare=False)

    def verify(self, version):
        if version != self.version or self.controller.release(self.run) != self:
            raise ValueError("Upstream selection changed")

    def identity(self):
        return [self.run, self.report_id, self.artifact, self.version]


class Controller:
    def __init__(self, catalog: Catalog, allowed: frozenset[str],
                 root: Path, revision: str, upstream: ApprovedInput | None = None,
                 stage: StageBinding | None = None):
        self._catalog = catalog
        self._allowed = allowed
        self._journal = Journal(root)
        self._upstream = upstream
        self._stage = stage
        policy = {"revision": revision, "allowed": sorted(allowed), "catalog": catalog.version}
        if upstream is not None:
            policy["upstream"] = upstream.identity()
        if stage:
            policy["stage"] = stage.record()
        self._policy = fingerprint(policy)

    @property
    def stage(self):
        return self._stage

    def _check_input(self, task):
        if self.stage:
            self.stage.verify(task, self._upstream, self._catalog)
        if self._upstream is not None:
            self._upstream.verify(task.input_version)

    def create(self, task: Task) -> str:
        if not task.goal.strip() or not task.input_version.strip():
            raise ValueError("Missing goal or input version")
        if type(task.budget) is not int or task.budget <= 0:
            raise ValueError("Expected a positive action budget")
        if task.deadline_unix is not None and (not number(task.deadline_unix) or task.deadline_unix <= 0):
            raise ValueError("Expected an absolute Unix deadline")
        if not task.permitted <= self._allowed or "model.decide" not in task.permitted:
            raise PermissionError("Scope exceeds application policy")
        self._check_input(task)
        validate_parameters(task, self._catalog)
        writes = [b for b in self._catalog.entries.values() if b.tool.writes and b.tool.name in task.permitted]
        workflows = [b for b in writes if b.tool.kind == "workflow"]
        if any(not self._catalog.describe(task, b.tool.name)["available"] for b in workflows):
            raise PermissionError("Missing trial workflow dependency")
        writes = [b for b in writes if b.tool.kind != "workflow"]
        if writes and (not task.session.strip() or not task.document.strip()
                       or any(not b.query or not b.validate or b.tool.backend != "cad" for b in writes)):
            raise PermissionError("A trial needs a bound session, document, validator and receipt query")
        roots = {b.report_root for b in writes}
        if len(roots) > 1:
            raise ValueError("All stage candidates must share an output directory")
        if task.study is not None:
            rule = task.study
            if (not isinstance(rule, AreaStudy) or len(writes) != 1 or writes[0].tool.name != rule.tool
                    or not writes[0].planned_trial or writes[0].parent_tool or rule.surface not in writes[0].roles
                    or "surface:role" not in writes[0].tool.inputs
                    or not any(f"{rule.variable}:{unit}" in writes[0].tool.inputs for unit in UNITS)):
                raise ValueError("A comparison requires one independent trial operation with a bound variable")
        return self._journal.create(task, self._policy, bool(writes),
                                    stage=self.stage.record() if self.stage else None)

    def describe(self, run, name):
        task = self._journal.read(run, self._policy)
        return self._catalog.describe(task, name)

    def _graph(self, run):
        task = self._journal.read(run, self._policy)
        executor = Executor(self._catalog, task, run=run, journal=self._journal)
        return open_graph(self._journal.root, run, task, executor,
                          self.stage.ready if self.stage and not task.study else None)

    def query(self, run):
        with self._graph(run) as driver:
            return driver.snapshot()

    def trace(self, run):
        with self._graph(run) as driver:
            return driver.trace()

    def _report_root(self, task, view):
        if not any(o["result"].get("operation_id") for o in view.get("observations", ())):
            return ""
        return next((b.report_root for b in self._catalog.entries.values()
                     if b.report_root and b.tool.writes and b.tool.name in task.permitted), "")

    def report_path(self, run):
        with self._graph(run) as driver:
            view = driver.snapshot()
            root = self._report_root(driver.task, view)
            if not root or view["outcome"] not in ("accepted", "review", "rejected", "stopped"):
                raise ValueError("No stage report")
            return stage_files(root, driver.task, view, verify=True, checkpoint=self.stage)

    def _advance(self, run, response=None):
        with self._journal.driver(run), self._graph(run) as driver:
            self._check_input(driver.task)
            if response:
                view = driver.snapshot()
                root = self._report_root(driver.task, view)
                if view.get("wait_id") != response["wait_id"] or view.get("report_id") != response["report_id"]:
                    raise ValueError("Stale approval")
                if root:
                    stage_files(root, driver.task, view, verify=True, checkpoint=self.stage)
                if response["accept"] and self.stage:
                    self.stage.check_exit(view)
                if response["accept"] and (driver.task.study or root or self.stage):
                    self._verify_selection(view)
            result = driver.advance(response)
            root = self._report_root(driver.task, result)
            if root and result["outcome"] in ("accepted", "review", "rejected", "stopped"):
                stage_files(root, driver.task, result, checkpoint=self.stage)
            if result["outcome"] in ("accepted", "rejected", "stopped"):
                self._journal.release(run)
            return result

    def _verify_selection(self, view):
        winner = selection(view)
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
        """Return only an approved artifact, after verifying the committed report and receipt."""
        self._check_input(self._journal.read(run, self._policy))
        view = self.query(run)
        if view["outcome"] != "accepted":
            raise PermissionError("Selection has not been approved")
        if self._report_root(self._journal.read(run, self._policy), view):
            self.report_path(run)
        return self._verify_selection(view)

    def provenance(self, run):
        """Read the bound source and selected operation from this task's journal."""
        selected = self.selected(run)
        task = self._journal.read(run, self._policy)
        command, _ = self._journal.effect(run, selected["operation_id"])
        return task.document, task.input_version, self._upstream, command["tool"]

    def release(self, run):
        """Verify the selected chain, including intermediate copies, before branch reuse."""
        selected = self.selected(run)
        view = self.query(run)
        rows = {o["result"]["artifact"]: o for o in view["observations"]
                if o["result"].get("status") == "trial_ready" and o["result"].get("artifact")}
        key, version = selected["artifact"], selected["version"]
        while key is not None:
            row = rows.pop(key, None)
            if not row:
                raise ValueError("Missing upstream chain")
            command, receipt = self._journal.effect(run, row["result"]["operation_id"])
            if (receipt != row["result"] or receipt["version"] != version or command["tool"] != row["tool"]
                    or self._catalog.entries[command["tool"]].query(command) != receipt):
                raise ValueError("Upstream chain changed")
            key = command["args"].get("parent")
            version = receipt["parent_version"]
        if version != view["input_version"]:
            raise ValueError("Upstream baseline changed")
        return ApprovedInput(run, view["report_id"], selected["artifact"], selected["version"], self)

    def advance(self, run):
        return self._advance(run)

    def confirm(self, run, *, wait_id, report_id, accept, actor):
        if type(accept) is not bool or not isinstance(actor, str) or not actor.strip():
            raise ValueError("Decision and actor required")
        return self._advance(run, dict(wait_id=wait_id, report_id=report_id, accept=accept, actor=actor))

    def revise(self, run, *, wait_id, report_id, actor, opinion):
        if not all(isinstance(item, str) and item.strip() for item in (actor, opinion)):
            raise ValueError("Reviewer and revision request required")
        task = self._journal.read(run, self._policy)
        if not (task.study or self._report_root(task, self.query(run))):
            raise PermissionError("No managed trial to revise")
        return self._advance(run, dict(wait_id=wait_id, report_id=report_id, accept=False,
                                       actor=actor, opinion=opinion.strip()))

    def run(self, task: Task) -> dict:
        return self.advance(self.create(task))
