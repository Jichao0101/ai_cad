"""Compare a controlled B10 trial against locked historical evidence, outside production."""
from argparse import ArgumentParser
import json
from math import dist
from pathlib import Path
from uuid import uuid4

from ai_cad.backends.catia.inventory import open_readonly
from ai_cad.backends.catia.reader import Source, digest
from ai_cad.backends.catia.session import connect
from ai_cad.backends.catia.symmetry import ROLES, measure
from ai_cad.backends.catia.workspace import Workspace
from ai_cad.bootstrap import assemble
from ai_cad.bootstrap.symmetry import symmetry_trials
from ai_cad.contracts import Task, Tool
from ai_cad.core.catalog import Binding
from ai_cad.operators.geometry.roles import Role
from ai_cad.operators.geometry.symmetry import MM, DIRECTION
from tools.evaluation.frozen import exclusive

FILES = {
    "design.CATPart": "9e133dc3ef5e2b30811dd6722209e93611962165b438071ec29250e97d129383",
    "reference.CATPart": "41af4b4893cb2eeb412a0600154fe3cdfbcc36ac81fe30ae39e579a0c140467e",
    "results.json": "6fcba3c71dc21475f827f9085c80294069ca95d8e1b71ac1e2a284628f032c19",
}
POSITIVE = (0, 1, 0)


def decide(request):
    history = request["observations"]
    if not history:
        return {"tool": "cad.symmetry_inputs", "args": {}}
    if history[-1]["tool"] == "cad.symmetry_inputs" and history[-1]["result"]["status"] == "observed":
        return {"plan": [
            {"id": "pairs", "tool": "cad.pair_midpoints", "args": {}, "expect": "artifact"},
            {"id": "plane", "tool": "cad.symmetry_plane", "expect": "artifact",
             "args": {"parent": {"from": "pairs", "field": "artifact"}}}]}
    return {"finish": "两对点与管柱线的基准试算结束。整面与镜像许可另验。"}


def compare(source, folder, current):
    reference = folder / "reference.CATPart"
    with open_readonly(connect(source.pid, source.exe), reference) as doc:
        old = measure(doc, source, POSITIVE, True)
    check = json.loads((folder / "results.json").read_text(encoding="utf8"))["symmetry"]["check"]
    for name, sha in FILES.items():
        if digest(folder / name) != sha:
            raise ValueError("Changed control")
    angle = dist(current["actual_normal"], old["actual_normal"])
    drift = max(map(dist, current["basis"]["points_mm"], old["basis"]["points_mm"]))
    difference = abs(check["maximum_pair_deviation_mm"] - current["basis"]["maximum_pair_deviation_mm"])
    passed = (current["passed"] and old["passed"] and angle <= DIRECTION and drift <= MM
              and difference <= MM and check["scope"] == "two_pairs_and_column")
    return dict(files=FILES, old=old, current=current, normal_delta=angle, point_delta_mm=drift,
                residual_delta_mm=difference, passed=passed, scope=check["scope"])


def run(pid, exe, folder):
    if not folder.is_relative_to(Path("runs/p7-evaluation").resolve()):
        raise ValueError("Use an isolated local fixture")
    for name, sha in FILES.items():
        path = folder / name
        if path.resolve(strict=True) != path or digest(path) != sha:
            raise ValueError("Unexpected fixture")
    labels = [f"左侧特征点{i}" for i in (1, 3, 2, 4)] + ["管柱轴线"]
    roles = tuple(Role(k, label, ("B00_DesignInputs",)) for k, label in zip(ROLES, labels, strict=True))
    source = Source(pid, exe.resolve(strict=True), "G3-B00", folder / "design.CATPart", FILES["design.CATPart"], roles)
    root = folder / uuid4().hex
    root.mkdir()
    workspace = Workspace(source, root, ROLES)
    model = Binding(Tool("model.decide", "model", "controlled symmetry trial"), decide)
    read, *ops = symmetry_trials(workspace, POSITIVE)
    app = assemble(model, read, *ops, root=root / "run", revision=digest(Path(__file__)),
                   trial_tools={b.tool.name for b in ops})
    task = Task("G3 关联对称基准", source.version, frozenset(b.tool.name for b in (model, read, *ops)),
                12, str(pid), source.document)
    key = app.create(task)
    print(root, key, flush=True)
    view = app.advance(key)
    exclusive(root / "readback.json", dict(task=key, state=view, controlled=True))
    rows = view["observations"]
    if view["outcome"] != "review" or len(rows) != 3:
        raise ValueError("Incomplete trial: " + view["outcome"])
    version = source.version
    for row in rows[1:]:
        receipt = row["result"]
        if (receipt["status"] != "trial_ready" or receipt["parent_version"] != version
                or receipt != workspace.lookup(receipt["artifact"])[1]
                or receipt["readback"]["basis"] != rows[0]["result"]["basis"]):
            raise ValueError("Unverified dependency or shifted input")
        version = receipt["version"]
    app.report_path(key)
    comparison = compare(source, folder, rows[-1]["result"]["readback"])
    exclusive(root / "comparison.json", comparison)
    if not comparison["passed"]:
        raise ValueError("Discrepancy against historical reference")
    print("Compared", comparison["normal_delta"], comparison["point_delta_mm"], comparison["residual_delta_mm"])


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--folder", type=Path, required=True)
    args = parser.parse_args()
    run(args.pid, args.exe, args.folder.resolve(strict=True))
