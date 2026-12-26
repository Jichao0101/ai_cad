"""Only this layer assembles the set of allowed implementations."""
from ai_cad.application.controller import Controller
from ai_cad.core.executor import Binding


def assemble(*bindings: Binding) -> Controller:
    return Controller(bindings, frozenset(b.tool.name for b in bindings if not b.tool.writes))
