"""Pair-scoped evidence, combining native closest points with STEP derivatives."""
from functools import partial

from ai_cad.backends.catia.precision import measure_pair
from ai_cad.backends.catia.reader import digest
from ai_cad.bootstrap.local_geometry import evidence
from ai_cad.contracts import Tool
from ai_cad.core.catalog import Binding
from ai_cad.operators.geometry.scene import scene


def measure(args, *, workspace):
    try:
        from ai_cad.backends.step.measure import fields
    except ImportError:
        return dict(status="observed", issue="精确测量组件不可用，无法核实微分量")
    version = args["input_version"]
    facts = evidence(args["_context"]["observations"], version)
    pair = [args["first"], args["second"]]
    if (version != workspace.source.version or not facts or len(set(pair)) != 2
            or any(s not in facts["rows"] for s in pair)):
        return dict(status="observed", issue="需要当前目录内两个不同的曲面编号")
    view, refs = scene(facts["rows"])
    supports = {s: {k: e for k, e in refs.items() if e["role"] == s} for s in pair}
    if any(len(facts["rows"][s]["faces"]) != 1 or not 1 <= len(edges) <= 8
           for s, edges in supports.items()):
        return dict(status="observed", issue="本测量范围限定为每个支撑一张面、最多八条自由边")
    try:
        path, gap, pairs = measure_pair(workspace, pair, refs)
        sha = digest(path)
        stations = {pair[0]: gap['first_mm'], pair[1]: gap['second_mm']}
        frames, closest = fields(path, supports, stations)
        if digest(path) != sha:
            raise RuntimeError("Exchange file changed")
    except ValueError:
        return dict(status="observed", issue="最近点或交换边界未唯一核实，缺少精确证据")
    edges = {k: e for k, e in view["edges"].items() if e["owner"] in pair}
    points = {p: view["points"][p] for e in edges.values() for p in e["ends"]}
    return dict(status="observed", version_scope=version, owners=pair, edges=edges, points=points,
                spa_gap=gap, closest_frames=closest, edge_pairs=pairs, step_derivatives=frames, exchange_sha256=sha)


def precision(workspace):
    return Binding(Tool("cad.precision", "cad",
                        "选择两个面号 first、second，实测 V5 最近点和全部边对间距，并在核对的 STEP 曲面上"
                        "求面间最近点的法向与主曲率，以及每条边中点切向、曲线曲率、面参数法向及主曲率。法向符号由参数方向决定。",
                        inputs=("first:observed_id", "second:observed_id"),
                        outputs=("spa_gap", "closest_frames", "edge_pairs", "step_derivatives"), kind="composite"),
                   partial(measure, workspace=workspace), contextual=True)
