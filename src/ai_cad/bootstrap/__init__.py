"""Explicit composition; no write authority in the default offline assembly."""
from pathlib import Path

from ai_cad.application.controller import Controller
from ai_cad.core.catalog import Binding, Catalog


def assemble(*bindings: Binding, root, trial_tools=frozenset(), revision="v2-readonly", upstream=None, stage=None):
    catalog = Catalog(bindings)
    if trial_tools and (root is None or revision == "v2-readonly" or not revision.strip()):
        raise PermissionError("Trial operations require persistent storage and a pinned policy")
    if not any(b.tool.name == "model.decide" and b.tool.backend == "model"
               and not b.tool.writes and callable(b.implementation) for b in bindings):
        raise ValueError("Missing decision binding")
    if trial_tools and catalog.entries["model.decide"].read_only_planner:
        raise PermissionError("Read-only planner cannot authorize trials")
    writable = {b.tool.name for b in bindings if b.tool.writes}
    if not trial_tools <= writable:
        raise ValueError("Unknown trial capability")
    allowed = frozenset(b.tool.name for b in bindings if not b.tool.writes) | trial_tools
    return Controller(catalog, allowed, Path(root), revision, upstream, stage)
