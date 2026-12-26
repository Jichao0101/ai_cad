"""One declared CAD deliverable per review. The model can schedule, never waive checks."""
from dataclasses import asdict, dataclass

from ai_cad.application.report import selection


@dataclass(frozen=True)
class Stage:
    name: str
    source: str
    operation: str
    checks: tuple[str, ...]
    writes: tuple[str, ...]
    alternatives: tuple[str, ...] = ()

    @property
    def exits(self):
        return (self.operation, *self.alternatives)

    def __post_init__(self):
        if (not self.checks or not self.writes or not isinstance(self.alternatives, tuple)
                or any(op not in self.writes for op in self.exits)
                or not isinstance(self.checks, tuple) or not isinstance(self.writes, tuple)
                or not all(type(x) is str and x.strip() for x in
                           (self.name, self.source, self.operation, *self.checks, *self.writes))):
            raise ValueError("Incomplete stage policy")


@dataclass(frozen=True)
class StagePlan:
    key: str
    document: str
    version: str
    stages: tuple[Stage, ...]
    dynamic: bool = False

    def __post_init__(self):
        if (not all(type(s) is str and s.strip() for s in (self.key, self.document, self.version))
                or not self.stages or type(self.stages) is not tuple):
            raise ValueError("Missing stage plan identity")
        seen = {"original"}
        for stage in self.stages:
            if stage.source not in seen or stage.name in seen:
                raise ValueError("Invalid dependency or duplicate stage")
            seen.add(stage.name)

    @classmethod
    def proposed(cls, key, document, version, policy, proposal):
        """Resolve proposed checkpoints against the application's mandatory stages."""
        if type(proposal) is not dict or set(proposal) != {"stages"} or type(proposal["stages"]) is not list:
            raise ValueError("Expected ordered review stages")
        by_name = {stage.name: stage for stage in policy}
        order = proposal["stages"]
        if (not all(type(k) is str for k in order) or len(by_name) != len(policy)
                or len(order) != len(policy) or set(order) != set(by_name)):
            raise ValueError("Unknown, repeated or omitted review")
        return cls(key, document, version, tuple(by_name[k] for k in order), True)

    def bind(self, name):
        stage, = (s for s in self.stages if s.name == name)
        return StageBinding(self, stage)


@dataclass(frozen=True)
class StageBinding:
    plan: StagePlan
    stage: Stage

    def __post_init__(self):
        if self.stage not in self.plan.stages:
            raise ValueError("Stage outside plan")

    def record(self):
        plan = asdict(self.plan)
        for stage in plan["stages"]:
            if not stage["alternatives"]:
                del stage["alternatives"]
        return {"plan": plan, "stage": self.stage.name}

    def verify(self, task, parent, catalog):
        if task.document != self.plan.document:
            raise ValueError("Changed design document")
        if self.stage.source == "original":
            if parent or task.input_version != self.plan.version:
                raise ValueError("Changed baseline")
        elif (not parent or parent.controller.stage != self.plan.bind(self.stage.source)
              or parent.version != task.input_version):
            raise PermissionError("Expected approval from the planned stage")
        writes = {k for k in task.permitted if catalog.entries[k].tool.writes}
        if (not set(self.stage.exits) <= writes or not writes.issubset(self.stage.writes)
                or not all(catalog.entries[op].planned_trial for op in self.stage.exits)):
            raise PermissionError("Trial scope differs from stage")

    def ready(self, view):
        try:
            self.check_exit(view)
        except ValueError:
            return False
        return True

    def check_exit(self, view):
        winner = selection(view)
        if not winner:
            raise ValueError("No stage candidate")
        row, = (o for o in view["observations"][view.get("revision_start", 0):]
                if o["result"].get("operation_id") == winner["operation_id"])
        measured = row["result"].get("readback", {})
        if (row["tool"] not in self.stage.exits or measured.get("passed") is not True
                or any(measured.get(field) is not True for field in self.stage.checks)):
            raise ValueError("Missing deliverable or required checks")
