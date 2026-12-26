"""Execution port injected into nodes by the shared runtime."""
from typing import Protocol

from .state import State


class Execute(Protocol):
    def prepare(self, proposal: dict, state: State) -> dict: ...

    def __call__(self, name: str, payload: dict, *, state: State | None = None) -> dict: ...
