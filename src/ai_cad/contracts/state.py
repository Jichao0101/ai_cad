"""Persistent task identity and graph state. Host objects stay in the backend."""
from dataclasses import dataclass
from typing import TypedDict

from .plan import Action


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
    action: Action
    queue: list[dict]
    workflow: str
    results: dict
    step: dict
    outcome: str
    reason: str
    report_id: str
    approval: dict
