"""Static task capability view. Only runtime bindings can reach the implementation."""
from dataclasses import asdict, dataclass
import json
from types import MappingProxyType
from typing import Callable

from ai_cad.contracts import Capability, Task, Tool
from ai_cad.core.journal import canonical, fingerprint


@dataclass(frozen=True)
class Binding:
    tool: Tool
    implementation: Capability | None
    validate: Callable[[Task, dict, list[dict]], None] | None = None
    query: Capability | None = None
    unavailable: Callable[[Task], str | None] | None = None
    measured_at: tuple[str, ...] = ()
    contextual: bool = False
    read_only_planner: bool = False
    roles: tuple[str, ...] = ()
    recipe: str = ""
    planned_trial: bool = False
    parent_tool: str = ""
    report_root: str = ""
    trial_preview: str = ""

    def limitation(self, task: Task):
        if self.tool.name not in task.permitted:
            return "outside_task_scope"
        if self.tool.kind == "workflow":
            return None if self.recipe else "workflow_not_bound"
        if self.implementation is None:
            return "not_implemented"
        if self.unavailable:
            try:
                reason = self.unavailable(task)
            except Exception:
                return "environment_unverified"
            if reason is not None:
                return reason if isinstance(reason, str) and reason.strip() else "environment_unverified"
        return None


class Catalog:
    def __init__(self, bindings: tuple[Binding, ...]):
        entries = {}
        for item in bindings:
            tool = item.tool
            if not tool.name.strip() or tool.name in entries:
                raise ValueError("Missing or duplicate tool name")
            if tool.kind not in ("operator", "composite", "workflow"):
                raise ValueError("Invalid tool kind")
            if tool.backend not in ("cad", "knowledge", "model"):
                raise ValueError("Invalid backend")
            if tool.name.startswith("model.") != (tool.backend == "model"):
                raise ValueError("Model namespace is reserved")
            if tool.name in {"decide", "operate", "evaluate", "compare", "review", "engineering"}:
                raise ValueError("Internal node name is reserved")
            if item.planned_trial and (not tool.writes or tool.backend != "cad" or not item.validate
                                       or not item.query or not item.implementation
                                       or "artifact:observed_id" not in tool.outputs):
                raise ValueError("A planned trial requires validated effects and a candidate receipt")
            if item.parent_tool and (not item.planned_trial or "parent:observed_id" not in tool.inputs):
                raise ValueError("Expected a declared upstream candidate")
            if tool.proceed_when is not None:
                gate = tool.proceed_when
                if (tool.writes or tool.backend == "model" or tool.kind == "workflow"
                        or not isinstance(gate, tuple) or len(gate) != 2
                        or not all(type(s) is str and s.strip() for s in gate)
                        or gate[0] not in {s.partition(":")[0] for s in tool.outputs}):
                    raise ValueError("Expected a declared read result and its continuation value")
            if item.recipe and (tool.kind != "workflow" or not item.measured_at or not all(
                    isinstance(ref, str) and ref.strip() for ref in item.measured_at)):
                raise ValueError("A frozen workflow needs a validation reference")
            if tool.kind == "workflow" and item.implementation is not None:
                raise ValueError("A workflow requires a graph binding, not a direct callback")
            if (tool.kind == "composite" and tool.writes and item.implementation is not None
                    and not (item.planned_trial and (item.parent_tool or item.trial_preview) and item.report_root and item.roles)):
                raise ValueError("Composite writes require an isolated, validated child trial")
            if item.contextual and (tool.kind != "composite" or tool.writes or tool.backend == "model"):
                raise ValueError("Only read-only composite tools consume task evidence")
            entries[tool.name] = item
        for item in entries.values():
            if item.trial_preview:
                preview = entries.get(item.trial_preview)
                if (not preview or preview.tool.writes or preview.tool.backend!="cad" or not preview.validate
                        or not item.planned_trial or item.parent_tool or "preview:observed_id" not in item.tool.inputs
                        or "preview:observed_id" not in preview.tool.outputs or not preview.implementation):
                    raise ValueError("Missing trial preview binding")
            if item.recipe:
                steps = json.loads(item.recipe)
                if not isinstance(steps, list) or not steps:
                    raise ValueError("Invalid workflow recipe")
                writes = False
                for row in steps:
                    op = entries.get(row["tool"])
                    if not op or op.tool.backend == "model" or op.tool.kind == "workflow":
                        raise ValueError("Invalid workflow dependency")
                    if op.tool.writes and not op.planned_trial:
                        raise ValueError("Workflow needs an admitted trial operation")
                    writes |= op.tool.writes
                if writes != item.tool.writes or (writes and item.tool.backend != "cad"):
                    raise ValueError("Workflow effects do not match declared scope")
        self.entries = MappingProxyType(entries)
        self.version = fingerprint([
            (asdict(b.tool), b.measured_at, b.implementation is not None,
             bool(b.query), bool(b.validate), bool(b.unavailable), b.contextual, b.read_only_planner, b.roles, b.recipe,
             b.planned_trial, b.parent_tool, b.report_root, *((b.trial_preview,) if b.trial_preview else ()))
            for _, b in sorted(entries.items())
        ])

    def describe(self, task: Task, name: str):
        binding = self.entries.get(name)
        if not binding:
            return {"registered": False, "available": False, "reason": "not_found", "measured_at": []}
        reason = binding.limitation(task)
        if not reason and binding.recipe:
            for row in json.loads(binding.recipe):
                if self.entries[row["tool"]].limitation(task):
                    reason = "workflow_dependency_unavailable"
                    break
        return {"registered": True, "available": reason is None, "reason": reason, "roles": list(binding.roles),
                "measured_at": list(binding.measured_at), "contract": json.loads(canonical(asdict(binding.tool)))}

    def visible(self, task: Task):
        return [self.describe(task, name) for name in sorted(task.permitted)
                if name in self.entries and self.entries[name].tool.backend != "model"]
