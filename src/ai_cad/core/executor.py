"""Read-only baseline. Only explicitly assembled capabilities may run."""
import json
from dataclasses import dataclass
from ai_cad.contracts import Capability, Task, Tool


@dataclass(frozen=True)
class Binding:
    tool: Tool
    implementation: Capability


def data(value):
    if not isinstance(value, dict):
        raise TypeError("Expected a dictionary")
    return json.loads(json.dumps(value, allow_nan=False))


class Executor:
    def __init__(self, bindings: tuple[Binding, ...], task: Task):
        self._tools = {b.tool.name: b for b in bindings}
        if len(self._tools) != len(bindings):
            raise ValueError("Duplicate tool name")
        self._task = task

    def __call__(self, name: str, payload: dict) -> dict:
        binding = self._tools.get(name)
        if not binding or name not in self._task.permitted or binding.tool.writes:
            raise PermissionError(f"Unavailable capability: {name}")
        if payload.get("input_version") != self._task.input_version:
            raise ValueError("Stale input")
        return data(binding.implementation(data(payload)))
