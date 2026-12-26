"""Persistent task identity and graph state. Host objects stay in the backend."""
from dataclasses import dataclass
from typing import TypedDict

from .parameter import Parameter
from .plan import Action
from .study import AreaStudy


@dataclass(frozen=True)
class Task:
    goal: str
    input_version: str
    permitted: frozenset[str]
    budget: int
    session: str = ""
    document: str = ""
    parameters: tuple[Parameter, ...] = ()
    study: AreaStudy | None = None
    deadline_unix: float | None = None


class State(TypedDict, total=False):
    run_id: str
    goal: str
    input_version: str
    remaining: int
    observations: list[dict]
    action: Action
    queue: list[dict]
    workflow: str
    results: dict
    step: dict
    outcome: str
    reason: str
    question: str
    refusal: dict
    report_id: str
    approval: dict
    comparison: dict
    revisions: list[dict]
    revision_start: int
