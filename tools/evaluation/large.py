"""Synthetic cloud evaluation. Only generated surfaces are admitted."""
import json
import stat
from random import Random
from argparse import ArgumentParser
from http.client import HTTPSConnection
from ai_cad.backends.catia.lazy import LazyGeometry
from ai_cad.backends.catia.reader import Source
from ai_cad.operators.geometry.roles import Role
from ai_cad.bootstrap.browse import Browse
from .model_cases import read_key, request_json
from math import dist
from pathlib import Path
from uuid import uuid4

from ai_cad.backends.catia.session import connect
from ai_cad.backends.catia.reader import digest

EXE = Path("D:/catia/win_b64/code/bin/CNEXT.exe")


def generate(pid, *, spacings=None):
    root = Path("runs/large").resolve() / uuid4().hex
    root.mkdir(parents=True)
    print(root, flush=True)
    app = connect(pid, EXE)
    doc = app.Documents.Add("Part")
    part = doc.Part
    factory = part.HybridShapeFactory
    ref = part.CreateReferenceFromObject
    guides = part.HybridBodies.Add()
    guides.Name = "Guides"
    surfaces = part.HybridBodies.Add()
    surfaces.Name = "Surfaces"
    direction = factory.AddNewDirectionByCoord(0., 1., 0.)
    for i in range(256):
        col, row = divmod((i*71+31) % 256, 16)
        x, y = 100*col, 100*(row//2) + (row%2)*(18+col)
        if spacings is not None:
            y = 100*(row//2) + (row%2)*spacings.get((col, row//2), 22)
        spline = factory.AddNewSpline()
        for u, v, z in ((0, 0, 0), (10, 2, 5), (25, -1, 3), (38, 1, -3), (48, 0, 0)):
            p = factory.AddNewPointCoord(float(x+u), float(y+v), float(z))
            guides.AppendHybridShape(p)
            spline.AddPoint(ref(p))
        spline.SetClosing(0)
        guides.AppendHybridShape(spline)
        strip = factory.AddNewExtrude(ref(spline), 5., 0., direction)
        surfaces.AppendHybridShape(strip)
        strip.Name = f"F{i+1}"
    part.Update()
    path = root / (uuid4().hex+".CATPart")
    if connect(pid, EXE).ActiveDocument.Name != doc.Name or path.exists():
        raise RuntimeError("Unexpected host")
    doc.SaveAs(str(path))
    if not doc.Saved or Path(doc.FullName) != path:
        raise RuntimeError("Save failed")
    doc.Close()
    path.chmod(stat.S_IREAD)
    (root/"fixture.json").write_text(json.dumps(dict(name=path.name, version=digest(path))))
    return root, digest(path)


def run(pid, env, root, expected, x, y, seed=None, radius=30):
    meta = json.loads((root/"fixture.json").read_text())
    if meta["version"] != expected:
        raise ValueError("Different input")
    roles = tuple(Role(str(i), f"F{i}", ("Surfaces",)) for i in range(1, 257))
    src = Source(pid, EXE, "synthetic", root/meta["name"], expected, roles)
    reader = LazyGeometry(src, ("Surfaces",))
    browser = Browse(reader)
    model, credential = read_key(env)
    log = root / uuid4().hex
    log.mkdir()
    print(log, flush=True)
    goal = f"请实测中心投影位于 X={x}±{radius}、Y={y}±{radius} mm 区域内两张曲面间的最小距离，并核对间隙两侧相向的整条长边之间的最近点。"
    events = []

    def ask(table, schema, reason=""):
        if len(events) >= 12:
            raise RuntimeError("Budget exhausted")
        message = ("选择实测工具的参数，不要估算测量值。"+goal+
                   f"下表 X、Y 均已减去目标中心，目标窗口两轴均为 -{radius} 到 +{radius} mm。\n"
                   +table+"\n"+reason+" 只返回 JSON "+schema)
        reply = request_json(HTTPSConnection("dashscope.aliyuncs.com", timeout=60),
                             "/compatible-mode/v1/chat/completions", model, [dict(role="user", content=message)], credential)
        print(str(reply)[:130], flush=True)
        (log/f"{len(events)}.json").write_text(json.dumps(dict(message=message, reply=reply, reads=reader.calls)))
        events.append(reply)
        return reply

    def intersects(bounds):
        return all(lo <= center+radius and hi >= center-radius for (lo, hi), center in zip(bounds, (x, y)))

    view = browser.union(["R"])
    features = {}
    while view["regions"]:
        rows = {r["region"]: r["centroid_ranges_mm"] for r in view["regions"]}
        table = "区号 | 目标中心到区域的切比雪夫距离 mm（方窗半径）\n"
        for k, ((a,b),(c,d),_) in rows.items():
            table += f"{k} | {max(0.,a-x,x-b,c-y,y-d):.3f}\n"
        reason = "目标窗口可能跨区，请选择所有与窗口相交的区号。切比雪夫距离为中心到矩形的最小方窗半径。"
        while True:
            keys = ask(table, '{"regions":["要展开的区号"]}', reason).get("regions")
            if (isinstance(keys, list) and 1 <= len(keys) <= 8 and
                    all(isinstance(k,str) and k in rows for k in keys)
                    and len(set(keys)) == len(keys) and
                    all(intersects(v) == (k in keys) for k,v in rows.items())):
                break
            reason = f"上次选择 {keys} 覆盖不完整或越界，请复核方窗半径 {radius} mm。"
        view = browser.union(keys)
        features.update(view["features"])
    rows = features
    table = "面号 | 质心相对目标中心的切比雪夫距离 mm\n"
    for k, r in rows.items():
        a,b,c = r["center_mm"]
        table += f"{k} | {max(abs(a-x),abs(b-y)):.3f}\n"
    reason = ""
    while True:
        ids = ask(table, '{"owners":["面号","面号"]}', reason).get("owners")
        if (isinstance(ids,list) and len(ids)==2 and ids[0]!=ids[1] and
                all(isinstance(s,str) and s in rows and intersects([(v,v) for v in rows[s]["center_mm"]]) for s in ids)):
            break
        reason = f"上次面号 {ids} 超出指定窗口或格式错误。"
    pages = {s:browser.page(s) for s in ids}
    pairs = [(a,b) for a in pages[ids[0]]["edges"] for b in pages[ids[1]]["edges"]]
    if seed is not None:
        Random(seed).shuffle(pairs)
    table = "边对编号 | 第一边弧长 | 第二边弧长 | 两边中点间距 (mm)\n"
    for i,(a,b) in enumerate(pairs):
        p,q = pages[ids[0]]["edges"][a], pages[ids[1]]["edges"][b]
        table += f"{i+1} | {p['length_mm']:.3f} | {q['length_mm']:.3f} | {dist(p['middle_mm'],q['middle_mm']):.3f}\n"
    reason = ""
    while True:
        answer = ask(table,'{"pair":要测的边对编号整数}',reason).get("pair")
        if type(answer) is int and 1 <= answer <= len(pairs):
            a,b = pairs[answer-1]
            result = browser.closest(a,b)
            break
        reason = "请引用表内边对编号。"
    src.verify()
    report = "以下为 CATIA 实测值。请读回面间、边间最小距离，单位毫米。只返回 JSON 字段 surface_mm 和 edge_mm。"
    receipt = request_json(HTTPSConnection("dashscope.aliyuncs.com", timeout=60),
                           "/compatible-mode/v1/chat/completions", model,
                           [dict(role="user", content=report + json.dumps(result))], credential)
    audit = dict(goal=goal, model=model, version=expected, reads=reader.calls, seed=seed,
                 pairs=pairs, pages=pages, measured=result, receipt=receipt,
                 agreement=abs(result["minimum_mm"]-result["supports"]["minimum_mm"]) < 1e-6)
    (log/"audit.json").write_text(json.dumps(audit, indent=2))
    print(result, receipt, flush=True)
    # Acceptance checks for this fixture, after the final decision. No reranking or retries.
    if (not audit["agreement"] or set(receipt) != {"surface_mm", "edge_mm"}
            or any(type(v) not in (int, float) or abs(v-result["minimum_mm"]) > 1e-6 for v in receipt.values())
            or any(pages[k]["edges"][token]["length_mm"] < max(e["length_mm"] for e in pages[k]["edges"].values())
                   for k, token in zip(ids, (a, b)))):
        raise ValueError("Measured pair or model readback failed fixture checks")


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--qwen-env", type=Path, required=True)
    options = parser.parse_args()
    fixture, version = generate(options.pid)
    for trial in [(924, 516, None), (224, 112, None), (924, 516, 8), (224, 112, 8), (924, 366, None, 38)]:
        run(options.pid, options.qwen_env, fixture, version, *trial)
