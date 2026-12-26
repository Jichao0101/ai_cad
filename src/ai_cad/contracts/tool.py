"""Public engineering capabilities and serializable backend responses."""
from dataclasses import dataclass
from typing import Literal, Protocol

Backend = Literal["model", "knowledge", "cad"]


@dataclass(frozen=True)
class Tool:
    name: str
    backend: Backend
    description: str
    writes: bool = False
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    requires: tuple[str, ...] = ()
    checks: tuple[str, ...] = ()
    failures: tuple[str, ...] = ()
    version: str = "1"
    effect: str = ""
    recovery: str = ""
    kind: Literal["operator", "composite", "workflow"] = "operator"
    proceed_when: tuple[str, str] | None = None


class BudgetExhausted(RuntimeError):
    """Further dispatch is forbidden. Existing effects may still be reconciled."""


class RequestRejected(PermissionError):
    """The operation was refused before dispatch."""


class Capability(Protocol):
    def __call__(self, payload: dict) -> dict: ...
