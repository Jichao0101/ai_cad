"""Bind one engineering step to the lifetime of a private candidate."""
from ai_cad.backends.catia.operations import CatiaOperations
from ai_cad.backends.catia.projected_gap import supports


def read_only():
    raise PermissionError("Readback cannot modify the document")


def callbacks(workspace, role, node, **options):
    def inputs(doc, command, guard):
        args = command["args"]
        parent = workspace.lookup(args["parent"])[1]["readback"]
        _, _, surface, signature = supports(doc, role)
        return CatiaOperations(doc, guard, surface, signature), parent, args

    def build(doc, command, guard):
        return node.build(*inputs(doc, command, guard), **options)

    def inspect(doc, command, initial):
        return node.inspect(*inputs(doc, command, read_only), initial, **options)

    return build, inspect
