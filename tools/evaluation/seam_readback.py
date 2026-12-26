"""Measure reopened anonymous trials locally. All nearby and distant edges participate."""
import json
from argparse import ArgumentParser
from pathlib import Path
from uuid import uuid4

from ai_cad.backends.catia.construction import created
from ai_cad.backends.catia.geometry import topology, _vector
from ai_cad.backends.catia.inventory import open_readonly
from ai_cad.backends.catia.reader import digest
from ai_cad.backends.catia.session import connect
from ai_cad.operators.geometry.continuity import compare


def plane(doc, obj):
    from pywintypes import com_error
    ref = doc.Part.CreateReferenceFromObject(obj)
    try:
        return _vector(doc.GetWorkbench("SPAWorkbench").GetMeasurable(ref), "GetPlane", 9)
    except (com_error, ValueError, TypeError):
        return None


def run(pid, trial):
    if len(trial) != 32 or not trial.isalnum():
        raise ValueError("Expected trial id")
    root = Path("runs/qwen-geometry").resolve() / trial
    audit = json.loads((root/"audit.json").read_text(encoding="utf8"))
    assert audit["passed"]
    key = audit["attempts"][-1]["artifact"]
    path = root/(key+".CATPart")
    before = digest(path)
    results = []
    with open_readonly(connect(pid, Path("D:/catia/win_b64/code/bin/CNEXT.exe")), path) as doc:
        patch = created(doc, key)
        edges = topology(doc, patch)["edges"]
        frame = plane(doc, patch)
        shapes = doc.Part.HybridBodies.Item("Geometry").HybridShapes
        for i in range(1, shapes.Count+1):
            obj = shapes.Item(i)
            if not (obj.Name.startswith("S") and obj.Name[1:].isdigit()):
                continue
            support = plane(doc, obj)
            pairs = [dict(compare(e, a, frame, support), edge=e["id"], adjacent=a["id"])
                     for a in topology(doc, obj)["edges"] for e in edges]
            results.append(dict(role=obj.Name, closest=min(pairs, key=lambda p: p["sample_gap_mm"])))
    if digest(path) != before or not results:
        raise ValueError("Incomplete inspection")
    with (root/("seams-"+uuid4().hex+".json")).open("x") as f:
        json.dump(dict(sha256=before, results=results), f, indent=2)
    print(trial, [(r["role"], *list(r["closest"].values())[:3]) for r in results], flush=True)


if __name__ == "__main__":
    p = ArgumentParser()
    p.add_argument("pid", type=int)
    p.add_argument("trials", nargs="+")
    a = p.parse_args()
    for t in a.trials:
        run(a.pid, t)
