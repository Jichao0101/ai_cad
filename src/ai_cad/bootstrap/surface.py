"""Scope all operations to one candidate. Reconciliation can inspect only."""
from functools import partial

from ai_cad.backends.catia.construction import SurfaceOperations
from ai_cad.core.journal import fingerprint
from .candidate import read_only


def callbacks(workspace, node, *, adapter=SurfaceOperations, **options):
    def operations(doc, command, guard):
        return adapter(doc, workspace, guard, fingerprint(command), command["args"].get("parent"))

    def build(doc, command, guard):
        ops = operations(doc, command, guard)
        parent = command["args"].get("parent")
        prior = workspace.lookup(parent)[1]["readback"] if parent else None
        result = node.build(ops, command, prior, **options)
        return dict(result, writes=ops.writes)

    def inspect(doc, command, initial):
        return node.inspect(operations(doc, command, read_only), command, initial, **options)

    return partial(workspace.apply, build=build, inspect=inspect), partial(workspace.reconcile, inspect=inspect)
