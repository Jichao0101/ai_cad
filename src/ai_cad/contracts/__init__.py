"""Versioned, serializable graph data. No host or framework dependencies."""
from dataclasses import dataclass
from typing import Literal, Protocol, TypedDict

Backend = Literal["model", "knowledge", "cad"]


@dataclass(frozen=True)
class Tool:
    name: str
    backend: Backend
    description: str
    writes: bool = False


@dataclass(frozen=True)
class Task:
    goal: str
    input_version: str
    permitted: frozenset[str]
    budget: int
    session: str = ""
    document: str = ""


class State(TypedDict, total=False):
    run_id: str
    goal: str
    input_version: str
    remaining: int
    observations: list[dict]
    action: dict
    outcome: str
    reason: str
    report_id: str
    approval: dict


class RequestRejected(PermissionError):
    """The operation was refused before dispatch."""


class Capability(Protocol):
    def __call__(self, payload: dict) -> dict: ...


class Execute(Protocol):
    def __call__(self, name: str, payload: dict, *, state: State | None = None) -> dict: ...
