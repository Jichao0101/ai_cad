"""All write requests require a live admission, bound identity, and a durable receipt."""
import json
from dataclasses import asdict, dataclass
from typing import Callable

from ai_cad.contracts import Capability, RequestRejected, State, Task, Tool
from ai_cad.core.journal import Journal


@dataclass(frozen=True)
class Binding:
    tool: Tool
    implementation: Capability | None
    validate: Callable[[Task, dict, list[dict]], None] | None = None
    query: Capability | None = None
    unavailable: Callable[[Task], str | None] | None = None
    measured_at: tuple[str, ...] = ()

    def limitation(self, task: Task):
        if self.tool.name not in task.permitted:
            return "outside_task_scope"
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


def data(value):
    if not isinstance(value, dict):
        raise TypeError("Expected a dictionary")
    return json.loads(json.dumps(value, allow_nan=False))


class Executor:
    def __init__(self, bindings: tuple[Binding, ...], task: Task, *,
                 run: str = "", journal: Journal | None = None):
        self._tools = {b.tool.name: b for b in bindings}
        if len(self._tools) != len(bindings):
            raise ValueError("Duplicate tool name")
        self._task = task
        self._run = run
        self._journal = journal

    def describe(self, name: str):
        binding = self._tools.get(name)
        if not binding:
            return {"registered": False, "available": False, "reason": "not_found", "measured_at": []}
        reason = binding.limitation(self._task)
        return data({"registered": True, "available": reason is None, "reason": reason,
                     "measured_at": binding.measured_at, "contract": asdict(binding.tool)})

    def __call__(self, name: str, payload: dict, *, state: State | None = None) -> dict:
        binding = self._tools.get(name)
        if not binding or name not in self._task.permitted:
            raise RequestRejected(f"Unavailable capability: {name}")
        args = data(payload)
        if args.get("input_version") != self._task.input_version:
            raise ValueError("Stale input")
        if binding.tool.writes and (not self._journal or not self._run or not state):
            raise PermissionError("Missing controller admission")

        def validate():
            if binding.validate:
                history = data({"items": state["observations"]})["items"] if state else []
                try:
                    binding.validate(self._task, data(args), history)
                except (TypeError, ValueError, PermissionError) as exc:
                    raise RequestRejected("invalid_binding") from exc

        if not binding.tool.writes:
            validate()
            reason = binding.limitation(self._task)
            if reason:
                return {"status": "unavailable", "reason": reason}
            if name == "model.decide":
                args["capabilities"] = [self.describe(n) for n in sorted(self._task.permitted)
                                        if not n.startswith("model.")]
            result = data(binding.implementation(args))
            if name != "model.decide" and result.get("status") == "trial_ready":
                raise RequestRejected("unexpected_trial_receipt")
            return result
        if (not self._journal or not self._run or not state or state["run_id"] != self._run
                or not binding.validate or not binding.query or binding.tool.backend != "cad"):
            raise PermissionError("Write outside a managed trial")
        index = self._task.budget - state["remaining"]
        if not 1 <= index <= self._task.budget:
            raise PermissionError("Invalid action number")
        key = f"{self._run}:{index}"
        command = {"operation_id": key, "tool": name, "args": args,
                   "session": self._task.session, "document": self._task.document}
        # A recorded command may already have changed the document. Compare its
        # exact request in claim(), then reconcile without repeating preconditions.
        if not self._journal.recorded(self._run, key):
            reason = binding.limitation(self._task)
            if reason:
                return {"status": "unavailable", "reason": reason}
            validate()
        first, reply = self._journal.claim(self._run, self._task, key, command)
        if reply is not None:
            return reply
        # Exceptions leave a pending claim. Re-entry may query but must never write twice.
        reply = data((binding.implementation if first else binding.query)(data(command)))
        if (reply.get("operation_id") != key or reply.get("document") != self._task.document
                or reply.get("session") != self._task.session
                or reply.get("status") not in ("trial_ready", "check_failed")):
            return {"status": "unknown", "operation_id": key}
        self._journal.complete(self._run, key, reply)
        return reply
