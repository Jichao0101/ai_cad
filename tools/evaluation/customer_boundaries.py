"""Local observation only. No model, writes to CAD, result sets or repaired examples."""
from argparse import ArgumentParser
from collections import Counter
from itertools import combinations
from math import dist
import json
from pathlib import Path
from uuid import uuid4

from ai_cad.backends.catia.geometry import topology, sample_borders
from ai_cad.backends.catia.inventory import open_readonly
from ai_cad.backends.catia.reader import digest
from ai_cad.backends.catia.session import connect
from ai_cad.operators.geometry.scene import scene, incidence


def count(doc, obj, kind):
    sel = doc.Selection
    if sel.Count2:
        raise RuntimeError("Selection occupied")
    try:
        sel.Add(obj)
        sel.Search(f"Topology.CGM{kind},sel")
        return sel.Count2
    finally:
        sel.Clear()


def endpoint_summary(view):
    owners = incidence(view)["point_owners"]
    points = view["points"]
    pairs = (dist(points[a], points[b]) for a, b in combinations(points, 2)
             if set(owners[a]).isdisjoint(owners[b]))
    return dict(shared_points=sum(len(v)>1 for v in owners.values()),
                nearest_distinct_cross_feature_mm=min(pairs, default=None))


def run(pid):
    base = Path("runs/p0-evaluation").resolve()
    dest = base / uuid4().hex
    dest.mkdir()
    print(dest, flush=True)
    for n in range(1, 6):
        src = base / f"case-{n:02}.CATPart"
        checksum = json.loads(src.with_suffix(".json").read_text(encoding="utf-8-sig"))["sha256"]
        if digest(src) != checksum:
            raise ValueError("Input changed")
        stats = []
        rows = {}
        with open_readonly(connect(pid, Path("D:/catia/win_b64/code/bin/CNEXT.exe")), src) as doc:
            group = doc.Part.HybridBodies.Item("输入").HybridBodies.Item("方向盘A面集合")
            shapes = group.HybridShapes
            total = shapes.Count
            for i in range(1, min(3, total)+1):
                obj = shapes.Item(i)
                edges, faces = (count(doc, obj, k) for k in ("Edge", "Face"))
                info = dict(index=i, edges=edges, faces=faces)
                stats.append(info)
                if edges > 60 or faces > 30:
                    layer = sample_borders(doc, obj, 48)
                    rows[str(i)] = layer
                    info.update(inspected=layer["inspected"], sampled_free=len(layer["edges"]))
                elif edges and faces:
                    try:
                        layer = topology(doc, obj)
                        rows[str(i)] = layer
                        info["kinds"] = Counter(e["kind"] for e in layer["edges"])
                    except ValueError as exc:
                        info["error"] = str(exc)
        if digest(src) != checksum:
            raise RuntimeError("Copy changed")
        view, _ = scene(rows)
        graph = incidence(view)
        result = dict(case=n, total=total, sample=stats, observed_free=len(view["edges"]),
                      points=len(view["points"]), cycles=len(graph["cycles"]),
                      **endpoint_summary(view))
        print(result, flush=True)
        with (dest/f"{n}.json").open("x") as f:
            json.dump(dict(result, sha256=checksum, observation=view), f, indent=2)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("pid", type=int)
    run(parser.parse_args().pid)
