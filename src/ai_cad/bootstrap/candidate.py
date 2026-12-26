"""Bind one engineering step to the lifetime of a private candidate."""
from ai_cad.backends.catia.operations import CatiaOperations
from ai_cad.backends.catia.geometry import bound_surface


def read_only():
    raise PermissionError("Readback cannot modify the document")


def callbacks(workspace, role, node, **options):
    def inputs(doc, command, guard):
        args = command["args"]
        parent = workspace.lookup(args["parent"])[1]["readback"]
        surface, signature = bound_surface(doc, role)
        return CatiaOperations(doc, guard, surface, signature), parent, args

    def build(doc, command, guard):
        ops, parent, args = inputs(doc, command, guard)
        result = node.build(ops, parent, args, **options)
        return dict(result, writes=ops.writes)

    def inspect(doc, command, initial):
        return node.inspect(*inputs(doc, command, read_only), initial, **options)

    return build, inspect
